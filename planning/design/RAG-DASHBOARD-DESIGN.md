# HAAI — RAG Administrator Dashboard Design (PoC 1)

| Item | Record |
| --- | --- |
| Status | Approved design; implementation and verification pending |
| Parent design | [RAG-DESIGN.md](RAG-DESIGN.md) |
| Lock authority | [RAG-LOCK-DESIGN.md](RAG-LOCK-DESIGN.md) |
| Task | [RAG-06](../../TASK/RAG-06.md), dashboard implementation milestone |
| Scope | Read-only, on-demand administrator observability for one RAG instance |

## 1. Objective and boundaries

The dashboard helps an administrator answer two questions: **is my RAG instance healthy, and what knowledge is indexed?** It is a presentation/observability layer over the existing RAG backend, not a replacement management plane or another RAG implementation.

**The dashboard observes. The CLI controls. The existing backend enforces.**

- Reuse existing Python backend functions and structured diagnostic results as the source of truth. Never duplicate or reinterpret core ingestion, document hashing/sync, embedding, storage, retrieval, ownership, compatibility, locking, maintenance or recovery rules.
- No build, sync, rebuild, adopt, configuration editing, service start/stop or lock release from the browser or its HTTP API. Show recommended existing CLI commands only. Do not execute them.
- Do not alter the researcher-facing MCP schema, functionality, transport, endpoint access policy or LLM integration.
- No direct ChromaDB access from the dashboard (including read-only clients, chunk inspection or periodic full consistency checks). Do not acquire, create, change or release the bundle lock, initialize embeddings or create generated knowledge state. Display manifest-derived knowledge statistics explicitly as such.
- Keep the dashboard an optional independent process, not a prerequisite for any existing CLI operation or MCP request. Keep implementation lightweight and isolated; only additive configuration/CLI/packaging integration and narrowly scoped observational helper reuse are permitted. If a requirement cannot be satisfied without changing existing RAG semantics, report to the lead; do not change those semantics.

Deferred: vector-space visualization, chunk explorer (stored text/embeddings), graphical administrative controls, automatic synchronization/recovery, persistent monitoring/history, alerts sent externally, authentication/SSO, production deployment/supervision, centralized multi-instance dashboards, sophisticated frontend frameworks, advanced retrieval/quality benchmarking.

## 2. Content and navigation

Two tabs only; prioritize accuracy, readability and useful content rather than pixel-perfect mockups. Show instance identity and observation timestamps; distinguish current observations, stale snapshots and unavailable/unverified values. Never invent metrics, imply health from missing data, or treat expected downtime as a fault.

### 2.1 System Health (default tab)

| Section | Required information |
| --- | --- |
| Overall health | Concise severity/status summary; visible active alerts and last checked time |
| Operational status | Operating mode, MCP endpoint availability (separate from lock state), database initialization; show unknown/indeterminate where appropriate |
| Administrator attention | The seven alert categories in §3, ordered by severity, with concrete detail and recommended CLI/inspection action |
| Detailed checks | Lock diagnosis and owner identity, manifest readability/integrity, ownership, configuration validity/compatibility, known interrupted maintenance; index consistency only when genuinely verified, with timestamp/source/scope |
| Process/service details | Recorded host, PID, lock kind, command, acquisition time, identity verification, configured endpoint and observed reachability where meaningful; display missing/unverified fields explicitly |

Operating mode and availability are separate dimensions. An active serving lock is not evidence that the MCP endpoint responds. Verified maintenance is normal. An unlocked instance is not necessarily ready; an offline service or uninitialized database is normally informational. Unknown lock, identity, endpoint or failed observations must remain unknown. A serving owner with demonstrably unavailable expected MCP service requires attention; do not infer failure during startup, a legitimate stop or an unverified network path.

Use a bounded, lightweight MCP protocol connectivity check (e.g. initialize/discover the existing query tool, disconnect cleanly), without executing retrieve_docs, generating an embedding or adding a new MCP tool. Distinguish configured endpoint from verified live endpoint; existing serve host/port CLI overrides may differ from the configuration and are not necessarily observable. If actual endpoint/instance cannot be established, display unknown or an explicitly labeled configured-endpoint observation, not a falsely verified service failure/health. Do not change serving/lock payloads to solve this. Never probe arbitrary externally supplied URLs; restrict to approved local service target/loopback for PoC demonstration.

### 2.2 Knowledge Base

| Section | Required information |
| --- | --- |
| Overview | Manifest-recorded indexed document/chunk counts, last successful recorded index update, pending path additions/deletions |
| Document inventory | Search/filter by relative filename, format, manifest chunk count, indexed timestamp, status: indexed path / added (not indexed) / deleted (still recorded) |
| Document details | Manifest-backed chunk identifiers/counts and recorded time; metadata only, not stored text, vectors or original file download |
| Database composition | Simple charts/statistics of documents and recorded chunks by format; no embedding projection |
| Configuration overview | Read-only effective configured ingestion/chunking, embedding, storage, retrieval (Top-K/threshold), service and dashboard parameters; identify defaults and distinguish configuration from verified active server settings |

