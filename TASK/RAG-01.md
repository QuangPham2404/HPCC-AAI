# TASK — RAG-01: Environment and Dependency Setup

## 1. Implementation Instructions

**Task ID:** RAG-01  
**Objective:** Establish a minimal, reproducible, unprivileged Python environment for HAAI, with the environment-management choice driven by actual PRACE login-pod testing and used consistently for local WSL development.  
**Prerequisites / dependencies:** Approved RAG PoC 1 design; local WSL checkout of HPCC-AAI; working `ssh prace-login` access; GitHub write access. No prior implementation task is required.

### References

- [AGENTS.md](../AGENTS.md) — mandatory agent instructions.
- **[DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md) — mandatory execution workflow**, particularly §§2–8.
- [RAG-DESIGN.md](../planning/design/RAG-DESIGN.md) — baseline stack (§2, §5.1), MCP SDK (§7), hosting (§8), reproducibility (AC10).
- [RAG_IMPLEMENTATION_PLAN.md](../planning/RAG_IMPLEMENTATION_PLAN.md) — stage boundaries and sequence.
- [AMD-RAG.md](../planning/investigation/AMD-RAG.md) and AMD's referenced implementation, as needed for dependency identification.
- [PROGRESS.md](../PROGRESS.md) — overall handover tracker.

### Implementation requirements

#### O1 — Investigate environment management on PRACE

- Inspect the actual PRACE login-pod runtime, available tools, OS/architecture, writable storage and network availability. Recheck rather than assume the previously verified facts still hold.
- Compare at least two plausible approaches (e.g. standard `venv` + pip and `uv`, including a user-managed Python interpreter where necessary). Actually exercise feasible candidates in isolated user-owned environments on PRACE: create an environment, run its Python, install/import a minimal representative package, and check dependency consistency. Record commands, outcomes, practical setup time, disk usage and limitations; distinguish cold/warm caches if comparing timings. If a candidate cannot run, record the actual failure and reason rather than treating it as a successful test.
- In particular, account for the previously observed system Python 3.9.25 and the baseline stack's Python requirements. Do not assume the system interpreter is sufficient, force incompatible pins, or modify the system Python. Evaluate a compatible user-level interpreter if needed. No particular manager or Python version has been preselected.

#### O2 — Standardize the environment method

- Select the simplest efficient approach supported by the test evidence: prioritize PRACE compatibility, reproducibility, dependency installation/update convenience, setup time, storage footprint and maintainability.
- Use the selected method and compatible Python/dependency versions in local WSL as well as PRACE; create each environment natively on its own host rather than copying installed virtual environments.
- Document the rationale and practical commands to install/bootstrap the verified manager and runtime without administrator privileges. State any host-specific prerequisites and differences explicitly.

#### O3 — Install and validate minimal baseline dependencies

- Identify only the direct dependencies confidently required by the approved design: Python runtime, LangChain components for document loading/splitting, ChromaDB, and the official Python MCP SDK. Determine the actual package names and mutually compatible versions; include necessary transitive dependencies through the chosen resolver.
- Install the baseline in both selected environments. Validate imports of the intended APIs, package versions and dependency consistency. Confirm the MCP SDK and Chroma/LangChain baseline APIs are available without launching a server or implementing ingestion.
- Do not preinstall speculative optional parsers, extra embedding frameworks, GPU libraries, alternate databases, agent harnesses, development tool suites or other packages whose need has not yet been established. If a package is clearly necessary, explain why. Defer uncertain packages until the implementation stage that actually needs them. Do not download embedding-model weights merely to test environment setup.

#### O4 — Make setup reproducible and extensible

- Put the real dependency specification (and lock/resolved dependency record as appropriate to the chosen manager), runtime-version declaration and any necessary setup/bootstrap code under `implementation/`. Do not impose the future RAG codebase layout.
- Provide concise setup/recreation/update instructions in `implementation/` that later agents can follow from a clean checkout on local WSL and the PRACE test environment. Include how to add and resolve a new dependency cleanly, how to check consistency, and how to exclude generated environments/caches from version control.
- Verify a fresh environment can be reproduced from the committed specification on each host, without relying on the candidate environments or global Python packages. A minimal smoke test is enough; no RAG functionality is required.
- Put any reusable test code and sanitized verification artifacts under `testing/`. Report the actual selected runtime, environment manager, direct dependencies, and resolved versions in Section 2. Keep logs concise; do not commit secrets, cluster-private identifiers, environment directories, caches, model weights or generated databases.

#### Mandatory development workflow and authorization

