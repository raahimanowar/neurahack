# Demo script

About 8 minutes for the two flows, plus B, C, B+C and the resilience drills. Every step works
from the UI. The `make` command is given as a backup.

## Before the demo

```bash
make up && make health        # status "ready", seeded true
make reset                    # clean baseline: as_of 2025-12-01 18:00Z
```

- Open <http://localhost:8000> (Command) at 1280 px wide or more.
- Open Ops in a second tab. Enter the admin token from `.env` once; it is kept for that tab only.
- Status strip: "Acting as Coordinator · R. Ahmed", `Roles 4/4`, `Pressure · live`.
- Expect MDP-007 and GUL-014 at the top, both with *high* confidence.

---

## Flow 1 · GUL-014 suspected loss: detect → explain → prioritise → assign → monitor → recover

1. **Detect / prioritise.** In the queue, GUL-014 (Mohammadpur Beribadh) and MDP-007 lead.
   Point at the **factor bar**: four segments, R1 temporal · R2 hydraulic · R3 reports · R4 impact.
   The evidence line reads `+18.1% night flow · 37 kL excess loss · 2 unique reports · WO WO-8831`.
2. **Explain.** Click GUL-014. On the case card:
   - Toggle **EN / বাংলা / Banglish**. The alert text is built only from the evidence fields.
   - Read *Evidence* (night flow vs baseline, onset date, pressure event, reports, the open work
     order) and *Impact* (population, clinic 147 m away, school 240 m away).
   - Point at the sparkline: solid line is real data, dashed is generated history and baseline.
   - *Human decides:* whether to send a crew.
3. **Assign.** Choose CREW-N1 in the crew select (marked "suggested") and click **Assign**. A toast
   appears, and the audit timeline shows `new → assigned · R. Ahmed (coordinator)`.
   "Suggested only. A human assigns."
4. **Hand-off.** Switch **Acting as → Crew lead** (S. Karim). The buttons change to **Acknowledge**.
   Click it. The coordinator's buttons are gone; the hint tells you who acts next.
5. **Monitor: stale data (Scenario C).** Ingest → **Replay C** (or `make replay-c`). Back on Command:
   - GUL-014 shows `stale since 14:32` and MDP-007 shows `offline since 10:05`, both hatched.
   - Confidence is capped: GUL-014 ≤ 0.5, MDP-007 0.35, both *review required*.
   - The caveat box reads "Evidence frozen at 14:32Z · rank frozen". Hover it: ranks still update;
     only the confidence is held down.
   - Strip: `Pressure · degraded (2)`. On the map, both polygons are hatched.
   - The rows **keep their place** in the queue. Stale data lowers confidence, not visibility.
6. **Recover (Scenario E).** Ingest → **Replay E**. The clock moves to 2025-12-02 00:00Z. CASE-WO-8831
   now shows `→ closed · system:wo_sync (system) · leak_repaired`, the owner is unchanged, and
   GUL-014's priority falls from 0.537 to 0.083 (about −85 %). It stays #2 only because the DMAs
   below it are near 0. Replay E again: "already applied", no new audit row.

## Flow 2 · DHN-003 report flood: viral is not the same as true

1. `make reset`, then Ingest → **Replay B**. The toast reads "Scenario B applied · 11 accepted …
   rank updated", with a link back to Command.
2. **Detect / explain.** DHN-003 (Dhanmondi Rd 27 West) enters the queue with *Report cluster ·
   Needs verification*. Evidence: `6 unique of 10 raw` reports in one cluster, night flow and
   pressure flat. The disagreement box says reports are up while the meters are flat.
3. **Prioritise.** DHN-003 stays **below** MDP-007 and GUL-014, confidence 0.50, *review required*.
   The next step is "verify on site", never "dispatch".
4. **Assign verification.** DHN-003 already has an open case from its work order (CASE-WO-9100).
   As Coordinator, assign CREW-N1 (an acoustic verify job). The strip counter shows the crew's jobs used / max per shift.
