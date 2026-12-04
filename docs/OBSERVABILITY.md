# OBSERVABILITY.md — evidence (B-07, B-19)

How to see what the platform is doing, with real output captured from a running stack (seeded
sample data, simulated clock `2025-12-01T18:00:00Z`). The Ops page (`/ops.html`) shows the same
information live without Grafana.

## `/health`

`GET /health` on a seeded stack (HTTP 200):

```json
{
  "status": "ready",
  "db": "ok",
  "seeded": true,
  "as_of": "2025-12-01T18:00:00Z",
  "roles": { "temporal": "ok", "hydraulic": "ok", "reports": "ok", "impact": "ok" },
  "mode": "normal",
  "snapshot_version": 7,
  "policy_version": "policy-1.1",
  "model_versions": {
    "temporal": "temporal-1.0", "hydraulic": "hydraulic-1.0",
    "reports": "reports-1.0", "impact": "impact-1.0"
  },
  "admin_token": "ok",
  "toggles": []
}
```

- Before the first snapshot `/health` returns **503** with `status: "starting"`. Compose
  `service_healthy` waits for the 200.
- A role that fails or is toggled off keeps HTTP 200, with `status: "degraded"` and that role
  `unavailable`.
- A missing DB returns 503 with `db: "error"`, never a stack trace.
- `admin_token` is `disabled` (no token, admin answers 503), `insecure` (still `change-me`) or `ok`.
- Every response, including `/health`, `/metrics` and errors, carries `X-Policy-Version` and
  `X-Snapshot-Version`.

## `/metrics` excerpt

Real lines from `GET /metrics` after seeding, a Scenario B replay, one rejected upload and
about 7 000 load-test requests:

```text
http_request_duration_seconds_count{method="GET",path="/api/v1/queue",status="200"} 7105.0
ingest_rows_total{entity="dma_master",reason="",result="accepted"} 8.0
ingest_rows_total{entity="dma_metrics",reason="",result="accepted"} 18.0
ingest_rows_total{entity="citizen_reports",reason="",result="accepted"} 15.0
ingest_rows_total{entity="citizen_reports",reason="not_numeric",result="rejected"} 1.0
recompute_duration_seconds_count 7.0
recompute_duration_seconds_sum 7.851905900010024
role_status{role="temporal"} 1.0
role_status{role="hydraulic"} 1.0
role_status{role="reports"} 1.0
role_status{role="impact"} 1.0
fusion_rules_fired_total{rule="F3"} 6.0
fusion_rules_fired_total{rule="F4"} 7.0
fusion_rules_fired_total{rule="F8"} 41.0
fusion_rules_fired_total{rule="F10"} 20.0
queue_mode{mode="normal"} 1.0
queue_mode{mode="fallback"} 0.0
```

Families registered in `app/metrics.py`: `http_request_duration_seconds`, `ingest_rows_total`,
`recompute_duration_seconds`, `role_status`, `fusion_rules_fired_total`, `queue_mode`,
`case_transitions_total`, `dma_confidence`, `feed_degraded`.

### Prometheus and Grafana (optional)

`make observe` starts the `observe` compose profile:
- Prometheus on :9090 scrapes `app:8000/metrics` every 5 s (`ops/prometheus.yml`).
- Grafana on :3000 (anonymous viewer; admin password from `GRAFANA_ADMIN_PASSWORD`) loads
  the provisioned dashboard **NeuraHack · operations** (`ops/grafana/provisioning/`). Panels:
  - queue latency p50/p95/p99 and requests per second by path
  - role status, queue mode, degraded feeds and recompute time
  - ingested rows by result and fusion rules fired
  - confidence per DMA and case transitions

The demo does not need it: the Ops page shows the same health, toggles and load-test numbers.

## Logs

One JSON object per line on stdout (`make logs`), written by `app/logging.py`. Fields: `ts`,
`level`, `event`, `message`, plus `dma_id`, `snapshot_version` and `as_of` where relevant.
Wall-clock `ts` is for operations; domain time is `as_of`.

