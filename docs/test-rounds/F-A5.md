# Feature test round F-A5: Full intelligence

| | |
|---|---|
| Feature | **F-A5 Full intelligence** (TASKS.md "Feature test rounds") |
| Tasks | A-12…A-20 — fusion config + aggregation + engine (A-12) · R1 temporal (A-13) · R3 reports (A-14) · R2 hydraulic + R4 impact (A-15) · toggles + IsolationForest (A-16) · F1–F10 fusion policy + calibration (A-17) · crew allocator (A-18) · fallback ranking (A-19) · EN/BN/Banglish explanations (A-20) — all approved |
| Owner | `j-amil-l` (Track A) · branch `track-a` (includes Track B up to B-11) |
| Date | 2025-12-04 |
| Environment | Python 3.12 via `uv` with the pinned `requirements.txt`; fresh SQLite DB. Docker not usable on this machine yet — the substitute evidence is marked where it stands in for the Docker check. |
| E2E check (TASKS.md) | all 4 roles in factors; `eval.calibration` matches ARCH §6.6; fallback + role-down; EN/BN alerts |

## Results

### E1: all four roles in the factors

Snapshot at `2025-12-01T18:00:00Z`, mode `normal`, roles `temporal: ok`, `hydraulic: ok`,
`reports: ok`, `impact: ok`, versions `temporal-1.0`, `hydraulic-1.0`, `reports-1.0`,
`impact-1.0`.

| Rank | DMA | Priority | Confidence | Temporal | Hydraulic | Reports | Impact |
|-----:|-----|---------:|-----------:|---------:|----------:|--------:|-------:|
| 1 | MDP-007 | 0.5372 | 0.84 | 1.000 | 0.228 | 0.000 | 0.863 |
| 2 | GUL-014 | 0.5373 | 0.90 | 0.747 | 0.670 | 0.333 | 0.596 |

**PASS** — every role appears in `factors` with its own score, and the four roles are
independently toggleable.

### E2: the calibration matches ARCH §6.6

`python -m eval.run_all --write` regenerates `eval/RESULTS.md`; the §6.6 table matches
line for line. One documented difference: GUL-014's temporal score is **0.747**, not the
0.69 the architecture assumed — the §6.3 formula gives 0.697 and the specified
IsolationForest bonus (+0.05) applies because the 12-01 row is an outlier. §6.6 omitted
the bonus. Proposed ARCH §6.6 edit is recorded in TASKS.md "Decisions".

**PASS** (with the documented §6.6 edit).

### E3: fallback and role-down

| Toggle | Result |
|--------|--------|
| `role:hydraulic` | role `unavailable`; **F6** in the trace; the confidence drops; the caveat reads *"R2 hydraulic unavailable (disabled by admin toggle); fused from the remaining roles"* |
| `intel` | `mode = fallback`; all four roles `unavailable`; **every** item `review_required`; **no case is auto-opened** |

The confidence arithmetic was verified against the production path rather than only
asserted: with `role:hydraulic` disabled, GUL-014 moves from 0.90 (clamped at
`CONF_MAX`) to 0.7576 — i.e. `(aggregate 0.7970 + F4 boost 0.15) × 0.8` — with F6 in the
trace and the caveat naming R2 hydraulic.

**PASS**

### E4: the EN / BN / Banglish alerts

The alerts are built **only** from the assessment and its evidence fields
(`app/fusion/explain.py`; no LLM in v1). Read back for MDP-007, GUL-014 and JTR-002:
safe wording ("suspected", "about", "verify before excavation"), traceable evidence
numbers, Bangla script and Bangla digits in the Bangla alert, Banglish text in the third,
and explicit human-decision language ("A human decides whether to send a crew"). The
numbers in the text are the numbers in the assessment.

**PASS**

## Regression and cross-track

| Step | What | Result |
|------|------|--------|
| R2 | Full suite (Track A + Track B) | **PASS**: 427 passed, 1 pre-existing `StarletteDeprecationWarning` |
| X | The roles never read the ground truth | **PASS**: a test asserts `app/roles` and `app/fusion` never mention `ground_truth` or `metrics_eval` |
| X | The holdout never reaches production | **PASS**: `build_view` excludes `source='holdout'` by default; `include_holdout=True` exists only for the offline harness |
| X | No auto-dispatch | **PASS**: no `auto_dispatch` key anywhere in the API output; the crew assignment is advisory, and the overflow message is `waiting: no crew available` |

## Known gaps / follow-ups
1. Docker is not usable on this machine, so the containerised check was substituted by a
   live local server run (uvicorn) driving the real routes.
2. F10 (near-tie → larger lost volume first) decides the MDP-007 / GUL-014 order. The two
   priorities differ in the 4th decimal (0.5372 vs 0.5373); the order is stable but the
   tie-break is doing real work.

## Sign-off
- [x] Owner re-ran the E2E check and agrees with the results above

Signed off: j-amil-l, 2025-12-04
