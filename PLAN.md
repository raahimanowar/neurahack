# PLAN.md — two-person build plan

How the two of us (and our coding agents) build v1 in parallel without stepping on each other.
Task-level detail: [`TASKS.md`](TASKS.md). Requirements: [`CONTEXT.md`](CONTEXT.md). Design: [`ARCHITECTURE.md`](ARCHITECTURE.md), [`DESIGN.md`](DESIGN.md). Agent rules: [`AGENTS.md`](AGENTS.md).

---

## 1. Team and tracks

| Track | Owner (GitHub) | Agent name | Owns | Rubric weight it carries |
|-------|----------------|------------|------|--------------------------|
| **A · Data and Intelligence** | `j-ami-l` | Agent A | ingest, seed/reset, baseline, scenario replays, observation view, NLP, 4 roles, fusion + `config.py`, ranker + crews, fallback, explanations, recompute engine, data/fusion/scenario tests, eval + calibration, DATA_NOTE | Intelligence + fusion (25), Data ingest + scenarios (15) |
| **B · Platform and Experience** | `raahimanowar` | Agent B | repo/Docker/Makefile, app shell (main, clock, logging, metrics, state), cases + audit + WO sync, all API routes, CLI (HTTP client), web UI (3 pages + map), load test, observability, README / RESPONSIBLE_DESIGN / DEMO_SCRIPT / LOADTEST | Operator app + cases (20), Resilience (15), Deploy + observability (15), Docs (10) |

Both tracks share **resilience** (A builds fallback and F5/F6; B builds toggles, banners and the Ops page) and **the demo** (rehearsed together).

---

## 2. File ownership (agents edit only their own paths)

| Path | Owner | Notes |
|------|-------|-------|
| `app/contracts.py` | **shared (frozen at S0)** | Pydantic models both sides code against. Change only via the contract-change rule (§5). |
| `app/db/schema.sql`, `app/db/conn.py` | A | B reviews at S0. `case`, `case_audit` and `system_state` tables are written by A from B's spec in ARCHITECTURE.md §8–9. |
| `app/ingest/**`, `app/gen/**`, `app/obs/**`, `app/nlp/**`, `app/roles/**`, `app/fusion/**`, `app/engine.py` | A | |
| `app/main.py`, `app/config.py`, `app/clock.py`, `app/state.py`, `app/logging.py`, `app/metrics.py`, `app/cli.py` | B | |
| `app/cases/**`, `app/routes/**` | B | |
| `web/**`, `scripts/**`, `loadtest/**`, `ops/**` | B | |
| `Dockerfile`, `docker-compose.yml`, `Makefile`, `requirements.txt`, `.env.example`, `.gitignore`, `.gitattributes`, `.dockerignore` | B | A requests new dependencies via B. |
| `tests/test_ingest.py`, `test_observation.py`, `test_fusion.py`, `test_scenarios.py`, `tests/fixtures/data/**` | A | |
| `tests/test_cases.py`, `test_api.py`, `tests/fixtures/snapshot_*.json` | B | |
| `tests/conftest.py` | shared (S0) | temp DB + seeded app fixtures |
| `eval/**`, `docs/DATA_NOTE.md` | A | |
| `README.md`, `docs/RESPONSIBLE_DESIGN.md`, `docs/DEMO_SCRIPT.md`, `docs/LOADTEST.md`, `docs/architecture.png` | B | A contributes the fusion/roles paragraphs to RESPONSIBLE_DESIGN by PR. |
| `CONTEXT.md`, `ARCHITECTURE.md`, `DESIGN.md`, `AGENTS.md`, `PLAN.md` | shared | Change only with both owners agreeing. |
| `TASKS.md` | shared | Each agent edits **only its own task rows** (§6). |

---

## 3. Interfaces (the seams between A and B)

Frozen at **S0**. Both sides code against these signatures; B uses fixtures until A's real implementation lands.

