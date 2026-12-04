# OBSERVABILITY.md — evidence (B-07, B-19)

Observability evidence for the NeuraHack command platform. The Ops page (`/ops.html`) shows the same information live without Grafana.

## `/health`

Sample response from a locally seeded test database with the `fresh` snapshot fixture (HTTP 200):

```json
{
  "status": "ready",
  "db": "ok",
  "seeded": false,
  "as_of": "2025-12-01T18:00:00Z",
  "roles": {
    "temporal": "ok",
    "hydraulic": "ok",
    "reports": "ok",
    "impact": "ok"
  },
  "mode": "normal",
  "snapshot_version": 1,
  "policy_version": "policy-1.0",
  "model_versions": {
    "temporal": "1.0",
    "hydraulic": "1.0",
    "reports": "1.0",
    "impact": "1.0"
  },
  "admin_token": "disabled",
  "toggles": []
}
```

`seeded` is `false` here because the sample used an empty test database; a boot-seeded stack reports `true`. Before the first snapshot `/health` returns **503** with `status: "starting"`, `snapshot_version: null` and all roles `unavailable`. Role failures keep HTTP 200 with `status: "degraded"`. A missing DB returns 503 with `db: "error"` and no stack trace.

Every response (including `/health` and `/metrics`) carries `X-Policy-Version` and `X-Snapshot-Version`.

## `/metrics` excerpt

```text
# HELP http_request_duration_seconds API request latency
# HELP ingest_rows_total Ingested rows by result
# HELP recompute_duration_seconds Queue recompute duration
# HELP role_status Role status: 1 ok, 0 down
# HELP fusion_rules_fired_total Fusion rules fired
# HELP queue_mode Queue mode: 1 active
# HELP case_transitions_total Case transitions
# HELP dma_confidence Current confidence per DMA
# HELP feed_degraded Degraded feed per DMA
```

`prometheus-client` metrics are registered in `app/metrics.py`. The optional `observe` compose profile adds Prometheus + Grafana.

## Logs

Structured JSON lines are emitted to stdout by `app/logging.py` with `ts`, `level`, `event`, `message` and optional `request_id`, `dma_id`, `snapshot_version`, `as_of`. Email addresses and Bangladesh mobile numbers in report text are replaced with `[redacted]` before a line is written.

## Resilience

*To be completed in B-19 with a trigger command, log excerpt and UI screenshot for each demoed failure (invalid ingest, role down, fallback, stale feed).*
