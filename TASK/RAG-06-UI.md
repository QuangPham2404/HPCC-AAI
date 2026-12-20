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

**Status:** Not started  
**Project-lead acceptance:** Pending

<!-- Agent: record implementation summary, changed files, verification/results, evidence, tested commit, limitations and handover. Keep Section 1 unchanged. -->
