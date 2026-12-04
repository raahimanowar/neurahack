"""Intelligence-role registry (ARCHITECTURE.md §6.1).

A role is a callable ``(view: ObservationView) -> dict[dma_id, RoleOutput]`` registered
under its name. Roles register themselves when their module is imported (A-13..A-16);
the engine runs whatever is registered and treats a missing role as ``unavailable``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

RoleFn = Callable[[Any], dict]
REGISTRY: dict[str, RoleFn] = {}


def register(name: str) -> Callable[[RoleFn], RoleFn]:
    def deco(fn: RoleFn) -> RoleFn:
        REGISTRY[name] = fn
        return fn
    return deco


def load_all() -> dict[str, RoleFn]:
    """Import every role module that exists so it registers itself, then return the registry."""
    import importlib

    for mod in ("temporal", "hydraulic", "reports", "impact"):
        try:
            importlib.import_module(f"app.roles.{mod}")
        except ModuleNotFoundError as e:
            if e.name != f"app.roles.{mod}":
                raise  # a real import error inside an existing role module
    return dict(REGISTRY)
