"""A-02: shared contracts (PLAN.md §3.3, ARCHITECTURE.md §6.1, §6.7, §8, §10)."""

from __future__ import annotations

import copy
from datetime import datetime

import pytest
from pydantic import ValidationError

from app import contracts as c

# The worked example from ARCHITECTURE.md §6.7 (Scenario C, GUL-014), plus the
# alert fields required by §6.10.
EXAMPLE_ASSESSMENT = {
    "dma_id": "DMA-GUL-014",
    "rank": 2,
    "priority": 0.52,
    "pattern": ["night_flow_uplift", "apparent_loss_widening"],
    "confidence": 0.33,
    "confidence_label": "low",
    "review_required": True,
    "factors": {
        "temporal": {"score": 0.69, "confidence": 0.30, "status": "degraded"},
        "hydraulic": {"score": 0.67, "confidence": 0.32, "status": "degraded"},
        "reports": {"score": 0.33, "confidence": 0.50, "status": "ok"},
        "impact": {"score": 0.59, "confidence": 0.32, "status": "degraded"},
    },
    "evidence": {
        "nf_uplift_pct": 18.1,
        "loss_kl": 72,
        "baseline_loss_kl": 35,
        "reports_unique": 2,
        "wo": "WO-8831",
        "wo_age_d": 13.4,
        "critical_sites": ["SITE-001", "SITE-002"],
    },
    "next_step": "Acoustic crew: verify before excavation",
    "caveats": ["Pressure feed stale since 2025-12-01T14:32Z. Assessment uses data up to 14:32Z."],
    "evidence_frozen_at": "2025-12-01T14:32:00Z",
    "disagreements": ["Night-flow uplift while the pressure feed is stale"],
    "alternatives": ["DMA review", "Wait for live pressure"],
    "suggested_crew": "CREW-N1",
    "case_id": "CASE-WO-8831",
    "fusion_trace": ["F4", "F5", "F8"],
    "policy_version": "policy-1.0",
    "model_versions": {"temporal": "1.0", "hydraulic": "1.0", "reports": "1.0", "impact": "1.0"},
    "alert_en": "Suspected loss in DMA-GUL-014: night flow +18.1% vs baseline. Needs verification.",
    "alert_bn": "DMA-GUL-014 এলাকায় রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে ১৮.১% বেশি। যাচাই প্রয়োজন।",
    "alert_banglish": None,
}

PLAN_3_3_MODELS = [
    "RoleOutput", "FactorView", "FusedAssessment", "QueueSnapshot", "DmaDetail",
    "IngestResult", "RejectRow", "ReplayResult", "CaseSummary", "AuditRow", "SystemStatus",
]


def test_contracts_all_plan_models_exist():
    for name in PLAN_3_3_MODELS:
        assert hasattr(c, name), f"missing contract model {name}"


def test_contracts_example_assessment_round_trips():
    a = c.FusedAssessment.model_validate(EXAMPLE_ASSESSMENT)
    again = c.FusedAssessment.model_validate_json(a.model_dump_json())
    assert again == a
    assert a.evidence_frozen_at == datetime.fromisoformat("2025-12-01T14:32:00+00:00")
    assert a.alert_banglish is None  # optional, may be null if cut


def test_contracts_no_auto_dispatch_field():
    assert "auto_dispatch" not in c.FusedAssessment.model_fields
    bad = {**EXAMPLE_ASSESSMENT, "auto_dispatch": True}
    with pytest.raises(ValidationError):
        c.FusedAssessment.model_validate(bad)


@pytest.mark.parametrize("field", ["alert_en", "alert_bn", "policy_version", "next_step"])
def test_contracts_required_assessment_fields(field):
    bad = copy.deepcopy(EXAMPLE_ASSESSMENT)
    del bad[field]
    with pytest.raises(ValidationError):
        c.FusedAssessment.model_validate(bad)


def test_contracts_bounds_and_timezones():
    bad = copy.deepcopy(EXAMPLE_ASSESSMENT)
    bad["factors"]["temporal"]["confidence"] = 1.2
    with pytest.raises(ValidationError):
        c.FusedAssessment.model_validate(bad)
    with pytest.raises(ValidationError):  # naive timestamp: must be UTC-aware
        c.FusedAssessment.model_validate({**EXAMPLE_ASSESSMENT, "evidence_frozen_at": "2025-12-01T14:32:00"})


def test_contracts_ingest_result_counts():
    r = c.IngestResult(
        file="invalid_ingest.csv", entity="dma_metrics", source="upload", rejected=1,
        rejects=[c.RejectRow(row_no=2, field="ts", reason="invalid_timestamp", message='"not-a-timestamp"')],
    )
    assert {"accepted", "unchanged", "rejected", "warnings", "rejects"} <= set(c.IngestResult.model_fields)
    assert r.unchanged == 0


def test_contracts_case_roles_and_codes():
    ok = c.TransitionRequest(to="closed", actor="Analyst 1", actor_role="nrw_analyst",
                             resolution_code="false_positive_reports")
    assert ok.actor_role == "nrw_analyst"
    with pytest.raises(ValidationError):
        c.TransitionRequest(to="closed", actor="x", actor_role="admin")
    with pytest.raises(ValidationError):
        c.AuditRow(case_id="CASE-WO-8831", ts="2025-12-01T20:15:00Z", actor="system:wo_sync",
                   actor_role="system", to_state="closed", resolution_code="theft_confirmed")


def test_contracts_snapshot_and_detail_nest():
    snap = c.QueueSnapshot(
        snapshot_version=1, as_of="2025-12-01T18:00:00Z", generated_at="2025-12-01T18:00:01Z",
        mode="normal", policy_version="policy-1.0",
        roles={"temporal": "ok", "hydraulic": "degraded", "reports": "ok", "impact": "ok"},
        items=[c.FusedAssessment.model_validate(EXAMPLE_ASSESSMENT)],
    )
    detail = c.DmaDetail(
        dma_id="DMA-GUL-014", name="Mohammadpur Beribadh", zone_code="GUL",
        assessment=snap.items[0],
        case=c.CaseSummary(case_id="CASE-WO-8831", dma_id="DMA-GUL-014", wo_id="WO-8831",
                           state="new", owner="crew_lead_night",
                           opened_at="2025-11-18T08:00:00Z", updated_at="2025-11-18T08:00:00Z"),
    )
    assert detail.case.owner == "crew_lead_night"
    assert c.QueueSnapshot.model_validate_json(snap.model_dump_json()) == snap
