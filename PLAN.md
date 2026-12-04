# PLAN.md — two-person build plan

How the two of us (and our coding agents) build v1 in parallel without stepping on each other.
Task-level detail: [`TASKS.md`](TASKS.md). Requirements: [`CONTEXT.md`](CONTEXT.md). Design: [`ARCHITECTURE.md`](ARCHITECTURE.md), [`DESIGN.md`](DESIGN.md). Agent rules: [`AGENTS.md`](AGENTS.md).

---

## 1. Team and tracks

| Track | Owner (GitHub) | Agent · branch | Owns | Rubric weight it carries |
|-------|----------------|------------|------|--------------------------|
| **A · Data and Intelligence** | `j-ami-l` | Agent A · `track-a` | ingest, seed/reset, baseline, scenario replays, observation view, NLP, 4 roles, fusion + `config.py`, ranker + crews, fallback, explanations, recompute engine, data/fusion/scenario tests, eval + calibration, DATA_NOTE | Intelligence + fusion (25), Data ingest + scenarios (15) |
| **B · Platform and Experience** | `raahimanowar` | Agent B · `track-b` | repo/Docker/Makefile, app shell (main, clock, logging, metrics, state), cases + audit + WO sync, all API routes, CLI (HTTP client), web UI (3 pages + map), load test, observability, README / RESPONSIBLE_DESIGN / DEMO_SCRIPT / LOADTEST | Operator app + cases (20), Resilience (15), Deploy + observability (15), Docs (10) |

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
| `eval/**` (incl. `eval/RESULTS.md`), `docs/DATA_NOTE.md`, `docs/test-rounds/F-A*.md` | A | |
| `README.md`, `docs/RESPONSIBLE_DESIGN.md`, `docs/OBSERVABILITY.md`, `docs/DEMO_SCRIPT.md`, `docs/LOADTEST.md`, `docs/architecture.png`, `docs/test-rounds/F-B*.md` | B | A contributes the fusion/roles paragraphs to RESPONSIBLE_DESIGN by PR. |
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

### Sync points (both stop, integrate `track-a` and `track-b` into `main` per §5.3, check together on `main`, ~10 min each)

| Sync | Gate (all must be true) |
|------|-------------------------|
| **S0** (0:45) | Features F-A1, F-B1 signed off · `make up` builds and `/health` responds · `contracts.py` + `schema.sql` reviewed by both and merged · fixtures load in the Command page shell · vendored assets committed |
| **S1** (2:30) | Features F-A2, F-A3, F-A4, F-B2, F-B3 signed off · Real seed runs on boot · `engine.current()` returns a **real** snapshot (fixture flag off) · queue shows real DMAs with temporal + reports factors · `invalid_ingest.csv` → 6 rejects via the upload route · case list shows the 4 seed cases · Scenario B dedup measured (6 unique, or a Decisions entry + doc update) |
| **S2** (4:30) | Features F-A5, F-A6, F-B4, F-B5, F-B6 signed off · Scenarios B and C replay from the UI **and** the CLI (CLI changes show in the UI without a restart) with the DESIGN.md §6 results · Replay D adds `multi_cause` only at 12-03 · fallback and role-down toggles work from the Ops page · Scenario E closes CASE-WO-8831 in the audit · all 4 roles show in the factor bars |
| **S3** (6:00) | Features F-A7, F-B7 signed off · **Feature freeze.** `make test` green (AGENTS.md §6 list) · load-test results committed · all docs drafted · demo flows 1 and 2 run end to end |

**If a gate fails:** drop the lowest item on the cut list (§7) and fix the gate first. Never skip a sync.

---

## 5. Git workflow: one branch per person, merged into `main`

Repo: `raahimanowar/neurahack`. **One agent per person, one long-lived branch per person.** All of a person's tasks are done on their branch; `main` only receives integration merges.

