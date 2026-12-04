"""Every threshold, weight and cap used by the roles and fusion (ARCHITECTURE.md §6.2–6.5).

Single source of truth: no other module in app/roles or app/fusion may hard-code a number
(AGENTS.md §3). Any change here bumps ``POLICY_VERSION`` and must keep the §6.6 calibration
tests green (``eval/calibration.py``, A-24).
"""

from __future__ import annotations

POLICY_VERSION = "policy-1.1"  # 1.1: F1–F9 implemented + F10 lost-volume tie-break (owner decision, A-17)

ROLES = ("temporal", "hydraulic", "reports", "impact")
EVIDENCE_ROLES = ("temporal", "hydraulic", "reports")  # impact is NOT an evidence role (§6.4)

# ---------------------------------------------------------------- aggregation (§6.4)
WEIGHTS = {"temporal": 0.5, "hydraulic": 0.3, "reports": 0.2}  # renormalized over available roles
IMPACT_BASE = 0.6              # priority = evidence × (IMPACT_BASE + IMPACT_SCALE · s_impact)
IMPACT_SCALE = 0.4
IMPACT_DEFAULT = 0.5           # s_impact used when R4 is unavailable (F6)
SIGNAL_MIN = 0.2               # a role "has signal" if s ≥ 0.2; "flat" if s < 0.2

# ---------------------------------------------------------------- confidence (§6.2, §6.5)
CONF_REVIEW = 0.6              # confidence < 0.6 → review_required (F8)
CONF_LABEL_HIGH = 0.75         # high ≥ 0.75 · medium ≥ 0.5 · low < 0.5
CONF_LABEL_MEDIUM = 0.5
CONF_AGREE_BOOST = 0.15        # F4
AGREE_MIN = 0.3                # a role counts toward agreement if s ≥ 0.3
CONF_MAX = 0.9                 # never above 0.9
CONF_CAP_STALE = 0.5           # F5 (stale / estimated)
CONF_CAP_OFFLINE = 0.35        # F5 (offline sensor)
CONF_CAP_REPORT_ONLY = 0.5     # F3
CONF_ROLE_DOWN_MULT = 0.8      # F6

# ---------------------------------------------------------------- fusion multipliers (§6.5)
PRIORITY_MULT_ARTIFACT = 0.1   # F1
PRIORITY_MULT_SURGE_ONLY = 0.3  # F2
PRIORITY_MULT_REPORT_ONLY = 0.7  # F3
REPORTS_HIGH = 0.5             # s_reports ≥ 0.5 (≥ 3 unique reports) for F3
TIE_EPS = 0.01                 # F10: priorities closer than this → larger estimated lost volume ranks first

# ---------------------------------------------------------------- R1 temporal (§6.2, §6.3)
NF_UPLIFT_MIN_PCT = 10.0       # + robust z ≥ NF_Z_MIN → night_flow_uplift
NF_Z_MIN = 3.0
NF_FLAT_PCT = 5.0              # |uplift| < 5 % = flat
NF_SCORE_OFFSET_PCT = 5.0      # s_nf = clip((uplift% − 5) / 25)
NF_SCORE_SPAN_PCT = 25.0
LOSS_WIDEN_RATIO = 1.5         # + ≥ LOSS_WIDEN_MIN_KL → apparent_loss_widening
LOSS_WIDEN_MIN_KL = 15.0
LOSS_SCORE_OFFSET = 1.2        # s_loss = clip(loss_ratio − 1.2) when ≥ +15 kL/d
LOSS_FLAT_RATIO = 1.3          # demand_surge needs loss ratio < 1.3
TEMPORAL_MIX = {"night_flow": 0.5, "loss": 0.5}
ARTIFACT_INFLOW_TOL_PCT = 3.0  # billing_artifact: (loss < 0 or billing flag) and inflow within ±3 %
SURGE_MIN_PCT = 5.0            # demand_surge: consumption and inflow ≥ +5 %, NF flat
MULTI_CAUSE_CONS_PCT = 12.0    # multi_cause: consumption ≥ +12 % and NF uplift
IFOREST_BONUS = 0.05           # +0.05 to s when IsolationForest marks an outlier (capped at 1)
MAD_SCALE = 1.4826             # robust sigma = 1.4826 × MAD
TEMPORAL_C_BASE = 0.85
TEMPORAL_C_BASE_SHORT = 0.6    # fewer than TEMPORAL_MIN_BASELINE baseline rows
TEMPORAL_MIN_BASELINE = 7
FLAG_QUALITY = {"ok": 1.0, "estimated": 0.7, "interpolated": 0.8, "stale": 0.5, "billing_batch": 1.0}
QUALITY_MIN = 0.1              # q clamped to [0.1, 1]
MAD_FLOOR_FRAC = 0.005         # robust sigma never below 0.5 % of the median (flat baselines)
CUSUM_K = 0.5                  # one-sided upper CUSUM on standardized night flow: slack (in sigmas)
CUSUM_H = 4.0                  # alarm threshold (in sigmas); onset = start of the run that crosses it
IFOREST_TREES = 50             # IsolationForest on [nf_z, loss_z, cons_z, inflow_z] per DMA (evidence only)
IFOREST_SEED = 42
IFOREST_MIN_ROWS = 14          # skip the forest when the baseline is shorter

