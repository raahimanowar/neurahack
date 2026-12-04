"""Shared contracts between Track A (data + intelligence) and Track B (platform + UI).

Frozen at sync point S0 (PLAN.md §3.3). Change only through the contract-change
rule in PLAN.md §5.4: a ``CONTRACT:`` commit, a line in the TASKS.md "Contract log",
and a message to the other owner.

Field names follow ARCHITECTURE.md §6.1 (RoleOutput), §6.7 (FusedAssessment),
§8 (cases and audit) and §10 (API).

Design rules enforced here:
- Every model forbids unknown fields, so a field such as ``auto_dispatch`` can never
  appear in an assessment (AGENTS.md §1, fusion rule F9).
- All timestamps must be timezone-aware (the data is UTC with ``Z``).
- Scores and confidences are bounded to [0, 1].
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Shared vocabularies
# ---------------------------------------------------------------------------

RoleName = Literal["temporal", "hydraulic", "reports", "impact"]
RoleStatus = Literal["ok", "degraded", "unavailable"]
ConfidenceLabel = Literal["high", "medium", "low"]
QueueMode = Literal["normal", "fallback"]
ScenarioId = Literal["a", "b", "c", "d", "e"]
FeedStatusValue = Literal["live", "stale", "offline"]
AdminTokenState = Literal["ok", "insecure", "disabled"]

CaseState = Literal[
    "new", "assigned", "acknowledged", "in_progress", "resolved", "closed", "escalated"
]
ActorRole = Literal["coordinator", "crew_lead", "nrw_analyst", "system"]
ResolutionCode = Literal[
    "leak_repaired",
    "no_leak_found",
    "false_positive_reports",
    "data_artifact",
    "demand_surge",
    "referred",
]

Score = Field(ge=0.0, le=1.0)


class Contract(BaseModel):
    """Base for every shared model: unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Intelligence (ARCHITECTURE.md §6)
# ---------------------------------------------------------------------------


class RoleOutput(Contract):
    """Output of one intelligence role for one DMA (ARCHITECTURE.md §6.1)."""

    role: RoleName
    dma_id: str
    status: RoleStatus
    score: float = Score  # s_r: strength of the signal
    confidence: float = Score  # c_r = c_base_r * q_r: reliability of the inputs
    pattern: list[str] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)  # numbers only
    data_as_of: AwareDatetime | None = None  # newest input actually used
    version: str


class FactorView(Contract):
    """Per-role factor shown in the queue's factor bar (ARCHITECTURE.md §6.7)."""

    score: float = Score
    confidence: float = Score
    status: RoleStatus


class FusedAssessment(Contract):
    """One DMA after fusion, ranking and crew allocation (ARCHITECTURE.md §6.7).

    ``rank`` is None for unranked items (e.g. billing artifacts, rule F1).
    There is deliberately no ``auto_dispatch`` field (rule F9).
    """

    dma_id: str
    rank: int | None = Field(default=None, ge=1)
    priority: float = Field(ge=0.0)
    pattern: list[str] = Field(default_factory=list)
    confidence: float = Score
    confidence_label: ConfidenceLabel
    review_required: bool
    factors: dict[RoleName, FactorView]
    evidence: dict[str, Any] = Field(default_factory=dict)
    next_step: str
    caveats: list[str] = Field(default_factory=list)
    evidence_frozen_at: AwareDatetime | None = None  # set under F5 (degraded feed)
    disagreements: list[str] = Field(default_factory=list)
    alternatives: list[str] = Field(default_factory=list)
    human_decides: list[str] = Field(default_factory=list)  # DESIGN.md case card
    suggested_crew: str | None = None  # a suggestion only; a human assigns
    crew_note: str | None = None  # e.g. "waiting: no crew available"
    case_id: str | None = None
    fusion_trace: list[str] = Field(default_factory=list)
    policy_version: str
    model_versions: dict[str, str] = Field(default_factory=dict)
    alert_en: str  # required (ARCHITECTURE.md §6.10)
    alert_bn: str  # required
    alert_banglish: str | None = None  # recommended; null only if cut


class QueueSnapshot(Contract):
    """The whole queue at one simulated time (served by GET /api/v1/queue)."""

    snapshot_version: int = Field(ge=1)
    as_of: AwareDatetime
    generated_at: AwareDatetime  # wall clock; volatile, dropped by canonical_snapshot
    mode: QueueMode
    policy_version: str
    model_versions: dict[str, str] = Field(default_factory=dict)
    roles: dict[RoleName, RoleStatus]
    items: list[FusedAssessment] = Field(default_factory=list)  # ranked
    unranked: list[FusedAssessment] = Field(default_factory=list)  # artifacts etc.
    recompute_ms: float | None = None  # volatile
    # The failure toggles this snapshot was computed with. The snapshot is the single
    # source of truth for "what state is the queue in": `mode` and `roles` are derived
    # from these, so a reader that reports them together can never show a mode from one
    # generation next to the toggles of another.
    toggles: list[str] = Field(default_factory=list)