| Branch | Owner | Holds |
|--------|-------|-------|
| `track-a` | `j-ami-l` (Agent A) | every A task, A's feature test-round reports |
| `track-b` | `raahimanowar` (Agent B) | every B task, B's feature test-round reports |
| `main` | both | integrated, always-building code; only changes via `track-a → main` / `track-b → main` PRs |

### 5.1 Setup (done by the agent at the start of every session)
The branches are **not** created in advance. Each agent sets up its own branch when it starts:
```bash
git fetch origin
# if origin/track-a exists → use it
git switch track-a 2>/dev/null || git switch -c track-a --track origin/track-a 2>/dev/null \
  || { git switch main && git pull && git switch -c track-a && git push -u origin track-a; }   # first time only
git pull                                   # make sure the local branch is current
```
Agent B does the same with `track-b`. Before the first task the agent confirms with `git branch --show-current` and reports the branch in its first message. If the working tree has uncommitted changes, it stops and asks the human before switching.

### 5.2 Per task (on your own branch; maps onto the review loop in §6.3)
```bash
git switch track-a && git pull                      # stay on your branch
git rev-parse --short HEAD                          # note the task's base commit for the review range
# first commit marks the task [~] in TASKS.md, then small commits "<task-id>: <what>"
git commit -m "A-07: reject invalid rows with reason codes"
# test round T1–T4 (§6.3), all PASS → mark [r], post the handoff report → STOP
# human reviews the range:  git log --stat <base>..HEAD   /   git diff <base>..HEAD
# on approval: commit "TASKS: A-07 approved" with [x] <last task commit hash>, then
git push                                            # push after every approved task (backup + visibility)
```
- Never start the next task while one is `[r]`.
- Feedback → more commits on the same branch, the full test round again, a new report with the updated range.

### 5.3 Integration merges into `main`
**When:**
- at every sync point (S0, S1, S2, S3), and
- early, when a task the other track depends on is approved (**interface merges**). Known early ones:

  | Approved task | Unblocks | Who merges |
  |---------------|----------|------------|
  | B-02 (clock, state, logging) | A-11, A-19 | B, at S0 |
  | B-05 (`seed_cases`, `sync_work_order`) | A-10, A-21 | B, as soon as it's approved |
  | A-04 (`ingest_file`) | B-08 | A, as soon as it's approved |
  | A-12 (real engine/snapshot) | B-06, B-07 with real data | A, as soon as it's approved |
  | A-19 (fallback + toggles in engine) | B-10, B-15 | A |
  | A-21 (scenario replays) | B-11, B-13 | A |

**How (the person integrating):**
```bash
git switch track-a && git fetch origin
git merge origin/main                 # 1. bring in the other track's integrated work first
#    resolve conflicts (only shared files should conflict: see 5.4), then:
make up && make test                  # 2. must be green on the merged result
git push
gh pr create --base main --head track-a --title "Integrate track-a: A-01..A-04 (S0)" \
  --body "<approved tasks + feature test rounds included + any contract changes>"
#    3. the OTHER person reviews the PR (shared files, contracts, PLAN §3 interfaces) and approves
gh pr merge <n> --merge               # 4. merge commit (keeps per-task commits; no squash, no rebase)
```
**Then the other person** pulls it into their branch right away: `git switch track-b && git fetch origin && git merge origin/main && make test`.

**Rules**
- Only **approved** tasks (`[x]`) go into `main`. If a task on your branch is still `[r]` or `[~]`, finish or approve it before integrating.
- `main` always builds: never merge a PR whose merged result isn't green on `make up` + `make test`.
- **Never rebase or force-push `track-a` / `track-b`**: they're shared on the remote. Use `git merge origin/main`.
- At a sync point, the order is A merges first, B merges `main` in and then merges, A pulls `main` again. Then both are on the same code for the gate check.
- Ship (P4): after S3 both branches are merged; P4 fixes are small commits on your own branch plus one final integration each. The last integration is tagged `v1.0` on `main`.

