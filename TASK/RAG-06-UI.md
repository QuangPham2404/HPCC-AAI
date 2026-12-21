# TASK — RAG-06-UI: Dashboard visual refinement

## 1. Implementation Instructions

**Task ID:** RAG-06-UI (optional presentation-only follow-up to RAG-06)  
**Objective:** Give the already verified administrator dashboard a modest, professional infrastructure-monitoring aesthetic. Improve visual quality and usability without changing any functional behaviour. This is a short polish pass, not a redesign of RAG-06.  
**Prerequisites:** RAG-06 dashboard implementation and final patches verified at `ea2d327` (111 dashboard tests, 298 total regression tests, PRACE job 3150). OpenCode's globally installed `frontend-design` skill and Playwright MCP are available on the local development machine.

### References and tools

- Read [AGENTS.md](../AGENTS.md), [PROGRESS.md](../PROGRESS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md), and the relevant sections of [RAG-DASHBOARD-DESIGN.md](../planning/design/RAG-DASHBOARD-DESIGN.md), [RAG-DESIGN.md](../planning/design/RAG-DESIGN.md) and [RAG-06](RAG-06.md). The approved design and verified behaviour remain authoritative.
- Explicitly load and follow the installed `frontend-design` skill. Use Playwright MCP to inspect the actual running dashboard before editing and during visual QA; do not merely infer its appearance from source.
- Visual direction: Grafana-inspired **infrastructure monitoring**, not a copy of Grafana. Use a restrained dark palette, neutral panel surfaces, subtle borders, compact but legible information density, clear type hierarchy, and purposeful semantic status colours. Keep a distinct HAAI identity. No need for a mockup, extensive reference research or a pixel-perfect reproduction.

### Implementation requirements

1. Improve both existing tabs, System Health (priority) and Knowledge Base. Make the overall health, operating mode, MCP availability, database initialization and active alerts easy to scan; keep diagnostic details and recommended CLI actions readily accessible. Improve the existing document table, inventory and config presentation without adding features. Use consistent spacing, typography, alignment and responsive layout; ensure long paths, messages and metadata remain readable.
2. Preserve all existing content, controls, filters, search, refresh behaviour and semantics, including the seven alert categories, severity ordering, verified/stale/unknown/failed/deferred states, timestamps and last-known information. No fabricated metrics, historical charts, extra tabs, new controls or removal of required information. Colour must not be the only status cue; maintain keyboard focus and contrast.
3. **Strict scope: presentation only.** Runtime edits are limited to `implementation/src/haai_rag/dashboard_assets/style.css` and `index.html`; `app.js` may be edited only where strictly necessary for presentational markup/CSS classes, with identical behaviour and data bindings. Prefer keeping it unchanged. Preserve element IDs, event bindings, API requests/payloads, polling intervals, escaping and status mapping. Do not modify any Python files, dashboard observation logic, backend APIs, RAG ingestion/indexing/retrieval, storage, maintenance, locks/recovery, MCP, CLI, configuration, packaging or dependencies. If a desirable visual change requires a logic change, omit it and report it.
4. Keep vanilla HTML/CSS/JS, offline-friendly local assets and the existing lightweight runtime. No UI framework, CDN, external fonts, remote assets or Grafana dependency. The skill and MCP are development tools only; do not add their configuration, packages, browser caches or credentials to the repository.
5. Use the existing synthetic fixture/scratch-bundle workflow in [testing/rag06/README.md](../testing/rag06/README.md). Capture a before screenshot for each tab, implement one cohesive refinement, inspect actual rendered results with Playwright, then correct obvious UI issues. Avoid prolonged aesthetic iteration.

### Acceptance criteria and verification

| ID | Acceptance criterion | Required verification / evidence |
| --- | --- | --- |
| UI-AC1 | Cohesive, professional, Grafana-inspired but distinct HAAI interface. Health remains the primary view; Knowledge Base remains clear and readable. | Before/after screenshots of both tabs at desktop resolution; check a narrower viewport for clipping/overflow. |
| UI-AC2 | All existing content and interactions preserved; severity and uncertainty remain unambiguous. | Playwright checks of tab switching, existing document search/filter, refresh, healthy/maintenance/warning/critical/unknown or failed presentations using existing fixtures or safe test scenarios; no browser console errors. Use controlled test-only data if needed, never add mock runtime data. |
| UI-AC3 | No change to logic, APIs, architecture, runtime dependencies or test expectations. | Review git diff against the initial verified baseline; confirm only permitted presentation assets changed (plus task/evidence/handover records). Run the existing RAG-06 suite unchanged: from repo root, `implementation/.venv/bin/python -m unittest discover -s testing/rag06 -p 'test_*.py' -v`. Run existing browser-rendering evidence checks per testing/rag06/README.md as well. All checks must pass. |

Local verification is sufficient for this purely visual follow-up; no PRACE job or deployment is requested. The prior RAG-01–05 regression evidence remains the baseline because their implementation must remain byte-for-byte unchanged. Stop and report if verification requires changing logic or test expectations.

Follow the normal local → test → commit → push GitHub workflow. Save compact, sanitized before/after screenshots and test evidence under `testing/rag06/evidence/` using distinct `ui-refinement-` names; do not overwrite existing evidence. Record commands/results, changed files, tested commit and any limitations in Section 2; update PROGRESS.md surgically per AGENTS.md. Do not mark overall RAG-06 or first PoC complete. Project-lead visual acceptance, documentation and personal end-to-end testing remain pending.

