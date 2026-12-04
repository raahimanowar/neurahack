"""FastAPI application shell for B-02.

B-06/B-07 add the real API routes and readiness rules; this task provides the
process, clock, logging, metrics, state and static-file serving.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app import config, metrics  # noqa: F401 - metrics are registered on import
from app.clock import as_of
from app.logging import get_logger
from app.routes import dma as dma_routes
from app.routes import map as map_routes
from app.routes import queue as queue_routes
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


def _admin_token_state() -> str:
    if config.ADMIN_TOKEN is None:
        return "disabled"
    return "insecure" if config.ADMIN_TOKEN == "change-me" else "ok"


@app.middleware("http")
async def version_headers(request: Request, call_next) -> Response:
    """Add policy/snapshot headers and a latency metric to every response."""
    snapshot = current_snapshot()
    started = perf_counter()
    response = await call_next(request)
    response.headers["X-Policy-Version"] = snapshot.policy_version if snapshot else "none"
    response.headers["X-Snapshot-Version"] = str(snapshot.snapshot_version) if snapshot else "0"
    metrics.http_request_duration_seconds.labels(
        path=request.url.path, method=request.method, status=response.status_code
    ).observe(perf_counter() - started)
    return response


@app.exception_handler(ValueError)
async def value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
    """Domain errors become clean 409 JSON, never a stack trace."""
    return JSONResponse(status_code=409, content={"error": "invalid_request", "message": str(exc)})


@app.exception_handler(Exception)
async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    log.error("request failed", extra={"event": "request.failed", "error": type(exc).__name__})
    return JSONResponse(status_code=500, content={"error": "internal", "message": "request failed"})


@app.get("/health")
def health() -> dict:
    """Liveness for B-02; B-07 replaces it with readiness rules."""
    return {
        "status": "ready",
        "mode": "skeleton",
        "as_of": as_of().isoformat().replace("+00:00", "Z"),
        "admin_token": _admin_token_state(),
    }


@app.get("/metrics")
def prometheus_metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def on_startup() -> None:
    log.info("application started", extra={"event": "app.started", "as_of": as_of()})
    if config.ADMIN_TOKEN == "change-me":
        log.warning("insecure admin token", extra={"event": "admin.insecure_token"})


app.include_router(queue_routes.router, prefix="/api/v1")
app.include_router(dma_routes.router, prefix="/api/v1")
app.include_router(map_routes.router, prefix="/api/v1")
app.include_router(system_routes.router, prefix="/api/v1")

# Mounted last so API routes are matched before static files.
WEB_DIR = Path(__file__).resolve().parent.parent / "web"
if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
