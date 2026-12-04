# Judge guide · live demo mapped to the brief

How to run the live test and where each requirement of
`neurahack_2026_problem_statement.md` is shown. Click-by-click steps for the two flows are in
[DEMO_SCRIPT.md](DEMO_SCRIPT.md); this page is the map from **brief → what to show → proof**.

---

## 0. Setup (before judges arrive, ~5 min)

```powershell
docker compose up -d --build        # one command deploy (brief §11)
```
```powershell
curl http://localhost:8000/health   # "status": "ready", "seeded": true
```

1. Open **three browser tabs**: <http://localhost:8000> (Command), `/ingest.html`, `/ops.html`.
   Window at least 1280 px wide.
2. On **Ops**, paste the admin token (the `ADMIN_TOKEN=` line in `.env`) → *Use token*.
3. Ops → **Reset to baseline**. Strip shows `as_of 12-01 18:00Z`, `Roles 4/4`, `Pressure · live`.
4. Optional second screen: a terminal with `docker compose logs -f app` (live JSON logs).

Keep these open in an editor: [architecture.png](architecture.png), [LOADTEST.md](LOADTEST.md),
[OBSERVABILITY.md](OBSERVABILITY.md), [../eval/RESULTS.md](../eval/RESULTS.md),
[DATA_NOTE.md](DATA_NOTE.md), [RESPONSIBLE_DESIGN.md](RESPONSIBLE_DESIGN.md).

---

## 1. Two-minute opening (brief §1, §2, §17)

Say: *"A coordinator with one free night crew has to choose where to look first, from imperfect
signals. We rank DMAs by fusing four intelligence roles, show the evidence and how sure we are,
keep a human in charge of every case, and stay honest when data is stale or a model fails."*

Point at, left to right: **queue** (ranked, with factor bars) · **map** (Dhaka, DMAs) · **case
card** (evidence, impact, next step, owner, status) · **status strip** (clock, feed health, roles).

---

## 2. Brief → where to show it

### §6 Functional expectations (all mandatory items)

| Brief item | Show this | Proof to cite |
|---|---|---|
| Ingest > 2 source types | Ingest page → *Ingest log*: dma_master, dma_metrics, citizen_reports, work_orders, pressure_events, critical_sites, crews, gazetteer, boundaries | 12 entity types, `tests/test_detect.py` |
| ≥ 2 risk pattern types with evidence | Queue chips: *Suspected loss* (night-flow uplift, apparent-loss widening), *Needs verification* (report cluster), *Billing artifact* (Scenario A), *Demand surge* (D) | Case card *Pattern* + *Evidence* rows |
| Ranked queue with explicit factors | Each row's 4-segment bar = R1 temporal · R2 hydraulic · R3 reports · R4 impact; hover a segment for score/conf/status | `/api/v1/queue` → `factors` |
| Lower confidence / safe fallback on missing, late, conflicting data | Scenario C (§9 below), Disable intelligence (§10) | F3/F5/F6/F8, `fusion_trace` |
| Case workflow assign → act → resolve/escalate | Case card buttons, Acting-as switch, audit timeline | Flow 1 + 2 below |
| Operator-facing app | The whole UI (no notebook) | — |
| Meaningful AI/ML/NLP/stats | §7 below | [eval/RESULTS.md](../eval/RESULTS.md) |
| Deploy, observability, resilience, load test | §10, §11 below | LOADTEST.md, OBSERVABILITY.md |
| *Recommended:* map / ward context | Map: offline OpenStreetMap streets + water, DMA polygons, approx centroids, critical sites when zoomed | DATA_NOTE §10.1 |
| *Recommended:* BN/EN report NLP | Reports mixing Bangla/English/Banglish are mapped via gazetteer aliases (বেড়িবাঁধ → GUL-014) | `app/nlp/` |
| *Recommended:* Bengali / Banglish alert | Case card **EN / বাংলা / Banglish** toggle | Alert built only from evidence fields |

