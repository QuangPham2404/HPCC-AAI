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

- **Status:** Complete (agent-verified; project-lead acceptance pending)
- **Last updated:** 18 December 2026

### Implementation summary and files changed

- `implementation/pyproject.toml` — direct dependency specification (the four baseline packages + `requires-python`).
- `implementation/uv.lock` — full locked resolution (117 packages), generated and verified on WSL and PRACE.
- `implementation/.python-version` — runtime declaration (3.12).
- `implementation/setup-env.sh` — privilege-free bootstrap: installs uv if missing, installs the managed CPython 3.12, recreates `implementation/.venv` strictly from the lock (`uv sync --locked`).
- `implementation/.gitignore` — excludes `.venv/`, `__pycache__/`, `*.pyc` from version control.
- `implementation/README.md` — setup/recreate/verify/update instructions and host notes.
- `testing/rag01/smoke_env.py` — environment smoke test (runtime info, direct-dep versions, splitter API, loader import, ChromaDB `PersistentClient`+heartbeat, MCP SDK `FastMCP`+protocol version; JSON output; no server, no ingestion, no model downloads).
- `testing/rag01/run_smoke.sh` — runs the smoke test plus `uv pip check`.
- `testing/rag01/smoke-job.sh` — same check as a bounded Slurm job (paths from `SLURM_SUBMIT_DIR`).
- `testing/rag01/evidence/` — sanitized verification artifacts (probe comparison, WSL run, PRACE reproduce/smoke/job).

### Candidate comparison, selection and rationale

| | A — system Python 3.9.25 + venv + pip | B — uv + managed CPython 3.12 | Others |
| --- | --- | --- | --- |
| MCP SDK (`mcp`) | **No installable distribution** ("No matching distribution found") | 1.30.0, `FastMCP` API available | — |
| LangChain line | forced to superseded 0.3.x (community 0.3.31, splitters 0.3.11); AMD pins (1.x/0.4.1) unattainable | community 0.4.1, splitters 1.2.0 (AMD pins) | — |
| ChromaDB | 1.5.9 installs (51 s) | 1.5.5 (AMD pin) installs in 11 s cold | — |
| Setup time (cold) | 78 s for a *partial, unusable* stack | ~15 s for the complete stack | — |
| Footprint | 504M (partial) | 476M venv + 102M interpreter + cache | — |
| Lockfile/reproducibility | none (pip 21.3.1, no lock) | `uv.lock`, `uv sync --locked` | — |

**Selected: B.** The system 3.9 interpreter cannot run the approved design's baseline at all (the MCP SDK is a hard requirement), which by itself rules out A; B additionally reproduces the AMD reference pins and gives the lockfile the design's AC10 needs. Considered, not exercised: manual python-build-standalone + pip (same interpreter, no resolver/lock — strictly more manual work) and conda/miniforge (not preinstalled, heavier, no advantage for a Python-only baseline). Evidence: [prace-probe-candidates.txt](../testing/rag01/evidence/prace-probe-candidates.txt).

### Selected runtime, manager and dependencies

- Manager: **uv 0.14.0** on both hosts (official installer, `~/.local/bin`; no privileges).
- Interpreter: **uv-managed CPython 3.12.16** on both hosts (`~/.local/share/uv/python/`), created natively per host; venv at `implementation/.venv` (never copied between hosts).
- Direct dependencies and locked versions: `chromadb==1.5.5`, `langchain-community==0.4.1`, `langchain-text-splitters==1.2.0`, `mcp==1.30.0` (`>=1,<2` pinned deliberately: mcp 2.x renamed `FastMCP` to `MCPServer`, and the approved design specifies the FastMCP approach — revisit at RAG-05 if desired). Notable transitives: `langchain-core==1.9.5`, `onnxruntime` (ChromaDB default embedding backend). No speculative parsers (unstructured, PDF/DOCX tooling), no GPU libraries, no model weights, no agent harnesses.
- Setup: `bash implementation/setup-env.sh`; verify: `bash testing/rag01/run_smoke.sh`; add/update: `uv lock --upgrade-package <name>` + `uv sync --locked` (full instructions in `implementation/README.md`).

### Verification (all checks below actually executed)

| Check | WSL | PRACE login pod | PRACE Slurm job |
| --- | --- | --- | --- |
| Fresh env from committed spec | PASS (13 s cold, 460M) | PASS (3 s warm, 459M) | — |
| Smoke: runtime, versions, splitter, loader, ChromaDB, MCP SDK | PASS (all 6 ok) | PASS (all 6 ok) | PASS (all 6 ok, job 3119) |
| Dependency consistency (`uv pip check`) | PASS (113 pkgs) | PASS | PASS |
| No admin privileges / system changes | PASS | PASS | PASS |