### 3.1 A provides → B consumes
```python
# app/ingest/__init__.py
def ingest_file(path: Path, source: str, conn=None) -> IngestResult: ...
# app/ingest/scenarios.py
def replay(scenario_id: Literal["a","b","c","d","e"]) -> ReplayResult: ...   # idempotent, advances clock
# app/ingest/seed.py
def seed_if_empty() -> bool: ...          # samples + generated baseline + cases.seed_cases()
def reset() -> None: ...                  # drop, re-seed, clock.reset(), engine.recompute("reset")
# app/engine.py
def recompute(reason: str) -> QueueSnapshot: ...    # sync; threading.Lock inside; routes call it via run_in_threadpool
def current() -> QueueSnapshot | None: ...          # in-memory last-good snapshot (None until first recompute)
def dma_detail(dma_id: str) -> DmaDetail | None: ...  # precomputed, from memory
# app/fusion/ranker.py
def canonical_snapshot(s: QueueSnapshot) -> str: ...  # sha256 (ARCHITECTURE.md §16.2)
```

**Process rule:** the snapshot lives in the **server process**. Anything that changes data while the app runs (UI, CLI, Makefile targets) goes through the HTTP API. The CLI is an HTTP client (ARCHITECTURE.md §5.1); only tests call these functions in-process.

### 3.2 B provides → A consumes
```python
# app/clock.py
def as_of() -> datetime: ...; def advance_to(ts: datetime) -> bool: ...; def reset() -> None: ...
# app/state.py   (admin toggles)
def is_disabled(target: str) -> bool: ...   # "intel", "role:temporal", ..., "db_readonly"
# app/logging.py / app/metrics.py
def get_logger(name: str): ...; metrics: INGEST_ROWS, RECOMPUTE_SECONDS, ROLE_STATUS, FUSION_RULES, ...
# app/cases/service.py
def seed_cases(conn) -> int: ...                                # CASE-<wo_id> for open WOs (§8.2)
def sync_work_order(conn, wo_id: str, update: dict) -> AuditRow | None: ...  # idempotent, actor system:wo_sync
def ensure_auto_cases(conn, snapshot: QueueSnapshot) -> list[str]: ...       # top-3 auto-cases
def case_summary(conn, dma_id: str) -> CaseSummary | None: ...  # for dma_detail
```

### 3.3 Shared models (`app/contracts.py`)
`RoleOutput`, `FactorView`, `FusedAssessment`, `QueueSnapshot`, `DmaDetail`, `IngestResult`, `RejectRow`, `ReplayResult`, `CaseSummary`, `AuditRow`, `SystemStatus`. Field names exactly as in ARCHITECTURE.md §6.1, §6.7, §8 and §10. Points that are easy to miss:
- `FusedAssessment` has `evidence_frozen_at: datetime | None`, `alert_en: str`, `alert_bn: str`, `alert_banglish: str | None` (null only if cut), `factors` per role `{score, confidence, status}`, and **no** `auto_dispatch` field.
- `IngestResult` counts `accepted`, `unchanged`, `rejected`, `warnings`.

### 3.4 Fixtures (so B never waits on A)
- `tests/fixtures/snapshot_fresh.json`, `snapshot_b.json`, `snapshot_c.json`, `snapshot_fallback.json`: hand-written by B at S0 from ARCHITECTURE.md §6.6–6.7. Fresh MDP-007 is `night_flow_uplift` + `apparent_loss_widening` (**not** `multi_cause`). Values are the documented expectations; they're for UI development only and never used in assertions about intelligence.
- Env `ENGINE_FIXTURE=fresh|b|c|fallback` makes `engine.current()` return a fixture (**dev only**; removed from the default config at S1).

---

## 4. Timeline and sync points

Times are hours from the start of the 7-hour final. If we pre-build before the event, keep the same order and sync points.