5. **Crew checks.** Switch to **Crew lead**: **Acknowledge**, then **Start work** (the acoustic check
   finds nothing).
6. **Resolve as a false positive.** Switch to **NRW analyst** (N. Islam). The code list shows only the
   analyst's codes: choose `false_positive_reports`, click **Resolve**, then **Close**. The audit
   timeline and the CSV export record a documented false positive, with each actor and role.

## B + C on the same baseline (if judges ask)

`make reset` → Replay B → Replay C (or C then B). Both properties hold together: DHN-003 stays
reports-only and review-required, and GUL-014/MDP-007 show stale/offline with capped confidence.
The order does not matter (tested: B→C and C→B give the same snapshot hash).

## Resilience drills (Ops page)

| Drill | Click | What to show |
|-------|-------|--------------|
| Invalid ingest | Ingest → drop `Data_Pack/Data_Pack/samples/invalid_ingest.csv` (or `make invalid`) | `0 accepted · 6 rejected`, reject table with codes (`schema:…:minimum`, `invalid_timestamp`, `unknown_dma`, `unknown_flag`, `not_numeric`, `missing_required:dma_id`), entry in the ingest log |
| One role down | Ops → Disable R2 hydraulic | Ops card *unavailable*. Command strip `Roles 3/4 · hydraulic down`, hydraulic factor greyed *n/a*, caveat on cards, lower confidence |
| Intelligence down | Ops → Disable intelligence | Banner "Fallback ranking · manual review" on every page, policy `fallback-1.0`, every row *review required*, factor bars empty |
| DB read-only | Ops → Simulate DB read-only | Queue keeps serving. A case action returns "read-only, retry later" |
| Recover | Ops → Restore all | Back to `Roles 4/4`, normal mode |
| Start over | Ops → Reset to baseline (asks to confirm) | Seeded baseline, clock 2025-12-01 18:00Z |

While a drill runs, `make logs` shows the matching JSON events: `admin.toggle`,
`fallback.activated`, `recompute.finished`, `case.transition`, `ingest.row_rejected`
(see [OBSERVABILITY.md](OBSERVABILITY.md)).

## Close

- Measured values and the API-only path: see the appendix below.

- Performance: Ops → Load test table (p50/p95/p99 per concurrency level), or [LOADTEST.md](LOADTEST.md).
- Evidence for the roles: [eval/RESULTS.md](../eval/RESULTS.md).
- Boundaries: [RESPONSIBLE_DESIGN.md](RESPONSIBLE_DESIGN.md).

---

## Appendix · measured values and the API path (Track A, A-23)

The same two flows driven through the API, with the values the tests assert.

**Deliverable:** brief §9 asks for at least two end-to-end flows. ARCHITECTURE.md §16.1
defines them; this file is the scripted walk-through, and `tests/test_demo_flows.py`
(A-23) asserts every step of it against the real API.

Every number below was measured on the committed code (`make test` green). The script is
a narration of what the system does — it is not a transcript to paste.

**How to run it**

```bash
make up            # or: docker compose up -d
# the API is then on http://localhost:8000
python -m app.cli reset
python -m app.cli replay b
```

`python -m app.cli <command>` is an HTTP client for the running server (it never imports
the engine in-process), so the demo always exercises the deployed stack.

---

### Flow 1 — the GUL-014 leak (Mohammadpur Beribadh)

*Detect → explain → prioritize → assign → monitor → recover*

#### 1. Detect

On a fresh reset, `DMA-GUL-014` (Mohammadpur Beribadh) is the second-ranked DMA.

| Signal | Measured |
|--------|----------|
| Night flow | 18.1 % above normal |
| Apparent loss | ≈ 37.2 kL above the baseline |
| Citizen reports | 2 distinct (3 received) in the last 6 h |
| Pressure event | `PE-4401`, medium, 142 kPa — ongoing |
| Critical site nearby | Mohammadpur Community Clinic (clinic, 147 m) |
| Work order | `WO-8831` open → `CASE-WO-8831` |

