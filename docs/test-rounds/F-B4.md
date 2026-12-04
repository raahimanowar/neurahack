# Feature test round F-B4: Command UI

| | |
|---|---|
| Feature | **F-B4 Command UI** (TASKS.md "Feature test rounds") |
| Tasks | B-12 · B-12b (all approved) |
| Owner | `raahimanowar` (Track B) · branch `track-b`, integrated into `main` |
| Date | 2026-12-04 |
| Environment | Integrated code (`main` with `track-a` merged). Docker Compose stack from this checkout (`docker compose up -d --build`, health 200, container healthy); pytest on Windows, Python 3.14 locally and 3.12 in the image |
| E2E check (TASKS.md) | Command page against fixtures b/c and the real snapshot; case actions by role |

## Results

| Step | What | Evidence | Result |
|------|------|----------|--------|
| E1 | Real snapshot, fresh / role down / fallback / Scenario C | headless Edge screenshots `docs/img/resilience-*.png` against the live stack | **PASS** |
| E2 | Stale display | C: `offline since 10:05` / `stale since 14:32`, hatched, conf 0.35 / 0.33, review, frozen caveat | **PASS** |
| E3 | Role actions | `tests/test_command_ui.py` (role → actions → codes match `states.py`); live flow in browser earlier on B-12b | **PASS** |
| E4 | Wording | banned-word grep over app/web/ops/loadtest → only the `illegal_connection_review` enum | **PASS** |
| R | Cross-feature regression | `pytest -q` on the integrated tree | **PASS**: 442 passed, 0 skipped, 0 failed |
| X | Cross-track smoke | `/health` 200 · queue in the UI · Scenario B replay → DHN-003 #3, 0.50, review | **PASS** |

## Known gaps / follow-ups
- Fixed during the round: evidence lines showed "-0 kL excess loss"; the UI now never prints -0 and hides excess loss under 0.5 kL.