| Phase | Time | A · `j-ami-l` | B · `raahimanowar` | Ends with |
|-------|------|---------------|---------------------|-----------|
| **P0 Setup** | 0:00–0:45 | schema.sql, conn, contracts draft, conftest | repo skeleton, Docker, Makefile, clock/state/logging/metrics, vendor assets, web shell, fixtures | **S0** |
| **P1 Core** | 0:45–2:30 | loaders, normalize, validate + rejects, upsert, baseline, seed, obs view, R1, R3, minimal fusion + ranker + engine | cases (states, service, seed, wo_sync), routes (queue, dma, system, cases, ingest upload), `/health`, Command page on fixtures | **S1** |
| **P2 Complete** | 2:30–4:30 | R2, R4, full F1–F9 + config, crews, fallback, explain EN/BN (+ Banglish), scenarios A–E + reset, role toggles | admin + token rules, scenarios/clock routes, CLI (HTTP client), Ingest page, Ops page, map, case actions + audit UI, EN/বাংলা/Banglish toggle | **S2** |
| **P3 Harden** | 4:30–6:00 | scenario + fusion + ingest tests, **measure** calibration + dedup (update config + ARCH §6.6 together if they differ), eval (ground truth, holdout), DATA_NOTE | test_cases/test_api, load test + LOADTEST.md, Prometheus/Grafana profile, README, RESPONSIBLE_DESIGN, DEMO_SCRIPT, architecture.png | **S3** |
| **P4 Ship** | 6:00–7:00 | **Both:** clean-machine `make up`, `make test`, rehearse flows 1 and 2, B, C, B+C, resilience toggles, fix only bugs | | **Demo-ready** |

### Sync points (both stop, merge to `main`, check together, ~10 min each)

| Sync | Gate (all must be true) |
|------|-------------------------|
| **S0** (0:45) | `make up` builds and `/health` responds · `contracts.py` + `schema.sql` reviewed by both and merged · fixtures load in the Command page shell · vendored assets committed |
| **S1** (2:30) | Real seed runs on boot · `engine.current()` returns a **real** snapshot (fixture flag off) · queue shows real DMAs with temporal + reports factors · `invalid_ingest.csv` → 6 rejects via the upload route · case list shows the 4 seed cases · Scenario B dedup measured (6 unique, or a Decisions entry + doc update) |
| **S2** (4:30) | Scenarios B and C replay from the UI **and** the CLI (CLI changes show in the UI without a restart) with the DESIGN.md §6 results · Replay D adds `multi_cause` only at 12-03 · fallback and role-down toggles work from the Ops page · Scenario E closes CASE-WO-8831 in the audit · all 4 roles show in the factor bars |
| **S3** (6:00) | **Feature freeze.** `make test` green (AGENTS.md §6 list) · load-test results committed · all docs drafted · demo flows 1 and 2 run end to end |

**If a gate fails:** drop the lowest item on the cut list (§7) and fix the gate first. Never skip a sync.

---

## 5. Git workflow

- `main` always builds. Never push broken `make up` to `main`.
- Branches: `a/<task-id>-<slug>` (e.g. `a/A-12-temporal-role`) and `b/<task-id>-<slug>`.
- Merge small and often: rebase on `main`, run `make test` (or the relevant tests), then merge. At sync points, both branches merge to `main` first.
- Commit messages: `<task-id>: <what>` (e.g. `A-13: pin report dedup to 6 unique on Scenario B`). Agents add the co-author line their tool requires.
- **Contract change rule:** a change to `app/contracts.py`, `schema.sql`, any §3 signature, or the shared docs needs:
  1. a commit titled `CONTRACT: ...`
  2. a one-line note in TASKS.md §"Contract log"
  3. a message to the other person before merging

  Additive optional fields are allowed between syncs; renames and removals wait for the next sync.
- Never commit `.env` or `*.db`. `loadtest/results/` is git-ignored; the final run is committed once with `git add -f loadtest/results/results.json` (B-16), and its table goes into `docs/LOADTEST.md`.

---

## 6. Working with our agents

### 6.1 Start-of-session prompt (paste into your agent)