Two independent signals agree (night flow up **and** the loss widening), so the pattern is
`night_flow_uplift` + `apparent_loss_widening` — not a demand surge.

#### 2. Explain

The case card carries the same explanation in three languages, built **only** from the
assessment and its evidence fields (`app/fusion/explain.py`; no LLM in v1):

> **EN** — DMA-GUL-014 (Mohammadpur Beribadh): 2 distinct citizen reports (3 received) in
> the last 6 h from Mohammadpur Beribadh. Night flow in DMA-GUL-014 is 18.1 % above normal.
> Suspected loss: about 37.2 kL above the baseline apparent loss. Low-pressure event PE-4401
> (medium, 142 kPa) is ongoing. Critical site nearby: Mohammadpur Community Clinic (clinic,
> 147 m). Confidence is high (0.9). Next safe step: send a field team with an acoustic leak
> detector to verify whether a pipe is leaking, before any excavation. **A human decides
> whether to send a crew.**

> **BN** — DMA-GUL-014 (Mohammadpur Beribadh): গত ৬ ঘণ্টায় Mohammadpur Beribadh এলাকা থেকে
> ২টি আলাদা নাগরিক অভিযোগ এসেছে (মোট ৩টি)। … পরবর্তী নিরাপদ পদক্ষেপ হলো শব্দ শনাক্তকারী
> যন্ত্র দিয়ে পাইপে লিক আছে কি না যাচাই করতে মাঠে দল পাঠানো; খননের আগে যাচাই জরুরি।
> **দল পাঠানো হবে কি না, সেই সিদ্ধান্ত মানুষ নেবেন।**

> **Banglish** — … Porer safe step: acoustic leak detector diye pipe e leak ache kina
> jachai korte field team pathano; khonon er age jachai dorkar. **Team pathano hobe kina,
> sei siddhanto manush neben.**

The card also lists what a human has to decide (*whether to excavate after acoustic
verification*) and the alternative (*DMA step test / night-flow check before the crew goes
out*). There is **no `auto_dispatch` key** anywhere in the API output.

#### 3. Prioritize

| Rank | DMA | Priority | Confidence | Suggested crew |
|------|-----|----------|------------|-----------------|
| 1 | DMA-MDP-007 | 0.5372 | 0.84 | CREW-N1 |
| 2 | DMA-GUL-014 | 0.5373 | 0.90 | CREW-N1 |

GUL-014 is #2 behind MDP-007. The two are a near-tie, so **F10** (lost-volume tie-break)
orders them — GUL-014 carries the larger lost volume.

`CREW-N1` is a **suggestion**, not a dispatch: the case's `assignee` is still empty.

#### 4. Assign

The coordinator assigns the crew by hand:

```bash
curl -X POST localhost:8000/api/v1/cases/CASE-WO-8831/transition \
  -H 'content-type: application/json' \
  -d '{"to":"assigned","actor":"coordinator-1","actor_role":"coordinator",
       "note":"CREW-N1 to GUL-014","assignee":"CREW-N1"}'
```

The crew lead then acknowledges:

```bash
curl -X POST localhost:8000/api/v1/cases/CASE-WO-8831/transition \
  -H 'content-type: application/json' \
  -d '{"to":"acknowledged","actor":"crew-lead-n1","actor_role":"crew_lead"}'
```

Both moves are audited (`GET /api/v1/cases/CASE-WO-8831/audit`).

#### 5. Monitor — the feed goes stale (replay C)

```bash
python -m app.cli replay c
```

| | Before C | After C |
|---|---|---|
| Confidence | 0.90 | **0.3256** |
| Review required | no | **yes** |
| Evidence frozen at | — | 2025-12-01 14:32 (last live reading) |
| Temporal factor | ok | **degraded** |

The system does not silently keep trusting an old reading: the confidence is capped, the
evidence is frozen at the last live observation, the temporal factor is `degraded` and
**F5** is in the trace. The case is flagged for review.

#### 6. Recover — the work order closes (replay E)

