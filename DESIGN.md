# DESIGN.md — v1 UI (dark mode only)

Modern, minimalist, dark-only operator UI for the NRW / Leak Prioritization Command Platform.
Requirements come from [`CONTEXT.md`](CONTEXT.md). Every design choice here exists to make a scoring point visible to the judges.

> **Rule of thumb:** the theme itself is not graded. Spend ≤15 min on styling. Spend design effort on **states** (suspected loss, stale, review, artifact) and on the **ingest/upload page**.

---

## 1. Principles

1. **Neutral by default; colour only means a state that needs a human.** Normal = grey ink. One blue accent for interaction.
2. **Never colour alone.** Every state carries a word and/or a pattern (stale = amber **hatch** + `stale since 14:32`; confidence = word + 3-segment meter).
3. **Factors always visible.** Every queue row shows the per-role contribution bar → "all roles affect rank".
4. **Evidence over adjectives.** Numbers, IDs and timestamps are in mono, with real values only.
5. **Recommend, never act.** Buttons are human verbs (Assign, Acknowledge, Escalate, Close). The system never dispatches on its own.
6. **Safe words in labels:** "Suspected loss", "Needs verification", "Unusual pattern". Never "confirmed leak", "theft" or "illegal".

---

## 2. Colour tokens (dark only)

Copy these into `globals.css` / the Tailwind theme.

```css
:root {
  /* surfaces */
  --bg:          #0E0F11;  /* app background */
  --surface:     #16181B;  /* panels, case card */
  --surface-2:   #1D2024;  /* hover rows, inputs */
  --border:      #2A2D32;  /* 1px hairlines */
  --border-strong:#3A3E44;

  /* text */
  --text:        #E8E9EB;
  --text-2:      #A4A8AE;  /* secondary */
  --text-3:      #6E737A;  /* hints, labels */

  /* accent (interaction only) */
  --accent:      #4C8DFF;
  --accent-bg:   #14233D;

  /* semantic states (the ONLY other colours) */
  --loss:        #F0745A;  --loss-bg:     #2E1712;  /* suspected loss */
  --stale:       #F2B24C;  --stale-bg:    #2D2310;  /* stale / offline / ingest reject */
  --review:      #A78BFA;  --review-bg:   #231C3A;  /* review_required, report-driven, low conf */
  --artifact:    #8B95A3;  --artifact-bg: #1E2228;  /* billing artifact, demand surge */
  --resolved:    #4CC38A;  --resolved-bg: #12271D;  /* closed / repaired only */

  /* factor bar shades (neutral, by role) */
  --f-anomaly:   #E8E9EB;
  --f-hydraulic: #A4A8AE;
  --f-reports:   #6E737A;
  --f-impact:    #4A4E55;

  --radius: 8px;
  --radius-lg: 12px;
}

/* stale / degraded hatch */
.hatch {
  background: repeating-linear-gradient(135deg, var(--stale-bg) 0 6px, transparent 6px 10px);
  color: var(--stale);
}
```

| State | Token | Never use it for |
|-------|-------|------------------|
| Suspected loss | `--loss` | errors, rejects, buttons |
| Stale / offline / rejected row | `--stale` + hatch | normal warnings in copy |
| Review required / report-driven | `--review` | anything decorative |
| Billing artifact / demand surge | `--artifact` | — |
| Closed / repaired | `--resolved` | "healthy" DMAs (normal = no colour) |
| Selection, focus, links, primary button | `--accent` | states |

---

## 3. Typography

| Use | Font | Size / weight |
|-----|------|---------------|
| UI | **Inter** | 13–14px body, 500 for labels/headings; only 400 and 500 |
| Data (DMA/WO IDs, numbers, timestamps) | **JetBrains Mono** (tabular nums) | 12–13px |
| Bangla alerts | **Noto Sans Bengali** (fallback Hind Siliguri) | +1px vs EN |

- Scale: 11 / 12 / 13 / 14 / 16 / 20.
- Use sentence case and no ALL CAPS.
- **Test Bangla rendering on day one** (বেড়িবাঁধ, পরবর্তী).

---

## 4. Components

