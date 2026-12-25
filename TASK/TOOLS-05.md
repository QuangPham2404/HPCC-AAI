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

- **Status:** Complete (agent-verified); project-lead acceptance pending. No later workstream was started.
- **Last updated:** 25 December 2026.
- **Outcome:** the Software Tools Library PoC 1 is implemented: `haai_tools` package, six-command `haai-tools` CLI, governed execution and native MCP service. All TOOLS-DESIGN §10 criteria have passing evidence (matrix below).
- **Work in this task:**
  - `docs/TOOLS-ADMIN-GUIDE.md`, `docs/TOOLS-RESEARCHER-GUIDE.md`, index entries in `README.md`, pointer in `implementation/README.md`.
  - `testing/tools05/`: packaging and independence tests, the two-bundle administrator scenario, handbook-versus-implementation tests, `prace-crosshost-real.sh`.
  - Two recovery improvements in `coordination.py` found by self-review: one command now both stops an expired orphan and clears its record; a child that was still starting when its service was killed is no longer missed. Tests added in `testing/tools02/`.
- **Tested commits:** implementation `5f76786240bc17cfac231dc318a524318eae781c`; final documentation `1155c9b278f8d51af56b8f38b91fe9b9e425200a` (one sentence in the Administrator Guide; no code difference). Both pushed and verified on GitHub; PRACE stamps identical, manifests OK before and after testing.

| Check | Commit | Result |
| --- | --- | --- |
| Local fresh clone with its own locked environment | `5f76786` | Tools 124/124 (01: 42, 02: 37, 03: 25, 04: 13, 05: 7), RAG 298/298, Skills 182/182, smoke and dependency check passed |
| PRACE CPU job 3446, tasks 1–6 (all `COMPLETED 0:0`) | `5f76786` | Skills 182/182; RAG 297 passed, 1 skipped of 298 (skipped test rerun and passed, see below) |
| PRACE CPU job 3461 (`COMPLETED 0:0`), bundles on NFSv4 | `1155c9b` | Tools 124/124, smoke and dependency check passed |
| Cross-host, simulated calls: `testing/tools02/prace-crosshost.sh` | `5f76786` | 0 failures; race: 351 calls admitted, 49 refused, no lost snapshot over 8 withdraw/publish cycles |
| Cross-host, real tool: `testing/tools05/prace-crosshost-real.sh` | `5f76786` | 0 failures: tool on the compute node, second executor refused and withdrawal drained from the login pod |
| SSH-forwarded SDK demo: `testing/tools04/ssh_demo.py` | `5f76786` | 16/16, both login-pod services stopped cleanly |
| Foundation | `5f76786` | `uv.lock` identical (`f9ed7f54…`), no change in `haai_rag` or `haai_skills` sources since the baseline `e8a51cb`, all three entry points work |

  Evidence: [testing/tools05/evidence/](../testing/tools05/evidence/).

**Acceptance criteria (TOOLS-DESIGN §10)** — test classes by suite; all Tools tests passed locally and on PRACE.

| ID | Evidence |
| --- | --- |
| AC1 | Tools-01 configuration and discovery tests; `AdministratorScenarioTests` (different layouts, empty start, manual add/remove) |
| AC2 | Tools-01 validation tests; Tools-02 `test_publication_and_maintenance_never_execute_packages` |
| AC3 | Tools-02 `CatalogueTests`, `LifecycleTests`; Tools-04 `DiscoveryTests` |
| AC4 | Tools-02 `IntegrityTests`, `FailureInjectionTests`, `LifecycleTests` |
| AC5 | Tools-02 `AdmissionTests`; Tools-03 `WithdrawalTests`, `CrashTests`; Tools-04 `MaintenanceTests`; both cross-host scripts |
| AC6 | Tools-03 `RuntimeTests`, `RefusalTests`; Tools-04 `CallTests` |
| AC7 | Tools-03 `GovernanceTests`, `CancellationTests`; Tools-04 `LifecycleTests` |
| AC8 | Tools-04 `DiscoveryTests`, `CallTests`; SSH demo |
| AC9 | Tools-02 `CliTests`; Tools-04 `LifecycleTests`; `AdministratorScenarioTests` (also checks that no call history is kept) |
| AC10 | `AdministratorScenarioTests`, SSH demo (two services), both cross-host scripts, PRACE jobs |
| AC11 | `FoundationTests`, complete RAG and Skills chains locally and on PRACE |

| Criterion | Status |
| --- | --- |
| T05-1 (AC1–AC5, AC9) | PASS |
| T05-2 (AC6–AC8) | PASS |
| T05-3 (AC10) | PASS |
| T05-4 (AC11) | PASS |
| T05-5 (traceability, documentation) | PASS; lead acceptance pending |

- **Automated versus manual:** everything above is scripted. Not done: use from OpenCode, Codex or Claude Code, LLM tool selection, and the hands-on checklist in the Administrator Guide §8.
- **Failures and retests:** PRACE job 3446 task 0 failed one test: the handbook link check, because the synchronized tree contained only part of the repository. The complete commit is now synchronized; the Tools task was rerun in full (job 3461). No test was changed.
  - In the same job, RAG-06 `test_assets_packaged_in_wheel` skipped itself, which it does when `uv build` fails. The message was not kept, so the cause is unknown. The test passed locally in the fresh clone and, on rerun at `1155c9b`, on the login pod and in 3 of 3 compute-node runs.
- **Changes to earlier verified files:** only `testing/skills04/test_skills04.py` (TOOLS-01), whose packaging check now expects the third package.

- **Remaining limitations:**
  - Tools run with the service account's permissions. There is no authentication beyond loopback and SSH, no sandbox and no CPU or memory quota.
  - Coordination is cooperative between HAAI processes. It does not protect against another process changing files at the same moment.
  - A process that leaves its session, clears its environment and closes its pipes cannot be detected.
  - After a service crash on a host that no longer exists, an administrator must confirm that nothing runs (`unpublish --assume-idle HOST`).
  - Two bundles on one cluster show configuration isolation, not portability to another cluster.
  - There is no record of past tool calls, by design. This PoC does not authorize production use.
- **Decisions for the lead to review:** the `--assume-idle` option; a corrupt or changed published tool must be withdrawn before it is republished (unlike Skills); results are returned as `{tool, revision, result}`; `serve` has no host or port options.
- **Cleanup:** task-owned PRACE trees, services and jobs removed.
- **Handover:** start with the [Tools Administrator Guide](../docs/TOOLS-ADMIN-GUIDE.md) §8.
- **Project-lead acceptance:** Pending.
