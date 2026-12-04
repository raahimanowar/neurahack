# Data note

What the system reads, what it adds, and what it must not be read as.

**Scope.** This note covers the Data_Pack we ingest, the synthetic history we generate, the
schema extensions we add on top of the pack's JSON schemas, the assumptions the intelligence
layer makes, and the known limitations. It is the data half of the responsible-design pair;
the human-boundary half is [`RESPONSIBLE_DESIGN.md`](RESPONSIBLE_DESIGN.md) (B-19).

**Everything here is synthetic or anonymised.** No real person, address, phone number or
customer record is involved. The Data_Pack is immutable — we never edit, clean or move a file
under `Data_Pack/` (it is mounted read-only at `/data_pack` in Docker).

---

## 1. What we load

| Source | Entity | Loaded at | Notes |
|---|---|---|---|
| `samples/dma_master.csv` | `dma` | boot seed | 8 DMAs |
| `samples/landmark_gazetteer.csv` | `landmark` | boot seed | 8 landmarks; aliases for text mapping |
| `samples/critical_sites.csv` | `critical_site` | boot seed | 5 sites (hospital / clinic / school) |
| `samples/crews.csv` | `crew` | boot seed | 5 crews with shift windows and `max_jobs_per_shift` |
| `samples/work_orders.csv` | `work_order` | boot seed | 4 open work orders |
| `samples/pressure_events.csv` | `pressure_event` | boot seed | 3 pressure events |
| `samples/dma_metrics.csv` | `dma_metric` | boot seed | 17 real metric rows (1–4 days per DMA) |
| `samples/citizen_reports.csv` | `citizen_report` | boot seed | 5 citizen reports |
| `samples/dma_boundaries.geojson` | `dma.geom_json` | boot seed | 2 polygons, used by the map |
| `samples/invalid_ingest.csv` | — | **never seeded** | 6 rows that must all be rejected (§5) |
| `samples/holdout_injection.csv` | — | **never seeded** | offline self-test only (§6) |
| `scenarios/*` | varies | scenario replay | A–E, `source='scenario_<x>'` |

Every entry point — boot seed, upload, CLI, scenario replay — goes through the single
`ingest_file()` entry point (`app/ingest/__init__.py`), so detection, normalisation,
validation, upsert and the reject log behave identically everywhere.

**Original sample rows are never modified.** Every row carries the `source` it came from
(`sample`, `generated`, `upload`, `holdout`, `scenario_<x>`), and the upsert policy makes a
re-ingest an `unchanged` no-op rather than an update.

---

## 2. The synthetic baseline (how the history was extended)

The pack ships only **1–4 days** of metrics per DMA, but the temporal role (R1) needs a
multi-week baseline to judge "unusual". We generate **28 daily rows per DMA** ending the day
*before* that DMA's first real row.

**Method** (`app/gen/baseline.py`, generator `baseline-1.0`):

Each DMA is anchored on its earliest real row whose flags are exactly `["ok"]` and whose
inflow is present. From that anchor:

| Quantity | Rule |
|---|---|
| Consumption | `anchor × weekly cycle (±3 %, sine over the weekday) × N(1, 1 %)` |
| Apparent loss | `anchor loss × N(1, 5 %)`, floored at 0 — "small and steady when nothing is wrong" |
| Inflow | `consumption + loss` |
| Night flow | `anchor × N(1, 2 %)`, capped at `0.95 × inflow / 24` (keeps the README invariant that night flow stays below average hourly inflow) |
| Flags | `["ok"]` |
| Provenance | `source='generated'`, `generator_version='baseline-1.0'` |

**Determinism.** Each DMA gets its own `random.Random(f"{seed}:{dma_id}")` with `seed = 42`,
so the generated history is byte-identical on every run and independent of the order the DMAs
are processed in. The generator is idempotent: re-running it reports `unchanged`.

**Size.** 8 DMAs × 28 days = **224 generated rows**, on top of the 17 real sample rows.

**Why generate rather than trim the role?** A 1-day baseline would make every day look
"unusual" — the role's robust z-score and CUSUM have nothing to compare against. Generating
history gives R1 a defensible baseline while leaving every real row untouched.

---

## 3. Schema extensions (what we add beyond `schemas/*.json`)

The pack's JSON schemas are validated on ingest (`jsonschema`), but the runtime needs a few
fields the schemas do not describe. **Every extension is additive** — no pack field is
dropped or reinterpreted.

### 3.1 Columns added to pack tables