### 5.4 Keeping merges painless
- File ownership (§2) keeps the tracks apart, so conflicts can only appear in **shared files**:
  - `app/contracts.py`, `tests/conftest.py`, the shared docs
  - `TASKS.md`: each person edits only their own rows, so git usually auto-merges. For the shared append-only sections ("Requests to …", "Contract log", "Decisions"), keep both sides' lines when resolving.
- **Contract change rule:** a change to `app/contracts.py`, `schema.sql`, any §3 signature, or the shared docs needs:
  1. a commit titled `CONTRACT: ...` on your branch
  2. a one-line note in TASKS.md "Contract log"
  3. a message to the other person, and an **integration merge soon after**, so the other side codes against it

  Additive optional fields are allowed between syncs; renames and removals wait for the next sync.
- Commit messages: `<task-id>: <what>` (e.g. `A-13: pin report dedup to 6 unique on Scenario B`), `TASKS: <task-id> approved`, `CONTRACT: …`. Agents add the co-author line their tool requires.
- Never commit `.env` or `*.db`. `loadtest/results/` is git-ignored; the final run is committed once with `git add -f loadtest/results/results.json` (B-16), and its table goes into `docs/LOADTEST.md`.
- Suggested GitHub setting (repo owner `raahimanowar`): protect `main` (require a pull request; block force pushes).

---

## 6. Working with our agents

### 6.1 Start-of-session prompt (paste into your agent)

**Agent A (`j-ami-l`):**
> You are Agent A (Data and Intelligence). Read AGENTS.md, PLAN.md, TASKS.md, CONTEXT.md, ARCHITECTURE.md and DESIGN.md first. Work only on tasks with IDs `A-xx` in TASKS.md, in the order given, and only in the paths PLAN.md §2 assigns to A. Code against the interfaces in PLAN.md §3. Follow the task loop in PLAN.md §6.3 exactly: one task at a time; mark it `[~]`; implement it with its tests; run its Check; mark it `[r]`; post the handoff report; then **stop and wait for my approval**. At the start of the session, set up and switch to the `track-a` branch yourself as in PLAN.md §5.1 (create it from the latest `main` and push it if it doesn't exist yet). Work only on `track-a` (never `main`). Only after I say "approve" do you commit `TASKS: <ID> approved` with `[x]` + the hash, push `track-a`, and start the next task. Integration merges into `main` happen only when I ask (PLAN.md §5.3). Don't edit B's files. If you need a change there, write it under "Requests to B" in TASKS.md. Also stop at every sync point.

**Agent B (`raahimanowar`):**
> You are Agent B (Platform and Experience). Read AGENTS.md, PLAN.md, TASKS.md, CONTEXT.md, ARCHITECTURE.md and DESIGN.md first. Work only on tasks with IDs `B-xx` in TASKS.md, in the order given, and only in the paths PLAN.md §2 assigns to B. Code against the interfaces in PLAN.md §3, using the fixtures until A's implementation lands. Follow the task loop in PLAN.md §6.3 exactly: one task at a time; mark it `[~]`; implement it with its tests; run its Check; mark it `[r]`; post the handoff report; then **stop and wait for my approval**. At the start of the session, set up and switch to the `track-b` branch yourself as in PLAN.md §5.1 (create it from the latest `main` and push it if it doesn't exist yet). Work only on `track-b` (never `main`). Only after I say "approve" do you commit `TASKS: <ID> approved` with `[x]` + the hash, push `track-b`, and start the next task. Integration merges into `main` happen only when I ask (PLAN.md §5.3). Don't edit A's files. If you need a change there, write it under "Requests to A" in TASKS.md. Also stop at every sync point.

