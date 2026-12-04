"""Admin failure toggles (PLAN.md §3.2, ARCHITECTURE.md §7).

The Ops page flips these for the resilience demo. They are deliberately
in-memory: a restart restores the normal mode, which is the safe default.
"""

from __future__ import annotations

import threading

_ROLES = ("temporal", "hydraulic", "reports", "impact")
_VALID = {"intel", "db_readonly"} | {f"role:{role}" for role in _ROLES}
_lock = threading.Lock()
_disabled: set[str] = set()


def is_disabled(target: str) -> bool:
    """Return whether a role or the intelligence layer is switched off."""
    with _lock:
        return target in _disabled


def disable(target: str) -> bool:
    """Disable a known target; return False for an unknown target."""
    if target not in _VALID:
        return False
    with _lock:
        _disabled.add(target)
    return True


def restore() -> None:
    """Clear every toggle."""
    with _lock:
        _disabled.clear()


def disabled_targets() -> list[str]:
    """Return the currently disabled targets in a stable order."""
    with _lock:
        return sorted(_disabled)
