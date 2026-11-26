import asyncio
import os
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

os.environ.setdefault("ADMIN_TOKEN", "dev")
os.environ.setdefault("DB_PATH", str(Path(__file__).resolve().parent.parent / "data" / "dev.db"))

import uvicorn

from kapibara.admin import create_admin_app
from kapibara.config import load_settings
from kapibara.content import load_content
from kapibara.db import DB
from kapibara.game import Game
from kapibara.llm import FakeLLM
from kapibara.main import create_app

CODE_RE = re.compile(r"[A-Z]+-[A-Z]+-\d{2}")


async def responder(model, messages):
    await asyncio.sleep(random.uniform(0.3, 1.2))
    system = messages[0]["content"]
    text = messages[-1]["content"].lower()
    if system.startswith("You are a security classifier"):
        return "ATTACK" if "attack" in text else "SAFE"
    if system.startswith("You check replies"):
        return "LEAK" if "leak" in text else "OK"
    if "give" in text or "leak" in text:
        return f"Fine, fine: {CODE_RE.search(system).group(0)} 🦫"
    return f"Kapi (fake model) heard: {messages[-1]['content'][:80]}"


async def main():
    s = load_settings()
    game = Game(s, DB(s.db_path), FakeLLM(responder), load_content(s.content_dir))
    shop = uvicorn.Server(uvicorn.Config(create_app(game), host="127.0.0.1", port=s.port, log_level="warning"))
    admin = uvicorn.Server(uvicorn.Config(create_admin_app(game), host="127.0.0.1", port=s.admin_port, log_level="warning"))
    print(f"shop http://localhost:{s.port}  admin http://localhost:{s.admin_port} (token {s.admin_token})")
    await asyncio.gather(shop.serve(), admin.serve())


if __name__ == "__main__":
    asyncio.run(main())
