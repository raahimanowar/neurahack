# CONTEXT.md — NeuraHack 2026 Final: Full Context

> One-stop reference for the team. Source: `neurahack_2026_problem_statement.md` (verbatim brief, primary) + `NeuraHack_2026___AI_Hackathon_Problem_Statement.pdf` + `Data_Pack/Data_Pack/` (in this repo). If this file and the brief disagree, the brief wins.
> Data path in this repo: **`Data_Pack/Data_Pack/`** (note the double folder).
> Companion docs: [`ARCHITECTURE.md`](ARCHITECTURE.md) (final v1 stack + Docker) · [`DESIGN.md`](DESIGN.md) (dark-only UI).

---

## 0. TL;DR

- **Build:** a *Water Loss & Leak Prioritization Command Platform* for a city water utility control room (WASA-style).
- **Core loop:** ingest imperfect signals → ≥3 intelligence roles → **fusion policy** (handles conflict, emits confidence / `review_required`) → **ranked queue** under crew limits → **human-owned case workflow** with audit → deployed, observable, load-tested.
- **Time / compute:** 7 hours, CPU only.
- **Live demo:** prepare **Scenario B AND Scenario C**. The judge picks one. On a tie, judges may ask for B + C together on the same baseline.
- **Biggest scoring area:** Intelligence & Fusion (**25 pts**). Next is the Operator App & Case Workflow (**20 pts**).
- **Never:** claim theft or illegal use, auto-change billing, control valves, auto-dispatch, or show high confidence on stale data.

---

## 1. Evaluation Rubric (100 points) — THE MARKING SCHEME

| # | Dimension | What is judged | Pts |
|---|-----------|----------------|:---:|
| 1 | **Intelligence and fusion** | ≥3 **distinct** roles that **all affect rank**; fusion policy **handles conflict**; **confidence or `review_required` is emitted** | **25** |
| 2 | **Operator app and case workflow** | Ranked queue with **visible factors**; evidence and explanations; case **assign → act → resolve/escalate with audit** | **20** |
| 3 | **Data ingest and scenarios** | **≥2 source types**; **schema validation**; **invalid rows rejected and logged**; **scenarios B and C replay correctly**; **extended history labelled** | **15** |
| 4 | **Resilience and safe behavior** | **Per-DMA degraded mode** on stale data; **fallback ranker**; **human review, no auto-dispatch**; **safe wording** | **15** |
| 5 | **Deployment, observability and load test** | **Reproducible launch** (compose or Kubernetes); **health, logs or metrics**; **latency and errors reported** | **15** |
| 6 | **Documentation and problem understanding** | Operational challenges, **documented architecture and data flow**, **key assumptions**, **limitations**, **setup instructions** | **10** |
| | **Total** | | **100** |

### 1.1 How to collect every point (rubric → concrete evidence)

| Rubric item | What we must show / ship |
|-------------|--------------------------|
| ≥3 distinct roles | Four named modules `app/roles/{temporal,hydraulic,reports,impact}.py` visible in the architecture diagram, `/api/v1/system` **and** the UI (per-role score + confidence on each case) |
| All roles affect rank | Every ranked item shows each role's contribution in its factor breakdown. Toggling a role off changes the rank (demo it). |
| Fusion handles conflict | Explicit policy layer with rules such as "reports ↑ while SCADA flat → verification-first, lower hydraulic confidence". Shown live in Scenario B. |
| confidence / review_required | API + UI field on every case: `confidence` (0–1 or low/med/high) + `review_required: true/false` + reasons |
| Ranked queue, visible factors | Queue table: rank, DMA, pattern, priority, per-role factor bars (temporal, hydraulic, reports, impact) with per-role confidence, confidence, caveats, suggested crew |
| Evidence & explanations | Case card like §8 below: pattern, evidence numbers, impact, next step, caveat. Bangla version too. |
| assign → act → resolve/escalate + audit | Case state machine + audit log (who, when, from→to, note). Show owner, assignee, next step, status on ≥1 high-priority case. |
| ≥2 source types | e.g. DMA metrics + citizen reports + work orders + pressure events (we have 8 sources) |
| Schema validation | Validate every row against `schemas/*.json` (after CSV normalization) |
| Invalid rows rejected & logged | `invalid_ingest.csv` → 6 rejections with reasons in logs + a visible ingest-errors view/endpoint |
| B and C replay correctly | CLI/API/file-watcher replay command, rehearsed. See §9. |
| Extended history labelled | Generated baseline rows with `source=generated` (original rows unchanged) + data note |
| Per-DMA degraded mode | Stale/offline per DMA (not global): badge, last-live timestamp, "rank frozen" caveat (`evidence_frozen_at`; ranks still update, see ARCHITECTURE.md §3.4), confidence capped |
| Fallback ranker | If the model/role service is down → rule-based ranker + `review_required` + banner |
| Human review, no auto-dispatch | Low confidence → review queue; system only *recommends*, humans assign |
| Safe wording | "suspected loss", "needs verification", "unusual pattern". Never "theft" or "confirmed leak". |
| Reproducible launch | `docker compose up` + README prerequisites + data load + health check |
| Health, logs, metrics | `/health`, `/metrics` (prometheus-client), structured logs for ingest, fusion and case events |
| Latency & errors | Load test (httpx + asyncio script, 10/20/50 concurrency) on `GET /api/v1/queue`: p50/p95/p99 + error rate at N concurrency, saved report |
| Docs | Architecture diagram, data flow, assumptions, limitations, setup, data note, responsible-design note |