- Failures encountered and resolved: (1) `mcp` 2.3.0 resolved initially → `FastMCP` import error on PRACE; fixed by pinning `mcp>=1,<2` (1.30.0) in the specification. (2) First Slurm submission rejected (`--mem=4G` with 1 CPU exceeds the 2346 MiB/CPU limit) → resubmitted with `-c 2`. (3) Job 3118 failed exit 127: `sbatch` runs the script from a spool copy, so `BASH_SOURCE`-derived paths broke → fixed in commit 6559d26, job 3119 COMPLETED 0:0 (5 s, 157 MB peak).
- Evidence files: [wsl-setup-and-smoke.txt](../testing/rag01/evidence/wsl-setup-and-smoke.txt), [prace-probe-candidates.txt](../testing/rag01/evidence/prace-probe-candidates.txt), [prace-reproduce-and-smoke.txt](../testing/rag01/evidence/prace-reproduce-and-smoke.txt).
- Acceptance criteria: R01-AC1 ✔ (comparison table + probe evidence); R01-AC2 ✔ (identical manager/runtime/versions on both hosts, user-level only); R01-AC3 ✔ (minimal baseline installed, imports/APIs verified on both hosts); R01-AC4 ✔ (clean recreation from committed spec on both hosts; update procedure documented); R01-AC5 ✔ (GitHub-only changes; pushed-SHA sync with verified state stamp; selective sync; job evidence; no GitLab changes; no runtime artifacts committed); R01-AC6 ✔ (this report + PROGRESS.md + evidence committed). Not run: none for this task's scope. These verify the task-level criteria only; design AC1–AC10 remain unverified (this task supports AC10's reproducibility foundation).

### GitHub branch, tested SHAs and PRACE state

- Branch: `main` (as instructed). Tested implementation commits: **1550aaa** (environment spec; verified on WSL and PRACE) and **6559d26** (smoke-job path fix; re-synced and re-verified on PRACE including the Slurm job).
- PRACE remote state stamp at final test: `6559d26d43066fd3c90852c39fd8f6c00c240d04` (matched the pushed SHA; clean tree).
- Slurm evidence: job 3119 COMPLETED 0:0 (debug partition, 2 CPUs, 4G, ≤10 min); failed job 3118 retained as the recorded pre-fix run.

### Remaining work, limitations and blockers

- The `mcp>=1,<2` pin is an explicit API-compatibility constraint (design §7 names FastMCP); migrating to mcp 2.x (`MCPServer`) is a future design-level decision for RAG-05.
- Cluster-policy facts recorded for future tasks: debug/cpu partitions enforce ~2346 MiB per CPU; `sbatch` scripts must resolve paths from `SLURM_SUBMIT_DIR`; all three GPU nodes were drained throughout this task (no GPU work was needed; check `sinfo` before GPU-dependent stages).
- The environment lives in user-owned storage on PRACE (`~/haai-rag01-test`, plus uv interpreter/cache under `~/.local`); it is disposable and recreatable from the committed specification.

### Handover

- **Next action:** project-lead review/acceptance of RAG-01, then prepare RAG-02 (initial ingestion and storage) — RAG-02 agents recreate the environment with `bash implementation/setup-env.sh` and extend dependencies through `pyproject.toml` + `uv lock` as described in `implementation/README.md`.
- **Project-lead acceptance:** Pending.

### Follow-up (project-lead review, 18 December 2026)

Addressed the three review findings; no changes to the approved architecture, dependency stack or the original Implementation Instructions above.

1. **DEVELOPMENT-WORKFLOW.md updated with verified RAG-01 findings:** uv + managed CPython 3.12 is now the documented standard environment (§5, replacing the superseded system-3.9 venv+pip proposal — the system interpreter cannot run the MCP SDK at all); the archive-transfer, environment-recreation and Slurm-testing procedures are marked **[Verified]** with measured timings; the ≈2346 MiB-per-CPU memory cap and the `SLURM_SUBMIT_DIR` batch-script path requirement are recorded (§4); the OPEN table now lists only unresolved items.
2. **`testing/rag01/smoke-job.sh` corrected:** the script now explicitly requests `#SBATCH -c 2` for its `--mem=4G` allocation (2 × 2346 MiB ≥ 4096 MiB), so the documented submission command `sbatch -A <project> testing/rag01/smoke-job.sh` works without extra resource flags; `implementation/README.md` states the script's self-contained resource requests.
3. **Exact-commit synchronization reinforced:** the workflow now requires the transfer archive to be generated with `git archive` directly from the verified pushed commit — never from the working tree, even when it appears clean (RAG-01's first sync used a working-tree `tar`; corrected here and re-verified end-to-end).

**Follow-up verification (executed):**

- Local: `bash -n` on all three scripts; local smoke re-run — all checks pass, `uv pip check` clean.
- Corrections committed and pushed as **d8c1423** (`d8c1423e38c07c61a8ea3d42c70b208b9a518064`); remote SHA verified via `git ls-remote`.
- Synced **d8c1423** to PRACE using `git archive` (archive contents inspected: only required tracked files), full replacement of `~/haai-rag01-test`, remote state stamp verified equal to the pushed SHA before testing.
- Environment recreated (`uv sync --locked`), login-pod smoke: all 6 checks ok, 113 packages compatible.
- Corrected Slurm smoke rerun with the documented command: **job 3120 COMPLETED 0:0** (5 s, 134 MB peak; all checks ok in `smoke-job.out`).
- Evidence: [prace-followup-gitarchive-smoke.txt](../testing/rag01/evidence/prace-followup-gitarchive-smoke.txt).

**Status after follow-up:** Complete (agent-verified, including the review corrections); project-lead acceptance still **Pending**. Tested SHAs: 1550aaa, 6559d26 (original), **d8c1423** (follow-up corrections). Remaining issues: unchanged open items (GPU nodes drained; `mcp>=1,<2` revisit at RAG-05; home-quota value inferred only; service-hosting policy undecided).
