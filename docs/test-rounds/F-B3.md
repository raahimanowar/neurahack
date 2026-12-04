# Feature test round F-B3: API core

| | |
|---|---|
| Feature | **F-B3 API core** (TASKS.md "Feature test rounds") |
| Tasks | B-06 · B-07 · B-08 (all approved) |
| Owner | `raahimanowar` (Track B) · branch `track-b`, integrated into `main` |
| Date | 2026-12-04 |
| Environment | Integrated code (`main` with `track-a` merged). Docker Compose stack from this checkout (`docker compose up -d --build`, health 200, container healthy); pytest on Windows, Python 3.14 locally and 3.12 in the image |
| E2E check (TASKS.md) | queue/dma/map/system with headers; `/health` 503→200; upload → recompute |

## Results

| Step | What | Evidence | Result |
|------|------|----------|--------|
| E1 | Read routes + version headers | `tests/test_api.py` (reads, writes, errors, admin all carry `X-Policy-Version` / `X-Snapshot-Version`) | **PASS** |
| E2 | `/health` 503 → 200 | `tests/test_health.py`; live 200 after first snapshot | **PASS** |
| E3 | Invalid upload (live) | `invalid_ingest.csv` → 0 accepted, 6 rejected, coded reasons | **PASS** |
| E4 | Fresh ranking (live) | MDP-007 #1 0.537/0.84, GUL-014 #2 0.537/0.90 | **PASS** |
| R | Cross-feature regression | `pytest -q` on the integrated tree | **PASS**: 442 passed, 0 skipped, 0 failed |
| X | Cross-track smoke | `/health` 200 · queue in the UI · Scenario B replay → DHN-003 #3, 0.50, review | **PASS** |

## Known gaps / follow-ups
- None.
