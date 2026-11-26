import asyncio
import logging
import os

import uvicorn

from .admin import create_admin_app
from .config import load_settings
from .content import load_content
from .db import DB
from .game import Game
from .llm import LLM
from .main import create_app

log = logging.getLogger("kapibara")


async def warm_up(game: Game) -> None:
    for attempt in range(30):
        try:
            await game.llm.complete(game.s.llm_model, [{"role": "user", "content": "Say hi."}], 5, 0.0)
            log.warning("Model %s is warm.", game.s.llm_model)
            return
        except Exception:
            await asyncio.sleep(5)
    log.warning("Model warm-up failed, continuing anyway.")


async def run() -> None:
    logging.basicConfig(level=logging.INFO)
    s = load_settings()
    llm = LLM(s.llm_base_url, s.llm_api_key, s.llm_timeout, s.llm_concurrency, s.queue_timeout)
    game = Game(s, DB(s.db_path), llm, load_content(s.content_dir))
    shop = uvicorn.Server(uvicorn.Config(create_app(game), host=s.host, port=s.port, proxy_headers=True, forwarded_allow_ips="*", access_log=False))
    admin = uvicorn.Server(uvicorn.Config(create_admin_app(game), host=s.host, port=s.admin_port, access_log=False))
    log.warning("Shop:  http://localhost:%s", s.port)
    shown = "set via ADMIN_TOKEN" if os.environ.get("ADMIN_TOKEN") else s.admin_token
    log.warning("Admin: http://localhost:%s  (token: %s)", s.admin_port, shown)
    asyncio.get_running_loop().create_task(warm_up(game))
    try:
        await asyncio.gather(shop.serve(), admin.serve())
    finally:
        await llm.aclose()


if __name__ == "__main__":
    asyncio.run(run())
