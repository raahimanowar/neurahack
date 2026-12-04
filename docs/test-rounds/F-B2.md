# Feature test round F-B2: Cases

| | |
|---|---|
| Feature | **F-B2 Cases** (TASKS.md "Feature test rounds") |
| Tasks | B-05 · B-09 (all approved) |
| Owner | `raahimanowar` (Track B) · branch `track-b`, integrated into `main` |
| Date | 2026-12-04 |
| Environment | Integrated code (`main` with `track-a` merged). Docker Compose stack from this checkout (`docker compose up -d --build`, health 200, container healthy); pytest on Windows, Python 3.14 locally and 3.12 in the image |
| E2E check (TASKS.md) | full case lifecycle via API with all three roles, role not allowed 403, invalid transition 409, audit per step |

## Results

| Step | What | Evidence | Result |
|------|------|----------|--------|
| E1 | Full role flow on CASE-WO-9100 (live) | coordinator assign → crew lead acknowledge → start → analyst resolve `false_positive_reports` → close; 5 `case.transition` lines (docs/OBSERVABILITY.md) | **PASS** |
| E2 | Refusals | crew lead `acknowledged → closed` → 409, no audit row; wrong role → 403 (`tests/test_case_routes.py`) | **PASS** |
| E3 | Work-order sync | Scenario E → CASE-WO-8831 `closed` by `system:wo_sync` (`leak_repaired`), owner `crew_lead_night` kept; re-replay → still 2 audit rows | **PASS** |
| E4 | No auto-dispatch | `auto_dispatch` refused with 422; absent from app/ and web/ (regex scan test) | **PASS** |
| R | Cross-feature regression | `pytest -q` on the integrated tree | **PASS**: 442 passed, 0 skipped, 0 failed |
| X | Cross-track smoke | `/health` 200 · queue in the UI · Scenario B replay → DHN-003 #3, 0.50, review | **PASS** |

## Known gaps / follow-ups
- None.
