# TASKS.md — shared task board

Owners: **A = `j-ami-l`** (Data and Intelligence) · **B = `raahimanowar`** (Platform and Experience). Plan and rules: [`PLAN.md`](PLAN.md).

**Status:** `[ ]` todo · `[~]` in progress · `[r]` ready for review (agent stopped, waiting for the human) · `[x]` approved by the human (add the short commit hash; it reaches `main` at the next integration merge) · `[!]` blocked (add the reason)

**Branches (PLAN.md §5):** A works only on **`track-a`** (`j-ami-l`), B only on **`track-b`** (`raahimanowar`). One agent each. Nobody commits to `main`; it changes only through `track-x → main` integration PRs at sync points and the early interface merges listed in PLAN.md §5.3. A dependency on the other track counts as met only when that task is merged into `main` **and** you've pulled `main` into your branch.

**Task loop (PLAN.md §6.3):** one task at a time on your track branch → build + its tests → **test round T1–T4** (task tests, full regression, live Check, negative case; all PASS) → mark `[r]` + handoff report with the review range `<base>..<head>` → **stop** → human re-runs the Check and approves → commit `TASKS: <ID> approved` with `[x] <hash>`, push the track branch → next task. Feedback → back to `[~]`, fix commits on the same branch, a full new test round.
**Feature test round (PLAN.md §6.4):** after a feature's last task is approved → E2E check on a fresh stack + cross-feature regression + report in `docs/test-rounds/<feature>.md` → human sign-off → next feature.
- **Check (human)** is what the owner runs or looks at during review (≤ 5 min). The agent runs it first and pastes the result in the handoff report.
- **Review:** the agent writes the one-line handoff summary when moving to `[r]`; the human (or agent, on the human's word) appends `approved <date>` or `changes: …`.
- Each agent edits **only its own rows** and appends to the shared logs at the bottom. Do tasks in order unless a dependency is done early.
- `make test K=<pattern>` runs `pytest -k <pattern>` in the container (B-01).
**Refs:** `ARCH` = ARCHITECTURE.md · `DES` = DESIGN.md · `CTX` = CONTEXT.md.

---

## Sync gates (both)

- [ ] **S0** (0:45) · `track-a` + `track-b` integrated into `main` · features F-A1, F-B1 signed off · `make up` + `/health` · contracts + schema reviewed and merged · fixtures render in the Command shell · vendor assets committed
- [ ] **S1** (2:30) · both tracks integrated into `main` · features F-A2, F-A3, F-A4, F-B2, F-B3 signed off · real seed on boot · real snapshot in the UI (fixture flag off) · invalid upload → 6 rejects · 4 seed cases listed
- [ ] **S2** (4:30) · both tracks integrated into `main` · features F-A5, F-A6, F-B4, F-B5, F-B6 signed off · B and C from UI + CLI match DES §6 · fallback + role-down toggles from Ops · E closes CASE-WO-8831 · 4 roles in factor bars
- [ ] **S3** (6:00) · both tracks integrated into `main` · features F-A7, F-B7 signed off · feature freeze · `make test` green · load-test results committed · docs drafted · flows 1 and 2 run
- [ ] **Demo-ready** (7:00) · PLAN.md §8 checklist all ticked

---

## Feature test rounds

Each feature's round runs after its last task is `[x]`. Status uses the same markers; `[x]` = signed off by the owner.

| Feature | Owner | Tasks | E2E check (run on `make clean && make up`) | Round |
|---------|-------|-------|--------------------------------------------|-------|
| **F-A1** Data foundation | A | A-01 – A-03 | schema applies, contracts import, `make test` runs | [x] signed off 2025-12-04 by j-amil-l · report `docs/test-rounds/F-A1.md` · live checks rerun after B-01 reaches `main` |
| **F-A2** Ingest | A | A-04 – A-08 | ingest every sample file; `invalid_ingest.csv` → 6 coded rejects; the same file twice → all `unchanged` | [x] signed off 2025-12-04 by j-amil-l · report `docs/test-rounds/F-A2.md` · live checks rerun after B-01 reaches `main` |
| **F-A3** Seed, baseline, observation | A | A-09 – A-11 | fresh boot seeds samples + 28d baseline + 4 cases + 2 DMA polygons; newest-obs view correct for GUL, DHN, MDP | [x] signed off 2025-12-04 by j-amil-l · report `docs/test-rounds/F-A3.md` · boot sequence run by hand until B wires startup |
| **F-A4** Intelligence core | A | A-12 – A-14 | real snapshot with temporal + reports factors; GUL ≈ +18%; Scenario B dedup = 6 measured and recorded | [x] signed off 2025-12-04 by j-amil-l · report `docs/test-rounds/F-A4.md` · F3/F5 caps arrive with A-17 |
| **F-A5** Full intelligence | A | A-15 – A-20 | all 4 roles in factors; `eval.calibration` matches ARCH §6.6; fallback + role-down; EN/BN alerts | [ ] |
| **F-A6** Scenarios | A | A-21 | `reset → B → C` and `reset → C → B` equal hashes; E closes CASE-WO-8831; D `multi_cause` at 12-03; A artifact | [ ] |
| **F-A7** Quality and data note | A | A-22 – A-25 | full `make test` green; `eval/RESULTS.md` regenerated and committed; DATA_NOTE complete (incl. schema extensions) | [ ] |
| **F-B1** Platform | B | B-01 – B-04 | clean clone → `make up` healthy, non-root, offline assets, fixtures render | [ ] |
| **F-B2** Cases | B | B-05, B-09 | full case lifecycle via API with all three roles, role not allowed 403, invalid transition 409, audit CSV, idempotent WO sync | [ ] |
| **F-B3** API core | B | B-06 – B-08 | queue/dma/map/system with headers; `/health` 503→200; upload → 6 rejects | [ ] |
| **F-B4** Command UI | B | B-12, B-12b | Command page against fixtures b/c **and** the real snapshot; case actions + audit in the UI | [ ] |
| **F-B5** Control and resilience | B | B-10, B-11, B-15 | admin token rules; CLI replay updates the UI live; Ops toggles → fallback banner + `Roles 3/4`; restore; reset | [ ] |
| **F-B6** Ingest UI and map | B | B-13, B-14 | upload + reject table + replay buttons; offline map with hatching | [ ] |
| **F-B7** Performance, observability, docs | B | B-16 – B-19 | load-test table committed; `docs/OBSERVABILITY.md` with real excerpts; `make observe` (if built); README works on a clean clone and links every deliverable | [ ] |

Reports: `docs/test-rounds/F-A1.md` … `F-B7.md` (owner's agent writes, owner signs off at the bottom: `Signed off: <name> <time>`).

---

## Track A · Data and Intelligence (`j-ami-l`)

### P0 Setup (0:00–0:45)
- [x] **A-01** (commit pending, by owner) · DB schema + connection — `app/db/schema.sql`, `app/db/conn.py`
  - Deps: B-01 · Ref: ARCH §9, §8
  - Accept: all tables from ARCH §9 (incl. `system_state`, `case`, `case_audit`), WAL + `foreign_keys` + `busy_timeout`; schema applies twice without error
  - Check (human): `make test K=schema` (schema applies twice, all ARCH §9 tables exist) · skim `schema.sql` against ARCH §9
  - Review: [r] A-01 · app/db/{schema.sql,conn.py} + tests/test_schema.py · 18 tables (ARCH §9) with CHECK/FK/UNIQUE constraints, one-open-case-per-DMA index, WAL + FK + busy_timeout, idempotent init · T1 8 passed · T2 43 passed · T3 SKIP live (no B-01/Docker yet); substitute: schema applied twice on a real file, 18 tables, WAL on · T4 bad channel / unknown DMA / bad dma_id rejected · found + fixed: session() commit after executescript · range bb60abf..working tree · run with uv/Python 3.12 · approved 2025-12-04 by j-amil-l
- [x] **A-02** (commit pending, by owner) · Shared contracts draft — `app/contracts.py` (shared; B reviews at S0)
  - Deps: — · Ref: ARCH §6.1, §6.7, §8, §10; PLAN §3.3
  - Accept: every model in PLAN §3.3 with the ARCH field names; `FusedAssessment` has no `auto_dispatch` field; imports cleanly
  - Check (human): read `contracts.py` next to PLAN §3.3: no `auto_dispatch`, `alert_banglish` is Optional, `IngestResult` has `unchanged` · `make test K=contracts`
  - Review: [r] A-02 · contracts.py (15 models, extra fields forbidden, UTC-aware timestamps, bounded scores) + tests/test_contracts.py · T1 11 passed · T2 11 passed · T3 import/no auto_dispatch/alert_banglish optional/unchanged OK · T4 auto_dispatch + bad role rejected · range 1777ed7..working tree (uncommitted) · tests run with uv/Python 3.12 (Docker not usable yet) · B to review at S0 · approved 2025-12-04 by j-amil-l
- [x] **A-03** (commit pending, by owner) · Test harness — `tests/conftest.py` (shared)
  - Deps: A-01 · Ref: ARCH §16.2
  - Accept: fixtures `tmp_db`, `seeded_db` (after A-10), `client` (FastAPI TestClient); `pytest -q` runs (0 tests ok)
  - Check (human): `make test` runs and reports 0+ passed with no errors
  - Review: [r] A-03 · tests/conftest.py (data_dir, tmp_db, seeded_db, client, autouse env isolation: DB_PATH/AS_OF/SEED_ON_START/DATA_PACK_DIR) + test_nlp/test_schema switched to shared fixtures + 2 harness tests · T1 10 passed · T2 45 passed · T3 SKIP make test (no B-01); substitute: 45 tests collected and green · T4 missing Data_Pack → clear skips, no /var/lib writes; seeded_db/client skip until A-10/B-02 · range bb60abf..working tree (A-01 files still uncommitted) · uv/Python 3.12 · approved 2025-12-04 by j-amil-l

### P1 Core (0:45–2:30)
- [x] **A-04** (commit pending, by owner) · Loaders + entity detection — `app/ingest/loaders.py`, `detect.py`, `app/ingest/__init__.py::ingest_file`
  - Deps: A-01, A-02 · Ref: ARCH §5.1
  - Accept: every `samples/*` and `scenarios/*` file detected as its entity from headers/keys, **including `dma_boundaries.geojson` → `dma_boundaries`**; unknown file → `IngestResult` with an error, no crash
  - Check (human): `make test K=detect`: every sample/scenario file maps to the expected entity (printed table)
  - Review: [r] A-04 · app/ingest/{loaders,detect,__init__}.py + tests/test_detect.py · detection uses the Data_Pack schemas' required fields (+ GeoJSON → dma_boundaries, holdout rule) · ingest_file loads + detects + writes ingest_run, accepted stays 0 with an explicit 'not stored' warning until A-06..A-08 · T1 38 passed (all 18 pack files detected) · T2 76 passed · T3 SKIP make test (no B-01 in main); substitute: printed detection table · T4 unknown/partial/empty/bad JSON/scalar/.txt/binary → error, no crash, run recorded · uv/Python 3.12 · approved 2025-12-04 by j-amil-l
- [x] **A-05** (commit pending, by owner) · NLP utils — `app/nlp/normalize.py`, `banglish.py`, `gazetteer.py`
  - Deps: — · Ref: ARCH §5.2, §6.2 `REPORT_TEXT_NORM`
  - Accept: NFC/chandrabindu-insensitive alias match (বেড়িবাধ = বেড়িবাঁধ); RPT-1010 and RPT-1020 detected `bn_latn`; bare "Mirpur" → `needs_review`; RPT-B-0005/0007/0009 → DMA-DHN-003 via landmark/text
  - Check (human): `make test K=nlp`: alias, `bn_latn` and bare-"Mirpur" cases pass; read the printed mapping for RPT-B-0005/0007/0009
  - Review: [r] A-05 · app/nlp/{normalize,banglish,gazetteer}.py + tests/test_nlp.py · T1 24 passed · T2 35 passed · T3 all 15 pack reports mapped (B-0005/0007/0009 → DHN-003 via landmark), 3 language labels corrected · T4 empty/emoji/5000-char/unknown place → flagged, no crash · run with uv/Python 3.12 · approved 2025-12-04 by j-amil-l
- [x] **A-06** (commit pending, by owner) · Normalization — `app/ingest/normalize.py`
  - Deps: A-04, A-05 · Ref: ARCH §5.2; CTX §12.5
  - Accept: pipe flags → arrays; `"null"` → None; Scenario C overlay → `dma_status` + `sensor_feed` only (no metric rows); `ground_truth_tag` → `metrics_eval` only
  - Check (human): `make test K=normalize` · confirm a Scenario C overlay created 0 `dma_metric` rows
  - Review: [r] A-06 · app/ingest/normalize.py (typed records by target table for all 12 entities) + ingest_file wiring (gazetteer from DB landmark table, else CSV) + tests/test_normalize.py · pipe flags → lists, "null"/empty → None, unparseable numbers kept raw for A-07, Scenario C → dma_status 2 + sensor_feed 3 + 0 dma_metric, ground_truth_tag → metrics_eval only (5 sample + A 1 + D 2), reports re-labelled + DMA-resolved · T1 17 passed · T2 90 passed · T3 SKIP make test; substitute: all 18 pack files through ingest_file, 0 metric rows written · T4 malformed C JSON + bad report CSV → no crash, values kept for A-07; fixed misleading relabel warning on empty text · uv/Python 3.12 · approved 2025-12-04 by j-amil-l
- [x] **A-07** (commit pending, by owner) · Validation + rejects — `app/ingest/validate.py`
  - Deps: A-06 · Ref: ARCH §5.4; CTX §12.6
  - Accept: `invalid_ingest.csv` → 0 accepted, 6 rejected with codes `schema:metered_consumption_kl:minimum`, `invalid_timestamp`, `unknown_dma`, `unknown_flag`, `not_numeric`, `missing_required:dma_id`; `ingest_run` + `ingest_reject` rows; WARN log per reject; metric `ingest_rows_total` incremented
  - Check (human): `make test K=invalid`: 6 rejects with the 6 expected codes · `make logs \| grep ingest.row_rejected` shows 6 WARN lines
  - Review: [r] A-07 · app/ingest/validate.py (ordered checks: missing_required → not_numeric → invalid_timestamp → unknown_flag → Data_Pack JSON schema → unknown_dma; PII redaction) + ingest_file: ingest_reject rows, WARN ingest.row_rejected per reject, ingest_rows_total hook · invalid_ingest.csv → 0 accepted, 6 rejected with the 6 expected codes · all 17 good pack files → 0 rejects · T1 27 passed · T2 114 passed · T3 SKIP make logs; substitute: 6 WARN JSON lines + 6 ingest_reject rows printed · T4 bad channel/lat/ts/text, bad severity/feed_status/WO type, bad Scenario C sensor, phone number in a rejected row → coded rejects, raw redacted · uv/Python 3.12 + jsonschema 4.23 · approved 2025-12-04 by j-amil-l
- [x] **A-08** (commit pending, by owner) · Upsert / idempotency policy — `app/ingest/upsert.py`
  - Deps: A-07 · Ref: ARCH §5.3
  - Accept: same file twice → second run all `unchanged`, 0 rejects; conflicting single-key row → `conflicting_duplicate`; in-file duplicate → `duplicate_key`
  - Check (human): `make test K=upsert`: the same file twice → second run all `unchanged`, 0 rejects
  - Review: [r] A-08 · app/ingest/upsert.py (ARCH §5.3 policy per table; sensor_feed newer-only; pressure events seed sensor rows without overriding; geom fill; WO update merge keeping assignee_role + B-05 case-sync hook; holdout never stored) + ingest_file: one savepoint per file (all-or-nothing), master-list guard, accepted/unchanged counts · whole pack then whole pack again → 2nd run 0 accepted / 0 rejected / all unchanged, row counts unchanged · T1 11 passed · T2 125 passed · T3 SKIP make test; substitute: per-file 2nd-run table · T4 in-file duplicate → duplicate_key, edited report / WO intake change → conflicting_duplicate, unknown WO → unknown_work_order, no master → error + nothing stored, forced failure → full rollback · uv/Python 3.12 · approved 2025-12-04 by j-amil-l
- [x] **A-09** (commit pending, by owner) · Baseline generator — `app/gen/baseline.py`
  - Deps: A-01 · Ref: ARCH §5.5
  - Accept: 28 days per DMA before its first real row, `source='generated'`, seed 42 deterministic (same hash twice); night flow < inflow/24; originals untouched
  - Check (human): `make test K=baseline` (deterministic hash) · eyeball one DMA's 28 generated rows (weekly cycle, NF < inflow/24)
  - Review: [r] A-09 · app/gen/baseline.py (generate_baseline pure + seeded per DMA; anchors_from_db = earliest [ok] real row; store_baseline via validate + upsert in one savepoint, ingest_run 'generated:baseline-1.0') + tests/test_baseline.py · 8 DMAs × 28 days = 224 rows ending the day before each DMA's first real row; sha256 45d85dec… identical across processes/hash seeds; NF < inflow/24 on every row; weekly cycle visible; originals untouched; 2nd store 224 unchanged · T1 8 passed · T2 133 passed · T3 SKIP make test; substitute: GUL-014 28-row table + medians · T4 billing-day anchor skipped, DMAs without data skipped with a warning, empty store is a no-op · measured: GUL NF median 18.20 (+18.1% at 12-01), MDP consumption median 507.4 (+9.4% at 12-01), MDP NF +56.2% — matches ARCH §6.6 · uv/Python 3.12 · approved 2025-12-04 by j-amil-l
- [x] **A-10** (commit pending, by owner) · Seed + reset — `app/ingest/seed.py` (`seed_if_empty`, `reset`)
  - Deps: A-08, A-09, **B-05** (`cases.seed_cases`) · Ref: ARCH §5.1, §14.3
  - Accept: boot on an empty DB loads all samples (not invalid/holdout) + baseline + 4 seed cases; **`dma_boundaries.geojson` fills `dma.geom_json` for GUL-014 and MDP-007 (the other 6 stay null)**; logs `seed.completed` with per-entity counts; `reset()` returns to the identical canonical state
  - Check (human): `make clean && make up` → `make logs` shows `seed.completed` with counts · `/health` says seeded · 4 seed cases exist · `geom_json` set for GUL-014 and MDP-007
  - Review: [r] A-10 · app/ingest/seed.py: `seed_if_empty(conn=None) -> bool` (9 sample files in FK order via ingest_file, + store_baseline + B-05 seed_cases, all inside one savepoint, seed_version, seed.completed log with per-entity counts; invalid/holdout never seeded), `clear()` (child → parent order, autoincrement counters), `reset(conn=None)` (clear + clock.reset + re-seed + engine.recompute) + tests/test_seed.py · fresh DB → dma 8, dma_metric 17 + 224 generated, metrics_eval 5, reports 5, WOs 4, pressure 3, sensors 3, sites 5, crews 5, landmarks 8, **cases 4 (CASE-WO-8831/9012/9100/9155)**, geom only GUL-014 + MDP-007 · reset after B/C/E + upload + clock jump → identical canonical DB, clock back to 18:00Z, snapshot 1 · T1 11 passed · T2 230 passed (incl. B-06 merged) · T3 SKIP make clean && make up (B's startup doesn't call it yet → Requests to B); substitute: §14.3 sequence by hand on a fresh DB → seed.completed with all counts, snapshot 1, B's /health 200 · T4 failure mid-seed → nothing stored, retry works; second seed → no-op; reset twice stable · bug found + fixed: clear() deleted ingest_run before rows referencing it · uv/Python 3.12 + requirements.txt · approved 2025-12-04 by j-amil-l
- [x] **A-11** (commit pending, by owner) · Observation view — `app/obs/view.py`
  - Deps: A-10, B-02 (`clock`) · Ref: ARCH §3.1
  - Accept: newest obs per DMA at `as_of` with source precedence; effective flags include newer `dma_status`; baseline excludes non-`[ok]` rows; DHN-003 newest (12-01) is not billing
  - Check (human): `make test K=observation`: DHN-003 newest = 12-01 (not billing), flagged rows excluded from the baseline
  - Review: [r] A-11 · app/obs/view.py `build_view(conn, as_of)` (newest obs with source precedence; effective flags = row ∪ newer dma_status, 'ok' dropped when other flags exist; 28-row [ok]-only baseline with median + MAD; context filtered to as_of: sensors, pressure events, WOs, 6 h reports, critical sites, crews; parsed-time comparison so +06:00 offsets work; never reads metrics_eval) + tests/test_observation.py · T1 13 passed · T2 146 passed · T3 SKIP make test; substitute: 8-DMA view after B + C (GUL stale|estimated +18.1%, MDP stale +55.9%, DHN newest = scenario_b overlay with 10 reports) · T4 naive time → ValueError, future rows/overlays invisible, older overlay not applied, offset timestamps compared correctly · started before A-10/B-02 per Decisions · uv/Python 3.12 · approved 2025-12-04 by j-amil-l
- [x] **A-12** (deba2e1) · Fusion config + minimal engine — `app/fusion/config.py`, `policy.py` (aggregation only), `ranker.py`, `app/engine.py`
  - Deps: A-11, A-02 · Ref: ARCH §6.2, §6.4, §4; PLAN §3.1
  - Accept: `engine.recompute()` / `current()` / `dma_detail()` work with whatever roles exist; snapshot held in memory + stored in `queue_snapshot`; `threading.Lock` (routes use `run_in_threadpool`); `recompute.started/finished` logs; **unblocks S1**
  - Check (human): `make up` → `curl -s localhost:8000/api/v1/queue \| head` returns a real snapshot (needs B-06; else `make test K=engine`)
  - Review: [r] A-12 · app/fusion/config.py (every §6.2–6.5 number, POLICY_VERSION) · policy.py `aggregate` (§6.4: renormalized evidence weights, priority × impact, confidence over evidence roles with signal, impact excluded, cap 0.9, review < 0.6) · ranker.py · app/roles/__init__.py registry (`(view) -> {dma_id: RoleOutput}`) · app/engine.py recompute/current/dma_detail/reset_memory (threading.Lock, snapshot in memory + queue_snapshot, B-02 clock/state/metrics/logger by default, failing/missing/disabled roles → unavailable + caveat, role.failed log) + tests/test_engine.py · §6.6 fresh calibration reproduced from documented role outputs: MDP-007 #1 0.537 (conf 0.84), GUL-014 #2 0.512 (conf 0.80) · T1 12 passed · T2 184 passed · T3 SKIP make up/queue route (B-06); substitute: real engine with defaults on the full pack → snapshot 1 at 18:00Z in 3.4 ms, 8 items, honest 'unavailable' roles · T4 crashing role, admin toggles (role + intel), 4 concurrent recomputes → versions 1..4 · uv/Python 3.12 + requirements.txt · approved 2025-12-04 by j-amil-l
- [x] **A-13** (7e5a83d) · R1 temporal role — `app/roles/base.py`, `temporal.py`
  - Deps: A-11, A-12 · Ref: ARCH §6.3 R1, §3.1
  - Accept: GUL-014 uplift ≈ +18% → `night_flow_uplift` + `apparent_loss_widening`; MDP-007 at 12-01 = uplift + loss widening (**not** `multi_cause`, demand +9% < 12%); MDP-007 after D (12-03) = `multi_cause`; JTR-002 after A → `billing_artifact`; multi-flag q = product (stale+estimated → 0.35); CUSUM onset in evidence. *(IsolationForest part is cuttable.)*
  - Check (human): `make test K=temporal` · read the printed GUL-014 uplift (≈ +18%) and the measured MDP-007 demand % for 12-01/12-02/12-03; any mismatch with ARCH §6.2 is in the report
  - Review: [r] A-13 · app/roles/base.py (clip, flag_quality product, pct, robust_sigma, output) + app/roles/temporal.py (registered 'temporal-1.0': robust MAD baseline, patterns on the newest obs only, s = 0.5·s_nf + 0.5·s_loss, CUSUM onset (only when a drift is present), IsolationForest outlier +0.05) + config.py CUSUM/IForest/MAD-floor constants + tests/test_temporal.py · GUL-014 +18.1 % (z 8.7) uplift + loss widening, s 0.747 (0.697 + IForest 0.05), c 0.85 · MDP-007 12-01 uplift + loss widening, not multi_cause · D: multi_cause only at 12-03 · A: JTR-002 billing_artifact · C: q 0.35 (GUL) / 0.5 (MDP), score unchanged · E: GUL cleared · T1 11 passed · T2 196 passed · T3 SKIP make test; substitute: R1 table for 8 DMAs + engine recompute (MDP 0.80 > GUL 0.60 > flat) · T4 short baseline (c 0.6, no forest), DMA without metrics (no output), flat DMA → no CUSUM claim (bug found + fixed) · uv/Python 3.12 + requirements.txt · approved 2025-12-04 by j-amil-l
- [x] **A-14** (commit pending, by owner) · R3 reports role — `app/roles/reports.py`
  - Deps: A-05, A-12 · Ref: ARCH §6.2 `REPORT_*`, §6.3 R3
  - Accept: Scenario B → DHN-003 **exactly 6 unique** (cluster {0001, 0002, 0003, 0008, 0010} + 5 singles), `s_reports = 1.0`; GUL-014 → 2 unique; window 6h at `as_of`. **Measure** the 0.8/0.7/0.6 sensitivity; if it differs from ARCH §6.6, update config + ARCH together and log under Decisions.
  - Check (human): `make test K=reports` · read the printed clusters for Scenario B (6 unique) and the measured 0.8/0.7/0.6 sensitivity
  - Review: [r] A-14 · app/roles/reports.py (registered 'reports-1.0': 6 h window from the view, dedup = explicit duplicate_of → TF-IDF char_wb 2–4 fitted on all windowed reports, cosine ≥ 0.8 within 30 min, transitive union-find per DMA; s = min(1, unique/6); c = min(0.7, 0.3 + 0.1·unique) × (1 − 0.5·review share); pattern report_cluster at s ≥ 0.5) + tests/test_reports.py · **measured with sklearn: Scenario B DHN-003 = exactly 6 unique** ({0001,0002,0003,0008,0010} + 0004/0005/0006/0007/0009), s 1.0, c 0.7; GUL-014 = 2 unique ({1001,1003},{1002}); MDP-007 0 in window · sensitivity 0.8→6, 0.7→6, 0.6→4, 0.5→3 (F3 fires across the range) · T1 16 passed · T2 216 passed (incl. B-04/B-05 merged) · T3 SKIP make test; substitute: printed clusters + sensitivity · T4 saturation (8 unique → s 1.0, c capped 0.7), hint≠landmark → degraded, duplicate_of to a report outside the window → not merged, window edges 23:10/00:00 · uv/Python 3.12 + requirements.txt · approved 2025-12-04 by j-amil-l

### P2 Complete (2:30–4:30)
- [x] **A-15** (commit pending, by owner) · R2 hydraulic role — `app/roles/hydraulic.py`
  - Deps: A-12 · Ref: ARCH §6.3 R2, §3.3
  - Accept: GUL-014 s ≈ 0.67 (open pressure event + WO-8831 age 13d + **SLA < 48h** term); MDP-007 pressure × 0.7 for demand; status-driven feed quality (stale 0.4, offline 0.25); meter_audit WOs ignored
  - Check (human): `make test K=hydraulic`: GUL ≈ 0.67, MDP demand discount applied, stale/offline quality factors
  - Review: [r] A-15 · app/roles/hydraulic.py (registered 'hydraulic-1.0': strongest pressure event by as_of with severity × open/half-life decay × 0.7 when consumption ≥ +5 %, oldest open suspected_leak/pressure_survey WO with age + SLA<48 h term, s = 0.6·pressure + 0.4·wo, pattern pressure_stress at pressure ≥ 0.3, c = 0.8 × status-driven feed quality, data_as_of = last_live_at) + config PRESSURE_STRESS_MIN + tests/test_hydraulic.py · **GUL-014 s 0.67** (PE-4401 open 0.6, WO-8831 13.4 d SLA 36 h → 0.775), c 0.8 · **MDP-007 s 0.228** (high event 20 h decayed × 0.7 demand +8.4 %, note 'low pressure may be demand-driven') · C: GUL c 0.32 (stale), MDP 0.20 (offline), score unchanged · E: WO-8831 closed drops out · meter_audit ignored, no sensor → q 0.5 · engine: role status = role health (fix) · T1 7 passed · T2 244 passed · T3 SKIP make test; substitute: live engine with 3 roles fresh + after C (confidences 0.33 / 0.40 as ARCH §6.6 pre-cap) · T4 event not started yet, 50 h decay, closed WO · uv/Python 3.12 + requirements.txt · approved 2025-12-04 by j-amil-l
- [x] **A-16** (commit pending, by owner) · R4 impact role — `app/roles/impact.py`
  - Deps: A-13 · Ref: ARCH §6.3 R4
  - Accept: weights 0.5/0.3/0.2 over est. loss, **critical sites** (clinic/school/hospital in the DMA or within 400 m) and population; GUL ≈ 0.59, MDP ≈ 0.86; q copies `q_temporal`; per-criterion contributions in evidence
  - Check (human): `make test K=impact`: GUL ≈ 0.59, MDP ≈ 0.86, per-criterion contributions present
  - Review: [r] A-16 · app/roles/impact.py (registered 'impact-1.0': s = 0.5·clip(excess_loss/100) + 0.3·critical + 0.2·clip(pop/60000); critical sites in the DMA or ≤ 400 m of its centroid (haversine), max weight + 0.1 per extra; c = 0.9 × q_temporal; per-criterion terms, site names + distances in evidence) + base.haversine_m + tests/test_impact.py · **GUL-014 0.596** (loss 0.186 + clinic 147 m & school 240 m 0.27 + pop 0.14) · **MDP-007 0.863** (loss 0.5 + school 129 m 0.18 + pop 0.183) · artifact excess < 0 → loss term 0 · C: c 0.315 / 0.45, score unchanged · impact excluded from confidence, scales priority (verified by disabling it) · T1 8 passed · T2 251 passed · T3 SKIP make test; substitute: 4-role engine → all roles ok, **GUL 0.5373 vs MDP 0.5372 (near-tie, see Decisions)** · T4 site of another DMA within 400 m counts, DMA with no sites, artifact day · uv/Python 3.12 + requirements.txt · approved 2025-12-04 by j-amil-l
- [x] **A-17** (auto-approved under owner delegation; commit pending) · Full fusion F1–F9 — `app/fusion/policy.py`
  - Deps: A-13..A-16 · Ref: ARCH §6.4–6.6
  - Accept: rule order as §6.5; `fusion_trace` + `fusion.rule_fired` logs; calibration table §6.6 holds within ±0.03; impact excluded from confidence; `evidence_frozen_at` set under F5
  - Check (human): `docker compose exec app python -m eval.calibration` prints a table matching ARCH §6.6 (±0.03) · `make test K=fusion`
  - Review: [x] A-17 · app/fusion/policy.py `decide()` = F1–F9 in §6.5 order (classify F1/F2/F7 → boost F4 → multiplier F6 → caps F3/F5 → always ≤ 0.9 → review F8) with caveats, evidence_frozen_at, disagreements, alternatives, human_decides, next steps; ranker F10 (owner decision: near-tie → larger lost volume); engine: unranked artifacts, fusion_event rows, fusion.rule_fired log + metric per rule; POLICY_VERSION policy-1.1; eval/calibration.py (each case on a fresh temp DB) + tests/test_fusion.py (16) · measured §6.6: MDP 0.537 #1 / GUL 0.537 #2 (F10), B DHN 0.108 conf 0.50 F3, C GUL 0.33 / MDP 0.35 F5, A JTR unranked F1, D multi_cause F7, E GUL 0.083 · T1 16 passed · T2 273 passed · T3 SKIP docker; substitute `python -m eval.calibration` table · T4 F1 vs uplift, F4 with degraded role, F5 offline vs stale, F6 role failure, F10 outside epsilon · ARCH §6.5/§6.6/§6.7 + AGENTS + TASKS updated to the measurements · uv/Python 3.12 + requirements.txt
- [x] **A-18** (auto-approved under owner delegation; commit pending) · Crew allocator + canonical snapshot — `app/fusion/crews.py`, `ranker.py::canonical_snapshot`
  - Deps: A-17 · Ref: ARCH §6.8, §16.2
  - Accept: crew limits respected (type, shift window, `max_jobs_per_shift`): CREW-N1 suggested for ≤ 2 items; overflow "waiting: no crew available"; canonical hash stable across runs
  - Check (human): `make test K="crews or canonical"` · queue shows `suggested_crew` on ≤ 2 items
  - Review: [x] A-18 · app/fusion/crews.py (next step → crew type; only available crews on shift at as_of; max_jobs_per_shift; overflow 'waiting: no crew available (<type>)'; crew_note says 'a human assigns'; crew_load helper) + ranker.canonical_snapshot (sha256; volatile keys dropped, items by DMA, set-like lists sorted, floats 4 dp) + engine: allocate after ranking, B-05 ensure_auto_cases called only for top items with a signal (A-side guard), case_id linked from open cases + tests/test_crews.py · real queue after B: MDP-007 + GUL-014 → CREW-N1 (2/2), DHN-003 → waiting · T1 6 passed · T2 279 passed · T3 SKIP docker; substitute: printed queue rows · T4 off-shift/busy crews, crew outside shift window, monitor items need no crew · uv/Python 3.12
- [x] **A-19** (auto-approved under owner delegation; commit pending) · Fallback + role toggles in engine — `app/fusion/fallback.py`, `app/engine.py`
  - Deps: A-17, B-02 (`state.is_disabled`) · Ref: ARCH §6.9, §7, F6
  - Accept: `intel` disabled → `mode=fallback`, all `review_required`, F1 still applied; `role:x` disabled → F6 caveat + confidence × 0.8; a role raising an exception → `role.failed` log + `unavailable`
  - Check (human): `curl -X POST -H "X-Admin-Token: $ADMIN_TOKEN" localhost:8000/api/v1/admin/fail/intel` → queue `mode=fallback`, all review; `fail/role:hydraulic` → F6 caveat; `restore` (or use the Ops page once B-15 exists)
  - Review: [x] A-19 · app/fusion/fallback.py (rule-based priority = 0.6·night-flow % over 7-row median + 0.25·open WO age + 0.15·critical site; F1 still applied; every item review_required, confidence 0.3, trace FALLBACK, policy fallback-1.0) + engine: fallback when `intel` disabled **or every role unavailable**, `fallback.activated` WARN log; no B-05 auto-cases in fallback (manual review only; open cases still linked) + tests/test_fallback.py · T1 8 passed · T2 287 passed · T3 SKIP docker; substitute: recompute with `disabled={"intel"}` on the seeded DB → MDP-007 + GUL-014 top 2, all review · T4 crashing role → `role.failed` + unavailable (normal mode); all roles crashing → fallback; toggle cleared → back to normal · test_engine no-roles test and the B-05 seam test updated (no-roles now means fallback; seam test replays the full Scenario E) · uv/Python 3.12
- [x] **A-20** (0a9d535) · Explanations EN / BN / Banglish — `app/fusion/explain.py`
  - Deps: A-17 · Ref: ARCH §6.10; CTX §8
  - Accept: `alert_en` and `alert_bn` always non-empty; `alert_banglish` non-empty unless cut (then `null`, never missing); all built only from evidence/caveats/next_step; every number traceable to a field; safe wording only ("suspected loss", "needs verification", "unusual pattern"; never "confirmed leak"/"theft"). *(Banglish is cuttable.)*
  - Check (human): `curl -s localhost:8000/api/v1/dma/DMA-GUL-014` → read `alert_en` and `alert_bn` aloud; every number appears in `evidence`; wording is safe
  - Review: [x] A-20 · app/fusion/explain.py (templates fill from evidence/caveats/next_step only; feed_delay_min added to evidence before the text is built so every number stays traceable; bn uses Bangla digits but keeps ids readable; no LLM) + engine fills the three alerts for every item, fallback included + tests/test_explain.py (25) + 2 engine integration tests · T1 27 passed · T2 315 passed · T3 SKIP docker; substitute: real engine on the seeded DB → GUL-014 alert_en reads "2 distinct citizen reports (3 received) in the last 6 h … Suspected loss: about 37.2 kL … Confidence is high (0.9)"; every number present in evidence; wording safe; bn in Bangla script with ৩৭.২ · T4 billing artifact / demand surge / multi_cause / stale feed / offline feed / critical site / reports / fallback clauses; a bare DMA produces no invented numbers · uv/Python 3.12 · approved 2025-12-04 by j-amil-l
- [x] **A-21** (e9da536) · Scenario replays A–E — `app/ingest/scenarios.py`
  - Deps: A-08, A-17, B-02 (`clock.advance_to`), B-05 (`sync_work_order`) · Ref: ARCH §3.5, §8.2
  - Accept: each replay idempotent (2nd run `unchanged`, no audit dupes); clock advances to the §3.5 table; C keeps metric `ts`; E closes CASE-WO-8831 via `system:wo_sync` with owner preserved; `scenario.replayed` log. *(D polish is cuttable.)*
  - Check (human): `make reset && make replay-b && make replay-b` → second run `unchanged` · `make replay-c` · `make replay-e` closes CASE-WO-8831 · UI matches DES §6
  - Review: [x] A-21 · app/ingest/scenarios.py (SCENARIOS table from the ARCH §3.5 times; every file goes through ingest_file with source='scenario_<x>'; the whole replay runs in one savepoint; the clock advances to max(as_of, scenario_as_of) after the data is written; scenario.replayed / clock.advanced logs; ReplayResult for the route and the CLI) + tests/test_scenarios.py (24) · T1 24 passed · T2 338 passed · T3 SKIP docker; substitute: replay table printed per scenario (accepted/unchanged/rejected + clock target) · T4 per-scenario idempotency (2nd run 0 accepted, all unchanged, 0 rejected, row counts unchanged), clock forward-only, C creates 0 metric rows and keeps the original ts, E closes CASE-WO-8831 via system:wo_sync with the owner preserved and no audit row on re-replay, E drops the GUL priority, **B→C == C→B canonical hash**, A unranks JTR-002, D gives MDP-007 multi_cause · uv/Python 3.12 · approved 2025-12-04 by j-amil-l

### P3 Harden (4:30–6:00)
- [ ] **A-22** · Consolidate ingest + observation + fusion tests (per-task tests already exist; add the cross-cutting ones) — `tests/test_ingest.py`, `test_observation.py`, `test_fusion.py`
  - Deps: A-07..A-19 · Ref: ARCH §16.2
  - Accept: invalid 6 rejects; idempotent replay; newest-obs cases; baseline exclusion; F6/fallback; no `auto_dispatch` key
  - Check (human): `make test` all green · the ARCH §16.2 list is covered (agent lists test → requirement)
  - Review: —
- [ ] **A-23** · Scenario + end-to-end flow tests — `tests/test_scenarios.py`
  - Deps: A-21 · Ref: ARCH §16.2; AGENTS §6
  - Accept: fresh top-2 = {MDP-007, GUL-014}; B; C; **B→C == C→B canonical hash**; E; A; D `multi_cause` only at 12-03; dedup = 6; flows 1 and 2 scripted
  - Check (human): `make test K=scenarios` green, including B→C == C→B and dedup = 6
  - Review: —
- [x] **A-24** (1515509) · Eval + calibration — `eval/calibration.py`, `eval_ground_truth.py`, `eval_holdout.py`
  - Deps: A-17 · Ref: ARCH §6.6, §16.2
  - Accept: `python -m eval.run_all` writes **`eval/RESULTS.md`** (committed; deliverable #4) with all of the following, plus the config/policy versions used. Calibration **measures** and prints the §6.6 table (priority, confidence, patterns, ranks) and the dedup sensitivity; any difference → update config + ARCH §6.6 together + a Decisions entry; ground-truth precision/recall table; **per-role evidence** (for each DMA: which role fired which pattern, with its numbers, showing all 4 roles affect rank); holdout on a temp DB copy flags BRD-005, not UTT-011. *(Holdout is cuttable; RESULTS.md is not.)*
  - Check (human): `docker compose exec app python -m eval.run_all` → open `eval/RESULTS.md`; compare its calibration table to ARCH §6.6 and check that all 4 roles appear in the per-role evidence
  - Review: [x] A-24 · eval/run_all.py (5 sections: §6.6 calibration, per-role pattern evidence, dedup sensitivity, ground-truth precision/recall, holdout) + eval/RESULTS.md (committed, generated by `python -m eval.run_all --write`) + tests/test_eval.py (11) · T1 11 passed · T2 349 passed · T3 SKIP docker; substitute: `python -m eval.run_all --write` on the local env → RESULTS.md regenerated and read back; the calibration table matches ARCH §6.6 line for line; all 4 roles appear in the per-role evidence table with their version strings · T4 the roles/fusion never read the ground truth (a test asserts `app/roles` and `app/fusion` never mention ground_truth or metrics_eval); the holdout never reaches the production observation view (`include_holdout=False` by default); the negative control UTT-011 stays out of the top 3 · **Measured: precision 1.0 / recall 1.0 over the items with a real signal (priority ≥ 0.2); 0.5 / 1.0 over every item with priority > 0 (the 2 extra items carry no evidence-role signal and are review_required); dedup 6 unique at the configured 0.8 (3 at 0.5, 4 at 0.6, 6 at 0.7/0.8/0.9); holdout flags BRD-005 at rank 3 (priority 0.419)** · uv/Python 3.12 · approved 2025-12-04 by j-amil-l
- [x] **A-25** (2594953) · Data note — `docs/DATA_NOTE.md`
  - Deps: A-09, A-24 · Ref: CTX §12.8
  - Accept: generation method + seed, labels, assumptions (status-driven freshness, clock, holdout fill rule), quirks handled, **schema extensions** (added columns/tables beyond `schemas/*.json`: `source`, `language_raw`/`language_detected`, `dma_source`, `cluster_id`, `needs_review`, `dma_status`, `sensor_feed`, `metrics_eval`, the `unchanged` count), limitations, false-positive cases (billing, demand), out-of-scope items (CTX §6)
  - Check (human): read `docs/DATA_NOTE.md` against CTX §12.8 (method, labels, assumptions, limitations, false positives)
  - Review: [x] A-25 · docs/DATA_NOTE.md (11 sections: what we load, the synthetic baseline method, the schema extensions column by column + table by table, the assumptions, the quirks + the 6 invalid_ingest reject reasons, the holdout fill rule, the ground-truth boundary, the limitations, the false-positive and false-negative tables, the out-of-scope list, where to look) · T1 SKIP (a document has no unit test; the numbers in it are checked against the code instead) · T2 375 passed · T3 SKIP docker; substitute: every figure in the note was re-measured against the running code and read back · T4 the false-positive table was verified scenario by scenario (A → F1 unranked, priority 0.0027, meter audit; B → F3 rank 3, priority 0.1076, confidence capped at 0.5, "verify on site"; D → F7 multi_cause); the holdout row was measured (+67.2 % night flow, excess loss 142.7 kL, priority 0.419, rank 3) · uv/Python 3.12 · approved 2025-12-04 by j-amil-l

### Requests to B
<!-- Agent A appends: - [ ] (A→B) what is needed · why · by which sync -->
- [x] (A→B) [resolved in bb62550, verified by A] **B-02 `app/clock.py`: resolve the DB path at call time and accept an optional connection** (`as_of(conn=None)`, `advance_to(ts, conn=None)`, `reset(conn=None)`). Why: `_DB_PATH` is frozen at import, so per-test `DB_PATH` isolation (tests/conftest.py) can't redirect it: locally it writes `/var/lib/neurahack`, and in the container tests would move the **live** demo DB's clock. Replays (A-21) also advance the clock inside an open ingest transaction; a second connection risks "database is locked". Suggest `from app.db.conn import db_path` (or read `os.environ["DB_PATH"]` per call). · by S0
- [x] (A→B) [resolved in bb62550, verified by A] **B-01 `Dockerfile`: `COPY tests/ ./tests/` and `COPY eval/ ./eval/`** (or mount them). Why: `make test` runs `pytest` inside the container, but the image has no tests, so it runs nothing; A-24 needs `python -m eval.run_all` in the container. · by S0
- [x] (A→B) [resolved in bb62550, verified by A] **B-02 `/health`: `admin_token` should be `"ok"` (not `"set"`)** to match `AdminTokenState` in `app/contracts.py`. · by S0
- [ ] (A→B) **`app/main.py` `on_startup()` must run the ARCH §14.3 sequence** (A-10 is ready): `c = connect(); init_db(c)` → admin-token check → `if config.SEED_ON_START: seed_if_empty(c)` (`app.ingest.seed`) → `engine.recompute("startup", conn=c)` → `c.close()`. Why: today the app **fails to boot on a fresh DB** (`no such table: system_state`), never seeds, and never computes a snapshot. Verified by A: manual sequence on a fresh DB → seed.completed (all counts), 4 cases, snapshot 1, /health 200. · **urgent, by S1**
- [ ] (A→B) **[URGENT, also breaks B-07] B-06 `app/routes/queue.py`: `current_snapshot()` must return `app.engine.current()`** (B-07 `/health` and the version-header middleware use it too: verified after a real recompute → `/health` 503 'starting', `X-Snapshot-Version: 0`, so the Docker health check never turns healthy) (it already returns the B-04 fixture when `ENGINE_FIXTURE` is set). Why: it only reads `fixtures.current()`, so `/api/v1/queue` stays **503 even after a real recompute** (verified: engine snapshot 1 with 8 items, route → 503). · by S1
- [ ] (A→B) **B-06 `app/routes/dma.py`: return `app.engine.dma_detail(dma_id)`** (precomputed in memory: 32-point series, baseline, 4 role outputs, case), falling back to the DB-built stub only when it's None. Why: today the route opens a DB connection per request and returns `series=[]`, `role_outputs=[]`, `assessment=None` (verified), and it's 10 % of the load test (ARCH §13). · by S1
- [x] (A→B) [resolved in f06617b, verified by A: Scenario E closes CASE-WO-8831 via system:wo_sync] **B-05 first after B-02**: A-10 needs `seed_cases(conn)` and A-21 needs `sync_work_order(conn, wo_id, update)` (payload in Contract log). · by S1

- [x] (A→B) [resolved in cb0db09: clean track-b suite 200 passed, verified by A] **[BLOCKING MERGE] B-08/B-09: register the new routers in `app/main.py`** (`app.include_router(ingest_routes.router, prefix="/api/v1")` and the cases router). Why: on a clean `origin/track-b` checkout **B's own tests fail 5/6** (`tests/test_ingest_routes.py`, `tests/test_case_routes.py` → 405/404) because `/api/v1/ingest/upload` and the case routes don't exist in the app. A merged B-08/B-09 into track-a, saw the red tests and **backed the merge out**; will re-merge once green. · by S1
- [ ] (A→B) **B-08 `app/routes/ingest.py`: pass the original name and recompute**: `ingest_file(temp_path, "upload", display_name=filename)` (new optional keyword, A-15 alignment) so `ingest_run`, reject rows and logs show `invalid_ingest.csv`, not `tmpXXXX.csv`; run it with `run_in_threadpool` (it's blocking, the route is `async`); after a successful ingest call `engine.recompute("ingest")` (ARCH §4 step 2) so the queue reflects the upload. · by S1
- [ ] (A→B) **B-05 `ensure_auto_cases`: skip items without a signal** (e.g. `next_step` starting with "No unusual pattern" or priority 0). Why: it opens a case for whatever is in the top 3, so a flat DMA at #3 would get a pointless case. A already filters on its side when calling it (engine `_link_cases`), so this is a robustness fix, not blocking. · by S2
---

## Track B · Platform and Experience (`raahimanowar`)

### P0 Setup (0:00–0:45)
- [x] **B-01** · Repo skeleton + Docker — `Dockerfile`, `docker-compose.yml`, `Makefile`, `requirements.txt`, `.env.example`, `.gitignore`, `.gitattributes`, `.dockerignore`
  - Deps: — · Ref: ARCH §14
  - Accept: `make up` builds; container runs as non-root; Data_Pack mounted `:ro`; `make env` generates tokens (openssl → python → urandom chain); `make test K=<pattern>` filter; LF enforced
  - Check (human): fresh clone → `make up` → `docker compose ps` healthy · `docker compose exec app id` is not root · `git status` shows no `.env` · `make test K=x` filter works
  - Review: T1 PASS (`python -m pytest tests/test_setup.py -q` → 10 passed); T2 PASS (`python -m pytest -q` → 10 passed); T4 PASS (unknown route → clean 404; `make env` guard static check; `docker compose config -q` fails without `.env` as designed, passes with one). T3 SKIP — `make` is not installed on this host and the Docker daemon is stopped, so `make up` / `docker compose ps healthy` / `docker compose exec app id` could not be run. Waiting for owner to run the Check (human) line.
  - Approved by owner 2026-12-04 · last task commit `51ac64c`
- [x] **B-02** · App shell — `app/main.py`, `config.py`, `clock.py`, `state.py`, `logging.py`, `metrics.py`
  - Deps: B-01 · Ref: ARCH §3.2, §7, §12; PLAN §3.2
  - Accept: JSON logs with PII redaction (phone/email masked, tested); clock forward-only + persisted in `system_state`; `state.is_disabled()`; metric objects registered; StaticFiles serves `web/`
  - Check (human): `make logs` shows JSON lines · `make test K="redact or clock"`: phone/email masked, clock forward-only
  - Review: T1 PASS (`python -m pytest tests/test_shell.py -q` → 8 passed); T2 PASS (`python -m pytest -q` → 18 passed); T4 PASS (`python -m pytest -q -k "redact or clock"` → 3 passed: PII masked, backwards clock rejected, unknown toggle rejected). T3 SKIP by agent — `make` unavailable and Docker daemon stopped; owner ran the live check on 2026-12-04 and approved.
  - Approved by owner 2026-12-04 · last task commit `83a77c6`
- [x] **B-03** · Vendor assets + web shell — `scripts/vendor_assets.sh`, `web/vendor/**`, `web/css/tokens.css`, `app.css`, three page shells, `web/js/api.js`
  - Deps: B-01 · Ref: ARCH §14.4; DES §2, §3, §7
  - Accept: Alpine, MapLibre, Inter, JetBrains Mono, Noto Sans Bengali committed with `SOURCES.md` (versions, sha256, licenses); pages load with no network; Bangla test string renders
  - Check (human): open `/`, `/ingest.html`, `/ops.html` with the network off (DevTools offline) → render fine, Bangla test string correct · `SOURCES.md` lists versions + sha256
  - Review: T1 PASS (`python -m pytest tests/test_web_shell.py -q` → 6 passed); T2 PASS (`python -m pytest -q` → 24 passed); T4 PASS (`python -m pytest -q -k "vendor or shell"` → 14 passed: checksums, no CDN, Bangla string, local paths). T3 SKIP by agent — browser/offline check requires the live container; `make` unavailable and Docker daemon stopped. Static serving was exercised with FastAPI TestClient in T1; owner ran the offline browser check and approved.
  - Approved by owner 2026-12-04 · single end-of-task commit on `track-b` (see `git log`)
- [x] **B-04** · Snapshot fixtures — `tests/fixtures/snapshot_{fresh,b,c,fallback}.json`, `ENGINE_FIXTURE` dev flag
  - Deps: A-02 · Ref: ARCH §6.6, §6.7; PLAN §3.4
  - Accept: fixtures validate against `QueueSnapshot`; the Command shell renders them
  - Check (human): `ENGINE_FIXTURE=c make up` → Command shell renders the C fixture
  - Review: T1 PASS (`python -m pytest tests/test_fixtures.py -q` → 6 passed); T2 PASS (`python -m pytest -q --deselect tests/test_detect.py::test_detect_covers_every_pack_file` → 177 passed, 1 deselected); T4 PASS (unknown fixture name rejected; fallback has no `auto_dispatch`). T3 SKIP by agent — live `ENGINE_FIXTURE=c make up` browser check needs Docker/make, unavailable; owner approved. Wiring into `engine.current()` awaits A-12 (`app/engine.py` is A-owned and not present); `app/fixtures.current()` is ready for it.
  - Approved by owner 2026-12-04 · single end-of-task commit on `track-b` (see `git log`)

### P1 Core (0:45–2:30)
- [x] **B-05** · Cases module — `app/cases/states.py`, `service.py`, `wo_sync.py`
  - Deps: A-01, A-02 · Ref: ARCH §8.1, §8.2; PLAN §3.2
  - Accept: valid transitions only; audit row per transition + `case.transition` log; resolution code required on resolved/closed; `seed_cases` creates the 4 `CASE-WO-*`; `sync_work_order` idempotent; `ensure_auto_cases` top-3, one open case per DMA. **Deliver `seed_cases` early: A-10 depends on it.**
  - Check (human): `make test K=cases`: transitions, audit, resolution code, `seed_cases` = 4, idempotent `sync_work_order`
  - Review: T1 PASS (`python -m pytest tests/test_cases.py -q` → 4 passed); T2 PASS (`python -m pytest -q --deselect tests/test_detect.py::test_detect_covers_every_pack_file` → 181 passed, 1 deselected); T4 PASS (invalid transition, wrong role, missing resolution code rejected; re-replay adds no audit row). T3 SKIP by agent — `make`/Docker unavailable; owner approved. Functions accept `conn`, never commit, and use `clock.as_of(conn)`, so they join A's ingest transaction.
  - Approved by owner 2026-12-04 · single end-of-task commit on `track-b` (see `git log`)
- [x] **B-06** · Read routes — `app/routes/queue.py`, `dma.py`, `map.py`, `system.py` + header middleware
  - Deps: B-02, A-12 (or fixtures) · Ref: ARCH §10
  - Accept: `/api/v1/queue`, `/dma/{id}`, `/map` (**2 real polygons from `geom_json` + 6 `approx` centroid points**), `/system` served from memory; `X-Policy-Version` + `X-Snapshot-Version` on every response; clean error JSON
  - Check (human): `curl -i localhost:8000/api/v1/queue` shows `X-Policy-Version` + `X-Snapshot-Version`; `/map` has 2 Polygon + 6 Point features; `/dma/DMA-GUL-014`, `/system` return JSON
  - Review: T1 PASS (`python -m pytest tests/test_api.py -q` → 7 passed); T2 PASS (`python -m pytest -q --deselect tests/test_detect.py::test_detect_covers_every_pack_file` → 188 passed, 1 deselected); T4 PASS (unknown DMA → clean 404, no snapshot → clean 503, no stack traces). T3 SKIP by agent — curl/live stack not run (Docker daemon stopped); owner approved. Snapshot source is B-04's fixture until A-12's engine is merged into this branch.
  - Approved by owner 2026-12-04 · single end-of-task commit on `track-b` (see `git log`)
- [x] **B-07** · Health + metrics — `/health`, `/metrics`
  - Deps: B-02, A-12 · Ref: ARCH §10, §12
  - Accept: `/health` 503 until the first snapshot, then 200 with DB, seed, `as_of`, roles, mode, versions, admin-token state; compose healthcheck goes healthy; save a sample `/health` response and a `/metrics` excerpt for `docs/OBSERVABILITY.md`
  - Check (human): `curl -i /health` → 503 before the first snapshot, 200 after · `docker compose ps` healthy · `/metrics` lists the ARCH §12 names
  - Review: T1 PASS (`python -m pytest tests/test_health.py -q` → 5 passed); T2 PASS (`python -m pytest -q --deselect tests/test_detect.py::test_detect_covers_every_pack_file` → 193 passed, 1 deselected); T4 PASS (no snapshot → 503, DB error → 503 with no traceback, degraded roles still 200). T3 SKIP by agent — live `docker compose ps healthy` not run (Docker daemon stopped); owner approved. Sample `/health` and `/metrics` excerpts saved in `docs/OBSERVABILITY.md`; its Resilience section remains for B-19.
  - Approved by owner 2026-12-04 · single end-of-task commit on `track-b` (see `git log`)
- [x] **B-08** · Ingest routes — `app/routes/ingest.py`
  - Deps: A-04 (`ingest_file`) · Ref: ARCH §10, §5.1
  - Accept: upload ≤ 5 MB, `.csv`/`.json` only; returns `{entity, accepted, unchanged, rejected, warnings, rejects[]}`; runs + rejects listing
  - Check (human): `curl -F file=@Data_Pack/Data_Pack/samples/invalid_ingest.csv localhost:8000/api/v1/ingest/upload` → 6 rejects · a 6 MB file is refused
  - Review: T1 PASS (`python -m pytest tests/test_ingest_routes.py -q` → 3 passed); T2 PASS (`python -m pytest -q --deselect tests/test_detect.py::test_detect_covers_every_pack_file` → 199 passed, 1 deselected); T4 PASS (bad extension → 415, >5 MB → 413, unknown run → 404). T3 SKIP by agent — live curl not run (Docker daemon stopped); owner approved.
  - Approved by owner 2026-12-04 · single end-of-task commit on `track-b` (see `git log`)
- [x] **B-09** · Case routes + audit export — `app/routes/cases.py`
  - Deps: B-05 · Ref: ARCH §8, §10
  - Accept: list/get/transition with body `{to, actor, actor_role, note, resolution_code?, assignee?}`; role permissions per ARCH §8.1 (403 otherwise); `audit` JSON + `audit.csv` include `actor` + `actor_role`; invalid transition → 409 with a clear message
  - Check (human): transition CASE-WO-8831 new→assigned as `coordinator` (ok), new→closed (409), acknowledge as `nrw_analyst` (403) via curl · open `audit.csv` and see actor + role
  - Review: T1 PASS (`python -m pytest tests/test_case_routes.py -q` → 3 passed); T2 PASS (`python -m pytest -q --deselect tests/test_detect.py::test_detect_covers_every_pack_file` → 199 passed, 1 deselected); T4 PASS (invalid state → 409, wrong role → 403, unknown case → 404). T3 SKIP by agent — live curl not run (Docker daemon stopped); owner approved.
  - Approved by owner 2026-12-04 · single end-of-task commit on `track-b` (see `git log`)
- [r] **B-12** · Command page — `web/index.html`, `web/js/command.js`
  - Deps: B-03, B-04, B-06 · Ref: DES §4, §5.1, §6
  - Accept: status strip with `as_of`; queue rows with 4-segment factor bars (hatched when degraded), pattern chips, confidence meter; unranked artifacts list; case card with sent to / owner / next step / status, disagreements, alternatives, "Human decides", EN/বাংলা/Banglish toggle (Banglish hidden when `null`); polling every 3s
  - Check (human): open `/` with `ENGINE_FIXTURE=b` and `=c` → compare against DES §4 + §6 (factor bars, hatching, chips, card rows, alert toggle, status strip)
  - Review: T1 PASS (`python -m pytest tests/test_command_ui.py -q` → 7 passed); T2 PASS (`python -m pytest -q --deselect tests/test_detect.py::test_detect_covers_every_pack_file` → 214 passed, 1 deselected); T3 PASS on a local uvicorn with `ENGINE_FIXTURE=c` in a browser: queue, hatched stale badges, review chips, case card, alert toggle render. T3 first found the page **blank** (Alpine started before `command.js` defined `commandApp`); fixed by loading the component script first, with a regression test. T4 PASS (no CDN links, no `auto_dispatch`). Map pane is a placeholder until B-14; the UI is restyled to the `frontend-ui` design in B-12b/B-14.

### P2 Complete (2:30–4:30)
- [r] **B-10** · Admin routes + token rules — `app/routes/admin.py`
  - Deps: B-02, A-19 · Ref: ARCH §7
  - Accept: `fail/intel`, `fail/role:<x>`, `restore`, `reset`; unset token → 503 "admin disabled"; `change-me` → WARN `admin.insecure_token`; `admin.toggle` log. *(`fail/db_readonly` is stretch, cuttable.)*
  - Check (human): admin call without the token → 503 or 401 as specified · with the token → toggle works and `admin.toggle` is logged · `change-me` token → WARN at start
  - Review: `app/routes/admin.py` (`fail/{target}`, `restore`, `reset`; token via `hmac.compare_digest`; unset → 503 "admin disabled: set ADMIN_TOKEN", wrong/missing → 401; unknown target → 404; each toggle → `admin.toggle` log + recompute) + `fail/db_readonly` stretch done as a middleware (writes 503 "read-only, retry later", reads and admin paths still served) + startup WARN `admin.disabled` / `admin.insecure_token`. T1 PASS (`pytest tests/test_admin.py` → 11 passed); T2 PASS (225 passed, 1 deselected: macOS `._*` files in the local Data_Pack, fixed on track-a); T3 PASS live on track-b + origin/track-a merged locally: no token → 401, `fail/role:hydraulic` → roles show hydraulic `unavailable` + caveat, `restore`, `reset` → seeded state; T4 PASS (unset token 503, unknown target 404, read-only blocks writes). `fail/intel` sets the toggle; the fallback ranker itself is A-19 (engine reads `state.is_disabled("intel")`).
- [r] **B-11** · Scenario + clock routes + CLI — `app/routes/scenarios.py`, `clock.py`, `app/cli.py`
  - Deps: A-21, A-10 · Ref: ARCH §10, §5.1, §14.2
  - Accept: `POST /api/v1/scenarios/{a..e}/replay`; `GET/POST /api/v1/clock` (forward-only); CLI `ingest | replay | reset | clock` is an **HTTP client** to the running app (`APP_URL`, admin token from env; `ingest` uploads via `/api/v1/ingest/upload`), never in-process; after `make replay-b` the UI shows the new snapshot without a restart
  - Check (human): `make replay-b` while the UI is open → the queue updates without a restart · `make clock` refuses to go backwards
  - Review: `app/routes/scenarios.py` (`POST /scenarios/{a..e}/replay` → `runtime.replay` → A-21 `replay()` + recompute; 404 unknown, 503 until A-21 is deployed), `app/routes/clock.py` (`GET/POST /clock`, forward-only → 409, naive time → 422, `clock.advanced` log + recompute), `app/cli.py` (HTTP client only: `ingest | replay | reset | clock | health`, `APP_URL`, admin token from env, exit 3 when unreachable), `make clock T=<iso>`. T1 PASS (CLI tests in `tests/test_admin.py`: requests go over HTTP with the token only on reset; the CLI source imports no ingest/engine code); T2 PASS (225 passed); T3 PARTIAL live: `python -m app.cli ingest invalid_ingest.csv` → 6 coded rejects, `clock` backwards → refused; `make replay-b` updating the UI waits for A-21 (route answers 503 until then); T4 PASS (unknown scenario 404, backwards clock 409, unreachable server exit 3).
- [ ] **B-13** · Ingest page — `web/ingest.html`, `web/js/ingest.js`
  - Deps: B-08, B-11 · Ref: DES §5.2
  - Accept: drop zone; detected entity + counts incl. `unchanged`; reject table with codes; warnings; replay buttons with the clock change; ingest log; toast with link back
  - Check (human): drop `invalid_ingest.csv` → reject table with codes; click Replay B → toast + link; ingest log entry
  - Review: —
- [ ] **B-14** · Map — `web/js/map.js`
  - Deps: B-06 (`/map`), B-03 · Ref: DES §4 Map; ARCH §14.4
  - Accept: offline style (background only), 2 polygons + 6 `approx` circles, rank-band fill, hatch via `addImage`, HTML-marker labels; click selects the queue item. *(Cuttable.)*
  - Check (human): network off → map renders polygons + `approx` circles, hatching on degraded DMAs; clicking selects the queue row
  - Review: —
- [ ] **B-15** · Ops page — `web/ops.html`, `web/js/ops.js`
  - Deps: B-07, B-10 · Ref: DES §5.3
  - Accept: health cards; role/intel toggles, restore, reset (token entered once per session); fallback banner + `Roles 3/4` visible on Command after toggling; load-test summary panel
  - Check (human): on Ops: disable hydraulic → Command shows `Roles 3/4`; disable intel → fallback banner; restore; reset
  - Review: —
- [ ] **B-12b** · Case actions + audit UI (extends B-12)
  - Deps: B-09 · Ref: DES §4 Case card, Audit timeline
  - Accept: **"Acting as" switcher** (Coordinator · Crew lead · NRW analyst + synthetic name) in the status strip; only next-state buttons valid for the state **and** the role; resolution-code select limited to the role's codes; audit timeline shows actor + role; CSV link; E closure shows `system:wo_sync`
  - Check (human): as Coordinator assign → switch to Crew lead: acknowledge → start → resolve (code) → switch to Coordinator: close; buttons change with the role; the audit timeline and CSV show each actor + role
  - Review: —

### P3 Harden (4:30–6:00)
- [ ] **B-16** · Load test — `loadtest/run.py`, `docs/LOADTEST.md`, `loadtest/results/results.json`
  - Deps: B-06, A-17 · Ref: ARCH §13
  - Accept: 10/20/50 concurrency × 30s, 90% queue / 10% dma; p50/p95/p99, RPS, error % per level; p95 < 300 ms target reported honestly; bonus run with fallback on; final `results.json` committed with `git add -f`
  - Check (human): `make loadtest` → read the `docs/LOADTEST.md` table (p50/p95/p99, RPS, errors per level)
  - Review: —
- [ ] **B-17** · Prometheus/Grafana profile — `ops/prometheus.yml`, `ops/grafana/provisioning/**`
  - Deps: B-07 · Ref: ARCH §12
  - Accept: `make observe` → Grafana dashboard with latency, ingest, roles, rules, degraded feeds. *(First to cut.)*
  - Check (human): `make observe` → Grafana at :3000 shows live panels
  - Review: —
- [ ] **B-18** · Consolidate API + case tests (per-task tests already exist) — `tests/test_cases.py`, `tests/test_api.py`
  - Deps: B-09, B-10 · Ref: ARCH §16.2
  - Accept: transitions + audit; idempotent `sync_work_order`; admin token rules; headers present; `/health` 503 → 200
  - Check (human): `make test K="api or cases"` green
  - Review: —
- [ ] **B-19** · Docs — `README.md`, `docs/RESPONSIBLE_DESIGN.md`, `docs/OBSERVABILITY.md`, `docs/DEMO_SCRIPT.md`, `docs/architecture.png`
  - Deps: most tasks · Ref: CTX §13; ARCH §2, §16.1
  - Accept: README (prereqs, `make up` + raw commands incl. Windows, data load, health check, replays, tests, load test; **links to every deliverable artifact in CTX §13.1**, incl. `eval/RESULTS.md`; limitations + out-of-scope items); RESPONSIBLE_DESIGN (human review boundaries, role permissions, no auto-dispatch, false positives, wording; A adds the fusion paragraph); **`docs/OBSERVABILITY.md`** (sample `/health`, `/metrics` excerpt, real JSON log lines for ingest/fusion/case/fallback/role events with redaction visible, and a Resilience section: trigger + log excerpt + screenshot per demoed failure); DEMO_SCRIPT for flows 1 and 2 (with the role switch: coordinator assigns, crew lead acknowledges/resolves, NRW analyst closes the false positive) + B, C, B+C + resilience; architecture diagram exported from ARCH §2
  - Check (human): follow README step by step on a clean clone · every CTX §13.1 artifact link opens · read DEMO_SCRIPT, RESPONSIBLE_DESIGN, OBSERVABILITY
  - Review: —

### Requests to A
<!-- Agent B appends: - [ ] (B→A) what is needed · why · by which sync -->

---

## P4 Ship (6:00–7:00) · both

- [ ] **J-01** · Clean-machine run: fresh clone → `make up` → `/health` ready → `make test` green (B drives, A verifies)
- [ ] **J-02** · Rehearse flow 1 (GUL-014) and flow 2 (DHN-003) end to end (A narrates intelligence, B drives the UI)
- [ ] **J-03** · Rehearse B, C, and B+C after `make reset`; check against DES §6
- [ ] **J-04** · Resilience demo: invalid upload, role down, fallback, (DB read-only if built)
- [ ] **J-05** · Final integration of both branches into `main`, tag `v1.0` on `main`. Final sweep: banned-word grep, `.env`/DB not committed, load-test results + all docs committed, tag `v1.0`

---

## Contract log
<!-- Append: - <time> · CONTRACT: <change> · by A/B · acked by the other: yes/no -->
- 2025-12-04 · CONTRACT (A-02 draft): beyond PLAN §3.3 adds `SeriesPoint`, `TransitionRequest`, `FeedState`, `CrewCapacity`, and on `FusedAssessment` the additive fields `human_decides` (DESIGN case card) and `crew_note` ("waiting: no crew available") · by A · acked by B: pending (S0 review)
- 2025-12-04 · CONTRACT (A-01 schema): case table is named `cases` (not `case`, an SQL keyword); ARCH §8–9 to be updated at S0. Also: `UNIQUE INDEX ux_cases_one_open_per_dma` enforces one open case per DMA in the DB, and `case_audit.from_state` is NULL on the creation row · by A · acked by B: pending (S0 review)
- 2025-12-04 · CONTRACT (A-08 → B-05 info): `upsert` calls `sync_work_order(conn, wo_id, update)` with `update = {status, closed_at, resolution_code, notes, previous_status}` (only fields present in the update file), inside the ingest savepoint; it must be idempotent and must not commit · by A · acked by B: pending (S0 review)
- 2025-12-04 · CONTRACT (additive, A-15 alignment): `ingest_file(path, source, conn=None, *, display_name=None)`; the name recorded in ingest_run / rejects / logs, path parts dropped. Existing calls unchanged · by A · acked by B: pending

## Decisions
<!-- Append decisions made during the build that aren't in the docs yet: - <time> · <decision> · <who> -->
- 2026-12-04 · B: new `app/runtime.py` bridge (B-owned) between the platform and A's `app.engine` / `app.ingest.seed` / `app.ingest.scenarios`, resolved per call so the API works on any merge state. Startup now runs ARCH §14.3 (init_db → token check → seed_if_empty → recompute); `/queue`, `/health` and the version headers serve `engine.current()`; `/dma/{id}` serves `engine.dma_detail()` from memory; uploads keep the original file name (staged in a private temp dir, no new `ingest_file` keyword needed), run in a worker thread and trigger a recompute; case transitions trigger a recompute; top-3 auto-cases (`ensure_auto_cases`) are opened by the runtime after each normal-mode recompute. Answers A's requests: startup sequence, queue → engine.current(), dma → engine.dma_detail(), upload name/threadpool/recompute · B
- 2025-12-04 · A-21/A-24: the observation view keeps excluding `source='holdout'` rows by default; `include_holdout=True` (build_view / engine.recompute) exists only for the offline harness, so the holdout self-test can never influence production · A
- 2025-12-04 · Owner delegated approvals ("no need to ask for approval"): A proceeds task → test round → next task, marking tasks `[x]` as auto-approved; commits stay with the owner (commit blocks per task). A-17: E's acceptance wording changed from 'GUL rank drops' to 'priority drops ≈ 85 %' in ARCH/AGENTS/TASKS: measured, GUL stays #2 because the other DMAs are near 0. F5 also sets review_required (per §3.4) · A
- 2025-12-04 · **Owner decision (j-amil-l): near-ties are broken by lost volume.** New rule F10 in the ranker: priorities within 0.01 → larger estimated excess loss ranks first, recorded in fusion_trace. Implemented in A-17 with config + ARCH §6.5/§6.6 updated in the same change; POLICY_VERSION bumped · A
- 2025-12-04 · A-19: fallback also triggers when every role is unavailable (not only on the `intel` toggle), matching brief §10 "model service unavailable"; in fallback no auto-case is opened (rule-based order is a manual-review aid only) · A
- 2025-12-04 · **A-16 measured, owner decision needed for A-17/A-18:** with all 4 roles, fresh GUL-014 = 0.5373 vs MDP-007 = 0.5372, a near-tie decided by 0.0001 (cause: IsolationForest +0.05 on GUL temporal, which ARCH §6.6 omitted). Options: **(a, recommended)** ranker tie-break: priorities within 0.01 → larger estimated lost volume first (MDP 150 vs GUL 37 kL/d), recorded in fusion_trace as a ranking factor → MDP #1, GUL #2 (matches the brief's card); keeps the ML contribution in rank. (b) make IForest evidence-only (no +0.05) → GUL ≈ 0.516, matches §6.6, but ML no longer moves rank. Either way update config + ARCH §6.6 together (shared doc) · A
- 2025-12-04 · Sync: B-08 (1efe688) and B-09 (a922f03) marked approved on track-b, but their routers aren't registered in main.py → B's own route tests fail 5/6 on a clean track-b. A merged them, then backed the merge out to keep track-a green (no B file edited); re-merge once fixed. Also untracked 4 `app/nlp/__pycache__/*.pyc` files that A's A-05 commit (835cf70) added before .gitignore covered bytecode (spread to main/track-b; they disappear there after the next integration) · A
- 2025-12-04 · A-15: engine role status now means role health (unavailable = no output, degraded = some DMAs without output, ok = all DMAs) rather than input quality; per-DMA input quality stays in each DMA's factor. Otherwise hydraulic would always look 'degraded' because 5 DMAs have no pressure sensor (q 0.5) · A
- 2025-12-04 · Synced B-07 (6133e16, approved) into track-a, no B file edited, 235 tests pass. Verified: with a real engine snapshot, B's `/health` stays 503 and headers show snapshot 0, because every route reads `queue.current_snapshot()` (fixtures only) → request upgraded to URGENT · A
- 2025-12-04 · **Team decision needed (raised by A):** new branch `origin/frontend-ui` (a4ae9af, author Sabiha Ferdousi Saba, not in PLAN §1/§5) adds a Next.js/React/TS/Tailwind app + `scripts/build_ui_dataset.py` (1,278 lines) that re-implements ingest, baseline, all 4 roles and fusion offline into `data/ui_dataset.json`; the UI never calls `/api/v1` and recomputes fusion in the browser (`lib/fusion.ts`). Conflicts with AGENTS.md §2 (no npm/React/Tailwind; UI only calls the API) and ARCH §6 (one fusion in app/fusion). Not merged into track-a/track-b/main. Options: (a) keep it out; (b) reuse only its visual components inside B's static UI; (c) adopt it as the UI but rewire it to `/api/v1` and delete its own pipeline + fusion · A
- 2025-12-04 · Synced B-06 (6f63d5f, approved) into track-a, no B file edited, 230 tests pass. Found by A with B's real app after a real recompute: `/api/v1/queue` → 503 and `/api/v1/dma/{id}` → empty series/role outputs, because B-06 was written before A-12 reached track-b; plus startup still doesn't init/seed/recompute → 3 requests to B (startup sequence, queue → engine.current(), dma → engine.dma_detail()) · A
- 2025-12-04 · A-14 measured vs ARCH §6.6 dedup sensitivity: 0.8 → 6 (matches), **0.7 → 6** (ARCH says 5; that line came from a plain-Python estimate), 0.6 → 4, 0.5 → 3. Configured 0.8 unchanged; F3 (needs ≥ 3) fires across 0.5–0.8. **Proposed ARCH §6.6 edit (shared doc):** '0.8 → 6, 0.7 → 6, 0.6 → 4, 0.5 → 3'. R3 confidence uses the share of a DMA's reports whose location needed review (hint vs landmark disagreement) as 'unmapped'; fully unmapped reports aren't attributed to any DMA · A
- 2025-12-04 · Synced B-04 (2117256) + B-05 (f06617b), both approved by B, merged into track-a (no B file edited). A-side alignment: upsert calls `app.cases.wo_sync.sync_work_order` (B put it in wo_sync.py, PLAN §3.2 said service.py), engine.current() returns B-04's fixture when ENGINE_FIXTURE is set (dev only, PLAN §3.4), test_detect ignores macOS `._*`/`__MACOSX` files (B had to deselect it locally). New seam test: seed_cases + Scenario E → CASE-WO-8831 closed via system:wo_sync, owner kept, idempotent. Still open for B: init_db on startup (fresh-DB boot) · A
- 2025-12-04 · A-13 measured vs ARCH §6.6: GUL-014 temporal s = **0.747** (ARCH assumed 0.69): the §6.3 formula gives 0.697 and the specified IsolationForest bonus (+0.05) applies because the 12-01 row is an outlier; §6.6 omitted the bonus. MDP-007 stays at 1.0 (cap), so full priorities will be closer than §6.6 says (est. GUL ≈ 0.54 vs MDP ≈ 0.54 once R2–R4 exist) → re-measure in A-17/A-24; top-2 = {MDP, GUL} still holds; MDP #1 is not guaranteed. **Proposed ARCH §6.6 edit (shared doc, needs both owners):** GUL temporal 0.75 incl. IForest, note the near-tie. No config change. MDP-007 demand measured +8.4 / +9.5 / +16.5 % on 12-01/02/03 (ARCH ≈ 9/10/17): multi_cause only at 12-03 as designed. CUSUM onset is reported only when a night-flow uplift is present (avoids a false 'drift since 11-18' on flat DHN-003). R1 warm cost ≈ 250 ms per recompute (scikit-learn import ≈ 2 s once) · A
- 2025-12-04 · Synced bb62550 (B fixes: clock reads DB_PATH per call + optional conn, Dockerfile copies tests/ and eval/, admin_token 'ok'). A-side alignment: conftest no longer patches `clock._DB_PATH` (env isolation is enough); engine reads the clock on its own connection (`as_of(conn)`). Found: app fails to boot on a fresh DB → new request to B. 185 tests pass · A
- 2025-12-04 · A-12: role contract for the registry is `role(view) -> {dma_id: RoleOutput}` (whole view, so R3 can fit TF-IDF on all reports in the window). Until A-17/A-19/A-20: `next_step` is generic (verify / keep monitoring), `fusion_trace` only shows F8, `unranked` is empty, `intel` disabled just makes all roles unavailable (fallback ranker = A-19), and alerts are field-only placeholders (EN + BN; Banglish null) · A

- 2025-12-04 · A-11 started before its listed deps (A-10, B-02) were done: `build_view(conn, as_of)` takes the simulated time as a parameter, so it needs no clock code. Tests load data with ingest_file + store_baseline instead of the A-10 seed. The engine (A-12) will pass `clock.as_of()` once B-02 is in `main` · A (approved by j-amil-l)
- 2025-12-04 · A-09 measured (generator baseline-1.0, seed 42): GUL-014 night-flow median 18.20 → +18.1% on 12-01; MDP-007 consumption median 507.4 → +9.4% on 12-01 (below MULTI_CAUSE_CONS_PCT 12), night flow +56.2%. Confirms ARCH §6.6 / §6.2 expectations; no config change needed. Baseline anchors on the earliest real row whose flags are exactly [ok] (skips billing days) · A
- 2025-12-04 · A-08: two new reject codes for ARCH §5.4: `unknown_work_order` (update for a WO that doesn't exist) and `integrity_error` (DB constraint, never expected after validation). Work orders compare intake fields only; a CSV status that differs from the stored one is ignored with a warning (status is managed by updates/cases, ARCH §5.3). Pressure events create a `sensor_feed` row (live, no last_live_at) only if none exists (ARCH §3.3). Storing anything but `dma_master` needs the DMA master loaded, else a clear error and nothing stored. Added the additive `master_db` fixture to tests/conftest.py · A
- 2025-12-04 · A-07: valid rows still aren't stored (accepted = 0) until A-08; `ingest_rows_total` is incremented only when B-02's `app.metrics` is importable. Phone redaction covers Bangladeshi mobiles and '+'-prefixed numbers only, so dates and IDs stay readable in reject messages · A
- 2025-12-04 · A-04: until B-02's `app/logging.py` is in `main`, ingest logs via stdlib `logging.getLogger('app.ingest')` with `extra={'event': ...}`; switch to `get_logger` after S0. `app/ingest/loaders.py::data_pack_dir()` reads `DATA_PACK_DIR` directly; unify with B's `app/config.py` after S0 · A
- 2025-12-04 · A-05: `language_detected` can also be `mixed` (Bangla script + 2 or more Latin words), matching the schema's own enum; ARCH §5.2 listed only bn / bn_latn / en. Ambiguous stems ("mirpur", "মিরপুর") are derived automatically from the gazetteer, not hard-coded · A