| Table | Added column(s) | Why |
|---|---|---|
| `dma_metric` | `source`, `generator_version` | Provenance: which of the 7 sources a row came from, and which generator produced it |
| `dma_metric` | `flags` (JSON array) | The pack's `data_quality_flags` pipe string is **split into an array** on ingest; the raw column name is kept in the schema, the array in the table |
| `citizen_report` | `language_raw`, `language_detected` | The pack's `language` label is often wrong. `language_raw` keeps what the file said; `language_detected` is our re-detection (Bangla block → `bn`; Latin + Banglish lexicon → `bn_latn`; else `en`) |
| `citizen_report` | `dma_source`, `needs_review` | How the DMA was resolved (`hint` / `landmark` / `text` / `none`) and whether the mapping is ambiguous and needs a human |
| `citizen_report` | `cluster_id` | The dedup cluster a report fell into (R3). Filled at scoring time, not ingest |
| `work_order`, `pressure_event` | `source` | Same provenance rule |
| `dma` | `geom_json` | The GeoJSON polygon from `dma_boundaries.geojson`, which has no CSV schema of its own |

### 3.2 Tables we add

| Table | Purpose |
|---|---|
| `ingest_run` | One row per ingest: file, entity, source, accepted / unchanged / rejected, warnings, error |
| `ingest_reject` | One row per rejected input row: row number, field, reason code, message, redacted raw |
| `dma_status` | Flag-only overlays (Scenario C). Carries **flags only** — never metric values, never a metric `ts` |
| `sensor_feed` | The latest status of each pressure sensor (`live` / `stale` / `offline`) and `last_live_at` |
| `metrics_eval` | The `ground_truth_tag` column, **moved out** of `dma_metric` so it cannot be read by the roles (see §7) |
| `queue_snapshot` | The published queue payload + the precomputed per-DMA detail, one row per version |
| `fusion_event` | Which fusion rules fired for which DMA, with their inputs |
| `cases`, `case_audit` | The operator case and its immutable audit trail |
| `system_state` | The simulated clock (`as_of`) and the seed version |

### 3.3 The `unchanged` count

`ingest_run` and the ingest API report **three** numbers, not two: `accepted`, `unchanged` and
`rejected`. `unchanged` is the count of rows that were already present and identical —
re-ingesting the same file is a no-op that changes nothing, and reporting it as `accepted`
would falsely suggest new data arrived. This is what makes a scenario replay idempotent and
visible to the operator.

---

## 4. Assumptions the intelligence layer makes

1. **Freshness is status-driven, not age-driven.** A sensor is fresh because its status
   record says `live`, not because its timestamp is recent. The pack has no live telemetry
   stream, so "how old is this data" cannot be answered by comparing timestamps. The clock
   (`as_of`) is a *simulation* control, not a data-age signal.
2. **The clock only moves forward.** `as_of` advances to `max(as_of, scenario_as_of)` on a
   replay and never goes backwards, except on an explicit `reset`. Domain logic never calls
   wall-clock time (`app/clock.as_of()`); wall-clock time is used only for log timestamps
   and metrics.
3. **History feeds the baseline only; classification uses the newest observation.** A DMA is
   judged on its newest row (`ts ≤ as_of`) plus the effective flags that newer `dma_status`
   overlays apply. Rows with any flag other than `ok` never enter the baseline window.
4. **Scenario C overlays are flag-only.** They can make the assessment degraded; they can
   never fabricate a metric value or move a metric `ts`.
5. **A leak is a pattern, not a verdict.** The system never asserts a confirmed leak, theft,
   illegal use or fraud. It says "suspected loss", "needs verification", "unusual pattern",
   "review required" — and a human closes every case.

---

## 5. Quirks handled on ingest

| Quirk | Handling | Where |
|---|---|---|
| `data_quality_flags` is a pipe-delimited string | Split on `\|` into an array; each flag validated against the enum | `app/ingest/normalize.py` |
| Literal `"null"` / empty strings | → `None` | `app/ingest/normalize.py` |
| Wrong `language` label | Re-detected; the original is kept in `language_raw` | `app/ingest/normalize.py` |
| Missing `dma_id_hint` | Resolved via the gazetteer (hint → landmark → text, NFC + chandrabindu-insensitive, case-folded). A bare "Mirpur" or no alias match → `dma_id=NULL`, `needs_review=1` — **we flag it, we never guess** | `app/ingest/normalize.py`, `app/nlp/gazetteer.py` |
| Bangla spelling variants (বেড়িবাধ / বেড়িবাঁধ) | Normalised before matching | `app/nlp/gazetteer.py` |
| Missing lat/lon | Allowed; `geo_source='landmark'` when the DMA was mapped | `app/ingest/normalize.py` |
| `ground_truth_tag` in a metrics file | Moved to `metrics_eval` and **removed** from the metric record | `app/ingest/normalize.py` |
| `billing_batch` flag | Negative apparent loss = a billing artifact, not physical loss | `app/roles/temporal.py` |
| `illegal_connection_review` WO type | A **review category only**. It never produces a verdict, and it is not a model feature | `app/roles/hydraulic.py` |
| Scenario C flag-only overlay | Inserted as `dma_status` rows + `sensor_feed` update; never metric values | `app/ingest/normalize.py` |

