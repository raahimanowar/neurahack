# Feature test round F-A4: Intelligence core

| | |
|---|---|
| Feature | **F-A4 Intelligence core** (TASKS.md "Feature test rounds") |
| Tasks | A-12 fusion config + aggregation + engine · A-13 R1 temporal · A-14 R3 reports (all approved) |
| Owner | `j-amil-l` (Track A) · branch `track-a` (includes Track B up to B-07) |
| Date | 2025-12-04 |
| Environment | Python 3.12 via `uv` with the pinned `requirements.txt`; fresh copy of the working tree, brand-new SQLite DB. Docker not usable on this machine yet. |
| E2E check (TASKS.md) | real snapshot with temporal + reports factors; GUL ≈ +18 %; Scenario B dedup = 6 measured and recorded |

## Results

### E1: real snapshot from a fresh seed (engine defaults: B-02 clock + state, role registry)

Snapshot 1 at `2025-12-01T18:00:00Z`, mode `normal`, roles `temporal: ok`, `reports: ok`, `hydraulic`/`impact: unavailable` (A-15/A-16 not built yet), versions `temporal-1.0`, `reports-1.0`.

| Rank | DMA | Priority | Confidence | Temporal s/c | Reports s/c | Pattern |
|-----:|-----|---------:|-----------:|-------------:|------------:|---------|
| 1 | MDP-007 | 0.571 | 0.85 high | 1.00 / 0.85 | 0.00 / 0.30 | night_flow_uplift, apparent_loss_widening |
| 2 | GUL-014 | 0.503 | 0.80 high | 0.75 / 0.85 | 0.33 / 0.50 | night_flow_uplift, apparent_loss_widening |
| 3+ | 6 flat DMAs | 0.000 | 0.575 medium, review | ~0 / 0.85 | 0 / 0.30 | none |

**PASS**: GUL-014 is #2, as in the brief's example case card.

### E2: GUL-014 uplift
**+18.1 %** vs the 28-day baseline (z 8.72), CUSUM drift onset 2025-11-29. **PASS**

### E3: Scenario B dedup (measured with scikit-learn)
DHN-003: **exactly 6 unique**: `{RPT-B-0001, 0002, 0003, 0008, 0010}` + 0004, 0005, 0006, 0007, 0009. Sensitivity: 0.8 → 6, 0.7 → 6, 0.6 → 4, 0.5 → 3.
After the replay DHN-003 ranks **#3, below both leaking DMAs** (priority 0.229, reports s 1.0, temporal s 0.0). **PASS**

### Regression and cross-track
| Step | What | Result |
|------|------|--------|
| R2 | Full suite (Track A + Track B up to B-06) on the fresh copy | **PASS**: 230 passed; after merging B-07: **235 passed** |
| X | Cross-track on B's app after a real recompute | `/health` → **503 "starting"**, `X-Snapshot-Version: 0`, `/api/v1/queue` → **503**: B's routes read only fixtures, never `engine.current()` (Requests to B) |

## Measured values
- Priorities with 2 of 4 roles: MDP-007 0.571, GUL-014 0.503 (§6.6 full-model estimates ≈ 0.54 / 0.51; R2/R4 still to come).
- Temporal: GUL-014 s 0.747 = 0.697 by the §6.3 formula + 0.05 IsolationForest bonus (§6.6 omitted the bonus; proposed doc fix in TASKS.md Decisions).
- First recompute ≈ 2.5 s (one-off scikit-learn import); warm ≈ 250 ms.

## Known gaps / follow-ups
1. **Expected until A-17:** after Scenario B, DHN-003 shows confidence 0.70 and no review flag. F3 (report-only → cap 0.5, verify first, review) is A-17. Also F1/F5 caps, unranked artifacts and specific next steps come with A-17.
2. **Track B wiring (urgent):** `queue.current_snapshot()` must return `engine.current()`. It drives `/api/v1/queue`, `/health` readiness (so the Docker health check never turns healthy) and the version headers. Startup must also run init_db → seed_if_empty → recompute.
3. A second, independent implementation exists on branch `frontend-ui` (see TASKS.md Decisions): team decision pending.

## Sign-off
- [x] Owner re-ran the E2E check and agrees with the results above

Signed off: j-amil-l, 2025-12-04 (F3 cap and route wiring pending: A-17 / Track B)