```bash
python -m app.cli replay e
```

The work order `WO-8831` comes back `closed` with `resolution_code = leak_repaired`. The
normal upsert path calls the work-order sync, which closes the case as **`system:wo_sync`**:

| | Before E | After E |
|---|---|---|
| GUL-014 priority | 0.5373 | **0.0832** (− 84.5 %) |
| Case state | new | **closed** |
| Case owner | crew_lead_night | crew_lead_night *(preserved)* |

The audit row records `actor = system:wo_sync`, `to_state = closed`,
`resolution_code = leak_repaired`. Re-replaying E adds **no** audit row — the replay is
idempotent.

---

### Flow 2 — the DHN-003 report flood (Dhanmondi 27)

*Detect → explain → prioritize → assign → monitor → recover*

#### 1. Detect

```bash
python -m app.cli replay b
```

10 citizen reports arrive for `DMA-DHN-003` in a few minutes. After the production dedup
(`app.roles.reports.cluster_view`) **6 unique messages** survive at the configured
threshold of 0.8 — so this is **1 incident**, not 10.

#### 2. Explain

The metrics are flat. There is no night-flow uplift and no apparent-loss widening, so the
system says so rather than dressing the reports up as a leak:

* pattern: `report_cluster`, `report_driven` — **not** `apparent_loss_widening`
* disagreement: *citizen reports rising while meter and pressure signals stay flat*
* next step: **verify on site** — the reports alone are not enough to dig

#### 3. Prioritize

| DMA | Priority | Confidence | Review required |
|-----|----------|------------|-----------------|
| DMA-MDP-007 | 0.5372 | 0.84 | no |
| DMA-GUL-014 | 0.5373 | 0.90 | no |
| DMA-DHN-003 | 0.1076 | 0.50 (capped) | **yes** |

DHN-003 sits below the metric-backed losses and is capped at 0.5 confidence by **F3** —
the flood is real, but the meters do not corroborate it, so a human has to verify first.
DHN-003 is rank 3, so it still gets an open case, but it is never auto-dispatched.

#### 4. Assign

`CASE-WO-9100` is open for DHN-003 with the next step *"Verify on site: reports only,
meter and pressure signals flat"*. The coordinator sends the acoustic verify crew; the
crew acknowledges and starts work:

```
new → assigned → acknowledged → in_progress
```

#### 5. Monitor

The crew and the analyst update the case; every move is audited with its actor, its
timestamp and its snapshot version.

#### 6. Recover — a documented false positive

The acoustic survey finds no leak. The analyst closes the case:

```bash
curl -X POST localhost:8000/api/v1/cases/CASE-WO-9100/transition \
  -H 'content-type: application/json' \
  -d '{"to":"resolved","actor":"analyst-1","actor_role":"nrw_analyst",
       "resolution_code":"false_positive_reports",
       "note":"Acoustic survey found no leak; the metrics stayed flat"}'
```

The case closes with `resolution_code = false_positive_reports` — a documented false
positive, which is exactly what `docs/DATA_NOTE.md` needs to keep the precision/recall
numbers honest.

---

### What this demo deliberately does *not* show

* **No auto-dispatch.** The queue suggests a crew; a human assigns it. There is no
  `auto_dispatch` key in any API response.
* **No LLM in the loop.** Every number in every alert comes from an assessment or an
  evidence field (`app/fusion/explain.py`).
* **No holdout in production.** The evaluation holdout is read by `eval/` only; the
  production observation view never sees those rows.
* **No ground truth in the decision path.** `app/roles` and `app/fusion` never read the
  ground truth — asserted by a test.

### Where the tests are

| Flow | Test file | Tests |
|------|-----------|-------|
| 1 | `tests/test_demo_flows.py` | `test_flow_1_*` (6) |
| 2 | `tests/test_demo_flows.py` | `test_flow_2_*` (6) |
| Scenarios A–E | `tests/test_scenarios.py` | 32 |
| ARCH §16.2 matrix | `tests/test_validation.py` | 18 |
