# ARCHITECTURE.md — final v1

Architecture for the NRW / Leak Prioritization Command Platform.
Requirements: [`CONTEXT.md`](CONTEXT.md). UI: [`DESIGN.md`](DESIGN.md).

**Design goal:** one service, few moving parts, every rubric item demonstrable, failures toggleable live, runs **offline** after build.

---

## 1. Final stack

| Layer | Choice | Why |
|-------|--------|-----|
| Backend | **Python 3.12 + FastAPI + uvicorn (1 worker) + Pydantic** | One language for ingest, roles, fusion and API. Async is enough for the load test. One worker keeps the in-memory snapshot + SQLite writer consistent. |
| Intelligence | **numpy, pandas, scikit-learn** (IsolationForest, TfidfVectorizer). CUSUM, MAD baseline and fusion rules are hand-written. | CPU-only, no model downloads, easy to explain |
| Validation | **jsonschema** (reuses the 10 `schemas/*.schema.json`) + stdlib `csv`/`json` | Direct schema reuse = "schema validation" point |
| Storage | **SQLite** (stdlib `sqlite3`, WAL mode) in a named Docker volume + in-memory last-good snapshot | Zero setup; reset = re-seed; fast reads |
| Frontend | **Static HTML/CSS/JS + Alpine.js + MapLibre (no basemap tiles)**, all **vendored** in `web/vendor/`, served by FastAPI `StaticFiles` | No npm, no build, no second container, works without internet |
| Observability | **prometheus-client** `/metrics`, JSON logs to stdout, `/health`; **optional** Prometheus + Grafana via compose profile `observe` | Meets the minimum; recommended tier available if time allows |
| Load test | **httpx + asyncio** script, 10/20/50 concurrency, p50/p95/p99 + error % | No extra infra; results committed as JSON + MD |
| Tests | **pytest** | Ingest rejects, scenario B/C/E assertions, fusion rules |
| Deploy | **Docker Compose**, `python:3.12-slim`, 1 required service | `docker compose up` on a clean machine |

---

## 2. System diagram

```mermaid
flowchart LR
  subgraph Sources
    DP[Data_Pack/Data_Pack<br/>mounted read-only]
    UP[UI upload · CLI · replay API]
  end

  subgraph APP[app container · FastAPI · 1 process]
    ING[Ingest<br/>detect · normalize · validate<br/>reject + log]
    GEN[Baseline generator<br/>labelled rows]
    subgraph ROLES[Intelligence layer · app/roles]
      R1[R1 Temporal / NRW anomaly]
      R2[R2 Hydraulic stress]
      R3[R3 Citizen report NLP]
      R4[R4 Impact scorer]
    end
    FUS[Fusion policy F1–F9<br/>confidence · review_required<br/>per-DMA degraded mode]
    RANK[Ranker + crew allocator]
    FB[Fallback rule ranker]
    SNAP[(Last-good snapshot<br/>in memory)]
    CASE[Cases<br/>state machine + audit]
    API[REST API + /health + /metrics]
    WEB[Static web<br/>Command · Ingest · Ops]
  end

  DB[(SQLite · WAL<br/>volume app_data)]
  PROM[Prometheus · optional] --> GRAF[Grafana · optional]
  LT[loadtest · httpx]

  DP --> ING
  UP --> ING
  ING --> DB
  GEN --> DB
  DB --> ROLES --> FUS --> RANK --> SNAP
  ROLES -. disabled / error .-> FB --> SNAP
  SNAP --> DB
  CASE <--> DB
  SNAP --> API
  CASE --> API
  WEB --> API
  API --> PROM
  LT --> API
```

The roles are **separate modules with a shared contract** (`app/roles/*.py`). They are named in the diagram, the API (`/api/v1/system`) and the UI factor bars, so "≥3 distinct roles" is visible without separate containers.

---

## 3. Data flow (one recompute cycle)

1. **Ingest** receives a file (upload / CLI / replay / boot seed):
   - auto-detect the entity type from headers or keys
   - normalize the quirks (§4.2)
   - validate with jsonschema + business rules
   - write accepted rows; write rejects to `ingest_reject` with a reason
   - log `ingest.completed`