class SeriesPoint(Contract):
    """One daily observation for the DMA detail sparkline."""

    ts: AwareDatetime
    night_flow_kl_h: float
    inflow_kl: float | None = None
    metered_consumption_kl: float
    apparent_loss_kl: float | None = None
    source: str  # sample | generated | upload | scenario_<x>
    flags: list[str] = Field(default_factory=list)


class DmaDetail(Contract):
    """Precomputed per-DMA detail (served by GET /api/v1/dma/{id})."""

    dma_id: str
    name: str
    zone_code: str
    assessment: FusedAssessment | None = None
    series: list[SeriesPoint] = Field(default_factory=list)
    baseline: dict[str, float] = Field(default_factory=dict)
    role_outputs: list[RoleOutput] = Field(default_factory=list)
    case: CaseSummary | None = None


# ---------------------------------------------------------------------------
# Ingest (ARCHITECTURE.md §5)
# ---------------------------------------------------------------------------


class RejectRow(Contract):
    """One rejected input row (reason codes: ARCHITECTURE.md §5.4)."""

    row_no: int = Field(ge=1)  # data row number, header excluded
    field: str | None = None
    reason: str  # e.g. "invalid_timestamp", "schema:metered_consumption_kl:minimum"
    message: str


class IngestResult(Contract):
    """Result of ingest_file() (PLAN.md §3.1)."""

    run_id: int | None = None
    file: str
    entity: str | None = None  # None when the file type could not be detected
    source: str
    accepted: int = Field(default=0, ge=0)
    unchanged: int = Field(default=0, ge=0)
    rejected: int = Field(default=0, ge=0)
    warnings: list[str] = Field(default_factory=list)
    rejects: list[RejectRow] = Field(default_factory=list)
    error: str | None = None


class ReplayResult(Contract):
    """Result of replay() for one scenario (ARCHITECTURE.md §3.5).

    One shared contract for both tracks: A-21's :func:`app.ingest.scenarios.replay`
    builds it and B-11's route serialises it, so there is a single shape in the API.
    ``as_of_before``/``as_of_after`` record the clock move (the clock only moves forward);
    ``unchanged_only`` is True when the replay changed nothing (the idempotent case).
    """

    scenario: ScenarioId
    files: list[IngestResult] = Field(default_factory=list)
    as_of_before: AwareDatetime | None = None
    as_of_after: AwareDatetime | None = None
    unchanged_only: bool = False  # True when re-applying an already applied scenario
    clock_advanced: bool = False
    accepted: int = Field(default=0, ge=0)
    unchanged: int = Field(default=0, ge=0)
    rejected: int = Field(default=0, ge=0)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


# ---------------------------------------------------------------------------
# Cases and audit (ARCHITECTURE.md §8)
# ---------------------------------------------------------------------------


class CaseSummary(Contract):
    case_id: str
    dma_id: str
    wo_id: str | None = None
    state: CaseState
    owner: str  # role that owns the case
    assignee: str | None = None  # crew it was sent to
    next_step: str | None = None
    opened_at: AwareDatetime
    updated_at: AwareDatetime


class AuditRow(Contract):
    id: int | None = None
    case_id: str
    ts: AwareDatetime
    actor: str
    actor_role: ActorRole
    from_state: CaseState | None = None  # None for the creation row
    to_state: CaseState
    note: str | None = None
    resolution_code: ResolutionCode | None = None
    snapshot_version: int | None = None


class TransitionRequest(Contract):
    """Body of POST /api/v1/cases/{id}/transition (ARCHITECTURE.md §10)."""

    to: CaseState
    actor: str
    actor_role: ActorRole
    note: str | None = None
    resolution_code: ResolutionCode | None = None
    assignee: str | None = None


# ---------------------------------------------------------------------------
# System status (ARCHITECTURE.md §10, GET /api/v1/system)
# ---------------------------------------------------------------------------


class FeedState(Contract):
    sensor_id: str
    dma_id: str
    feed_status: FeedStatusValue
    last_live_at: AwareDatetime | None = None


class CrewCapacity(Contract):
    crew_id: str
    crew_type: str
    status: Literal["available", "busy", "off_shift"]
    max_jobs_per_shift: int = Field(ge=1)
    suggested_jobs: int = Field(default=0, ge=0)


class SystemStatus(Contract):
    as_of: AwareDatetime
    mode: QueueMode
    seeded: bool
    snapshot_version: int | None = None
    policy_version: str | None = None
    model_versions: dict[str, str] = Field(default_factory=dict)
    roles: dict[RoleName, RoleStatus] = Field(default_factory=dict)
    feeds: list[FeedState] = Field(default_factory=list)
    crews: list[CrewCapacity] = Field(default_factory=list)
    toggles: list[str] = Field(default_factory=list)  # e.g. "intel", "role:hydraulic"
    admin_token: AdminTokenState


DmaDetail.model_rebuild()