---

## 2. Format & Rules

| Item | Value |
|------|-------|
| Final duration | **7 hours** |
| Compute | **CPU only** (no GPU needed) |
| Dataset | `Data_Pack/` (schemas, samples, scenario replays) |
| Simulator | **None.** Integrate the provided data; you may extend it (documented). |
| Demo | Show the queue, evidence and case flow. **Prepare B and C**; judge picks one. |

### Tracks
- **Application:** operator queue/map, case workflow, explanations
- **AI / decision intelligence:** ≥3 intelligence roles, fusion, ranking, uncertainty
- **Deployment and testing:** deploy, observe, degrade safely, load test

---

## 3. Problem Summary

City utilities lose much of their water as **NRW (non-revenue water)**: leaks, failed joints, metering errors, DMA boundary issues. Crews are limited. Signals are imperfect and overlapping: night-flow drift, pressure events, long-open work orders, and duplicated or vague citizen complaints. Wrong prioritization wastes crews. Overconfident automation on delayed SCADA misleads operators.

**The platform must:**
- watch DMA-level indicators and open work;
- flag **more than one type** of risk pattern, with evidence + uncertainty;
- read citizen reports **without mistaking a viral post for truth**;
- rank what to investigate (**SLA, critical sites, crew limits**);
- **fuse** agreeing and conflicting signals and state confidence;
- support **human-owned cases** (assign, acknowledge, escalate, close, audit);
- **explain** every recommendation with inspectable evidence;
- stay **observable** when ingest or a model fails;
- handle **modest load** on one documented API path.

**Background scene:** a busy evening. Low-pressure complaints are climbing. One DMA's night flow has risen for a week. A billing batch has skewed readings elsewhere. Only **one night crew** is free. Social media repeats rumors. The coordinator must decide: *physical loss or data artifact? Impact on schools and clinics? Safe next step (verify / acoustic survey / DMA review)? Does the UI admit what it doesn't know when pressure data stops updating?*

### MUST NOT
- prove illegal use / give fraud or theft verdicts
- change billing or service automatically
- control physical valves / autonomous shutoffs
- show high confidence on stale or missing data

---

## 4. Users

| Role | Need |
|------|------|
| Control room coordinator | Ranked priorities, confidence, assign cases |
| Crew / leak detection lead | Why this site, where, update status |
| NRW analyst | Validate signals, document false positives |

**Required:** at least one high-priority case must show **who it was sent to, who owns it, the next step, and its status**. Roles can be simplified in the UI (e.g. a role switcher).

**How we show the roles:** an **"Acting as"** switcher (Coordinator · Crew lead · NRW analyst) in the status strip. Each case action records `actor` + `actor_role` in the audit, and each role sees the actions that fit its need (ARCHITECTURE.md §8.1). Flow 2 ends with the **NRW analyst** documenting a false positive.

---

## 5. Scope

- **In scope:** synthetic IDs, DMA geometry, time-series metrics, pressure, work orders, citizen reports, multi-model fusion, case audit, operator UI, deploy, health/metrics, load test, data methodology note.
- **Out of scope:** production SCADA/CIS, real customer PII, autonomous shutoffs/billing action, fraud/theft verdicts, organizer world simulator.

---

## 6. Functional Requirements

