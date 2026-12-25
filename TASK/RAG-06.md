# TASK — RAG-06: Administrator dashboard and final PoC preparation

## 1. Implementation Instructions

**Task ID:** RAG-06 (dashboard implementation milestone)  
**Objective:** Implement and verify the approved read-only, one-bundle administrator dashboard in one scoped coding-agent assignment. Deliver a functional, tested dashboard for project-lead review; do not claim that the overall RAG PoC is finished.  
**Prerequisites / dependencies:** RAG-01–05 are accepted and closed; current tested baseline and remaining constraints in [PROGRESS.md](../PROGRESS.md). Native uv-managed Python 3.12 environment. GitHub main is authoritative. Bounded PRACE test access and explicit policy-permitted dashboard hosting/forwarding required for the remote demonstration.

### References (read before coding)

- [RAG-DASHBOARD-DESIGN.md](../planning/design/RAG-DASHBOARD-DESIGN.md) — **primary dashboard design authority**, all sections; content, seven alerts, observation/refresh, D1–D5.
- [RAG-DESIGN.md](../planning/design/RAG-DESIGN.md) — parent architecture, particularly D1, D4, D5, §9 and AC1–AC10.
- [RAG-LOCK-DESIGN.md](../planning/design/RAG-LOCK-DESIGN.md) — unchanged lock policy and diagnostic/recovery boundaries.
- [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md), [PROGRESS.md](../PROGRESS.md), [implementation/README.md](../implementation/README.md), RAG-05 report and [testing/rag05/README.md](../testing/rag05/README.md) where relevant.
- Inspect existing Python package under implementation/src/haai_rag/ and regression test entry points. Follow the ToC; do not redo the previous tasks.

### Implementation requirements

1. Implement the two approved tabs and all agreed content with real instance data, prioritized seven active alert categories maximum, explicit unknown/stale states, observation timestamps, and actionable administrator CLI guidance. Clean, functional interface; ordinary layout/style decisions delegated. No mock values in runtime output.
2. Implement Starlette/Uvicorn with local static HTML/CSS/vanilla JS, native uv packaging, and independent process-local cache. Directly reuse existing Python functions/structured diagnostics rather than parse CLI output or duplicate backend decisions. Implement only safe observational orchestration, lightweight path comparison and bounded MCP connectivity checks; do not issue retrieval/embedding queries. Follow the design's refresh rules, coalescing/caching and explicit uncertainty for CLI endpoint overrides/maintenance transitions. No expensive full status(), filesystem content hashing or DB reads in dashboard endpoints or polling.
3. Add haai-rag dashboard --bundle DIR [--port PORT]; support optional dashboard.host (loopback only) / dashboard.port in the existing unified config, default 127.0.0.1:8500. Separate on-demand process, starts independently of serving and stops cleanly via Ctrl+C/SIGTERM. Do not add a new daemon, service supervisor, registry, external asset/JS dependency, auth scheme or public service. No arbitrary remote target, shell command, file read or bundle selection through HTTP. Escape displayed data. Respect network, host and data policy.
4. Knowledge view is manifest-first; document/path status compares discovered supported paths against manifest (all pending additions/deletions, no modified detection or 24-hour history), show manifest-derived counts/timestamps/chunk identifiers/configuration. Explain same-name file replacements require CLI sync. No chunk explorer, vector visualization, downloadable document contents, historical monitoring or direct ChromaDB clients. Full database consistency inspection remains an existing administrator CLI operation on an appropriately idle bundle; show it as unverified/not available from dashboard unless a genuine safe existing verification result is available (do not invent/persist a new result or infer consistency from counts). No dashboard locks, including for inspection. Do not change the approved lock design.
5. **Hard scope boundary — preserve RAG-01–05 implementation and semantics.** DO NOT change ingestion, hashing/sync, maintenance/rollback/rebuild, storage/embedding, retrieval, ownership, lock management/recovery or MCP tool/server behaviour to implement the dashboard. All RAG administrative controls remain CLI-only. Only additive dashboard-specific source/assets, narrowly scoped CLI/config/packaging integration, tests and minimal instructions necessary to reproduce the dashboard are authorized. Prefer reuse of existing backend helpers. If a pure diagnostic helper must be extracted/exposed, keep existing behaviour identical and regression test it; no broad refactoring. If a desired diagnostic cannot be implemented without a core logic change, retain a truthful unavailable state and report the limitation; obtain a lead decision before any material deviation. The previous audit's interrupted-sync hardening, standalone retrieval validation and status JSON changes are separate targeted corrections, NOT authorization to modify RAG logic during this dashboard assignment.
6. Add focused automated tests/evidence under testing/rag06/; make normal developer choices independently. Pin only necessary direct dependencies in pyproject.toml and uv.lock using existing compatible locked versions, avoid unrelated upgrades. Include minimal dashboard launch/tunnel/test instructions for reproducibility (full administrator and researcher guides are being prepared separately by the lead).
7. Follow the development workflow: local implementation and tests -> commit/push to main -> verify exact remote SHA -> git archive only required committed files -> fresh dedicated user-owned PRACE test tree, e.g. ~/haai-rag06-test -> recreate env from committed lock -> verify stamp -> required authorized tests -> record evidence. Repeat after any fixes. Do not transfer uncommitted work, copy .venv, overwrite another task's tree or change GitLab/official deployment. No sudo, persistent service or infrastructure changes. Use synthetic fixtures, bounded CPU jobs with correct account, CPU/memory/time limits for expensive regression tests. Login-pod browser demo must be bounded, loopback-only, via permitted SSH forwarding and **only after confirming applicable hosting authorization**; if not authorized, ask/report blocked (do not claim a local test as a remote pass). Cleanup test processes/tunnels/scratch data. Capture real commands, exit statuses, tested SHA, state stamp, job IDs and sanitized evidence; avoid credentials/real cluster documents.

