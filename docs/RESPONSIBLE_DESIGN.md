# Responsible design note

This platform ranks **where a person should look first**. It does not decide what happened,
who is responsible, or what a crew does. This note lists the boundaries that keep it that way,
and where each one is enforced in code. A says how the fusion policy keeps confidence honest in
the [Fusion section](#fusion-and-confidence-a) below.

## 1. What the system never does

| Boundary | How it is enforced |
|----------|-------------------|
| **No automatic dispatch.** Crew assignments are suggestions; a person clicks Assign. | There is no `auto_dispatch` field in any contract, table or UI (fusion rule F9; tested in `tests/test_case_routes.py`). Request bodies forbid unknown fields, so `auto_dispatch` is refused with 422. The case card says "Suggested only. A human assigns." |
| **No valve control, no billing or service change.** | No such endpoints exist. The API only reads data, ingests files, replays scenarios and moves cases through the state machine. |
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
  - *Billing artifact* (Scenario A, DHN-003 on 2025-11-30): a billing batch makes apparent loss
    jump. F1 takes it out of the ranking ("not ranked") and suggests a meter audit.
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

## Fusion and confidence (A)

*Track A adds the paragraph on how the fusion rules F1–F9 combine the four roles and cap
confidence (ARCHITECTURE.md §6.4–6.5).*