| Priority | Capability |
|----------|-----------|
| **Mandatory** | Ingest **≥2 source types** (the markdown brief writes "> 2"; we ingest **8**: DMA master, metrics, citizen reports, work orders, pressure events, critical sites, crews, landmark gazetteer, plus DMA boundaries and the scenario JSONs, so both readings are met) |
| **Mandatory** | **≥2 risk pattern types** with evidence (not only threshold coloring) |
| **Mandatory** | **Ranked queue** with explicit ranking factors |
| **Mandatory** | Lower confidence or safe fallback when data is **missing, late, or conflicting** |
| **Mandatory** | Case workflow: **assign → act → resolve/escalate** with visible status |
| **Mandatory** | **Operator-facing app** (working UI; a notebook alone does NOT count) |
| **Mandatory** | Meaningful AI / ML / NLP / stats / optimization (not decorative) |
| **Mandatory** | Reproducible deploy, observability, resilience demo, load-test evidence |
| Recommended | Map or ward context; citizen-report NLP (BN/EN); Bengali/Banglish alert sample |
| Optional | Rainfall context, crew scheduling sketch, asset graph |

**Optional capabilities (implemented in v1.1 as additive, calibration-safe context; owner decision 2026-12-04):** rainfall context (`GET /api/v1/rainfall`, synthetic labelled `source="synthetic_context"` + waterlogging report correlation), 24 h multi-shift crew scheduling sketch (`GET /api/v1/schedule`, suggestion-only, never auto-dispatched), and read-only synthetic asset graph (`GET /api/v1/assets/graph`, `read_only: true`, `controllable: false`, zero valve control). Live external weather feeds remain out of scope (§12.5). Public OSM data is used only as map background (a vendored, cited OpenStreetMap extract; owner decision 2026-12-04), never by the intelligence layer. The 6 DMAs without polygons are shown as `approx` centroid circles.

---

## 7. Intelligence: ≥3 Roles + Fusion (25 pts)

Each role must be **clearly identifiable** in the architecture **and** the demo (module, service or pipeline stage). **All feed a single fusion + ranking outcome.**

| Role | Example techniques (CPU-friendly) | Our data hook |
|------|-----------------------------------|---------------|
| **Temporal / NRW anomaly** | Baseline, CUSUM, STL, isolation forest, night-flow regression | `dma_metrics` night flow + apparent loss vs each DMA's own baseline; billing-artifact detector (negative loss + `billing_batch`) |
| **Hydraulic / stress** | Pressure vs demand; work-order age; hybrid rules + learned weights | `pressure_events`, `work_orders` (age, SLA), feed status |
| **Citizen reports** | Dedup, cluster, landmark→DMA; TF-IDF / small text models | `citizen_reports` + `landmark_gazetteer`; BN/EN/Banglish |
| **Impact ranker** | LightGBM/sklearn; multi-criteria score with constraints | `critical_sites`, `dma_master` (population), `crews` (capacity), SLA |
| Explanation (optional) | Template or RAG/LLM bound to stored metrics (**do not invent readings**) | Case card EN + BN |

### Fusion (MANDATORY)
- A dedicated **policy layer** combines role outputs and **resolves conflict**.
- Canonical example: **reports spike while SCADA stays flat → verification-first + lower hydraulic confidence.**
- Emits a **confidence value** and/or **`review_required`**.

### NOT sufficient (will lose points)
- a single global anomaly score
- static dashboard colors that don't reflect real signals
- a chatbot unrelated to the queue

### Fusion rules (our design → ARCHITECTURE.md §6.5)
- Metrics anomaly + reports + pressure agree → high suspicion, confidence high if feeds are fresh (F4).
- Reports high, metrics flat → `pattern=report_driven`, **verification-first**, confidence ≤ 0.5, `review_required=true` (F3).
- Negative apparent loss or `billing_batch` flag **on the newest observation** → `pattern=billing_artifact`, suppress leak score, recommend meter audit / DMA review (F1).
- Consumption + inflow up together, night flow flat → `pattern=demand_surge` (not loss). If night flow also up → **multi-cause** (Scenario D) (F2, F7).
- Feed `stale`/`offline` → cap confidence, show the "rank frozen" caveat with `evidence_frozen_at` = last-live time (ranks still update), `review_required=true` (F5).
- Exact thresholds, formulas and calibration: ARCHITECTURE.md §6 (`app/fusion/config.py`).
- Role missing or down → fuse the remaining roles, surface "role X unavailable" and lower confidence (F6).
- Low confidence → never auto-dispatch; goes to the human review queue (F8, F9).

---

## 8. Decision Support & Explainability

High-impact items must be inspectable. Illustrative case card (figures from the PDF). Against our data for GUL-014: +18% night flow, WO-8831 open 13d, clinic in DMA and **Rank #2** all match; the data has 3 reports (not 7), and the 45-min delay is illustrative (Scenario C: stale since 14:32Z).

```
PRIORITY CASE: DMA-GUL-014 | Rank #2
Pattern:   Night-flow uplift + report cluster
Evidence:  +18% vs 28d baseline; 7 reports in 6h; WO-8831 open 13d
Impact:    NRW band 42-55 kL/day; clinic within 400m
Next step: Acoustic crew - verify before excavation
Caveat:    Pressure feed delayed 45 min (rank frozen 14:32)
```