### §7 Intelligence: ≥ 3 roles + fusion (25 pts, the biggest)

Click DMA-GUL-014 and walk the four factor segments:

| Role | Method (CPU) | What to say |
|---|---|---|
| **R1 Temporal / NRW anomaly** (`app/roles/temporal.py`) | Robust baseline (median/MAD over a 28-day generated history), CUSUM onset, IsolationForest as extra evidence | "+18.1 % night flow vs its own baseline, onset dated by CUSUM" |
| **R2 Hydraulic / stress** (`hydraulic.py`) | Pressure events weighted by severity and decay, **discounted when demand is up** (pressure vs demand), work-order age + SLA | "pressure event PE-4401 and an old open WO" |
| **R3 Citizen reports** (`reports.py`) | Landmark → DMA via gazetteer (BN/EN/Banglish aliases), dedup by `duplicate_of` + TF-IDF char n-grams (cosine ≥ 0.8 within 30 min), saturating score, confidence capped at 0.7 | "10 raw reports → 6 unique; reports alone never give high confidence" |
| **R4 Impact** (`impact.py`) | Multi-criteria: population, critical sites by distance, apparent-loss volume | "clinic 147 m, school 240 m" |

**Fusion** (`app/fusion/policy.py`, rules F1–F10, every number in `config.py`, `policy-1.1`):
- priority = evidence × impact; **confidence uses only evidence roles** (impact never inflates it)
- F4 agreement boost (+0.15, max 0.9) · F3 reports-only cap 0.5 · F5 stale cap 0.5 / offline 0.35
  · F6 role down ×0.8 · F8 < 0.6 → `review_required` · F1 billing artifact not ranked · F9 no auto-dispatch
- On the case card: **Caveat**, **Disagreements** (e.g. "reports up, meters flat"),
  **Alternatives**, **Human decides**.
- `/api/v1/dma/DMA-GUL-014` → `fusion_trace`, `policy_version`, `model_versions`.

Validation: [eval/RESULTS.md](../eval/RESULTS.md) has calibration per scenario, per-role pattern evidence,
dedup sensitivity, precision/recall against the synthetic ground truth (used **offline only**), and the
holdout. Not sufficient per brief: a single global score; ours is four roles + a rule layer.

### §8 Decision support and explainability

Click GUL-014 and compare with the brief's example card:

| Brief line | Our card |
|---|---|
| `PRIORITY CASE: DMA-GUL-014 · Rank #2` | header + rank |
| Pattern | *Pattern* row |
| Evidence (+18 % vs 28d baseline, reports, WO open) | *Evidence* rows + sparkline (solid = real, dashed = generated baseline) |
| Impact (NRW band, clinic within 400 m) | *Impact* row |
| Next step: acoustic crew verify | *Next step* row (always "verify", never "dispatch") |
| Caveat: pressure feed delayed (rank frozen 14:32) | *Caveat* box (after Scenario C: "Evidence frozen at 14:32Z · rank frozen") |
| Bangla alert | **বাংলা** toggle |

### §4 Users, and ownership on a high-priority case

Status strip **Acting as**: Coordinator · Crew lead · NRW analyst. Each sees only the buttons and
resolution codes their role allows (the API enforces it: 403 / 409). On the case card show **Sent
to · Owner · Next step · Status** (brief §4 asks for exactly these).

---

## 3. The live test: scenarios (brief §9)

The judge picks **B or C**. Both are one click on the Ingest page (or `make replay-b` / `make replay-c`).
Always **Reset to baseline** first (Ops).

### Scenario B · report flood, flat meters (rehearse)

1. Ingest → **Replay B**. Toast: "11 accepted … rank updated".
2. Command: **DMA-DHN-003** enters at **#3**, *Needs verification*, confidence **0.50**, *review required*.
3. Click it. Evidence: **6 unique of 10 raw** reports, night flow and pressure flat.
   **Disagreements**: reports up, meters flat → **verification-first**.
