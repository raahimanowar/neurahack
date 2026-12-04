# ARCHITECTURE.md — final v1

Architecture for the NRW / Leak Prioritization Command Platform.
Requirements: [`CONTEXT.md`](CONTEXT.md). UI: [`DESIGN.md`](DESIGN.md). Agent rules: [`AGENTS.md`](AGENTS.md).

**Design goal:** one service, few moving parts, every rubric item demonstrable, failures toggleable live, runs **offline** after build.

---

## 1. Final stack

| Layer | Choice | Why |
|-------|--------|-----|
| Backend | **Python 3.12 + FastAPI + uvicorn (1 worker) + Pydantic** | One language for ingest, roles, fusion and API. One worker keeps the in-memory snapshot + SQLite writer consistent. |
| Intelligence | **numpy, pandas, scikit-learn** (IsolationForest, TfidfVectorizer). CUSUM, MAD baseline and fusion rules are hand-written. | CPU-only, no model downloads, easy to explain |
| Validation | **jsonschema** (reuses the 10 `schemas/*.schema.json`) + stdlib `csv`/`json` | Direct schema reuse |
| Storage | **SQLite** (stdlib `sqlite3`, WAL) in a named volume + in-memory last-good snapshot | Zero setup; reset = re-seed |
| Frontend | **Static HTML/CSS/JS + Alpine.js + MapLibre (no tiles, no glyphs)**, vendored in `web/vendor/`, served by FastAPI `StaticFiles` | No npm, no build, works offline |
| Observability | **prometheus-client** `/metrics`, JSON logs to stdout, `/health`; **optional** Prometheus + Grafana (compose profile `observe`) | Minimum met; recommended tier available |
| Load test | **httpx + asyncio** script, 10/20/50 concurrency | p50/p95/p99 + error %, no extra infra |
| Tests | **pytest** | Ingest rejects, scenario assertions, fusion rules |
| Deploy | **Docker Compose**, `python:3.12-slim`, 1 required service | `docker compose up` on a clean machine |

---

## 2. System diagram

```mermaid
flowchart LR
  subgraph Sources
    DP[Data_Pack/Data_Pack<br/>mounted read-only]
    UP[UI upload · CLI · replay API]
  end

  subgraph APP[app container · FastAPI · 1 process]
    ING[Ingest<br/>detect · normalize · validate<br/>reject + log · idempotent]
    GEN[Baseline generator<br/>labelled rows]
    OBS[Observation view<br/>newest obs + effective flags per DMA]
    subgraph ROLES[Intelligence layer · app/roles]
      R1[R1 Temporal / NRW anomaly]
      R2[R2 Hydraulic stress]
      R3[R3 Citizen report NLP]
      R4[R4 Impact scorer]
    end
    FUS[Fusion policy F1–F9<br/>confidence · review_required<br/>per-DMA degraded mode]
    RANK[Ranker + crew allocator]
    FB[Fallback rule ranker]
    SNAP[(Snapshot in memory<br/>queue + per-DMA detail)]
    CASE[Cases<br/>state machine + audit]
    API[REST API + /health + /metrics]
    WEB[Static web<br/>Command · Ingest · Ops]
  end

  DB[(SQLite · WAL<br/>volume app_data)]
  PROM[Prometheus · optional] --> GRAF[Grafana · optional]
  LT[loadtest · httpx]

  DP --> ING
  UP --> ING
  ING --> DB
  GEN --> DB
  DB --> OBS --> ROLES --> FUS --> RANK --> SNAP
  OBS -. intel disabled .-> FB --> SNAP
  SNAP --> DB
  CASE <--> DB
  SNAP --> API
  CASE --> API
  WEB --> API
  API --> PROM
  LT --> API
```

The roles are **separate modules with a shared contract** (`app/roles/*.py`). They are named in the diagram, in `/api/v1/system` and in the UI factor bars.

---

## 3. Core semantics (resolve before coding)

### 3.1 Observation model: history vs. current state
- **History feeds the baseline only. Classification uses the newest observation per DMA.**
- **Newest observation** = the `dma_metric` row with the greatest `ts ≤ as_of` for that DMA. On a `ts` tie, source precedence is `scenario_* > upload > sample > generated`.
- **Effective flags** = that row's `data_quality_flags` ∪ the flags of every `dma_status` row for the DMA with `ts ≥ newest.ts` and `ts ≤ as_of` (Scenario C overlays). Status rows **never** change metric values or their `ts`.
- **Baseline window** = up to 28 daily rows strictly before the newest observation, **excluding** rows whose flags are not exactly `[ok]` (billing batches, stale and estimated rows never pollute the baseline). Stats: median + MAD of night flow, apparent loss, consumption and inflow.
- Consequences (tested):
  - DHN-003: the 11-30 billing row is history. Newest (12-01) is normal → **not flagged**.
  - Scenario B overlay (12-01T18:00, flat) becomes DHN-003's newest → still flat.
  - Scenario A: JTR-002 newest = 12-02 billing row → `billing_artifact` **while it is newest**; a later normal row clears it.
  - Scenario E: GUL-014 newest = 12-02 normalize row → uplift gone → priority falls ≈ 85 % (0.54 → 0.08); it stays #2 only because the other DMAs are near 0.

### 3.2 Simulated clock
- `as_of` comes from `app.clock`: env `AS_OF` (default `2025-12-01T18:00:00Z`), changeable via `POST /api/v1/clock`. It is persisted in the `system_state` table so it survives restart.
- **The clock never moves backwards**, except on `reset`.
- Observations with `ts > as_of` are stored but **not effective** until the clock reaches them. Upload results show a warning "future observation".
- `as_of` drives: newest-observation selection, WO age, SLA countdown, report windows (6h), pressure-event decay, and crew shift checks.

### 3.3 Feed freshness (status-driven)
- There is no live telemetry stream in the pack, so **feed status is status-driven**. A sensor's status is the latest status record (`pressure_events.feed_status` at seed, then Scenario C `sensors[]`).
- A sensor stays `live` until a newer record says `stale` / `offline`.
- `last_live_at` is shown in caveats. Advancing the clock does **not** make live sensors stale.
- `STALE_AFTER_MIN` (env, default unset = disabled) is a hook for age-based staleness with real feeds. It stays off for the demo.

### 3.4 "Rank frozen" means an evidence caveat, not a held rank
- Recompute **always** runs and ranks **always** update with new evidence (Scenario E rank refresh still works).
- For a degraded DMA, the assessment exposes `evidence_frozen_at = last_live_at` (oldest stale input). The caveat reads: "Pressure feed stale since 14:32Z. Assessment uses data up to 14:32Z."
- Degraded mode = confidence cap + `review_required` + caveat + `evidence_frozen_at`. The UI shows it as "rank frozen 14:32" in the PDF's wording, with a tooltip explaining the meaning.