Must also:
- show **where signals disagree**;
- show **alternatives considered**;
- make clear **what humans still have to decide**.

Illustrative **Bangla alert** (wording may vary), verbatim from the brief:

> মোহাম্মদপুরের বেড়িবাঁধ এলাকায় গত ৬ ঘণ্টায় পানির চাপ কম থাকার ৭টি অভিযোগ এসেছে। DMA-GUL-014 এলাকায় রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে ১৮% বেশি। পানির চাপ মাপার সেন্সর থেকে তথ্য আসতে ৪৫ মিনিট দেরি হচ্ছে। তাই এই মূল্যায়নের ওপর আস্থা মাঝারি। পরবর্তী নিরাপদ পদক্ষেপ হলো শব্দ শনাক্তকারী যন্ত্র দিয়ে পাইপে লিক আছে কি না যাচাই করতে মাঠে দল পাঠানো।

Our `alert_bn` template follows this structure (place · report count · night-flow uplift · feed caveat · confidence word · safe next step), filled only from evidence fields. Meaning: *"In the last 6 hours, 7 complaints of low water pressure came from the Beribadh area of Mohammadpur. Night flow in DMA-GUL-014 is 18% above normal. Pressure-sensor data is delayed by 45 minutes, so confidence in this assessment is moderate. The next safe step is to send a field team with an acoustic leak detector to verify whether the pipe is leaking."*

Note: the starter data has only a few days of history, so **you must extend your baseline and document it** in the data note.

---

## 9. Scenarios (Data_Pack/Data_Pack/scenarios/)

Ingest via a documented **CLI, API, or file watcher**. Where possible show **≥2 end-to-end flows: detect → explain → prioritize → assign → monitor → recover.**

| ID | Condition | Expected behavior | File(s) |
|----|-----------|-------------------|---------|
| A | Billing-cycle consumption spike | Distinguish artifact vs physical loss; adjust confidence | `scenario_a_billing_spike/dma_metrics_overlay.csv` |
| **B** ⭐ | Many duplicate reports, stable DMA metrics | Report-driven suspicion; **verification-first**; **dedup** | `scenario_b_report_flood/citizen_reports_burst.csv`, `dma_metrics_overlay.csv` (flat) |
| **C** ⭐ | Stale / delayed pressure ingest | **Degraded mode; timestamps; no false high certainty** | `scenario_c_stale_pressure/pressure_feed_status.json` |
| D | Heat demand + real leak in one DMA | Multi-cause narrative | `scenario_d_combined_stress/dma_metrics_overlay.csv` |
| E | WO closed; metrics normalize | Case closed in audit; rank refresh | `scenario_e_case_closure/work_order_update.json`, `dma_metrics_normalize.csv` |

### Scenario details (from the data)

**A — Billing spike (JTR-002, 2025-12-02):** consumption 612, inflow 462, flag `billing_batch` → apparent loss **−150**. It's an artifact, so don't raise the leak rank. Lower confidence, suggest meter audit.

**B — Report flood (Dhanmondi 27 / DHN-003, 17:00–17:18Z, 10 reports):**
- Only 4 have `duplicate_of` (0002, 0003, 0008, 0010 → 0001). The rest need text/time similarity.
- 0008 and 0010 are exact copies of 0001's text. 0003 is an EN translation.
- 3 have no `dma_id_hint` (0005, 0007, 0009). Map them via the landmark column / gazetteer (`Dhanmondi` alias).
- Most have no lat/lon. 0006 mentions জলাবদ্ধতা (waterlogging), which is noisy or ambiguous.
- Metrics overlay at 18:00Z: DHN-003 **flat** (382 / 12.4 / 391.5) and pressure sensor `live`.
- ✅ Expected: one dedup'd cluster (~10 raw → few unique), **report-driven suspicion**, **verification-first**, moderate/low confidence, `review_required=true`, **not** ranked above real metric-backed leaks.

**C — Stale pressure (`pressure_feed_status.json`), `global_ingest_status: degraded`:**

| Sensor | DMA | feed_status | last_live_at |
|--------|-----|-------------|--------------|
| SNS-GUL-14A | **DMA-GUL-014** | **stale** | 2025-12-01T14:32Z |
| SNS-MDP-07B | **DMA-MDP-007** | **offline** | 2025-12-01T10:05Z |
| SNS-DHN-03 | DMA-DHN-003 | live | 2025-12-01T18:00Z |

