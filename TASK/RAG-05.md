# TASK — RAG-05: Remote MCP Exposure

## 1. Implementation Instructions

**Task ID:** RAG-05  
**Objective:** Expose the completed HAAI RAG backend to locally running researchers' agents through an independently hosted, read-only MCP server. Deliver and actually test the remote service boundary, without reimplementing ingestion, storage or retrieval.  
**Prerequisites / dependencies:** RAG-01–04 and their review follow-ups are agent-verified (backend baseline 175a52a, 96/96 tests on WSL and PRACE). Confirm current repository state and reuse the existing unified configuration, admin CLI, Retriever, instance ownership checks, maintenance lock and uv/CPython 3.12 environment.

### References

- **Architectural source of truth:** [RAG-DESIGN.md](../planning/design/RAG-DESIGN.md), particularly §6, §7 (D4), §8 (D5), §9 and AC6–AC10. Do not revise or substitute approved design decisions.
- [RAG-01](RAG-01.md), [RAG-02](RAG-02.md), [RAG-03](RAG-03.md), [RAG-04](RAG-04.md), [PROGRESS.md](../PROGRESS.md), [implementation plan](../planning/RAG_IMPLEMENTATION_PLAN.md).
- **Optional implementation reference:** AMD/Silogen's [hpc-assistant](https://github.com/silogen/hpc-assistant), cloned alongside this repository at `../AMD-hpc-assistant/` in the local HAAI workspace; see also [AMD RAG investigation](../planning/investigation/AMD-RAG.md) and [deployment investigation](../planning/investigation/AMD-RAG-DEPLOYMENT.md). Inspect the existing implementation for useful patterns as needed, not as an alternative design authority. AMD's local deployment and general-purpose Chroma MCP tool surface are not the approved HAAI interface. Keep the reference clone read-only and retain applicable license notices if adapting code.

### Implementation requirements

**O1 — MCP server and thin retrieval wrapper**
- Implement a native Python MCP server using the official Python MCP SDK (FastMCP) with Streamable HTTP transport. Start with the already locked `mcp` 1.30.0 / `>=1,<2` dependency; verify compatibility before changing dependencies.
- Bind each server process to one administrator-selected knowledge bundle. Expose exactly one public MCP tool, `retrieve_docs(query: str)`, delegating to the existing RAG-04 retrieval interface (`Retriever(bundle_dir).search(query)`) and returning its structured results. Preserve the original chunk text, source, chunk ID, distance semantics and page/location when present. No server-side answer generation, re-embedding during startup, or duplicate retrieval implementation.
- No admin/mutation tools, configuration overrides, arbitrary file access or alternate-bundle selection over MCP. Reject invalid queries and unsupported user arguments without allowing them to affect retrieval. Return understandable errors and explicit empty results without exposing confidential host details or silently building missing storage.

**O2 — Unified configuration and administrator serving interface**
- Extend the existing optional per-bundle YAML file with a dedicated service section for necessary host, port and endpoint settings, with documented safe defaults (loopback binding, conventional MCP endpoint; exact schema is an implementation decision). Keep ingestion/storage/retrieval settings in that same file. A bundle without config still works through defaults.
- Provide `haai-rag serve --bundle <directory>` via the existing CLI, with any optional service-only overrides clearly documented and administrator-controlled. Validate service settings and make effective endpoint available in startup output; fail clearly on invalid configuration or port conflicts. No change to user tool input.
- Document native start, stop and restart with ordinary user permissions; no container, daemon supervisor or separate mandatory configuration file. Service/config changes require an explicit restart; retrieval-only/service-only changes do not require reindexing.

