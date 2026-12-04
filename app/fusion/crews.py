"""Crew allocator (ARCHITECTURE.md §6.8; brief §1 "crew limits"; TASKS.md A-18).

Greedy over the ranked queue (then unranked items): the **next step** decides the crew type,
and only crews that are ``available`` **and** whose shift covers ``as_of`` are used, never more
than ``max_jobs_per_shift`` each. The result is a **suggestion** (``suggested_crew`` + ``crew_note``):
a human clicks Assign (F9: there is no auto-dispatch).

Next step → crew type:
- "Acoustic crew: verify …" / "Verify on site …"  → ``acoustic_survey``
- "Pressure survey …"                              → ``pressure_survey``
- "Meter audit …"                                   → ``meter_audit``
- "… repair …"                                      → ``excavation_repair``
- monitoring / DMA review (desk work)              → no crew needed
"""

from __future__ import annotations

from datetime import datetime

from app.contracts import FusedAssessment
from app.obs.view import parse_ts


def crew_type_for(next_step: str) -> str | None:
    s = next_step.lower()
    if s.startswith("no unusual pattern") or s.startswith("dma review"):
        return None
    if "meter audit" in s:
        return "meter_audit"
    if "pressure survey" in s:
        return "pressure_survey"
    if "repair" in s or ("excavat" in s and "before excavation" not in s):
        return "excavation_repair"
    if "acoustic" in s or "verify" in s:
        return "acoustic_survey"
    return None


def on_shift(crew: dict, as_of: datetime) -> bool:
    return crew["status"] == "available" and parse_ts(crew["shift_start"]) <= as_of <= parse_ts(crew["shift_end"])


def allocate(items: list[FusedAssessment], crews: list[dict], as_of: datetime) -> list[FusedAssessment]:
    """Return the items with ``suggested_crew`` / ``crew_note`` filled, in the same order."""
    load = {c["crew_id"]: 0 for c in crews}
    usable = [c for c in crews if on_shift(c, as_of)]
    out = []
    for a in items:
        need = crew_type_for(a.next_step)
        if need is None:
            out.append(a.model_copy(update={"suggested_crew": None, "crew_note": None}))
            continue
        pick = next((c for c in usable if c["crew_type"] == need
                     and load[c["crew_id"]] < (c.get("max_jobs_per_shift") or 1)), None)
        if pick is None:
            note = f"waiting: no crew available ({need})"
            out.append(a.model_copy(update={"suggested_crew": None, "crew_note": note}))
            continue
        load[pick["crew_id"]] += 1
        note = (f"suggested: {pick['crew_id']} ({need}, job {load[pick['crew_id']]}/{pick['max_jobs_per_shift']}); "
                "a human assigns")
        out.append(a.model_copy(update={"suggested_crew": pick["crew_id"], "crew_note": note}))
    return out


def crew_load(items: list[FusedAssessment]) -> dict[str, int]:
    """Suggested jobs per crew (for /api/v1/system's CrewCapacity.suggested_jobs)."""
    counts: dict[str, int] = {}
    for a in items:
        if a.suggested_crew:
            counts[a.suggested_crew] = counts.get(a.suggested_crew, 0) + 1
    return counts