4. Say: *"It stays below MDP-007 and GUL-014, the metric-backed DMAs. A viral post is not the truth."*
5. Replay B again → **unchanged**, nothing duplicated (idempotent).
6. Optional end-to-end: assign verification → crew lead acknowledge → start → NRW analyst resolves
   `false_positive_reports` → close. Audit + CSV show each actor and role.

### Scenario C · stale / offline pressure (rehearse)

1. Ingest → **Replay C**.
2. Command:
   - GUL-014 `stale since 14:32`, MDP-007 `offline since 10:05`: hatched (pattern, not colour only).
   - Confidence capped: GUL-014 **0.33**, MDP-007 **0.35**, both *review required*.
   - Strip `Pressure · degraded (2)`. DHN-003 is still live and unaffected (per-DMA degraded mode).
3. Case card **Caveat**: "Evidence frozen at 14:32Z · rank frozen". Explain: *ranks still
   recompute, only confidence is held down; the original reading timestamps are kept.*
4. Map: both DMAs hatched. Say: *"No false high certainty: the word *high* never appears next
   to stale data."*

### Tie-break: B and C together on the same baseline

Reset → Replay B → Replay C (or C then B). Both properties hold at once; order doesn't matter
(tested: equal snapshot hashes, `tests/test_scenarios.py`).

### A, D, E (if asked)

| | Show |
|---|---|
| **A** billing spike | JTR-002 is *not ranked*, chip *Billing artifact*, next step meter audit: negative apparent loss with flat inflow is the artifact signature |
| **D** heat demand + leak | MDP-007 shows a **multi-cause** narrative (F7): demand surge and night-flow uplift both named |
| **E** WO closed, metrics normalize | CASE-WO-8831 → **closed** by `system:wo_sync` (`leak_repaired`), owner preserved; GUL-014 priority 0.537 → **0.083**; replay again → no new audit row |

### Two end-to-end flows (`detect → explain → prioritize → assign → monitor → recover`)

