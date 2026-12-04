# Demo script — the two end-to-end flows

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

## Flow 1 — the GUL-014 leak (Mohammadpur Beribadh)

*Detect → explain → prioritize → assign → monitor → recover*

### 1. Detect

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

### 2. Explain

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

### 3. Prioritize

| Rank | DMA | Priority | Confidence | Suggested crew |
|------|-----|----------|------------|-----------------|
| 1 | DMA-MDP-007 | 0.5372 | 0.84 | CREW-N1 |
| 2 | DMA-GUL-014 | 0.5373 | 0.90 | CREW-N1 |

GUL-014 is #2 behind MDP-007. The two are a near-tie, so **F10** (lost-volume tie-break)
orders them — GUL-014 carries the larger lost volume.

`CREW-N1` is a **suggestion**, not a dispatch: the case's `assignee` is still empty.

### 4. Assign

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

### 5. Monitor — the feed goes stale (replay C)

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

### 6. Recover — the work order closes (replay E)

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

## Flow 2 — the DHN-003 report flood (Dhanmondi 27)

*Detect → explain → prioritize → assign → monitor → recover*

### 1. Detect

```bash
python -m app.cli replay b
```

10 citizen reports arrive for `DMA-DHN-003` in a few minutes. After the production dedup
(`app.roles.reports.cluster_view`) **6 unique messages** survive at the configured
threshold of 0.8 — so this is **1 incident**, not 10.

### 2. Explain

The metrics are flat. There is no night-flow uplift and no apparent-loss widening, so the
system says so rather than dressing the reports up as a leak:

* pattern: `report_cluster`, `report_driven` — **not** `apparent_loss_widening`
* disagreement: *citizen reports rising while meter and pressure signals stay flat*
* next step: **verify on site** — the reports alone are not enough to dig

### 3. Prioritize

| DMA | Priority | Confidence | Review required |
|-----|----------|------------|-----------------|
| DMA-MDP-007 | 0.5372 | 0.84 | no |
| DMA-GUL-014 | 0.5373 | 0.90 | no |
| DMA-DHN-003 | 0.1076 | 0.50 (capped) | **yes** |

DHN-003 sits below the metric-backed losses and is capped at 0.5 confidence by **F3** —
the flood is real, but the meters do not corroborate it, so a human has to verify first.
DHN-003 is rank 3, so it still gets an open case, but it is never auto-dispatched.

### 4. Assign

`CASE-WO-9100` is open for DHN-003 with the next step *"Verify on site: reports only,
meter and pressure signals flat"*. The coordinator sends the acoustic verify crew; the
crew acknowledges and starts work:

```
new → assigned → acknowledged → in_progress
```

### 5. Monitor

The crew and the analyst update the case; every move is audited with its actor, its
timestamp and its snapshot version.

### 6. Recover — a documented false positive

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

## What this demo deliberately does *not* show

* **No auto-dispatch.** The queue suggests a crew; a human assigns it. There is no
  `auto_dispatch` key in any API response.
* **No LLM in the loop.** Every number in every alert comes from an assessment or an
  evidence field (`app/fusion/explain.py`).
* **No holdout in production.** The evaluation holdout is read by `eval/` only; the
  production observation view never sees those rows.
* **No ground truth in the decision path.** `app/roles` and `app/fusion` never read the
  ground truth — asserted by a test.

## Where the tests are

| Flow | Test file | Tests |
|------|-----------|-------|
| 1 | `tests/test_demo_flows.py` | `test_flow_1_*` (6) |
| 2 | `tests/test_demo_flows.py` | `test_flow_2_*` (6) |
| Scenarios A–E | `tests/test_scenarios.py` | 32 |
| ARCH §16.2 matrix | `tests/test_validation.py` | 18 |
