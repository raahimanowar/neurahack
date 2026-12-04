# Feature test round F-A6: Scenarios

| | |
|---|---|
| Feature | **F-A6 Scenarios** (TASKS.md "Feature test rounds") |
| Tasks | A-21 scenario replays A–E (approved) · A-23 scenario + end-to-end flow tests (approved) |
| Owner | `j-amil-l` (Track A) · branch `track-a` (includes Track B up to B-11) |
| Date | 2025-12-04 |
| Environment | Python 3.12 via `uv` with the pinned `requirements.txt`; fresh SQLite DB per test. Docker not usable on this machine yet. |
| E2E check (TASKS.md) | `reset → B → C` and `reset → C → B` equal hashes; E closes CASE-WO-8831; D `multi_cause` at 12-03; A artifact |

## Results

### E1: the replays are idempotent

Every replay is **additive and idempotent**: the second run reports `unchanged` and
inserts nothing.

| Scenario | 1st run | 2nd run |
|----------|---------|---------|
| B | accepted 11, unchanged 0, rejected 0 | **accepted 0, unchanged 11, rejected 0**, `unchanged_only = true` |
| C | accepted 5 | accepted 0, unchanged 5 |

Re-replaying E adds **no** audit row. **PASS**

### E2: `reset → B → C` and `reset → C → B` give the same canonical hash

Both orders produce the same `canonical_snapshot()` sha256, and both properties hold in
each order. **PASS**

### E3: the scenario outcomes

| Scenario | Expected | Measured |
|----------|----------|----------|
| A | the billing row becomes the newest observation → JTR-002 is a `billing_artifact` and leaves the ranked queue | `billing_artifact`, `rank = None`; a later normal row (consumption below inflow) clears it again |
| B | DHN-003 `report_driven`, confidence ≤ 0.5, review required, below GUL-014 and MDP-007 | priority 0.1076, confidence 0.50 (capped by **F3**), review required, rank 3 |
| C | GUL-014 ≤ 0.5, MDP-007 ≤ 0.35, evidence frozen at `last_live_at`, metric `ts` unchanged, temporal factor `degraded` | GUL-014 0.3256 (frozen 2025-12-01 14:32), MDP-007 0.3500 (frozen 10:05), **F5** in the trace, temporal `degraded`, no metric row created and no `ts` changed |
| D | MDP-007's newest row (12-03) gives `multi_cause`; the 12-02 row alone does not | 12-03 → `multi_cause` (**F7**); with only the 12-02 row → **no** `multi_cause`, no F7 |
| E | CASE-WO-8831 closed via `system:wo_sync`, owner preserved, resolution in the audit, GUL-014 priority drops ≈ 85 %, re-replay adds no audit row | closed by `system:wo_sync` with `leak_repaired`, owner `crew_lead_night` preserved, priority 0.5373 → 0.0832 (**−84.5 %**) |

**PASS**

### E4: the dedup = 6

Measured with the **production** dedup (`app.roles.reports.cluster_view`):

| Threshold | 0.5 | 0.6 | 0.7 | 0.8 (configured) | 0.9 |
|-----------|-----|-----|-----|------------------|-----|
| Unique reports | 3 | 4 | 6 | **6** | 6 |

The 10 scenario reports dedup to 6 unique messages — **one incident, not ten**.
**PASS**

### E5: the two §16.1 demo flows

`tests/test_demo_flows.py` (14 tests) drives both flows through the real API — the real
engine, the real roles, the real cases table.

**Flow 1 — the GUL-014 leak**: detect (night flow +18.1 %, apparent loss ≈ 37.2 kL above
the baseline, 2 distinct reports, `PE-4401` medium 142 kPa, clinic 147 m) → explain (the
card carries EN/BN/Banglish text built from the assessment fields, plus "Human decides:
whether to excavate after acoustic verification") → prioritize (#2 behind MDP-007,
CREW-N1 suggested — and the suggestion is **not** a dispatch: the case's assignee stays
empty) → assign (coordinator assigns, crew acknowledges, both audited) → monitor (replay
C: confidence 0.90 → 0.3256, evidence frozen, review required) → recover (replay E: the
case closes as `system:wo_sync` with `leak_repaired`, the owner is preserved, the priority
drops 84.5 %).

**Flow 2 — the DHN-003 report flood**: detect (10 reports → 6 unique → 1 incident) →
explain (the metrics are flat — *not* `apparent_loss_widening`; the disagreement says
"citizen reports rising while meter and pressure signals stay flat") → prioritize (below
the metric-backed losses, the confidence capped at 0.5 by F3, the next step "verify on
site") → assign → monitor (`new → assigned → acknowledged → in_progress`) → recover (the
analyst closes it `false_positive_reports` — a documented false positive).

**PASS**

### E6: the UI journeys

Driven against a live local server (uvicorn), not against fixtures:

| Journey | Result |
|---------|--------|
| Replay B in the UI | DHN-003 → rank 3, confidence capped at 0.5, review required |
| Replay B again | accepted 0 / unchanged 11 / `unchanged_only: true` |
| Replay C in the UI | GUL-014 0.90 → 0.3256 and MDP-007 0.84 → 0.35, both frozen and review-required |
| The command page card | 3 language alerts, 4 factor bars with their status, the case with its next step, caveats, disagreements, `human_decides`, and **no** `auto_dispatch` key |
| The Ops toggles | `role:hydraulic` → F6 + a caveat naming R2; `intel` → `mode = fallback` with every item review-required and no case auto-opened; restore; `db_readonly`; an unknown target → 404; a wrong token → 401 |

**PASS**

## Regression and cross-track

| Step | What | Result |
|------|------|--------|
| R2 | Full suite | **PASS**: 427 passed, 1 pre-existing `StarletteDeprecationWarning` |
| X | Three cross-track defects were found by these tests and fixed | the shared `ReplayResult` contract (the replay route crashed with 500 on the real path), the seeded case's empty `next_step`, and the mode/toggles generation mismatch |

## Known gaps / follow-ups
1. Docker is not usable on this machine, so the containerised check was substituted by a
   live local server run.
2. `docs/DEMO_SCRIPT.md` was written for this round (ARCH §16.1 referenced it, but it did
   not exist).

## Sign-off
- [x] Owner re-ran the E2E check and agrees with the results above

Signed off: j-amil-l, 2025-12-04