**O3 — Safe lifecycle and maintenance boundary**
- Before serving, validate ownership, manifest/database consistency, indexing compatibility and readiness using existing mechanisms or narrowly scoped reusable validation. Do not serve missing, foreign-owned, inconsistent or interrupted-maintenance state; fail closed, explain corrective admin actions, and do not auto-rebuild/adopt/recover on startup.
- Integrate with RAG-03's maintenance coordination. Enforce atomic mutual exclusion between the live service and all mutating commands (build/sync/rebuild/adopt) on its bundle in both directions. A check-only `is_locked()` at startup is insufficient: eliminate the check/acquire race and hold the serving reservation for the service lifetime. Prevent concurrent same-bundle serving if needed by the chosen mechanism. Ensure separate bundles are independent.
- Address the existing one-hour stale-lock threshold so a long-running live owner is never evicted because of age. Consider PRACE shared storage and differing host/PID namespaces. Safe failure/recovery must not break a live owner's lock; where liveness cannot be proven, fail closed with documented manual recovery. Verify graceful shutdown and startup-failure cleanup; document crash recovery limitations. Preserve existing rollback, ownership and path-safety protections.
- Follow the agreed stop → admin update/sync or rebuild → validate → restart workflow. No hot reload, concurrent database mutation, automatic sync or zero-downtime orchestration.

**O4 — Live hosting and MCP client connectivity**
- Actually launch the MCP server as a separate process and connect with an independent MCP client using Streamable HTTP, not merely imports, mocks, unit tests, direct Python retrieval calls or an HTTP health check. Test MCP initialization, tool discovery and a real `retrieve_docs` call; compare its results to the same instance's direct retrieval. Exercise negative cases and graceful stop/restart.
- Establish the native remote hosting path on PRACE for a bounded smoke test only if the hosting policy permits it. Confirm login-pod permissions, CPU/memory/storage suitability and allowed connectivity before starting a service. Prefer loopback and an approved SSH forward to the WSL client; verify actual connectivity, transport and endpoint. No application-level authentication is required for the PoC, but never expose an unauthenticated service publicly. Use only synthetic authorized documents.
- Run the independent client from local WSL against the actual remotely hosted server; document connection and version-compatible OpenCode MCP registration instructions and verify tool discovery in OpenCode if practical. The full agent/LLM-mediated demonstration and final design AC6 acceptance belong to RAG-06. If remote hosting or connectivity is not permitted/available, complete local live protocol tests, record the exact blocker and stop for lead review; do not claim remote success or unilaterally change deployment topology.

**O5 — Independent plug-and-play instances**
- Launch two independent MCP server processes using the same unchanged code, distinct synthetic bundles, persistent databases, configurations and endpoints. Verify different corpora and admin-controlled retrieval settings; no cross-instance results, shared global database or interference during maintenance of the other instance.
- Document how an administrator adds another cluster by preparing its bundle, building its database and starting its server with a distinct endpoint (on the same host or a separate host). This is a portability demonstration, not deployment to GAAS/Wildfly production clusters.

### Execution and scope boundaries

- Follow [AGENTS.md](../AGENTS.md) and **[DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md)**. Develop locally in WSL using the established uv environment. Add only required dependencies; commit dependency specification and lockfile together and rerun the environment smoke checks if changed.
- Reusable code and operating instructions belong in `implementation/`; tests, synthetic fixtures, a repeatable MCP client test harness and sanitized evidence in `testing/rag05/`. Do not commit real private documents, secrets, generated databases, caches, model weights or environments.
- Local implementation → local verification → task-scoped GitHub commit/push to `main` → verify pushed SHA → selectively synchronize with **git archive of that exact pushed commit** and verify PRACE state stamp → authorized remote testing. Repeat for fixes. No uncommitted working-tree sync or remote-only source edits.
- This task authorizes bounded PRACE testing and selective synchronization into a fresh dedicated user-owned directory such as `~/haai-rag05-test`, with synthetic fixtures and disposable outputs. Use normal account access via `ssh prace-login`. Check ownership, destination and active jobs/processes before replacing any test tree. Recreate the native environment from the committed lock; perform compute-heavy ingestion/embedding/regression workloads in bounded CPU Slurm jobs with explicit project account, CPU/memory/time requests per workflow. No GPU required. The login pod is for light work; only launch the tightly bounded MCP server smoke test there if policy permits. Establish a finite test duration and clean up test processes/tunnels/jobs on completion or failure. A successful SSH connection is not proof of permission to host a service. No persistent service is authorized.
- **GitHub only.** Do not modify, commit, push or open MRs in the PRACE GitLab repository (`../prace-gitlab-repo/`); no official deployment, releases, shared installations, privileged operations, production access or public unauthenticated binding. Respect policy; report unresolved permission and network constraints instead of bypassing them.
- Keep changes focused on RAG-05 and necessary backend safety integration. Do not start RAG-06 or unrelated Layer 1 work. Run the full relevant regression suites and all acceptance checks. Record exact tested implementation commit, commands, client/tool-call results, remote state stamp, job IDs if applicable and sanitized logs; distinguish pass/fail/not run. Update Section 2 and PROGRESS.md and commit/push handover separately from the tested implementation SHA. Mark Complete (agent-verified) only when every task criterion passes; otherwise fix and retest or mark Blocked with the remaining issue. Project-lead acceptance is separate. Stop for lead review.