### The six rows of `invalid_ingest.csv`

All six must be rejected with a specific reason code and logged (never silently dropped):

| # | Row | Reason |
|---|---|---|
| 1 | `metered_consumption_kl = -50` | below the minimum of 0 |
| 2 | `ts = not-a-timestamp` | invalid timestamp |
| 3 | `dma_id = DMA-XXX-999` | not in the master list |
| 4 | `data_quality_flags = unknown_flag` | not in the enum |
| 5 | `metered_consumption_kl = abc` | non-numeric |
| 6 | empty `dma_id` | required field missing |

---

## 6. The holdout fill rule

`samples/holdout_injection.csv` gives **only** a DMA, a timestamp and a night-flow value:

| DMA | ts | Night flow | Tag |
|---|---|---|---|
| DMA-BRD-005 | 2025-12-02T00:00:00Z | 14.2 kL/h | `physical_leak_onset` |
| DMA-UTT-011 | 2025-12-02T00:00:00Z | 11.1 kL/h | `ok` (negative control) |

A metric row needs consumption and inflow too, so the offline harness
(`eval/run_all.py`, `inject_holdout`) completes the row from the DMA's **own** baseline:

- **night flow** — taken from the holdout file (this is the signal under test);
- **inflow** — the DMA's baseline median inflow scaled by the night-flow ratio, so a night-flow
  rise is matched by an inflow rise;
- **consumption** — the DMA's baseline median consumption scaled by half that ratio, so the
  extra inflow is split between extra demand and extra loss rather than all loss;
- **flags** — `["ok"]`; **source** — `holdout`.

**Why it matters:** BRD-005's baseline night flow is ≈ 8.5 kL/h, so 14.2 is a **+67 %**
rise — a genuine leak signal. UTT-011's baseline is ≈ 11.2 kL/h, so 11.1 is **flat** — the
negative control. If the fill rule made both rows look the same, the self-test would prove
nothing.

**What the fill rule produces, measured:** BRD-005 comes out at night flow **+67.2 %**,
consumption +33.6 %, excess loss 142.7 kL → patterns `night_flow_uplift`,
`apparent_loss_widening`, `multi_cause` (rule F7), priority **0.419**, rank **3**. The
negative control UTT-011 stays at priority 0 and never enters the top 3.

Note that the fill rule splits the extra inflow between demand and loss (consumption takes
half the ratio), so the injected DMA is legitimately a *multi-cause* day, not a pure leak. The
self-test asserts what actually matters: **the injected DMA surfaces with a night-flow
uplift and the negative control does not.**