Pending changes = compare supported document paths (existing discovery rules) to manifest entries. A path present in both is an indexed path, **not proof that content is current**. A path only in the directory is added; a path only in the manifest is deleted but still recorded/indexed in that manifest. Show all outstanding paths since recorded indexing state, not merely the past 24 hours. No file modification detection, SHA-256 content hashing, historical deletion tracking or mtime inference in the dashboard. Missing/unreadable documents directory or manifest must not be presented as an empty/fully synchronized corpus; show unavailable and error details. The existing CLI sync continues to detect added, modified, deleted and unchanged documents by content hash; same-name replacement is deliberately not detected by the dashboard. Display this limitation next to pending counts.

## 3. Seven alert categories (maximum)

One active category may contain relevant detail for multiple observations; avoid duplicate alerts/flooding. Prioritize critical issues; unverified checks may show information/unknown rather than a fabricated error. Alerts are derived from observations, not historical log claims.

| ID | Category | Severity / condition | Guidance |
| --- | --- | --- | --- |
| E1 | Stale or unverifiable lock | Warning; stale or unknown per existing lock diagnosis | check-lock; verify owner/idleness and follow existing explicit release-lock procedure if appropriate; never automatically release |
| E2 | Expected MCP service unavailable | Critical when verified serving is expected and verified endpoint is demonstrably unresponsive outside normal transitions | Inspect service process, endpoint and logs; follow normal CLI lifecycle |
| E3 | Invalid configuration | Critical; validation failure using existing loader | Correct config.yaml using CLI/host workflow |
| E4 | Invalid knowledge state | Critical on verified missing/invalid initialized state, unreadable manifest, ownership mismatch or verified consistency issue | Inspect status; follow existing build/adopt/rebuild guidance as appropriate; ordinary uninitialized state is informational |
| E5 | Incompatible indexing configuration | Warning; backend says reindex/rebuild required | Stop service, sync/rebuild as advised by existing compatibility rules |
| E6 | Pending document changes | Warning; supported added/deleted paths outstanding | Stop service, run sync, validate, restart; same-path changes are not tracked |
| E7 | Interrupted maintenance | Critical on existing evidence of incomplete maintenance (e.g. interrupted-rebuild marker); suspected interruption must be labeled as suspected | Validate/recover via existing administrator procedure before serving |

Never claim exhaustive crash detection: current backend has interrupted-rebuild evidence but not a general persistent sync transaction journal. A left-over maintenance lock can indicate interruption but is not proof of index corruption. A normal maintenance operation must not produce spurious inconsistency alerts from transient file changes. A failed diagnostic is not a successful check.

## 4. Monitoring and safe observation

| Observation | Trigger / nominal schedule |
| --- | --- |
| Lock/owner | Lightweight polling every 5 s |
| MCP reachability | Every 15 s when serving is expected; bounded timeout, no query/embedding |
| Configuration and manifest | On startup and file metadata change; check metadata inexpensively (e.g. every 30 s), reload only on change or explicit refresh; re-evaluate following maintenance completion |
| Document-path inventory | On first opening Knowledge Base, explicit refresh or manifest change as appropriate; cache results; no content reads/hashing |
| Ownership/known interrupted maintenance | Lightweight existing metadata checks on startup/relevant state change and explicit refresh; no database open |
| Full database integrity | **Outside dashboard**, administrator runs existing CLI validation on an appropriately idle bundle according to existing operational guidance; never invoke the heavy status() path periodically or from dashboard HTTP requests |

The last row reconciles DB-AC2/4 with the approved no-lock/no-Chroma/no-chunk-explorer policy. A valid manifest/ownership marker is not a live index consistency check. Display "not verified by dashboard — run status with the service stopped and bundle idle" unless a genuinely verified, applicable result is available through an existing safe source; do not create a new persisted status artifact or add a new backend validation mechanism. Label any cached observation with its timestamp and source, and mark stale/unavailable when it cannot be refreshed safely. No new lock type or inspection lock.

Use a shared, temporary, process-local diagnostic cache (not a database) across both tabs and browser sessions, with bounded work, coalescing/rate limiting, suitable error handling and no overlapping duplicate checks. Use simple polling/change detection, not file-watcher infrastructure or a permanent daemon. Avoid full document scans in lightweight health polling. No heavy checks while serving or maintenance is active. If lock/config/manifest changes during a read, treat inconsistent/intermediate snapshots as unverified; retry later without mutation, not a false integrity failure. Pause/defer unsafe observation. A refresh button is observation only, not a maintenance control. Stop monitoring when the dashboard process stops.

## 5. D1/D2 — Stack and integration