- **Flow 1 (GUL-014):** detect (queue) → explain (card, BN toggle) → prioritize (#2, factors) →
  assign CREW-N1 → crew lead acknowledge → monitor (Replay C, degraded) → recover (Replay E, closed).
- **Flow 2 (DHN-003):** Replay B → explain (6 of 10 unique) → prioritize (#3, review) → assign
  verification → acknowledge/start → NRW analyst closes as documented false positive.

---

## 4. Resilience (brief §10, 15 pts)

All from the **Ops** page; `docker compose logs -f app` shows the JSON events live.

| Brief condition | Click | What the judge sees |
|---|---|---|
| Model service unavailable | *Disable intelligence* | Banner "Fallback ranking · manual review" on every page, policy `fallback-1.0`, every row *review required*; log `fallback.activated` |
| Invalid ingest | Ingest → drop `Data_Pack/Data_Pack/samples/invalid_ingest.csv` | **0 accepted · 6 rejected**, reject table with codes (`unknown_dma`, `invalid_timestamp`, `not_numeric`, …); log `ingest.row_rejected` |
| Low confidence | any *review required* row | Next step is "verify"; crews are only **suggested**, a human clicks Assign; `auto_dispatch` does not exist (refused with 422) |
| DB / cache issue | *Simulate DB read-only* | Queue keeps serving from the in-memory snapshot; a case action returns "read-only, retry later" |
| One role down | *Disable R2 hydraulic* | `Roles 3/4 · hydraulic down`, segment shows n/a, caveat on cards, confidence × 0.8 (F6) |

End with **Restore all**. Screenshots: `docs/img/resilience-*.png`.

---

## 5. Deployment, observability, load test (brief §11, 15 pts)

| Brief | Show | File |
|---|---|---|
| Reproducible deploy | `docker compose up -d --build`, non-root container, Data_Pack mounted read-only, seeds itself | [README.md](../README.md) |
| Health | `/health`: DB, seed, `as_of`, each role, mode, versions, admin-token state | Ops page cards |
| Logs / metrics | `/metrics` (Prometheus): latency, ingest rows, role status, fusion rules fired, queue mode, confidence per DMA, case transitions. JSON logs: `ingest.completed`, `fusion.rule_fired`, `case.transition`, `fallback.activated` | [OBSERVABILITY.md](OBSERVABILITY.md) |
| Grafana (recommended) | `make observe` → :3000 dashboard *NeuraHack · operations* | `ops/` |
| Load test | Ops page → *Load test* table; 10/20/50 workers × 30 s, 90 % `/queue`, 10 % `/dma`: p95 **11.8 / 93 / 268 ms**, **0 errors**; fallback run too | [LOADTEST.md](LOADTEST.md) |
| Hygiene | no secrets in git (`.env` ignored, token random), Pydantic + JSON-schema validation, 5 MB upload limit, phone/email → `[redacted]` in logs | OBSERVABILITY §PII |
| Versions in API (recommended) | every response has `X-Policy-Version`, `X-Snapshot-Version` | — |
| Case audit export (recommended) | case card → *Export CSV* | — |

---

## 6. Guardrails and responsible design (brief §3, §15)

- **Never:** proves illegal use, changes billing/service, controls valves, auto-dispatches.
- Wording everywhere: *suspected loss*, *needs verification*, *unusual pattern*, *review required*.
- False positives documented: billing spike (A), report flood (B), demand surge (D).
- `ground_truth_tag` is read only by `eval/`, never by roles or ranking.
- Synthetic data only. → [RESPONSIBLE_DESIGN.md](RESPONSIBLE_DESIGN.md)

---

## 7. Deliverables checklist (brief §13) → file

| # | Deliverable | Where |
|---|---|---|
| 1 | Working end-to-end app | `docker compose up -d --build` → <http://localhost:8000> |
| 2 | Setup and deployment instructions | [README.md](../README.md) |
| 3 | Architecture diagram | [architecture.png](architecture.png) (ingest → roles → fusion → app → monitoring) |
| 4 | ≥ 3 roles + validation | `app/roles/`, `app/fusion/`, [eval/RESULTS.md](../eval/RESULTS.md) |
| 5 | Operator UI | Command / Ingest / Ops pages |
| 6 | Data note + responsible design | [DATA_NOTE.md](DATA_NOTE.md), [RESPONSIBLE_DESIGN.md](RESPONSIBLE_DESIGN.md) |
| 7 | Observability evidence | [OBSERVABILITY.md](OBSERVABILITY.md), `/metrics`, `/health` |
| 8 | Resilience demo | Ops page drills, `docs/img/resilience-*.png` |
| 9 | Load-test method + results | [LOADTEST.md](LOADTEST.md), `loadtest/results/results.json` |
| 10 | Live demo ready | this guide + [DEMO_SCRIPT.md](DEMO_SCRIPT.md) |

## 8. Pre-demo checklist (brief §14)

- [ ] `/health` ready · Reset to baseline · token entered on Ops
- [ ] Rehearsed **B** and **C** (and B+C) once each, then Reset
- [ ] Logs terminal open · LOADTEST.md and architecture.png open
- [ ] Browser ≥ 1280 px wide · nothing else running on port 8000

## 9. Likely judge questions

- *Why is GUL-014 #2 and not #1?* MDP-007 has a stronger night-flow uplift (+55.9 %) and
  higher impact; the two priorities are within 0.01, so F10 breaks the tie by estimated lost volume.
- *What if reports are true but meters are flat?* It stays visible (#3) with "verify first"; a
  crew can confirm and the case records it. We never silence it, we just don't over-trust it.
- *Is the 28-day history real?* No: generated, labelled `source='generated'`, dashed in the
  sparkline, documented in DATA_NOTE §2. Original rows are unchanged.
- *What does "rank frozen" mean?* A caveat, not a held rank: the queue always recomputes; the
  confidence of stale DMAs is capped and the evidence time is shown.
- *Is the map live data?* DMA layers are from the data pack; the streets/water are an offline
  OpenStreetMap extract (cited), background only.
