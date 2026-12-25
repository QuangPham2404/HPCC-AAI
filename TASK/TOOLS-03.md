# TASK — TOOLS-03: Asynchronous execution and governance

## 1. Implementation Instructions

**Task ID:** TOOLS-03  
**Objective:** Implement native local subprocess dispatch, JSON I/O, bounded governance and real execution-lifetime integration with publication withdrawal.  
**Prerequisites / dependencies:** TOOLS-02 verified and pushed, including actual PRACE NFS coordination.

### References

- [TOOLS-DESIGN.md](../planning/design/TOOLS-DESIGN.md) — §§4.3–4.4, 6, 7, 9; AC5–AC7/AC11
- [TOOLS_IMPLEMENTATION_PLAN.md](../planning/TOOLS_IMPLEMENTATION_PLAN.md)
- [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md), [PROGRESS.md](../PROGRESS.md)
- [Implementation README](../implementation/README.md), [pyproject.toml](../implementation/pyproject.toml), [uv.lock](../implementation/uv.lock); existing verified Skills/RAG patterns and tests.

### Execution and verification rules

- Read and follow [TOOLS-DESIGN.md](../planning/design/TOOLS-DESIGN.md), [TOOLS_IMPLEMENTATION_PLAN.md](../planning/TOOLS_IMPLEMENTATION_PLAN.md) §3, [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md) and the relevant [PROGRESS.md](../PROGRESS.md) entries before implementation. The approved design is authoritative; the common plan's environment, incremental testing, PRACE and handover rules are required for this task.
- Test each capability during implementation; add reproducible tests, fix/retest immediately, run all accumulated Tools suites at this gate. Use the existing Python 3.12/uv/PyYAML/official MCP SDK stack and locked dependency versions. Protect both RAG and Skills: test in isolated environments; never change the live shared venv, services, data or existing implementation to make tests pass.
- On explicit assignment of this task, perform the bounded PRACE checks below in a fresh disposable task-owned user directory under `~/haai-tools-test/<run-id>/` via `ssh prace-login`. Push and verify exact SHA before archive/sync; verify stamp and manifest; use bounded CPU Slurm jobs for heavier tests, short permitted login-pod checks only. Record evidence before cleanup. Stop if access or policies prevent a required verification.
- No additional frameworks, production deployment, official release/MR, persistent tool-call tracking, privileged operations, actual HPC tool curation or Layer 2 work. Record actual outcomes and limits; only mark agent-verified after the gate passes, push the report and progress update, leave lead acceptance pending.

### Implementation requirements

1. Implement independent asynchronous execution core taking only a registered tool name and JSON arguments, never arbitrary command, interpreter/path or shell fragment. Fixed runtime dispatch: HAAI Python interpreter, trusted Bash executable or approved native entrypoint. Use async subprocess argv, no shell interpolation; pass serialized object via stdin, close stdin, capture stdout/stderr concurrently. Define safe working directory and environment; do not write published material or inherit unnecessary secrets; if needed use bounded disposable per-call scratch. No user-defined execution command, no sudo, compute jobs or background tasks.
2. Before launch, enforce current admission, verified snapshot identity/contents and approved input schema/bounds; use the pinned revision for execution. Invalid input, unsupported constraints, withdrawn/busy or integrity refusal must never spawn a process. Implement documented strict JSON handling (one valid result, stdout); map exit code, dependency failure, invalid result, output cap, timeout and launch errors to explicit bounded core result/error types. JSON values may be enveloped to preserve native MCP result compatibility later. Sanitize diagnostic content; no automatic dependency installs/retries or persistent invocation log.
3. Implement configurable bounded default/hard timeout, per-tool override capped at max, instance concurrency and accepted call rate limits, input/package/schema/work bounds and streamed combined output collection cap (not post hoc truncation after buffering). Apply backpressure/reject busy before unbounded work/queuing; per-bundle limits must not be silently multiplied by independent executor instances. Ensure capacity release on success, refusal, exception, cancellation and timeout. Govern one active service per bundle or equivalent verified shared limits; complete service guard in TOOLS-04 if appropriate.
4. Implement native process lifetime cleanup (process groups or equivalent) for normal children, timeout, cancel, failed launch and shutdown. Bound pipe draining and cleanup; terminate/reap task-owned children including descendants holding inherited pipes. No busy polling or external process monitor. If cleanup cannot be verified, fail closed, report uncertainty and retain pinned snapshot rather than claiming withdrawal completed.
5. Integrate real execution with TOOLS-02 admission and drain. Tool in flight finishes or reaches enforced timeout; withdrawal closes new admission and cannot retire until process/descendant lifetime resolved. Other tools remain available while capacity permits; no global lock held over execution. Test cancellation and unexpected serving/executing process death, including ordinary surviving descendants; a lost process-owner lock alone is not evidence of idleness. Use minimal transient coordination/uncertain-state recovery, no persistent call history; safe existing-command recovery after proven idle; document limits against malicious escaping descendants and admin path races. Do not attempt sandbox/privilege escalation or promise resource quotas.
6. Provide test-callable core/fixtures, not a new researcher/admin execution CLI. Do not add MCP yet. Document exact defaults, JSON protocol, runtime/dependency failures and cleanup/withdrawal guarantees for later handbooks.