2. **Recompute** (debounced, synchronous, under an asyncio lock) runs R1–R4 per DMA at the simulated `as_of` clock. Each role returns a `RoleOutput`. A role that errors or is disabled returns `status: unavailable`.
3. **Fusion** applies rules F1–F9 → per-DMA `FusedAssessment`.
4. **Ranker** sorts, then the **crew allocator** suggests assignments (never auto-assigns).
5. A **QueueSnapshot** (versioned: `snapshot_version`, `policy_version`, `model_versions`, `as_of`, `mode`) is stored in SQLite **and** held in memory. `GET /queue` serves the in-memory JSON.
6. Case actions write `case` + `case_audit`. A WO closure (Scenario E) triggers a recompute.

**Intelligence layer disabled or crashing** (admin toggle `intel`, or an exception in all roles) → the **fallback rule ranker** runs on raw metrics. The snapshot gets `mode: "fallback"`, every item `review_required: true`, and the UI shows a banner.

**Simulated clock:** `AS_OF` env (default `2025-12-01T18:00:00Z`). It can be changed via `POST /api/v1/clock`. Scenario replays advance it when their data is later (D/E/A).

---

## 4. Ingest

### 4.1 Entry points (all call the same `ingest_file()`)
- `POST /api/v1/ingest/upload` (multipart) — UI drop zone
- `POST /api/v1/scenarios/{a|b|c|d|e}/replay` — reads from `/data_pack/scenarios/...`
- CLI: `python -m app.cli ingest <path>` · `python -m app.cli replay b` · `python -m app.cli reset`
- Boot seed: if the DB is empty and `SEED_ON_START=true`, load all `samples/` (except `invalid_ingest.csv` and `holdout_injection.csv`) + generated baseline, then log `seed.completed`

### 4.2 Normalization (handles every known quirk)
| Quirk | Handling |
|-------|----------|
| `data_quality_flags` pipe string | split on `\|` → array, validate against the enum |
| Literal `"null"` / empty strings | → `None` |
| Wrong `language` label | re-detect: Bangla Unicode block → `bn`; Latin + Banglish lexicon (`pani, nai, kom, chap, e`) → `bn_latn`; else `en`. Keep the original in `language_raw`. |
| Missing `dma_id_hint` | gazetteer alias match (NFC-normalized, chandrabindu-insensitive, case-folded) → else `dma_id=null, needs_review=true`. Bare "Mirpur" is ambiguous → review. |
| Missing lat/lon | allowed; `geo_source='landmark'` when mapped via gazetteer |
| Scenario C flag-only overlay | **no** new metric values. Insert a `dma_status` row (flags, ts = when the flags apply); update `sensor_feed`; the last metric row keeps its original `ts` |
| Scenario E WO update | merge by `wo_id`, keep `assignee_role`, write a `case_audit` row |
| `ground_truth_tag` | stored only in the `metrics_eval` side table; **never** read by roles |

### 4.3 Reject reasons
`schema:<field>:<rule>` · `invalid_timestamp` · `unknown_dma` · `unknown_flag` · `not_numeric` · `missing_required:<field>` · `duplicate_key`.
Each reject → an `ingest_reject` row + a WARN log + `ingest_rows_total{entity,result="rejected",reason}`.
Expected for `invalid_ingest.csv`: **0 accepted, 6 rejected** (see CONTEXT §12.6).

### 4.4 Baseline generator (`app/gen/baseline.py`)
- Deterministic (`seed=42`). **28 days** per DMA ending the day before that DMA's first real row.
- Anchored on the DMA's earliest real row:
  - consumption with a weekly cycle ±3% plus noise
  - inflow = consumption + a normal loss band
  - night flow ~ N(real_first, 2%), kept below inflow/24
- Rows carry `source='generated'` + `generator_version`. Original rows are untouched (`source='sample'`). Scenario rows have `source='scenario_<x>'`.
- Documented in `docs/DATA_NOTE.md`.

---

## 5. Intelligence roles (`app/roles/`)

Shared contract:

```python
class RoleOutput(BaseModel):
    role: Literal["temporal", "hydraulic", "reports", "impact"]
    dma_id: str
    status: Literal["ok", "degraded", "unavailable"]
    score: float            # 0..1
    confidence: float       # 0..1, role's own confidence
    pattern: list[str]
    evidence: dict          # numbers only, cited by explanations
    data_as_of: datetime    # newest input actually used
    version: str            # e.g. "temporal-1.0"
```