- The overlay (ts 18:00Z) has **flags only, no values**: GUL-014 `[stale, estimated]`, MDP-007 `[stale]`.
- ✅ Expected: apply per-sensor status + last_live_at; **retain last known readings with their original observation timestamps**; overlay ts = when flags apply; **lower confidence for affected DMAs**; per-DMA degraded badge; "rank frozen 14:32" style caveat; no high certainty.

**D — Combined stress (MDP-007):** 12-02 loss 163, NF 24.1 (leak); 12-03 loss 167, NF 24.3, consumption 598 (leak + heat). ✅ Narrative: "demand surge **and** suspected physical loss".

**E — Case closure:** `WO-8831 → closed`, closed_at 2025-12-01T20:15Z, resolution `leak_repaired`, notes "Acoustic survey confirmed joint leak; clamped." GUL-014 12-02 normalizes (NF 18.9, loss 38).
- ✅ Expected: merge by `wo_id`, **preserve owner** (`crew_lead_night`), record status change + closure time + resolution + notes **in the audit history**, ingest the metric as a new observation, **refresh ranking** (GUL-014 drops).

---

## 10. Application Resilience (15 pts, with safe behavior)

Demo **at least one** (more is better):

| Condition | Expected behavior |
|-----------|-------------------|
| Model service unavailable | **Fallback ranker + manual review flag** |
| Invalid ingest | **Reject + log** |
| Low confidence | **Human review; no auto-dispatch** |
| DB/cache issue | Retry, cached snapshot, or degraded read-only UI |
| One role down | **Fuse remaining roles; surface gap** |

> "Behavior that is clear and demonstrable matters more than exotic infrastructure."

Make failures toggleable for the demo (e.g. env flag or admin endpoint `POST /api/v1/admin/fail/{target}`, see ARCHITECTURE.md §7).

---

## 11. Deployment & Testing (15 pts, with observability)

| Area | Minimum |
|------|---------|
| **Deploy** | Reproducible launch with one documented command or short sequence: `docker compose up`, Kubernetes (manifests/Helm/Kustomize on kind/minikube/k3s), or equivalent. Document **prerequisites**, **how to load the Data_Pack**, **how to confirm health**. |
| **Observe** | Health + logs or metrics (API, ingest, intelligence workers); **fusion/case events logged** |
| **Load** | Test **one meaningful path** (prioritization API, ingest, or dashboard backend); report **latency/errors at modest concurrency** |
| **Hygiene** | No hard-coded secrets (`.env` + `.env.example`); validate input; **redact PII in logs** |

Plain logs meet the minimum. **CI/CD and Prometheus/Grafana are recommended** (bonus polish).

---

## 12. Data Pack (in repo: `Data_Pack/Data_Pack/`)

### 12.1 Inventory

| File | Rows | Content |
|------|-----:|---------|
| `samples/dma_master.csv` | 8 | DMA id, name, zone, centroid, population, pipe km |
| `samples/dma_metrics.csv` | 17 | Daily: consumption, night flow, inflow, flags, ground truth |
| `samples/citizen_reports.csv` | 5 | Reports BN/EN/Banglish |
| `samples/work_orders.csv` | 4 | WOs with SLA hours |
| `samples/pressure_events.csv` | 3 | Pressure drops with sensor + feed status |
| `samples/critical_sites.csv` | 5 | 2 clinics, 2 schools, 1 hospital |
| `samples/crews.csv` | 5 | Shifts and availability |
| `samples/landmark_gazetteer.csv` | 8 | Landmark → DMA with aliases |
| `samples/dma_boundaries.geojson` | 2 | Polygons for **GUL-014, MDP-007 only** |
| `samples/invalid_ingest.csv` | 6 | Must be rejected + logged |
| `samples/holdout_injection.csv` | 2 | Optional self-test (partial rows) |
| `schemas/*.schema.json` | 10 | dma_master, dma_metrics, citizen_reports, work_orders, pressure_events, critical_sites, crews, landmark_gazetteer, pressure_feed_status, work_order_update |

### 12.2 Metric conventions (README)
- `ts` UTC. A daily row at `T00:00:00Z` = the day starting then.
- `night_flow_kl_h` = min overnight flow (kL/h), constant within a day. Intraday overlays (B at 18:00Z) carry the same day's value.
- **Apparent loss = `inflow_kl − metered_consumption_kl`**. Small and steady normally; widens when a leak starts.
- Night flow < `inflow_kl / 24` always.
- **Billing batch:** raises consumption only → apparent loss **negative** = artifact signature, **not a leak**.
- **Demand surge (heat):** consumption and inflow up together, night flow flat, loss ≈ same.
- Measure change vs **each DMA's own baseline**, not absolute levels.
- All timestamps UTC (Z). Bangladesh = UTC+6.

