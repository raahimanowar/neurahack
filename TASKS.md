# TASKS.md — shared task board

Owners: **A = `j-ami-l`** (Data and Intelligence) · **B = `raahimanowar`** (Platform and Experience). Plan and rules: [`PLAN.md`](PLAN.md).

**Status:** `[ ]` todo · `[~]` in progress · `[x]` done (add the short commit hash) · `[!]` blocked (add the reason)
**Rule:** each agent edits **only its own rows** and appends to the shared logs at the bottom. Do tasks in order unless a dependency is done early.
**Refs:** `ARCH` = ARCHITECTURE.md · `DES` = DESIGN.md · `CTX` = CONTEXT.md.

---

## Sync gates (both)

- [ ] **S0** (0:45) · `make up` + `/health` · contracts + schema reviewed and merged · fixtures render in the Command shell · vendor assets committed
- [ ] **S1** (2:30) · real seed on boot · real snapshot in the UI (fixture flag off) · invalid upload → 6 rejects · 4 seed cases listed
- [ ] **S2** (4:30) · B and C from UI + CLI match DES §6 · fallback + role-down toggles from Ops · E closes CASE-WO-8831 · 4 roles in factor bars
- [ ] **S3** (6:00) · feature freeze · `make test` green · load-test results committed · docs drafted · flows 1 and 2 run
- [ ] **Demo-ready** (7:00) · PLAN.md §8 checklist all ticked

---

## Track A · Data and Intelligence (`j-ami-l`)

### P0 Setup (0:00–0:45)
- [ ] **A-01** · DB schema + connection — `app/db/schema.sql`, `app/db/conn.py`
  - Deps: B-01 · Ref: ARCH §9, §8
  - Accept: all tables from ARCH §9 (incl. `system_state`, `case`, `case_audit`), WAL + `foreign_keys` + `busy_timeout`; schema applies twice without error
- [ ] **A-02** · Shared contracts draft — `app/contracts.py` (shared; B reviews at S0)
  - Deps: — · Ref: ARCH §6.1, §6.7, §8, §10; PLAN §3.3
  - Accept: every model in PLAN §3.3 with the ARCH field names; `FusedAssessment` has no `auto_dispatch` field; imports cleanly
- [ ] **A-03** · Test harness — `tests/conftest.py` (shared)
  - Deps: A-01 · Ref: ARCH §16.2
  - Accept: fixtures `tmp_db`, `seeded_db` (after A-10), `client` (FastAPI TestClient); `pytest -q` runs (0 tests ok)

### P1 Core (0:45–2:30)
- [ ] **A-04** · Loaders + entity detection — `app/ingest/loaders.py`, `detect.py`, `app/ingest/__init__.py::ingest_file`
  - Deps: A-01, A-02 · Ref: ARCH §5.1
  - Accept: every `samples/*` and `scenarios/*` file detected as its entity from headers/keys; unknown file → `IngestResult` with an error, no crash
- [ ] **A-05** · NLP utils — `app/nlp/normalize.py`, `banglish.py`, `gazetteer.py`
  - Deps: — · Ref: ARCH §5.2, §6.2 `REPORT_TEXT_NORM`
  - Accept: NFC/chandrabindu-insensitive alias match (বেড়িবাধ = বেড়িবাঁধ); RPT-1010 and RPT-1020 detected `bn_latn`; bare "Mirpur" → `needs_review`; RPT-B-0005/0007/0009 → DMA-DHN-003 via landmark/text
- [ ] **A-06** · Normalization — `app/ingest/normalize.py`
  - Deps: A-04, A-05 · Ref: ARCH §5.2; CTX §12.5
  - Accept: pipe flags → arrays; `"null"` → None; Scenario C overlay → `dma_status` + `sensor_feed` only (no metric rows); `ground_truth_tag` → `metrics_eval` only
- [ ] **A-07** · Validation + rejects — `app/ingest/validate.py`
  - Deps: A-06 · Ref: ARCH §5.4; CTX §12.6
  - Accept: `invalid_ingest.csv` → 0 accepted, 6 rejected with codes `schema:metered_consumption_kl:minimum`, `invalid_timestamp`, `unknown_dma`, `unknown_flag`, `not_numeric`, `missing_required:dma_id`; `ingest_run` + `ingest_reject` rows; WARN log per reject; metric `ingest_rows_total` incremented
