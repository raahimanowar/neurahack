"""Hand-written queue snapshots for offline UI development (PLAN.md §3.4).

These are *fixtures only*: they are never used in assertions about the real
intelligence. `current()` is the dev-only switch that B-06/A-12 can consult
when ``ENGINE_FIXTURE`` is set; it returns ``None`` otherwise so production
always uses the real engine.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.config import ENGINE_FIXTURE
from app.contracts import QueueSnapshot

NAMES = ("fresh", "b", "c", "fallback")
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def load(name: str) -> QueueSnapshot:
    """Load and validate one committed snapshot fixture."""
    if name not in NAMES:
        raise ValueError(f"unknown fixture: {name}")
    path = FIXTURES_DIR / f"snapshot_{name}.json"
    return QueueSnapshot.model_validate(json.loads(path.read_text(encoding="utf-8")))


def current() -> QueueSnapshot | None:
    """Return the selected fixture, or None when the dev flag is unset."""
    if ENGINE_FIXTURE in NAMES:
        return load(ENGINE_FIXTURE)
    return None