### Acceptance criteria and verification

| ID | Acceptance criterion | Required verification / evidence |
| --- | --- | --- |
| DB-AC1 | Dashboard content | Browser-render both approved tabs with a built synthetic bundle, actual values sourced from existing backend; verify navigation, health summary, seven-category panel, timestamps, status/details, document table/search/filter, manifest-backed composition and config overview; no mock data, removed features or controls. Verify packaged static assets work in the installed environment. |
| DB-AC2 | Health and alert accuracy | Controlled scenarios for all seven categories including normal uninitialized/offline/healthy serving/maintenance transitions, active/stale/unknown lock, unresponsive expected endpoint, invalid configuration, invalid manifest/ownership/known inconsistency evidence, incompatible indexing, pending add/delete, existing interrupted-rebuild evidence. Test unknown/failed checks, stale snapshots, endpoint override ambiguity and malformed metadata; no false critical alerts during routine stop/maintenance; no fabricated live DB consistency result or general interrupted-sync guarantee. Use existing real diagnostic fixtures or structured controlled results for otherwise unsafe/unobservable states and label simulated cases. |
| DB-AC3 | Knowledge inventory accuracy | Compare UI/API counts, formats, chunk IDs/timestamps, configured defaults/overrides to manifest/config/discovery. Add/delete and same-path replacement; count all pending paths, do not detect modified content, do not hash. Include missing/unreadable manifest or documents dir; show unavailable, not false empty/synchronized. |
| DB-AC4 | Read-only and existing RAG preservation | Verify allowed endpoints cannot execute controls or arbitrary reads/shell actions; tests/instrumentation forbid dashboard ChromaDB open, embeddings, document hashing, heavy status(), and lock acquire/release. Compare knowledge state/config/manifest/lock/content fingerprints before/after dashboard-only actions (including when serving/maintenance locked). Review implementation diff against baseline; no core RAG algorithm/semantics changes. Escape untrusted display strings; loopback only. |
| DB-AC5 | Refresh correctness / efficiency | Using deterministic clocks or instrumented calls, demonstrate nominal 5 s lock / 15 s expected-service probe, change-triggered metadata reload, cached path inventory only when appropriate, shared cache across requests/sessions, coalesced bounded work, failure/backoff/timeout behaviour and timestamps. No periodic hashing, embedding, Chroma or full consistency scan; no expensive work under maintenance; show last valid or unverified observations accurately. No arbitrary benchmark targets. |
| DB-AC6 | Lifecycle and isolation | Actual independent dashboard process: start with defaults and optional config/CLI port, detect conflicts/invalid bind, start before DB/service, observe MCP stop/start independently, graceful shutdown with no bundle-lock side effect; two different synthetic bundles/ports with separate caches/data, no crossing. Test invalid RAG config while running, optional dashboard section absent and existing CLI still compatible. |
| DB-AC7 | Remote integration and regression | Run full existing RAG-02–05 regression suites and RAG-01 environment smoke/dep consistency locally and on exact-commit PRACE snapshot where authorized, plus all new tests. Demonstrate bounded login-pod dashboard reached from local browser through SSH port forwarding, actual health/inventory display and independent shutdown; record local browser/screenshot or equivalent rendered evidence and tunnel/host/test provenance. No claim of persistent hosting policy/production readiness. If authorization or infrastructure blocks a required test, report it explicitly and leave milestone blocked rather than claim complete. |

Evidence should include positive, negative and transition cases; use actual test results, distinguish simulated cases from host observations. Fix within scope and rerun until all criteria pass or an explicit blocker/lead decision is required.

### Completion and handover

- One assignment: implement, test, fix within scope, commit and push implementation + evidence + report, then stop for project-lead dashboard review.
- Mark the **dashboard implementation milestone** agent-verified only once DB-AC1–DB-AC7 pass; record blockers honestly. Overall RAG-06 remains In progress (lead review/final PoC acceptance pending). Do not mark RAG-06 or overall AC1–AC10 complete solely from this milestone.
- The lead will work on admin/researcher documentation in parallel, review dashboard/patches, authorize any separate backend safety work, personally test both workflows and then finalize AC1–AC10 and overall PoC acceptance. Do not start those subsequent activities or modify the approved design/task scope independently.
- Update Section 2 and PROGRESS.md; record tested implementation commit separately from documentation-only handover commit, commands/results, evidence, limitations and remaining work. Push to GitHub with no force-push. Do not publish a release or alter PRACE GitLab.

## 2. Progress Report

**Status:** Complete — dashboard implementation and review patches agent-verified (Sections 2–4); project-lead final acceptance recorded in Section 5.  
**Dashboard milestone:** Agent-verified (DB-AC1–DB-AC7; re-verified through the review rounds at commits `b6254e6` and `ea2d327`).  
**Overall RAG-06:** Complete; RAG PoC 1 functional development closed.  
**Project-lead acceptance:** 21 December 2026 (Section 5).

### Implementation summary (20 December 2026)

Read-only administrator dashboard implemented per [RAG-DASHBOARD-DESIGN.md](../planning/design/RAG-DASHBOARD-DESIGN.md), strictly as an observability layer over the existing backend — the dashboard observes, the CLI controls, the backend enforces. No RAG-01–05 core logic, semantics or behaviour was changed (regressions re-verified locally and on PRACE).

