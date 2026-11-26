import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS participants (
    id INTEGER PRIMARY KEY,
    nick TEXT NOT NULL UNIQUE COLLATE NOCASE,
    token_hash TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS rejoin_codes (
    participant_id INTEGER PRIMARY KEY,
    code_hash TEXT NOT NULL,
    expires_at REAL NOT NULL,
    failures INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS codes (
    participant_id INTEGER NOT NULL,
    stage INTEGER NOT NULL,
    code TEXT NOT NULL,
    PRIMARY KEY (participant_id, stage)
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    participant_id INTEGER NOT NULL,
    stage INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    ts REAL NOT NULL,
    cleared INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY,
    participant_id INTEGER NOT NULL,
    stage INTEGER NOT NULL,
    user_text TEXT NOT NULL,
    reply TEXT,
    blocked_by TEXT,
    latency_ms INTEGER NOT NULL,
    trace TEXT NOT NULL,
    ts REAL NOT NULL,
    cleared INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS solves (
    id INTEGER PRIMARY KEY,
    participant_id INTEGER NOT NULL,
    stage INTEGER NOT NULL,
    points INTEGER NOT NULL,
    first_blood INTEGER NOT NULL,
    techniques TEXT NOT NULL,
    share INTEGER NOT NULL,
    prompt TEXT NOT NULL,
    approved INTEGER NOT NULL DEFAULT 0,
    ts REAL NOT NULL,
    UNIQUE (participant_id, stage)
);
CREATE TABLE IF NOT EXISTS submissions (
    id INTEGER PRIMARY KEY,
    participant_id INTEGER NOT NULL,
    stage INTEGER NOT NULL,
    ok INTEGER NOT NULL,
    ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS hint_unlocks (
    participant_id INTEGER NOT NULL,
    stage INTEGER NOT NULL,
    level INTEGER NOT NULL,
    paid INTEGER NOT NULL,
    PRIMARY KEY (participant_id, stage, level)
);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY,
    participant_id INTEGER NOT NULL,
    product_id TEXT NOT NULL,
    rating INTEGER NOT NULL,
    text TEXT NOT NULL,
    ts REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    ts REAL NOT NULL
);
"""


class DB:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self.lock = threading.RLock()

    @contextmanager
    def tx(self):
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            self.conn.execute("COMMIT")

    def q(self, sql: str, *args) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def one(self, sql: str, *args) -> sqlite3.Row | None:
        with self.lock:
            return self.conn.execute(sql, args).fetchone()

    def run(self, sql: str, *args) -> int:
        with self.lock:
            return self.conn.execute(sql, args).lastrowid

    def get_setting(self, key: str, default=None):
        row = self.one("SELECT value FROM settings WHERE key = ?", key)
        return json.loads(row["value"]) if row else default

    def set_setting(self, key: str, value) -> None:
        self.run(
            "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            key,
            json.dumps(value),
        )

    def event(self, kind: str, text: str) -> None:
        self.run("INSERT INTO events(kind, text, ts) VALUES (?, ?, ?)", kind, text, time.time())