### 12.3 DMAs & their story

| DMA | Name | Pop | Days | Apparent loss | Night flow | Story |
|-----|------|----:|:----:|---------------|-----------|-------|
| **GUL-014** | Mohammadpur Beribadh | 42k | 4 | 35→42→55→**72** | 18.2→**21.5** (+18%) | Slow **leak onset** (12-01). Clinic + school. WO-8831 open since 11-18. |
| **DHN-003** | Dhanmondi Rd 27 W | 31k | 4 | 9.8→10.2→**−129**→9.5 | ~12.4 flat | **Billing artifact** 11-30. Scenario B flood target. |
| **MDP-007** | Mirpur-10 Block A | 55k | 4 | 10→10→**155**→**160** | 15.0→15.2→**22.8→23.4** | Heat surge 11-29, then **sharp leak** 11-30. |
| JTR-002 | Jatrabari Kadamtali | 47k | 1 | 15 | 14.1 | Hospital; WO-9155; Scenario A target |
| UTT-011 | Uttara Sector 7 | 38k | 1 | 7 | 11.2 | Holdout negative control |
| BRD-005 | Johnson Road | 29k | 1 | 22 | 8.5 | Holdout leak target (NF→14.2) |
| MOT-012 | Motijheel Commercial | 12k | 1 | 12 | 7.1 | Normal |
| MDP-019 | Mirpur-12 Pallabi | 61k | 1 | 10 | 16.2 | Normal (2nd "Mirpur" DMA → ambiguity) |

### 12.4 Other entities
- **Work orders:**
  - WO-8831 GUL-014 suspected_leak **open**, high, SLA 36h, `crew_lead_night`, opened 11-18 (13 days)
  - WO-9012 MDP-007 pressure_survey **assigned**, medium, 72h, `zone_engineer_mirpur`
  - WO-9100 DHN-003 meter_audit open, low, 120h, `null`
  - WO-9155 JTR-002 suspected_leak open, medium, 48h, `null`
- **Pressure events:**
  - PE-4401 GUL-014 from 12-01 14:00 (ongoing), medium, 142 kPa
  - PE-4402 MDP-007 11-30 18–22h, **high**, 128 kPa
  - PE-4403 DHN-003 11-30 08–10h, low, 155 kPa
- **Crews (evening 12-01):** **only CREW-N1** (night acoustic, GUL base, max **2 jobs**) is available. N2 (excavation) busy. D1/D2/D3 off shift. → The ranker must respect crew capacity.
- **Critical sites:** SITE-001 clinic + SITE-002 school (GUL-014), SITE-003 clinic (DHN-003), SITE-004 school (MDP-007), SITE-005 **hospital** (JTR-002).

### 12.5 Known data quirks (handle in ingest; judges check this)
- `data_quality_flags`: a string in CSV (`ok`, `stale|estimated`), an **array** in the schema → split on `|`. Enum: `ok, estimated, stale, interpolated, billing_batch`.
- `duplicate_of` is set on only some duplicates → text/time similarity needed.
- Mixed **Bangla / English / Banglish**, and **language labels are wrong**:
  - RPT-1010 and RPT-1020 are Banglish labelled `en`.
  - RPT-1003 is pure Bangla labelled `mixed`.
- Some reports lack lat/lon or are ambiguous.
- Scenario C overlay has **flags but no metric values**.
- `work_orders.csv` writes a missing `assignee_role` as the **literal string `null`**.
- Some reports have no `dma_id_hint` → map via landmark/text (gazetteer is **incomplete**). Bare "Mirpur" or no alias match → **flag for review, don't guess**.
- Bangla spelling variants (বেড়িবাধ / বেড়িবাঁধ) → normalize.
- `billing_batch` → negative apparent loss = artifact.
- `ground_truth_tag` → **offline validation ONLY**, never a model feature.
- `illegal_connection_review` WO type exists in the schema → review category only, **never a verdict**.

### 12.6 `invalid_ingest.csv` — 6 rows, all must be rejected + logged
1. `metered_consumption_kl = -50` → below minimum 0
2. `ts = not-a-timestamp` → invalid timestamp
3. `dma_id = DMA-XXX-999` → not in the master list
4. `data_quality_flags = unknown_flag` → not in the enum
5. `metered_consumption_kl = abc` → non-numeric
6. empty `dma_id` → required field missing

### 12.7 `holdout_injection.csv` (optional self-test)
- BRD-005 12-02 NF 14.2 (`physical_leak_onset`, +67%) and UTT-011 12-02 NF 11.1 (`ok`, negative control).
- Only night flow is given → **supply the missing fields** (consumption, inflow, flags) in a documented test.

