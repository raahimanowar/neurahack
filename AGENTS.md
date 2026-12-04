# AGENTS.md

Instructions for coding agents working in this repository.

## 0. Sources of truth (read first)

| File | Holds | Wins on |
|------|-------|---------|
| `neurahack_2026_problem_statement.md` | The verbatim competition brief (also the PDF) | **The final authority.** If any doc disagrees with it, the brief wins |
| `CONTEXT.md` | Brief digest, rubric (100 pts), scope, guardrails, data pack, scenarios, quirks, deliverable → artifact map (§13.1) | **What** to build and why; scoring; safety |
| `ARCHITECTURE.md` | Final v1 stack, data flow, roles, fusion rules F1–F9, data model, API, Docker, tests, build order | **How** the backend, deploy and tests are built |
| `DESIGN.md` | Dark-only UI tokens, components, pages, scenario → UI mapping | **How** it looks and what the UI must show |
| `PLAN.md` | Two-person split (A = `j-ami-l`, B = `raahimanowar`), file ownership, interfaces, sync points, git workflow | **Who** does what and how work is merged |
| `TASKS.md` | Task board with IDs, dependencies and acceptance checks | **What's next** and when a task is done |

Before reading code, planning, or making any change:

1. Read `CONTEXT.md`, `ARCHITECTURE.md`, `DESIGN.md`, `PLAN.md` and `TASKS.md` in full.
   - Identify whether you are **Agent A** (branch `track-a`) or **Agent B** (branch `track-b`) (ask if unclear). One agent per person. At session start, set up your track branch yourself (PLAN.md §5.1: switch to it, or create it from the latest `main` and push it if it doesn't exist; stop and ask if the working tree is dirty). Work and commit **only on your track branch**; never commit to `main` or the other branch. Integration into `main` happens only through the `track-x → main` PRs in PLAN.md §5.3, when your human asks. Work only on your track's tasks and only in the paths PLAN.md §2 assigns to you. Code against the interfaces in PLAN.md §3.
   - Mark task status in TASKS.md (`[~]` → `[x]` + commit hash, or `[!]` + reason). Edit only your own rows.
2. Align every decision with them: architecture, naming, stack, UI, wording and scope.
3. If a file is missing or doesn't cover the task: **ask the user**. Don't invent requirements.
4. If a user request conflicts with these files, point out the conflict and ask before proceeding.
5. If your work changes a decision, assumption or constraint, propose the doc update and get confirmation before editing the doc.
6. Precedence on conflicts between the docs: the brief (`neurahack_2026_problem_statement.md`) > `CONTEXT.md` > `ARCHITECTURE.md` > `DESIGN.md` > `PLAN.md` / `TASKS.md`. Flag the conflict to the user.
7. Changes to `app/contracts.py`, `schema.sql`, PLAN.md §3 signatures or the shared docs follow the **contract change rule** (PLAN.md §5).

---

## 1. Hard boundaries (never violate)

- **Data:** synthetic/anonymized only. No real PII.
- **Never:**
  - make theft / illegal-use / fraud verdicts (`illegal_connection_review` is a review category only)
  - change billing or service
  - control valves
  - **auto-dispatch crews**

  There is no `auto_dispatch` field anywhere. Crew assignments are **suggestions**; a human clicks Assign.
- Never call a leak "confirmed" before a human closes the case with a resolution code.
- **Never show high confidence on stale, late, missing or conflicting data.** Cap confidence, set `review_required`, show timestamps and `evidence_frozen_at` (fusion F3, F5, F6, F8). "Rank frozen" is a **caveat, not a held rank**: recompute always runs (ARCHITECTURE.md §3.4).
- **`ground_truth_tag` is for offline validation only.** It goes only to the `metrics_eval` table and `eval/`. It must never be read by `app/roles/`, `app/fusion/` or ranking code.
- **`Data_Pack/` is immutable.** Never edit, clean or move files under it. It is mounted read-only at `/data_pack` in Docker. Handle quirks in `app/ingest/normalize.py`.
- **Original sample rows stay unchanged.** Generated rows have `source='generated'`, scenario rows `source='scenario_<x>'`.
- **Safe wording everywhere** (UI, API strings, logs, docs): "suspected loss", "needs verification", "unusual pattern", "review required". Banned: "confirmed leak", "theft", "illegal", "fraud", "culprit".
- **Explanations cite evidence fields only.** Templates fill from `evidence`. `alert_en` and `alert_bn` are required; `alert_banglish` is recommended and may be `null` only if cut (ARCHITECTURE.md §6.10). Never invent readings. Any free text must be labelled "generic guidance".

---

## 2. Stack rules (from ARCHITECTURE.md; do not add alternatives without asking)

- **Backend:** Python 3.12, FastAPI, uvicorn **1 worker**, Pydantic v2.
- **Intelligence:** numpy, pandas, scikit-learn only. No GPU, no model downloads, no LLM calls, no LightGBM in v1.
- **Validation:** `jsonschema` against `Data_Pack/Data_Pack/schemas/*.schema.json` + stdlib `csv`/`json`.
- **Storage:** SQLite via stdlib `sqlite3`, WAL mode, schema in `app/db/schema.sql`. No ORM, no Postgres, no Redis.
- **Frontend:** static HTML/CSS/JS + Alpine.js + MapLibre (no basemap tiles), served by FastAPI `StaticFiles`.
  - **No npm, no bundler, no React/Tailwind.**
  - **No CDN links.** Every library and font is vendored in `web/vendor/`.
- **Observability:** `prometheus-client`, JSON logs to stdout, `/health`. Prometheus/Grafana only under the compose profile `observe`.
- **Load test:** `loadtest/run.py` (httpx + asyncio). **Tests:** pytest.
- **Deploy:** Docker Compose. One required service `app`; profiles `observe` and `test` are optional.
- **New dependencies:** ask first. Pin them in `requirements.txt`, and make sure they install on `python:3.12-slim` without system packages.

---

## 3. Architecture rules

### Layout (keep it; see ARCHITECTURE.md §15)
`app/{db,ingest,gen,obs,nlp,roles,fusion,cases,routes}`, `web/`, `scripts/`, `tests/`, `eval/`, `loadtest/`, `ops/`, `docs/`.

### Clock
- Never use `datetime.now()` / `time.time()` for domain logic. Use `app.clock.as_of()` (env `AS_OF`, default `2025-12-01T18:00:00Z`).
- Wall-clock time is only for logs and metrics.
- The clock only moves forward (except `reset`). Replays advance it to `max(as_of, scenario_as_of)`. Feed freshness is **status-driven**, not age-driven (ARCHITECTURE.md §3.2–3.3).
- All timestamps are UTC ISO-8601 with `Z`. Display local time (UTC+6) only in the UI and label it.

### Observation model (ARCHITECTURE.md §3.1)
- **History feeds the baseline only; classification uses the newest observation per DMA** (`ts ≤ as_of`) plus its effective flags (newer `dma_status` overlays).
- Rows with flags other than `[ok]` never enter the baseline window.
- All of this lives in `app/obs/view.py`. Roles read the observation view, not raw tables.

### Ingest
- Every entry point (upload, replay, CLI, seed) goes through the single `ingest_file()`.
- Detect the entity → normalize → validate → write accepted rows → write rejects with a reason → log `ingest.completed`.
- Reject reasons use the codes in ARCHITECTURE.md §5.4. `invalid_ingest.csv` must give **0 accepted, 6 rejected**.
- Scenario C overlays carry flags only: **never** fabricate metric values, and never overwrite the original metric timestamps.
- Scenario E merges by `wo_id`, preserves `assignee_role`, and closes `CASE-WO-8831` via `system:wo_sync` (a case exists from seed).
- Replays are **additive and idempotent**: re-applying gives `unchanged`, never `duplicate_key` rejects or duplicate audit rows. B and C are order-independent. Follow the upsert policy in ARCHITECTURE.md §5.3.

### Roles (`app/roles/`)
- Four roles: `temporal`, `hydraulic`, `reports`, `impact`. Each is its own module returning `RoleOutput` (ARCHITECTURE.md §6.1). Don't merge them or bypass the contract.
- Every role must be able to return `status="unavailable"` without crashing the recompute, and must respect the admin toggle.
- Scores and confidences follow ARCHITECTURE.md §6.3. Multiple flags combine by **product**, clamped to [0.1, 1].
- Report dedup uses exactly the `REPORT_*` settings in `config.py`; Scenario B must give **6 unique** for DHN-003 (tested). Stale/estimated flags lower R1 (and R4) quality; sensor status lowers R2; R3 is independent. R2 discounts pressure when demand is up (pressure vs demand).
- Bump the role `version` string when its logic changes.

### Fusion (`app/fusion/`)
- **Every threshold, weight and cap lives in `app/fusion/config.py`.** No magic numbers in roles or policy. Any change bumps `policy_version` and must keep the §6.6 calibration tests green.
- §6.6 calibration and the dedup counts are **expected values until measured**. When building R3/fusion, measure them; if they differ, update `config.py` and ARCHITECTURE.md §6.6 in the same commit and log it under TASKS.md "Decisions".
- Aggregation (§6.4): priority uses signal strength × impact; confidence uses input reliability over the **evidence roles only** (temporal, hydraulic, reports). Impact never enters confidence. Stale DMAs keep their queue position but get low confidence + review.
- All cross-role logic lives in `policy.py` as numbered rules F1–F9, applied in the §6.5 order (boosts before caps). Add new rules as F10+ and document them in ARCHITECTURE.md §6.5 (thresholds in §6.2).
- Every fired rule is appended to `fusion_trace` and logged as `fusion.rule_fired`.
- Output must include `confidence`, `confidence_label`, `review_required`, `factors` (per role: score, confidence, status), `evidence_frozen_at` when degraded, `evidence`, `caveats`, `disagreements`, `alternatives`, `next_step`, `fusion_trace`, `policy_version`, `model_versions`.
- Bump `policy_version` on any change to weights or rules.
- The crew allocator respects crew type, shift window and `max_jobs_per_shift`. Overflow → "waiting: no crew available".
- The fallback ranker (`fallback.py`) never depends on any role, and always sets `review_required=true`, `mode="fallback"`.

### Cases (`app/cases/`)
- Transitions only via the state machine in `states.py`. Every transition writes `case_audit` and logs `case.transition`.
- Every transition records `actor` + `actor_role` (`coordinator` · `crew_lead` · `nrw_analyst` · `system`); the API enforces the role table in ARCH §8.1.
- Keep `owner` (role) and `assignee` (crew) separate. The UI shows sent to / owner / next step / status.
- `resolved`/`closed` require a resolution code from ARCHITECTURE.md §8.1. False-positive closures are documented in `docs/RESPONSIBLE_DESIGN.md`.
- Every open WO has a case from seed (`CASE-<wo_id>`); WO updates sync through `system:wo_sync` (§8.2).

### API (`app/routes/`)
- Versioned under `/api/v1/`. Responses include the `X-Policy-Version` and `X-Snapshot-Version` headers.
- `GET /api/v1/queue` serves the in-memory snapshot. Keep it fast; it's the load-test target.
- `/api/v1/admin/*` requires `X-Admin-Token` = env `ADMIN_TOKEN`. If it is unset → 503 "admin disabled" (no default). If it is `change-me` → WARN `admin.insecure_token`. All admin paths use the `/api/v1/admin/...` form only.
- `GET /api/v1/dma/{id}` is precomputed at recompute and served from memory, like `/queue`.
- The snapshot lives in the server process. The CLI and Makefile targets are **HTTP clients** of the running app; never import ingest/engine functions in a second process to change data (only tests do that, in-process).
- Errors return a clear message (no stack traces, no raw exception strings).

### Frontend (`web/`)
- Follow DESIGN.md tokens. **Dark mode only.** Colour is used only for the five states + accent, and never colour alone (hatch / word / meter).
- The UI never writes to the DB directly; it only calls `/api/v1/*` via `web/js/api.js`.
- Every queue row shows the 4-role factor bar; a role segment with confidence quality < 1 is hatched. Every case card shows pattern, evidence, impact, next step, caveat, owner, status.

---

## 4. Security and hygiene

- No hard-coded secrets. Config comes from env / `.env`. Commit only `.env.example`. `.env`, `*.db` and `loadtest/results/` are git-ignored.
- Validate all inputs (Pydantic for bodies, jsonschema for data files). Limit upload size (e.g. 5 MB) and accept only CSV/JSON.
- **Redact PII in logs:** phone numbers and emails in report text → `[redacted]`. Don't log raw report text at INFO.
- The container runs as non-root `app`. Data_Pack is mounted `:ro`.

---

## 5. Observability rules

- Use the structured logger only (no `print`). Required events: `seed.completed`, `ingest.completed`, `ingest.row_rejected`, `scenario.replayed`, `clock.advanced`, `recompute.started/finished`, `role.failed`, `fusion.rule_fired`, `fallback.activated`, `case.transition`, `admin.toggle`, `admin.insecure_token`.
- New features that matter for the demo get a Prometheus metric (see ARCHITECTURE.md §12 for names).
- `/health` must report the DB, seed status, `as_of`, each role's status, queue mode, versions and admin-token state. It returns 503 until the first snapshot exists.

---

## 6. Testing and verification (definition of done)

### 6.0 Work loop (PLAN.md §6.3–6.4), mandatory
- **One task at a time.** Build it **with its own tests**, then run the **test round**:
  - T1 task tests (`make test K=<pattern>`)
  - T2 full regression (`make test`)
  - T3 the task's **Check (human)** line on the live app
  - T4 one negative case
- Only an all-PASS round may be marked `[r]`. Post the handoff report with the test-round table, then **stop and wait** for the human owner's approval in chat. Never start the next task while one is `[r]`.
- On approval: commit `TASKS: <ID> approved` with `[x] <hash>` on your track branch and push it. Don't merge into `main` unless your human asks for an integration merge (PLAN.md §5.3: merge `origin/main` in first, `make up` + `make test` green, PR, the other person reviews, merge commit). On feedback: back to `[~]`, fix only what was asked, run the full round again.
- When a feature's last task is approved, run its **feature test round**: E2E check on a fresh stack, cross-feature regression, cross-track smoke, report in `docs/test-rounds/<feature>.md`. Then wait for the owner's sign-off before starting the next feature.
- Never claim a check passed that you didn't run. Mark it `SKIP (<reason>)` and let the human decide.

### 6.1 Done criteria
A change is done only when:

1. `docker compose up -d --build` starts and `/health` reports `ready`.
2. `make test` (pytest) passes. It must keep these green:
   - `invalid_ingest.csv` → 6 rejects with the expected reasons
   - invalid / newest-observation / idempotent-replay tests (ARCHITECTURE.md §16)
   - fresh ranking → {MDP-007, GUL-014} are the top 2, both confidence ≥ 0.75
   - **Scenario B** → DHN-003 `review_required`, confidence ≤ 0.5, ranked below GUL-014 and MDP-007
   - **Scenario C** → GUL-014 ≤ 0.5, MDP-007 ≤ 0.35, `evidence_frozen_at` set, temporal factor `degraded`, original metric `ts` unchanged
   - **B→C and C→B on the same baseline** (after `reset`) → equal `canonical_snapshot()` hashes, both properties hold
   - Scenario B dedup → DHN-003 exactly 6 unique reports
   - **Scenario E** → CASE-WO-8831 closed via `system:wo_sync`, owner preserved, GUL-014 priority drops ≈ 85 % (0.54 → 0.08); re-replay adds no audit row
   - billing artifact (DHN-003 2025-11-30, Scenario A) never ranked as a leak
   - demo flows 1 and 2 (ARCHITECTURE.md §16.1) run end to end
3. UI changes are checked in a browser against DESIGN.md §6 (scenario → UI).
4. No banned words were introduced (`grep -riE "confirmed leak|theft|illegal|fraud" app web` → only allowed contexts such as the `illegal_connection_review` enum and guardrail docs).

If you can't run a check, say so explicitly. Never claim it passed.

---

## 7. Priorities and scope

- Spend effort in rubric order: **Intelligence + fusion (25)** → **Operator app + cases (20)** → ingest/scenarios, resilience, deploy/observability (15 each) → docs (10).
- **Never cut:** newest-observation model, fusion F3/F5/F8, invalid-ingest rejects, B and C replays + reset, case audit, load-test numbers, one-command deploy.
- **Cut first if behind:** Grafana profile, DB read-only toggle, map, Scenario D polish, IsolationForest.
- Out of scope for v1: light mode, mobile, basemap tiles, LLMs, Kubernetes, extra services or containers.

---

## 8. Working conventions

- Keep changes scoped to the task; follow the existing structure, naming and style.
- Treat unfamiliar files as user work: investigate before editing or deleting.
- Small, readable functions; type hints on public functions; docstrings on role and fusion modules explaining the method.
- Update docs together with code:
  - new rule → ARCHITECTURE.md §6
  - new endpoint → §10
  - new data assumption → `docs/DATA_NOTE.md`
  - new human-review boundary or role permission → `docs/RESPONSIBLE_DESIGN.md` (and ARCH §8.1)
  - new measured result → `eval/RESULTS.md` (rerun `python -m eval.run_all`)
  - new log event or metric → `docs/OBSERVABILITY.md`
  - every deliverable in CONTEXT.md §13.1 must stay a committed artifact
- Keep LF line endings (`.gitattributes`); the Makefile is POSIX (use WSL2 on Windows).
- Branches: `track-a` (A) / `track-b` (B), long-lived. **Never rebase or force-push them**; bring in other work with `git merge origin/main`. Commit messages `<task-id>: <what>`, `TASKS: <ID> approved`, `CONTRACT: …`. Stop at every sync point (PLAN.md §4).
- Commit with clear messages. **Push only when the user asks.** Never commit `.env` or DB files. Load-test results are git-ignored except the final `loadtest/results/results.json`, committed once with `git add -f` (B-16).