- Starlette + Uvicorn, simple static HTML/CSS/vanilla JavaScript, JSON over HTTP; no Node.js build, React, Streamlit or external CDN dependency. Use simple browser-rendered charts.
- Native existing uv/CPython 3.12 environment; declare directly used dependencies explicitly in pyproject.toml and regenerate uv.lock without unrelated upgrades. Package static assets with the implementation; use existing locked compatible versions wherever possible.
- Dashboard module imports existing config, manifest, discovery, lockdiag, ownership and compatibility helpers; prefer existing structured results and narrow pure observational adapters over CLI-output parsing/subprocesses. Do not call mutating CLI paths. Existing heavy status() / store opening is not a dashboard integration path.
- No changes to existing core RAG logic. Additive integration only (new dashboard module/assets, isolated CLI command registration, optional configuration section and direct dependency declarations, tests/minimal technical instructions). If extracting a pure diagnostic helper is necessary, preserve exact existing behaviour and tests; no rewrite of core logic. Ask before any semantic change.
- Expose only instance-bound presentation endpoints (e.g. GET /api/health, /api/alerts, /api/documents, /api/config); observation-only refresh may be bounded separately. Exact endpoint names are implementation details. Do not expose arbitrary filesystem reads, bundle switching, shell/CLI execution, database/MCP admin tools or raw sensitive logs. Escape all displayed filenames/error text and render as data, not HTML. Restrict host binding to loopback and serve assets locally; no public exposure or claim that loopback is authentication.

## 6. D3/D4 — Instance and lifecycle

One dashboard observes one bundle selected at launch, using the same installation as the corresponding RAG. Independent process, port and cache per instance. No registry, central service or cross-instance routing.

Add to existing CLI:

```bash
haai-rag dashboard --bundle ./prace-rag
haai-rag dashboard --bundle ./prace-rag --port 8500
```

Optional unified configuration section (defaults if absent):

```yaml
dashboard:
  host: 127.0.0.1
  port: 8500
```

Keep existing config defaults/validation unchanged for other sections. Validate dashboard port and limit bind address to loopback; explicit port override applies only to this invocation. Dashboard may observe an uninitialized bundle or report invalid RAG configuration; if safe startup cannot resolve its own settings, refuse clearly and provide corrective guidance; a running dashboard must show subsequent invalid configuration rather than crash. Do not silently fall back to different RAG settings. No authentication or login feature for PoC 1; restrict to intended authorized admins, authorized synthetic data and an approved network path. Loopback/tunneling are not a substitute for production authorization/isolation (other host users may reach loopback).

Start foreground/on demand independently of MCP; Ctrl+C/SIGTERM cleanly stops only dashboard and its checks. Port conflict produces useful error without affecting existing service. Start/stop does not change knowledge state or acquire a lock. Separate ports for multiple instances; no persistent supervision, login hooks or automatic launch.

Example, subject to approved PRACE hosting policy (illustrative ports/alias):

```bash
# PRACE test login pod, approved bounded session
haai-rag dashboard --bundle ./prace-rag --port 8500
# Admin laptop
ssh -N -L 8500:127.0.0.1:8500 prace-login
# Browser: http://localhost:8500
```

The dashboard is optional and separate from the MCP endpoint. Hosting authorization, resource suitability and local tunnel permissions must be confirmed before actual login-pod testing. No official deployment, GitLab changes or unrestricted unauthenticated endpoint.

## 7. D5 — Acceptance and handover

The seven approved dashboard acceptance criteria (DB-AC1–DB-AC7) and executable verification requirements are in [TASK/RAG-06.md](../../TASK/RAG-06.md). They cover real-data content, status/alert accuracy, knowledge inventory, read-only boundaries and preservation of RAG logic, efficient refresh, independent lifecycle/instances, browser demonstration and regression verification. Controlled scenarios must verify both success and failure/unknown states; report unrun checks and blockers. No pixel-perfect styling requirement, arbitrary performance SLA or production-scale benchmark.

Dashboard verification is a milestone within RAG-06, **not completion of RAG PoC 1**. Lead review/patches, separate administrator/researcher documentation, hands-on PRACE demonstration, full design AC1–AC10 acceptance and any separately authorized safety corrections remain for the overall RAG-06 wrap-up. Do not mark those as complete from dashboard tests.

## 8. Decision register

| Decision | Approved policy |
| --- | --- |
| Purpose/content | Read-only System Health (priority) + Knowledge Base tabs; seven alert categories maximum |
| Hosting/access | On same cluster host as RAG, independent on-demand loopback service, SSH forwarding; authentication deferred |
| Monitoring | Lightweight polling, change-triggered metadata reload, cached/on-demand path inventory; deep consistency checks via CLI outside dashboard |
| Data | Manifest-first; added/deleted paths only, no modified-document detection or 24-hour history |
| Removed scope | Chunk explorer and embedding visualization; no direct database reads or dashboard locks |
| D1 | Starlette/Uvicorn + static HTML/CSS/vanilla JS |
| D2 | Direct module reuse, preserve existing RAG logic and control boundaries |
| D3 | One dashboard per bundle, independent cache and port |
| D4 | haai-rag dashboard --bundle DIR [--port PORT], optional dashboard configuration, independent lifecycle |
| D5 | Seven functional verification criteria in task file; agent verification then lead acceptance |