- **Backend** `implementation/src/haai_rag/dashboard.py`: `DashboardObserver` (single coalesced observation worker; injectable clocks/probe for deterministic tests; process-local cache shared across requests and sessions) + seven-alert derivation (E1–E7, pure function of the snapshot) + read-only Starlette app (`GET /api/health`, `/api/documents`, `/api/config`, `POST /api/refresh`, three static assets; 404/405 for everything else) + `haai-rag dashboard` runner (uvicorn, loopback, SIGINT/SIGTERM graceful).
- **Frontend** `implementation/src/haai_rag/dashboard_assets/` (packaged, no CDN/frameworks): two tabs (System Health; Knowledge Base), all dynamic strings rendered via `textContent`/`createElement` (never `innerHTML`), CSS bar charts, search/filter/status views, refresh button (observation-only), observation timestamps and explicit unknown/stale/unavailable states throughout.
- **Reuse, not reimplementation:** lock diagnosis via `lockdiag.diagnose_lock` (same engine as `check-lock`), config via `load_config`, manifest via `load_manifest`, ownership via `describe_ownership`/`inspect_marker`, compatibility via `maintenance.compare_compatibility` (extracted as a public, behaviour-identical helper — the only touched existing function, alias preserves the private name), discovery via `ingest.discover_documents` (path-level; no content reads/hashing), interrupted-rebuild evidence via the same staging-manifest marker the serve readiness check uses, MCP reachability via a bounded loopback-only protocol check (initialize + tool discovery + clean disconnect; never `retrieve_docs`).
- **Observation cadence:** lock/owner 5 s; MCP probe 15 s while serving expected (3 s/6 s bounded, consecutive-failure tracking, startup-grace and CLI-override ambiguity handling so startup/legitimate stops/maintenance never produce false criticals); config/manifest stat-checked every 30 s and reloaded only on change/refresh/lock transition; path inventory on first Knowledge Base view, manifest/config change or explicit refresh, cached in between, deferred (stale-marked) during active maintenance. Index consistency is never claimed: displayed as "not verified by dashboard — run status with the service stopped and the bundle idle".
- **Integration (additive only):** optional `dashboard:` config section (`host` loopback-enforced, `port`, defaults 127.0.0.1:8500; absent section = defaults, existing configs unaffected), `default_settings()` pure lookup, `haai-rag dashboard --bundle DIR [--port PORT]`, direct dependency declarations `starlette>=1.10,<2` / `uvicorn>=0.58` at their already-locked versions, packaged static assets, degraded startup that resolves dashboard settings even when the RAG config is invalid (E3 shown at runtime, startup refused only when the `dashboard:` section itself is broken).

### Changed paths

- Added: `implementation/src/haai_rag/dashboard.py`, `implementation/src/haai_rag/dashboard_assets/{index.html,style.css,app.js}`, `testing/rag06/{test_rag06.py,render_evidence.py,run_tests.sh,prace-job.sh,README.md,fixtures/…,evidence/…}`.
- Modified (additive): `config.py` (dashboard section + `default_settings()`), `cli.py` (dashboard command), `maintenance.py` (public `compare_compatibility` = identical function + private alias), `pyproject.toml`/`uv.lock` (direct deps only; no version changes), `implementation/README.md` (documentation).

### Tested implementation commits

- **`ef5cfe99d96662026ba41f0e718082485a3324cb`** (pushed to GitHub main, remote SHA verified) — final tested state: local full verification + PRACE job 3148 + login-pod demo + browser evidence.
- `c262dc63be2252db2c18b21a0fa5b4475e8c51d0` — initial implementation; superseded by the fix commit below.

### Verification against DB-AC1–DB-AC7 (all agent-verified)

