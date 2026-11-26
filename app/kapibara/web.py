import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware

from .game import GameError

MAX_BODY = 16 * 1024

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


class Hardening(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > MAX_BODY:
            return JSONResponse({"error": "Request too large."}, status_code=413)
        response: Response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response


def install_common(app: FastAPI) -> None:
    app.add_middleware(Hardening)

    @app.exception_handler(GameError)
    async def game_error(_: Request, exc: GameError):
        return JSONResponse({"error": exc.message}, status_code=exc.status)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        logging.getLogger("kapibara").exception("Unhandled error", exc_info=exc)
        return JSONResponse({"error": "Something went wrong."}, status_code=500)


def static_routes(app: FastAPI, web_dir: Path, pages: dict[str, str], prefixes: tuple[str, ...]) -> None:
    root = web_dir.resolve()

    def serve(rel: str):
        target = (root / rel).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            return JSONResponse({"error": "Not found."}, status_code=404)
        if not target.relative_to(root).as_posix().startswith(prefixes):
            return JSONResponse({"error": "Not found."}, status_code=404)
        return FileResponse(target)

    for route, rel in pages.items():
        app.add_api_route(route, lambda rel=rel: serve(rel), methods=["GET"], include_in_schema=False)

    @app.get("/static/{path:path}", include_in_schema=False)
    def static(path: str):
        return serve(path)
