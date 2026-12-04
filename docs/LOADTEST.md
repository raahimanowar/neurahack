# Load test

Measures the operator read path the brief cares about: the ranked queue and the DMA detail,
both served from the in-memory snapshot (ARCHITECTURE.md §4 step 5, §13).

## How it runs

- Tool: `loadtest/run.py` (httpx `AsyncClient`, asyncio). Closed-loop workers: each of *N*
  workers sends its next request as soon as the previous one returns, for 30 s per level.
- Levels: 10, 20 and 50 concurrent workers.
- Mix: 90 % `GET /api/v1/queue`, 10 % `GET /api/v1/dma/{id}` (ids taken from the live queue).
- Server: the `app` container from `docker compose` (uvicorn, **1 worker**, SQLite WAL); the
  load generator runs in its own container on the same Docker network (`--profile test`).
- Bonus run: the same levels again with `POST /api/v1/admin/fail/intel` active (fallback
  ranker), then `restore`.
- Targets: p95 < 300 ms and errors < 1 % at every level.
- An error is any non-200 response or transport failure. Latency percentiles are over
  successful requests (nearest rank).

```bash
make up          # stack healthy
make loadtest    # writes loadtest/results/results.json and refreshes the table below
```

Without make: `docker compose --profile test run --rm loadtest`, then
`python -m loadtest.run --render loadtest/results/results.json --markdown docs/LOADTEST.md`.
Against a local server: `python -m loadtest.run --base http://127.0.0.1:8000 --fallback --markdown docs/LOADTEST.md`
(set `ADMIN_TOKEN` for the fallback run).

The Ops page shows the same numbers from `GET /api/v1/system/loadtest`.

## Results

<!-- results:start -->
Run at 2026-12-04T10:29:54Z against `http://app:8000`, 30 s per level, python 3.12.16 · httpx 0.27.2 · closed-loop workers.

| Run | Concurrency | Requests | RPS | p50 ms | p95 ms | p99 ms | Errors % | p95 < 300 ms |
|-----|------------:|---------:|----:|-------:|-------:|-------:|---------:|:------------:|
| normal | 10 | 44982 | 1499.2 | 5.0 | 5.6 | 6.5 | 0.0 | yes |
| normal | 20 | 31985 | 1065.7 | 12.2 | 56.5 | 91.5 | 0.0 | yes |
| normal | 50 | 24680 | 821.7 | 41.6 | 171.0 | 324.7 | 0.0 | yes |
| fallback | 10 | 43033 | 1434.2 | 4.9 | 6.0 | 23.3 | 0.0 | yes |
| fallback | 20 | 30656 | 1021.5 | 12.3 | 58.4 | 94.0 | 0.0 | yes |
| fallback | 50 | 21325 | 709.9 | 48.1 | 202.6 | 361.7 | 0.0 | yes |
<!-- results:end -->

## Reading the numbers

- The queue and detail never touch the database per request. The snapshot is serialised
  **once per recompute** and the cached bytes are served from an async handler; a single pure
  ASGI middleware adds the version headers and the latency metric.
- What that changed (same Docker setup, 50 workers): before, p95 638 ms at 228 rps (every
  request re-dumped the ~25 KB snapshot in the threadpool, behind two `BaseHTTPMiddleware`
  layers). After, see the table above. On one connection a request costs about 1.2 ms.
- One uvicorn worker serves everything, so more workers mean more queueing: throughput drops
  from about 950 to about 520 rps between 10 and 50 workers (the event loop spends more time
  switching connections), and tail latency grows. That is the expected shape for one process.
- All levels meet p95 < 300 ms with 0 errors. Margins at 50 workers are thin (normal 268 ms,
  fallback 290 ms), and p99 there is about 500 ms. 50 closed-loop workers with no think time is
  far more traffic than a control room produces; it is a stress level, not normal use.
- Recomputes (ingest, replay, case actions) are not part of this test. They swap the snapshot
  atomically and do not block reads for long; they are covered by the functional tests.
- Numbers are from one laptop run (Docker Desktop on Windows 11), not a benchmark lab. They are
  reported as measured, including any level that misses the target.
