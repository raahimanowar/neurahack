# Responsible design note

This platform ranks **where a person should look first**. It does not decide what happened,
who is responsible, or what a crew does. This note lists the boundaries that keep it that way,
and where each one is enforced in code. How the fusion policy keeps confidence honest is in the
[Fusion section](#fusion-and-confidence) below.

## 1. What the system never does

| Boundary | How it is enforced |
|----------|-------------------|
| **No automatic dispatch.** Crew assignments are suggestions; a person clicks Assign. | There is no `auto_dispatch` field in any contract, table or UI (fusion rule F9; tested in `tests/test_case_routes.py` and `tests/test_optional_context.py`). Request bodies forbid unknown fields, so `auto_dispatch` is refused with 422. Both the case card and the 24 h crew scheduling sketch (`/api/v1/schedule`) mark every slot `"suggested"` with "Suggested only. A human assigns." |
| **No valve control, no billing or service change.** | No such endpoints exist. The API only reads data, ingests files, replays scenarios and moves cases through the state machine. The optional asset graph (`/api/v1/assets/graph`) is strictly read-only (`read_only: true`, every valve `controllable: false`). |
| **No verdicts about people.** No theft, fraud or illegal-use labels. | Patterns are limited to a fixed list (`night_flow_uplift`, `apparent_loss_widening`, `pressure_stress`, `report_driven`, `report_cluster`, `demand_surge`, `billing_artifact`, `multi_cause`). The UI maps them to fixed safe words: *Suspected loss*, *Needs verification*, *Unusual pattern*, *Billing artifact*, *Demand surge*. `illegal_connection_review` exists only as a review category. A test greps the UI for banned words. |
| **No "confirmed leak" before a person closes the case.** | The system says "suspected loss" until a human resolves the case with a resolution code (`leak_repaired`, …). Only a person, or the utility's own work-order system (`system:wo_sync`), closes a case. |
| **No real personal data.** | All data is synthetic. Phone numbers and emails in report text are replaced with `[redacted]` before any log line is written. Raw report text is not logged at INFO. |

## 2. Human review boundaries

- **Review required** is set whenever confidence is below 0.6 (F8), the evidence is reports only
  (F3), a feed is stale or offline (F5), a role is down (F6), or the fallback ranker is active.
  The next step is then "verify", never "dispatch".
- **High confidence is never shown on stale, late, missing or conflicting data.** Confidence is
  capped (0.5 stale, 0.35 offline, 0.5 reports-only), `evidence_frozen_at` shows the data time,
  and the UI shows "stale since 14:32" with a hatch pattern, not colour alone. The UI also never
  draws the *high* label next to a stale input.
- **Rank frozen is a caveat, not a held rank.** The queue always recomputes. A stale DMA keeps its
  position by signal strength but is marked low-confidence and review-required.
- **Fallback mode** (intelligence disabled or failed) ranks by simple rules, puts a banner on
  every page ("Fallback ranking · manual review") and marks every item for review.
- **Every explanation cites its evidence.** Alerts in English, Bangla and Banglish are filled from
  the assessment's own evidence fields. They never invent readings.

## 3. Role permissions (who may do what)

"Acting as" is a demo role switch, not authentication. The API still enforces the table, so the
demo shows the separation of duties (ARCHITECTURE.md §8.1):

| Role | May do | Resolution codes |
|------|--------|------------------|
| Coordinator | assign a crew, escalate, close, reassign after escalation | any |
| Crew lead | acknowledge, start work, resolve | `leak_repaired`, `no_leak_found`, `referred` |
| NRW analyst | resolve or close false positives, escalate | `false_positive_reports`, `data_artifact`, `demand_surge`, `no_leak_found` |
| System (`system:wo_sync`) | close a case when its work order is closed | `leak_repaired` |

- A refused action returns 403 (wrong role) or 409 (invalid transition) with a plain message.
  It writes no audit row.
- Every accepted transition writes `case_audit` with the actor's name, the actor's role, the
  time, the note and the resolution code. It also logs `case.transition`. The audit is shown on
  the case card and can be exported as CSV.
- `owner` (the responsible role) and `assignee` (the crew) are separate. A work-order sync never
  changes the owner.
- The admin drills (role toggles, fallback, read-only, reset) need `X-Admin-Token`. Without a
  configured token, admin is disabled (503), with no default token.

## 4. False positives

False positives are expected: the queue is a list of places to check, not findings.

- **Documented closures.** An NRW analyst closes a case with `false_positive_reports` (viral or
  duplicate reports, no loss found), `data_artifact` (meter or billing batch effect) or
  `demand_surge` (real demand, not loss). These closures stay in the audit trail. They are the
  record of where the system was wrong.
- **Known patterns that look like loss but are not:**
  - *Billing artifact* (the sample row for DHN-003 on 2025-11-30, and Scenario A for JTR-002 on
    2025-12-02): a billing batch inflates metered consumption against a flat inflow, so the
    apparent loss goes negative. It is never ranked as a loss: F1 marks the newest such
    observation "not ranked", for review, with a meter audit as the next step.
  - *Report flood* (Scenario B): 10 reports about one Dhanmondi location dedupe to 6 unique.
    Without matching meter or pressure evidence they stay **reports only**, confidence ≤ 0.5,
    ranked below the metric-backed DMAs.
  - *Demand surge* (Scenario D): consumption and inflow rise together. The DMA gets the *Demand
    surge* chip; if night flow also rises, the narrative names both causes.
- **Measured results** (precision/recall against the synthetic ground truth, calibration,
  holdout) are in [eval/RESULTS.md](../eval/RESULTS.md). The ground-truth tags are read only by
  `eval/`, never by the roles, the fusion policy or the ranking.

## 5. Wording

Allowed: "suspected loss", "needs verification", "unusual pattern", "review required",
"billing artifact", "demand surge". Not used anywhere in the UI, API strings, logs or docs
(except to name the rule itself): "confirmed leak", "theft", "illegal", "fraud", "culprit".
Free text that is not built from evidence is labelled "generic guidance".

## Fusion and confidence

Four separate roles look at a DMA: R1 temporal (night flow and loss against a robust baseline),
R2 hydraulic (pressure events, discounted when demand is up, and open work orders), R3 reports
(deduplicated citizen reports and clusters) and R4 impact (population and critical sites).
`app/fusion/policy.py` combines them with numbered rules; every value is in
`app/fusion/config.py` (`policy-1.1`, ARCHITECTURE.md §6.4–6.5).

- **Priority and confidence are kept apart.** Priority is signal strength × impact
  (`evidence × (0.6 + 0.4 · impact)`). Confidence uses only the input reliability of the three
  evidence roles. Impact never raises confidence: a clinic nearby makes a DMA more urgent to
  check, not more likely to be leaking.
- **Agreement can raise confidence, a little.** F4 adds 0.15 when two or more evidence roles
  agree, and confidence never goes above 0.9.
- **Weak or degraded evidence lowers it, and caps win over boosts** (boosts are applied first):
  - F3: reports alone are capped at 0.5 and priority × 0.7, so a viral post can't outrank meters.
  - F5: a stale or estimated feed is capped at 0.5 and an offline sensor at 0.35, with
    `evidence_frozen_at` set to the last live reading.
  - F6: a role that is down multiplies confidence by 0.8 and adds a caveat.
  - F8: below 0.6 means *review required* and a "verify" next step.
- **Patterns that look like loss but are not are pulled down.** F1 billing artifact: priority
  × 0.1 and not ranked. F2 demand surge alone: priority × 0.3.
- **No dispatch.** F9 means there is no automatic dispatch anywhere: the allocator only suggests
  a crew within its type, shift and job limit, and a person clicks Assign.
- **Every decision is traceable.** Each fired rule is listed in `fusion_trace`, logged as
  `fusion.rule_fired` and counted in `fusion_rules_fired_total`. The case card shows the
  caveats, disagreements and alternatives. The calibration and holdout results are in
  [eval/RESULTS.md](../eval/RESULTS.md).