```json
{"ts": "2026-12-04T07:18:23.415817Z", "level": "INFO", "event": "seed.completed", "message": "seed seed-1.0 completed: dma_master=8, landmark_gazetteer=8, critical_sites=5, crews=5, work_orders=4, pressure_events=3, dma_metrics=17, citizen_reports=5, dma_boundaries=2, generated_baseline=224, cases=4"}
{"ts": "2026-12-04T07:18:23.383617Z", "level": "INFO", "event": "ingest.completed", "message": "dma_master.csv (dma_master, sample): accepted 8, unchanged 0, rejected 0"}
{"ts": "2026-12-04T07:18:27.087455Z", "level": "INFO", "event": "recompute.finished", "message": "recompute finished: snapshot 1, 8 ranked, 3623.1 ms", "snapshot_version": "1", "as_of": "2025-12-01T18:00:00Z"}
{"ts": "2026-12-04T07:30:41.470618Z", "level": "INFO", "event": "scenario.replayed", "message": "scenario b replayed: accepted 11, unchanged 0, rejected 0"}
{"ts": "2026-12-04T07:31:49.310634Z", "level": "INFO", "event": "fusion.rule_fired", "message": "F3 fired for DMA-DHN-003 (priority 0.108, confidence 0.50)", "dma_id": "DMA-DHN-003", "snapshot_version": "13"}
{"ts": "2026-12-04T07:31:49.310759Z", "level": "INFO", "event": "fusion.rule_fired", "message": "F8 fired for DMA-DHN-003 (priority 0.108, confidence 0.50)", "dma_id": "DMA-DHN-003", "snapshot_version": "13"}
{"ts": "2026-12-04T07:31:49.310166Z", "level": "INFO", "event": "fusion.rule_fired", "message": "F4 fired for DMA-GUL-014 (priority 0.537, confidence 0.90)", "dma_id": "DMA-GUL-014", "snapshot_version": "13"}
{"ts": "2026-12-04T07:18:32.887163Z", "level": "INFO", "event": "clock.advanced", "message": "clock advanced to 2025-12-02T00:00:00Z", "as_of": "2025-12-02T00:00:00Z"}
```

Case transitions (demo flow 2 on CASE-WO-9100, then Scenario E). One line per accepted
transition, with the actor's role and the resolution code. The refused step in the middle
(crew lead trying `acknowledged → closed`) returned 409 and wrote no line and no audit row:

```json
{"ts": "2026-12-04T07:37:32.007557Z", "level": "INFO", "event": "case.transition", "message": "CASE-WO-9100: new → assigned by coordinator"}
{"ts": "2026-12-04T07:37:32.734390Z", "level": "INFO", "event": "case.transition", "message": "CASE-WO-9100: assigned → acknowledged by crew_lead"}
{"ts": "2026-12-04T07:37:33.729553Z", "level": "INFO", "event": "case.transition", "message": "CASE-WO-9100: acknowledged → in_progress by crew_lead"}
{"ts": "2026-12-04T07:37:34.469205Z", "level": "INFO", "event": "case.transition", "message": "CASE-WO-9100: in_progress → resolved by nrw_analyst (false_positive_reports)"}
{"ts": "2026-12-04T07:37:35.166350Z", "level": "INFO", "event": "case.transition", "message": "CASE-WO-9100: resolved → closed by nrw_analyst (false_positive_reports)"}
{"ts": "2026-12-04T07:37:46.015195Z", "level": "INFO", "event": "case.transition", "message": "CASE-WO-8831: new → closed by system (leak_repaired)"}
{"ts": "2026-12-04T07:37:46.021848Z", "level": "INFO", "event": "scenario.replayed", "message": "scenario e replayed: accepted 2, unchanged 0, rejected 0"}
```

The actor's name (`R. Ahmed`, `system:wo_sync`, …) is in the `case_audit` row and the CSV export,
not in the log line.

### PII redaction

Phone numbers and email addresses in report text are replaced with `[redacted]` before
anything is stored in a reject row or written to a log. Raw report text is never logged at INFO.
Example: an uploaded report whose `lat` field was `call 01712345678` and whose text contained
`01712345678` and an email address.

```text
$ python -m app.cli ingest reports_with_pii.csv
reports_with_pii.csv · detected: citizen_reports · 0 accepted · 0 unchanged · 1 rejected
  row   1  lat                      not_numeric
```

```json
{"ts": "2026-12-04T07:31:15.924710Z", "level": "WARNING", "event": "ingest.row_rejected", "message": "rejected row 1 of reports_with_pii.csv (citizen_reports/citizen_report): not_numeric on lat"}
```

Stored reject (`GET /api/v1/ingest/runs/13/rejects`):

```json
[{"row_no": 1, "field": "lat", "reason": "not_numeric", "message": "'lat' is not a number: 'call [redacted]'"}]
```

A search of the full log for the phone number and the email address finds 0 matches.

---

## Resilience

Each failure the demo can show: how to trigger it, what the logs say, and what the operator sees.
The triggers are on the Ops page, so they need no shell. The `curl` form needs `ADMIN_TOKEN`.

### 1. Invalid ingest → rows rejected with codes, nothing half-stored

Trigger: Ingest page → drop `Data_Pack/Data_Pack/samples/invalid_ingest.csv`, or `make invalid`.