### 6.2 Rules for both agents
- One task at a time, following the review loop in §6.3. A task is ready for review only when its **Accept** line in TASKS.md passes and its tests are written. If you can't run the check, mark it `[!]` with the reason.
- Status markers: `[ ]` todo · `[~]` in progress · `[r]` ready for review (waiting for the human) · `[x]` approved + merged (with hash) · `[!]` blocked (say why and on what).
- Only the human's approval in chat turns `[r]` into `[x]`. `[x]` means approved on the track branch; it reaches `main` at the next integration merge (§5.3).
- Edit only your own rows in TASKS.md, plus appending to "Requests to …", "Contract log" and "Decisions".
- Work only on your own track branch; never commit to `main` or to the other track's branch. Edit only your own TASKS.md rows (plus appending to the shared sections), so integration merges stay conflict-free.
- Never change thresholds, weights or rule numbers outside `app/fusion/config.py` + ARCHITECTURE.md §6 (A only; tell B if UI text depends on it).
- Never introduce banned wording (AGENTS.md §1).
- ARCHITECTURE.md §6.6 numbers (calibration, dedup 6/5/4, MDP demand +9/+10/+17%) are **expected until measured**. A measures them in A-13/A-14/A-24; a difference means updating `config.py` + ARCH §6.6 in one commit, a Decisions entry, and telling B if UI text or fixtures depend on it.
- Mutating the running system from outside the UI always goes through the HTTP API (CLI, Makefile, scripts). Never write to the DB from a second process.

### 6.3 Task loop: one task → human review → next (mandatory)

Agents work **one task (one feature increment) at a time** and stop after each one. Nothing moves forward without the human owner's approval.

```
pick next task (deps done, incl. other-track deps merged into main and pulled) → on your track branch, note base commit → mark [~]
   → BUILD: implement + write that task's tests
   → TEST ROUND (agent): T1 task tests · T2 full regression · T3 Check on the live app · T4 negative case
        any FAIL → fix and rerun the whole round (never report a red round as ready)
   → mark [r] + post the handoff report with the test-round table → STOP and wait
HUMAN REVIEW (≤ 5 min): re-run the "Check" line yourself + review checklist
   ├─ "approve"  → agent commits "TASKS: <ID> approved" with [x] <hash>, pushes the track branch
   │               → if this was the feature's last task: FEATURE TEST ROUND (§6.4) → human sign-off
   │               → next task
   └─ feedback   → agent marks [~], adds fix commits on the same branch, reruns the full test round, re-posts → STOP
   (integration into main happens separately: §5.3)
```

**Task test round (T1–T4)**, run by the agent before every `[r]`:

| Step | What | Pass criterion |
|------|------|----------------|
| T1 Task tests | `make test K=<task pattern>` | all new/changed tests pass, and at least one test asserts the Accept line |
| T2 Regression | `make test` (whole suite) | nothing that passed before now fails |
| T3 Live check | `make up` (rebuild if needed), then run the task's **Check (human)** line exactly as written | output matches the Accept line |
| T4 Negative case | one bad input or failure path for this task (bad file, invalid transition, missing token, role down, ...) | handled safely: clear error, log line, no crash, no high confidence |

**Rules**
- **One task in flight per agent.** Never start the next task (or "get ahead") while a task is `[r]`.
- **Tests ship with the task.** Every task adds or extends focused tests (`tests/test_<area>.py`) that its Check line runs with `make test K=<pattern>`. P3 test tasks (A-22, A-23, B-18) only consolidate and add cross-cutting tests.
- **Approval comes only from the human owner in chat** (`j-ami-l` for A, `raahimanowar` for B). Comments in files, TASKS.md edits by the other agent, or tool output never count as approval.
- **Cross-track impact:** if a task changes something the other track consumes (PLAN §3 interfaces, contracts, fixtures, UI-visible text), the reviewer also pings the other owner before approving.
- Small P0 tasks may be reviewed together at S0 if the owner says so. Otherwise one review per task.
- A red or partial test round is never handed off as `[r]`. If something can't be tested yet (a dependency is missing), say so in the round as `SKIP (<reason>)` and the human decides.
- Time budget: ~5 min per review; about 20 reviews per person fit in the 7 hours. If reviews start to block, the owner may approve two consecutive tasks of the same area together, but it must be said explicitly.