### 3.5 Replay semantics: additive, idempotent, order-independent
- Replays **never delete**. Only `reset` returns to the seeded baseline.
- Every scenario replay is **idempotent**. Re-applying the same scenario reports `unchanged: n`, inserts nothing, writes no duplicate audit rows, and causes **no rejects**.
- B and C touch different entities and are **order-independent**: `reset → B → C` and `reset → C → B` give the same snapshot (tested).
- Each replay advances the clock to `max(as_of, scenario_as_of)`:

| Scenario | `scenario_as_of` | Effect |
|----------|------------------|--------|
| A | 2025-12-02T00:00Z | JTR-002 billing row becomes effective |
| B | 2025-12-01T18:00Z | no clock change at default |
| C | 2025-12-01T18:00Z | no clock change at default |
| D | 2025-12-03T00:00Z | MDP-007 multi-cause rows effective |
| E | 2025-12-02T00:00Z | WO-8831 closure (20:15Z) + normalize row effective |

Because freshness is status-driven (§3.3), advancing the clock for A/D/E does not cap every DMA.

---

## 4. Data flow (one recompute cycle)

1. **Ingest** (upload / CLI / replay / seed) → detect → normalize → validate → upsert accepted rows → log rejects → `ingest.completed`.
2. **Recompute** (debounced; a sync function guarded by a `threading.Lock`; routes call it via `run_in_threadpool`) builds the **observation view** (§3.1) at `as_of`, then runs R1–R4. A role that errors or is disabled returns `status: unavailable`.
3. **Fusion** (§6) → per-DMA `FusedAssessment`.
4. **Ranker + crew allocator** → ranked list + suggested crews (never auto-assigned).
5. **Snapshot** (versioned) = queue payload **+ precomputed per-DMA detail** (28d series, role outputs, case summary). Stored in SQLite and held in memory. `GET /queue` and `GET /dma/{id}` both serve from memory.
6. Case actions write `case` + `case_audit`. WO sync (Scenario E) triggers a recompute.

**Intelligence disabled** (`/api/v1/admin/fail/intel`) or all roles erroring → the **fallback ranker** runs on the observation view: `mode: "fallback"`, every item `review_required: true`, and a UI banner.

---

## 5. Ingest

### 5.1 Entry points (all call `ingest_file(path, source)`)
- `POST /api/v1/ingest/upload` (multipart, ≤ 5 MB, `.csv`/`.json`) → `source='upload'`
- `POST /api/v1/scenarios/{a|b|c|d|e}/replay` → `source='scenario_<x>'`
- CLI: `python -m app.cli ingest <path>` · `replay <x>` · `reset` · `clock <iso>`. The CLI is a **thin HTTP client to the running app** (`APP_URL`, default `http://127.0.0.1:8000`, sending `X-Admin-Token` from env where needed). It must not call ingest/engine functions in its own process, because that process's DB writes would never reach the server's in-memory snapshot. Tests call the functions directly in-process instead.
- Boot seed: if the DB is empty and `SEED_ON_START=true`, load all `samples/` (except `invalid_ingest.csv`, `holdout_injection.csv`) → `source='sample'`, plus the generated baseline → `source='generated'`. Then create the seed cases (§8.2) and log `seed.completed`.

### 5.2 Normalization
| Quirk | Handling |
|-------|----------|
| `data_quality_flags` pipe string | split on `\|` → array, validate against the enum |
| Literal `"null"` / empty strings | → `None` |
| Wrong `language` label | re-detect: Bangla block → `bn`; Latin + Banglish lexicon → `bn_latn`; else `en`. Original kept in `language_raw`. |
| Missing `dma_id_hint` | gazetteer alias match (NFC, chandrabindu-insensitive, case-folded) → else `dma_id=null, needs_review=true`. Bare "Mirpur" → review. |
| Missing lat/lon | allowed; `geo_source='landmark'` when mapped |
| Scenario C flag-only overlay | insert `dma_status` rows + update `sensor_feed`. **Never** create metric values or change metric `ts`. |
| Scenario E WO update | merge by `wo_id`, keep `assignee_role`, sync the linked case (§8.2) |
| `ground_truth_tag` | stored only in `metrics_eval`; never read by roles or fusion |

### 5.3 Upsert and duplicate policy
| Situation | Result |
|-----------|--------|
| Same natural key, identical values | `unchanged` (counted, not a reject) |
| Same key, same source, different values (re-replay of a scenario) | `unchanged`. Scenario files are fixed; the first apply wins. |
| Same key, **different** values within one uploaded file | reject `duplicate_key` |
| Same key as an existing `sample` row, different values, `source=upload` | reject `conflicting_duplicate` |
| **Single-key entities** (`citizen_report.report_id`, `pressure_event.event_id`, `work_order.wo_id`, `crew`, `critical_site`, `landmark`): same id, different values, **any** source | reject `conflicting_duplicate`; the stored row is kept (first received wins; reports are immutable once received). Work-order **status changes** only arrive through `work_order_update` files (merge, §8.2) or the case UI, never by re-uploading `work_orders.csv`. |

Natural keys:
- `dma_metric(dma_id, ts, source)`
- `dma_status(dma_id, ts, source)`
- `citizen_report(report_id)`
- `pressure_event(event_id)`
- `work_order(wo_id)`
- `sensor_feed(sensor_id)` (last write wins, newer `last_live_at` only)

### 5.4 Reject reasons
`schema:<field>:<rule>` · `invalid_timestamp` · `unknown_dma` · `unknown_flag` · `not_numeric` · `missing_required:<field>` · `duplicate_key` · `conflicting_duplicate`.
Each reject → an `ingest_reject` row + a WARN log + `ingest_rows_total{entity,result="rejected",reason}`. `invalid_ingest.csv` → **0 accepted, 6 rejected**.

### 5.5 Baseline generator (`app/gen/baseline.py`)
- Deterministic (`seed=42`). 28 days per DMA ending the day before that DMA's first real row.
- Anchored on the earliest real row:
  - consumption with a weekly cycle ±3% plus noise
  - inflow = consumption + a normal loss band
  - night flow ~ N(real_first, 2%), kept below inflow/24
  - flags `ok`
- Rows have `source='generated'` + `generator_version`. Documented in `docs/DATA_NOTE.md`.

---

## 6. Intelligence: roles, scores, confidence, fusion

All numbers live in **`app/fusion/config.py`** (one source of truth, versioned with `policy_version`). The tests assert against these values.

### 6.1 Role contract
```python
class RoleOutput(BaseModel):
    role: Literal["temporal", "hydraulic", "reports", "impact"]
    dma_id: str
    status: Literal["ok", "degraded", "unavailable"]
    score: float          # s_r, 0..1 (strength of the signal)
    confidence: float     # c_r = c_base_r × q_r, 0..1 (reliability of the inputs)
    pattern: list[str]
    evidence: dict        # numbers only
    data_as_of: datetime  # newest input used
    version: str
```

### 6.2 Thresholds (config table)

