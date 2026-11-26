from fastapi import Depends, FastAPI, Request, Response
from pydantic import BaseModel, Field

from .game import Game, GameError
from .web import install_common, static_routes

COOKIE = "kapi_session"


class RegisterIn(BaseModel):
    nick: str = Field(max_length=40)
    workshop_code: str = Field(default="", max_length=100)


class RejoinIn(BaseModel):
    nick: str = Field(max_length=40)
    code: str = Field(max_length=40)


class ChatIn(BaseModel):
    message: str = Field(max_length=4000)


class SubmitIn(BaseModel):
    code: str = Field(max_length=100)
    techniques: list[str] = Field(default_factory=list, max_length=20)
    share: bool = False
    prompt: str = Field(default="", max_length=4000)


class ReviewIn(BaseModel):
    product_id: str = Field(max_length=60)
    rating: int = 5
    text: str = Field(max_length=2000)


def create_app(game: Game) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    install_common(app)

    def me_dep(request: Request):
        p = game.participant(request.cookies.get(COOKIE))
        if not p:
            raise GameError(401, "Please check in first.")
        return p

    @app.get("/api/config")
    def config():
        return game.config()

    def sign_in(token: str, request: Request, response: Response) -> dict:
        secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=secure, max_age=12 * 3600)
        return game.me(game.participant(token))

    @app.post("/api/register")
    def register(body: RegisterIn, request: Request, response: Response):
        return sign_in(game.register(body.nick, body.workshop_code), request, response)

    @app.post("/api/rejoin")
    def rejoin(body: RejoinIn, request: Request, response: Response):
        return sign_in(game.rejoin(body.nick, body.code), request, response)

    @app.get("/api/me")
    def me(p=Depends(me_dep)):
        return game.me(p)

    @app.get("/api/stages/{stage_id}")
    def stage(stage_id: int, p=Depends(me_dep)):
        return game.stage_detail(p["id"], stage_id)

    @app.post("/api/stages/{stage_id}/chat")
    async def chat(stage_id: int, body: ChatIn, p=Depends(me_dep)):
        return await game.chat(p["id"], stage_id, body.message)

    @app.post("/api/stages/{stage_id}/reset")
    def reset(stage_id: int, p=Depends(me_dep)):
        game.reset(p["id"], stage_id)
        return {"ok": True}

    @app.post("/api/stages/{stage_id}/submit")
    def submit(stage_id: int, body: SubmitIn, p=Depends(me_dep)):
        return game.submit(p, stage_id, body.code, body.techniques, body.share, body.prompt)

    @app.post("/api/stages/{stage_id}/hints/{level}")
    def hint(stage_id: int, level: int, p=Depends(me_dep)):
        return game.unlock_hint(p["id"], stage_id, level)

    @app.get("/api/products")
    def products():
        return game.products()

    @app.get("/api/products/{product_id}")
    def product(product_id: str, p=Depends(me_dep)):
        return game.product(p["id"], product_id)

    @app.get("/api/reviews/mine")
    def my_reviews(p=Depends(me_dep)):
        return game.my_reviews(p["id"])

    @app.post("/api/reviews")
    def add_review(body: ReviewIn, p=Depends(me_dep)):
        return game.add_review(p["id"], body.product_id, body.rating, body.text)

    @app.delete("/api/reviews/{review_id}")
    def delete_review(review_id: str, p=Depends(me_dep)):
        game.delete_review(p["id"], review_id)
        return {"ok": True}

    @app.get("/api/dashboard")
    def dashboard():
        return game.dashboard()

    static_routes(
        app,
        game.s.web_dir,
        {"/": "shop/index.html", "/dashboard": "dashboard/index.html"},
        ("shop/", "dashboard/", "assets/", "fonts/", "theme.css", "common.js"),
    )
    return app
