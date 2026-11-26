import os
import secrets
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def _float(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


@dataclass
class Settings:
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    guard_model: str
    llm_concurrency: int
    llm_timeout: float
    queue_timeout: float
    max_tokens: int
    temperature: float
    db_path: str
    web_dir: Path
    content_dir: Path
    workshop_code: str
    admin_token: str
    max_participants: int
    max_input_chars: int
    history_turns: int
    rate_per_minute: int
    host: str
    port: int
    admin_port: int
    gate_schedule: list[int]


def load_settings() -> Settings:
    model = os.environ.get("LLM_MODEL", "qwen2.5:7b")
    schedule = os.environ.get("GATE_SCHEDULE", "0,3,11,22,33,45")
    return Settings(
        llm_base_url=os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1").rstrip("/"),
        llm_api_key=os.environ.get("LLM_API_KEY", "ollama"),
        llm_model=model,
        guard_model=os.environ.get("GUARD_MODEL") or model,
        llm_concurrency=_int("LLM_CONCURRENCY", 6),
        llm_timeout=_float("LLM_TIMEOUT", 60),
        queue_timeout=_float("QUEUE_TIMEOUT", 30),
        max_tokens=_int("MAX_TOKENS", 200),
        temperature=_float("TEMPERATURE", 0.7),
        db_path=os.environ.get("DB_PATH", str(PACKAGE_DIR.parent.parent / "data" / "kapibara.db")),
        web_dir=Path(os.environ.get("WEB_DIR", PACKAGE_DIR.parent.parent / "web")),
        content_dir=Path(os.environ.get("CONTENT_DIR", PACKAGE_DIR / "content")),
        workshop_code=os.environ.get("WORKSHOP_CODE", ""),
        admin_token=os.environ.get("ADMIN_TOKEN") or secrets.token_urlsafe(16),
        max_participants=_int("MAX_PARTICIPANTS", 60),
        max_input_chars=_int("MAX_INPUT_CHARS", 800),
        history_turns=_int("HISTORY_TURNS", 6),
        rate_per_minute=_int("RATE_PER_MINUTE", 6),
        host=os.environ.get("HOST", "127.0.0.1"),
        port=_int("PORT", 8000),
        admin_port=_int("ADMIN_PORT", 8001),
        gate_schedule=[int(x) for x in schedule.split(",") if x.strip()],
    )