# ---------------------------------------------------------------- R2 hydraulic (§6.3)
HYDRAULIC_MIX = {"pressure": 0.6, "wo": 0.4}
SEVERITY_WEIGHT = {"low": 0.3, "medium": 0.6, "high": 0.9}
PRESSURE_HALF_LIFE_H = 12.0    # ended events decay: 0.5^(hours since end / 12)
DEMAND_DISCOUNT_PCT = 5.0      # consumption ≥ +5 % → pressure × DEMAND_DISCOUNT
DEMAND_DISCOUNT = 0.7
WO_AGE_FULL_D = 14.0           # wo = clip(age_d / 14) · 0.6 + 0.2 · [sla < 48 h]
WO_AGE_WEIGHT = 0.6
WO_SLA_URGENT_H = 48.0
WO_SLA_BONUS = 0.2
WO_TYPES = ("suspected_leak", "pressure_survey")
WO_OPEN_STATUSES = ("open", "assigned", "in_progress", "escalated")
PRESSURE_STRESS_MIN = 0.3      # pattern pressure_stress when the pressure term ≥ 0.3
HYDRAULIC_C_BASE = 0.8
FEED_QUALITY = {"live": 1.0, "stale": 0.4, "offline": 0.25, None: 0.5}  # None = no sensor

# ---------------------------------------------------------------- R3 reports (§6.2, §6.3)
REPORT_WINDOW_H = 6
REPORT_DEDUP_SIM = 0.8
REPORT_DEDUP_WINDOW_MIN = 30
REPORT_TFIDF = {"analyzer": "char_wb", "ngram_range": (2, 4)}
REPORT_SATURATION = 6          # s_reports = min(1, unique / 6)
REPORTS_C_BASE = 0.3           # c_base = min(0.7, 0.3 + 0.1 · unique)
REPORTS_C_PER_UNIQUE = 0.1
REPORTS_C_MAX = 0.7
REPORTS_UNMAPPED_PENALTY = 0.5  # q = 1 − 0.5 · unmapped_fraction

# ---------------------------------------------------------------- R4 impact (§6.3)
IMPACT_MIX = {"loss": 0.5, "critical": 0.3, "population": 0.2}
IMPACT_LOSS_FULL_KL = 100.0    # clip(excess_loss_kl / 100)
IMPACT_POP_FULL = 60000.0      # clip(population / 60000)
CRITICAL_WEIGHT = {"hospital": 1.0, "clinic": 0.8, "school": 0.6, "other": 0.3}
CRITICAL_EXTRA = 0.1           # + 0.1 per extra site, cap 1
CRITICAL_RADIUS_M = 400.0
IMPACT_C_BASE = 0.9

# ---------------------------------------------------------------- fallback ranker (§6.9, A-19)
FALLBACK_POLICY_VERSION = "fallback-1.0"
FALLBACK_BASELINE_ROWS = 7     # night-flow % over the median of the last 7 [ok] rows
FALLBACK_WEIGHTS = {"night_flow": 0.6, "wo_age": 0.25, "critical": 0.15}
FALLBACK_CONFIDENCE = 0.3      # always "low": the intelligence layer is bypassed

# ---------------------------------------------------------------- queue / cases
AUTO_CASE_TOP_N = 3            # ARCH §8.2


def confidence_label(confidence: float) -> str:
    if confidence >= CONF_LABEL_HIGH:
        return "high"
    if confidence >= CONF_LABEL_MEDIUM:
        return "medium"
    return "low"
