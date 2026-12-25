# HAAI — Software Tools Implementation Plan

**Scope:** Layer 1 — Software Tools PoC 1 (W2.3 in [PLAN.md](../PLAN.md)); approved architecture, implementation pending.  
**Authority:** [TOOLS-DESIGN.md](design/TOOLS-DESIGN.md), [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md).  
**Live status:** [PROGRESS.md](../PROGRESS.md).

## 1. Objective

Implement a reusable filesystem-based Software Tools Library that administrators can maintain and expose independently of the consuming agent, model or cluster. Each deployment provides its own tool packages and configuration. Use the approved shared RAG/Skills stack: Linux filesystem, managed Python 3.12, uv, existing locked dependencies, Python standard library, PyYAML and the official MCP SDK 1.30.0 with Streamable HTTP. Use asynchronous local subprocesses, JSON input/output and native MCP tool definitions/invocation. Preserve the existing RAG and Skills implementations and dependency resolution.

This PoC establishes the infrastructure using synthetic, harmless, short-running tool fixtures. It does not select or implement a production HPC tool catalogue.

## 2. Stages and gate sequence

| Stage / task | Exit deliverable | Dependency | Design criteria / verification focus | Status |
| --- | --- | --- | --- | --- |
| [TOOLS-01](../TASK/TOOLS-01.md) | Independent library core, configuration/package discovery, non-executing validation, initial CLI and additive shared packaging | Approved design, accepted RAG and verified Skills baseline | AC1, AC2, AC11; full baseline regressions before/after packaging | Not started |
| [TOOLS-02](../TASK/TOOLS-02.md) | Registry, catalogue, per-tool verified snapshots, admin maintenance CLI, atomic admission/withdrawal and lifetime coordination | TOOLS-01 | AC3–AC5, AC9 partial; real cross-process and cross-host NFS tests using simulated execution leases | Not started |
| [TOOLS-03](../TASK/TOOLS-03.md) | Async subprocesses, JSON contract (Python/Bash/native), bounded execution and cleanup; real execution integrated with withdrawal | TOOLS-02 | AC5–AC7, AC11 partial; local and PRACE native execution, real-child drain/failure tests | Not started |
| [TOOLS-04](../TASK/TOOLS-04.md) | Native dynamic MCP list/call, foreground service/status and remote access | TOOLS-03 | AC3–AC9 as applicable; independent SDK client, live changes, SSH-forwarded PRACE login-pod demo | Not started |
| [TOOLS-05](../TASK/TOOLS-05.md) | Complete verification, independent-instance portability, full RAG/Skills regressions, administrator/researcher guides and final handover | TOOLS-01–04 | AC1–AC11 end-to-end; fresh environment, PRACE and final acceptance matrix | Not started |

The project lead may explicitly assign TOOLS-01 → TOOLS-02 → TOOLS-03 → TOOLS-04 → TOOLS-05 in one ordered execution session pursuant to AGENTS.md. Preparing this plan and TASK files is not itself implementation authorization. In an authorized sequence the agent advances independently only after the current task's requirements are verified, commits are pushed, evidence is retained and its Progress Report and PROGRESS.md are updated and pushed. No interim lead acceptance is required; final project-lead acceptance remains separate.

## 3. Common development and verification rules

These rules apply to every task in the sequence; task-specific acceptance tables add to, not replace, the common rules.

### 3.1 Protect the shared environment and accepted components

- Work from current GitHub main in local WSL. Follow repository workflow and task scope; keep unrelated user work untouched.
- Use managed CPython 3.12, uv, existing PyYAML and official MCP SDK locked resolution. Inspect the committed lock; use already-locked compatible schema validation support if available. Keep the existing stack close to RAG/Skills. Add only the new package and CLI entry point, plus justified metadata for already-locked requirements where needed; do not change dependency versions or unnecessarily regenerate the lockfile. If an incompatible/new dependency resolution is required, stop and request lead approval.
- Do not modify accepted RAG or verified Skills logic, data, services, real bundles, or existing live venvs. Reuse their patterns/utilities where appropriate without runtime coupling or unrelated refactoring. Tool dependencies are manually verified when authoring packages; return execution errors for missing dependencies, never install them automatically.
- Use a clean disposable local checkout/environment and a separate disposable remote test environment built natively from the committed lock. Do not run setup/uv sync in the existing RAG/Skills installation. Do not copy a venv across hosts. Verify all three entry points when available, dependency integrity (`uv pip check`), lockfile/version diff and independent import/runtime operation. Capture the actual accepted baseline regression counts rather than hardcoding them as future expected totals (most recent evidence: RAG 298, Skills 182).