### Testing during implementation and PRACE scope

- Test real Python, Bash and native fixtures with JSON args/results, empty object, correct mode/entrypoint, strict JSON, no arbitrary shell interpolation (inert special-character data), unsupported/malformed args without process creation, missing dependency and runtime, nonzero/invalid/missing output, capped stdout/stderr and noisy child, launch failure, timeout and ordinary descendants, cancellation, capacity recovery, rate/concurrency bounds and event-loop responsiveness. Build tiny native fixture from reviewed source under safe test directory; if host compiler unavailable stop/report.
- Use bounded real concurrent executions and admin CLI to retest TOOLS-02 admission/drain and revision identity, including failed/timed-out calls, invocation vs withdrawal race, other tool availability when capacity exists, failure injected during launch/cleanup, and executor crash with child still potentially alive. Confirm no premature retirement, no new execution while withdrawn/uncertain, safe recovery and no leaked task-owned processes. Test duplicate uncoordinated executors cannot evade bounds.
- PRACE: run accumulated suites and real runtime/native compiler/child lifetime tests in bounded CPU job(s) against NFS-backed disposable bundles; short permitted login-pod demonstration of a harmless probe only, not stress testing. Demonstrate actual operation and limits, not a production load or resource-quota guarantee. Record evidence under `testing/tools03/`.

### Acceptance criteria and verification

| ID | Required outcome | Required evidence |
| --- | --- | --- |
| T03-1 (AC6) | Native runtime and JSON contract | Real Python/Bash/native subprocess tests and structured successes/errors; invalid args cannot launch |
| T03-2 (AC7) | Bounded async execution | Timeout, child cleanup, caps, rate/concurrency/busy handling, responsiveness and release tests |
| T03-3 (AC5) | Real lifetime withdrawal and failure safety | CLI + real execution race, drain/timeout/cancel/crash and uncertain cleanup tests; bounded recovery and sentinel preservation |
| T03-4 (AC10, AC11 partial) | Native PRACE execution | Full accumulated local/PRACE suite, actual runtimes on cluster with tested SHA, child/process cleanup |

## 2. Progress Report

- **Status:** Not started.
- **Last updated:** 25 December 2026 (task prepared; not assigned).
- **Implementation summary / files:** Pending.
- **Verification and evidence:** Pending; include exact commands, counts, tested SHA, PRACE stamp/job IDs, failures/retests and cleanup.
- **Remaining limitations / blockers:** Pending.
- **Handover:** Pending.
- **Project-lead acceptance:** Pending.

<!-- Agent: update this section, not Section 1, and PROGRESS.md after starting and at handover. -->
