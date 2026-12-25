# TASK — TOOLS-02: Publication, catalogue, maintenance and admission coordination

## 1. Implementation Instructions

**Task ID:** TOOLS-02  
**Objective:** Implement immutable per-tool publication and safe administrator maintenance, including process-independent admission/drain primitives for later real subprocesses.  
**Prerequisites / dependencies:** TOOLS-01 verified and pushed, including additive packaging and baseline regression evidence.

### References

- [TOOLS-DESIGN.md](../planning/design/TOOLS-DESIGN.md) — §§4–6, 9; AC3–AC5, AC9 partial
- [TOOLS_IMPLEMENTATION_PLAN.md](../planning/TOOLS_IMPLEMENTATION_PLAN.md)
- [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md), [PROGRESS.md](../PROGRESS.md)
- [Implementation README](../implementation/README.md), [pyproject.toml](../implementation/pyproject.toml), [uv.lock](../implementation/uv.lock); existing verified Skills/RAG patterns and tests.

### Execution and verification rules

- Read and follow [TOOLS-DESIGN.md](../planning/design/TOOLS-DESIGN.md), [TOOLS_IMPLEMENTATION_PLAN.md](../planning/TOOLS_IMPLEMENTATION_PLAN.md) §3, [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md) and the relevant [PROGRESS.md](../PROGRESS.md) entries before implementation. The approved design is authoritative; the common plan's environment, incremental testing, PRACE and handover rules are required for this task.
- Test each capability during implementation; add reproducible tests, fix/retest immediately, run all accumulated Tools suites at this gate. Use the existing Python 3.12/uv/PyYAML/official MCP SDK stack and locked dependency versions. Protect both RAG and Skills: test in isolated environments; never change the live shared venv, services, data or existing implementation to make tests pass.
- On explicit assignment of this task, perform the bounded PRACE checks below in a fresh disposable task-owned user directory under `~/haai-tools-test/<run-id>/` via `ssh prace-login`. Push and verify exact SHA before archive/sync; verify stamp and manifest; use bounded CPU Slurm jobs for heavier tests, short permitted login-pod checks only. Record evidence before cleanup. Stop if access or policies prevent a required verification.
- No additional frameworks, production deployment, official release/MR, persistent tool-call tracking, privileged operations, actual HPC tool curation or Layer 2 work. Record actual outcomes and limits; only mark agent-verified after the gate passes, push the report and progress update, leave lead acceptance pending.

### Implementation requirements

1. Introduce instance JSON registry and generated Markdown catalogue, truthful source/validation metadata and links, dirty/missing source and publication/integrity/withdrawing state. Distinguish editable and approved metadata; discovery-facing core must derive name, description and schema from verified active snapshots. Refresh updates views and safe reconciliation, never publishes/withdraws or exposes draft metadata.
2. Implement independent private staged copies and atomic per-tool activation with deterministic integrity including execution-relevant mode bits. Validate exact staged contents without execution. Only one active snapshot per tool; changed active revisions must be withdrawn before edit/republish. Idempotent unchanged publish only if verified. Failed publication must preserve valid prior approvals, never point to staged/missing invalid state, and report actual registry vs catalogue outcomes.
3. Enforce a shared path/identity and integrity policy at all reads/mutations/cleanup. Require canonical active location under configured published root, name/revision/checksum agreement and actual content/mode hash. Refuse unsafe symlinks and unexpected generated entries/staging/registry files; preserve source, unrelated sentinels, prior valid state and other bundles. Missing/corrupt state must not be treated as unchanged-current. Define explicit safe recovery and bounded orphan retirement; do not delete arbitrary content based on directory name alone. Use Skills review regression lessons including symlink-before-resolution and runtime registry/catalogue redirects.
4. Implement process-independent admission/lifetime coordination for CLI and future server. A call admitted atomically against current registry pins its verified revision until release. Withdrawal atomically closes target admission before waiting; no new admission or discovery while withdrawing; wait for pre-existing holders, then mark unpublished and retire only after safe release. Other tools remain available during drain. Repeated or concurrent maintenance cannot reopen admission or retire an in-use revision. No lifetime instance-wide exclusive serving lock. Use native locking/atomic state compatible with PRACE NFS, no age-based stale lock removal.
5. For this stage, expose testable library-level admission/release/drain interfaces and simulate execution holders with real separate processes; do not implement actual dispatch yet. Design interrupted-withdrawal/unknown-holder recovery so unsafe states remain unavailable and previous material remains intact. A kernel lock release does not prove orphaned subprocesses stopped; define the interface and fail-closed policy for real-child lifetime to be completed in TOOLS-03. Do not prematurely claim process crash cleanup is verified with simulated holders.
6. Implement `refresh`, `publish`, `unpublish`, `status` in CLI, alongside validate; status reports actual state and bounded useful diagnostics, no inventing a service already running. Use truthful structured/human output. No new admin commands, MCP server or persistent tracking. Document lifecycle and recovery conventions.

### Testing during implementation and PRACE scope