- [ ] **A-08** · Upsert / idempotency policy — `app/ingest/upsert.py`
  - Deps: A-07 · Ref: ARCH §5.3
  - Accept: same file twice → second run all `unchanged`, 0 rejects; conflicting single-key row → `conflicting_duplicate`; in-file duplicate → `duplicate_key`
- [ ] **A-09** · Baseline generator — `app/gen/baseline.py`
  - Deps: A-01 · Ref: ARCH §5.5
  - Accept: 28 days per DMA before its first real row, `source='generated'`, seed 42 deterministic (same hash twice); night flow < inflow/24; originals untouched
- [ ] **A-10** · Seed + reset — `app/ingest/seed.py` (`seed_if_empty`, `reset`)
  - Deps: A-08, A-09, **B-05** (`cases.seed_cases`) · Ref: ARCH §5.1, §14.3
  - Accept: boot on an empty DB loads all samples (not invalid/holdout) + baseline + 4 seed cases; logs `seed.completed`; `reset()` returns to the identical canonical state
- [ ] **A-11** · Observation view — `app/obs/view.py`
  - Deps: A-10, B-02 (`clock`) · Ref: ARCH §3.1
  - Accept: newest obs per DMA at `as_of` with source precedence; effective flags include newer `dma_status`; baseline excludes non-`[ok]` rows; DHN-003 newest (12-01) is not billing
- [ ] **A-12** · Fusion config + minimal engine — `app/fusion/config.py`, `policy.py` (aggregation only), `ranker.py`, `app/engine.py`
  - Deps: A-11, A-02 · Ref: ARCH §6.2, §6.4, §4; PLAN §3.1
  - Accept: `engine.recompute()` / `current()` / `dma_detail()` work with whatever roles exist; snapshot held in memory + stored in `queue_snapshot`; `threading.Lock` (routes use `run_in_threadpool`); `recompute.started/finished` logs; **unblocks S1**
- [ ] **A-13** · R1 temporal role — `app/roles/base.py`, `temporal.py`
  - Deps: A-11, A-12 · Ref: ARCH §6.3 R1, §3.1
  - Accept: GUL-014 uplift ≈ +18% → `night_flow_uplift` + `apparent_loss_widening`; MDP-007 at 12-01 = uplift + loss widening (**not** `multi_cause`, demand +9% < 12%); MDP-007 after D (12-03) = `multi_cause`; JTR-002 after A → `billing_artifact`; multi-flag q = product (stale+estimated → 0.35); CUSUM onset in evidence. *(IsolationForest part is cuttable.)*
- [ ] **A-14** · R3 reports role — `app/roles/reports.py`
  - Deps: A-05, A-12 · Ref: ARCH §6.2 `REPORT_*`, §6.3 R3
  - Accept: Scenario B → DHN-003 **exactly 6 unique** (cluster {0001, 0002, 0003, 0008, 0010} + 5 singles), `s_reports = 1.0`; GUL-014 → 2 unique; window 6h at `as_of`. **Measure** the 0.8/0.7/0.6 sensitivity; if it differs from ARCH §6.6, update config + ARCH together and log under Decisions.

### P2 Complete (2:30–4:30)
- [ ] **A-15** · R2 hydraulic role — `app/roles/hydraulic.py`
  - Deps: A-12 · Ref: ARCH §6.3 R2, §3.3
  - Accept: GUL-014 s ≈ 0.67; MDP-007 pressure × 0.7 for demand; status-driven feed quality (stale 0.4, offline 0.25); meter_audit WOs ignored
- [ ] **A-16** · R4 impact role — `app/roles/impact.py`
  - Deps: A-13 · Ref: ARCH §6.3 R4
  - Accept: weights 0.5/0.3/0.2; GUL ≈ 0.59, MDP ≈ 0.86; q copies `q_temporal`; per-criterion contributions in evidence
- [ ] **A-17** · Full fusion F1–F9 — `app/fusion/policy.py`
  - Deps: A-13..A-16 · Ref: ARCH §6.4–6.6
  - Accept: rule order as §6.5; `fusion_trace` + `fusion.rule_fired` logs; calibration table §6.6 holds within ±0.03; impact excluded from confidence; `evidence_frozen_at` set under F5
