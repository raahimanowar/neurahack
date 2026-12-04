# Feature test round F-B1: Platform

| | |
|---|---|
| Feature | **F-B1 Platform** (TASKS.md "Feature test rounds") |
| Tasks | B-01 · B-02 · B-03 · B-04 (all approved) |
| Owner | `raahimanowar` (Track B) · branch `track-b`, integrated into `main` |
| Date | 2026-12-04 |
| Environment | Integrated code (`main` with `track-a` merged). Docker Compose stack from this checkout (`docker compose up -d --build`, health 200, container healthy); pytest on Windows, Python 3.14 locally and 3.12 in the image |
| E2E check (TASKS.md) | clean clone → `make up` healthy, non-root, offline assets, fixtures |

## Results

| Step | What | Evidence | Result |
|------|------|----------|--------|
| E1 | Stack builds and turns healthy | `docker compose up -d --build` → `neurahack-app-1 Up (healthy)`, `/health` 200 `status: ready` | **PASS** |
| E2 | Non-root, Data_Pack read-only | Dockerfile `USER app`; compose mounts `./Data_Pack/Data_Pack:/data_pack:ro` | **PASS** |
| E3 | Offline assets | `tests/test_web_shell.py` (no `http(s)://` in pages, vendored Alpine/MapLibre/fonts) | **PASS** |
| E4 | Fixtures b/c serve the UI | `tests/test_fixtures.py`, `tests/test_api.py::test_map_marks_degraded_dma_under_fixture_c` | **PASS** |
| R | Cross-feature regression | `pytest -q` on the integrated tree | **PASS**: 442 passed, 0 skipped, 0 failed |
| X | Cross-track smoke | `/health` 200 · queue in the UI · Scenario B replay → DHN-003 #3, 0.50, review | **PASS** |

## Known gaps / follow-ups
- `make` is not installed on this Windows machine; the equivalent raw commands were run (README lists both). A truly clean clone on a second machine was not tried.