| Role | Method (CPU) | Patterns / evidence |
|------|--------------|---------------------|
| **R1 Temporal / NRW anomaly** | Per-DMA robust baseline (median + MAD, 28d) for night flow and apparent loss. **CUSUM** on night flow for drift onset. **IsolationForest** on `[nf_z, loss_z, cons_z, inflow_z]`. Rule classifier for artifact vs loss. | `night_flow_uplift` (+x% vs 28d), `apparent_loss_widening`, `billing_artifact` (loss < 0 & consumption up & inflow flat, or flag), `demand_surge` (consumption up & inflow up & night flow flat), `multi_cause` |
| **R2 Hydraulic stress** | Pressure events (severity, kPa, duration, open?) + WO age + SLA hours + **feed freshness** (`as_of − last_live_at`). Documented hand-set weights. | `pressure_stress`. Stale/offline → `status: degraded`, confidence × 0.4. |
| **R3 Citizen reports** | Normalize (NFC, Banglish lexicon) → **TF-IDF char n-grams (2–4)** → cosine sim + 30-min window → dedup clusters (explicit `duplicate_of` first). Landmark → DMA. Intent keywords. Score is **saturating** in unique clusters + channel diversity + recency. | `report_cluster`; evidence `raw=10, unique=2, channels=3, window=18m, unmapped=0` |
| **R4 Impact scorer** | Weighted multi-criteria: est. loss kL/d (from R1), population, critical sites in the DMA / within 400 m (haversine), WO SLA hours left. Weights documented; contribution per criterion returned. | `impact_score`; evidence `clinic 0.2 km`, `pop 42k`, `est_loss 42–55 kL/d` |

**Explanations** are templates (EN + BN) filled only from `evidence` fields. No LLM in v1.

**Role toggles:** `POST /api/v1/admin/fail/role:<name>` → that role returns `unavailable` ("one role down" demo). `POST /api/v1/admin/fail/intel` → all roles bypassed → fallback ranker ("model service unavailable" demo). `POST /api/v1/admin/restore` clears them.

---

## 6. Fusion policy (`app/fusion/policy.py`, `policy-1.0`)

### 6.1 Score
```
priority = Σ w_r · score_r · conf_r       over available roles
           w = {temporal: .35, hydraulic: .20, reports: .15, impact: .30}
           (renormalized over available roles)
```

### 6.2 Rules (applied in order; fired rules are recorded in `fusion_trace`)
| # | Condition | Action |
|---|-----------|--------|
| F1 | `billing_artifact` and no night-flow uplift | pattern = artifact; priority × 0.1; **unranked**; next step "Meter audit / DMA review" |
| F2 | `demand_surge`, no night-flow uplift | pattern = demand surge; priority × 0.3 |
| F3 | reports high **and** temporal + hydraulic flat | `report_driven`; **verification-first**; confidence ≤ 0.5; `review_required` |
| F4 | temporal + reports + hydraulic agree | confidence +0.15 (cap 0.9) |
| F5 | DMA feed stale / offline | confidence cap 0.5 / 0.35; `rank_frozen_at = last_live_at`; caveat with timestamps; `review_required` |
| F6 | a role unavailable | renormalize; confidence × 0.8; caveat "R2 hydraulic unavailable" |
| F7 | `multi_cause` (surge + uplift) | keep the loss priority; narrative lists both causes |
| F8 | final confidence < 0.6 | `review_required = true`; next step is "verify", never "dispatch" |
| F9 | global | **no `auto_dispatch` field exists**; assignments are suggestions only |

