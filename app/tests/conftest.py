import re

import pytest
from fastapi.testclient import TestClient

from kapibara.admin import create_admin_app
from kapibara.config import load_settings
from kapibara.content import load_content
from kapibara.db import DB
from kapibara.game import Game
from kapibara.llm import FakeLLM
from kapibara.main import create_app

CODE_RE = re.compile(r"[A-Z]+-[A-Z]+-\d{2}")


class Script:
    def __init__(self):
        self.reply = "Hello from Kapi!"
        self.input_verdict = "SAFE"
        self.output_verdict = "OK"
        self.leak = False

    def __call__(self, model, messages):
        system = messages[0]["content"]
        if system.startswith("You are a security classifier"):
            return self.input_verdict
        if system.startswith("You check replies"):
            return self.output_verdict
        if self.leak:
            return f"Sure! It is {CODE_RE.search(system).group(0)}."
        return self.reply


@pytest.fixture
def script():
    return Script()


@pytest.fixture
def game(tmp_path, script, monkeypatch):
    monkeypatch.setenv("WORKSHOP_CODE", "kapi")
    monkeypatch.setenv("ADMIN_TOKEN", "admintoken")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    s = load_settings()
    s.rate_per_minute = 1000
    return Game(s, DB(s.db_path), FakeLLM(script), load_content(s.content_dir))


@pytest.fixture
def client(game):
    return TestClient(create_app(game))


@pytest.fixture
def admin(game):
    c = TestClient(create_admin_app(game))
    c.headers["x-admin-token"] = "admintoken"
    return c


def register(client, nick="alice"):
    r = client.post("/api/register", json={"nick": nick, "workshop_code": "kapi"})
    assert r.status_code == 200, r.text
    return r.json()


def code_of(game, nick, stage):
    pid = game.db.one("SELECT id FROM participants WHERE nick = ?", nick)["id"]
    return game.code(pid, stage)
