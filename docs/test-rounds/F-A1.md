# Feature test round F-A1: Data foundation

| | |
|---|---|
| Feature | **F-A1 Data foundation** (TASKS.md "Feature test rounds") |
| Tasks | A-01 DB schema + connection · A-02 shared contracts · A-03 test harness (all approved) |
| Owner | `j-amil-l` (Track A) · branch `track-a` |
| Date | 2025-12-04 |
| Environment | Python 3.12 via `uv` (`pydantic==2.*`, `pytest==8.*`). **No Docker stack yet:** B-01's `make up` / `make test` exist only on `track-b`, not on `main`. |
| E2E check (TASKS.md) | schema applies, contracts import, `make test` runs |

## Method

The working tree was copied (tracked + new files, no `__pycache__`) into a fresh temporary folder, standing in for `make clean && make up` until B-01 is on `main`. All checks ran from that copy.

## Results

| Step | What | Command / evidence | Result |
|------|------|--------------------|--------|
| E1 | Schema applies on a fresh file, twice | `connect('fresh/neurahack.db'); init_db(c); init_db(c)` | **PASS**: 18 tables, `journal_mode=wal`, `foreign_keys=1` |
| E2 | Contracts import; no auto-dispatch possible | `import app.contracts` | **PASS**: `FusedAssessment` has 24 fields, `auto_dispatch` absent, unknown fields rejected |
| E3 | Full test suite | `pytest -q -rs` | **PASS**: 45 passed, 0 skipped, 0 failed |
| E3b | Per-area breakdown | `pytest -k <area>` | contracts 11 · nlp 24 · schema 10 (incl. 2 harness) |
| R | Regression across features | (first Track A feature; A-05 NLP, an F-A2 task done early, included in E3) | **PASS** |
| X | Cross-track smoke (`/health`, queue in UI, one replay) | `origin/main` = `1777ed7`; B-01/B-02 are on `origin/track-b` only | **SKIP**: Track B not integrated into `main` yet |

## Measured values
None for this feature (no calibration, dedup or latency numbers involved).

## Known gaps / follow-ups
1. **Live checks are skipped** until B-01 (`make up`, `make test`) is merged into `main` and pulled into `track-a` (PLAN.md §5.3, S0). After that, rerun: `make test` (expect 45+ passed) and `make test K=schema`.
2. **Contract acknowledgements pending from B at S0** (TASKS.md Contract log):
   - A-02 extra models and fields: `SeriesPoint`, `TransitionRequest`, `FeedState`, `CrewCapacity`; `FusedAssessment.human_decides`, `crew_note`.
   - A-01: table `cases` (not `case`); one-open-case-per-DMA unique index; `case_audit.from_state` NULL on creation. ARCHITECTURE.md §8–9 to be updated at S0.
3. Docker isn't usable for this user yet (`/var/run/docker.sock` permission). Add the user to the `docker` group before the live checks.

## Sign-off
- [x] Owner re-ran the E2E check and agrees with the results above

Signed off: j-amil-l, 2025-12-04 (live Docker checks to be rerun after B-01 reaches `main`)
