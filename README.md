# NeuraHack 2026 · Water Loss & Leak Prioritization Command Platform

A CPU-only, offline-capable decision-support platform for a city water utility control room. It ingests multi-source utility signals (DMA meter time-series, pressure events, work orders, and Bangla/English/Banglish citizen reports), runs **4 distinct intelligence roles** through a **conflict-resolving fusion policy (`F1–F10`)**, and produces a **ranked investigation queue** with confidence bounds, human-owned case workflows, audit trails, and live resilience drills.

> **Safety first:** All data is synthetic ([docs/DATA_NOTE.md](docs/DATA_NOTE.md)). The platform **never** dispatches crews automatically, **never** controls physical valves, **never** modifies billing/service, and **never** issues punitive verdicts. A human operator always decides.

---

## Key Capabilities

- **4 Distinct Intelligence Roles (`app/roles/`):**
  - **R1 Temporal / NRW (`temporal-1.0`):** per-DMA 28-day robust Median + MAD baseline, CUSUM drift onset, and scikit-learn `IsolationForest` outlier detection; separates physical loss from billing artifacts, demand surges, and multi-cause stress.
  - **R2 Hydraulic (`hydraulic-1.0`):** exponential time-decay on pressure drops, pressure-vs-demand discounting (`×0.7`), open work-order age + SLA `< 48h` urgency, and status-driven sensor feed reliability.
  - **R3 Citizen Report NLP (`reports-1.0`):** Unicode/Bangla normalization, Banglish language re-detection, landmark gazetteer with ambiguity review flags, and TF-IDF char n-gram (`2–4`) cosine deduplication + Union-Find (`10 → 6` unique in Scenario B).
  - **R4 Impact (`impact-1.0`):** excess lost volume (50%), Haversine `≤ 400 m` proximity to hospitals/clinics/schools (30%), and population (20%). Scales priority without inflating confidence.
- **Fusion Policy (`F1–F10`) & Fallback (`app/fusion/`):** resolves inter-role conflicts, separates signal strength (priority) from input reliability (confidence), enforces per-DMA degraded mode (`evidence_frozen_at` + confidence caps + `review_required`), suggests shift/capacity-constrained crews (`CREW-N1 2/2`), generates evidence-bound **EN / বাংলা / Banglish** alerts, and drops safely to a rule-based fallback ranker (`fallback-1.0`) if intelligence fails.
- **Operator Web App (`web/`):** dark-mode, zero-CDN, offline UI with 3 pages:
  - **Command (`/`):** ranked queue with 4-role factor bars, offline Dhaka OpenStreetMap vector map, center tabs for **Asset graph** (read-only synthetic topology, no valve control) and **Crew schedule** (24 h multi-shift suggestion sketch), Priority Case card with **Rainfall** context, EN/বাংলা/Banglish toggle, role-gated case actions (`Acting as` Coordinator / Crew lead / NRW analyst), and audit CSV export.
  - **Ingest (`/ingest.html`):** drag-and-drop CSV/JSON schema validation, coded reject table (`invalid_ingest.csv` → 6 rejects), and one-click idempotent scenario replays (`A–E`).
  - **Ops (`/ops.html`):** live health/feed/role cards, token-protected failure toggles (`fail/role:*`, `fail/intel`, `fail/db_readonly`, `restore`, `reset`), and load-test results panel.

---

## Deliverables (Brief §13 → Repository Artifacts)

