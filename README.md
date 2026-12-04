# NeuraHack 2026 · Water Loss & Leak Prioritization Command Platform

A decision-support tool for a water utility control room. It fuses DMA meter data, pressure
events, citizen reports (English, Bangla, Banglish) and asset context into a **ranked queue
of suspected-loss areas**. Every item shows its evidence, its confidence and what a person
should check next. A person always decides. The platform never sends a crew, never touches a
valve or a bill, and never labels anyone as doing something wrong.

- **4 intelligence roles:** R1 temporal (night flow, CUSUM, loss trend), R2 hydraulic (pressure
  vs demand), R3 citizen reports (NLP, dedup, clusters), R4 impact (population, critical sites).
- **Fusion policy F1–F9:** caps confidence on stale, missing or conflicting data, flags review,
  and records every rule it fires.
- **Operator UI:** Command (queue, map, read-only asset graph, 24 h crew scheduling sketch, case card with synthetic rainfall context and role actions), Ingest (upload, scenario replay, rejects), Ops (health, failure drills, load test).
- **Resilience:** per-DMA degraded mode, role toggles, a fallback ranker, a read-only drill, and
  a one-command deploy.

All data is synthetic. See [docs/DATA_NOTE.md](docs/DATA_NOTE.md).

---

## Deliverables (brief → artifact)