## 2. Progress Report

**Status:** Complete — implemented and agent-verified (UI-AC1–UI-AC3).  
**Project-lead acceptance:** Accepted for PoC 1 (21 December 2026).

### Work completed

Single cohesive presentation-only refinement of the verified RAG-06 dashboard: a Grafana-inspired dark infrastructure-monitoring theme with a distinct HAAI identity (blue-charcoal surfaces `#0e1418`/`#151c22`, HAAI teal accent `#4cc2d6` carried from the previous `#0f6b8f` family, semantic status colours, dot+text+colour badges so colour is never the only cue, underline tabs, retained severity left-borders on alert rows, tabular numerals, native dark form controls via `color-scheme: dark`, visible `:focus-visible` outlines, `prefers-reduced-motion` respected, inline SVG favicon and header H-mark). All existing content, controls, filters, search, refresh behaviour, polling, IDs, bindings, API payloads and status semantics are unchanged; both tabs improved with consistent spacing/typography and responsive layout (long badges now wrap instead of overflowing at narrow widths).

### Changed files (runtime)

- `implementation/src/haai_rag/dashboard_assets/style.css` — theme rewrite (presentation only)
- `implementation/src/haai_rag/dashboard_assets/index.html` — `color-scheme` meta, inline SVG favicon (eliminates the pre-existing `favicon.ico` 404 console error), inline brand mark; no structural/ID changes
- `implementation/src/haai_rag/dashboard_assets/app.js` — two inline legend colour values only (`#2c7ea3`→`#5ac8dc`, `#1b5570`→`#2f7f9e`), strictly necessary for composition-legend legibility on dark panels; identical behaviour and data bindings

No Python files, backend logic, APIs, dependencies or tests were modified. No visual change was dropped for requiring a logic change.

### Verification (all local, 20 December 2026)

- Playwright MCP inspection before editing (light theme captured on the live-serving alpha preview) and after (dark theme), both tabs at 1280×900 plus a 390×800 narrow-viewport check: no horizontal overflow, no clipped elements, no card-internal horizontal scroll (an initial 12px badge overflow was found and fixed); tab switching, document search/filter, row selection with chunk identifiers, refresh, healthy/serving, warning (E6 pending changes on a scratch alpha bundle) and critical (E3 invalid configuration on a scratch beta bundle) presentations all verified with zero browser console errors. Controlled test-only data only (scratch bundle copies per testing/rag06/README.md); no mock runtime data.
- WCAG AA contrast verified programmatically (computed styles) for ink/muted/all status colours/inactive tabs/table headers on the panel surface: 5.54:1–13.10:1, all ≥ 4.5:1.
- `implementation/.venv/bin/python -m unittest discover -s testing/rag06 -p 'test_*.py'` → **111/111 OK** (unchanged). A first run had one lifecycle-test failure caused by an unrelated leftover `haai-rag serve` process from an earlier session holding the alpha fixture's port 8217; after stopping it the suite passed unchanged — no code change was needed.
- Browser-rendering evidence per testing/rag06/README.md: `render_evidence.py` (via an ephemeral `uv run --no-project --with playwright` interpreter; project venv untouched) → all 14 steps PASS, outcome `pass`, 0 console errors (`ui-refinement-render-report.json`).
- Full regression chain `testing/rag06/run_tests.sh` (RAG-06 + RAG-05..02 + RAG-01 smoke): green — see `testing/rag06/evidence/ui-refinement-regressions.txt`.

### Evidence

Under `testing/rag06/evidence/` (all new `ui-refinement-` files; nothing overwritten): before/after screenshots of both tabs, narrow-viewport shot, warning-state and critical-state shots, `render_evidence.py` report, live-checks record (`ui-refinement-live-checks.txt`) and regression output.

### Tested commits

- Implementation commit: `eb427af` (`eb427af5e358727e0a550623394c1cf1691b01d4`, pushed to `origin/main` and verified with `git ls-remote`; contains the three asset files plus all `ui-refinement-*` evidence). All verification above ran against this exact content.
- Handover commit: documentation-only update of this file and `PROGRESS.md` (records the tested implementation SHA).

### Limitations and handover

- Agent visual QA used text-based accessibility snapshots plus programmatic computed-style/contrast/geometry checks (the agent session cannot view images); the screenshots are provided unchanged for human review. Project-lead visual acceptance, administrator/researcher documentation, personal end-to-end testing and overall RAG-06 acceptance remain pending (lead-owned), as does design AC6.
- The pre-existing `/tmp/rag06-preview` serve (port 8217) and preview dashboard (port 8500) from an earlier session were stopped after evidence collection (the serve process blocks the RAG-06 lifecycle tests' port expectations); restart with the documented commands if needed.
- Scratch bundles `/tmp/opencode/rag06-ui-bundle` (with a pending-change test document) and `/tmp/opencode/rag06-ui-beta` (with a deliberately corrupted config) are disposable test-only data and may be deleted.

### Project-lead closeout (21 December 2026)

The lead accepted the visual refinement as sufficient for PoC 1 and subsequently exercised the dashboard during the PRACE administrator workflow. No further visual changes are required for this milestone. Overall RAG-06 final acceptance is recorded in [RAG-06 Section 5](RAG-06.md#5-project-lead-final-acceptance-and-poc-closeout-21-december-2026). The earlier pending statements describe the original agent handover, not the current status.