- [ ] **A-18** · Crew allocator + canonical snapshot — `app/fusion/crews.py`, `ranker.py::canonical_snapshot`
  - Deps: A-17 · Ref: ARCH §6.8, §16.2
  - Accept: CREW-N1 suggested for ≤ 2 items; overflow "waiting: no crew available"; canonical hash stable across runs
- [ ] **A-19** · Fallback + role toggles in engine — `app/fusion/fallback.py`, `app/engine.py`
  - Deps: A-17, B-02 (`state.is_disabled`) · Ref: ARCH §6.9, §7, F6
  - Accept: `intel` disabled → `mode=fallback`, all `review_required`, F1 still applied; `role:x` disabled → F6 caveat + confidence × 0.8; a role raising an exception → `role.failed` log + `unavailable`
- [ ] **A-20** · Explanations EN / BN / Banglish — `app/fusion/explain.py`
  - Deps: A-17 · Ref: ARCH §6.10; CTX §8
  - Accept: `alert_en` and `alert_bn` always non-empty; `alert_banglish` non-empty unless cut (then `null`, never missing); all built only from evidence/caveats/next_step; every number traceable to a field; safe wording only. *(Banglish is cuttable.)*
- [ ] **A-21** · Scenario replays A–E — `app/ingest/scenarios.py`
  - Deps: A-08, A-17, B-02 (`clock.advance_to`), B-05 (`sync_work_order`) · Ref: ARCH §3.5, §8.2
  - Accept: each replay idempotent (2nd run `unchanged`, no audit dupes); clock advances to the §3.5 table; C keeps metric `ts`; E closes CASE-WO-8831 via `system:wo_sync` with owner preserved; `scenario.replayed` log. *(D polish is cuttable.)*

### P3 Harden (4:30–6:00)
- [ ] **A-22** · Ingest + observation + fusion tests — `tests/test_ingest.py`, `test_observation.py`, `test_fusion.py`
  - Deps: A-07..A-19 · Ref: ARCH §16.2
  - Accept: invalid 6 rejects; idempotent replay; newest-obs cases; baseline exclusion; F6/fallback; no `auto_dispatch` key
- [ ] **A-23** · Scenario tests — `tests/test_scenarios.py`
  - Deps: A-21 · Ref: ARCH §16.2; AGENTS §6
  - Accept: fresh top-2 = {MDP-007, GUL-014}; B; C; **B→C == C→B canonical hash**; E; A; D `multi_cause` only at 12-03; dedup = 6; flows 1 and 2 scripted
- [ ] **A-24** · Eval + calibration — `eval/calibration.py`, `eval_ground_truth.py`, `eval_holdout.py`
  - Deps: A-17 · Ref: ARCH §6.6, §16.2
  - Accept: calibration **measures** and prints the §6.6 table (priority, confidence, patterns, ranks) and the dedup sensitivity; any difference → update config + ARCH §6.6 together + a Decisions entry; ground-truth precision/recall table; holdout on a temp DB copy flags BRD-005, not UTT-011. *(Holdout is cuttable.)*
- [ ] **A-25** · Data note — `docs/DATA_NOTE.md`
  - Deps: A-09, A-24 · Ref: CTX §12.8
  - Accept: generation method + seed, labels, assumptions (status-driven freshness, clock, holdout fill rule), quirks handled, limitations, false-positive cases (billing, demand)

### Requests to B
<!-- Agent A appends: - [ ] (A→B) what is needed · why · by which sync -->

---

## Track B · Platform and Experience (`raahimanowar`)

### P0 Setup (0:00–0:45)
- [ ] **B-01** · Repo skeleton + Docker — `Dockerfile`, `docker-compose.yml`, `Makefile`, `requirements.txt`, `.env.example`, `.gitignore`, `.gitattributes`, `.dockerignore`
  - Deps: — · Ref: ARCH §14
  - Accept: `make up` builds; container runs as non-root; Data_Pack mounted `:ro`; `make env` generates tokens (openssl → python → urandom chain); LF enforced
