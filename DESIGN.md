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

Copy these into `web/css/tokens.css` (plain CSS variables, no framework).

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
  --f-temporal:  #E8E9EB;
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
| **Status strip** (top, 36px) | **Acting as** switcher (`Coordinator` · `Crew lead` · `NRW analyst`, plus a synthetic actor name; persists per browser session) / `as_of 2025-12-01 18:00Z (00:00 BDT)` (simulated clock, always visible) / `Metrics · live` / `Pressure · degraded (2)` (hatch) / `Reports · live` / `Roles 4/4` / `policy v1.x` / `CREW-N1 0/2`. A failed role shows `Roles 3/4 · hydraulic down` in `--stale`. Fallback mode shows a full-width `--stale` banner "Fallback ranking · manual review". |
| **Queue row** (64px) | `01  DMA-GUL-014` (mono), pattern chip at right, then a 4-segment factor bar (temporal · hydraulic · reports · impact; segment width = role score, **hatched** when that role's input quality is degraded), then a one-line evidence string + stale badge. Selected = 2px `--accent` left rule. |
| **Unranked list** | Below the queue: artifacts (`Billing artifact · not ranked`) in `--text-3`. Shows "alternatives considered". |
| **Pattern chip** | 11px, 2×7px padding, `*-bg` background + state text colour. |
| **Confidence** | `confidence medium ▮▮▯` (word + 3 segments). `High` is **never** rendered when any input is stale. |
| **review_required chip** | `--review` chip on the card + row. |
| **Case card** (right, 400px) | Header: DMA id + rank + EN / বাংলা / Banglish toggle (switches the alert text from `alert_en/bn/banglish`; the Banglish option is hidden when `alert_banglish` is `null`). Rows: Pattern · Confidence · Evidence · Impact · Next step · **Caveat** (in `--stale`) · **Sent to** · **Owner** · **Status** (PDF §4). Then **Disagreements**, **Alternatives considered**, and **Human decides:** (e.g. "Excavate or not after verification"). Buttons follow the state machine **and the acting role** (ARCHITECTURE.md §8.1): Assign · Acknowledge · Start · Resolve · Close · Escalate, showing only next states that are valid **and** allowed for the current role (others hidden, with a hint "switch to Crew lead to acknowledge"). Resolve/Close require a resolution code (select). Footnote: "Suggested only. A human assigns." |
| **Audit timeline** | Vertical list under the card, each row showing actor + role: `19:02  new → assigned  R. Ahmed (coordinator)`, `20:15  in_progress → closed  system:wo_sync  leak_repaired · owner crew_lead_night`. Closed entries use a `--resolved` dot. [Export CSV] link. |
| **Signal disagreement** | A small block in the card: "Reports ↑ · metrics flat → verification first" with `--review` left rule. |
| **Map** | MapLibre with **no basemap tiles** (offline-safe): `--bg` background layer, a vendored OpenStreetMap vector extract (`web/vendor/dhaka-basemap.geojson`: water, rivers, main roads, rail in neutral greys, credited "map data © OpenStreetMap contributors"), then the DMA layers. DMA fill by rank band (loss at 20/40/60% opacity), hatch for degraded, centroid circles labelled `approx` for the 6 DMAs without polygons. Labels are HTML markers in mono (no glyph files needed). The hatch is a fill-pattern image created at runtime with `map.addImage`. Also: a faint 0.01° grid (≈ 1.1 km), a metric scale bar, each DMA labelled with its gazetteer landmark name, and critical sites (+ clinic · S school · H hospital, neutral colour) from zoom 13.5 (the `context` member of `/api/v1/map`). Below zoom 12.3 approx DMAs shrink to dots with their code beside them; the legend is collapsible and starts closed on a narrow map. |
| **Sparkline** | Inline SVG polyline (night flow 28d), with a dashed baseline line and a dot on the latest point. Generated rows in `--text-3`, real rows in `--text`. No chart library. |
| **Icons** | Inline SVG (stroke 1.5px, 16px, `currentColor`). Keep a small set: alert, clock, users, upload, refresh, check, x. |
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
│ invalid_ingest.csv · detected: dma_metrics · 0 accepted · 0 unchanged · 6 rejected │
│ ┌ row ┬ field ──────────────┬ reason ─────────────────────────────────────────┐│
│ │  1  │ metered_consumption │ schema:…:minimum · below 0 (-50)                 ││
│ │  2  │ ts                  │ invalid_timestamp · "not-a-timestamp"            ││
│ │  3  │ dma_id              │ unknown_dma · "DMA-XXX-999"                      ││
│ │  …  │                     │                                                  ││
│ └─────┴─────────────────────┴──────────────────────────────────────────────────┘│
│ Warnings (--text-2): assignee_role "null" → null · RPT-B-0005 mapped via landmark│
└──────────────────────────────────────────────────────────────────────────────────┘
┌ Ingest log (mono, newest first) ─────────────────────────────────────────────────┐
│ 18:00:02  scenario_c  pressure_feed_status.json  2 DMAs degraded  ok             │
└──────────────────────────────────────────────────────────────────────────────────┘
```
- The file type is **auto-detected from headers/keys**. Show `detected: <entity>`. Accepts `.csv`/`.json` ≤ 5 MB.
- Reject rows show the reason **code** (ARCHITECTURE.md §5.4) plus a short human message. Row numbers are data rows (header excluded).
- Re-uploading or re-replaying the same data shows `unchanged: n` (idempotent), not rejects.
- Replay buttons show the clock change, e.g. "Replay D · clock → 2025-12-03 00:00Z".
- Rejected rows use `--stale` (data-quality issue), **not** `--loss`.
- After a replay, show a toast "Scenario B applied · 10 reports → 1 incident (6 unique) · rank updated" with a link back to Command; changed rows pulse once.
- The same events go to backend logs (observability evidence).

### 5.3 Ops (resilience + observability demo)
- Health cards from `/health` + `/api/v1/system`: API, DB, ingest (last run), each role (R1–R4), queue mode, policy/model versions, feed status per DMA.
- Failure toggles (call `/api/v1/admin/*` with the admin token entered once per session):
  - `Disable role…` (per role)
  - `Disable intelligence → fallback ranker`
  - `Simulate DB read-only` (stretch)
  - `Restore all`
  - `Reset to baseline`
- Latest load-test summary (p50 / p95 / p99, RPS, error % per concurrency level) from `loadtest/results`, plus a link to Grafana if the `observe` profile is running.

---

## 6. Scenario → what the UI must show

| Scenario | Visible result |
|----------|----------------|
| **B** report flood | DHN-003 row: `Needs verification · reports only` (review chip), `10 reports → 1 incident · 6 unique`, confidence ≤ 0.5 (low/medium), below metric-backed loss rows |
| **C** stale pressure | GUL-014 `stale since 14:32` hatch, MDP-007 `offline since 10:05` hatch, confidence capped (GUL ≤ 0.5, MDP ≤ 0.35), temporal + hydraulic factor segments hatched, caveat "rank frozen 14:32" with tooltip "Assessment uses data up to 14:32Z; ranks still update with new evidence", status strip `Pressure · degraded (2)`. Rows **keep** their queue position. |
| A billing | JTR-002 in the unranked list: `Billing artifact · not ranked` |
| D multi-cause | After Replay D (clock → 12-03), MDP-007 gains the `Demand surge` chip next to `Suspected loss` (new vs. the fresh state, which shows loss only); the narrative names both causes |
| E closure | CASE-WO-8831 audit entry `→ closed · system:wo_sync · leak_repaired`, owner unchanged, GUL-014 row slides down with `↓ n` |
| Fallback | Banner "Fallback ranking · manual review", every row has the review chip, factor bars empty (roles bypassed) |
| One role down | Status strip `Roles 3/4 · hydraulic down`, that factor segment greyed out with a "n/a" label, caveat on cards |
| Invalid ingest | Ingest page: 0 accepted · 6 rejected with codes; entry in the ingest log |

---

## 7. Frontend stack (final v1)

- **Static HTML/CSS/JS**, served by FastAPI `StaticFiles`. No npm, no build step. Edit, then refresh.
- **Alpine.js** for reactivity (`x-data`, `x-for`, `x-show`, `@click`). Each page has its own store in `web/js/<page>.js`. `web/js/api.js` wraps `fetch` and polls `/api/v1/queue` every 3s.
- **MapLibre GL**, without basemap tiles.
- **Inline SVG** for sparklines, factor bars and icons.
- **Plain CSS**: `web/css/tokens.css` (tokens above) + `web/css/app.css` (layout, components). Grid layout for the 3-column Command page.
- **Everything is vendored** in `web/vendor/`, so the demo works with no internet:
  - `alpine.min.js`
  - `maplibre-gl.js` + `.css`
  - `fonts/` — Inter, JetBrains Mono and Noto Sans Bengali (woff2, `@font-face` in `tokens.css`)
- **Files:** `index.html` (Command), `ingest.html` (Ingest / Upload), `ops.html` (Ops). Use a shared header partial copied into each page, since there's no templating.

## 8. Out of scope for v1
Light mode, theming, basemap tiles, animations beyond 150ms fades, mobile layout (desktop 1280+ only), frontend frameworks or build tools.
