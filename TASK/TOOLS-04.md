# TASK — TOOLS-04: Native MCP service and remote access

## 1. Implementation Instructions

**Task ID:** TOOLS-04  
**Objective:** Expose the verified library and execution engine via ordinary native MCP tools, with correct dynamic server-side availability and lifecycle.  
**Prerequisites / dependencies:** TOOLS-03 verified and pushed, including real execution, withdrawal and PRACE cleanup tests.

### References

- [TOOLS-DESIGN.md](../planning/design/TOOLS-DESIGN.md) — §§6–9; AC3–AC9/AC10/AC11 as applicable
- [TOOLS_IMPLEMENTATION_PLAN.md](../planning/TOOLS_IMPLEMENTATION_PLAN.md)
- [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md), [PROGRESS.md](../PROGRESS.md)
- [Implementation README](../implementation/README.md), [pyproject.toml](../implementation/pyproject.toml), [uv.lock](../implementation/uv.lock); existing verified Skills/RAG patterns and tests.

### Execution and verification rules

- Read and follow [TOOLS-DESIGN.md](../planning/design/TOOLS-DESIGN.md), [TOOLS_IMPLEMENTATION_PLAN.md](../planning/TOOLS_IMPLEMENTATION_PLAN.md) §3, [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md) and the relevant [PROGRESS.md](../PROGRESS.md) entries before implementation. The approved design is authoritative; the common plan's environment, incremental testing, PRACE and handover rules are required for this task.
- Test each capability during implementation; add reproducible tests, fix/retest immediately, run all accumulated Tools suites at this gate. Use the existing Python 3.12/uv/PyYAML/official MCP SDK stack and locked dependency versions. Protect both RAG and Skills: test in isolated environments; never change the live shared venv, services, data or existing implementation to make tests pass.
- On explicit assignment of this task, perform the bounded PRACE checks below in a fresh disposable task-owned user directory under `~/haai-tools-test/<run-id>/` via `ssh prace-login`. Push and verify exact SHA before archive/sync; verify stamp and manifest; use bounded CPU Slurm jobs for heavier tests, short permitted login-pod checks only. Record evidence before cleanup. Stop if access or policies prevent a required verification.
- No additional frameworks, production deployment, official release/MR, persistent tool-call tracking, privileged operations, actual HPC tool curation or Layer 2 work. Record actual outcomes and limits; only mark agent-verified after the gate passes, push the report and progress update, leave lead acceptance pending.

### Implementation requirements

1. Implement thin native list/call handlers using the official pinned Python MCP SDK 1.30.0 and Streamable HTTP (FastMCP if suitable; native SDK handlers if necessary). Do not add a discovery/search/execute meta-tool or generic command wrapper. Each verified available published package becomes one advertised tool name/description/input schema from its snapshot, never from draft or untrusted registry copy. Reject duplicate names; no admin endpoints, source/binary delivery, file browsing or shell interface.
2. Native list must reflect current publish/withdraw state on subsequent requests without restart, hide withdrawing/missing/corrupt/unsafe entries, and fail closed on invalid registry. Native call must recheck current state/schema/admission/identity, dispatch only through core governance and return structured bounded result/explicit MCP error. Unknown and stale withdrawn names never launch. Do not rely on client caching/notifications to enforce security. Client auto-refresh, tool-list feedback and LLM behaviour are out of scope; no harness-specific logic.
3. Add `haai-tools serve --bundle DIR` with admin-configured distinct loopback endpoint, foreground lifecycle, safe startup and duplicate-server guard per bundle (or equivalent verified shared admission limits). Service remains responsive during bounded execution and drain; cannot bypass prior limits or admit after shutdown. Ctrl+C/SIGTERM stop admission, allow controlled bounded cleanup and release appropriate state only when proven safe. Report actual startup/config/registry/cleanup failures.
4. Complete `status` service observation following existing verified patterns; bounded endpoint probe and identity/ambiguity reporting (no fabricated liveness from configured port alone, no persistent dashboard/call history). Ensure the six CLI commands remain complete and maintenance works with server running.
5. Use independent official SDK client and reusable command/test runners for demonstration; no requirement to install or test OpenCode/Codex/Claude LLM behaviour. Document connection/contract instructions, distinguishing actual protocol testing from future hands-on harness acceptance.

### Testing during implementation and PRACE scope

- Test real server process and independent SDK client: native discovery metadata/schema, empty initial list, valid calls for supported runtime fixtures, validation and all required errors, live publish/withdraw/re-publish with changed schemas, old name refusal after withdrawal even if client remembers it, list excludes draft/corrupt/unsafe/withdrawing content, no admin or arbitrary execution endpoints.
- With live server, invoke bounded tool and withdraw via CLI while in flight; verify blocked new calls, active normal completion/timeout, safe final retirement and unrelated tool availability. Test two instances, duplicate service, concurrent requests/limits and graceful shutdown with in-flight child cleanup; unexpected failure must keep uncertain state closed. Reuse all Tools prior regression suites.
- PRACE: exact-commit bounded loopback service on login pod, short harmless SDK calls via workstation SSH forwarding; verify native list/call and live withdrawal/republish while server stays running, status/stop and cleanup. Heavy automated suites in bounded CPU jobs. No external/public bind, persistent service or LLM harness test. Evidence under `testing/tools04/`.

### Acceptance criteria and verification

| ID | Required outcome | Required evidence |
| --- | --- | --- |
| T04-1 (AC8, AC3) | Native MCP discovery | Real protocol list shows only approved definitions and changes live |
| T04-2 (AC6–AC8) | Native call and errors | SDK calls dispatch through verified core, enforce inputs/governance; stale names and invalid tools refused |
| T04-3 (AC5, AC7, AC9) | Live maintenance and lifecycle | Real server/CLI drain, responsiveness, duplicate guard, bounded status and safe shutdown |
| T04-4 (AC10, AC11 partial) | Remote and independent operation | Isolated local/PRACE SDK demos via SSH, two bundles, accumulated tests and cleanup |

## 2. Progress Report

- **Status:** Not started.
- **Last updated:** 25 December 2026 (task prepared; not assigned).
- **Implementation summary / files:** Pending.
- **Verification and evidence:** Pending; include exact commands, counts, tested SHA, PRACE stamp/job IDs, failures/retests and cleanup.
- **Remaining limitations / blockers:** Pending.
- **Handover:** Pending.
- **Project-lead acceptance:** Pending.

<!-- Agent: update this section, not Section 1, and PROGRESS.md after starting and at handover. -->
