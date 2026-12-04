# Feature test round F-B5: Control and resilience

| | |
|---|---|
| Feature | **F-B5 Control and resilience** (TASKS.md "Feature test rounds") |
| Tasks | B-10 · B-11 · B-15 (all approved) |
| Owner | `raahimanowar` (Track B) · branch `track-b`, integrated into `main` |
| Date | 2026-12-04 |
| Environment | Integrated code (`main` with `track-a` merged). Docker Compose stack from this checkout (`docker compose up -d --build`, health 200, container healthy); pytest on Windows, Python 3.14 locally and 3.12 in the image |
| E2E check (TASKS.md) | admin token rules; CLI replay updates the UI live; Ops page drives the drills |

## Results

| Step | What | Evidence | Result |
|------|------|----------|--------|
| E1 | Admin token rules | `tests/test_admin.py` (unset → 503, wrong → 401, `change-me` → insecure) | **PASS** |
| E2 | Replays (live) | B: 11 accepted, again 11 unchanged; C, E, A all 200; `as_of` moves forward only | **PASS** |
| E3 | Ops page (merged with Track A's version) | `tests/test_ops_ui.py` (A's 10 checks) + `tests/test_web_pages.py`; screenshot: health incl. Crews/Admin, toggles, active toggles, feeds, crews, load-test table | **PASS** |
| E4 | Drills | role down → `Roles 3/4 · hydraulic down`; intel → fallback banner, `fallback-1.0`; read-only → writes 503 | **PASS** |
| R | Cross-feature regression | `pytest -q` on the integrated tree | **PASS**: 442 passed, 0 skipped, 0 failed |
| X | Cross-track smoke | `/health` 200 · queue in the UI · Scenario B replay → DHN-003 #3, 0.50, review | **PASS** |

## Known gaps / follow-ups
- Fixed during the round: crews showed "0 on shift" (data uses `available`/`busy`/`off_shift`); the load-test panel was empty in Docker (results now mounted read-only into the app container).