```json
{"ts": "2026-12-04T06:55:49.388051Z", "level": "WARNING", "event": "ingest.row_rejected", "message": "rejected row 3 of invalid_ingest.csv (dma_metrics/dma_metric): unknown_dma on dma_id"}
{"ts": "2026-12-04T06:55:49.388145Z", "level": "WARNING", "event": "ingest.row_rejected", "message": "rejected row 4 of invalid_ingest.csv (dma_metrics/dma_metric): unknown_flag on data_quality_flags"}
{"ts": "2026-12-04T06:55:49.388238Z", "level": "WARNING", "event": "ingest.row_rejected", "message": "rejected row 5 of invalid_ingest.csv (dma_metrics/dma_metric): not_numeric on metered_consumption_kl"}
{"ts": "2026-12-04T06:55:49.388329Z", "level": "WARNING", "event": "ingest.row_rejected", "message": "rejected row 6 of invalid_ingest.csv (dma_metrics/dma_metric): missing_required:dma_id on dma_id"}
{"ts": "2026-12-04T06:55:49.390874Z", "level": "INFO", "event": "ingest.completed", "message": "invalid_ingest.csv (dma_metrics, upload): accepted 0, unchanged 0, rejected 6"}
```

UI: `detected: dma_metrics · 0 accepted · 0 unchanged · 6 rejected`, reject table in the stale
colour with the reason codes, and a new ingest-log line.

![Invalid ingest](img/resilience-invalid-ingest.png)

### 2. One role down → degraded, not broken

Trigger: Ops → *Disable R2 hydraulic*, or
`curl -X POST -H "X-Admin-Token: $ADMIN_TOKEN" localhost:8000/api/v1/admin/fail/role:hydraulic`.

```json
{"ts": "2026-12-04T07:31:44.656750Z", "level": "WARNING", "event": "admin.toggle", "message": "admin disabled role:hydraulic"}
{"ts": "2026-12-04T07:31:45.287278Z", "level": "INFO", "event": "fusion.rule_fired", "message": "F6 fired for DMA-MDP-007 (priority 0.675, confidence 0.68)", "dma_id": "DMA-MDP-007", "snapshot_version": "8"}
{"ts": "2026-12-04T07:31:45.287541Z", "level": "INFO", "event": "fusion.rule_fired", "message": "F6 fired for DMA-GUL-014 (priority 0.527, confidence 0.76)", "dma_id": "DMA-GUL-014", "snapshot_version": "8"}
```

UI: status strip `Roles 3/4 · hydraulic down`, hydraulic factor segment greyed (*n/a*),
confidence lowered by F6 (MDP-007 0.84 → 0.68), `/health` `status: "degraded"`, HTTP 200.

![Role down](img/resilience-role-down.png)

### 3. Intelligence down → fallback ranker

Trigger: Ops → *Disable intelligence*, or `…/api/v1/admin/fail/intel`.

```json
{"ts": "2026-12-04T07:31:46.409895Z", "level": "WARNING", "event": "admin.toggle", "message": "admin disabled intel"}
{"ts": "2026-12-04T07:31:46.421257Z", "level": "WARNING", "event": "fallback.activated", "message": "fallback ranker active: intelligence layer disabled by admin toggle; every item needs manual review", "as_of": "2025-12-01T18:00:00Z"}
```

UI: banner "Fallback ranking · manual review" on every page, `policy fallback-1.0`, every row
*review required*, factor bars empty, `queue_mode{mode="fallback"} 1`. The queue keeps serving.
The load test measured fallback mode too ([LOADTEST.md](LOADTEST.md)).

![Fallback](img/resilience-fallback.png)

### 4. Stale and offline pressure feeds (Scenario C) → per-DMA degraded mode

Trigger: Ingest → *Replay C*, or `make replay-c`.

UI: GUL-014 `stale since 14:32` and MDP-007 `offline since 10:05`, both hatched in the queue and
on the map. Confidence is capped (GUL-014 0.33, MDP-007 0.35), both *review required*, with the
caveat "Evidence frozen at … · rank frozen". The strip shows `Pressure · degraded (2)`. The rows
keep their queue position; there is no global outage banner. In the logs, F5 and F8 fire for
both DMAs ([eval/RESULTS.md](../eval/RESULTS.md) §1 shows the same values).

![Stale feeds](img/resilience-stale-feed.png)

### 5. Database read-only → reads keep working

Trigger: Ops → *Simulate DB read-only*, or `…/api/v1/admin/fail/db_readonly`.

```text
$ curl -X POST localhost:8000/api/v1/clock -H 'Content-Type: application/json' -d '{"as_of":"2025-12-01T19:00:00Z"}'
{"error":"read_only","detail":"read-only, retry later"}
```

`GET /api/v1/queue` keeps answering 200 from memory. Admin paths stay usable, so *Restore all*
undoes the drill.

### Recovery

Ops → *Restore all* (`admin.toggle … restored all toggles`, then `recompute.finished`) brings
back `Roles 4/4` and normal mode. *Reset to baseline* re-seeds and resets the clock.