- **Follow DEVELOPMENT-WORKFLOW.md. GitHub is the only source repository to modify. Commit and push task-scoped implementation artifacts to the intended HPCC-AAI GitHub branch (main unless the project lead specifies another branch), verify the exact pushed SHA, then sync only required files from that commit to PRACE using the prescribed archive/SSH transfer and state stamp. Never transfer uncommitted implementation or test files.** Implement fixes locally and repeat that sequence.
- **Do not commit, push, edit, merge, or open an MR in PRACE GitLab (including HAAI-development and HAAI-deployment). Do not perform official deployment or publish a release.**
- This task explicitly requires and authorizes bounded PRACE environment investigation, user-level dependency setup, selective file synchronization and smoke testing in a fresh task-specific, user-owned test directory under `$HOME` (e.g. `~/haai-rag01-test`). Preliminary read-only inspection and interactive native environment probes may be performed before the implementation checkpoint; any repository-supplied setup/test code must be committed and pushed before transfer. Keep candidate environments and caches within authorized user-owned storage. Do not overwrite unrelated test directories or shared installations.
- Perform only light environment/installation probes and small smoke checks on the login pod in accordance with cluster policy. Move resource-intensive installation/build or compute to an appropriately bounded Slurm job with the required project account, explicit memory and time limits; do not run sustained compute or persistent background services on the login pod. If policy, storage, network access or required permissions prevent a test, report the blocker rather than bypass it.
- No sudo, system or cluster configuration changes, shared paths, production data, or unauthenticated service exposure. Verify the remote state stamp before testing the synchronized implementation. Preserve sanitized evidence; remove only disposable artifacts created by this task when safe.
- On handover, update Section 2 and `PROGRESS.md`, then commit and push the task-scoped documentation to GitHub. Record the tested implementation SHA separately from the final documentation-only handover commit. Stop after RAG-01; do not start RAG-02.

### Acceptance criteria and verification

| ID | Acceptance criterion | Required verification / evidence |
| --- | --- | --- |
| R01-AC1 | Environment method chosen using actual PRACE evidence | Candidate comparison table; actual login-pod commands and results, setup/install timings, disk usage, runtime compatibility and selection rationale. Record failed or blocked candidates explicitly. |
| R01-AC2 | Consistent, compatible user-level environment | On WSL and PRACE, record selected manager/runtime versions, isolated interpreter path (sanitize private paths), Python version and dependency consistency checks; no administrator privileges or system changes. |
| R01-AC3 | Minimal baseline dependencies installed and usable | Direct dependency list with rationale, resolved versions, successful imports/API smoke checks for LangChain splitting/loading support, ChromaDB and official MCP SDK on both hosts. No speculative packages or RAG processing required. |
| R01-AC4 | Reproducible dependency setup | Recreate clean environments on both hosts using the committed specifications and documented steps; rerun version/import/consistency checks. Record commands, outcomes and limitations; document how to add/update dependencies. |
| R01-AC5 | Development workflow respected | Verified GitHub branch/implementation SHA, selective sync file list, matching remote state stamp, actual host/job and test results; changes limited to authorized paths, no GitLab changes or runtime artifacts committed. |
| R01-AC6 | Handover ready for RAG-02 | Dependency/setup artifacts under implementation/, concise documentation and evidence, task progress and PROGRESS.md committed to GitHub; unresolved issues explicitly identified. |

Completion requires all applicable checks above to pass, including actual PRACE verification. If a required check cannot be executed, report Blocked or In progress rather than claiming completion. R01-AC1–AC6 are task-level criteria supporting the design's AC10; they do not establish full PoC reproducibility or any other design AC by themselves.

**Out of scope:** RAG module/codebase architecture, knowledge bundle/configuration schema, document parsing or chunking pipeline, embeddings/model evaluation, database creation/indexing, retrieval, admin CLI, MCP server/service hosting, Skills Library, software tools, AskALCF and official deployment. These belong to subsequent tasks.

## 2. Progress Report

<!-- Agent: replace this comment with the actual report when the task begins. Keep Section 1 unchanged.
- Status: Not started / In progress / Blocked / Complete
- Last updated:
- Implementation summary and files changed (paths)
- Candidate comparison, selected approach and rationale
- Runtime/manager versions, dependency packages/versions and setup instructions
- Verification: commands/tests, actual outcomes, evidence and acceptance criteria covered; identify failures or checks not run
- GitHub branch, tested implementation commit SHA, PRACE state stamp and job evidence if applicable
- Remaining work, limitations and blockers
- Handover: next action and relevant setup notes
- Project-lead acceptance: Pending / Accepted (only record Accepted after explicit confirmation)
Update ../PROGRESS.md as well. -->