| ID | Result | Evidence (all under [testing/rag06/evidence/](../testing/rag06/evidence/) unless noted) |
| --- | --- | --- |
| DB-AC1 Content | **Pass** — both tabs browser-rendered (headless Chromium) with a built synthetic bundle, locally and against the PRACE login pod; all values from the existing backend; navigation, health summary, seven-category panel, timestamps, checks, document table/search/filter, manifest-backed composition and chunk identifiers, config overview with defaults flagged; packaged assets verified in the built wheel and served from the installed package; no mock values in runtime output | `local-{health,knowledge}.png`, `local-render-report.json` (14/14 render checks, 0 console errors), `prace-{health,knowledge}.png`, `prace-render-report.json`; `test_rag06.py` `PackagingTests`, `DashboardConfigTests` |
| DB-AC2 Health/alert accuracy | **Pass** — controlled scenarios for all seven categories: uninitialized (informational, no false critical), healthy offline, healthy serving + reachable endpoint, active/stale/unknown/malformed locks (E1), unresponsive endpoint incl. startup-transition warning vs critical after grace+2 failures, stale-owner critical, unknown-owner warning with explicit endpoint-override ambiguity (E2), invalid config incl. while a dashboard process is running (E3), unreadable manifest / ownership mismatch / missing marker (adopt) / partial state (E4), chunking-change reindex + embedding-mismatch rebuild (E5), pending add/delete with same-path replacement not detected (E6), interrupted-rebuild marker (E7); maintenance transitions produce no false criticals; no fabricated live-consistency result (always "not verified by dashboard") | `ObserverHealthTests` (84-test suite), `wsl-rag06-suite.txt`, `prace-rag06-job-3148.txt` |
| DB-AC3 Inventory accuracy | **Pass** — counts, chunk IDs, timestamps, formats, configured defaults/overrides compared against manifest/config/discovery; add/delete and same-path replacement counted correctly; missing documents directory and missing/unreadable manifest show unavailable (never false empty/synchronized); documents-directory override respected | `InventoryTests` |
| DB-AC4 Read-only & preservation | **Pass** — instrumented runs forbid `VectorStore`, embedding function, `document_hash`, heavy `status()`, sync/rebuild/build, `load_document_chunks`, `maintenance_lock`/`serving_lock`, `perform_lock_release`, `Retriever`, ChromaDB clients during all endpoint activity (serving-locked and maintenance-locked included); SHA-256 content fingerprints of the whole bundle identical before/after dashboard-only actions; HTTP surface bounded (404 unknown paths incl. traversal, 405 wrong methods, query parameters ignored); frontend uses no `innerHTML`/`eval` (static check) and hostile filenames travel as data; loopback-only bind enforced in config and CLI; implementation diff reviewed — additive only, no core RAG algorithm/semantics changes | `ReadOnlyPreservationTests`; `git diff` of `c262dc6` vs `825e3d4` (config/cli/maintenance changes additive) |
| DB-AC5 Refresh correctness/efficiency | **Pass** — deterministic clocks demonstrate nominal 5 s lock / 15 s expected-service probe / 30 s metadata checks; manifest reload only on metadata change; cached path inventory (no re-walk when nothing changed); shared cache across requests/sessions; coalesced explicit refresh (min-interval, worker-cycle wait, timeout reporting); probe failure counting, recovery, bounded real-timeout and lock-diagnosis failure backoff; timestamps on every observation; no hashing/embedding/Chroma/full-status anywhere (instrumentation above); deferred/stale inventory under maintenance with last-valid display | `SchedulingTests` |
| DB-AC6 Lifecycle & isolation | **Pass** — real `haai-rag dashboard` subprocesses: default config port and CLI port, port conflict → clean exit 1 with guidance, invalid port → exit 2, start before DB/service (then build observed after refresh), `serve` stop/start observed independently while the dashboard survives, SIGINT and SIGTERM both graceful (exit 0, "no bundle state, lock or service was modified", no lock residue), two bundles on two ports with isolated data and no crossing, invalid RAG config while running → HTTP 200 + E3, existing CLI (`status`, `check-lock --json`) runs alongside | `LifecycleIsolationTests` |
| DB-AC7 Remote integration & regression | **Pass** — full regression chain on WSL **and** on the exact-commit PRACE snapshot (state stamp `ef5cfe9…` = pushed GitHub main): RAG-06 84/84, RAG-05 91/91, RAG-04 21/21, RAG-03 37/37, RAG-02 38/38, RAG-01 smoke/dep consistency all OK (job **3148**, cpu/4 CPU/8 GiB/19 min, exit 0); bounded login-pod dashboard (loopback 8500) reached from the local workstation's browser through `ssh -N -L 8500:127.0.0.1:8500 prace-login`, real health/inventory display (serving + reachable MCP observed), screenshots + JSON render report with zero console errors, independent shutdown verified (serve stop → dashboard shows unlocked, no false alerts; dashboard SIGTERM → clean exit, no lock side effects), all processes/tunnels/scratch data cleaned up | `prace-rag06-job-3148.txt`, `prace-loginpod-demo.txt`, `prace-*.png`, `prace-render-report.json`, `wsl-regressions.txt` |

Hosting policy for the login-pod demonstration was confirmed before the run: the verified cluster policy is "login pod for light interactive work" and persistent user services remain unauthorized (DEVELOPMENT-WORKFLOW §4/§9), so the demonstration was kept strictly bounded (minutes), loopback-only, task-authorized per item 7 above, in the same accepted pattern as the RAG-05 smoke test, with explicit cleanup and **no claim of persistent hosting policy or production readiness**.

### Failures encountered and fixed (within scope)

1. First PRACE regression job **3147** (commit `c262dc6`) failed 69 tests — the login-pod demo had built/served the fixture *in place* in the synced tree, and `copy_fixture` copied the resulting real login-pod serving lock into every test bundle; the compute-node tests then hit exactly the fail-closed lock refusal the design mandates (the lock policy worked correctly across NFS). Fixed in `ef5cfe9`: `copy_fixture` strips generated state (manifest/chroma_data/lock files) and the demo procedure builds a scratch copy under `/tmp`. Job 3148 then passed everything.
2. Local iterations: refresh-coalescing initially swallowed explicit refreshes after any recent lock-poll cycle (fixed: coalesce only with a recent *explicit refresh*); `request_refresh` wait deadline initially used the injectable scheduling clock (fixed: real-time deadline); synthetic test locks initially lacked process-start identity (diagnosed unknown instead of active). All covered by the committed tests.

### Test environments

- Local: WSL, uv-managed CPython 3.12.16, package installed editable from the working tree; MiniLM model cache warm.
- PRACE: login pod `slurm-login-nscc-…` + compute node `hpc-lab-lenovo` (job 3148, account proj-ops, cpu partition, 4 CPU / 8 GiB / 60-min bound), fresh dedicated tree `~/haai-rag06-test` created via `git archive` of the pushed commit (evidence dirs excluded), state stamp verified `ef5cfe99d96662026ba41f0e718082485a3324cb`, environment recreated with `implementation/setup-env.sh` (`uv sync --locked`), model cache warm on the NFS home.

### Remaining limitations (truthful state)

- Index consistency is never verified by the dashboard (by design) — the UI states this and points to `haai-rag status` on an idle bundle; no new persisted status artifact exists.
- MCP probing is restricted to loopback-configured endpoints (PoC policy): a non-loopback configured endpoint is displayed as "not probed (probing restricted to loopback)".
- `serve --host/--port` CLI overrides remain unobservable; E2 always carries the ambiguity note instead of claiming a verified service failure.
- A crash outside the rebuild swap sequence is still only detected at the next maintenance run (unchanged backend limitation); the dashboard surfaces only existing interrupted-rebuild evidence.
- The mcp 1.30.0 SDK logs a cosmetic `ClosedResourceError` in the *serve* log when the dashboard's probe disconnects (known pre-existing SDK behaviour, documented in PROGRESS.md; probe results are unaffected).
- Loopback binding is enforced but is not authentication (other host users may reach loopback) — stated in the UI footer and design.

### Remaining work (outside this milestone, lead-owned)

- Project-lead review of the dashboard implementation and this report; any separately authorized backend safety patches (interrupted-sync hardening, standalone retrieval validation, status JSON) remain outside this assignment.
- Administrator and researcher documentation (prepared by the lead in parallel), hands-on testing of both workflows, the full remote OpenCode agent demonstration (design AC6) and final AC1–AC10 / overall PoC acceptance.

