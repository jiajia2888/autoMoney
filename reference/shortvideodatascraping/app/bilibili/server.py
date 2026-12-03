"""Standalone Bilibili workbench; importing does not start other collectors."""
from __future__ import annotations

import asyncio
import hmac
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.db import database
from app.security import cipher
from app.workbench import install_navigation
from .api import install


def create_app(db_url=None, data_dir=None, start_worker=None, client_factory=None):
    directory = Path(data_dir or os.getenv("CHANNELS_DATA_DIR", "data")).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    engine, factory = database(db_url or os.getenv("DATABASE_URL") or f"sqlite:///{directory / 'channels.db'}")
    encryption = cipher(directory)
    enabled = start_worker if start_worker is not None else os.getenv("CHANNELS_INLINE_WORKER", "1") != "0"

    @asynccontextmanager
    async def lifespan(app):
        runner = asyncio.create_task(module.worker.run()) if enabled else None
        try:
            yield
        finally:
            if runner:
                runner.cancel()
                with suppress(asyncio.CancelledError):
                    await runner
            await module.close()
            engine.dispose()

    app = FastAPI(title="集流 · B 站采集工作台", version="0.1.0", lifespan=lifespan)
    install_navigation(app)
    app.mount("/static", StaticFiles(directory=Path(__file__).resolve().parents[1] / "web"), name="static")
    module = install(app, engine, factory, encryption, directory, client_factory)
    app.state.factory, app.state.encryption = factory, encryption
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=os.getenv("CHANNELS_ALLOWED_HOSTS", "127.0.0.1,localhost,[::1],testserver").split(","))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return JSONResponse({"detail": [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]}, status_code=422)

    @app.middleware("http")
    async def access(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            configured = os.getenv("CHANNELS_ADMIN_TOKEN", "")
            supplied = request.headers.get("authorization", "").removeprefix("Bearer ")
            if configured and not hmac.compare_digest(configured.encode(), supplied.encode()):
                return JSONResponse({"detail": "请输入工作台访问令牌"}, status_code=401)
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                if request.headers.get("x-requested-with") != "channels-console":
                    return JSONResponse({"detail": "缺少工作台请求标识"}, status_code=403)
                origin = request.headers.get("origin")
                if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
                    return JSONResponse({"detail": "不允许跨站修改工作台数据"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"], response.headers["Referrer-Policy"] = "nosniff", "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/healthz")
    def health():
        return {"status": "ok", "platform": "bilibili"}

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/bilibili")

    return app
