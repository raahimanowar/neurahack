# AGENTS.md

Instructions for coding agents working in this repository.

## Primary rule: align with CONTEXT.md and DESIGN.md

`CONTEXT.md` and `DESIGN.md` (repository root) are the **sources of truth** for this project. `CONTEXT.md` holds goals, scope, decisions, constraints, and data conventions; `DESIGN.md` holds the UI/product and technical design.

Before reading code, planning, or making any change:

1. Read `CONTEXT.md` and `DESIGN.md` in full.
2. Align every decision, file, and behavior with them — architecture, naming, tech stack, UI, wording, and scope.
3. If either file is missing, unreadable, or does not cover the task: **ask the user** instead of inventing requirements or silently choosing a direction.
4. If a user request conflicts with either file, point out the conflict and ask before proceeding; do not override the context on your own.
5. If your work changes or adds a project decision, assumption, or constraint, propose an update to the relevant file and get confirmation before editing it.

## Project boundaries (do not violate)

- This is the NeuraHack 2026 **Water Loss & Leak Prioritization Command Platform** brief plus the `Data_Pack/` input data. Work is synthetic/anonymized only.
- Never make theft/illegal-use verdicts, change billing or service, control valves, auto-dispatch crews, or claim a confirmed leak before a human closes the case.
- Never show high confidence on stale, late, missing, or conflicting data. Use `review_required`, lower confidence, and visible timestamps/ freeze markers.
- `ground_truth_tag` is for offline validation only — never feed it into ranking or production logic.
- Do not alter or "clean" the files under `Data_Pack/` in place. Treat them as immutable inputs; handle their quirks in ingest code instead.
- Wording must stay safe: "suspected loss", "needs verification", "unusual pattern", "review required".

## Engineering conventions

- Keep changes scoped to the task; follow existing structure, naming, and style.
- Treat unfamiliar files as user work: investigate before editing or deleting.
- Validate inputs, reject and log invalid ingest rows, and keep logs free of PII/secrets.
- When touching intelligence or fusion logic, keep the three roles and the fusion/ranking outcome identifiable, and keep ranking factors and evidence inspectable in the UI.
- After changes, verify locally (tests / build / health check). Commit with a clear message; push only when the user asks.
