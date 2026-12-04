# Demo script

About 8 minutes for the two flows, plus B, C, B+C and the resilience drills. Every step works
from the UI. The `make` command is given as a backup.

## Before the demo

```bash
make up && make health        # status "ready", seeded true
make reset                    # clean baseline: as_of 2025-12-01 18:00Z
```

- Open <http://localhost:8000> (Command) at 1280 px wide or more.
- Open Ops in a second tab. Enter the admin token from `.env` once; it is kept for that tab only.
- Status strip: "Acting as Coordinator · R. Ahmed", `Roles 4/4`, `Pressure · live`.
- Expect MDP-007 and GUL-014 at the top, both with *high* confidence.

---

## Flow 1 · GUL-014 suspected loss: detect → explain → prioritise → assign → monitor → recover

1. **Detect / prioritise.** In the queue, GUL-014 (Mohammadpur Beribadh) and MDP-007 lead.
   Point at the **factor bar**: four segments, R1 temporal · R2 hydraulic · R3 reports · R4 impact.
   The evidence line reads `+18.1% night flow · 37 kL excess loss · 2 unique reports · WO WO-8831`.
2. **Explain.** Click GUL-014. On the case card:
   - Toggle **EN / বাংলা / Banglish**. The alert text is built only from the evidence fields.
   - Read *Evidence* (night flow vs baseline, onset date, pressure event, reports, the open work
     order) and *Impact* (population, clinic 147 m away, school 240 m away).
   - Point at the sparkline: solid line is real data, dashed is generated history and baseline.
   - *Human decides:* whether to send a crew.
3. **Assign.** Choose CREW-N1 in the crew select (marked "suggested") and click **Assign**. A toast
   appears, and the audit timeline shows `new → assigned · R. Ahmed (coordinator)`.
   "Suggested only. A human assigns."
4. **Hand-off.** Switch **Acting as → Crew lead** (S. Karim). The buttons change to **Acknowledge**.
   Click it. The coordinator's buttons are gone; the hint tells you who acts next.
5. **Monitor: stale data (Scenario C).** Ingest → **Replay C** (or `make replay-c`). Back on Command:
   - GUL-014 shows `stale since 14:32` and MDP-007 shows `offline since 10:05`, both hatched.
   - Confidence is capped: GUL-014 ≤ 0.5, MDP-007 0.35, both *review required*.
   - The caveat box reads "Evidence frozen at 14:32Z · rank frozen". Hover it: ranks still update;
     only the confidence is held down.
   - Strip: `Pressure · degraded (2)`. On the map, both polygons are hatched.
   - The rows **keep their place** in the queue. Stale data lowers confidence, not visibility.
6. **Recover (Scenario E).** Ingest → **Replay E**. The clock moves to 2025-12-02 00:00Z. CASE-WO-8831
   now shows `→ closed · system:wo_sync (system) · leak_repaired`, the owner is unchanged, and
   GUL-014 slides down the queue (`↓`). Replay E again: "already applied", no new audit row.

## Flow 2 · DHN-003 report flood: viral is not the same as true

1. `make reset`, then Ingest → **Replay B**. The toast reads "Scenario B applied · 11 accepted …
   rank updated", with a link back to Command.
2. **Detect / explain.** DHN-003 (Dhanmondi Rd 27 West) enters the queue with *Report cluster ·
   Needs verification*. Evidence: `6 unique of 10 raw` reports in one cluster, night flow and
   pressure flat. The disagreement box says reports are up while the meters are flat.
3. **Prioritise.** DHN-003 stays **below** MDP-007 and GUL-014, confidence 0.50, *review required*.
   The next step is "verify on site", never "dispatch".
4. **Assign verification.** DHN-003 already has an open case from its work order (CASE-WO-9100).
   As Coordinator, assign CREW-N1 (an acoustic verify job). The strip counter shows the crew's jobs used / max per shift.
5. **Crew checks.** Switch to **Crew lead**: **Acknowledge**, then **Start work** (the acoustic check
   finds nothing).
6. **Resolve as a false positive.** Switch to **NRW analyst** (N. Islam). The code list shows only the
   analyst's codes: choose `false_positive_reports`, click **Resolve**, then **Close**. The audit
   timeline and the CSV export record a documented false positive, with each actor and role.

## B + C on the same baseline (if judges ask)

`make reset` → Replay B → Replay C (or C then B). Both properties hold together: DHN-003 stays
reports-only and review-required, and GUL-014/MDP-007 show stale/offline with capped confidence.
The order does not matter (tested: B→C and C→B give the same snapshot hash).

## Resilience drills (Ops page)

| Drill | Click | What to show |
|-------|-------|--------------|
| Invalid ingest | Ingest → drop `Data_Pack/Data_Pack/samples/invalid_ingest.csv` (or `make invalid`) | `0 accepted · 6 rejected`, reject table with codes (`schema:…:minimum`, `invalid_timestamp`, `unknown_dma`, `unknown_flag`, `not_numeric`, `missing_required:dma_id`), entry in the ingest log |
| One role down | Ops → Disable R2 hydraulic | Ops card *unavailable*. Command strip `Roles 3/4 · hydraulic down`, hydraulic factor greyed *n/a*, caveat on cards, lower confidence |
| Intelligence down | Ops → Disable intelligence | Banner "Fallback ranking · manual review" on every page, policy `fallback-1.0`, every row *review required*, factor bars empty |
| DB read-only | Ops → Simulate DB read-only | Queue keeps serving. A case action returns "read-only, retry later" |
| Recover | Ops → Restore all | Back to `Roles 4/4`, normal mode |
| Start over | Ops → Reset to baseline (asks to confirm) | Seeded baseline, clock 2025-12-01 18:00Z |

While a drill runs, `make logs` shows the matching JSON events: `admin.toggle`,
`fallback.activated`, `recompute.finished`, `case.transition`, `ingest.row_rejected`
(see [OBSERVABILITY.md](OBSERVABILITY.md)).

## Close

- Performance: Ops → Load test table (p50/p95/p99 per concurrency level), or [LOADTEST.md](LOADTEST.md).
- Evidence for the roles: [eval/RESULTS.md](../eval/RESULTS.md).
- Boundaries: [RESPONSIBLE_DESIGN.md](RESPONSIBLE_DESIGN.md).
