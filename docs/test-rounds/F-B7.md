# Feature test round F-B7: Performance, observability, docs

| | |
|---|---|
| Feature | **F-B7 Performance, observability, docs** (TASKS.md "Feature test rounds") |
| Tasks | B-16 · B-17 · B-18 · B-19 (all approved) |
| Owner | `raahimanowar` (Track B) · branch `track-b`, integrated into `main` |
| Date | 2026-12-04 |
| Environment | Integrated code (`main` with `track-a` merged). Docker Compose stack from this checkout (`docker compose up -d --build`, health 200, container healthy); pytest on Windows, Python 3.14 locally and 3.12 in the image |
| E2E check (TASKS.md) | load-test table committed; OBSERVABILITY with real excerpts; `make observe` (if built); README links every deliverable |

## Results

| Step | What | Evidence | Result |
|------|------|----------|--------|
| E1 | Load test (Docker) | p95 11.8 / 93.0 / 267.7 ms at 10/20/50 (normal), 12.3 / 89.8 / 289.6 ms (fallback), 0 errors; `loadtest/results/results.json` committed | **PASS** |
| E2 | OBSERVABILITY | real `/health`, `/metrics`, ingest/fusion/case/fallback/role/redaction lines, 4 resilience screenshots | **PASS** |
| E3 | README deliverable links | every CTX §13.1 artifact linked; `docs/DATA_NOTE.md` now present from Track A | **PASS** |
| E4 | `make observe` | config valid (`docker compose --profile observe config`) | **SKIP**: images not pulled on this machine |
| R | Cross-feature regression | `pytest -q` on the integrated tree | **PASS**: 442 passed, 0 skipped, 0 failed |
| X | Cross-track smoke | `/health` 200 · queue in the UI · Scenario B replay → DHN-003 #3, 0.50, review | **PASS** |

## Known gaps / follow-ups
- Grafana panels not seen live (images not downloaded). Run `make observe` once to confirm.