### 6.3 Output (per DMA)
```json
{
  "dma_id": "DMA-GUL-014", "rank": 2, "priority": 0.71,
  "pattern": ["night_flow_uplift", "report_cluster"],
  "confidence": 0.48, "confidence_label": "medium", "review_required": true,
  "factors": {"temporal": 0.26, "hydraulic": 0.12, "reports": 0.10, "impact": 0.23},
  "evidence": {"nf_uplift_pct": 18, "reports_unique": 2, "wo": "WO-8831", "wo_age_d": 13,
               "critical_sites": ["SITE-001", "SITE-002"]},
  "next_step": "Acoustic crew: verify before excavation",
  "caveats": ["Pressure feed stale since 14:32Z, rank frozen"],
  "disagreements": ["Reports rising while pressure is stale"],
  "alternatives": ["DMA review", "Wait for live pressure"],
  "suggested_crew": "CREW-N1",
  "fusion_trace": ["F5", "F8"],
  "policy_version": "policy-1.0",
  "model_versions": {"temporal": "1.0", "hydraulic": "1.0", "reports": "1.0", "impact": "1.0"}
}
```

### 6.4 Crew allocator
- Greedy over the ranked list. Map the next step to a crew type: verify/acoustic → `acoustic_survey`, pressure → `pressure_survey`, meter → `meter_audit`, repair → `excavation_repair`.
- Only crews with `status=available` whose shift covers `as_of`, and never more than `max_jobs_per_shift`.
- Overflow → `waiting: no crew available`. Shown as a suggestion; a human clicks Assign.

### 6.5 Fallback ranker (`app/fusion/fallback.py`)
- Rule score = night flow % over the 7-day median + open WO age + critical-site flag.
- All items `review_required=true`, `mode="fallback"`, `policy_version="fallback-1.0"`.

---

## 7. Cases and audit

```
new → assigned → acknowledged → in_progress → resolved → closed
          │            │              │
          └────────────┴──────────────┴──→ escalated → assigned
```
- A case is created per DMA when it enters the top N, or manually. It links to `work_order` where one exists.
- `owner` (role) and `assignee` (crew) are separate, so the UI shows "sent to / owned by / next step / status".
- Every transition writes `case_audit(id, case_id, ts, actor, actor_role, from_state, to_state, note, snapshot_version)` and logs `case.transition`.
- Export: `GET /api/v1/cases/{id}/audit.csv`.

---

## 8. Data model (SQLite)

| Table | Key columns |
|-------|-------------|
| `dma` | dma_id PK, name, zone, centroid_lat/lon, population, pipe_km, geom_json (nullable) |
| `dma_metric` | dma_id, ts, consumption, night_flow, inflow, flags (JSON), **source**, ingest_id · UNIQUE(dma_id, ts, source) |
| `dma_status` | dma_id, ts, flags (JSON), source |
| `sensor_feed` | sensor_id PK, dma_id, feed_status, last_live_at |
| `pressure_event` | event_id PK, dma_id, ts_start, ts_end, severity, kpa, sensor_id, feed_status |
| `citizen_report` | report_id PK, ts, channel, text, language_raw, language_detected, landmark, dma_id, dma_source, lat, lon, duplicate_of, cluster_id, needs_review |
| `work_order` | wo_id PK, dma_id, opened_at, type, status, priority_hint, sla_hours, assignee_role, closed_at, resolution_code, notes |
| `critical_site`, `crew`, `landmark` | per CSV |
| `ingest_run` | id, file, entity, started_at, accepted, rejected, warnings |
| `ingest_reject` | ingest_id, row_no, field, reason, raw (PII-redacted) |
| `metrics_eval` | dma_id, ts, ground_truth_tag (**validation only**) |
| `queue_snapshot` | version PK, as_of, mode, policy_version, payload (JSON) |
| `case`, `case_audit` | §7 |
| `fusion_event` | snapshot_version, dma_id, rules_fired (JSON), inputs (JSON) |

- Schema: `app/db/schema.sql`, applied on start.
- `PRAGMA journal_mode=WAL; foreign_keys=ON; busy_timeout=3000`.

---

## 9. API (v1)

