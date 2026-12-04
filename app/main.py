"""Minimal FastAPI skeleton for B-01.

B-02 replaces this with the full app shell (clock, state, logging, metrics,
StaticFiles) and the /health readiness rules in ARCHITECTURE.md §10. At this
stage it only needs to let the container build, start and pass its healthcheck.
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

app = FastAPI(
    title="Water Loss & Leak Prioritization Command Platform",
    version="v1-skeleton",
)


@app.get("/health")
def health() -> dict:
    return {"status": "ready", "mode": "skeleton", "service": "neurahack"}


# Mounted after /health so the API route is matched first.
WEB_DIR = Path(__file__).resolve().parent.parent / "web"
if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
