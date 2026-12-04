# Feature test round F-B6: Ingest UI and map

| | |
|---|---|
| Feature | **F-B6 Ingest UI and map** (TASKS.md "Feature test rounds") |
| Tasks | B-13 · B-14 (all approved) |
| Owner | `raahimanowar` (Track B) · branch `track-b`, integrated into `main` |
| Date | 2026-12-04 |
| Environment | Integrated code (`main` with `track-a` merged). Docker Compose stack from this checkout (`docker compose up -d --build`, health 200, container healthy); pytest on Windows, Python 3.14 locally and 3.12 in the image |
| E2E check (TASKS.md) | upload + reject table + replay buttons; offline map with hatch |

## Results

| Step | What | Evidence | Result |
|------|------|----------|--------|
| E1 | Ingest page | screenshot `docs/img/resilience-invalid-ingest.png`: ingest log shows `invalid_ingest.csv · 0 accepted · 6 rejected` | **PASS** |
| E2 | Offline map | no tiles, background-only style, hatch pattern for degraded DMAs (Scenario C screenshot) | **PASS** |
| E3 | Markers | `tests/test_web_pages.py` (addImage, fill-pattern, approx points, `sources: {}`) | **PASS** |
| R | Cross-feature regression | `pytest -q` on the integrated tree | **PASS**: 442 passed, 0 skipped, 0 failed |
| X | Cross-track smoke | `/health` 200 · queue in the UI · Scenario B replay → DHN-003 #3, 0.50, review | **PASS** |

## Known gaps / follow-ups
- None.
