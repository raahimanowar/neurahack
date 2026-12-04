"""A-20 — explanations EN / BN / Banglish (ARCHITECTURE.md §6.10; brief §6, §8, §15).

The acceptance rules:

- ``alert_en`` and ``alert_bn`` are always non-empty strings.
- ``alert_banglish`` is non-empty (only ``None`` if the feature is cut).
- Every number in an alert is traceable to a field of the assessment (``evidence`` /
  the assessment itself) — no invented readings.
- The wording is safe: "suspected loss", "needs verification", "unusual pattern",
  "review required". Never "confirmed leak" / "theft" / "illegal" / "fraud".
- The alerts are filled by the engine on every item, including the fallback mode.
"""

from __future__ import annotations

import re

import pytest

from app.contracts import FactorView, FusedAssessment
from app.fusion.explain import alerts, explain

AS_OF = "2025-12-01T18:00:00Z"
BANNED = ("confirmed leak", "theft", "illegal", "fraud", "culprit")
NUM_RE = re.compile(r"(?<![A-Za-z0-9_\-.])\d+(?:\.\d+)?(?![A-Za-z0-9_\-])")


def _assessment(**over) -> FusedAssessment:
    base = dict(
        dma_id="DMA-GUL-014",
        priority=0.537,
        pattern=["night_flow_uplift", "apparent_loss_widening"],
        confidence=0.84,
        confidence_label="high",
        review_required=False,
        factors={
            "temporal": FactorView(score=0.747, confidence=0.85, status="ok"),
            "hydraulic": FactorView(score=0.67, confidence=0.8, status="ok"),
            "reports": FactorView(score=0.0, confidence=0.0, status="ok"),
            "impact": FactorView(score=0.596, confidence=0.77, status="ok"),
        },
        evidence={"nf_uplift_pct": 18.1, "excess_loss_kl": 72.0},
        next_step="Acoustic crew: verify before excavation",
        caveats=[],
        fusion_trace=["F10"],
        policy_version="policy-1.1",
        model_versions={"temporal": "temporal-1.0"},
        alert_en="",
        alert_bn="",
        alert_banglish=None,
    )
    base.update(over)
    return FusedAssessment(**base)


# --------------------------------------------------------------------------- required fields
def test_alerts_always_non_empty():
    a = _assessment()
    out = alerts(a, "Gulshan")
    assert out["alert_en"].strip()
    assert out["alert_bn"].strip()
    assert out["alert_banglish"] and out["alert_banglish"].strip()


def test_alert_banglish_never_missing_key():
    """The key is always present in the contract; only the value may be null (if cut)."""
    a = _assessment()
    assert "alert_banglish" in a.model_dump()
    assert alerts(a, "Gulshan")["alert_banglish"] is not None


# --------------------------------------------------------------------------- traceability
def test_every_number_is_traceable_to_evidence():
    """Each number in the alert must be a value that exists in evidence / on the assessment.

    Compared numerically: evidence stores ``72.0`` while the alert renders ``72`` — same reading.
    """
    a = _assessment()
    out = alerts(a, "Gulshan")
    known: set[float] = {float(v) for v in a.evidence.values() if isinstance(v, (int, float))}
    known |= {float(a.confidence), float(a.priority)}
    # the DMA id digits are part of the name, not a reading
    for lang in ("alert_en", "alert_bn", "alert_banglish"):
        for m in NUM_RE.finditer(out[lang]):
            token = m.group(0)
            if token == "014":
                continue
            assert float(token) in known, f"{lang}: unexplained number {token!r}"


def test_confidence_value_appears_in_the_alert():
    a = _assessment()
    out = alerts(a, "Gulshan")
    assert "0.84" in out["alert_en"]


def test_night_flow_percentage_appears_in_the_alert():
    a = _assessment()
    out = alerts(a, "Gulshan")
    assert "18.1" in out["alert_en"]


def test_loss_is_wording_as_suspected_not_confirmed():
    a = _assessment()
    out = alerts(a, "Gulshan")
    assert "Suspected loss" in out["alert_en"]
    assert "72" in out["alert_en"]


# --------------------------------------------------------------------------- safe wording
@pytest.mark.parametrize("lang", ["alert_en", "alert_bn", "alert_banglish"])
def test_no_banned_words(lang):
    a = _assessment()
    out = alerts(a, "Gulshan")
    low = out[lang].lower()
    for word in BANNED:
        assert word not in low, f"{lang} contains banned word {word!r}"


def test_review_required_is_stated_when_flagged():
    a = _assessment(review_required=True, confidence=0.33, confidence_label="low")
    out = alerts(a, "Gulshan")
    assert "Review required" in out["alert_en"]
    assert "review" in out["alert_banglish"].lower()


def test_human_decides_line_is_present_for_actionable_steps():
    a = _assessment()
    out = alerts(a, "Gulshan")
    assert "A human decides" in out["alert_en"]


def test_monitoring_step_has_no_human_decides_line():
    a = _assessment(next_step="No unusual pattern: keep monitoring", pattern=[], evidence={})
    out = alerts(a, "Gulshan")
    assert "No unusual pattern" in out["alert_en"]
    assert "A human decides" not in out["alert_en"]