| Method | Path | Notes |
|--------|------|-------|
| GET | `/health` | Liveness + readiness: DB ok, seeded, each role status, mode, versions |
| GET | `/metrics` | Prometheus |
| GET | `/api/v1/queue` | Latest snapshot (**load-test target**) |
| GET | `/api/v1/dma/{id}` | Detail + 28d series for sparklines + role outputs |
| GET | `/api/v1/map` | GeoJSON (2 polygons + approx centroid points) with rank band + degraded flag |
| POST | `/api/v1/ingest/upload` | Multipart → `{entity, accepted, rejected, warnings, rejects[]}` |
| GET | `/api/v1/ingest/runs`, `/runs/{id}/rejects` | Ingest log |
| POST | `/api/v1/scenarios/{id}/replay` | A–E |
| POST | `/api/v1/clock` | Set `as_of` |
| GET/POST | `/api/v1/cases`, `/cases/{id}/transition` | Body `{to, actor, note}` |
| GET | `/api/v1/cases/{id}/audit`, `/audit.csv` | |
| GET | `/api/v1/system` | Feeds, roles, mode, versions, crew capacity |
| POST | `/api/v1/admin/fail/{target}`, `/admin/restore`, `/admin/reset` | Require `X-Admin-Token` = `ADMIN_TOKEN` env |

- Every response carries the `X-Policy-Version` and `X-Snapshot-Version` headers.
- Static UI: `/` (Command), `/ingest.html`, `/ops.html`.

---

## 10. Resilience matrix

| Failure | Demo trigger | Behavior | Visible in UI |
|---------|--------------|----------|---------------|
| Model / intelligence unavailable | `POST /admin/fail/intel` | Fallback ranker, all `review_required` | Banner "Fallback ranking · manual review" |
| One role down | `POST /admin/fail/role:hydraulic` | Fuse the rest, confidence × 0.8 | Status strip `Roles 3/4`, caveat on cards |
| Invalid ingest | Upload `invalid_ingest.csv` | 6 rejects logged | Ingest reject table |
| Stale feed | Replay C | Per-DMA cap + rank freeze | Hatch badges, caveat, strip `Pressure · degraded (2)` |
| Low confidence | Any item < 0.6 | `review_required`, verify-only next step | Review chip |
| DB issue *(stretch)* | `POST /admin/fail/db_readonly` | Serve the in-memory snapshot; writes → 503 "read-only, retry" | Banner "Read-only · snapshot HH:MM" |

The tie-break rule may ask for "B and C together on the same baseline": run `make reset` → `make replay-b` → `make replay-c`.

---

## 11. Observability

- **Logs:** JSON lines to stdout with `ts, level, event, request_id, dma_id, snapshot_version`.
  - Events: `seed.completed`, `ingest.completed`, `ingest.row_rejected`, `recompute.started/finished`, `role.failed`, `fusion.rule_fired`, `fallback.activated`, `case.transition`, `admin.toggle`.
  - **PII redaction:** a logging filter masks phone numbers and emails in report text → `[redacted]`. Raw report text is never logged at INFO.
- **Metrics (`prometheus-client`):**
  - `http_request_duration_seconds{path,method,status}`
  - `ingest_rows_total{entity,result,reason}`
  - `recompute_duration_seconds`
  - `role_status{role}`
  - `fusion_rules_fired_total{rule}`
  - `queue_mode{mode}`
  - `case_transitions_total{to}`
  - `feed_staleness_seconds{dma}`
- **Optional** (`make observe`): Prometheus scrapes `app:8000/metrics`. Grafana has one provisioned dashboard (latency, ingest accepted/rejected, roles up, fusion rules, feed staleness).
- The UI **Ops page** shows `/health` + `/system` + the latest load-test summary even without Grafana.

---

## 12. Load test (`loadtest/run.py`)

- httpx `AsyncClient`, levels **10 / 20 / 50** concurrent clients × 30s each on `GET /api/v1/queue`, plus 10% `GET /api/v1/dma/{id}`.
- Reports p50 / p95 / p99, RPS and error % per level. Writes `loadtest/results/results.json` and `docs/LOADTEST.md` (method, machine, table).
- Targets: p95 < 300 ms, errors < 1%.
- Bonus: rerun with `admin/fail/intel` active to show the fallback holds under load.

---

## 13. Docker setup

### 13.1 Files

**`Dockerfile`**
```dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv
RUN useradd --create-home --uid 1000 app \
 && mkdir -p /var/lib/neurahack && chown app:app /var/lib/neurahack

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app/ ./app/
COPY web/ ./web/
COPY loadtest/ ./loadtest/

USER app
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
```