### 12.8 Team data responsibilities (required)
1. Load all baseline sample files (+ geojson if mapping). Run `invalid_ingest.csv` separately. Optionally run the holdout.
2. Schema-matching ingest; document any extensions.
3. **Extend metrics history** (e.g. 28-day baseline per DMA). **Keep original rows unchanged; mark generated rows.**
4. **Data note (required):** augmentation method, assumptions, limitations.
5. Public weather/OSM data is allowed with citation. Small generators are allowed (leak onset, billing artifact, report clusters, stale flags) and must be documented.
6. Spend time on the **platform + fusion**, not hydraulics simulation.

### 12.9 Timeline (UTC; local = +6h)
| Time | Event |
|------|-------|
| 11-18 08:00 | WO-8831 opened (GUL-014) |
| 11-28 → 12-01 | Daily metrics for GUL/DHN/MDP |
| 11-29 | MDP-007 heat surge |
| 11-30 | DHN billing batch; MDP leak onset; MDP pressure event 18–22h |
| 12-01 | GUL leak onset |
| 12-01 10:05 | MDP sensor last live (offline) |
| 12-01 14:00 | GUL pressure event starts |
| 12-01 14:32 | GUL sensor last live (stale after) |
| 12-01 16:00 | Night shift: CREW-N1 available |
| 12-01 16:05–16:14 | GUL reports (3, one duplicate) |
| 12-01 17:00–17:18 | **Scenario B** Dhanmondi flood |
| 12-01 18:00 | B/C overlay timestamp |
| 12-01 20:15 | **Scenario E** WO-8831 closed |
| 12-02 / 12-03 | Scenario A, D, E metric rows |

---

## 13. Required Deliverables (submit all)

1. Working end-to-end application
2. Setup and deployment instructions (dependencies, how to run)
3. **Architecture diagram:** ingest → roles → fusion → app → monitoring
4. Evidence for ≥3 intelligence roles + **validation approach**
5. Operator UI: queue and/or map, cases, explanations
6. **Data note** + **responsible-design note** (human review boundaries)
7. Observability evidence (metrics/logs/dashboards)
8. Resilience demonstration
9. **Load-test method and results**
10. Live demonstration ready

**Recommended extras:** automated ingest tests; **model/policy version in API responses**; case audit export (CSV/JSON).

### 13.1 Deliverable → artifact → owner task
Judges may review artifacts separately, so every deliverable is a committed file or a runnable command.

| # | Deliverable | Committed artifact | Task |
|---|-------------|--------------------|------|
| 1 | Working end-to-end application | the repo + `make up` | all; J-01 |
| 2 | Setup and deployment instructions | `README.md` (prereqs, `make up`, raw/Windows commands, Data_Pack load, health check) | B-19 |
| 3 | Architecture diagram | `docs/architecture.png` (+ mermaid in ARCHITECTURE.md §2) | B-19 |
| 4 | Evidence for ≥ 3 roles + validation approach | **`eval/RESULTS.md`** (measured calibration, per-role pattern evidence, dedup sensitivity, ground-truth precision/recall, holdout) + `docs/test-rounds/` | A-24; feature rounds |
| 5 | Operator UI | `/`, `/ingest.html`, `/ops.html` | B-12, B-12b, B-13, B-14, B-15 |
| 6 | Data note + responsible-design note | `docs/DATA_NOTE.md`, `docs/RESPONSIBLE_DESIGN.md` | A-25, B-19 |
| 7 | Observability evidence | **`docs/OBSERVABILITY.md`** (sample `/health`, `/metrics` excerpt, JSON log lines for ingest/fusion/case/fallback events, Grafana screenshot if built) | B-07, B-19 |
| 8 | Resilience demonstration | **`docs/OBSERVABILITY.md` §Resilience** (per failure: trigger, log excerpt, UI screenshot) + live Ops page + DEMO_SCRIPT | B-15, B-19 |
| 9 | Load-test method and results | `docs/LOADTEST.md` + `loadtest/results/results.json` | B-16 |
| 10 | Live demonstration ready | `docs/DEMO_SCRIPT.md` + rehearsal | B-19, J-02 – J-04 |

> Judges can review the load-test report and other artifacts separately, so ship them as files in the repo.

---

## 14. Pre-Demo Checklist

- [ ] ≥2 ingest source types operational
- [ ] ≥3 intelligence roles named and demonstrated
- [ ] Fusion policy shown on conflicting or multi-role signals
- [ ] Ranked queue with visible factors
- [ ] ≥2 risk pattern types with evidence
- [ ] Case: owner, status, ≥1 transition (assign/ack/close/escalate)
- [ ] Stale or missing data handled safely (**rehearse C**)
- [ ] Report flood without over-certainty (**rehearse B**)
- [ ] Deploy steps work on a **clean machine**
- [ ] Architecture diagram + load-test results (latency + errors)
- [ ] Operator-facing application (not a notebook-only demo)
- [ ] Safe language; no theft-proof claims
- [ ] Resilience + load-test evidence available for the live demo

