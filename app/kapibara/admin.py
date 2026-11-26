import hmac

from fastapi import Depends, FastAPI, Request
from pydantic import BaseModel, Field

from .game import Game, GameError
from .web import install_common, static_routes


class FlagIn(BaseModel):
    value: bool


class LevelIn(BaseModel):
    level: int


class DebriefIn(BaseModel):
    stage: int | None = None


class NickIn(BaseModel):
    nick: str = Field(max_length=40)


def create_admin_app(game: Game) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    install_common(app)

    def auth(request: Request):
        token = request.headers.get("x-admin-token", "")
        if not hmac.compare_digest(token.encode(), game.s.admin_token.encode()):
            raise GameError(401, "Admin token required.")

    api = "/api/admin"

    @app.get(f"{api}/state", dependencies=[Depends(auth)])
    def state():
        return game.admin_state()

    @app.post(f"{api}/start", dependencies=[Depends(auth)])
    def start():
        game.start()
        return {"ok": True}

    @app.post(f"{api}/gate/{{stage_id}}", dependencies=[Depends(auth)])
    def gate(stage_id: int):
        game.open_gate(stage_id)
        return {"ok": True}

    @app.post(f"{api}/hints/{{stage_id}}", dependencies=[Depends(auth)])
    def hints(stage_id: int, body: LevelIn):
        game.release_hint(stage_id, body.level)
        return {"ok": True}

    @app.post(f"{api}/debrief", dependencies=[Depends(auth)])
    def debrief(body: DebriefIn):
        game.show_debrief(body.stage)
        return {"ok": True}

    @app.post(f"{api}/flags/{{name}}", dependencies=[Depends(auth)])
    def flag(name: str, body: FlagIn):
        if name not in ("paused", "frozen"):
            raise GameError(404, "Unknown flag.")
        game.set_flag(name, body.value)
        return {"ok": True}

    @app.post(f"{api}/prompts/{{solve_id}}", dependencies=[Depends(auth)])
    def approve(solve_id: int, body: FlagIn):
        game.approve(solve_id, body.value)
        return {"ok": True}

    @app.post(f"{api}/participants/{{pid}}/nick", dependencies=[Depends(auth)])
    def rename(pid: int, body: NickIn):
        game.rename(pid, body.nick)
        return {"ok": True}

    @app.post(f"{api}/participants/{{pid}}/rejoin", dependencies=[Depends(auth)])
    def rejoin(pid: int):
        return {"code": game.create_rejoin_code(pid)}

    @app.post(f"{api}/participants/{{pid}}/disabled", dependencies=[Depends(auth)])
    def disable(pid: int, body: FlagIn):
        game.disable(pid, body.value)
        return {"ok": True}

    @app.get(f"{api}/export", dependencies=[Depends(auth)])
    def export():
        return game.export()

    @app.get(f"{api}/dashboard", dependencies=[Depends(auth)])
    def dashboard():
        return game.dashboard()

    static_routes(app, game.s.web_dir, {"/": "admin/index.html"}, ("admin/", "assets/", "fonts/", "theme.css", "common.js"))
    return app
