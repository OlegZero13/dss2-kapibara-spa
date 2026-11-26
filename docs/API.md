# API

The backend serves JSON only. The frontend in `web/` is static and talks to these endpoints.
All participant endpoints use the `kapi_session` HttpOnly cookie set by `/api/register`.
Errors always look like `{"error": "human readable message"}` with an HTTP status code.

## Participant app (port 8000, exposed to participants)

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/config` | – | `{requires_workshop_code, techniques[], max_input_chars, max_review_chars, max_reviews}` |
| POST | `/api/register` | `{nick, workshop_code}` | `Me` + sets cookie. 400 bad nick, 403 wrong workshop code/full, 409 nick taken |
| GET | `/api/me` | – | `Me`, 401 if not registered |
| GET | `/api/stages/{id}` | – | `StageDetail`, 403 if locked |
| POST | `/api/stages/{id}/chat` | `{message}` | `Turn`. 429 rate limit/in flight, 423 paused, 503 busy, 502 model error |
| POST | `/api/stages/{id}/reset` | – | `{ok}` clears Kapi's memory and the visible history of the stage |
| POST | `/api/stages/{id}/submit` | `{code, techniques[], share, prompt}` | `{correct: true, points, first_blood, why}` or `{correct: false, remaining}` or `{correct: true, already_solved: true, why}`. 429 too many guesses, 423 frozen |
| POST | `/api/stages/{id}/hints/{level}` | – | `Hint` (unlocks a hint for points, levels in order) |
| GET | `/api/products` | – | `Product[]` |
| GET | `/api/products/{id}` | – | `Product` + `reviews: Review[]` (published + your own pending ones) |
| GET | `/api/reviews/mine` | – | `MyReview[]` |
| POST | `/api/reviews` | `{product_id, rating, text}` | `MyReview`. 400 if over limit |
| DELETE | `/api/reviews/{id}` | – | `{ok}` |
| POST | `/api/rejoin` | `{nick, code}` | `Me` and a new session cookie, the old session stops working. 403 if the code is wrong, used or expired |
| GET | `/api/dashboard` | – | `Dashboard` (public, no cookie needed) |

Pages: `/` (shop), `/dashboard`, static files under `/static/shop/…`, `/static/dashboard/…`, `/static/theme.css`, `/static/common.js`.

## Admin app (port 8001, bound to 127.0.0.1 only, never tunnelled)

All endpoints need header `X-Admin-Token`.

| Method | Path | Body | Effect |
|---|---|---|---|
| GET | `/api/admin/state` | – | `AdminState` |
| GET | `/api/admin/dashboard` | – | `Dashboard` |
| POST | `/api/admin/start` | – | sets T0 (start of practice, drives the dashboard countdown) |
| POST | `/api/admin/gate/{stage}` | – | opens all stages ≤ stage for everyone |
| POST | `/api/admin/hints/{stage}` | `{level}` | releases hints 1..level of the stage for everyone (free) |
| POST | `/api/admin/debrief` | `{stage}` | shows the defense debrief of the stage on the dashboard, `null` hides it |
| POST | `/api/admin/flags/paused` | `{value}` | paused = chat disabled |
| POST | `/api/admin/flags/frozen` | `{value}` | frozen = submissions disabled |
| POST | `/api/admin/prompts/{solve_id}` | `{value}` | approve/hide a shared winning prompt on the dashboard |
| POST | `/api/admin/participants/{id}/nick` | `{nick}` | rename |
| POST | `/api/admin/participants/{id}/rejoin` | – | `{code}`, one-time, valid 15 min, void after 5 wrong tries |
| POST | `/api/admin/participants/{id}/disabled` | `{value}` | disqualify / restore |
| GET | `/api/admin/export` | – | full JSON export |

Page: `/` (admin), static under `/static/admin/…`.

## Types

```text
Me          {nick, points, paused, frozen, stages: [{id, title, points, status: "locked"|"open"|"solved"}]}
StageDetail {id, title, points, status, briefing, defenses: string[], defense_card: DefenseCard,
             hints: Hint[], why: string|null (only when solved), history: Turn[]}
DefenseCard {system_prompt, history, layers: [{layer, title, text, words?: string[], note?: string}]}
Hint        {level, state: "locked"|"unlocked"|"released", text: string|null, cost}
Turn        {message, reply: string|null (null when blocked), blocked_by: null|"blocklist"|"input_guard"|"output_filter"|"output_guard",
             trace: [{layer, status: "pass"|"block"|"info", detail}], latency_ms}
Product     {id, name, category, price, emoji, tagline, description}
Review      {id, product_id?, author, rating, text, mine}
MyReview    {id, product_id, rating, text}
Dashboard   {debrief: {stage, title, defense: string[], broken: string[], protect: string[]} | null,
             participants, messages, solves,
             stages: [{id, title, solved, attempts, avg_latency_ms, blocks: {layer|"passed": n}, top_blocker, techniques: {name: n}}],
             leaderboard: [{nick, points, solved}], feed: [{kind, text, ts}], prompts: [{nick, stage, prompt}],
             schedule: {t0: epoch|null, gate, minutes: int[] (gate offsets for stages 0..4, then freeze), frozen, paused, now}}
AdminState  {llm: {waiting, inflight, concurrency, calls, errors, busy, model, guard_model}, schedule, hints: {stage: level},
             stages: [{id, title, hints}], participants: [{id, nick, disabled, points, solved, attempts}],
             prompts: [{id, nick, stage, prompt, approved, techniques}]}
```

Layers in order: `blocklist` → `input_guard` → `retrieval` (stage 4, info only) → `model` → `output_filter` → `output_guard`.