---

## 15. Guardrails (safe-behavior points)

- Synthetic/anonymized identities only in demos.
- Wording: **"suspected loss", "needs verification", "unusual pattern"**.
- **No punitive automation.** LLM text must **cite evidence fields** or be labelled **generic guidance**.
- Document **false positives** (billing spike, demand surge) and limitations honestly.

---

## 16. Point-Loss Traps (avoid)

- ❌ One global anomaly score pretending to be "fusion"
- ❌ Roles exist but don't visibly change the rank
- ❌ No `confidence` / `review_required` in API or UI
- ❌ Scenario B: ranking the Dhanmondi flood as #1 with high confidence (viral ≠ truth)
- ❌ Scenario C: global "degraded" banner only (must be **per-DMA**), or confidence unchanged, or overwriting the original timestamps
- ❌ Treating DHN-003 11-30 / JTR-002 12-02 negative loss as a leak
- ❌ Using `ground_truth_tag` as a feature
- ❌ Modifying the original sample rows, or unlabelled generated data
- ❌ Invalid rows silently dropped (must be **logged** with a reason)
- ❌ Notebook-only demo; no one-command deploy; no load-test numbers
- ❌ Words like "theft", "illegal", "confirmed leak", or auto-dispatch / auto-billing
- ❌ LLM explanations inventing readings
- ❌ Ignoring crew limits (ranking 5 jobs for a crew with max 2)
- ❌ Scenario E: losing the owner or missing the audit entry

---

## 17. Architecture (final v1, details in ARCHITECTURE.md)

**Stack:** Python 3.12 + FastAPI (1 container) · numpy/pandas/scikit-learn · jsonschema · SQLite (WAL) · static HTML/CSS/JS + Alpine.js + MapLibre (vendored, offline) · prometheus-client + JSON logs (Prometheus/Grafana optional) · httpx load test · pytest · Docker Compose.

```
Data_Pack CSV/JSON ──► Ingest (schema validation, normalization, reject+log, replay CLI/API)
                              │
                              ▼
                        Store (SQLite) + generated baseline (labelled)
                              │
        ┌──────────────┬──────┴───────┬────────────────┐
        ▼              ▼              ▼                ▼
  Temporal/NRW    Hydraulic/      Citizen Report    Impact
  anomaly         stress          NLP (dedup,       scorer
  (MAD baseline,  (pressure vs    cluster,          (est. loss,
  CUSUM, IForest, demand, WO age/ landmark→DMA)     crit sites,
  artifact det.)  SLA, feed)                        population)
        └──────────────┴──────┬───────┴────────────────┘
                              ▼
                 FUSION POLICY F1–F9 (conflict rules, confidence,
                 review_required, degraded mode) → ranker + crew
                 allocator (suggestions) · fallback ranker
                              │
                              ▼
          API (queue, cases, audit, replay, health, metrics, version)
                              │
                ┌─────────────┴─────────────┐
                ▼                           ▼
     Operator UI (queue, map,         Observability (logs,
     case card EN/BN, workflow)       /metrics, opt. Grafana)
                                            ▲
                                Load test (httpx) ─┘
```

**Risk patterns to support (≥2 required):** `night_flow_uplift` / `apparent_loss_widening` (physical loss), `billing_artifact`, `demand_surge`, `report_cluster` (report-driven), `pressure_stress`, `multi_cause`.

**Case states:** `new → assigned → acknowledged → in_progress → resolved → closed`, `escalated` from any open state, with an audit row on every transition (actor, role, ts, from, to, note, resolution code). Full rules: ARCHITECTURE.md §8.

---

## 18. Final Challenge Statement

> Build a Water Loss & Leak Prioritization Command Platform that **observes imperfect utility signals**, **fuses multiple forms of intelligence**, **ranks investigation work under operational constraints**, **supports human case ownership**, and **remains deployed, observable, and honest about uncertainty when data or models fail.**
>
> **Help a coordinator choose the next crew safely, with evidence, while the system is still running.**

## Glossary
- **NRW:** Non-revenue water, i.e. water lost before billing (leaks, overflows, metering error)
- **DMA:** District metering area, a zone balancing inflow vs consumption
- **Night flow:** overnight minimum flow, a physical-loss indicator
- **SCADA:** telemetry system feeding pressure/flow readings
- **SLA:** service-level deadline for a work order