- [ ] **B-02** · App shell — `app/main.py`, `config.py`, `clock.py`, `state.py`, `logging.py`, `metrics.py`
  - Deps: B-01 · Ref: ARCH §3.2, §7, §12; PLAN §3.2
  - Accept: JSON logs with PII redaction (phone/email masked, tested); clock forward-only + persisted in `system_state`; `state.is_disabled()`; metric objects registered; StaticFiles serves `web/`
- [ ] **B-03** · Vendor assets + web shell — `scripts/vendor_assets.sh`, `web/vendor/**`, `web/css/tokens.css`, `app.css`, three page shells, `web/js/api.js`
  - Deps: B-01 · Ref: ARCH §14.4; DES §2, §3, §7
  - Accept: Alpine, MapLibre, Inter, JetBrains Mono, Noto Sans Bengali committed with `SOURCES.md` (versions, sha256, licenses); pages load with no network; Bangla test string renders
- [ ] **B-04** · Snapshot fixtures — `tests/fixtures/snapshot_{fresh,b,c,fallback}.json`, `ENGINE_FIXTURE` dev flag
  - Deps: A-02 · Ref: ARCH §6.6, §6.7; PLAN §3.4
  - Accept: fixtures validate against `QueueSnapshot`; the Command shell renders them

### P1 Core (0:45–2:30)
- [ ] **B-05** · Cases module — `app/cases/states.py`, `service.py`, `wo_sync.py`
  - Deps: A-01, A-02 · Ref: ARCH §8.1, §8.2; PLAN §3.2
  - Accept: valid transitions only; audit row per transition + `case.transition` log; resolution code required on resolved/closed; `seed_cases` creates the 4 `CASE-WO-*`; `sync_work_order` idempotent; `ensure_auto_cases` top-3, one open case per DMA. **Deliver `seed_cases` early: A-10 depends on it.**
- [ ] **B-06** · Read routes — `app/routes/queue.py`, `dma.py`, `map.py`, `system.py` + header middleware
  - Deps: B-02, A-12 (or fixtures) · Ref: ARCH §10
  - Accept: `/api/v1/queue`, `/dma/{id}`, `/map`, `/system` served from memory; `X-Policy-Version` + `X-Snapshot-Version` on every response; clean error JSON
- [ ] **B-07** · Health + metrics — `/health`, `/metrics`
  - Deps: B-02, A-12 · Ref: ARCH §10, §12
  - Accept: `/health` 503 until the first snapshot, then 200 with DB, seed, `as_of`, roles, mode, versions, admin-token state; compose healthcheck goes healthy
- [ ] **B-08** · Ingest routes — `app/routes/ingest.py`
  - Deps: A-04 (`ingest_file`) · Ref: ARCH §10, §5.1
  - Accept: upload ≤ 5 MB, `.csv`/`.json` only; returns `{entity, accepted, unchanged, rejected, warnings, rejects[]}`; runs + rejects listing
- [ ] **B-09** · Case routes + audit export — `app/routes/cases.py`
  - Deps: B-05 · Ref: ARCH §8, §10
  - Accept: list/get/transition; `audit` JSON + `audit.csv`; invalid transition → 409 with a clear message
- [ ] **B-12** · Command page — `web/index.html`, `web/js/command.js`
  - Deps: B-03, B-04, B-06 · Ref: DES §4, §5.1, §6
  - Accept: status strip with `as_of`; queue rows with 4-segment factor bars (hatched when degraded), pattern chips, confidence meter; unranked artifacts list; case card with sent to / owner / next step / status, disagreements, alternatives, "Human decides", EN/বাংলা/Banglish toggle (Banglish hidden when `null`); polling every 3s

### P2 Complete (2:30–4:30)
- [ ] **B-10** · Admin routes + token rules — `app/routes/admin.py`
  - Deps: B-02, A-19 · Ref: ARCH §7
  - Accept: `fail/intel`, `fail/role:<x>`, `restore`, `reset`; unset token → 503 "admin disabled"; `change-me` → WARN `admin.insecure_token`; `admin.toggle` log. *(`fail/db_readonly` is stretch, cuttable.)*
- [ ] **B-11** · Scenario + clock routes + CLI — `app/routes/scenarios.py`, `clock.py`, `app/cli.py`
  - Deps: A-21, A-10 · Ref: ARCH §10, §5.1, §14.2
  - Accept: `POST /api/v1/scenarios/{a..e}/replay`; `GET/POST /api/v1/clock` (forward-only); CLI `ingest | replay | reset | clock` is an **HTTP client** to the running app (`APP_URL`, admin token from env; `ingest` uploads via `/api/v1/ingest/upload`), never in-process; after `make replay-b` the UI shows the new snapshot without a restart
