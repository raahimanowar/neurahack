# Operator UI — Water Loss & Leak Prioritization Command Platform

Dark-only operator console for the NeuraHack 2026 brief. Built with **Next.js (App Router) + React + Tailwind CSS + shadcn/ui**, **MapLibre GL + CARTO Dark Matter**, **Recharts** and **lucide-react**.

## Run

```bash
cd frontend-ui
npm install
npm run dev      # http://localhost:3000
npm run build    # production build (tsc via Next + static optimization)
npm start        # serve the production build
```

`predev` / `prebuild` copy the generated dataset from `../data/ui_dataset.json` into `frontend-ui/data/ui_dataset.json`. **That JSON is the single runtime data source for all three pages.** Nothing under `Data_Pack/Data_Pack/` is read or modified by the UI.

To regenerate the dataset from the immutable inputs:

```bash
python ../scripts/build_ui_dataset.py
```

## Layout (DESIGN.md §5)

- **Status strip (36px)** — `Metrics · live`, `Pressure · degraded (N)` with the amber hatch, `Reports · live`, `Roles 4/4`, `policy v1.0`, `CREW-N1 0/2`, and the `Command / Ingest / Ops` tabs.
- **Command** — `380px` priority queue | flex map | `400px` case card.
  - Queue rows are 64px: rank, mono DMA id, pattern chip, four neutral role-factor segments, confidence word + 3-segment meter, one-line evidence, and a hatched `stale/offline since …` badge when degraded. The selected row has a 2px accent rule. Unranked artifacts and "Alternatives Considered" sit below the queue.
  - The map uses MapLibre GL + CARTO Dark Matter for the basemap. DMA polygons (the two supplied by the dataset), `approx` centroid circles and critical-site markers are projected from `ui_dataset.json` into an SVG overlay so they remain visible even when basemap tiles are unreachable. Degraded DMAs get the DESIGN.md hatch; if tiles fail, the basemap falls back to the DESIGN.md surface colour only (no invented geometry).
  - The case card has EN / বাংলা tabs, confidence, evidence/impact/next step/owner/status rows, a caveat banner, a signal-disagreement callout, a night-flow sparkline (solid = `source: original`, dashed = `source: generated`), human action buttons, the "Suggested only. A human assigns." footnote, and a vertical audit timeline.
- **Ingest** — CSV/JSON drop zone with header/key auto-detection, `Load sample data`, six scenario replay buttons, a validation table bound to `ingest_validation.invalid_ingest_demo` (all six rejected rows in `--stale`), normalization warnings, and a newest-first ingest log.
- **Ops** — health cards (API, Ingest, four named intelligence roles, Store), three failure simulation toggles, and a labelled load-test summary placeholder.

## Scenario state

The default view is `scenario_b_c` so the reference layout appears immediately: two per-DMA degraded pressure feeds plus the verification-first report cluster. Use the Ingest replay buttons to switch between `baseline`, `scenario_a`…`scenario_e` and `scenario_b_c`. Replays show a toast and pulse changed rows once.

Ops toggles are applied in `lib/fusion.ts`: disabling the hydraulic role renormalizes the remaining three role weights and re-ranks; disabling the model switches to an equal-weight rule-based fallback with `review_required` and capped confidence. No rank uses `ground_truth_tag`.

## Design tokens

`app/globals.css` contains the exact `DESIGN.md §2` CSS variables; `tailwind.config.ts` exposes them as theme colors. Semantic colours are state-only: `--loss` suspected loss, `--stale` stale/offline/reject (with hatch), `--review` verification required, `--artifact` billing/demand artifact, `--resolved` closed/repaired. `--accent` is interaction only. Fonts: Inter (UI), JetBrains Mono (IDs/numbers/timestamps), Noto Sans Bengali (বাংলা alerts, +1px).

## Safe behaviour

- Wording stays at "suspected loss", "needs verification", "unusual pattern", "review required".
- No theft/illegal verdicts, no auto-dispatch, no billing or valve control.
- High confidence is never rendered for a degraded (stale/offline) DMA; confidence is capped and timestamped.
- Assign / Acknowledge / Escalate / Close append an audit entry with actor, UTC time and from → to. They are human actions only.

## Bangla check

The বাংলা tab renders `case_card.alert_bn` with Noto Sans Bengali (fallback Hind Siliguri). Spot-check `বেড়িবাঁধ` and `পরবর্তী` in `scenario_b_c` / `scenario_c` on GUL-014; glyphs ship locally through `@fontsource/noto-sans-bengali`, so no network is required.

Verification deep links: `?lang=bn` opens the case card in Bengali; `?page=ingest` / `?page=ops` open the other pages directly.
