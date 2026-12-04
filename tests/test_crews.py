"""A-18: crew allocator + canonical snapshot (ARCHITECTURE.md §6.8, §16.2; TASKS.md A-18)."""

from __future__ import annotations

from datetime import datetime

import pytest

import app.engine as engine
from app.contracts import FusedAssessment
from app.fusion.crews import allocate, crew_load, crew_type_for, on_shift
from app.fusion.ranker import canonical_snapshot
from app.ingest import ingest_file

AS_OF = datetime.fromisoformat("2025-12-01T18:00:00+00:00")


def test_crews_step_to_type():
    assert crew_type_for("Acoustic crew: verify before excavation") == "acoustic_survey"
    assert crew_type_for("Verify on site: reports only, meter and pressure signals flat") == "acoustic_survey"
    assert crew_type_for("Pressure survey: verify low pressure on site") == "pressure_survey"
    assert crew_type_for("Meter audit / DMA review") == "meter_audit"
    assert crew_type_for("Excavation repair after confirmation") == "excavation_repair"
    assert crew_type_for("No unusual pattern: keep monitoring") is None
    assert crew_type_for("DMA review: demand surge, no loss signal") is None


def test_crews_shift_window_and_status(seeded_db):
    crews = {c["crew_id"]: dict(c) for c in seeded_db.execute("SELECT * FROM crew")}
    assert on_shift(crews["CREW-N1"], AS_OF)                       # night 16:00–02:00, available
    assert not on_shift(crews["CREW-N2"], AS_OF)                   # busy
    assert not on_shift(crews["CREW-D1"], AS_OF)                   # day crew, off shift at 18:00
    assert not on_shift(crews["CREW-N1"], datetime.fromisoformat("2025-12-02T03:00:00+00:00"))  # after shift end


def fa(dma, step, p=0.5):
    return FusedAssessment(dma_id=dma, priority=p, confidence=0.8, confidence_label="high", review_required=False,
                           factors={}, next_step=step, policy_version="p", alert_en="x", alert_bn="x")


def test_crews_capacity_and_overflow(seeded_db):
    crews = [dict(c) for c in seeded_db.execute("SELECT * FROM crew")]
    items = [fa("A", "Acoustic crew: verify before excavation"), fa("B", "Acoustic crew: verify before excavation"),
             fa("C", "Verify on site: reports only, meter and pressure signals flat"),
             fa("D", "Pressure survey: verify low pressure on site"), fa("E", "No unusual pattern: keep monitoring")]
    out = {a.dma_id: a for a in allocate(items, crews, AS_OF)}
    assert out["A"].suggested_crew == out["B"].suggested_crew == "CREW-N1"         # max 2 jobs
    assert out["C"].suggested_crew is None and out["C"].crew_note == "waiting: no crew available (acoustic_survey)"
    assert out["D"].crew_note == "waiting: no crew available (pressure_survey)"     # D2 is off shift
    assert out["E"].suggested_crew is None and out["E"].crew_note is None
    assert "a human assigns" in out["A"].crew_note and crew_load(list(out.values())) == {"CREW-N1": 2}


def test_crews_in_real_queue_after_b(seeded_db, data_dir):
    for rel in ("scenario_b_report_flood/citizen_reports_burst.csv", "scenario_b_report_flood/dma_metrics_overlay.csv"):
        ingest_file(data_dir / "scenarios" / rel, "scenario_b", conn=seeded_db)
    engine.reset_memory()
    snap = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled=set())
    rows = [(a.rank, a.dma_id, a.suggested_crew, a.crew_note) for a in snap.items[:4]]
    for r in rows:
        print(r)
    suggested = [a for a in snap.items if a.suggested_crew]
    assert len(suggested) == 2 and {a.suggested_crew for a in suggested} == {"CREW-N1"}
    assert [a.dma_id for a in suggested] == ["DMA-MDP-007", "DMA-GUL-014"]          # top 2 get the one crew
    dhn = next(a for a in snap.items if a.dma_id == "DMA-DHN-003")
    assert dhn.crew_note == "waiting: no crew available (acoustic_survey)"          # crew limit is visible
    engine.reset_memory()


def test_crews_cases_linked_and_no_case_for_flat_dmas(seeded_db):
    engine.reset_memory()
    snap = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled=set())
    by = {a.dma_id: a for a in snap.items}
    assert by["DMA-GUL-014"].case_id == "CASE-WO-8831" and by["DMA-MDP-007"].case_id == "CASE-WO-9012"
    flat = [d for d, a in by.items() if a.next_step.startswith("No unusual")]
    assert not seeded_db.execute(
        f"SELECT 1 FROM cases WHERE dma_id IN ({','.join('?' * len(flat))}) AND case_id LIKE 'CASE-DMA-%'", flat).fetchone()
    engine.reset_memory()


def test_canonical_snapshot_stable_and_meaningful(seeded_db):
    engine.reset_memory()
    a = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled=set())
    b = engine.recompute("t", conn=seeded_db, as_of=AS_OF, disabled=set())
    assert a.snapshot_version != b.snapshot_version                                    # different versions …
    assert canonical_snapshot(a) == canonical_snapshot(b)                              # volatile keys ignored
    shuffled = b.model_copy(update={"items": list(reversed(b.items))})
    assert canonical_snapshot(shuffled) == canonical_snapshot(b)                       # order-insensitive
    changed = b.model_copy(update={"items": [b.items[0].model_copy(update={"confidence": 0.12})] + b.items[1:]})
    assert canonical_snapshot(changed) != canonical_snapshot(b)                        # meaning changes the hash
    assert len(canonical_snapshot(b)) == 64
    engine.reset_memory()
