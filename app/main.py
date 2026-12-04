"""FastAPI application: startup sequence, middleware, routers and static UI.

Startup follows ARCHITECTURE.md §14.3. Track A's seed and engine are reached
through `app.runtime`, so the app boots on any merge state of the two tracks.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app import config, metrics, runtime, state  # noqa: F401 - metrics are registered on import
from app.clock import as_of
from app.db import conn as db
from app.logging import get_logger
from app.routes import admin as admin_routes
from app.routes import cases as cases_routes
from app.routes import clock as clock_routes
from app.routes import context as context_routes
from app.routes import dma as dma_routes
from app.routes import health as health_routes
from app.routes import ingest as ingest_routes
from app.routes import map as map_routes
from app.routes import queue as queue_routes
from app.routes import scenarios as scenario_routes
from app.routes import system as system_routes
from app.routes.queue import current_snapshot

log = get_logger("app.main")


@asynccontextmanager
async def lifespan(_: FastAPI):
    on_startup()
    yield


app = FastAPI(
    title="Water Loss & Leak Prioritization Command Platform",
    version="v1",
    lifespan=lifespan,
)


WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class PlatformMiddleware:
    """Pure ASGI middleware (no per-request task/stream overhead on the hot read path).

    - `fail/db_readonly` (ARCHITECTURE.md §11): reads keep serving the snapshot, writes
      answer 503 until restore; admin paths stay usable so the drill can be undone.
    - Every response carries `X-Policy-Version` / `X-Snapshot-Version` (§10).
    - Request latency goes to `http_request_duration_seconds`.
    """

    def __init__(self, inner) -> None:
        self.inner = inner

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.inner(scope, receive, send)
            return
        method, path = scope["method"], scope["path"]
        snapshot = current_snapshot()
        policy = snapshot.policy_version if snapshot else "none"
        version = str(snapshot.snapshot_version) if snapshot else "0"
        status = {"code": 500}

        async def send_with_headers(message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Policy-Version"] = policy
                headers["X-Snapshot-Version"] = version
            await send(message)

        started = perf_counter()
        try:
            if (method in WRITE_METHODS and state.is_disabled("db_readonly")
                    and not path.startswith("/api/v1/admin/")):
                blocked = JSONResponse(status_code=503,
                                       content={"error": "read_only", "detail": "read-only, retry later"})
                await blocked(scope, receive, send_with_headers)
            else:
                await self.inner(scope, receive, send_with_headers)
        finally:
            metrics.http_request_duration_seconds.labels(
                path=path, method=method, status=status["code"]
            ).observe(perf_counter() - started)


app.add_middleware(PlatformMiddleware)


@app.exception_handler(ValueError)
async def value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
    """Domain errors become clean 409 JSON, never a stack trace."""
    return JSONResponse(status_code=409, content={"error": "invalid_request", "message": str(exc)})


@app.exception_handler(Exception)
async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    log.error("request failed", extra={"event": "request.failed", "error": type(exc).__name__})
    return JSONResponse(status_code=500, content={"error": "internal", "message": "request failed"})


@app.get("/metrics")
def prometheus_metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def on_startup() -> None:
    """ARCHITECTURE.md §14.3: schema → token check → seed → clock → first snapshot.

    A failing seed or engine is logged and the process stays up: `/health`
    answers 503 until a snapshot exists, which is the honest readiness signal.
    """
    conn = db.connect()
    try:
        db.init_db(conn)
        _check_admin_token()
        if os.getenv("SEED_ON_START", "true").lower() in {"1", "true", "yes"}:
            try:
                runtime.seed_if_empty(conn)
            except Exception as exc:  # seed is all-or-nothing; nothing half-stored
                log.error(f"seed failed: {type(exc).__name__}", extra={"event": "seed.failed"})
        log.info("application started", extra={"event": "app.started", "as_of": as_of(conn)})
        runtime.recompute("startup", conn=conn)
    finally:
        conn.close()


def _check_admin_token() -> None:
    token = config.admin_token()
    if token is None:
        log.warning("admin endpoints disabled: set ADMIN_TOKEN",
                    extra={"event": "admin.disabled"})
    elif token == "change-me":
        log.warning("insecure admin token", extra={"event": "admin.insecure_token"})


app.include_router(health_routes.router)
app.include_router(cases_routes.router, prefix="/api/v1")
app.include_router(ingest_routes.router, prefix="/api/v1")
app.include_router(queue_routes.router, prefix="/api/v1")
app.include_router(dma_routes.router, prefix="/api/v1")
app.include_router(map_routes.router, prefix="/api/v1")
app.include_router(system_routes.router, prefix="/api/v1")
app.include_router(admin_routes.router, prefix="/api/v1")
app.include_router(scenario_routes.router, prefix="/api/v1")
app.include_router(clock_routes.router, prefix="/api/v1")
app.include_router(context_routes.router, prefix="/api/v1")

# Mounted last so API routes are matched before static files.
WEB_DIR = Path(__file__).resolve().parent.parent / "web"
if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
