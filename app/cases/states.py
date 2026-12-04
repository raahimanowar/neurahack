"""Case state machine and role permissions (ARCHITECTURE.md §8.1).

The map is the only place allowed to decide whether a transition is valid.
`system:wo_sync` is a special closure path: it may close any open case.
"""

from __future__ import annotations

from app.contracts import ActorRole, CaseState, ResolutionCode

ALLOWED: dict[CaseState, set[CaseState]] = {
    "new": {"assigned", "escalated"},
    "assigned": {"acknowledged", "escalated"},
    "acknowledged": {"in_progress", "escalated"},
    "in_progress": {"resolved", "escalated"},
    "resolved": {"closed", "escalated"},
    "escalated": {"assigned", "closed"},
    "closed": set(),
}

ROLE_ACTIONS: dict[ActorRole, dict[str, CaseState]] = {
    "coordinator": {"assign": "assigned", "escalate": "escalated", "close": "closed"},
    "crew_lead": {"acknowledge": "acknowledged", "start": "in_progress", "resolve": "resolved"},
    "nrw_analyst": {"resolve": "resolved", "close": "closed", "escalate": "escalated"},
    "system": {"wo_sync": "closed"},
}

ALL_CODES: set[ResolutionCode] = {
    "leak_repaired", "no_leak_found", "false_positive_reports",
    "data_artifact", "demand_surge", "referred",
}
ROLE_CODES: dict[ActorRole, set[ResolutionCode]] = {
    "coordinator": ALL_CODES,
    "crew_lead": {"leak_repaired", "no_leak_found", "referred"},
    "nrw_analyst": {"false_positive_reports", "data_artifact", "demand_surge", "no_leak_found"},
    "system": {"leak_repaired"},
}


def validate_transition(
    from_state: CaseState,
    to_state: CaseState,
    actor_role: ActorRole,
    resolution_code: ResolutionCode | None = None,
) -> None:
    """Raise ValueError when a transition is not permitted (never auto-dispatch)."""
    if from_state == to_state:
        raise ValueError("case is already in that state")
    if actor_role == "system" and to_state == "closed" and from_state != "closed":
        return  # system:wo_sync may close any open case
    if to_state not in ALLOWED.get(from_state, set()):
        raise ValueError(f"invalid transition {from_state} -> {to_state}")
    if not any(state == to_state for state in ROLE_ACTIONS[actor_role].values()):
        raise ValueError(f"role {actor_role} cannot move a case to {to_state}")
    if to_state in ("resolved", "closed"):
        if not resolution_code:
            raise ValueError("resolution_code is required on resolved/closed")
        if resolution_code not in ROLE_CODES[actor_role]:
            raise ValueError(f"role {actor_role} cannot use resolution code {resolution_code}")
