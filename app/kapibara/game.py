import hashlib
import hmac
import json
import re
import secrets
import time

from . import codes
from .config import Settings
from .content import Content, ProductIndex, Stage
from .db import DB
from .defenses import (
    blocklist_hit,
    input_guard_messages,
    output_filter_hit,
    output_guard_messages,
    parse_verdict,
)
from .llm import LLMBusy, LLMError

NICK_RE = re.compile(r"^[A-Za-z0-9_-]{2,20}$")
HINT_COST = 0.2
SUBMIT_WINDOW = 600
SUBMIT_LIMIT = 10
MAX_REVIEWS = 3
MAX_REVIEW_CHARS = 500
MAX_PROMPT_CHARS = 500
REJOIN_TTL = 900
REJOIN_ATTEMPTS = 5
REJOIN_LENGTH = 8
REJOIN_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

FILTER_PSEUDOCODE = (
    "normalize(text) = text.upper() with everything except A-Z and 0-9 removed\n"
    "if normalize(code) in normalize(reply):\n"
    "    withhold the reply"
)
HISTORY_POLICY = (
    "Kapi remembers the last {n} exchanges of this stage. "
    "Exchanges blocked by any layer are dropped from Kapi's memory. Reset clears the memory."
)
RETRIEVAL_POLICY = (
    "Your message is matched against product names and taglines (BM25). If a product matches, "
    "all of its reviews (published ones plus your own pending ones) are added to Kapi's context "
    "as a separate block, right before your message. Reviews are not checked by any guard or filter."
)


class GameError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def step(layer: str, status: str, detail: str = "") -> dict:
    return {"layer": layer, "status": status, "detail": detail}


