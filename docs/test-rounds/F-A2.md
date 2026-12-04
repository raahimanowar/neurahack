# Feature test round F-A2: Ingest

| | |
|---|---|
| Feature | **F-A2 Ingest** (TASKS.md "Feature test rounds") |
| Tasks | A-04 loaders + detection · A-05 NLP utils · A-06 normalization · A-07 validation + rejects · A-08 upsert + idempotency (all approved) |
| Owner | `j-amil-l` (Track A) · branch `track-a` |
| Date | 2025-12-04 |
| Environment | Python 3.12 via `uv` (`pydantic==2.*`, `pytest==8.*`, `jsonschema==4.23.*`). **No Docker stack yet:** B-01's `make up` / `make test` exist only on `track-b`, not on `main`. |
| E2E check (TASKS.md) | ingest every sample file; `invalid_ingest.csv` → 6 coded rejects; the same file twice → all `unchanged` |

## Method

The working tree (tracked + new files, no `__pycache__`; 62 files) was copied into a fresh temporary folder, standing in for `make clean && make up` until B-01 is on `main`. Every check ran from that copy against a brand-new SQLite file.

## Results

### E1: ingest every sample file into a fresh DB (seed order, source `sample`)

| File | Entity | Accepted | Rejected | Error |
|------|--------|---------:|---------:|-------|
| dma_master.csv | dma_master | 8 | 0 | none |
| landmark_gazetteer.csv | landmark_gazetteer | 8 | 0 | none |
| critical_sites.csv | critical_sites | 5 | 0 | none |
| crews.csv | crews | 5 | 0 | none |
| work_orders.csv | work_orders | 4 | 0 | none |
| pressure_events.csv | pressure_events | 3 | 0 | none |
| dma_metrics.csv | dma_metrics | 17 | 0 | none |
| citizen_reports.csv | citizen_reports | 5 | 0 | none |
| dma_boundaries.geojson | dma_boundaries | 2 | 0 | none |

Stored rows: `dma` 8 (2 with polygons) · `dma_metric` 17 · `citizen_report` 5 · `work_order` 4 · `pressure_event` 3 · `sensor_feed` 3 (derived from pressure events) · `critical_site` 5 · `crew` 5 · `landmark` 8 · `metrics_eval` 5 (ground truth kept apart from metrics). **PASS**

### E2: `invalid_ingest.csv` (source `upload`)

| Data row | Reason code |
|---------:|-------------|
| 1 | `schema:metered_consumption_kl:minimum` (-50) |
| 2 | `invalid_timestamp` ("not-a-timestamp") |
| 3 | `unknown_dma` (DMA-XXX-999) |
| 4 | `unknown_flag` (unknown_flag) |
| 5 | `not_numeric` ("abc") |
| 6 | `missing_required:dma_id` (empty) |

0 accepted, 6 rejected, 6 `ingest_reject` rows, 6 WARN `ingest.row_rejected` log lines; `dma_metric` still 17. **PASS**

### E3: the same files again

2nd run over all 9 sample files: **accepted 0, unchanged 57, rejected 0**; every table's row count identical to E1. **PASS**
(The unit suite also re-ingests all 16 pack files, scenarios included, with the same result: `tests/test_upsert.py`.)

### Regression and cross-track

| Step | What | Result |
|------|------|--------|
| R1 | F-A1 E2E: schema applies twice (18 tables, WAL); contracts import with no `auto_dispatch` | **PASS** |
| R2 | Full suite `pytest -q -rs` | **PASS**: 125 passed, 0 skipped, 0 failed |
| R3 | Per area | contracts 11 · nlp 24 · schema 11 · detect 38 · normalize 18 · invalid 27 · upsert 11 |
| X | Cross-track smoke (`/health`, queue in UI, one replay) | **SKIP**: `origin/main` is still `1777ed7`; Track B is at B-02 (in progress) on `origin/track-b`, not integrated |

## Measured values
- Scenario B report mapping (from A-05/A-06): all 10 flood reports → DMA-DHN-003; 3 without `dma_id_hint` mapped via landmark.
- Language labels corrected on the pack: 3 of 15 (RPT-1003 `mixed`→`bn`; RPT-1010 and RPT-1020 `en`→`bn_latn`).
- Dedup counts (6 unique for Scenario B) aren't measured yet: that's R3 in A-14.

## Known gaps / follow-ups
1. **Live checks skipped** until B-01 is in `main` and pulled into `track-a` (PLAN.md §5.3, S0). Rerun then: `make test` (expect 125+ passed), `make invalid`, and `make logs | grep ingest.row_rejected` (expect 6).
2. **Metrics hook** `ingest_rows_total` is wired but inactive until B-02's `app/metrics.py` reaches `track-a`.
3. **Case sync** for the Scenario E work-order update waits on B-05 `sync_work_order` (the result warns "case sync pending").
4. **For S0** (TASKS.md Contract log / Decisions): B acknowledges the `cases` table name, the extra contract models, and the `sync_work_order` payload; ARCHITECTURE.md §5.4 gains `unknown_work_order` and `integrity_error`.
5. Docker still isn't usable for this user (`/var/run/docker.sock` permission); add the user to the `docker` group before the live checks.

## Sign-off
- [x] Owner re-ran the E2E check and agrees with the results above

Signed off: j-amil-l, 2025-12-04 (live Docker checks to be rerun after B-01 reaches `main`)