- Exercise all maintenance operations: add/validate/refresh/publish/withdraw/edit/republish/remove; default/custom layout and independent bundles, dirty draft metadata/schema, invalid and missing sources, package content/support/mode changes, checksum mismatch, malformed/foreign pointers, escaped paths, symlinks (fresh config and runtime), unexpected entries and sentinels, invalid staging or registry write failure, failed catalogue regeneration, interrupted publication/recovery. Tests must prove no destructive side effects and verify discovery-core exclusions.
- Real independent processes with deterministic barriers: hold approved revision, start CLI withdrawal, observe gate closed before drain, reject new admission, continue another tool, release holder, verify retirement. Test conflicting maintenance, retry after interrupted withdrawal, bounded wait/failure and safe no premature cleanup. Test no source/stage mutation exposed. Simulated lifetime holders are not real subprocess coverage.
- On PRACE NFS home, demonstrate separate processes and actual cross-host login-pod ↔ compute-job lock/admission/withdrawal coordination (bounded test holders only), including both ordering directions and safe release/retry. Run accumulated TOOLS-01/02 suites in CPU jobs; retain exact commit, host/stamp and sanitized cross-host transcript under `testing/tools02/`. No remote service required.

### Acceptance criteria and verification

| ID | Required outcome | Required evidence |
| --- | --- | --- |
| T02-1 (AC3) | Truthful catalogue/registry | Source vs approved metadata/schema, dirty/missing/invalid, refresh neutrality |
| T02-2 (AC4) | Independent verified publication and safe paths | Lifecycle, canonical/missing/corrupt/forged/symlink/cleanup and injected failure tests preserve sentinels |
| T02-3 (AC5 partial) | Atomic process-independent gate and drain | Deterministic separate-process admission/withdrawal race and recovery; unaffected tool available; simulated pinned holders retain snapshot |
| T02-4 (AC9 partial, AC10 partial) | Maintenance CLI and actual storage semantics | Five admin commands, two bundles, local and PRACE accumulated tests, real cross-host NFS coordination |

## 2. Progress Report

- **Status:** Complete (agent-verified); project-lead acceptance pending.
- **Last updated:** 25 December 2026.
- **Implementation summary:** `registry.py`, `snapshot.py`, `coordination.py`, `process.py`, `observation.py`, `catalogue.py`, `maintenance.py` in `implementation/src/haai_tools/`; CLI commands `refresh`, `publish`, `unpublish`, `status`. Lifecycle, recovery and coordination rules: [implementation/README.md](../implementation/README.md#publication-withdrawal-and-recovery).
- **Coordination design:**
  - Admission records the call in `.haai-tools/executions.json` under a short exclusive `flock`; withdrawal closes the tool under the same lock. That lock is the linearization point. Nothing is locked while a call runs or drains; administrator mutations use a separate lock, also released during a drain.
  - A record ends only by its owner's release, or when the owner is provably dead and no process of that execution exists (session and marker variable, two `/proc` scans). The proof is valid only on the owner's host, boot and PID namespace; elsewhere the record is `unknown` and the tool stays closed. An orphan is stopped only after its recorded deadline.
  - State is one file opened by name, not one file per execution, because NFS directory listings and negative lookups can be stale on another host.
- **Decisions to review:**
  - `unpublish` has a recovery option `--assume-idle HOST` for executions of a host that no longer exists (a recreated login pod could otherwise block a tool forever). It never affects executions verifiable from the current host. No new command was added.
  - A corrupt or missing snapshot must be withdrawn before republishing (Skills allows direct republishing), because a call may still be using it.
- **Files:** the modules above, `errors.py`, `files.py`, `library.py`, `cli.py`, `implementation/README.md`, `testing/tools_common/` (`holder.py`, `run_suites.sh`), `testing/tools02/`. No packaging, RAG or Skills change, so those chains were not rerun at this gate.
- **Verification:** tested commit `ae62789d2d9c51e37b8fd6998ed25da860a09fda` (pushed, GitHub SHA verified, stamp identical, manifest OK before and after).

| Check | Result |
| --- | --- |
| Local, isolated environment: `testing/tools02/run_tests.sh` | Tools-02 35/35, Tools-01 42/42, smoke and dependency check passed |
| PRACE CPU job 3430 (`COMPLETED 0:0`), bundles on the NFSv4 home | Tools-02 35/35, Tools-01 42/42, smoke and dependency check passed |
| `testing/tools02/prace-crosshost.sh`, login pod ↔ compute node | All checks passed: gate, drain and retirement in both directions; crashed owner; race with 400 remote attempts (350 admitted, 50 refused, 0 lost snapshots) over 8 withdraw/publish cycles |

  Evidence: [testing/tools02/evidence/](../testing/tools02/evidence/).
- **Failures and retests:**
  - Two defects found by the new tests and fixed: an unchanged `publish` did not notice a symlinked coordination file; `refresh` left an empty tool directory after removing a leftover.
  - Test corrections: comparison state and one expected error type.
  - The first PRACE run (`ff9320c`, job 3420) also passed, but its cross-host script started two remote tasks instead of one (`srun` without `-n 1`). Corrected and everything rerun; the table shows the rerun.

| Criterion | Status | Evidence (classes in `test_tools02.py`) |
| --- | --- | --- |
| T02-1 | PASS | `CatalogueTests`, `LifecycleTests` |
| T02-2 | PASS | `LifecycleTests`, `IntegrityTests`, `FailureInjectionTests` |
| T02-3 | PASS | `AdmissionTests` (real separate processes), cross-host transcript |
| T02-4 | PASS | `CliTests`, `test_custom_layout_and_independent_bundles`, table above |

- **Remaining limitations / blockers:** none blocking. Holders simulate calls; real child processes and cleanup are TOOLS-03. Coordination is cooperative. A process that leaves its session *and* clears its environment cannot be found.
- **Cleanup:** task-owned PRACE tree and jobs removed.
- **Handover:** TOOLS-03 may start.
- **Project-lead acceptance:** Pending.