| # | Deliverable | Artifact / Location |
|---|---|---|
| 1 | Working end-to-end application | This repo · `make up` → <http://localhost:8000> |
| 2 | Setup and deployment instructions | This [README.md](README.md) + [render.yaml](render.yaml) |
| 3 | Architecture diagram | [docs/architecture.png](docs/architecture.png) (source [docs/architecture.svg](docs/architecture.svg); Mermaid in [ARCHITECTURE.md §2](ARCHITECTURE.md#2-system-diagram)) |
| 4 | Evidence for ≥ 3 roles + validation | [eval/RESULTS.md](eval/RESULTS.md) · [docs/test-rounds/](docs/test-rounds/) |
| 5 | Operator UI | `/` Command · `/ingest.html` · `/ops.html` |
| 6 | Data note + responsible-design note | [docs/DATA_NOTE.md](docs/DATA_NOTE.md) · [docs/RESPONSIBLE_DESIGN.md](docs/RESPONSIBLE_DESIGN.md) |
| 7 | Observability evidence | [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md) |
| 8 | Resilience demonstration | [docs/OBSERVABILITY.md § Resilience](docs/OBSERVABILITY.md#resilience) · `/ops.html` · [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) |
| 9 | Load-test method and results | [docs/LOADTEST.md](docs/LOADTEST.md) · [loadtest/results/results.json](loadtest/results/results.json) |
| 10 | Live demonstration script | [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) |

Core engineering docs: [CONTEXT.md](CONTEXT.md) · [ARCHITECTURE.md](ARCHITECTURE.md) · [DESIGN.md](DESIGN.md) · [PLAN.md](PLAN.md) · [TASKS.md](TASKS.md).

---

## Prerequisites

- **Docker with Compose v2** (Docker Desktop on Windows/macOS, or Docker Engine + Compose plugin on Linux).
- ~1 GB free disk space for the container image.
- **No internet required at runtime:** Alpine.js, MapLibre GL, Inter, JetBrains Mono, Noto Sans Bengali, and the Dhaka OpenStreetMap vector extract (`web/vendor/dhaka-basemap.geojson`, © OpenStreetMap contributors, ODbL) are all vendored in `web/vendor/`.
- `make` is optional (use WSL2/Linux/macOS for `make`, or the PowerShell commands below on Windows).
- **Python 3.12** is only required if running the app or tests outside Docker.

---

## How to Run Locally

### Option A — Docker Compose with `make` (Linux / macOS / WSL2 — Recommended)

```bash
git clone https://github.com/raahimanowar/neurahack.git
cd neurahack
make up          # creates .env with random tokens on first run, builds image, starts app
make health      # -> {"status":"ready","db":"ok","seeded":true,...}
```

Open **http://localhost:8000**.

### Option B — Docker Compose on Windows PowerShell (No `make` Required)

```powershell
git clone https://github.com/raahimanowar/neurahack.git
cd neurahack

# 1. Create .env with a secure random ADMIN_TOKEN (first time only)
Copy-Item .env.example .env
$tok = python -c "import secrets; print(secrets.token_hex(16))"
(Get-Content .env) -replace '^ADMIN_TOKEN=.*', "ADMIN_TOKEN=$tok" `
                   -replace '^GRAFANA_ADMIN_PASSWORD=.*', "GRAFANA_ADMIN_PASSWORD=$tok" |
  Set-Content .env

# 2. Build and start the container
docker compose up -d --build

# 3. Wait ~5–10s, then confirm health
curl.exe -s http://localhost:8000/health
```

Open **http://localhost:8000**.

### Option C — Local Python 3.12 (Without Docker)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

$env:DB_PATH = ".\neurahack.db"
$env:DATA_PACK_DIR = ".\Data_Pack\Data_Pack"
$env:SEED_ON_START = "true"
$env:AS_OF = "2025-12-01T18:00:00Z"
$env:ADMIN_TOKEN = (python -c "import secrets; print(secrets.token_hex(16))")

uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

> **Important:** Always run with **`--workers 1`**. The in-memory snapshot and SQLite WAL writer are designed for a single worker process.

### How Data Loading & Health Checks Work

1. On first startup (`SEED_ON_START=true`), the app initializes SQLite (`app/db/schema.sql`), ingests all 9 baseline files from `Data_Pack/Data_Pack/samples/` (mounted read-only at `/data_pack:ro` in Docker — never modified), generates the labelled 28-day baseline (`224` rows, `source='generated'`), creates the 4 seed cases (`CASE-WO-8831`, `9012`, `9100`, `9155`), and computes the initial snapshot.
2. `GET /health` returns **`503`** until the first snapshot is published, then **`200`** with `status: "ready"`, DB state, `as_of`, per-role health, `mode`, policy/model versions, and `admin_token` state (`ok` / `insecure` / `disabled`).
3. Every API response includes `X-Policy-Version` and `X-Snapshot-Version` headers.
4. `ADMIN_TOKEN` protects `/api/v1/admin/*` drills and `reset`. If unset, admin endpoints return `503` ("admin disabled"); if left as `change-me`, startup logs a `WARN admin.insecure_token`.

---

## How to Deploy

### 1. Deploy on Render (One-Click Cloud Blueprint — Free Tier)

This repository includes a ready-to-use [render.yaml](render.yaml) Blueprint (Python `3.12.7`, single `uvicorn` worker, `/health` check, `/tmp/neurahack.db` auto-seeded on startup, and an auto-generated `ADMIN_TOKEN`):

1. Push your code to GitHub (`main` branch).
2. Open **https://dashboard.render.com** → click **New +** → **Blueprint**.
3. Connect your GitHub repository (`raahimanowar/neurahack`), confirm branch `main`, and click **Apply**.
4. Once Render shows **Live**, verify:
   - Health: `https://<your-service>.onrender.com/health` → `{"status":"ready","seeded":true,...}`
   - App UI: `https://<your-service>.onrender.com/`
5. For **Ops resilience drills** (`/ops.html`), copy the auto-generated `ADMIN_TOKEN` from **Render Dashboard → Service → Environment**.

> **Free-tier note:** Render free web services spin down after 15 minutes of inactivity and take ~30–50 seconds to wake (automatically re-seeding cleanly to the baseline). Open the URL ~1 minute before a live demo so it is warm.

### 2. Deploy on Any Linux VPS / Cloud VM (DigitalOcean, AWS EC2, Hetzner, Oracle)

CPU-only (1 vCPU, 1–2 GB RAM is plenty):

```bash
git clone https://github.com/raahimanowar/neurahack.git
cd neurahack
make env                                      # generates secure random tokens in .env
sed -i 's/^APP_BIND=.*/APP_BIND=0.0.0.0/' .env
make up                                       # builds & starts on port 8000
make health                                   # confirm {"status":"ready",...}
```

Optionally place Caddy or Nginx in front of port `8000` for HTTPS, and run `make observe` to bring up Prometheus (`:9090`) and Grafana (`:3000`).

### 3. Share Locally During a Hackathon Demo (LAN or Cloudflare Tunnel)

- **Same Wi-Fi / LAN:** set `APP_BIND=0.0.0.0` in `.env`, run `docker compose up -d`, and open `http://<your-machine-IP>:8000`.
- **Instant public HTTPS link (zero cloud setup):** with Docker running locally on `:8000`, run:
  ```powershell
  cloudflared tunnel --url http://127.0.0.1:8000
  ```
- **Offline venue backup:** export the built Docker image beforehand so you never depend on venue Wi-Fi:
  ```powershell
  docker save neurahack-app:v1 -o neurahack-app.tar
  # Restore on another machine: docker load -i neurahack-app.tar
  ```

---

## Using the Platform (CLI, Scenarios & UI)

The CLI (`app.cli`) is a thin HTTP client of the running server, so any CLI command updates the open browser UI immediately (polls every 3 seconds). Run it via `docker compose exec` so `ADMIN_TOKEN` is already loaded from `.env`:

| Action | `make` (Linux/macOS/WSL2) | Raw / Windows PowerShell |
|---|---|---|
| Check health | `make health` | `docker compose exec app python -m app.cli health` |
| Replay Scenario A…E | `make replay-b` | `docker compose exec app python -m app.cli replay b` |
| Upload invalid sample (6 rejects) | `make invalid` | `docker compose exec app python -m app.cli ingest /data_pack/samples/invalid_ingest.csv` |
| Read / advance simulated clock | `make clock T=2025-12-03T00:00:00Z` | `docker compose exec app python -m app.cli clock 2025-12-03T00:00:00Z` |
| Reset to seeded baseline | `make reset` | `docker compose exec app python -m app.cli reset` |
| Follow structured JSON logs | `make logs` | `docker compose logs -f app` |
| Stop container | `make down` | `docker compose down` |
| Stop & wipe DB volume | `make clean` | `docker compose down -v` |

> If running `python -m app.cli reset` directly on the Windows host (outside Docker), export `ADMIN_TOKEN` from `.env` into your PowerShell session first.

### Scenarios & Operator Workflow

- **Scenarios:** **A** billing spike (`JTR-002` unranked artifact) · **B** report flood (`DHN-003` 10→6 unique, conf ≤ 0.5, verification-first) · **C** stale/offline pressure (`GUL-014` stale `14:32Z`, `MDP-007` offline `10:05Z`, per-DMA degraded mode) · **D** combined heat + leak (`MDP-007` `multi_cause`) · **E** WO closure (`CASE-WO-8831` closed via `system:wo_sync`, owner kept, priority −85%). Replays are additive, idempotent, and order-independent (`B→C == C→B`).
- **Acting as role switcher:** top status strip switches between **Coordinator**, **Crew lead**, and **NRW analyst**; API enforces [ARCHITECTURE.md §8.1](ARCHITECTURE.md#81-state-machine) permissions (`403` wrong role, `409` invalid transition).
- **Optional context panels (v1.1, additive & calibration-safe):** Command includes center-panel tabs for **Asset graph** (`GET /api/v1/assets/graph`, read-only synthetic upstream topology merged with live DMAs/sensors/sites) and **Crew schedule** (`GET /api/v1/schedule`, 24 h multi-shift suggestion sketch), plus a **Rainfall** context row on each case card (`GET /api/v1/rainfall`, `source="synthetic_context"`, correlated with waterlogging reports like `RPT-B-0006`).

---

## Tests, Offline Evaluation & Load Test

### Automated Test Suite (449 Tests)

```bash
# Inside Docker (Linux/macOS/WSL2)
make test
make test K="scenarios or fusion"

# Inside Docker (Windows PowerShell)
docker compose exec app python -m pytest -q

# Locally (without Docker)
python -m pytest -q
```

Covers invalid-ingest coded rejects, newest-observation semantics, baseline exclusion, idempotent & order-independent `B→C / C→B` replays, §6.6 fusion calibration, RBAC & audit, resilience toggles, optional context endpoints, UI offline wiring, and safe wording.

### Offline Intelligence Evaluation

```powershell
docker compose exec app python -m eval.run_all
```

Re-measures §6.6 calibration, per-role evidence, Scenario B dedup sensitivity, ground-truth precision/recall (`metrics_eval` is strictly isolated from production roles/fusion), and holdout injection. Committed output: [eval/RESULTS.md](eval/RESULTS.md).

### Load Test (10 / 20 / 50 Concurrency × 30s)

```bash
make loadtest
# PowerShell:
docker compose --profile test run --rm loadtest
```

Benchmarks 90% `GET /api/v1/queue` + 10% `GET /api/v1/dma/{id}` in normal and fallback modes. Committed report: [docs/LOADTEST.md](docs/LOADTEST.md) & [loadtest/results/results.json](loadtest/results/results.json) (p95 `11.8 / 93.0 / 267.7 ms`, `0%` errors).

### Optional Observability Stack (Prometheus + Grafana)

```bash
make observe
# PowerShell:
docker compose --profile observe up -d
```

- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (password = `GRAFANA_ADMIN_PASSWORD` in `.env`; provisioned dashboard included)
- `/metrics` is always available on the main app even without this profile.

---

## Environment Variables (`.env.example`)

| Variable | Default | Purpose |
|---|---|---|
| `APP_BIND` | `127.0.0.1` | Host interface to bind (`0.0.0.0` for LAN/VPS) |
| `APP_PORT` | `8000` | Host port mapped to container `:8000` |
| `AS_OF` | `2025-12-01T18:00:00Z` | Initial simulated domain clock (UTC ISO-8601) |
| `SEED_ON_START` | `true` | Auto-seed sample data, 28d baseline, and seed cases on empty DB |
| `LOG_LEVEL` | `INFO` | Structured JSON log level |
| `ADMIN_TOKEN` | *(required)* | Secret header `X-Admin-Token` for `/api/v1/admin/*` and `reset` |
| `GRAFANA_ADMIN_PASSWORD` | *(for `observe`)* | Admin password when running optional Grafana profile |
| `DATA_PACK_DIR` | `/data_pack` | Path to read-only `Data_Pack/Data_Pack/` |
| `DB_PATH` | `/var/lib/neurahack/neurahack.db` | SQLite WAL file path (`/tmp/neurahack.db` on Render) |
| `STALE_AFTER_MIN` | *(unset)* | Optional age-based staleness hook (disabled for status-driven demo) |

---

## Limitations & Out of Scope

- **Single-process sizing:** One uvicorn worker with an in-memory snapshot and SQLite WAL — sized for a control-room prototype, not a multi-region distributed deployment.
- **CPU-only statistical/ML/NLP methods:** Uses numpy, pandas, and scikit-learn (`IsolationForest`, `TfidfVectorizer`) calibrated on the synthetic Data Pack ([eval/RESULTS.md](eval/RESULTS.md)) — no GPU, no external LLM calls.
- **Partial DMA polygons:** Only 2 of 8 DMAs (`GUL-014`, `MDP-007`) include GeoJSON polygons in the pack; the other 6 render as `approx` centroid circles.
- **Optional context is synthetic/advisory:** Rainfall context and upstream supply/valve nodes in the asset graph are clearly labelled synthetic context (`source="synthetic_context"` / `"synthetic_topology"`) and never alter calibrated fusion scores.
- **Demo role switching:** "Acting as" demonstrates separation of duties (server-enforced RBAC), not full user authentication. `ADMIN_TOKEN` guards admin drills.
- **Out of scope:** Light mode, mobile layout, online map tile servers, LLMs, Kubernetes, real customer PII, automated crew dispatch, physical valve actuation, automated billing changes, or punitive customer verdicts.