### Handover

Implementation, tests, fixtures and evidence are pushed to GitHub main. Tested implementation commit: **`ef5cfe99d96662026ba41f0e718082485a3324cb`** (this handover update is a documentation-only commit on top). Launch/reproduce with `bash testing/rag06/run_tests.sh` (local) and the procedures in [testing/rag06/README.md](../testing/rag06/README.md) (browser evidence + bounded PRACE login-pod demo). The dashboard milestone is agent-verified; overall RAG-06 remains In progress pending lead review and the lead-owned wrap-up above.

## 3. Project-lead review follow-up report (20 December 2026)

**Status:** Review follow-up complete — F1–F4 resolved, all suites re-verified locally and on PRACE.  
**Tested implementation commit:** **`b6254e6bf55d6b947fc073e687feac510ad2d634`** (pushed to GitHub main, remote SHA verified; PRACE job 3149 ran this exact snapshot).  
**Overall RAG-06:** Still In progress (lead re-review, documentation, hands-on testing and final PoC acceptance pending).

### Resolution of the findings

**F1 — False interrupted-maintenance and integrity alerts: resolved.**
`_observe_interrupted_maintenance` now classifies a present staging manifest by the lock context: `in_progress` under a *verified-active* rebuild (the marker belongs to the running swap sequence — no alert), `unverified` when a maintenance lock is held but the owner is unverifiable or a different command is running (labelled *suspected*, no critical alert), `evidence` (critical) when no maintenance is running or the maintenance owner is *confirmed dead* — genuine interruption that outlives its operation. Transient integrity observations during verified active maintenance are likewise no longer false alerts: a missing manifest mid-build is `transitional`, a mid-swap storage absence is `transitional` ownership (E4 inactive, database state unknown), and indexing compatibility is `deferred` (E5 inactive) because the running maintenance is typically applying exactly that change. All affected observations carry explicit transitional/deferred detail, and the existing lock-transition trigger re-evaluates them when maintenance completes (verified: E5 re-fires after completion if the change was not applied; E7 fires only if the staging marker outlives the operation).

**F2 — Incorrect MCP endpoint reporting: resolved.**
The observer records the identity (host/pid/process-start/acquired-at) of the *verified-active* serving owner under which each probe ran; `_refresh_mcp_validity` marks any cached endpoint observation `stale` (kept, labelled, `instance_verified=False`) the moment the serving owner stops, is replaced or becomes unverifiable. The probe now verifies the responder's identity — the configured endpoint is only reported `reachable` when the responding server identifies as `haai-rag:<instance>` advertising exactly `retrieve_docs`; any other responder is `unverified_responder` and is never presented as verified availability of this instance. E2 no longer infers service failure from an unreachable *configured* endpoint while the actual endpoint is unknown: a live or unverifiable owner with an unresponsive/foreign configured endpoint yields a **warning** carrying the explicit CLI-override ambiguity and a verify-the-actual-endpoint action; **critical** is reserved for a confirmed-dead serving owner, where the service is verifiably down by owner liveness regardless of endpoint. The UI now distinguishes "MCP endpoint (configured)" from "Instance availability", and the API carries `instance_verified` plus the stale reason. Probes remain bounded, loopback-only protocol checks with no retrieval or embedding.

**F3 — Diagnostic failure handling: resolved.**
Every observation step in `tick()` runs under a containment guard (`_guarded`) and the worker loop itself catches exceptions, so no recoverable failure can terminate monitoring. Unexpected failures are recorded in a bounded diagnostics list (last 5, surfaced as `diagnostics.recent_failures` with section/error/timestamp, rendered in a dedicated card with a monitoring-active indicator) and the affected section is explicitly `failed` (lock/config/manifest/inventory) with automatic retry (failed observations reset their change signatures so the next cycle re-attempts). A failed lock diagnosis is represented as `state: unknown, status: failed` (E1 fires as an unknown lock, the check row shows *failed*), and `_overall_status` now returns `unknown` whenever any section failed — a failed check can never contribute to an overall OK. Malformed configuration and manifest metadata are exercised against a *running* worker in the new tests; the ConfigError/ManifestError paths remain clean invalid/unreadable verdicts, and only unexpected exceptions become `failed`.

**F4 — Incorrect stale document-change reporting: resolved.**
E6 now distinguishes verified absence (`ok`, fresh: "no pending path changes (verified against the current manifest…)") from unverified states: a stale inventory with last-known pending additions/deletions keeps the warning, prefixed "last known (stale observation — reason)" with the observation time and preserved path lists; a stale inventory without pending changes is "unverified: … last known … no pending path changes" (never a verified claim); deferred (maintenance), failed and unavailable inventories are each labelled unverified with their reason. No content hashing, modified-document detection or synchronization was introduced.

### Changed files and approach

- `implementation/src/haai_rag/dashboard.py` — observation engine and alert derivation only (F1–F4 as above; new `_maintenance_state`, `_serving_owner_signature`, `_refresh_mcp_validity`, `_guarded`/`_record_failure`; reworked `_observe_interrupted_maintenance`, `_observe_probe` identity check, transitional/deferred/failed section states; `_overall_status`/`_overall_summary` failed-aware; diagnostics in `health_payload`).
- `implementation/src/haai_rag/dashboard_assets/{index.html,style.css,app.js}` — diagnostics card, `failed` badge style, status-label mappings for the new statuses, "Instance availability" row distinguishing configured-endpoint reachability from verified instance availability.
- `testing/rag06/test_rag06.py` — 21 new deterministic regression tests (`ReviewFollowupTests`) plus updates to the tests whose expected semantics the review corrected.
- No existing RAG ingestion, retrieval, storage, maintenance, locking, recovery or MCP logic was touched; no new dependencies, alert categories or monitoring infrastructure.