| Key | Value | Meaning |
|-----|-------|---------|
| `NF_UPLIFT_MIN_PCT` | 10 | night flow ≥ +10% vs baseline median **and** robust z ≥ 3 → `night_flow_uplift` |
| `NF_FLAT_PCT` | 5 | \|uplift\| < 5% = flat |
| `LOSS_WIDEN_RATIO` / `LOSS_WIDEN_MIN_KL` | 1.5 / 15 | loss ≥ 1.5 × baseline loss **and** ≥ +15 kL/d → `apparent_loss_widening` |
| `ARTIFACT_INFLOW_TOL_PCT` | 3 | `billing_artifact` = (loss < 0 **or** flag `billing_batch`) **and** inflow within ±3% of baseline |
| `SURGE_MIN_PCT` | 5 | `demand_surge` = consumption ≥ +5% **and** inflow ≥ +5% **and** night flow flat **and** loss ratio < 1.3 |
| `MULTI_CAUSE_CONS_PCT` | 12 | consumption ≥ +12% vs baseline **and** night-flow uplift → `multi_cause`. Below that, a loss with mildly higher demand stays `night_flow_uplift` + `apparent_loss_widening` (R2 still applies its ≥ +5% pressure-vs-demand discount). On the pack: MDP-007 12-01 ≈ +9%, 12-02 ≈ +10% (not multi-cause), 12-03 ≈ +17% (multi-cause). This matches the pack's `ground_truth_tag`s (leak onset 12-02, heat surge 12-03). |
| `REPORT_WINDOW_H` | 6 | reports counted in `[as_of − 6h, as_of]` |
| `REPORT_DEDUP_SIM` | 0.8 | cosine ≥ 0.8 within `REPORT_DEDUP_WINDOW_MIN` = duplicate (after explicit `duplicate_of`) |
| `REPORT_DEDUP_WINDOW_MIN` | 30 | pairwise time window for text dedup |
| `REPORT_TFIDF` | `analyzer="char_wb", ngram_range=(2,4)`, sklearn defaults otherwise (smooth idf, l2) | fitted on **all reports in the 6h window** at each recompute |
| `REPORT_TEXT_NORM` | NFC → lowercase → drop chandrabindu (U+0981) → punctuation to space → collapse spaces | applied before TF-IDF and gazetteer matching |
| `REPORT_SATURATION` | 6 | `s_reports = min(1, unique / 6)` |
| `REPORT_CLUSTER_SCOPE` | same mapped `dma_id` | duplicates only link within one DMA; links are transitive (union-find) |
| `SIGNAL_MIN` | 0.2 | a role "has signal" if s ≥ 0.2; "flat" if s < 0.2 |
| `REPORTS_HIGH` | 0.5 | ≥ 3 unique reports in the window |
| `AGREE_MIN` | 0.3 | role counts toward agreement if s ≥ 0.3 |
| `CONF_REVIEW` | 0.6 | confidence < 0.6 → `review_required` |
| `CONF_CAP_STALE` / `CONF_CAP_OFFLINE` / `CONF_CAP_REPORT_ONLY` | 0.5 / 0.35 / 0.5 | caps (F5, F3) |
| `CONF_AGREE_BOOST` / `CONF_MAX` | 0.15 / 0.9 | F4; never above 0.9 |
| `CONF_ROLE_DOWN_MULT` | 0.8 | F6 |
| Labels | high ≥ 0.75 · medium 0.5–0.75 · low < 0.5 | `confidence_label` |
| Weights (evidence) | temporal 0.5 · hydraulic 0.3 · reports 0.2 | renormalized over available roles |

### 6.3 Role scores and confidences

| Role | Score `s_r` | Base `c_base` | Quality `q_r` (multiplied) |
|------|-------------|---------------|----------------------------|
| **R1 temporal** | `0.5·s_nf + 0.5·s_loss` with `s_nf = clip((uplift% − 5)/25)` and `s_loss = clip(loss_ratio − 1.2)` when ≥ +15 kL/d. Artifact (F1) and surge-only (F2) classified on the **newest** obs. CUSUM gives the onset date (evidence only). IsolationForest gives `iforest_outlier` (evidence; +0.05 to s, capped at 1). | 0.85 (0.6 if < 7 baseline rows) | **product** of the factors of the distinct effective flags of the newest obs: `ok` 1 · `estimated` 0.7 · `interpolated` 0.8 · `stale` 0.5 · `billing_batch` 1 (handled by F1); clamped to [0.1, 1]. Example: `[stale, estimated]` → 0.5 × 0.7 = **0.35** |
| **R2 hydraulic** | `0.6·pressure + 0.4·wo`. pressure = severity {low .3, medium .6, high .9} × (1 if open, else 0.5^(hours since end / 12)) × demand factor. **Pressure vs demand** (PDF §7): if the newest obs shows consumption ≥ +5% vs baseline, the pressure term × 0.7 and evidence notes "low pressure may be demand-driven". wo = open/assigned `suspected_leak` / `pressure_survey` WOs: `clip(age_d/14)·0.6 + 0.2·[sla < 48h]` | 0.8 | sensor feed: live 1 · stale 0.4 · offline 0.25 · no sensor 0.5 |
| **R3 reports** | `min(1, unique/6)` in the 6h window (dedup: explicit `duplicate_of` → TF-IDF sim → same DMA). One incident = all reports of a DMA in the window. | `min(0.7, 0.3 + 0.1·unique)` (reports are never high-confidence) | `1 − 0.5·unmapped_fraction` (independent source: **not** affected by sensor staleness) |
| **R4 impact** | `0.5·clip(excess_loss_kl/100) + 0.3·critical + 0.2·clip(pop/60000)` (lost volume weighs most). critical = max{hospital 1, clinic .8, school .6} + 0.1 per extra site, cap 1. | 0.9 | `q_temporal` (excess loss comes from R1) |

**Quality combination:** `q_r = clamp(Π factor(f) for f in distinct effective flags, 0.1, 1)` for R1. R2 uses the single sensor-status factor. R3 uses its unmapped factor. R4 copies `q_temporal`. `c_r = c_base_r × q_r`.

**Stale/estimated flags propagate** to R1 (metrics are stale or estimated) and R2 (sensor). R3 is a separate feed and is not affected. R4 inherits R1's quality. Factor bars render each role with its own confidence (DESIGN.md: hatched segment when `q < 1`).

### 6.4 Aggregation
```
EVIDENCE_ROLES = {temporal, hydraulic, reports}           (impact is NOT an evidence role)
evidence   = Σ_r∈EVIDENCE_ROLES w_r · s_r                 (w renormalized over available evidence roles)
priority   = evidence × (0.6 + 0.4 · s_impact)           (impact scales; it never creates suspicion alone)
confidence = Σ_signal w_r · s_r · c_r / Σ_signal w_r · s_r   over r ∈ EVIDENCE_ROLES with s_r ≥ SIGNAL_MIN
             (no evidence role with signal → confidence = mean c_r of the evidence roles; the item is "no unusual pattern")
```
Impact only scales priority. It has **no weight in confidence** (it is a severity estimate, not evidence of loss). Its own `c_impact` is shown in the factor bar for transparency, and F6 still applies if R4 is unavailable (priority uses impact = 0.5 and adds a caveat).

