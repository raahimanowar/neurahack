"""FastAPI application shell for B-02.

B-06/B-07 add the real API routes and readiness rules; this task provides the
process, clock, logging, metrics, state and static-file serving.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app import config, metrics  # noqa: F401 - metrics are registered on import
from app.clock import as_of
from app.logging import get_logger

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
    return "insecure" if config.ADMIN_TOKEN == "change-me" else "set"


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


# Mounted last so API routes are matched before static files.
WEB_DIR = Path(__file__).resolve().parent.parent / "web"
if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