**Out of scope:** Full RAG-06 PoC demonstration, production service hosting, application authentication/SSO, containers, server orchestration/supervision, advanced retrieval optimization, skills, tools unrelated to retrieval and self-improvement.

### Acceptance criteria and verification

| ID | Acceptance criterion | Required verification / evidence |
| --- | --- | --- |
| R05-AC1 | Running query-only MCP service | Start a real separate server process locally; use an independent official SDK client via Streamable HTTP to initialize, list tools (exactly retrieve_docs), call a representative query and verify structured original chunks/metadata match direct retrieval. Test empty/invalid queries, no results, unsupported arguments and attempted admin tool calls; no document/index mutation. Save actual sanitized client and server evidence. |
| R05-AC2 | Admin-controlled unified service config | Verify default document-only bundle, valid explicit server/retrieval settings, invalid settings and port conflict handling; confirm query clients cannot change instance, top-k, threshold or service config. Document CLI, effective endpoint and restart semantics. Runtime service settings do not trigger indexing. |
| R05-AC3 | Safe service lifecycle | Test live serving blocks build/sync/rebuild/adopt, active maintenance blocks server startup, concurrent acquire attempts cannot overlap, live aged locks are not evicted, safe release on normal stop and failed startup, and documented safe crash/lock recovery. Missing, incompatible, foreign-owned or inconsistent/interrupted index must fail closed. Demonstrate stop → manual update → validate → restart → changed retrieval, and persistence without rebuilding on normal restart. Include failed maintenance preservation and prior path/ownership/rollback regressions. |
| R05-AC4 | Actual remote MCP connectivity | Verify authorized hosting/network path and launch a bounded real server on PRACE. From WSL, use the client to initialize, list and call the PRACE endpoint, verify results, and stop it; record actual endpoint/transport with sensitive addresses redacted, policy/resource checks, exact SHA and state stamp. A local-only test is not a pass. Document OpenCode registration; final OpenCode agent demonstration is RAG-06. If policy or connectivity prevents this check, report Blocked. |
| R05-AC5 | Independent live instances | Run two real MCP processes with different bundles, databases/configurations and ports; call each, verify isolation and distinct settings; stop/maintain one while the other remains queryable. No hardcoded cluster paths or implementation changes to create second instance. |
| R05-AC6 | Reproducible and regression-tested handover | Run all existing RAG-02/03/04 suites and new RAG-05 suite locally and applicable bounded PRACE integration/regression checks from exact committed snapshot. Provide repeatable setup, serve/stop, maintenance, client connection and recovery instructions, recorded evidence and adequate cleanup. Commit/push implementation and handover; stop before RAG-06. |

These checks support design AC6–AC10 (and persistence AC2). Do not declare the complete RAG PoC or full design AC6 accepted until the actual OpenCode agent demonstration and final verification in RAG-06.

## 2. Progress Report

<!-- Agent: replace this comment with the report when work begins. Keep Section 1 unchanged. Record:
- Status: Not started / In progress / Blocked / Complete
- Last updated:
- Implementation summary and files changed (paths)
- Verification: commands/tests, actual outcomes, evidence and acceptance criteria covered; identify failures or checks not run
- Remaining work, limitations and blockers
- Handover: next action and any relevant environment/setup notes
- Project-lead acceptance: Pending / Accepted (only record Accepted after explicit confirmation)
Update this section during handover and at task completion. Update ../PROGRESS.md as well. -->