**Agent A (`j-ami-l`):**
> You are Agent A (Data and Intelligence). Read AGENTS.md, PLAN.md, TASKS.md, CONTEXT.md, ARCHITECTURE.md and DESIGN.md first. Work only on tasks with IDs `A-xx` in TASKS.md, in the order given, and only in the paths PLAN.md §2 assigns to A. Code against the interfaces in PLAN.md §3. Before starting a task, mark it `[~]` in TASKS.md; when its acceptance check passes, mark it `[x]` with the commit hash. Don't edit B's files. If you need a change there, write it under "Requests to B" in TASKS.md. Stop and ask me at every sync point.

**Agent B (`raahimanowar`):**
> You are Agent B (Platform and Experience). Read AGENTS.md, PLAN.md, TASKS.md, CONTEXT.md, ARCHITECTURE.md and DESIGN.md first. Work only on tasks with IDs `B-xx` in TASKS.md, in the order given, and only in the paths PLAN.md §2 assigns to B. Code against the interfaces in PLAN.md §3, using the fixtures until A's implementation lands. Before starting a task, mark it `[~]` in TASKS.md; when its acceptance check passes, mark it `[x]` with the commit hash. Don't edit A's files. If you need a change there, write it under "Requests to A" in TASKS.md. Stop and ask me at every sync point.

### 6.2 Rules for both agents
- One task at a time. A task is done only when its **Accept** line in TASKS.md passes. If you can't run the check, mark it `[!]` with the reason.
- Status markers: `[ ]` todo · `[~]` in progress · `[x]` done · `[!]` blocked (say why and on what).
- Edit only your own rows in TASKS.md, plus appending to "Requests to …", "Contract log" and "Decisions".
- `git pull --rebase` before editing TASKS.md, and commit TASKS.md changes on their own (`TASKS: A-12 done`) to keep conflicts trivial.
- Never change thresholds, weights or rule numbers outside `app/fusion/config.py` + ARCHITECTURE.md §6 (A only; tell B if UI text depends on it).
- Never introduce banned wording (AGENTS.md §1).
- ARCHITECTURE.md §6.6 numbers (calibration, dedup 6/5/4, MDP demand +9/+10/+17%) are **expected until measured**. A measures them in A-13/A-14/A-24; a difference means updating `config.py` + ARCH §6.6 in one commit, a Decisions entry, and telling B if UI text or fixtures depend on it.
- Mutating the running system from outside the UI always goes through the HTTP API (CLI, Makefile, scripts). Never write to the DB from a second process.

---

## 7. Scope guard

**Never cut (both):** newest-observation model · F3/F5/F8 · invalid-ingest rejects · idempotent B/C replays + reset · WO→case audit · ranked queue with factor bars + case card · load-test numbers · one-command deploy.

**Cut order if behind** (drop from the top):

| # | Item | Task |
|---|------|------|
| 1 | Prometheus/Grafana profile | B-17 |
| 2 | DB read-only toggle | B-10 (stretch part) |
| 3 | Map (keep queue + card) | B-14 |
| 4 | Banglish alert (keep EN + BN) | A-20 (part) |
| 5 | IsolationForest (keep MAD + CUSUM) | A-13 (part) |
| 6 | Scenario D polish | A-21 (part) |
| 7 | Holdout eval | A-24 (part) |

---

## 8. Definition of demo-ready

Everything in AGENTS.md §6 is green, plus:
- [ ] Fresh clone on a clean machine → `make up` → `/health` ready in < 2 min
- [ ] Flow 1 (GUL-014) and Flow 2 (DHN-003) run live (ARCHITECTURE.md §16.1)
- [ ] B, C, and B+C after `make reset` look exactly like DESIGN.md §6
- [ ] Fallback + role-down toggles shown from the Ops page
- [ ] `docs/LOADTEST.md` has the p50/p95/p99 + error-rate table
- [ ] README, DATA_NOTE, RESPONSIBLE_DESIGN, DEMO_SCRIPT, architecture.png committed
- [ ] `grep` shows no banned wording