Priority uses signal strength. Confidence uses input reliability. A stale DMA therefore **keeps its place in the queue** (no hidden leaks) but shows **low confidence + review**.

### 6.5 Fusion rules (order: classify → boosts → multipliers → caps → review)

| # | Condition | Action |
|---|-----------|--------|
| F1 | newest obs = `billing_artifact`, no night-flow uplift | priority × 0.1, **unranked**, `review_required`, next step "Meter audit / DMA review" |
| F2 | `demand_surge` only | priority × 0.3, pattern "Demand surge" |
| F7 | `multi_cause` | keep the loss priority; narrative names both causes |
| F4 | ≥ 2 of {t,h,r} with s ≥ 0.3 **and** all of them q = 1 | confidence + 0.15 |
| F6 | any role unavailable | confidence × 0.8; caveat "R2 hydraulic unavailable" |
| F3 | s_reports ≥ 0.5 **and** s_temporal < 0.2 **and** s_hydraulic < 0.2 | `report_driven`; priority × 0.7; confidence cap 0.5; next step "Verify on site" |
| F5 | q_temporal < 1 **or** sensor stale/offline | cap 0.5 (stale/estimated) or 0.35 (offline); `evidence_frozen_at`; caveat with timestamps |
| — | always | confidence = min(confidence, 0.9) |
| F8 | confidence < 0.6 | `review_required`; next step must be "verify", never "dispatch" |
| F9 | global | no `auto_dispatch` field; crew assignment is a suggestion |
| F10 | ranker (owner decision, A-17): neighbouring priorities within `TIE_EPS` 0.01 | larger estimated lost volume (`excess_loss_kl`) ranks first; `F10` added to both items' `fusion_trace` ("same suspicion → the bigger leak first") |

### 6.6 Calibration on the pack data (asserted in tests with tolerances)

> **Status: measured in code (A-17, `python -m eval.calibration`, policy-1.1).** Each case runs on its own freshly seeded temporary DB. Differences from the first (script-based) estimates are noted below the table and in TASKS.md "Decisions".

| Case | priority | confidence | Outcome |
|------|---------:|-----------:|---------|
| Fresh MDP-007 | ≈ 0.54 (RPT-1010 is outside the 6h window; pressure × 0.7 for demand +9%) | ≈ 0.84 → high | **Rank #1**, pattern `night_flow_uplift` + `apparent_loss_widening` (demand +9% < 12%, so **not** multi-cause) |
| Fresh GUL-014 | ≈ 0.51 | ≈ 0.80 (+F4 → 0.9) → high | **Rank #2** (matches the PDF example) |
| **B** DHN-003 (10 raw → **6 unique**: cluster {0001, 0002, 0003, 0008, 0010} + 0004, 0005, 0006, 0007, 0009 → s_reports 1.0) | ≈ 0.15 × 0.7 ≈ 0.11 | 0.7 → **cap 0.5** | Below GUL and MDP, `review_required`, verify first |
| **C** GUL-014 | ≈ 0.51 (keeps place) | ≈ 0.33 → **low** | Capped, review, caveat 14:32Z |
| **C** MDP-007 | ≈ 0.54 | ≈ 0.40 → **cap 0.35** | Capped, review, caveat 10:05Z |
| **A** JTR-002 | × 0.1 | — | Unranked artifact |
| **E** GUL-014 | ≈ 0.08 (measured 0.083) | 0.80 | Priority falls ≈ 85 % (0.54 → 0.08); still #2 numerically because the other DMAs are near 0; next step becomes a pressure survey (PE-4401 is still open) |

**Measured (policy-1.1):** Fresh MDP-007 0.537 / 0.84 **#1** · Fresh GUL-014 0.537 / 0.90 **#2** (F4, F10) · B DHN-003 0.108 / 0.50 (F3, F8), #3 · C GUL-014 0.537 / 0.33 (F5, F8) · C MDP-007 0.537 / 0.35 (F5, F8) · A JTR-002 0.003, unranked (F1) · D MDP-007 `multi_cause` (F7) · E GUL-014 0.083.

**Why GUL ≈ MDP before F10:** the temporal role adds the IsolationForest bonus (+0.05, §6.3) on GUL-014's outlier day, so GUL's temporal score is 0.747 (the first estimate omitted the bonus). Both DMAs land at ≈ 0.537; the owner chose rule **F10** (lost volume decides near-ties) → MDP-007 (150 kL/d) #1, GUL-014 (37 kL/d) #2.