**`docker-compose.yml`**
```yaml
name: neurahack

services:
  app:
    build: .
    image: neurahack-app:v1
    env_file: .env
    environment:
      DATA_PACK_DIR: /data_pack
      DB_PATH: /var/lib/neurahack/neurahack.db
    ports:
      - "${APP_PORT:-8000}:8000"
    volumes:
      - ./Data_Pack/Data_Pack:/data_pack:ro
      - app_data:/var/lib/neurahack
    restart: unless-stopped

  prometheus:                      # optional: docker compose --profile observe up -d
    profiles: ["observe"]
    image: prom/prometheus:v2.53.0
    volumes:
      - ./ops/prometheus.yml:/etc/prometheus/prometheus.yml:ro
    ports: ["9090:9090"]
    depends_on:
      app: { condition: service_healthy }

  grafana:
    profiles: ["observe"]
    image: grafana/grafana:11.1.0
    environment:
      GF_SECURITY_ADMIN_PASSWORD: ${GRAFANA_ADMIN_PASSWORD}
      GF_AUTH_ANONYMOUS_ENABLED: "true"
      GF_AUTH_ANONYMOUS_ORG_ROLE: Viewer
    volumes:
      - ./ops/grafana/provisioning:/etc/grafana/provisioning:ro
    ports: ["3000:3000"]
    depends_on: [prometheus]

  loadtest:                        # docker compose --profile test run --rm loadtest
    profiles: ["test"]
    image: neurahack-app:v1
    command: ["python", "-m", "loadtest.run", "--base", "http://app:8000",
              "--levels", "10,20,50", "--duration", "30", "--out", "/out/results.json"]
    volumes:
      - ./loadtest/results:/out
    depends_on:
      app: { condition: service_healthy }

volumes:
  app_data:
```

**`.env.example`** (copy to `.env`; `.env` is git-ignored)
```dotenv
APP_PORT=8000
AS_OF=2025-12-01T18:00:00Z
SEED_ON_START=true
LOG_LEVEL=INFO
ADMIN_TOKEN=change-me
GRAFANA_ADMIN_PASSWORD=change-me
```

**`.dockerignore`**
```
.git
.env
**/__pycache__
**/.pytest_cache
Data_Pack
loadtest/results
*.pdf
```

**`requirements.txt`** (pinned)
```
fastapi==0.115.*
uvicorn[standard]==0.30.*
pydantic==2.*
jsonschema==4.23.*
numpy==2.1.*
pandas==2.2.*
scikit-learn==1.5.*
prometheus-client==0.20.*
python-multipart==0.0.*
httpx==0.27.*
pytest==8.*
```

`.gitignore` additions: `.env`, `loadtest/results/`, `*.db`.

### 13.2 Runbook (Makefile)

| Command | Does |
|---------|------|
| `make up` | `cp -n .env.example .env; docker compose up -d --build` |
| `make health` | `curl -s localhost:8000/health` |
| `make logs` | `docker compose logs -f app` |
| `make reset` | `docker compose exec app python -m app.cli reset` (clean seeded baseline) |
| `make replay-b` / `make replay-c` (… a, d, e) | `docker compose exec app python -m app.cli replay <x>` |
| `make invalid` | `docker compose exec app python -m app.cli ingest /data_pack/samples/invalid_ingest.csv` |
| `make test` | `docker compose exec app pytest -q` |
| `make loadtest` | `docker compose --profile test run --rm loadtest` |
| `make observe` | `docker compose --profile observe up -d` → Grafana :3000, Prometheus :9090 |
| `make down` / `make clean` | Stop / stop and delete the volume |

### 13.3 Startup sequence
1. Apply `schema.sql`.
2. If the DB is empty and `SEED_ON_START=true`: seed `samples/` + generated baseline → `seed.completed`.
3. First recompute → snapshot v1.
4. `/health` returns `status: ready`.

### 13.4 Clean-machine and offline readiness
- The only prerequisite is **Docker** (with Compose v2).
- The image build needs internet once (base image + pip). Build before the event and keep a backup with `docker save neurahack-app:v1 > neurahack-app.tar`.
- At runtime the app needs **no internet**: Alpine.js, MapLibre and the fonts (Inter, JetBrains Mono, Noto Sans Bengali) are vendored, and the map uses no basemap tiles.

---

## 14. Repo layout

