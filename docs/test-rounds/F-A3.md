# Feature test round F-A3: Seed, baseline, observation

| | |
|---|---|
| Feature | **F-A3 Seed, baseline, observation** (TASKS.md "Feature test rounds") |
| Tasks | A-09 baseline generator · A-10 seed + reset · A-11 observation view (all approved) |
| Owner | `j-amil-l` (Track A) · branch `track-a` (includes Track B up to B-06) |
| Date | 2025-12-04 |
| Environment | Python 3.12 via `uv` with the pinned `requirements.txt`. Docker isn't usable for this user yet, and B's startup doesn't run the seed yet (Requests to B), so the boot sequence (ARCH §14.3) was run by hand. |
| E2E check (TASKS.md) | fresh boot seeds samples + 28-day baseline + 4 cases + 2 DMA polygons; newest-observation view correct for GUL, DHN, MDP |

## Method

The working tree (tracked + new files, 136 files, no `__pycache__`) was copied into a fresh temporary folder. A brand-new SQLite file was used for every check.

## Results

### E1: fresh boot seeds everything (`init_db` → `seed_if_empty`)

`seed.completed`: `dma_master=8, landmark_gazetteer=8, critical_sites=5, crews=5, work_orders=4, pressure_events=3, dma_metrics=17, citizen_reports=5, dma_boundaries=2, generated_baseline=224, cases=4`

| Check | Result |
|-------|--------|
| Row counts | `dma` 8 · `dma_metric` 241 (17 real + 224 generated) · `metrics_eval` 5 · reports 5 · WOs 4 · pressure 3 · sensors 3 · sites 5 · crews 5 · landmarks 8 · `cases` 4 · `case_audit` 4 |
| Baseline | exactly **28 generated rows per DMA** |
| Polygons | only **DMA-GUL-014, DMA-MDP-007** (the other 6 stay null) |
| Cases (B-05 via A-10) | CASE-WO-8831 `new` (crew_lead_night) · CASE-WO-9012 `assigned` (zone_engineer_mirpur) · CASE-WO-9100 `new` (control_room) · CASE-WO-9155 `new` (control_room) |
| Second seed | no-op (`False`) |

**PASS**

### E2: newest-observation view at 2025-12-01T18:00Z

| DMA | Newest | Flags | Night flow vs baseline (n) | Flagged rows in baseline | Context |
|-----|--------|-------|----------------------------|--------------------------|---------|
| GUL-014 | 12-01 sample | ok | 21.5 vs 18.20 (28) | none | 3 reports, 1 WO, sensor live |
| DHN-003 | 12-01 sample (**not** the 11-30 billing day) | ok | 12.4 vs 12.38 (28) | none (billing day excluded) | 0 reports, 1 WO, sensor live |
| MDP-007 | 12-01 sample | ok | 23.4 vs 15.01 (28) | none | 0 reports in 6 h, 1 WO, sensor live |

**PASS**

### Regression and cross-track

| Step | What | Result |
|------|------|--------|
| R1 | F-A1 + F-A2 checks (schema, contracts, ingest, invalid rejects, idempotent re-ingest) | **PASS** (covered by the areas below) |
| R2 | Full suite, Track A + Track B | **PASS**: 230 passed, 0 skipped |
| R3 | Per area | contracts 11 · nlp 24 · schema 13 · detect 38 · normalize 20 · invalid 28 · upsert 13 · baseline 11 · observation 13 · engine 15 · temporal 12 · reports 16 · seed/reset 11 · B: cases 4 · api 8 · fixture 9 · shell 15 · setup 10 · web 6 |
| X | Cross-track smoke on B's app after a manual boot sequence | `/health` 200 · `/api/v1/system` 200 (`seeded: true`) · `/api/v1/map` 200 · `/api/v1/dma/DMA-GUL-014` 200 (stub: empty series) · `/` 200 · **`/api/v1/queue` 503** |

## Measured values
- Baseline (A-09): GUL-014 night-flow median 18.20 (+18.1 % on 12-01); MDP-007 consumption median 507.4 (+8.4 % on 12-01).
- Seed + first recompute on a fresh DB ≈ 2.5 s (mostly the one-off scikit-learn import); warm recompute ≈ 250 ms.

## Known gaps / follow-ups (all logged in TASKS.md "Requests to B")
1. **B's startup** doesn't run the ARCH §14.3 sequence: a fresh DB fails to boot (`no such table: system_state`), and nothing is seeded or computed.
2. **`/api/v1/queue`** reads only fixtures, never `engine.current()` → 503 after a real recompute.
3. **`/api/v1/dma/{id}`** builds a stub from the DB instead of returning `engine.dma_detail()` → empty series / role outputs.
4. Minor (observability): B's `case.transition` log message has no case id or states, because B's JSON formatter drops those extra fields.
5. Live Docker checks still pending (docker group permission on this machine).

## Sign-off
- [x] Owner re-ran the E2E check and agrees with the results above

Signed off: j-amil-l, 2025-12-04 (startup wiring and queue route pending on Track B)