**The holdout never reaches production.** The ingest path refuses to store it ("holdout is
applied only by eval/"), and the observation view excludes `source='holdout'` rows by
default. `build_view(..., include_holdout=True)` exists only for the offline harness, on a
throwaway database copy.

---

## 7. The ground truth is offline-only

`ground_truth_tag` is the pack's evaluation label. It is written to the `metrics_eval` table
and **removed from the metric record** on ingest. A test asserts that no file under
`app/roles/` or `app/fusion/` even mentions `ground_truth` or `metrics_eval` — the ground
truth cannot leak into a feature by accident, because the code that would read it does not
know it exists.

Precision and recall are therefore computed **outside** the running system, in `eval/`.

---

## 8. Limitations

1. **The baseline is synthetic.** It is generated from a statistical model, not measured. It
   is good enough to make "unusual" mean something, but it is not a hydrological simulation
   and it cannot validate the absolute level of consumption.
2. **Only 8 DMAs, 3–4 weeks.** Every measured precision/recall figure comes from a handful of
   tagged rows (see `eval/RESULTS.md`). The numbers describe *this* pack, not a population.
3. **One sensor per DMA, no telemetry.** Feed status is a status record, not a live stream, so
   "stale" and "offline" are asserted by the data, not measured by a poller.
4. **The ground truth is sparse.** Five tagged rows in total; three of them are the same DMA.
   Recall of 1.0 on that set is not a strong statistical claim.
5. **The citizen reports are short Bangla/English strings.** The TF-IDF dedup is tuned on
   exactly this kind of text (character n-grams, 2–4); it will need re-tuning on longer,
   free-form reports.
6. **No weather, no hydraulic simulation.** Demand is inferred from the consumption/inflow
   ratio, not from temperature or a hydraulic model. A heat wave looks like a demand surge
   only because the data says so.
7. **The gazetteer is incomplete.** Landmarks and aliases are a fixed list; a report naming a
   place outside it is flagged for review rather than guessed.

---

## 9. Known false positives and false negatives

These are cases the system is *expected* to get wrong, and how it is expected to behave.

### False positives (flagged, but not a leak)

| Case | Why it looks like a leak | What the system does |
|---|---|---|
| **Billing batch** (Scenario A, DMA-JTR-002) | Metered consumption jumps while the inflow stays flat → the apparent loss goes negative | Rule **F1**: priority × 0.1, the item is **unranked**, `review_required`, and the next step is a meter audit / DMA review — never a crew |
| **Demand surge** (Scenario D, DMA-MDP-007) | Consumption *and* inflow rise together, and the night flow follows | Rule **F2** (surge only) × 0.3; with a night-flow rise it is **multi_cause** (F7) and the narrative names both causes |
| **Report flood with flat meters** (Scenario B, DMA-DHN-003) | 10 citizen reports in 18 minutes | Rule **F3**: `report_driven`, priority × 0.7, confidence capped at 0.5, `review_required`, and the next step is "verify on site" — the reports are evidence to check, not evidence of a leak |
| **A DMA with no signal at all** | — | Priority ≈ 0 and `review_required`; it never reaches the actionable top of the queue |

### False negatives (a real signal we would miss)

| Case | Why we would miss it | Mitigation |
|---|---|---|
| A leak that **does not raise the night flow** | A daytime-only break, or a break in a branch small relative to the DMA's flow | R2 hydraulic (pressure) and R3 reports can still fire; the fusion keeps the DMA in the queue with a caveat |
| A leak in a DMA with **no sensor and no open WO** | No pressure evidence, no citizen reports | R1 alone has to carry it; its confidence is capped by the input quality, so it surfaces as "low confidence, review required" rather than a high-confidence miss |
| A **slow onset** spread over many days | The robust z-score needs a clear step change | The CUSUM (k = 0.5 σ, h = 4 σ) catches gradual drift, and the onset date is reported |
| A leak **during a demand surge** | The two effects overlap and partly cancel | F7 keeps the loss priority and names both causes; the disagreement is shown rather than hidden |

### The billing artifact specifically

The billing case is worth stating plainly, because it is the trap the brief cares about: a
metered-consumption jump with a flat inflow produces a **negative** apparent loss. Treating
it as a leak would send a crew to dig in the wrong place. The system ranks it **unranked**,
marks it for review, and names the meter audit as the next step. It is never "a confirmed
leak" and never a crew.

---

## 10. Out of scope for v1

- Light mode, mobile layouts, basemap tiles. The map has no tile layer; for geography it uses a
  vendored OpenStreetMap extract (§10.1).
- Live telemetry ingestion — feed status is status-driven.
- Any LLM in the pipeline. The alerts are templates filled from the assessment's own fields,
  so every number in a sentence is traceable to a field.
- Hydraulics simulation, live external weather feeds, demand forecasting.
  - Note: v1.1 adds **clearly labelled synthetic optional context** (`app/context/`): synthetic per-DMA rainfall & waterlogging correlation (`source="synthetic_context"`), a 24 h multi-shift crew scheduling sketch (suggestion-only), and a read-only synthetic upstream asset topology (`source="synthetic_topology"`, `controllable: false`). None of these alter R1–R4 scores, calibrated fusion ranks, or human-control boundaries.
- Kubernetes, extra services, GPU or model downloads.

### 10.1 Public map data (OpenStreetMap, cited)

The brief allows public OSM data with citation and recommends extending map geography. The map
draws `web/vendor/dhaka-basemap.geojson`: water, rivers and canals, main roads (motorway to
tertiary) and rail inside bbox 23.69–23.89 N, 90.33–90.47 E. It is an Overpass extract taken
on 2026-12-04, simplified and clipped by `scripts/build_basemap.py` (query in `web/vendor/BASEMAP.md`,
SHA-256 in `web/vendor/SOURCES.md`). Data © OpenStreetMap contributors, ODbL 1.0; the map shows the
credit. It is **background only**: no role, rule or score reads it, and DMA areas still come
from the data pack (2 polygons, 6 `approx` centroids).

---

## 11. Where to look

| Thing | File |
|---|---|
| Ingest entry point, reject reasons | `app/ingest/__init__.py`, `app/ingest/validate.py` |
| Quirks and normalisation | `app/ingest/normalize.py` |
| The baseline generator | `app/gen/baseline.py` |
| Upsert / idempotency policy | `app/ingest/upsert.py` |
| The observation model (baseline vs newest) | `app/obs/view.py` |
| The ground-truth boundary | `app/ingest/normalize.py` (writes `metrics_eval`), `eval/run_all.py` (reads it) |
| The measured results | `eval/RESULTS.md` |
| The DB schema | `app/db/schema.sql` |
| The seed | `app/ingest/seed.py` |