### 3.2 Test during implementation

- Write deterministic tests alongside each capability, run immediately, fix/retest, and execute the complete accumulated Tools suite before every task gate. Do not wait until TOOLS-05 to test. Preserve earlier evidence and record any failures and reruns.
- Run the full existing RAG and Skills chains before and after additive packaging in TOOLS-01 and at the final TOOLS-05 gate locally and on PRACE. Repeat affected regressions at intermediate gates if shared packaging/environment or interfaces are touched. No regression weakening; justify any test changes without changing an established contract.
- Use synthetic fixtures, including disposable sentinel files for destructive safety tests; no probes of real user/private files or cluster data. For native executables use a small trusted synthetic compiled test program, compiled locally/on the target in an approved test job if needed; do not add a compiler dependency to HAAI or commit unknown binary artifacts. If an approved compiler/runtime is unavailable, report the blocked check rather than skip the required runtime.
- Required safety tests include earlier Skills review failure patterns (draft metadata, malformed/traversal/foreign pointers, missing/corrupt snapshots, unsafe orphan cleanup, symlinks before configure and at runtime, generated-state sentinels). Extend them to execution: invalid/withdrawn tools must never launch; no retirement while actual process lifetime is unresolved.

### 3.3 Bounded PRACE verification

On explicit assignment of the named tasks, their described development tests are authorized on PRACE under the existing normal account. Use `ssh prace-login` (login pod), and a fresh task-owned disposable tree under `$HOME`, e.g. `~/haai-tools-test/<run-id>/`. No sudo, GPUs, production files, shared deployment paths, arbitrary execution endpoint or persistent service.

- First commit and push the task's implementation/test code to the intended GitHub branch, verify the remote SHA, then selectively `git archive` the exact pushed commit and transfer only required paths to an empty task-owned tree. Verify state stamp and integrity manifest before and after testing; never sync a working tree or uncommitted test code.
- Only short policy-permitted setup, filesystem checks and bounded loopback service/probe demonstrations on the login pod. Run heavier tests, native fixture compilation and stress/failure/limit suites in explicitly bounded CPU Slurm jobs, including correct account, CPU, memory and time. Use `SLURM_SUBMIT_DIR`, not spool-script paths. No tool fixture may submit a workload; developer test suites may use Slurm under this workflow.
- TOOLS-02 must verify native locking and admission/withdrawal coordination on actual NFS-backed storage, including login-pod ↔ compute-node cooperation. TOOLS-03 must verify actual native execution and lifetime cleanup. TOOLS-04–05 must demonstrate the approved loopback/SSH-forwarded SDK client path without starting a public listener.
- Keep only one task-owned test tree/environment at a time per remote run. Account for previous quota failure. Record evidence before stopping task-owned servers, tunnels, jobs, children and cleaning only the verified task-owned tree. Do not remove another task's files or shared caches. Stop/report if actual host policy, access, quota, test availability or safe cleanup is unclear.

### 3.4 Evidence and handover

Each task records commands, exact local and remote tested SHA, state stamp and manifest result, environment and dependency check, test counts and results, PRACE job IDs, failure/retest evidence, bounded login-pod demonstrations where specified, cleanup, limitations and any unrun checks. Store reproducible runners/tests and sanitized evidence under `testing/toolsXX/` (or a clearly documented equivalent). Retain test evidence before removing test trees; no credentials, private paths/data or live runtime artifacts. Developer test evidence is not a production tool-call audit log.

Complete a task only after all its acceptance gates pass. Update its Progress Report (keep Section 1 unchanged) and PROGRESS.md, commit/push handover and preserve previous evidence. Mark **agent-verified** and **lead acceptance pending**; if required checks are blocked, record actual blocker and stop rather than proceed. At TOOLS-05 distinguish simulated independent instances from physical multi-cluster deployment, protocol SDK testing from LLM/harness behaviour, and implementation verification from lead acceptance.

## 4. Boundaries

No official release, GitLab MR, production deployment or privilege changes, production HPC tool catalogue, actual private/privileged probes, persistent invocation history/audit, dashboard, per-tool dependency environments, workload scheduling, progressive tool routing, LLM behaviour testing or Layer 2 implementation. No modification of approved RAG/Skills design or tests to bypass failures. Exact ordinary implementation details are delegated by TOOLS-DESIGN.md; escalate material deviations. 