- [ ] **B-13** · Ingest page — `web/ingest.html`, `web/js/ingest.js`
  - Deps: B-08, B-11 · Ref: DES §5.2
  - Accept: drop zone; detected entity + counts incl. `unchanged`; reject table with codes; warnings; replay buttons with the clock change; ingest log; toast with link back
- [ ] **B-14** · Map — `web/js/map.js`
  - Deps: B-06 (`/map`), B-03 · Ref: DES §4 Map; ARCH §14.4
  - Accept: offline style (background only), 2 polygons + 6 `approx` circles, rank-band fill, hatch via `addImage`, HTML-marker labels; click selects the queue item. *(Cuttable.)*
- [ ] **B-15** · Ops page — `web/ops.html`, `web/js/ops.js`
  - Deps: B-07, B-10 · Ref: DES §5.3
  - Accept: health cards; role/intel toggles, restore, reset (token entered once per session); fallback banner + `Roles 3/4` visible on Command after toggling; load-test summary panel
- [ ] **B-12b** · Case actions + audit UI (extends B-12)
  - Deps: B-09 · Ref: DES §4 Case card, Audit timeline
  - Accept: only valid next-state buttons; resolution-code select; audit timeline + CSV link; E closure shows `system:wo_sync`

### P3 Harden (4:30–6:00)
- [ ] **B-16** · Load test — `loadtest/run.py`, `docs/LOADTEST.md`, `loadtest/results/results.json`
  - Deps: B-06, A-17 · Ref: ARCH §13
  - Accept: 10/20/50 concurrency × 30s, 90% queue / 10% dma; p50/p95/p99, RPS, error % per level; p95 < 300 ms target reported honestly; bonus run with fallback on; final `results.json` committed with `git add -f`
- [ ] **B-17** · Prometheus/Grafana profile — `ops/prometheus.yml`, `ops/grafana/provisioning/**`
  - Deps: B-07 · Ref: ARCH §12
  - Accept: `make observe` → Grafana dashboard with latency, ingest, roles, rules, degraded feeds. *(First to cut.)*
- [ ] **B-18** · API + case tests — `tests/test_cases.py`, `tests/test_api.py`
  - Deps: B-09, B-10 · Ref: ARCH §16.2
  - Accept: transitions + audit; idempotent `sync_work_order`; admin token rules; headers present; `/health` 503 → 200
- [ ] **B-19** · Docs — `README.md`, `docs/RESPONSIBLE_DESIGN.md`, `docs/DEMO_SCRIPT.md`, `docs/architecture.png`
  - Deps: most tasks · Ref: CTX §13; ARCH §2, §16.1
  - Accept: README (prereqs, `make up` + raw commands incl. Windows, data load, health check, replays, tests, load test); RESPONSIBLE_DESIGN (human review boundaries, no auto-dispatch, false positives, wording; A adds the fusion paragraph); DEMO_SCRIPT for flows 1 and 2 + B, C, B+C + resilience; architecture diagram exported from ARCH §2

### Requests to A
<!-- Agent B appends: - [ ] (B→A) what is needed · why · by which sync -->

---

## P4 Ship (6:00–7:00) · both

- [ ] **J-01** · Clean-machine run: fresh clone → `make up` → `/health` ready → `make test` green (B drives, A verifies)
- [ ] **J-02** · Rehearse flow 1 (GUL-014) and flow 2 (DHN-003) end to end (A narrates intelligence, B drives the UI)
- [ ] **J-03** · Rehearse B, C, and B+C after `make reset`; check against DES §6
- [ ] **J-04** · Resilience demo: invalid upload, role down, fallback, (DB read-only if built)
- [ ] **J-05** · Final sweep: banned-word grep, `.env`/DB not committed, load-test results + all docs committed, tag `v1.0`

---

## Contract log
<!-- Append: - <time> · CONTRACT: <change> · by A/B · acked by the other: yes/no -->

## Decisions
<!-- Append decisions made during the build that aren't in the docs yet: - <time> · <decision> · <who> -->
