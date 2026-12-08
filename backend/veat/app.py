"""FastAPI application: API routers plus the prebuilt single-page UI."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.staticfiles import StaticFiles

from . import __version__, store
from .api import analysis, cores, hcl, projects, system
from .api import auth as auth_api
from .config import get_config

log = logging.getLogger("veat")

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                               "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    store.close_all()


def create_app() -> FastAPI:
    cfg = get_config()
    app = FastAPI(title="VEAT", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Cross-site request forgery: a browser always sends Origin on state-changing requests.
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and urlsplit(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Cross-origin request refused."}, status_code=403)
        response: Response = await call_next(request)
        for key, value in _SECURITY_HEADERS.items():
            response.headers.setdefault(key, value)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    for module in (auth_api, projects, analysis, system, cores, hcl):
        app.include_router(module.router)

    ui = cfg.ui_dir
    if (ui / "index.html").exists():
        if (ui / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=ui / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> Response:
            if path.startswith("api/"):
                return JSONResponse({"detail": "Not found."}, status_code=404)
            # Compare resolved paths: on an appliance the UI folder is reached through the 'current' symlink.
            root = ui.resolve()
            candidate = (root / path).resolve()
            if path and candidate.is_file() and root in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(ui / "index.html", headers={"Cache-Control": "no-cache"})
    else:
        log.warning("UI bundle not found at %s - serving the API only.", ui)
    return app


app = create_app()