The MDP-007 vs GUL-014 margin is small (≈ 0.54 vs 0.51) and depends on the generated baseline noise. **Tests assert that {MDP-007, GUL-014} are the top 2** (MDP-007 expected #1, logged but not asserted), plus all the threshold properties. Any weight change must re-run this table (`eval/calibration.py`).

Dedup sensitivity (measured with scikit-learn in A-14): threshold 0.8 → 6 unique, 0.7 → 6, 0.6 → 4, 0.5 → 3. F3 needs ≥ 3, so it fires across the plausible range. Tests pin **exactly 6** (and the cluster membership) at the configured values; GUL-014's 3 reports → 2 unique ({1001, 1003}, {1002}).

### 6.7 Output (per DMA)
```json
{
  "dma_id": "DMA-GUL-014", "rank": 2, "priority": 0.52,
  "pattern": ["night_flow_uplift", "apparent_loss_widening"],
  "confidence": 0.33, "confidence_label": "low", "review_required": true,
  "factors": {
    "temporal":  {"score": 0.69, "confidence": 0.30, "status": "degraded"},
    "hydraulic": {"score": 0.67, "confidence": 0.32, "status": "degraded"},
    "reports":   {"score": 0.33, "confidence": 0.50, "status": "ok"},
    "impact":    {"score": 0.59, "confidence": 0.32, "status": "degraded"}
  },
  "evidence": {"nf_uplift_pct": 18.1, "loss_kl": 72, "baseline_loss_kl": 35,
               "reports_unique": 2, "wo": "WO-8831", "wo_age_d": 13.4,
               "critical_sites": ["SITE-001", "SITE-002"]},
  "next_step": "Acoustic crew: verify before excavation",
  "caveats": ["Pressure feed stale since 2025-12-01T14:32Z. Assessment uses data up to 14:32Z."],
  "evidence_frozen_at": "2025-12-01T14:32:00Z",
  "disagreements": ["Night-flow uplift while the pressure feed is stale"],
  "alternatives": ["DMA review", "Wait for live pressure"],
  "suggested_crew": "CREW-N1",
  "case_id": "CASE-WO-8831",
  "fusion_trace": ["F5", "F8", "F10"],
  "policy_version": "policy-1.1",
  "model_versions": {"temporal": "1.0", "hydraulic": "1.0", "reports": "1.0", "impact": "1.0"}
}
```

### 6.8 Crew allocator
- Greedy over ranked items. Map next step → crew type:
  - verify/acoustic → `acoustic_survey`
  - pressure → `pressure_survey`
  - meter → `meter_audit`
  - repair → `excavation_repair`
- Only crews with `status=available` whose shift covers `as_of`, and never more than `max_jobs_per_shift`.
- Overflow → "waiting: no crew available". A human clicks Assign.

### 6.9 Fallback ranker (`app/fusion/fallback.py`)
- Uses the observation view only (no roles): `night-flow % over the 7-day median` + `open WO age` + `critical-site flag`. Artifact rule F1 is still applied.
- All items `review_required=true`, `confidence_label="low"`, `mode="fallback"`, `policy_version="fallback-1.0"`.

### 6.10 Explanations
Templates in `app/fusion/explain.py`. They are filled **only** from `evidence`, `caveats` and `next_step`; every number in the text comes from a field. No LLM in v1. Wording follows brief §15: "suspected loss", "needs verification", "unusual pattern"; never "confirmed leak", "theft" or "illegal".

| Field | Rule |
|-------|------|
| `alert_en` | **required**, always a string |
| `alert_bn` | **required**, always a string (Bangla script, PDF §8 alert style) |
| `alert_banglish` | **recommended** (PDF §6). Always present in the contract as `str \| None`; `null` only if cut (PLAN.md §7 #4). The UI hides the Banglish toggle when it is `null`. |

---

## 7. Role toggles and admin

All admin endpoints live under **`/api/v1/admin/`** and require `X-Admin-Token`:
- `POST /api/v1/admin/fail/intel` → fallback ranker
- `POST /api/v1/admin/fail/role:<temporal|hydraulic|reports|impact>` → that role returns `unavailable`
- `POST /api/v1/admin/fail/db_readonly` *(stretch)* → writes return 503, reads served from the snapshot
- `POST /api/v1/admin/restore` → clears all toggles
- `POST /api/v1/admin/reset` → drop, re-seed, clock back to `AS_OF`, recompute

**Token rules:**
- `ADMIN_TOKEN` must be set. If it is unset or empty, admin endpoints return **503 "admin disabled: set ADMIN_TOKEN"**. There is no silent default.
- If it equals `change-me`, the app logs WARN `admin.insecure_token` on start, and `/health` shows `admin_token: insecure`.
- `make env` generates a random token into `.env`.

---

## 8. Cases and audit

### 8.1 State machine
```
new → assigned → acknowledged → in_progress → resolved → closed
          │            │              │
          └────────────┴──────────────┴──→ escalated → assigned
system:wo_sync may move any open state → closed (with resolution_code)
```
- **Actor roles** (brief §4): `coordinator`, `crew_lead`, `nrw_analyst`, plus `system` (WO sync). Every transition carries `actor` (a synthetic name) + `actor_role`. The API checks the role against this table (403 with a clear message otherwise). It's a demo role switch, not authentication:

  | Role | Allowed actions |
  |------|-----------------|
  | `coordinator` | assign, escalate, close (any code), reassign after escalation |
  | `crew_lead` | acknowledge, start (`in_progress`), resolve (`leak_repaired`, `no_leak_found`, `referred`) |
  | `nrw_analyst` | resolve / close with `false_positive_reports`, `data_artifact`, `demand_surge`, `no_leak_found` (documents false positives); escalate |
  | `system` | `system:wo_sync` closure only |

- `owner` (role) and `assignee` (crew) are separate fields. The UI shows the PDF §4 set: **sent to** (assignee), **owner**, **next step**, **status**.
- Resolution codes (required on `resolved`/`closed`): `leak_repaired`, `no_leak_found`, `false_positive_reports`, `data_artifact`, `demand_surge`, `referred`. `false_positive_*` / `data_artifact` closures are the NRW analyst's "documented false positives" (PDF §4) and are listed in `docs/RESPONSIBLE_DESIGN.md`.
- Every transition writes `case_audit(id, case_id, ts, actor, actor_role, from_state, to_state, note, resolution_code, snapshot_version)` + logs `case.transition`.
- Export: `GET /api/v1/cases/{id}/audit.csv`.

### 8.2 WO → case mapping (guarantees the Scenario E audit)
- **At seed**, every work order with status ≠ closed gets a case: `case_id = "CASE-" + wo_id`, `owner = assignee_role or "control_room"`.
  - State mapping: `open → new`, `assigned → assigned`, `in_progress → in_progress`, `escalated → escalated`.
  - Seed cases: **CASE-WO-8831 (GUL-014)**, CASE-WO-9012 (MDP-007), CASE-WO-9100 (DHN-003), CASE-WO-9155 (JTR-002).
- **Auto-cases:** a DMA entering the top 3 with no open case gets `CASE-<dma_id>-<n>`, owner `control_room`, state `new`. At most one open case per DMA.
- **WO sync:** a WO update (Scenario E or an upload) applies to its case through the state machine as actor `system:wo_sync`.
  - WO-8831 `closed` → CASE-WO-8831 `→ closed`, with `closed_at`, `resolution_code=leak_repaired` and notes in the audit row.
  - The owner is preserved. It's idempotent (no second audit row on re-replay).

---

## 9. Data model (SQLite)

| Table | Key columns |
|-------|-------------|
| `system_state` | key PK, value (as_of, toggles, seed version) |
| `dma` | dma_id PK, name, zone, centroid_lat/lon, population, pipe_km, geom_json (nullable; filled from `samples/dma_boundaries.geojson` at seed: GUL-014, MDP-007) |
| `dma_metric` | dma_id, ts, consumption, night_flow, inflow, flags JSON, source, ingest_id · UNIQUE(dma_id, ts, source) |
| `dma_status` | dma_id, ts, flags JSON, source · UNIQUE(dma_id, ts, source) |
| `sensor_feed` | sensor_id PK, dma_id, feed_status, last_live_at, source |
| `pressure_event` | event_id PK, dma_id, ts_start, ts_end, severity, kpa, sensor_id, feed_status |
| `citizen_report` | report_id PK, ts, channel, text, language_raw, language_detected, landmark, dma_id, dma_source, lat, lon, duplicate_of, cluster_id, needs_review, source |
| `work_order` | wo_id PK, dma_id, opened_at, type, status, priority_hint, sla_hours, assignee_role, closed_at, resolution_code, notes |
| `critical_site`, `crew`, `landmark` | per CSV |
| `ingest_run` | id, file, entity, source, started_at, accepted, unchanged, rejected, warnings |
| `ingest_reject` | ingest_id, row_no, field, reason, raw (PII-redacted) |
| `metrics_eval` | dma_id, ts, ground_truth_tag (validation only) |
| `queue_snapshot` | version PK, as_of, mode, policy_version, payload JSON (queue + per-DMA detail) |
| `case` | case_id PK, dma_id, wo_id (nullable), state, owner, assignee, next_step, opened_at, updated_at |
| `case_audit` | §8.1 |
| `fusion_event` | snapshot_version, dma_id, rules_fired JSON, inputs JSON |

- Schema: `app/db/schema.sql`, applied on start.
- Schema extensions beyond `Data_Pack/schemas/*.json` (`source`, `language_raw`/`language_detected`, `dma_source`, `cluster_id`, `needs_review`, `geom_json`, the tables `dma_status`, `sensor_feed`, `metrics_eval`, `system_state`, cases, snapshots) are documented in `docs/DATA_NOTE.md` (brief §12 resp. 2).
- `PRAGMA journal_mode=WAL; foreign_keys=ON; busy_timeout=3000`.

---

## 10. API (v1, single source of truth for paths)

| Method | Path | Notes |
|--------|------|-------|
| GET | `/health` | DB ok, seeded, `as_of`, each role status, mode, versions, admin token state. Returns **503 until the first snapshot exists**, then 200 (compose `service_healthy` waits on it). Role failures keep 200 with `status: degraded`. |
| GET | `/metrics` | Prometheus |
| GET | `/api/v1/queue` | In-memory snapshot (**load-test target**) |
| GET | `/api/v1/dma/{id}` | **Precomputed** at recompute (series, role outputs, case). Served from memory. |
| GET | `/api/v1/map` | GeoJSON (2 polygons + approx centroid points) with rank band + degraded flag; `context` member: critical sites and landmarks (orientation only, no tiles) |
| POST | `/api/v1/ingest/upload` | → `{entity, accepted, unchanged, rejected, warnings, rejects[]}` |
| GET | `/api/v1/ingest/runs`, `/api/v1/ingest/runs/{id}/rejects` | |
| POST | `/api/v1/scenarios/{a..e}/replay` | Idempotent; returns counts + new `as_of` |
| GET/POST | `/api/v1/clock` | Read / set `as_of` (forward only) |
| GET/POST | `/api/v1/cases`, `/api/v1/cases/{id}/transition` | Body `{to, actor, actor_role, note, resolution_code?, assignee?}`; 409 invalid transition, 403 role not allowed (§8.1) |
| GET | `/api/v1/cases/{id}/audit`, `/api/v1/cases/{id}/audit.csv` | |
| GET | `/api/v1/system` | Feeds, roles, mode, versions, crew capacity, toggles |
| GET | `/api/v1/system/loadtest` | Latest `loadtest/results/results.json` for the Ops page (404 until a run exists) |
| GET | `/api/v1/rainfall` | Optional v1.1: synthetic rainfall & waterlogging advisory context (optional `?dma_id=`) |
| GET | `/api/v1/schedule` | Optional v1.1: 24-hour multi-shift crew scheduling sketch (suggestion-only) |
| GET | `/api/v1/assets/graph` | Optional v1.1: read-only synthetic DMA/trunk/valve/sensor/critical-site topology (optional `?dma_id=`) |
| POST | `/api/v1/admin/fail/{target}`, `/api/v1/admin/restore`, `/api/v1/admin/reset` | §7 |

- Every response carries the `X-Policy-Version` and `X-Snapshot-Version` headers.
- Static UI: `/` (Command), `/ingest.html`, `/ops.html`.

---

## 11. Resilience matrix

| Failure | Demo trigger | Behavior | Visible in UI |
|---------|--------------|----------|---------------|
| Intelligence unavailable | `POST /api/v1/admin/fail/intel` | Fallback ranker, all `review_required` | Banner "Fallback ranking · manual review" |
| One role down | `POST /api/v1/admin/fail/role:hydraulic` | Fuse the rest (F6) | Status strip `Roles 3/4`, caveat |
| Invalid ingest | Upload `invalid_ingest.csv` | 6 rejects logged | Reject table |
| Stale feed | Replay C | F5 per DMA | Hatch badges, caveat, strip `Pressure · degraded (2)` |
| Low confidence | Any item < 0.6 | F8 | Review chip, verify-only next step |
| DB issue *(stretch)* | `POST /api/v1/admin/fail/db_readonly` | Snapshot reads; writes 503 "read-only, retry" | Banner "Read-only · snapshot HH:MM" |

Tie-break demo: `make reset && make replay-b && make replay-c` (or C then B; same result).

---

## 12. Observability

- **Logs:** JSON lines with `ts, level, event, request_id, dma_id, snapshot_version, as_of`.
  - Events: `seed.completed`, `ingest.completed`, `ingest.row_rejected`, `scenario.replayed`, `clock.advanced`, `recompute.started/finished`, `role.failed`, `fusion.rule_fired`, `fallback.activated`, `case.transition`, `admin.toggle`, `admin.insecure_token`.
  - PII redaction filter: phones/emails → `[redacted]`. Raw report text is never logged at INFO.
- **Metrics:**
  - `http_request_duration_seconds{path,method,status}`
  - `ingest_rows_total{entity,result,reason}`
  - `recompute_duration_seconds`
  - `role_status{role}`
  - `fusion_rules_fired_total{rule}`
  - `queue_mode{mode}`
  - `case_transitions_total{to}`
  - `dma_confidence{dma}`
  - `feed_degraded{dma}`
- **Optional** `make observe`: Prometheus scrapes `app:8000/metrics`; Grafana has one provisioned dashboard.
- The Ops page shows `/health` + `/api/v1/system` + the last load-test summary even without Grafana.
- **Committed evidence:** `docs/OBSERVABILITY.md` (deliverables #7 and #8) holds a sample `/health` response, a `/metrics` excerpt, real JSON log lines (`ingest.row_rejected`, `fusion.rule_fired`, `case.transition`, `fallback.activated`, `role.failed`, `admin.toggle`, with PII redaction visible), and a **Resilience** section: for each demoed failure, the trigger command, log excerpt and UI screenshot. Grafana screenshot if the profile was built.

---

## 13. Load test (`loadtest/run.py`)

- httpx `AsyncClient` at levels **10 / 20 / 50** × 30s. 90% `GET /api/v1/queue`, 10% `GET /api/v1/dma/{id}`. Both are served from memory (§4, step 5).
- Reports p50/p95/p99, RPS and error % per level → `loadtest/results/results.json` + `docs/LOADTEST.md`.
- Targets: p95 < 300 ms, errors < 1%.
- Bonus: rerun with `/api/v1/admin/fail/intel` active.

---

## 14. Docker setup

### 14.1 Files

**`Dockerfile`**
```dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv
RUN useradd --create-home --uid 1000 app \
 && mkdir -p /var/lib/neurahack && chown app:app /var/lib/neurahack

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app/ ./app/
COPY web/ ./web/
COPY loadtest/ ./loadtest/

USER app
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
```

**`docker-compose.yml`**
```yaml
name: neurahack

services:
  app:
    build: .
    image: neurahack-app:v1
    env_file: .env
    environment:
      DATA_PACK_DIR: /data_pack
      DB_PATH: /var/lib/neurahack/neurahack.db
    ports:
      - "${APP_BIND:-127.0.0.1}:${APP_PORT:-8000}:8000"   # set APP_BIND=0.0.0.0 to expose on the LAN
    volumes:
      - ./Data_Pack/Data_Pack:/data_pack:ro
      - app_data:/var/lib/neurahack
    restart: unless-stopped

  prometheus:                      # optional: docker compose --profile observe up -d
    profiles: ["observe"]
    image: prom/prometheus:v2.53.0
    volumes:
      - ./ops/prometheus.yml:/etc/prometheus/prometheus.yml:ro
    ports: ["127.0.0.1:9090:9090"]
    depends_on:
      app: { condition: service_healthy }

  grafana:
    profiles: ["observe"]
    image: grafana/grafana:11.1.0
    environment:
      GF_SECURITY_ADMIN_PASSWORD: ${GRAFANA_ADMIN_PASSWORD:?set GRAFANA_ADMIN_PASSWORD in .env}
      GF_AUTH_ANONYMOUS_ENABLED: "true"
      GF_AUTH_ANONYMOUS_ORG_ROLE: Viewer
    volumes:
      - ./ops/grafana/provisioning:/etc/grafana/provisioning:ro
    ports: ["127.0.0.1:3000:3000"]
    depends_on: [prometheus]

  loadtest:                        # docker compose --profile test run --rm loadtest
    profiles: ["test"]
    image: neurahack-app:v1
    command: ["python", "-m", "loadtest.run", "--base", "http://app:8000",
              "--levels", "10,20,50", "--duration", "30", "--out", "/out/results.json"]
    volumes:
      - ./loadtest/results:/out
    depends_on:
      app: { condition: service_healthy }

volumes:
  app_data:
```

**`.env.example`** (`make env` copies it to `.env` and replaces the tokens with random values; `.env` is git-ignored)
```dotenv
APP_BIND=127.0.0.1
APP_PORT=8000
AS_OF=2025-12-01T18:00:00Z
SEED_ON_START=true
LOG_LEVEL=INFO
ADMIN_TOKEN=change-me
GRAFANA_ADMIN_PASSWORD=change-me
# STALE_AFTER_MIN=        # unset = status-driven freshness (demo default)
```

**`.dockerignore`**
```
.git
.env
**/__pycache__
**/.pytest_cache
Data_Pack
loadtest/results
*.pdf
*.db
```

**`requirements.txt`** (pinned)
```
fastapi==0.115.*
uvicorn[standard]==0.30.*
pydantic==2.*
jsonschema==4.23.*
numpy==2.1.*
pandas==2.2.*
scikit-learn==1.5.*
prometheus-client==0.20.*
python-multipart==0.0.*
httpx==0.27.*
pytest==8.*
```

`.gitignore` additions: `.env`, `*.db`, `loadtest/results/`.

### 14.2 Runbook (Makefile)

| Command | Does |
|---------|------|
| `make env` | If `.env` is missing: copy `.env.example` and set `ADMIN_TOKEN` / `GRAFANA_ADMIN_PASSWORD` to a random hex string. Generator chain: `openssl rand -hex 16` → `python3 -c 'import secrets;print(secrets.token_hex(16))'` → `od -An -tx1 -N16 /dev/urandom`. |
| `make up` | `make env && docker compose up -d --build` |
| `make health` | `curl -s localhost:8000/health` |
| `make logs` | `docker compose logs -f app` |
| `make reset` | `docker compose exec app python -m app.cli reset` |
| `make replay-a` … `make replay-e` | `docker compose exec app python -m app.cli replay <x>` |
| `make invalid` | `docker compose exec app python -m app.cli ingest /data_pack/samples/invalid_ingest.csv` (the CLI uploads the file to `POST /api/v1/ingest/upload`) |
| `make test` / `make test K=<pattern>` | `docker compose exec app pytest -q` / `... pytest -q -k "<pattern>"` (used by the per-task test rounds, PLAN.md §6.3) |
| `make loadtest` | `docker compose --profile test run --rm loadtest` |
| `make observe` | `docker compose --profile observe up -d` |
| `make down` / `make clean` | Stop / stop and delete the volume |

### 14.3 Startup sequence
1. Apply `schema.sql`.
2. Check `ADMIN_TOKEN` (disabled or insecure warning).
3. If the DB is empty: seed + baseline + seed cases → `seed.completed`.
4. Restore `as_of` from `system_state`, or take it from env.
5. First recompute → snapshot.
6. `/health` returns `ready`.

### 14.4 Offline assets (hour 0–1 task, committed to git)
- `scripts/vendor_assets.sh` downloads **pinned versions** into `web/vendor/` and records sha256 in `web/vendor/SOURCES.md` (with licenses):
  - `alpine.min.js` (Alpine.js 3.x)
  - `maplibre-gl.js` + `maplibre-gl.css` (MapLibre GL 4.x)
  - `fonts/`: Inter, JetBrains Mono, Noto Sans Bengali (woff2, OFL)
- The files are **committed**. The script is only for refreshing them. The app never references a CDN.
- **MapLibre offline style:** inline style object with `sources: {}` + a `background` layer only. DMA polygons/points are added as GeoJSON sources at runtime. **No `glyphs` / symbol layers**: DMA labels are HTML markers (`maplibregl.Marker`), so no font PBFs are needed.
- **Host OS:** the Makefile is POSIX (Linux, macOS, or WSL2 on Windows). On plain Windows, use the raw commands from README in PowerShell, generating the token with `python -c "import secrets;print(secrets.token_hex(16))"`. `.gitattributes` sets `* text=auto eol=lf` (plus `*.sh`, `Makefile`, `*.py` as `eol=lf`) so Windows checkouts don't break scripts in the Linux container.
- Clean-machine prerequisites: **Docker with Compose v2**. `make` is optional: README lists the raw commands (`cp .env.example .env`, edit the tokens, `docker compose up -d --build`). `make env` generates tokens with the chain in §14.2 (`openssl` → `python3 secrets` → `od` on `/dev/urandom`).
- The build needs internet once; keep `docker save neurahack-app:v1 > neurahack-app.tar` as a backup.

---

## 15. Repo layout

```
neurahack/
├─ Dockerfile  docker-compose.yml  .dockerignore  .gitattributes  .env.example  Makefile  requirements.txt
├─ README.md  CONTEXT.md  DESIGN.md  ARCHITECTURE.md  AGENTS.md  PLAN.md  TASKS.md
├─ Data_Pack/Data_Pack/...            (given; mounted read-only)
├─ app/
│  ├─ main.py  config.py  clock.py  state.py  logging.py  metrics.py  cli.py
│  ├─ contracts.py                   (shared Pydantic models, PLAN.md §3.3)
│  ├─ engine.py                      (recompute orchestrator + in-memory snapshot)
│  ├─ db/{schema.sql, conn.py}
│  ├─ ingest/{__init__.py, detect.py, normalize.py, validate.py, upsert.py, loaders.py, seed.py, scenarios.py}
│  ├─ gen/baseline.py
│  ├─ obs/view.py                    (newest observation + effective flags + baseline window)
│  ├─ nlp/{normalize.py, banglish.py, gazetteer.py}
│  ├─ roles/{base.py, temporal.py, hydraulic.py, reports.py, impact.py}
│  ├─ fusion/{config.py, policy.py, ranker.py, crews.py, fallback.py, explain.py}
│  ├─ cases/{service.py, states.py, wo_sync.py}
│  └─ routes/{queue.py, dma.py, map.py, ingest.py, scenarios.py, clock.py, cases.py, system.py, admin.py}
├─ web/
│  ├─ index.html  ingest.html  ops.html
│  ├─ css/{tokens.css, app.css}
│  ├─ js/{api.js, command.js, ingest.js, ops.js, map.js}
│  └─ vendor/{alpine.min.js, maplibre-gl.js, maplibre-gl.css, fonts/, SOURCES.md}
├─ scripts/vendor_assets.sh
├─ tests/{conftest.py, test_ingest.py, test_observation.py, test_scenarios.py, test_fusion.py, test_cases.py, test_api.py, fixtures/}
├─ eval/{eval_ground_truth.py, eval_holdout.py, calibration.py, run_all.py, RESULTS.md}
├─ loadtest/{run.py, results/}
├─ ops/{prometheus.yml, grafana/provisioning/...}
└─ docs/{DATA_NOTE.md, RESPONSIBLE_DESIGN.md, LOADTEST.md, OBSERVABILITY.md, DEMO_SCRIPT.md, architecture.png, test-rounds/F-*.md}
```

---

## 16. Demo flows and validation

### 16.1 End-to-end flows (PDF §9: show ≥ 2)
| Flow | detect | explain | prioritize | assign | monitor | recover |
|------|--------|---------|------------|--------|---------|---------|
| **1 · GUL-014 leak** | night flow +18%, loss widening, reports, open WO | case card EN/BN, evidence, caveats | #2 behind MDP-007, suggested CREW-N1 | coordinator assigns CREW-N1 to CASE-WO-8831 → crew acknowledges | Replay C → stale, conf capped, review | Replay E → WO closed `leak_repaired`, case closed, priority drops ≈ 85 % |
| **2 · DHN-003 report flood** | Replay B → 10 reports → 1 incident | "reports only, metrics flat" disagreement | below metric-backed loss, `review_required`, verify first | auto-case → assigned to acoustic verify (CREW-N1 2nd job) | crew/analyst updates | analyst closes `false_positive_reports` → documented false positive |

Both flows are scripted in `docs/DEMO_SCRIPT.md` and covered by `tests/test_scenarios.py`.

### 16.2 Validation

**Canonical snapshot** (`app/fusion/ranker.py::canonical_snapshot`), used for order-independence and idempotency tests:
- drop volatile keys: `snapshot_version`, `generated_at`, `recompute_ms`, ingest/run ids
- keep `as_of`, `mode`, `policy_version`, ranks, and everything else in the assessments
- items sorted by `dma_id`; set-like lists (`pattern`, `caveats`, `disagreements`, `alternatives`, `critical_sites`) sorted; `fusion_trace` kept in rule order (it is deterministic)
- floats rounded to 4 decimals
- serialized with `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)` → sha256

Every scenario test starts from `reset`.

| Test | Assertion |
|------|-----------|
| invalid ingest | 0 accepted, 6 rejected, expected reason per row |
| idempotent replay | replay B twice → second run `unchanged` only, 0 rejects, same snapshot hash |
| newest observation | DHN-003 not artifact at 12-01; JTR-002 artifact after A; a later normal row clears it |
| baseline exclusion | flagged rows never enter the baseline window |
| fresh ranking | {MDP-007, GUL-014} are the top 2, both confidence ≥ 0.75, DHN-003 / JTR-002 not ranked above them |
| **B** | DHN-003 `report_driven`, confidence ≤ 0.5, `review_required`, rank below GUL-014 and MDP-007 |
| **C** | GUL-014 ≤ 0.5, MDP-007 ≤ 0.35, `evidence_frozen_at` = last_live_at, metric `ts` unchanged, temporal factor `degraded` |
| **B→C and C→B** | `canonical_snapshot()` hashes are equal, and both properties hold |
| **E** | CASE-WO-8831 closed via `system:wo_sync`, owner preserved, resolution in audit, GUL-014 priority drops ≈ 85 %; re-replay adds no audit row |
| D | MDP-007 newest = 12-03 → `multi_cause` (new pattern vs. the fresh state); after the 12-02 row alone it is still not multi-cause |
| F6 / fallback | disable a role → confidence × 0.8 + caveat; disable intel → `mode=fallback`, all review |
| no auto-dispatch | no `auto_dispatch` key anywhere in the API output |

- **Committed evidence:** `eval/RESULTS.md` is written by `python -m eval.run_all` (A-24). It contains the measured §6.6 table, per-role pattern evidence per DMA (which role fired which pattern, with numbers), dedup sensitivity, ground-truth precision/recall, the holdout outcome, and the config/policy versions used. It is deliverable #4 (brief §13); the README links it.
- **Offline eval (`eval/`):**
  - patterns vs `ground_truth_tag` (precision/recall)
  - holdout (PDF §12): `holdout_injection.csv` is completed into full metric rows (consumption/inflow copied from the DMA's latest real row, flags `ok`, `source='holdout'`, documented in DATA_NOTE), applied to a **temporary DB copy** → BRD-005 flagged `night_flow_uplift`, UTT-011 not
- **Test rounds:** every task passes T1–T4 before human review, and every feature has a signed-off round report in `docs/test-rounds/` (PLAN.md §6.3–6.4). These reports are part of the validation evidence (deliverable #4).
- **CI (stretch):** GitHub Actions: `docker compose build` + `pytest`.

---

## 17. Build order

The team is **two people**. The authoritative plan, file ownership, interfaces and sync points are in [`PLAN.md`](PLAN.md); task status is in [`TASKS.md`](TASKS.md). The table below is kept only as the original 4-way breakdown of the work and maps onto the two tracks (A = Ingest + Intelligence + Fusion, B = API/cases + Web + DevOps).

| Hour | A: Ingest + data | B: Intelligence | C: Fusion + API + cases | D: Web + DevOps |
|------|------------------|-----------------|-------------------------|-----------------|
| 0–1 | schema.sql, loaders, upsert policy, seed | `config.py`, role contract, observation view | FastAPI skeleton, clock, snapshot, `/health` | Dockerfile + compose + Makefile, **vendor assets + commit**, web shell + tokens |
| 1–3 | normalize/validate/rejects, baseline generator | R1 (newest-obs classifier, MAD, CUSUM) + R3 | fusion F1–F9, aggregation, ranker, crews | Command page (queue + case card) |
| 3–5 | scenario replays A–E (idempotent), CLI, reset | R2 + R4, toggles, IsolationForest | cases + WO sync + audit, fallback, admin | Ingest page, map (offline style), Ops page |
| 5–6 | DATA_NOTE, ingest + observation tests | calibration check (§6.6), eval | scenario tests, metrics | load test + LOADTEST.md, optional Grafana |
| 6–7 | **All:** clean-machine `make up` · rehearse B, C, B+C · architecture.png · README · RESPONSIBLE_DESIGN · DEMO_SCRIPT |

**Cut line if behind:** Grafana, DB read-only toggle, map, Scenario D polish, IsolationForest.
**Never cut:** newest-observation model, F3/F5/F8, invalid-ingest rejects, idempotent B/C replays + reset, WO→case audit, load-test numbers, one-command deploy.