### New regression tests and results

`ReviewFollowupTests` (all passing locally and on PRACE): active rebuild with staging manifest (`in_progress`, no alert; becomes `evidence`/critical once maintenance stops without commit); completed rebuild clears evidence; staging under other active maintenance and under an unverifiable maintenance owner is `unverified` (suspected); staging with a dead maintenance owner is `evidence`; mid-swap storage absence and mid-build missing manifest are transitional (E4 inactive); E5 deferred during maintenance and re-firing after completion; endpoint observation stale on service stop, owner replacement (live second process) and unverifiable owner, with the next scheduled probe re-establishing verified reachability under the new owner; unrelated responder and wrong toolset are `unverified_responder` (warning, never verified availability); lock-diagnostic failure (status failed, E1 fires, overall not OK, diagnostics populated, recovery on the next cycle); worker survives lock/config-loader/manifest failures across live worker ticks with automatic recovery; discovery failure is `failed`, never an empty corpus; stale inventory preserves last-known pending changes (labelled) and is never reported as verified absence; unavailable inventory is not "no pending changes". Updated: active-owner endpoint failure is a warning (never critical) after grace+repeated failures; stale-owner E2 remains critical with owner-liveness evidence; healthy serving asserts `instance_verified`; fake probes identify as the fixture instance.

### Full regression suite results

- **Local (WSL), commit `b6254e6`:** RAG-06 **105/105 OK**; RAG-05 **91/91 OK**; RAG-04 **21/21 OK**; RAG-03 **37/37 OK**; RAG-02 **38/38 OK**; RAG-01 smoke **ALL CHECKS PASSED** + `uv pip check` OK. Evidence: [wsl-rag06-followup.txt](../testing/rag06/evidence/wsl-rag06-followup.txt).
- **PRACE job 3149** (cpu partition, 4 CPU/8 GiB/20 min, account proj-ops, node hpc-lab-lenovo, state stamp `b6254e6…` = pushed GitHub main): identical results — 105/91/21/37/38 all OK, smoke passed, **suite exit status 0**. Evidence: [prace-rag06-followup-job-3149.txt](../testing/rag06/evidence/prace-rag06-followup-job-3149.txt).
- Live spot-checks with real `serve`/`dashboard` processes (both tabs browser-rendered, 14/14 checks, zero console errors; service stop → `unlocked | stale | ok` with no false alert): [followup-live-checks.txt](../testing/rag06/evidence/followup-live-checks.txt).

### Re-verified acceptance criteria

DB-AC2 (alert accuracy — the seven categories re-exercised across maintenance/interruption, endpoint and failure scenarios), DB-AC5 (refresh/observation correctness — cadence, caching, failure/backoff and recovery behaviour re-covered by the new deterministic-clock tests) and DB-AC6 (lifecycle/isolation — real-process suite unchanged and green) are re-verified at `b6254e6`; DB-AC1/3/4/7 are covered by the unchanged suites and the live browser render re-run.

### Remaining limitations

Unchanged from the milestone report (index consistency never claimed; loopback-only probing; CLI overrides unobservable; crashes outside the rebuild swap sequence only detected at the next maintenance run; cosmetic mcp-1.30.0 `ClosedResourceError` in serve logs on probe disconnect). No blockers for this follow-up.

## 4. Final review patches report (20 December 2026)

**Status:** Final review patches (F2 availability verification, F3.1 inventory retry, F3.2 outer-guard handling, F3.3 lock-failure/interruption classification) complete — all suites re-verified locally and on PRACE.  
**Tested implementation commit:** **`ea2d3271d2fc7aa3768a05ce554add2a1dc7dd36`** (pushed to GitHub main, remote SHA verified; PRACE job **3150** ran this exact snapshot).  
**Overall RAG-06:** Still In progress (lead re-review, administrator/researcher documentation, personal end-to-end testing and final PoC acceptance pending — lead-owned).

### Root cause and resolution

**F2 — Instance availability verification.** Root cause: `_observe_probe` set `instance_verified = True` whenever the responder matched the expected name/tool set, without consulting the serving lock. Resolution: verified availability now requires a *verified-active* serving owner — the owner signature captured at probe time must be non-None (an actively held, identity-verified serving lock). Under an unverifiable owner, an identity-matching responder is reported as endpoint reachability with `instance_verified = false` and an explicit "availability is NOT verified: the serving lock's owner cannot be verified" reason; because the owner signature is recorded per probe, subsequent scheduled probes cannot restore verified availability while the owner remains unverifiable. Recovery: once the owner is verified-active again, the cached observation is invalidated (stale) and the next scheduled probe re-establishes verified availability. E2's reachable branch distinguishes verified from unverified availability; the UI shows a distinct "endpoint reachable — availability unverified" state. CLI-override, shutdown and stale handling are unchanged; no new identification protocols; the MCP server is untouched.

**F3.1 — Automatic inventory recovery.** Root cause: the scheduler only ran the inventory on first view, refresh, or manifest/config change — a `failed` inventory stayed failed despite its "retried automatically" wording. Resolution: `_inventory_retry_due` retries failed inventory observations on the metadata-poll cadence (`INVENTORY_RETRY_SECONDS` = 30 s): at most one attempt per interval, coalesced through the normal tick scheduler (the retry condition is part of the tick due-ness check, so no busy loop and no periodic re-scanning while healthy — a healthy inventory is never re-scanned by this mechanism). A successful retry republishes the normal inventory and health status with no manual refresh.