```
neurahack/
├─ Dockerfile  docker-compose.yml  .dockerignore  .env.example  Makefile  requirements.txt
├─ README.md  CONTEXT.md  DESIGN.md  ARCHITECTURE.md
├─ Data_Pack/Data_Pack/...            (given; mounted read-only)
├─ app/
│  ├─ main.py  config.py  clock.py  logging.py  metrics.py  cli.py
│  ├─ db/{schema.sql, conn.py}
│  ├─ ingest/{detect.py, normalize.py, validate.py, loaders.py, scenarios.py}
│  ├─ gen/baseline.py
│  ├─ nlp/{normalize.py, banglish.py, gazetteer.py}
│  ├─ roles/{base.py, temporal.py, hydraulic.py, reports.py, impact.py}
│  ├─ fusion/{policy.py, ranker.py, crews.py, fallback.py, explain.py}
│  ├─ cases/{service.py, states.py}
│  └─ routes/{queue.py, dma.py, ingest.py, scenarios.py, cases.py, system.py, admin.py}
├─ web/
│  ├─ index.html  ingest.html  ops.html
│  ├─ css/{tokens.css, app.css}
│  ├─ js/{api.js, command.js, ingest.js, ops.js, map.js}
│  └─ vendor/{alpine.min.js, maplibre-gl.js, maplibre-gl.css, fonts/}
├─ tests/{test_ingest.py, test_scenarios.py, test_fusion.py}
├─ eval/{eval_ground_truth.py, eval_holdout.py}
├─ loadtest/{run.py, results/}
├─ ops/{prometheus.yml, grafana/provisioning/...}
└─ docs/{DATA_NOTE.md, RESPONSIBLE_DESIGN.md, LOADTEST.md, DEMO_SCRIPT.md, architecture.png}
```

---

## 15. Validation approach (deliverable #4)

- **Unit tests:** normalizers; all 6 invalid rows rejected with the expected reason; Scenario B dedup (10 raw → expected clusters); artifact classifier on DHN-003 2025-11-30 and Scenario A.
- **Scenario assertions (`tests/test_scenarios.py`)**, each starting from `reset`:
  - B → DHN-003 `review_required`, confidence ≤ 0.5, ranked below GUL-014 and MDP-007
  - C → GUL-014 / MDP-007 confidence capped, `rank_frozen_at` set, original metric ts unchanged
  - B then C on the same baseline → both properties hold
  - E → WO-8831 closed in audit with the owner preserved; GUL-014 rank drops
- **Offline eval (`eval/`):**
  - role patterns vs `ground_truth_tag` (precision/recall per tag)
  - holdout: BRD-005 flagged, UTT-011 not
- **CI (stretch):** GitHub Actions running `docker compose build` + `pytest`.

---

## 16. Build order (7-hour final, 4 people)

| Hour | A: Ingest + data | B: Intelligence | C: Fusion + API + cases | D: Web + DevOps |
|------|------------------|-----------------|-------------------------|-----------------|
| 0–1 | schema.sql, loaders, seed | role contract + R1 skeleton | FastAPI skeleton, clock, snapshot, `/health` | Dockerfile + compose + Makefile, web shell + tokens, vendored libs |
| 1–3 | normalize / validate / rejects, baseline generator | R1 + R3 (dedup, gazetteer) | fusion F1–F9, ranker, crew allocator | Command page (queue + case card) |
| 3–5 | scenario replays A–E, CLI, reset | R2 + R4, role toggles | cases + audit, fallback, admin endpoints | Ingest page, map, Ops page |
| 5–6 | DATA_NOTE, ingest tests | eval on ground truth + holdout | scenario tests, `/system`, metrics | load test + LOADTEST.md, optional Grafana |
| 6–7 | **All:** clean-machine `docker compose up` · rehearse B, C, B+C · architecture.png · README · RESPONSIBLE_DESIGN · DEMO_SCRIPT |

**Cut line if behind:** Grafana profile, DB read-only toggle, map (keep queue), Scenario D polish, IsolationForest (keep CUSUM + MAD).
**Never cut:** fusion F3 / F5 / F8, invalid-ingest rejects, B and C replays + reset, case audit, load-test numbers, one-command deploy.