# --------------------------------------------------------------------------- language shape
def test_bangla_alert_is_bangla_script_with_bangla_digits():
    a = _assessment()
    out = alerts(a, "Gulshan")
    bn = out["alert_bn"]
    assert re.search(r"[\u0980-\u09FF]", bn), "alert_bn must be in Bangla script"
    assert re.search(r"[০-৯]", bn), "alert_bn must use Bangla digits"
    assert "18.1" not in bn, "Bangla alert must not keep ASCII digits"


def test_bangla_alert_keeps_ids_readable():
    a = _assessment()
    out = alerts(a, "Gulshan")
    assert "DMA-GUL-014" in out["alert_bn"]


def test_banglish_is_latin_script():
    a = _assessment()
    out = alerts(a, "Gulshan")
    assert re.search(r"[A-Za-z]", out["alert_banglish"])
    assert not re.search(r"[\u0980-\u09FF]", out["alert_banglish"])


# --------------------------------------------------------------------------- scenarios
def test_billing_artifact_is_explained_as_a_data_pattern():
    a = _assessment(pattern=["billing_artifact"], next_step="Meter audit / DMA review",
                    evidence={"billing_batch": True})
    out = alerts(a, "Jatrabari")
    assert "billing batch" in out["alert_en"]
    assert "not physical loss" in out["alert_en"]


def test_fallback_alert_says_the_intelligence_layer_is_down():
    a = _assessment(policy_version="fallback-1.0", review_required=True, confidence=0.3,
                    confidence_label="low", evidence={"fallback_nf_pct": 21.4})
    out = alerts(a, "Gulshan")
    assert "Fallback" in out["alert_en"]
    assert "unavailable" in out["alert_en"]


def test_demand_surge_and_multi_cause_are_named():
    a = _assessment(pattern=["multi_cause"], evidence={"nf_uplift_pct": 22.0, "consumption_pct": 16.5})
    out = alerts(a, "Mirpur")
    assert "Demand surge" in out["alert_en"]
    assert "suspected physical loss" in out["alert_en"]


def test_stale_pressure_feed_is_mentioned_with_its_delay():
    a = _assessment(evidence={"nf_uplift_pct": 18.1, "excess_loss_kl": 72.0,
                              "feed_status": "stale", "sensor_id": "SNS-GUL-14A",
                              "last_live_at": "2025-12-01T14:32:00Z", "feed_delay_min": 208})
    out = alerts(a, "Gulshan")
    assert "stale" not in out["alert_en"].lower() or "late" in out["alert_en"].lower()
    assert "208" in out["alert_en"]
    assert "SNS-GUL-14A" in out["alert_en"]


def test_offline_pressure_feed_is_mentioned():
    a = _assessment(evidence={"feed_status": "offline", "sensor_id": "SNS-MDP-07A",
                              "last_live_at": "2025-12-01T10:05:00Z", "feed_delay_min": 475})
    out = alerts(a, "Mirpur")
    assert "offline" in out["alert_en"].lower()
    assert "475" in out["alert_en"]


def test_critical_site_is_named_with_its_distance():
    a = _assessment(evidence={"critical_sites_detail": [
        {"name": "Dhaka Community Clinic", "type": "clinic", "distance_m": 147}]})
    out = alerts(a, "Gulshan")
    assert "Dhaka Community Clinic" in out["alert_en"]
    assert "147" in out["alert_en"]


def test_report_count_is_stated():
    a = _assessment(evidence={"reports_unique": 6, "reports_raw": 10, "report_window_h": 6})
    out = alerts(a, "Dhaka")
    assert "6 distinct citizen reports" in out["alert_en"]
    assert "10 received" in out["alert_en"]


def test_explain_adds_the_feed_delay_to_evidence():
    """``explain`` puts feed_delay_min into the evidence so the number is traceable."""
    from datetime import datetime, UTC

    a = _assessment(evidence={"feed_status": "stale", "sensor_id": "SNS-GUL-14A",
                              "last_live_at": "2025-12-01T14:32:00Z"})
    out = explain(a, "Gulshan", datetime(2025, 12, 1, 18, 0, tzinfo=UTC))
    assert out.evidence["feed_delay_min"] == 208
    assert "208" in out.alert_en


def test_explain_keeps_the_contract_fields():
    from datetime import datetime, UTC

    a = _assessment()
    out = explain(a, "Gulshan", datetime(2025, 12, 1, 18, 0, tzinfo=UTC))
    assert out.dma_id == a.dma_id
    assert out.priority == a.priority
    assert out.pattern == a.pattern
    assert out.fusion_trace == a.fusion_trace
    assert out.alert_en and out.alert_bn and out.alert_banglish


def test_explain_never_invents_readings_for_a_bare_dma():
    """A DMA with no evidence produces a short alert without invented numbers."""
    from datetime import datetime, UTC

    a = _assessment(evidence={}, pattern=[], next_step="No unusual pattern: keep monitoring")
    out = explain(a, "Uttara", datetime(2025, 12, 1, 18, 0, tzinfo=UTC))
    nums = [m.group(0) for m in NUM_RE.finditer(out.alert_en)]
    # only the DMA id digits and the confidence value may appear
    assert all(n in {"014", "0.84"} for n in nums), nums
