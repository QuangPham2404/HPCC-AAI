# TASK — TOOLS-05: System verification, portability and documentation

## 1. Implementation Instructions

**Task ID:** TOOLS-05  
**Objective:** Verify all approved PoC criteria end to end and prepare an evidence-backed handover, not a production deployment or lead acceptance claim.  
**Prerequisites / dependencies:** TOOLS-01–04 agent-verified and pushed; no outstanding task-gate blocker.

### References

- [TOOLS-DESIGN.md](../planning/design/TOOLS-DESIGN.md) — §§1–12, especially §10 AC1–AC11 and deferred scope
- [TOOLS_IMPLEMENTATION_PLAN.md](../planning/TOOLS_IMPLEMENTATION_PLAN.md)
- [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md), [PROGRESS.md](../PROGRESS.md)
- [Implementation README](../implementation/README.md), [pyproject.toml](../implementation/pyproject.toml), [uv.lock](../implementation/uv.lock); existing verified Skills/RAG patterns and tests.

### Execution and verification rules

- Read and follow [TOOLS-DESIGN.md](../planning/design/TOOLS-DESIGN.md), [TOOLS_IMPLEMENTATION_PLAN.md](../planning/TOOLS_IMPLEMENTATION_PLAN.md) §3, [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md) and the relevant [PROGRESS.md](../PROGRESS.md) entries before implementation. The approved design is authoritative; the common plan's environment, incremental testing, PRACE and handover rules are required for this task.
- Test each capability during implementation; add reproducible tests, fix/retest immediately, run all accumulated Tools suites at this gate. Use the existing Python 3.12/uv/PyYAML/official MCP SDK stack and locked dependency versions. Protect both RAG and Skills: test in isolated environments; never change the live shared venv, services, data or existing implementation to make tests pass.
- On explicit assignment of this task, perform the bounded PRACE checks below in a fresh disposable task-owned user directory under `~/haai-tools-test/<run-id>/` via `ssh prace-login`. Push and verify exact SHA before archive/sync; verify stamp and manifest; use bounded CPU Slurm jobs for heavier tests, short permitted login-pod checks only. Record evidence before cleanup. Stop if access or policies prevent a required verification.
- No additional frameworks, production deployment, official release/MR, persistent tool-call tracking, privileged operations, actual HPC tool curation or Layer 2 work. Record actual outcomes and limits; only mark agent-verified after the gate passes, push the report and progress update, leave lead acceptance pending.

### Implementation requirements

1. Conduct an independent clean-checkout verification using the committed dependency lock, native Python/uv environment and additive packaging. Verify all three CLI entrypoints, dependency consistency, no unapproved lock/version changes, unchanged RAG/Skills core and existing tests. Run complete RAG and Skills regressions plus accumulated Tools suites. Confirm Tools core/CLI/MCP functionality with RAG/Skills services/data unavailable and no model/harness required.
2. Run end-to-end administrator scenario with synthetic packages and two configured bundles, different content, paths and distinct loopback ports. Validate, refresh, inspect catalogue, publish, serve, list/call, withdraw with active tool (new calls refused and admitted call finishes), edit and republish, check new metadata/result, remove after withdrawal, verify independent instance unaffected, stop and verify status. Include invalid/unsafe/corrupt and execution-limit cases in scenario or accumulated tests. Document which checks are automated vs manual.
3. Demonstrate actual PRACE filesystem/NFS coordination and safe bounded execution across login pod and CPU jobs, and workstation SDK client through approved SSH forwarding. Refer to prior exact-commit cross-host evidence and reverify critical gate/drain on final implementation. Preserve only disposable synthetic content; no production tool authoring/cluster probing.
4. Create `docs/TOOLS-ADMIN-GUIDE.md` and `docs/TOOLS-RESEARCHER-GUIDE.md`, matching RAG/Skills handbook structure. Admin: shared venv activation and short commands, bundle/package manifest, dependency pre-test, config/limits, validate/refresh/publish/unpublish/drain, recovery/unsafe states, catalogue/status, service stop and hands-on acceptance checklist. Researcher: approved SSH, MCP registration following existing guides, native tool usage and errors, security and current restrictions, clearly label SDK verification vs unrun harness tests. Update root documentation index and implementation README surgical pointers. No combined long-path-only handbook.
5. Trace every TOOLS-DESIGN §10 AC1–AC11 to actual evidence (suite names/tests, commands/tested commit, remote stamp/job IDs and outcomes). Report residual implementation limitations honestly, especially trust/OS identity, cooperative storage, process lifetime limits, no persistent tracking, no workload or production authorization, no LLM selection tests, and one-host simulated portability. Fix/retest within approved scope; stop if material decision/blocker requires lead. Mark agent-verified only if every criterion verified; project lead acceptance remains pending and no new workstream may begin.

### Testing during implementation and PRACE scope

- Full accumulated Tools and complete existing RAG/Skills regression chains locally and PRACE from fresh isolated locked environments. Include environment smoke and dependency check, lockfile/source diffs against accepted/verified baseline; capture all suite counts and failures/reruns. Do not skip slow suites or move them onto login pod; bounded CPU jobs/array if necessary, within quota and policy.
- Real two-bundle, two-service admin and SDK scenario on local and PRACE; final login-pod remote via SSH demonstration short, bounded and harmless; archive evidence of live maintenance, gate/drain and cross-host NFS check before cleaning. Critical failure safety tests (including previous Skills-style symlink and snapshot failures, real child lifetime and admission races) remain green.
- Verify all handbooks/CLI commands and links against actual implementation, including activated venv, available tool names/test fixtures, actual schemas/config/runtime/port defaults, recovery and errors. No requirement for agent/LLM demonstration; lead performs hands-on acceptance separately. Record sanitized evidence under `testing/tools05/` and actual remote process/tree cleanup.

### Acceptance criteria and verification

| ID | Required outcome | Required evidence |
| --- | --- | --- |
| T05-1 (AC1–AC5, AC9) | Full library and maintenance workflow | End-to-end two-bundle scenario, integrity/coordination regressions and live withdrawal, all six commands |
| T05-2 (AC6–AC8) | Complete execution and native MCP contract | Accumulated real runtime/limits/cleanup/protocol tests, live calls, refusal and errors |
| T05-3 (AC10) | PRACE and isolation | Exact-commit NFS cross-host and SSH-forwarded client evidence, independent bundles, job logs and cleanup |
| T05-4 (AC11) | Foundation compatibility | Fresh locked env, full Tools/RAG/Skills chains, dependency check, all entrypoints, independence and unchanged baseline |
| T05-5 (AC1–AC11 traceability) | Documentation and lead handover | Both guides, README pointers, matrix to actual verified evidence; task report/PROGRESS committed, lead acceptance pending |

## 2. Progress Report

- **Status:** Not started.
- **Last updated:** 25 December 2026 (task prepared; not assigned).
- **Implementation summary / files:** Pending.
- **Verification and evidence:** Pending; include exact commands, counts, tested SHA, PRACE stamp/job IDs, failures/retests and cleanup.
- **Remaining limitations / blockers:** Pending.
- **Handover:** Pending.
- **Project-lead acceptance:** Pending.

<!-- Agent: update this section, not Section 1, and PROGRESS.md after starting and at handover. -->