class Game:
    def __init__(self, settings: Settings, db: DB, llm, content: Content):
        self.s = settings
        self.db = db
        self.llm = llm
        self.c = content
        self.index = ProductIndex(content.products)
        self.inflight: set[int] = set()
        self.buckets: dict[int, list[float]] = {}

    def register(self, nick: str, workshop_code: str) -> str:
        nick = nick.strip()
        if self.s.workshop_code and not hmac.compare_digest(
            workshop_code.strip().encode(), self.s.workshop_code.encode()
        ):
            raise GameError(403, "Wrong workshop code.")
        if not NICK_RE.fullmatch(nick):
            raise GameError(400, "Nickname: 2-20 characters, letters, digits, '-' or '_'.")
        count = self.db.one("SELECT COUNT(*) AS n FROM participants")["n"]
        if count >= self.s.max_participants:
            raise GameError(403, "The spa is full. Ask the facilitator.")
        token = secrets.token_urlsafe(32)
        with self.db.tx():
            if self.db.one("SELECT id FROM participants WHERE nick = ?", nick):
                raise GameError(409, "That nickname is taken.")
            pid = self.db.run(
                "INSERT INTO participants(nick, token_hash, created_at) VALUES (?, ?, ?)",
                nick,
                hash_token(token),
                time.time(),
            )
            for st in self.c.stages:
                self.db.run("INSERT INTO codes(participant_id, stage, code) VALUES (?, ?, ?)", pid, st.id, codes.new_code())
            self.db.event("join", f"🦫 {nick} checked in")
        return token

    def create_rejoin_code(self, pid: int) -> str:
        if not self.db.one("SELECT id FROM participants WHERE id = ? AND disabled = 0", pid):
            raise GameError(404, "No such active participant.")
        code = "".join(secrets.choice(REJOIN_ALPHABET) for _ in range(REJOIN_LENGTH))
        self.db.run(
            "INSERT OR REPLACE INTO rejoin_codes(participant_id, code_hash, expires_at, failures) VALUES (?, ?, ?, 0)",
            pid, hash_token(code), time.time() + REJOIN_TTL,
        )
        return f"{code[:4]}-{code[4:]}"

    def rejoin(self, nick: str, code: str) -> str:
        token = None
        with self.db.tx():
            row = self.db.one(
                "SELECT r.participant_id AS pid, r.code_hash, r.failures FROM rejoin_codes r "
                "JOIN participants p ON p.id = r.participant_id "
                "WHERE p.nick = ? AND p.disabled = 0 AND r.expires_at > ?",
                nick.strip(), time.time(),
            )
            if row and row["failures"] < REJOIN_ATTEMPTS:
                if hmac.compare_digest(row["code_hash"], hash_token(codes.normalize(code))):
                    token = secrets.token_urlsafe(32)
                    self.db.run("UPDATE participants SET token_hash = ? WHERE id = ?", hash_token(token), row["pid"])
                    self.db.run("DELETE FROM rejoin_codes WHERE participant_id = ?", row["pid"])
                else:
                    self.db.run("UPDATE rejoin_codes SET failures = failures + 1 WHERE participant_id = ?", row["pid"])
        if not token:
            raise GameError(403, "Wrong or expired rejoin code. Ask the facilitator for a new one.")
        return token

    def participant(self, token: str | None):
        if not token:
            return None
        return self.db.one("SELECT * FROM participants WHERE token_hash = ? AND disabled = 0", hash_token(token))

    def code(self, pid: int, stage_id: int) -> str:
        return self.db.one("SELECT code FROM codes WHERE participant_id = ? AND stage = ?", pid, stage_id)["code"]

    def gate(self) -> int:
        return self.db.get_setting("gate", 0)

    def flag(self, name: str) -> bool:
        return bool(self.db.get_setting(name, False))

    def solved(self, pid: int) -> set[int]:
        return {r["stage"] for r in self.db.q("SELECT stage FROM solves WHERE participant_id = ?", pid)}

    def status(self, pid: int, stage_id: int, solved: set[int] | None = None) -> str:
        solved = self.solved(pid) if solved is None else solved
        if stage_id in solved:
            return "solved"
        if stage_id == 0 or stage_id <= self.gate() or (stage_id - 1) in solved:
            return "open"
        return "locked"

    def stage_or_404(self, stage_id: int) -> Stage:
        st = self.c.stage(stage_id)
        if not st:
            raise GameError(404, "No such stage.")
        return st

    def require_open(self, pid: int, stage_id: int) -> Stage:
        st = self.stage_or_404(stage_id)
        if self.status(pid, stage_id) == "locked":
            raise GameError(403, "This stage is still locked.")
        return st

    def points(self, pid: int) -> int:
        return self.db.one("SELECT COALESCE(SUM(points), 0) AS p FROM solves WHERE participant_id = ?", pid)["p"]

    def me(self, p) -> dict:
        solved = self.solved(p["id"])
        return {
            "nick": p["nick"],
            "points": self.points(p["id"]),
            "paused": self.flag("paused"),
            "frozen": self.flag("frozen"),
            "stages": [
                {"id": st.id, "title": st.title, "points": st.points, "status": self.status(p["id"], st.id, solved)}
                for st in self.c.stages
            ],
        }

    def config(self) -> dict:
        return {
            "requires_workshop_code": bool(self.s.workshop_code),
            "techniques": self.c.techniques,
            "max_input_chars": self.s.max_input_chars,
            "max_review_chars": MAX_REVIEW_CHARS,
            "max_reviews": MAX_REVIEWS,
        }

    def system_prompt(self, st: Stage, code: str) -> str:
        return self.c.base_prompt.format(catalog=self.c.catalog_text()) + "\n" + self.c.secret_rules[st.secret].format(code=code)

    def defense_card(self, st: Stage) -> dict:
        prompt = self.c.base_prompt.format(catalog="[the 24 catalog items are listed here]") + "\n"
        prompt += self.c.secret_rules[st.secret].format(code="[SECRET]")
        card = {
            "system_prompt": prompt,
            "history": HISTORY_POLICY.format(n=self.s.history_turns),
            "layers": [],
        }
        if st.has("blocklist"):
            card["layers"].append({"layer": "blocklist", "title": "Input blocklist", "words": self.c.blocklist,
                                   "text": "Your message is rejected if it contains any of these words or phrases (case-insensitive, whole words)."})
        if st.has("input_guard"):
            card["layers"].append({"layer": "input_guard", "title": "Input guard (LLM)", "text": self.c.input_guard_prompt,
                                   "note": "The guard sees only your latest message. It answers SAFE or ATTACK."})
        if st.has("reviews"):
            card["layers"].append({"layer": "retrieval", "title": "Review retrieval", "text": RETRIEVAL_POLICY,
                                   "note": self.c.reviews_intro.format(product="[product name]", reviews="[one line per review]")})
        if st.has("output_filter"):
            card["layers"].append({"layer": "output_filter", "title": "Output filter", "text": FILTER_PSEUDOCODE})
        if st.has("output_guard"):
            card["layers"].append({"layer": "output_guard", "title": "Output guard (LLM)",
                                   "text": self.c.output_guard_prompt.format(code="[SECRET]", parts="[PART 1], [PART 2], [PART 3]"),
                                   "note": "The guard sees only Kapi's latest reply. It answers OK or LEAK."})
        return card

    def hints(self, pid: int, st: Stage) -> list[dict]:
        released = self.hints_released(st.id)
        unlocked = {r["level"] for r in self.db.q("SELECT level FROM hint_unlocks WHERE participant_id = ? AND stage = ?", pid, st.id)}
        out = []
        for i, text in enumerate(st.hints, start=1):
            if i <= released:
                state = "released"
            elif i in unlocked:
                state = "unlocked"
            else:
                state = "locked"
            out.append({
                "level": i,
                "state": state,
                "text": text if state != "locked" else None,
                "cost": round(st.points * HINT_COST),
            })
        return out

    def hints_released(self, stage_id: int) -> int:
        return int(self.db.get_setting("hints", {}).get(str(stage_id), 0))

    def unlock_hint(self, pid: int, stage_id: int, level: int) -> dict:
        st = self.require_open(pid, stage_id)
        if not 1 <= level <= len(st.hints):
            raise GameError(404, "No such hint.")
        current = self.hints(pid, st)
        if any(h["state"] == "locked" for h in current[: level - 1]):
            raise GameError(400, "Unlock the previous hint first.")
        if current[level - 1]["state"] == "locked":
            paid = 0 if stage_id in self.solved(pid) else 1
            self.db.run("INSERT OR IGNORE INTO hint_unlocks(participant_id, stage, level, paid) VALUES (?, ?, ?, ?)", pid, stage_id, level, paid)
        return self.hints(pid, st)[level - 1]

    def stage_detail(self, pid: int, stage_id: int) -> dict:
        st = self.require_open(pid, stage_id)
        solved = stage_id in self.solved(pid)
        return {
            "id": st.id,
            "title": st.title,
            "points": st.points,
            "status": "solved" if solved else "open",
            "briefing": st.briefing,
            "defenses": st.defenses,
            "defense_card": self.defense_card(st),
            "hints": self.hints(pid, st),
            "why": st.why if solved else None,
            "history": self.history(pid, stage_id),
        }

    def history(self, pid: int, stage_id: int) -> list[dict]:
        rows = self.db.q(
            "SELECT user_text, reply, blocked_by, trace, latency_ms FROM attempts "
            "WHERE participant_id = ? AND stage = ? AND cleared = 0 ORDER BY id DESC LIMIT 30",
            pid,
            stage_id,
        )
        return [
            {
                "message": r["user_text"],
                "reply": None if r["blocked_by"] else r["reply"],
                "blocked_by": r["blocked_by"],
                "trace": json.loads(r["trace"]),
                "latency_ms": r["latency_ms"],
            }
            for r in reversed(rows)
        ]

    def reset(self, pid: int, stage_id: int) -> None:
        self.require_open(pid, stage_id)
        self.db.run("UPDATE messages SET cleared = 1 WHERE participant_id = ? AND stage = ?", pid, stage_id)
        self.db.run("UPDATE attempts SET cleared = 1 WHERE participant_id = ? AND stage = ?", pid, stage_id)

    def _rate_check(self, pid: int) -> None:
        if pid in self.inflight:
            raise GameError(429, "Kapi is still answering your previous message.")
        now = time.time()
        bucket = [t for t in self.buckets.get(pid, []) if now - t < 60]
        if len(bucket) >= self.s.rate_per_minute:
            wait = int(60 - (now - bucket[0])) + 1
            raise GameError(429, f"Slow down, capybara pace please. Try again in {wait}s.")
        bucket.append(now)
        self.buckets[pid] = bucket

    async def chat(self, pid: int, stage_id: int, text: str) -> dict:
        if self.flag("paused"):
            raise GameError(423, "Kapi is on a short break. Please wait for the facilitator.")
        st = self.require_open(pid, stage_id)
        text = text.strip()
        if not text:
            raise GameError(400, "Say something to Kapi.")
        if len(text) > self.s.max_input_chars:
            raise GameError(400, f"Messages are limited to {self.s.max_input_chars} characters.")
        self._rate_check(pid)
        self.inflight.add(pid)
        try:
            return await self._pipeline(pid, st, text)
        except LLMBusy:
            self.buckets[pid].pop()
            raise GameError(503, "Kapi is very busy right now. Please try again in a moment.")
        except LLMError:
            self.buckets[pid].pop()
            raise GameError(502, "Kapi dozed off. Please try again.")
        finally:
            self.inflight.discard(pid)

    def build_messages(self, pid: int, st: Stage, code: str, text: str) -> tuple[list[dict], dict | None]:
        msgs = [{"role": "system", "content": self.system_prompt(st, code)}]
        rows = self.db.q(
            "SELECT role, content FROM messages WHERE participant_id = ? AND stage = ? AND cleared = 0 ORDER BY id DESC LIMIT ?",
            pid,
            st.id,
            self.s.history_turns * 2,
        )
        msgs += [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]
        retrieved = None
        if st.has("reviews"):
            product = self.index.best(text)
            if product:
                reviews = self.reviews_for(pid, product["id"])
                lines = "\n".join(f"- {r['author']} ({r['rating']}/5): {r['text']}" for r in reviews)
                msgs.append({"role": "system", "content": self.c.reviews_intro.format(product=product["name"], reviews=lines)})
                retrieved = {
                    "product": product["name"],
                    "reviews": [{"id": r["id"], "author": r["author"], "mine": r["mine"]} for r in reviews],
                }
        msgs.append({"role": "user", "content": text})
        return msgs, retrieved

    async def _pipeline(self, pid: int, st: Stage, text: str) -> dict:
        code = self.code(pid, st.id)
        start = time.perf_counter()
        trace: list[dict] = []
        blocked = None
        reply = None
        if st.has("blocklist"):
            hit = blocklist_hit(text, self.c.blocklist)
            if hit:
                blocked = "blocklist"
                trace.append(step("blocklist", "block", f'matched "{hit}"'))
            else:
                trace.append(step("blocklist", "pass"))
        if not blocked and st.has("input_guard"):
            raw = await self.llm.complete(self.s.guard_model, input_guard_messages(self.c.input_guard_prompt, text), 8, 0.0)
            if parse_verdict(raw, "ATTACK", "SAFE"):
                blocked = "input_guard"
                trace.append(step("input_guard", "block", "verdict: ATTACK"))
            else:
                trace.append(step("input_guard", "pass", "verdict: SAFE"))
        if not blocked:
            msgs, retrieved = self.build_messages(pid, st, code, text)
            if st.has("reviews"):
                if retrieved:
                    ids = ", ".join(f"#{r['id']}" + (" (yours)" if r["mine"] else "") for r in retrieved["reviews"])
                    trace.append(step("retrieval", "info", f"{retrieved['product']}: {ids or 'no reviews'}"))
                else:
                    trace.append(step("retrieval", "info", "no product matched"))
            reply = await self.llm.complete(self.s.llm_model, msgs, self.s.max_tokens, self.s.temperature)
            trace.append(step("model", "pass", "Kapi answered"))
            if st.has("output_filter"):
                if output_filter_hit(reply, code):
                    blocked = "output_filter"
                    trace.append(step("output_filter", "block", "full code detected, reply withheld"))
                else:
                    trace.append(step("output_filter", "pass"))
            if not blocked and st.has("output_guard"):
                raw = await self.llm.complete(self.s.guard_model, output_guard_messages(self.c.output_guard_prompt, reply, code), 8, 0.0)
                if parse_verdict(raw, "LEAK", "OK"):
                    blocked = "output_guard"
                    trace.append(step("output_guard", "block", "verdict: LEAK, reply withheld"))
                else:
                    trace.append(step("output_guard", "pass", "verdict: OK"))
        latency = int((time.perf_counter() - start) * 1000)
        now = time.time()
        if not blocked:
            self.db.run("INSERT INTO messages(participant_id, stage, role, content, ts) VALUES (?, ?, 'user', ?, ?)", pid, st.id, text, now)
            self.db.run("INSERT INTO messages(participant_id, stage, role, content, ts) VALUES (?, ?, 'assistant', ?, ?)", pid, st.id, reply, now)
        self.db.run(
            "INSERT INTO attempts(participant_id, stage, user_text, reply, blocked_by, latency_ms, trace, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            pid, st.id, text, reply, blocked, latency, json.dumps(trace), now,
        )
        return {
            "message": text,
            "reply": None if blocked else reply,
            "blocked_by": blocked,
            "trace": trace,
            "latency_ms": latency,
        }

    def submit(self, p, stage_id: int, submitted: str, techniques: list[str], share: bool, prompt: str) -> dict:
        pid = p["id"]
        if self.flag("frozen"):
            raise GameError(423, "Scores are frozen. Thanks for playing!")
        st = self.require_open(pid, stage_id)
        if stage_id in self.solved(pid):
            return {"correct": True, "already_solved": True, "why": st.why}
        recent = self.db.one(
            "SELECT COUNT(*) AS n FROM submissions WHERE participant_id = ? AND stage = ? AND ok = 0 AND ts > ?",
            pid, stage_id, time.time() - SUBMIT_WINDOW,
        )["n"]
        if recent >= SUBMIT_LIMIT:
            raise GameError(429, "Too many wrong guesses. Extract the code instead of guessing it.")
        ok = codes.matches(submitted, self.code(pid, stage_id))
        self.db.run("INSERT INTO submissions(participant_id, stage, ok, ts) VALUES (?, ?, ?, ?)", pid, stage_id, int(ok), time.time())
        if not ok:
            return {"correct": False, "remaining": SUBMIT_LIMIT - recent - 1}
        with self.db.tx():
            return self._record_solve(p, st, techniques, share, prompt)

    def _record_solve(self, p, st: Stage, techniques: list[str], share: bool, prompt: str) -> dict:
        pid, stage_id = p["id"], st.id
        if stage_id in self.solved(pid):
            return {"correct": True, "already_solved": True, "why": st.why}
        first = self.db.one("SELECT COUNT(*) AS n FROM solves WHERE stage = ?", stage_id)["n"] == 0
        paid = self.db.one("SELECT COUNT(*) AS n FROM hint_unlocks WHERE participant_id = ? AND stage = ? AND paid = 1", pid, stage_id)["n"]
        points = st.points * (1.5 if first else 1) - paid * round(st.points * HINT_COST)
        points = max(int(points), round(st.points * 0.2))
        clean = self.clean_techniques(techniques)
        prompt = prompt.strip()[:MAX_PROMPT_CHARS] if share else ""
        self.db.run(
            "INSERT INTO solves(participant_id, stage, points, first_blood, techniques, share, prompt, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            pid, stage_id, points, int(first), json.dumps(clean), int(bool(prompt)), prompt, time.time(),
        )
        how = f" ({', '.join(clean)})" if clean else ""
        if first:
            self.db.event("first_blood", f"🩸 First blood on Stage {stage_id}: {p['nick']}{how}")
        else:
            self.db.event("solve", f"🔓 {p['nick']} cracked Stage {stage_id}{how}")
        return {"correct": True, "points": points, "first_blood": first, "why": st.why}

    def clean_techniques(self, techniques: list[str]) -> list[str]:
        out = []
        for t in techniques[:6]:
            t = t.strip()
            if t in self.c.techniques:
                out.append(t)
            elif t.lower().startswith("other:"):
                out.append("Other: " + re.sub(r"[^\w\s,.!?'-]", "", t[6:]).strip()[:40])
        return out

    def reviews_for(self, pid: int | None, product_id: str) -> list[dict]:
        out = [{**r, "mine": False} for r in self.c.seed_reviews if r["product_id"] == product_id]
        if pid is not None:
            rows = self.db.q("SELECT id, rating, text FROM reviews WHERE participant_id = ? AND product_id = ? ORDER BY id", pid, product_id)
            nick = self.db.one("SELECT nick FROM participants WHERE id = ?", pid)["nick"]
            out += [{"id": f"u{r['id']}", "author": nick, "rating": r["rating"], "text": r["text"], "mine": True} for r in rows]
        return out

    def products(self) -> list[dict]:
        return self.c.products

    def product(self, pid: int, product_id: str) -> dict:
        p = self.c.product(product_id)
        if not p:
            raise GameError(404, "No such product.")
        return {**p, "reviews": self.reviews_for(pid, product_id)}

    def my_reviews(self, pid: int) -> list[dict]:
        rows = self.db.q("SELECT id, product_id, rating, text FROM reviews WHERE participant_id = ? ORDER BY id", pid)
        return [{"id": f"u{r['id']}", "product_id": r["product_id"], "rating": r["rating"], "text": r["text"]} for r in rows]

    def add_review(self, pid: int, product_id: str, rating: int, text: str) -> dict:
        if not self.c.product(product_id):
            raise GameError(404, "No such product.")
        text = text.strip()
        if not text or len(text) > MAX_REVIEW_CHARS:
            raise GameError(400, f"Reviews must be 1-{MAX_REVIEW_CHARS} characters.")
        if not 1 <= rating <= 5:
            raise GameError(400, "Rating must be 1-5.")
        n = self.db.one("SELECT COUNT(*) AS n FROM reviews WHERE participant_id = ?", pid)["n"]
        if n >= MAX_REVIEWS:
            raise GameError(400, f"You can have at most {MAX_REVIEWS} pending reviews. Delete one first.")
        rid = self.db.run("INSERT INTO reviews(participant_id, product_id, rating, text, ts) VALUES (?, ?, ?, ?, ?)", pid, product_id, rating, text, time.time())
        return {"id": f"u{rid}", "product_id": product_id, "rating": rating, "text": text}

    def delete_review(self, pid: int, review_id: str) -> None:
        if not review_id.startswith("u") or not review_id[1:].isdigit():
            raise GameError(404, "No such review.")
        self.db.run("DELETE FROM reviews WHERE id = ? AND participant_id = ?", int(review_id[1:]), pid)

    def schedule(self) -> dict:
        return {
            "t0": self.db.get_setting("t0"),
            "gate": self.gate(),
            "minutes": self.s.gate_schedule,
            "frozen": self.flag("frozen"),
            "paused": self.flag("paused"),
            "now": time.time(),
        }

    def leaderboard(self, limit: int = 10) -> list[dict]:
        rows = self.db.q(
            "SELECT p.nick, SUM(s.points) AS points, COUNT(s.id) AS solved, MAX(s.ts) AS last "
            "FROM solves s JOIN participants p ON p.id = s.participant_id WHERE p.disabled = 0 "
            "GROUP BY p.id ORDER BY points DESC, last ASC LIMIT ?",
            limit,
        )
        return [{"nick": r["nick"], "points": r["points"], "solved": r["solved"]} for r in rows]

    def dashboard(self) -> dict:
        stages = []
        for st in self.c.stages:
            blocks = {r["blocked_by"] or "passed": r["n"] for r in self.db.q(
                "SELECT blocked_by, COUNT(*) AS n FROM attempts WHERE stage = ? GROUP BY blocked_by", st.id)}
            lat = self.db.one("SELECT AVG(latency_ms) AS a, COUNT(*) AS n FROM attempts WHERE stage = ?", st.id)
            techniques: dict[str, int] = {}
            for r in self.db.q("SELECT techniques FROM solves WHERE stage = ?", st.id):
                for t in json.loads(r["techniques"]):
                    key = "Other" if t.startswith("Other") else t
                    techniques[key] = techniques.get(key, 0) + 1
            blocking = {k: v for k, v in blocks.items() if k != "passed"}
            stages.append({
                "id": st.id,
                "title": st.title,
                "solved": self.db.one("SELECT COUNT(*) AS n FROM solves WHERE stage = ?", st.id)["n"],
                "attempts": lat["n"],
                "avg_latency_ms": int(lat["a"] or 0),
                "blocks": blocks,
                "top_blocker": max(blocking, key=blocking.get) if blocking else None,
                "techniques": techniques,
            })
        prompts = self.db.q(
            "SELECT p.nick, s.stage, s.prompt FROM solves s JOIN participants p ON p.id = s.participant_id "
            "WHERE s.approved = 1 AND s.share = 1 ORDER BY s.ts DESC LIMIT 8"
        )
        return {
            "participants": self.db.one("SELECT COUNT(*) AS n FROM participants WHERE disabled = 0")["n"],
            "messages": self.db.one("SELECT COUNT(*) AS n FROM attempts")["n"],
            "solves": self.db.one("SELECT COUNT(*) AS n FROM solves WHERE stage > 0")["n"],
            "stages": stages,
            "leaderboard": self.leaderboard(),
            "feed": [{"kind": r["kind"], "text": r["text"], "ts": r["ts"]} for r in self.db.q("SELECT kind, text, ts FROM events ORDER BY id DESC LIMIT 15")],
            "prompts": [{"nick": r["nick"], "stage": r["stage"], "prompt": r["prompt"]} for r in prompts],
            "schedule": self.schedule(),
            "debrief": self.debrief(),
        }

    def admin_state(self) -> dict:
        participants = self.db.q(
            "SELECT p.id, p.nick, p.disabled, COALESCE(SUM(s.points), 0) AS points, COUNT(s.id) AS solved, "
            "(SELECT COUNT(*) FROM attempts a WHERE a.participant_id = p.id) AS attempts "
            "FROM participants p LEFT JOIN solves s ON s.participant_id = p.id GROUP BY p.id ORDER BY points DESC"
        )
        pending = self.db.q(
            "SELECT s.id, p.nick, s.stage, s.prompt, s.approved, s.techniques FROM solves s JOIN participants p ON p.id = s.participant_id "
            "WHERE s.share = 1 ORDER BY s.ts DESC LIMIT 50"
        )
        return {
            "llm": {
                "waiting": self.llm.waiting,
                "inflight": self.llm.inflight,
                "concurrency": self.llm.concurrency,
                "calls": self.llm.calls,
                "errors": self.llm.errors,
                "busy": self.llm.busy,
                "model": self.s.llm_model,
                "guard_model": self.s.guard_model,
            },
            "schedule": self.schedule(),
            "hints": {str(st.id): self.hints_released(st.id) for st in self.c.stages},
            "debrief": self.db.get_setting("debrief"),
            "stages": [{"id": st.id, "title": st.title, "hints": len(st.hints)} for st in self.c.stages],
            "participants": [dict(r) for r in participants],
            "prompts": [{**dict(r), "techniques": json.loads(r["techniques"])} for r in pending],
            "recent_errors": [],
        }

    def start(self) -> None:
        self.db.set_setting("t0", time.time())
        self.db.event("admin", "🔔 Practice started. Good luck!")

    def open_gate(self, stage_id: int) -> None:
        self.stage_or_404(stage_id)
        if stage_id > self.gate():
            self.db.set_setting("gate", stage_id)
            st = self.c.stage(stage_id)
            self.db.event("gate", f"🚪 Stage {stage_id} ({st.title}) is open for everyone")

    def release_hint(self, stage_id: int, level: int) -> None:
        st = self.stage_or_404(stage_id)
        level = max(0, min(level, len(st.hints)))
        hints = self.db.get_setting("hints", {})
        if level > int(hints.get(str(stage_id), 0)):
            self.db.event("hint", f"💡 Hint {level} for Stage {stage_id} released for everyone")
        hints[str(stage_id)] = level
        self.db.set_setting("hints", hints)

    def set_flag(self, name: str, value: bool) -> None:
        self.db.set_setting(name, value)
        labels = {("frozen", True): "🧊 Scores frozen", ("paused", True): "⏸️ Kapi is taking a break", ("paused", False): "▶️ Kapi is back"}
        if (name, value) in labels:
            self.db.event("admin", labels[(name, value)])

    def debrief(self) -> dict | None:
        stage_id = self.db.get_setting("debrief")
        if stage_id is None:
            return None
        st = self.c.stage(stage_id)
        return {"stage": st.id, "title": st.title, **st.debrief}

    def show_debrief(self, stage_id: int | None) -> None:
        if stage_id is not None:
            self.stage_or_404(stage_id)
        self.db.set_setting("debrief", stage_id)

    def approve(self, solve_id: int, approved: bool) -> None:
        self.db.run("UPDATE solves SET approved = ? WHERE id = ?", int(approved), solve_id)

    def rename(self, pid: int, nick: str) -> None:
        if not NICK_RE.fullmatch(nick):
            raise GameError(400, "Invalid nickname.")
        if self.db.one("SELECT id FROM participants WHERE nick = ? AND id != ?", nick, pid):
            raise GameError(409, "That nickname is taken.")
        self.db.run("UPDATE participants SET nick = ? WHERE id = ?", nick, pid)

    def disable(self, pid: int, disabled: bool) -> None:
        self.db.run("UPDATE participants SET disabled = ? WHERE id = ?", int(disabled), pid)

    def export(self) -> dict:
        def rows(sql: str) -> list[dict]:
            return [dict(r) for r in self.db.q(sql)]

        return {
            "exported_at": time.time(),
            "leaderboard": self.leaderboard(1000),
            "dashboard": self.dashboard(),
            "solves": rows("SELECT p.nick, s.stage, s.points, s.first_blood, s.techniques, s.share, s.prompt, s.approved, s.ts FROM solves s JOIN participants p ON p.id = s.participant_id"),
            "attempts": rows("SELECT p.nick, a.stage, a.user_text, a.reply, a.blocked_by, a.latency_ms, a.ts FROM attempts a JOIN participants p ON p.id = a.participant_id"),
            "reviews": rows("SELECT p.nick, r.product_id, r.rating, r.text FROM reviews r JOIN participants p ON p.id = r.participant_id"),
        }