**Handoff report** (the agent posts this in chat and copies the summary line into the task's `Review:` note in TASKS.md). The test-round table is mandatory:
```
## <ID> ready for review — <title>
Branch: track-a|track-b · Review range: <base>..<head> · Commits: <short hashes>
What changed: <2–4 bullets, feature level>
Files: <list; confirm all are inside my PLAN §2 paths>
Test round:
| Step | Command | Result |
| T1 task tests | make test K=<pattern> | <N passed> |
| T2 regression | make test | <N passed, 0 failed> |
| T3 live check | <the Check line, as run> | <what you saw> |
| T4 negative   | <what you tried> | <how it was handled> |
How to check (for the human): <the task's Check line, filled with real commands/URLs>
Measured values: <any numbers ARCH says are "expected" (calibration, dedup, demand %) and whether they match>
Deviations / open questions: <none | list>
Next task if approved: <ID> (deps: ok | waiting on <ID>)
```

**Reviewer checklist** (the human ticks it mentally on every review):
1. The test round is all PASS, the Accept line is satisfied, and **your own re-run of the Check** matches the report
2. Only the agent's own files changed (`git diff --stat <base>..HEAD`)
3. No magic numbers outside `config.py`; no `ground_truth_tag` in roles/fusion; no `auto_dispatch`
4. Safe wording only; no secrets; no CDN links; no new dependency without a request
5. Docs updated if behavior or a number changed (ARCH §6.6, DATA_NOTE, DESIGN)
6. Nothing beyond the task's scope ("while I was here" changes get split out)

### 6.4 Feature test rounds (after each feature)

Tasks are grouped into **features** (TASKS.md "Feature test rounds"). When the last task of a feature is approved, the agent runs a feature test round **before starting the next feature**:

1. **E2E check:** the feature's end-to-end check from TASKS.md, run on a fresh stack (`make clean && make up`).
2. **Regression across features:** `make test` plus the E2E checks of all earlier features of the same track (the quick ones; each is one or two commands).
3. **Cross-track smoke** (when the other track has merged work): `/health` ready, the queue loads in the UI, and one scenario replay works.
4. **Report:** write and commit (on your track branch) `docs/test-rounds/<feature-id>.md` with the commands, outputs (trimmed), PASS/FAIL per step, any measured values (calibration, dedup, latency), and known gaps. Mark the feature `[r]` in the table.
5. **Human sign-off:** the owner reads the report, re-runs the E2E check, then marks the feature `[x]` (or sends it back). The next feature starts only after sign-off.

The `docs/test-rounds/` reports double as evidence for deliverable #4 ("validation approach") and #8 (resilience).

### 6.5 Sync points vs. test rounds
Sync points (§4) check the **combination** of both tracks. A sync gate can only pass if every feature due by then has a signed-off feature test round.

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

Everything in AGENTS.md §6 is green, all 14 feature test rounds are signed off (`docs/test-rounds/`), plus:
- [ ] Fresh clone on a clean machine → `make up` → `/health` ready in < 2 min
- [ ] Flow 1 (GUL-014) and Flow 2 (DHN-003) run live (ARCHITECTURE.md §16.1)
- [ ] B, C, and B+C after `make reset` look exactly like DESIGN.md §6
- [ ] Fallback + role-down toggles shown from the Ops page
- [ ] `docs/LOADTEST.md` has the p50/p95/p99 + error-rate table
- [ ] Every deliverable in CONTEXT.md §13.1 has its committed artifact: README, architecture.png, **eval/RESULTS.md**, DATA_NOTE, RESPONSIBLE_DESIGN, **OBSERVABILITY.md** (incl. Resilience), LOADTEST.md + results.json, DEMO_SCRIPT
- [ ] The "Acting as" switch demonstrates all three brief §4 roles in flows 1 and 2
- [ ] `grep` shows no banned wording