| # | Deliverable | Where |
|---|-------------|-------|
| 1 | Working end-to-end application | this repo · `make up` → <http://localhost:8000> |
| 2 | Setup and deployment instructions | this README |
| 3 | Architecture diagram | [docs/architecture.png](docs/architecture.png) (source [docs/architecture.svg](docs/architecture.svg); mermaid in [ARCHITECTURE.md §2](ARCHITECTURE.md#2-system-diagram)) |
| 4 | Evidence for ≥ 3 roles + validation | [eval/RESULTS.md](eval/RESULTS.md) · [docs/test-rounds/](docs/test-rounds/) |
| 5 | Operator UI | `/` Command · `/ingest.html` · `/ops.html` |
| 6 | Data note + responsible-design note | [docs/DATA_NOTE.md](docs/DATA_NOTE.md) · [docs/RESPONSIBLE_DESIGN.md](docs/RESPONSIBLE_DESIGN.md) |
| 7 | Observability evidence | [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md) |
| 8 | Resilience demonstration | [docs/OBSERVABILITY.md § Resilience](docs/OBSERVABILITY.md#resilience) · Ops page · [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) |
| 9 | Load-test method and results | [docs/LOADTEST.md](docs/LOADTEST.md) · [loadtest/results/results.json](loadtest/results/results.json) |
| 10 | Live demonstration | [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) |

Design and build docs: [CONTEXT.md](CONTEXT.md) (brief digest, rubric, scope) ·
[ARCHITECTURE.md](ARCHITECTURE.md) (stack, data flow, fusion rules, API) ·
[DESIGN.md](DESIGN.md) (UI) · [PLAN.md](PLAN.md) / [TASKS.md](TASKS.md) (who built what).

---

## Prerequisites

- **Docker** with Compose v2 (Docker Desktop on Windows/macOS, or Docker Engine on Linux).
- ~1 GB disk for the image. No internet is needed at runtime: every UI library and font is
  vendored, and the map uses no tile server: its streets and water come from a committed
  OpenStreetMap extract (`web/vendor/dhaka-basemap.geojson`, © OpenStreetMap contributors, ODbL).
- `make` is optional. On Windows, use WSL2 for `make`, or the raw commands below.
- Python 3.12 only if you want to run the app or tests outside Docker.

## Run it (one command)

```bash
make up          # creates .env with a random ADMIN_TOKEN on first run, then builds and starts
make health      # → {"status":"ready", "seeded":true, ...}
```

Open <http://localhost:8000>. The container seeds the sample data from `Data_Pack/` on first
start (`SEED_ON_START=true`). `Data_Pack/` is mounted read-only and is never modified.

### Raw commands (no make, e.g. Windows PowerShell)

```powershell
Copy-Item .env.example .env        # then set ADMIN_TOKEN in .env to a long random value
docker compose up -d --build
curl.exe -s http://localhost:8000/health
```

`ADMIN_TOKEN` guards the failure drills and reset. If it is unset, admin endpoints answer 503
("admin disabled"). If it is still `change-me`, the app logs a warning.

### Health check

`GET /health` returns **503** until the first snapshot exists, then **200** with the DB state,
seed status, `as_of`, each role's status, the queue mode, versions and the admin-token state.
Compose waits on it (`service_healthy`).

### Deploy on Render (one-click Blueprint)

A Render Blueprint is included in [render.yaml](render.yaml) (Python 3.12, single `uvicorn` worker,
`/health` check, `/tmp/neurahack.db` auto-seeded on startup, and an auto-generated `ADMIN_TOKEN`):

1. Open <https://dashboard.render.com> → **New +** → **Blueprint** and connect this repository (`main`).
2. Click **Apply**. Once **Live**, verify `https://<your-service>.onrender.com/health` returns `"status": "ready"`.
3. For Ops resilience drills (`/ops.html`), copy the generated `ADMIN_TOKEN` from Render's **Environment** tab.

---

## Using it

| Action | make | raw |
|--------|------|-----|
| Replay scenario A…E | `make replay-b` | `docker compose exec app python -m app.cli replay b` |
| Upload the invalid sample (6 rejects) | `make invalid` | `docker compose exec app python -m app.cli ingest /data_pack/samples/invalid_ingest.csv` |
| Read or move the simulated clock | `make clock T=2025-12-03T00:00:00Z` | `docker compose exec app python -m app.cli clock 2025-12-03T00:00:00Z` |
| Reset to the seeded baseline | `make reset` | `docker compose exec app python -m app.cli reset` |
| Follow the JSON logs | `make logs` | `docker compose logs -f app` |
| Stop | `make down` | `docker compose down` |

The same replays, uploads and drills are on the **Ingest** and **Ops** pages. The CLI is an
HTTP client of the running app, so the UI updates at once.

- **Scenarios:** A billing spike · B report flood (Dhanmondi) · C stale pressure feed ·
  D combined stress · E work-order closure. Replays are additive and idempotent, and they move
  the clock forward only. What each one should look like: [DESIGN.md §6](DESIGN.md#6-scenario--what-the-ui-must-show).
- **Acting as:** the status strip switches between Coordinator, Crew lead and NRW analyst. Case
  buttons follow the role permissions in [ARCHITECTURE.md §8.1](ARCHITECTURE.md).
- **Time:** domain time is the simulated `as_of` (default `2025-12-01T18:00:00Z`), shown in UTC
  and Bangladesh time (UTC+6).
- **Optional context panels (v1.1, additive & calibration-safe):** Command includes center-panel tabs for the **Asset graph** (read-only synthetic upstream topology merged with live DMAs, sensors and critical sites — no valve control) and the **Crew schedule** (24 h multi-shift suggestion sketch — a human always assigns), plus a **Rainfall** context row on each case card (`source="synthetic_context"`, correlated with waterlogging reports like `RPT-B-0006`). Endpoints: `/api/v1/rainfall`, `/api/v1/schedule`, `/api/v1/assets/graph`.

## Tests

```bash
make test                 # pytest inside the container
make test K="api or cases"
```

Locally: `pip install -r requirements.txt && pytest -q`. The suite covers invalid-ingest
rejects, the newest-observation model, idempotent and order-independent replays (B→C and C→B),
fusion calibration for scenarios A–E, case permissions and audit, admin token rules, headers
and the UI wiring.

## Load test

```bash
make up && make loadtest   # 10/20/50 workers × 30 s, 90 % /queue · 10 % /dma, plus a fallback rerun
```

The results go to `loadtest/results/results.json` and the table in
[docs/LOADTEST.md](docs/LOADTEST.md). The Ops page shows the same table.

## Optional: Prometheus + Grafana

```bash
make observe     # Prometheus :9090, Grafana :3000 (admin password from .env)
```

The Ops page shows health and metrics without them; `/metrics` is always on.

---

## Limitations

- One process with an in-memory snapshot and SQLite: sized for a control-room demo, not a city
  fleet. Multi-instance deployment would need a shared store.
- Roles are statistical and rule-based (numpy, pandas, scikit-learn). There is no trained
  model and no LLM. Thresholds are calibrated on the synthetic pack ([eval/RESULTS.md](eval/RESULTS.md)).
- Only 2 of 8 DMAs have polygons. The other 6 are shown as approximate circles.
- Bangla and Banglish handling uses keyword lists and a gazetteer, not a language model.
- There is no login. "Acting as" is a demo role switch, not authentication. The admin token
  protects only the drills.

## Out of scope (v1)

Light mode, mobile layout, basemap tiles, LLMs, Kubernetes, extra services, real customer data,
automated crew dispatch, valve control, billing changes, and any verdict about illegal use.