**F3.2 — Outer observation failure handling.** Root cause: the step guards recorded diagnostics but left previously published sections displaying as current. Resolution: `_mark_step_failed` overlays an explicit `failed` status on the sections owned by the failing step (metadata → config/manifest/ownership/compatibility/interrupted_maintenance; mcp; inventory) while preserving and labelling last-known values (`last_known: true`, "last-known values are preserved but may be outdated — retried automatically"); the mcp overlay also clears `instance_verified`. The overall-status scan now covers every observable section, so a failed observation can never contribute to an overall OK. The metadata overlay resets the config/manifest change signatures so the next scheduled poll re-reads and recovers automatically; mcp recovers on its 15 s probe cadence; inventory via F3.1; lock already published a complete failed section. The worker-loop guard is unchanged (diagnostics only — its failures are scheduling bookkeeping, not observations).

**F3.3 — Lock diagnostic failure during rebuild.** Root cause: with a staging manifest present, a failed lock diagnosis produced `holder = None → kind = None`, which fell into the final `evidence` (critical) branch — inferring that maintenance had stopped merely because the diagnosis failed. Resolution: the classification now (1) treats a failed lock diagnosis as `unverified` (suspected) — maintenance ownership cannot be established, the rebuild may still be running, with check-lock guidance and automatic re-evaluation when diagnostics recover; (2) likewise treats a lock whose kind cannot be determined (e.g. malformed payload) as `unverified`; (3) preserves `evidence` (critical) only where it is genuine — a verified unlocked bundle (nothing is running), a confirmed-dead maintenance owner, or a serving-kind lock (a rebuild cannot run under it). Verified `in_progress` (active rebuild) and the suspected/unverified maintenance-owner cases from F1 are unchanged.

### Files changed

- `implementation/src/haai_rag/dashboard.py` — the four patches above (probe owner-signature gating, `INVENTORY_RETRY_SECONDS`/`_inventory_retry_due` retry scheduling, `_STEP_SECTIONS`/`_mark_step_failed` overlay + extended overall scan, interrupted-maintenance classification chain, E3/E4/E7 failed-branch wording).
- `implementation/src/haai_rag/dashboard_assets/app.js` — "endpoint reachable — availability unverified" display states.
- `testing/rag06/test_rag06.py` — six new targeted regression tests (`FinalPatchTests`).

**No existing RAG ingestion, indexing, retrieval, database management, locking, recovery or MCP server logic was modified** — all changes are confined to the dashboard layer and its tests; the dashboard remains strictly read-only; no new dependencies, alert categories, APIs or monitoring infrastructure; all previously accepted F1–F4 behaviour is preserved (covered by the unchanged `ReviewFollowupTests`).

### Targeted tests added and results

`FinalPatchTests` (all passing locally and on PRACE), each exercising failure **and** recovery:

1. `test_unverifiable_owner_never_establishes_verified_availability` — identity-matching responder under an unverifiable serving owner: `reachable` + `instance_verified=false` + explicit reason, unchanged across subsequent scheduled probes; recovery path: verified-active owner → observation invalidated (stale) → next probe re-establishes verified availability.
2. `test_failed_inventory_retries_automatically` — failed inventory retried exactly at the bounded interval (ordinary ticks in between cause **no** extra discovery calls — coalescing verified), recovering inventory/E6/overall status without manual refresh.
3. `test_outer_guard_failure_degrades_and_recovers` — an unexpected exception past the internal catches (patched `compare_compatibility`) marks all affected sections failed with preserved, labelled last-known values; overall `unknown` (never OK); diagnostics populated; automatic recovery on the next scheduled poll with fresh, unlabelled sections.
4. `test_lock_diagnostic_failure_during_active_rebuild` — diagnostic failure with a staging manifest on an unlocked bundle stays `unverified` (no critical E7); after diagnostics recover, genuine evidence is correctly reported.
5. `test_lock_diagnostic_failure_with_real_rebuild_lock` — the same under a *real* actively-held rebuild lock (no false critical during the rebuild; `in_progress` and `no_evidence` after recovery/commit).
6. `test_genuine_interruption_still_critical` — genuine interruption (unlocked bundle; and confirmed-dead maintenance owner) remains `evidence`/critical.

### Full regression results

- **Local (WSL), commit `ea2d327`:** RAG-06 **111/111 OK**; RAG-05 **91/91 OK**; RAG-04 **21/21 OK**; RAG-03 **37/37 OK**; RAG-02 **38/38 OK**; RAG-01 smoke **ALL CHECKS PASSED** + `uv pip check` OK. Evidence: [wsl-rag06-final.txt](../testing/rag06/evidence/wsl-rag06-final.txt).
- **PRACE job 3150** (cpu partition, 4 CPU/8 GiB/20 min, account proj-ops, node hpc-lab-lenovo, state stamp `ea2d327…` = pushed GitHub main): identical results — 111/91/21/37/38 all OK, smoke passed, **suite exit status 0**. Evidence: [prace-rag06-final-job-3150.txt](../testing/rag06/evidence/prace-rag06-final-job-3150.txt).
- **Live checks** (real `serve`/`dashboard` processes): serving `reachable | instance_verified: True | ok`; after stop `unlocked | stale | not verified | ok` with no E2; after restart (new PID) verified availability re-established; both tabs browser-rendered, 14/14 checks, zero console errors. Evidence: [final-live-checks.txt](../testing/rag06/evidence/final-live-checks.txt).

### Evidence file references

`testing/rag06/evidence/`: `wsl-rag06-final.txt`, `prace-rag06-final-job-3150.txt`, `final-live-checks.txt` (this patch set); `wsl-rag06-followup.txt`, `prace-rag06-followup-job-3149.txt`, `followup-live-checks.txt` (F1–F4); `wsl-rag06-suite.txt`, `wsl-regressions.txt`, `prace-rag06-job-3148.txt`, `prace-loginpod-demo.txt`, `local-*/prace-*` renders (milestone).

### Remaining limitations / unresolved findings

