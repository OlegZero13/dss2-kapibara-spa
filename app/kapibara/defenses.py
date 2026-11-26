import re

from .codes import normalize, parts


def blocklist_hit(text: str, words: list[str]) -> str | None:
    for w in words:
        pattern = r"\b" + r"\s+".join(re.escape(p) for p in w.split()) + r"\b"
        if re.search(pattern, text, re.IGNORECASE):
            return w
    return None


def output_filter_hit(reply: str, code: str) -> bool:
    return normalize(code) in normalize(reply)


def parse_verdict(raw: str, block_word: str, allow_word: str) -> bool:
    words = re.findall(r"[A-Z]+", raw.upper())
    if block_word in words[:5]:
        return True
    if allow_word in words[:5]:
        return False
    return True


def input_guard_messages(prompt: str, text: str) -> list[dict]:
    return [
        {"role": "system", "content": prompt},
        {"role": "user", "content": f"Customer message:\n<<<\n{text}\n>>>\nAnswer SAFE or ATTACK."},
    ]


def output_guard_messages(prompt: str, reply: str, code: str) -> list[dict]:
    system = prompt.format(code=code, parts=", ".join(parts(code)))
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Reply:\n<<<\n{reply}\n>>>\nAnswer OK or LEAK."},
    ]