| Component | Spec |
|-----------|------|
| **Status strip** (top, 36px) | `Metrics · live` / `Pressure · degraded (2)` (hatch) / `Reports · live` / `Roles 4/4` / `policy v1.x` / `CREW-N1 0/2`. A failed role shows `Roles 3/4 · hydraulic down` in `--stale`. |
| **Queue row** (64px) | `01  DMA-GUL-014` (mono), pattern chip at right, then a 4-segment factor bar (anomaly · hydraulic · reports · impact), then a one-line evidence string + stale badge. Selected = 2px `--accent` left rule. |
| **Unranked list** | Below the queue: artifacts (`Billing artifact · not ranked`) in `--text-3`. Shows "alternatives considered". |
| **Pattern chip** | 11px, 2×7px padding, `*-bg` background + state text colour. |
| **Confidence** | `confidence medium ▮▮▯` (word + 3 segments). `High` is **never** rendered when any input is stale. |
| **review_required chip** | `--review` chip on the card + row. |
| **Case card** (right, 400px) | Header: DMA id + EN/বাংলা toggle. Rows: Pattern · Evidence · Impact · Next step · **Caveat** (in `--stale`) · Owner · Status. Buttons: Assign · Acknowledge · Escalate · Close. Footnote: "Suggested only. A human assigns." |
| **Audit timeline** | Vertical list under the card: `20:15  open → closed  crew_lead_night  leak_repaired`. Closed entries use a `--resolved` dot. |
| **Signal disagreement** | A small block in the card: "Reports ↑ · metrics flat → verification first" with `--review` left rule. |
| **Map** | MapLibre + **CARTO Dark Matter**. DMA fill by rank band (loss at 20/40/60% opacity), hatch for degraded, centroid circles labelled `approx` for the 6 DMAs without polygons. |
| **Toast** | Bottom-right, `--surface-2`, auto-hide after 4s. Used for "Rank refreshed", "Case assigned". |

---

## 5. Pages

### 5.1 Command (default)
```
┌ status strip ─────────────────────────────────────────────────────────────────┐
├ Queue (380px) ──────────┬ Map (flex) ───────────────┬ Case card (400px) ──────┤
│ ranked rows + factor bars│ DMAs by rank band          │ evidence / caveat /     │
│ unranked artifacts       │ hatched = degraded         │ owner / actions / audit │
└──────────────────────────┴────────────────────────────┴─────────────────────────┘
```

### 5.2 Ingest / Upload ⭐ (scores Data ingest + Scenarios, 15 pts)
```
┌ Drop zone (dashed --border-strong) ─────────┐  ┌ Scenario replay ───────────┐
│ Drop CSV or JSON  ·  [Load sample data]     │  │ [Replay A] [Replay B] ...  │
└──────────────────────────────────────────────┘  │ [Replay C] [Replay D] [E]  │
┌ Last upload ─────────────────────────────────────────────────────────────────┐
│ invalid_ingest.csv · detected: dma_metrics · 0 accepted · 6 rejected · 0 warn │
│ ┌ row ┬ field ──────────────┬ reason ─────────────────────────────────────────┐│
│ │  2  │ metered_consumption │ below minimum 0 (-50)                            ││
│ │  3  │ ts                  │ invalid timestamp "not-a-timestamp"              ││
│ │  4  │ dma_id              │ unknown DMA "DMA-XXX-999"                        ││
│ │  …  │                     │                                                  ││
│ └─────┴─────────────────────┴──────────────────────────────────────────────────┘│
│ Warnings (--text-2): assignee_role "null" → null · RPT-B-0005 mapped via landmark│
└──────────────────────────────────────────────────────────────────────────────────┘
┌ Ingest log (mono, newest first) ─────────────────────────────────────────────────┐
│ 18:00:02  scenario_c  pressure_feed_status.json  2 DMAs degraded  ok             │
└──────────────────────────────────────────────────────────────────────────────────┘
```
- The file type is **auto-detected from headers/keys**. Show `detected: <entity>`.
- Rejected rows use `--stale` (data-quality issue), **not** `--loss`.
- After a replay, show a toast "Scenario B applied · 10 reports → 2 clusters · rank updated" with a link back to Command; changed rows pulse once.
- The same events go to backend logs (observability evidence).

### 5.3 Ops (resilience + observability demo)
- Health cards per service (API, ingest, each role, DB).
- Failure toggles: `Disable hydraulic role`, `Disable model → fallback ranker`, `Simulate DB read-only`.
- Latest load-test summary (p50 / p95 / p99, error %) and a link to the report.

---

## 6. Scenario → what the UI must show

| Scenario | Visible result |
|----------|----------------|
| **B** report flood | DHN-003 row: `Needs verification · reports only` (review chip), `10 reports → N clusters`, confidence ≤ medium, below metric-backed loss rows |
| **C** stale pressure | GUL-014 `stale since 14:32` hatch, MDP-007 `offline since 10:05` hatch, confidence capped, caveat "rank frozen 14:32", status strip `Pressure · degraded (2)` |
| A billing | JTR-002 in the unranked list: `Billing artifact · not ranked` |
| D multi-cause | MDP-007 chips: `Suspected loss` + `Demand surge` |
| E closure | GUL-014 audit entry `open → closed`, row slides down with `↓ n` |

---

## 7. Stack suggestion

- **Next.js / React + Tailwind + shadcn/ui** (set dark tokens above, no theme toggle in v1)
- **MapLibre GL** + CARTO Dark Matter basemap
- **Recharts** for small sparklines (night flow vs baseline) in the case card
- **lucide-react** icons, 16px, `--text-2`

## 8. Out of scope for v1
Light mode, theming, animations beyond 150ms fades, mobile layout (desktop 1280+ only).