Unchanged from the previous reports: index consistency is never claimed by the dashboard; MCP probing is loopback-configured-endpoints only; `serve --host/--port` CLI overrides remain unobservable (displayed as explicit ambiguity); crashes outside the rebuild swap sequence are only detected at the next maintenance run; the cosmetic mcp-1.30.0 `ClosedResourceError` in serve logs on probe disconnect. **No unresolved findings from this review round.** Overall RAG-06 is not marked complete — administrator/researcher documentation, personal end-to-end testing and final PoC acceptance remain under the project lead's responsibility.

## 5. Project-lead final acceptance and PoC closeout (21 December 2026)

**Decision:** RAG-06 and RAG PoC 1 functional development are complete and accepted by the project lead. Freeze the current implementation as the functional baseline; performance evaluation and further development require a separate assignment. This closes the RAG workstream (W2.1), not the entire HAAI Layer 1 or researcher-support application.

### Hands-on acceptance evidence (project-lead reported)

| Area | Result |
| --- | --- |
| Administrator setup | Initial database build succeeded using four unofficial PRACE test documents spanning PDF, DOCX, Markdown and TXT. |
| Serving and dashboard | MCP and dashboard ran together on the PRACE test environment; dashboard reported accurate status and verified instance availability. A local port conflict was diagnosed as a separate WSL listener, not a remote service conflict. |
| Maintenance | Document addition and deletion, pending/unsynchronized path observations, lock behaviour and MCP restart were exercised successfully; dashboard updated accurately. |
| Researcher access (design AC6) | OpenCode, Codex and Claude Code each retrieved the login-node OS through HAAI RAG and cited the hardware overview PDF, page 1. OpenCode explicitly invoked `retrieve_docs`; Claude also reported the chunk identifier. Expected answer: Rocky Linux 9.8 (Blue Onyx), x86_64, as observed on 21 December 2026. Local agents accessed the PRACE-hosted Streamable HTTP MCP endpoint through SSH forwarding; OpenCode listed the endpoint as connected. |
| Documentation and UI | [Administrator guide](../docs/RAG-ADMIN-GUIDE.md) and [researcher guide](../docs/RAG-RESEARCHER-GUIDE.md) completed; researcher setup covers the three tested harnesses. Project lead accepted the refined dashboard for PoC 1 ([RAG-06-UI](RAG-06-UI.md)). |

These are the lead's reported manual observations and supplied client outputs, not a new agent-executed regression run. The exact deployed manual-test commit stamp and raw maintenance logs were not supplied; automated verification provenance remains in Sections 2–4 and the UI task. No private cluster documents, credentials, database or raw probe output are committed.

### Final design acceptance (AC1–AC10)

Acceptance combines prior task-level automated evidence and the lead's manual demonstration; not every negative case was repeated by the lead. See the original [design criteria](../planning/design/RAG-DESIGN.md#10-acceptance-criteria).

| Criterion | Accepted evidence |
| --- | --- |
| AC1 Initial ingestion | [RAG-02](RAG-02.md) mixed-format indexing; lead's four-format build. |
| AC2 Persistence | RAG-02/04 reopen tests and [RAG-05](RAG-05.md) restart tests; lead restart. |
| AC3 Incremental indexing | [RAG-03](RAG-03.md) add/change/delete/unchanged and rollback tests; lead add/delete workflow. |
| AC4 Configuration | RAG-02–04 validated defaults, overrides, compatibility and invalid settings; systematic tuning deferred. |
| AC5 Retrieval | [RAG-04](RAG-04.md) and RAG-05 structured chunk and metadata tests; three grounded agent responses. |
| AC6 MCP integration | Lead's successful OpenCode remote retrieval, plus Codex and Claude Code. |
| AC7 Administrative control | RAG-05 query-only tool discovery, schema rejection and mutation-boundary tests. |
| AC8 Plug-and-play | RAG-04/05 two independent synthetic bundles/databases/configurations, separate MCP processes and no cross-instance retrieval; actual multi-cluster deployment not tested. |
| AC9 Maintenance | RAG-03/05 rollback, fail-closed locking and explicit recovery tests; lead stop/add/delete/restart workflow. |
| AC10 Reproducibility | RAG-01 environment evidence, implementation instructions and completed administrator/researcher guides. |

Dashboard DB-AC1–DB-AC7 and UI-AC1–UI-AC3 retain their agent-verified status. Final automated dashboard logic evidence: commit `ea2d327`, PRACE job 3150 (111/111 dashboard tests; RAG-05/04/03/02 91/21/37/38 and RAG-01 smoke passed); presentation-only follow-up: `eb427af`, verified locally with full regression and browser checks. This closeout is documentation-only.

### Accepted limitations and deferred work

- MCP SDK 1.30.0 may emit a cosmetic `ClosedResourceError` when the dashboard disconnects its lightweight protocol probe. In the lead's test the service stayed reachable, dashboard showed verified availability and all three harnesses returned correct grounded answers. Accepted as non-blocking; investigate separately rather than suppressing all errors.
- Systematic retrieval quality/latency/scale benchmarking, embedding comparisons and configuration tuning (chunking, top-k, distance threshold) are deferred. The manual question demonstrates function, not a measured accuracy or performance benchmark.
- Authentication, persistent hosting authorization, robust deployment, automated synchronization and wider cluster validation remain future work. No claim of production readiness or official PRACE deployment is made.
- Earlier documented constraints remain applicable (dashboard does not verify live index consistency, loopback-only probing, CLI endpoint override ambiguity, interrupted-maintenance limitations); any further hardening requires separate approval.

**Final disposition:** Accepted and closed; no implementation or dependency changes, release publication, PRACE changes or new workstream assignment in this closeout. See [PROGRESS.md](../PROGRESS.md) and [RAG implementation plan](../planning/RAG_IMPLEMENTATION_PLAN.md).
