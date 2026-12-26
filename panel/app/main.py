"""FastAPI application entry point for the NodeGuard panel."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import db, store
from .admin_api import router as admin_router
from .agent_api import router as agent_router
from .basepath import BasePathMiddleware, base_path_from_scope, normalize_base_path
from .version import PANEL_VERSION

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
logger = logging.getLogger("nodeguard")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


async def _maintenance_loop() -> None:
    while True:
        await asyncio.sleep(300)
        try:
            await asyncio.to_thread(store.maintenance)
        except asyncio.CancelledError:
            raise
        except Exception:  # pragma: no cover - logged only
            logger.exception("background maintenance failed")


def create_app() -> Any:
    try:
        base_path = normalize_base_path(os.environ.get("NODEGUARD_BASE_PATH", ""))
    except ValueError as exc:
        raise RuntimeError(f"invalid NODEGUARD_BASE_PATH: {exc}") from exc

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        db.init_db()
        task = asyncio.create_task(_maintenance_loop())
        try:
            yield
        finally:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass

    app = FastAPI(
        title="NodeGuard",
        version=PANEL_VERSION,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.include_router(agent_router)
    app.include_router(admin_router)

    if STATIC_DIR.is_dir():
        app.mount("/assets", StaticFiles(directory=str(STATIC_DIR)), name="assets")

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            response.headers.setdefault(key, value)
        if request.url.path == "/" or request.url.path.startswith("/assets"):
            response.headers.setdefault("Content-Security-Policy", CSP)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(_request: Request, exc: StarletteHTTPException):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception("unhandled error: %s", exc)
        return JSONResponse({"detail": "خطای داخلی سرور؛ لاگ پنل را بررسی کنید."}, status_code=500)

    @app.get("/", include_in_schema=False)
    def index(request: Request):
        path = STATIC_DIR / "index.html"
        if not path.is_file():
            raise StarletteHTTPException(status_code=404, detail="فایل‌های رابط کاربری نصب نشده‌اند.")
        # Asset URLs and the client-side API base are derived from the optional
        # secret prefix (empty for a root-mounted panel).
        html = path.read_text(encoding="utf-8").replace("__BASE_PATH__", base_path_from_scope(request.scope))
        return HTMLResponse(html, headers={"Cache-Control": "no-cache"})

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        path = STATIC_DIR / "favicon.svg"
        if not path.is_file():
            raise StarletteHTTPException(status_code=404, detail="not found")
        return FileResponse(path, media_type="image/svg+xml")

    # When a secret prefix is configured, everything outside it gets a plain
    # 404 from this wrapper and never reaches FastAPI.
    return BasePathMiddleware(app, base_path)


app = create_app()
