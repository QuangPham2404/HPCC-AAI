# TASK — SKILLS-01: Library core and validation

## 1. Implementation Instructions

**Task ID:** SKILLS-01  
**Objective:** Establish the reusable filesystem library and package validation with the accepted HAAI environment and an independently importable core.  
**Prerequisites / dependencies:** Approved design; accepted RAG-01–06 baseline and available local development checkout.  

### References

- [SKILLS-DESIGN.md](../planning/design/SKILLS-DESIGN.md) — §§1–5, D1–D2, §9 and AC1–AC2/AC11
- [SKILLS_IMPLEMENTATION_PLAN.md](../planning/SKILLS_IMPLEMENTATION_PLAN.md)
- [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md), [PROGRESS.md](../PROGRESS.md)
- [RAG implementation/environment](../implementation/README.md), [pyproject.toml](../implementation/pyproject.toml), [uv.lock](../implementation/uv.lock) — established runtime, packaging and testing patterns only; preserve accepted behaviour.

### Execution and verification rules (apply throughout this task)

- Read [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md), the relevant [SKILLS-DESIGN.md](../planning/design/SKILLS-DESIGN.md) sections and [PROGRESS.md](../PROGRESS.md). The design remains the authority; do not expand scope or modify it.
- Implement in small increments and test as each capability is added. Add reproducible automated tests alongside implementation, run them immediately, fix failures and rerun affected tests; run the complete accumulated Skills suite before the task gate. Do not defer testing to SKILLS-04. Preserve passing regressions and record real outcomes.
- Use the approved RAG-compatible stack: native Linux filesystem, managed CPython 3.12 + uv, Python standard library, PyYAML 6.0.5, official MCP SDK 1.30.0 / SDK FastMCP when needed. Reuse compatible patterns, not RAG's retrieval/backend logic or service-lifetime lock. Do not add another database, LLM, vector search, package manager or duplicate SDK.
- Protect the accepted RAG package, entry point, dependency pins, lockfile and existing runtime data. Never uninstall/upgrade packages ad hoc in an active RAG venv or overwrite a running service's environment. Use a clean task-scoped checkout/test venv, created natively using the committed uv lock; use the shared implementation environment/dependency definition as the maintainable baseline, not a separate incompatible stack. Any necessary packaging metadata change must be additive, review lockfile diffs, keep the existing resolved RAG dependency versions unless explicitly approved, run `uv sync --locked`, dependency integrity and relevant RAG regressions; stop for approval if a breaking change or new dependency resolution is needed. Do not copy a venv between hosts. No production RAG modifications.
- On explicit assignment of this task, the agent is authorized for the bounded PRACE development tests described here: create a fresh user-owned disposable workspace under `$HOME` via `ssh prace-login` (e.g. `~/haai-skills-test/<run-id>/`), construct synthetic fixtures and generated state there, and run required tests. The alias reaches the login pod, not a physical login-node shell. Only short, policy-permitted setup/interactive filesystem or loopback service checks on the login pod; use explicitly resource-bounded CPU Slurm jobs for heavier suites, as required by the development workflow. Do not use GPUs, sudo, production data, shared deployment paths, or existing RAG bundle/service/venv. Stop if required host access or policy is unclear.
- Before remote code/test synchronization, commit and push the intended implementation to the authorized GitHub branch, verify the exact SHA, selectively archive that committed snapshot using `git archive`, transfer to an empty isolated path and verify its state stamp (and integrity manifest where appropriate). Never send uncommitted code or fix code on PRACE. Generate disposable fixture data locally on PRACE from the synchronized test harness as needed. Keep test code in `testing/skillsXX/` or a consistent documented location; no private/generated bundle contents or sensitive logs in GitHub.
- Use timeouts and cleanup traps for test processes; stop only processes/jobs started for the task, clean only task-owned temporary artifacts after collecting evidence, and preserve sanitized evidence in the repository. No official release, GitLab MR, persistent service or real cluster deployment.
- At the gate: update the Progress Report below and PROGRESS.md with scope, exact tested commit, commands, environments, results, logs/evidence, unresolved checks, and pending project-lead acceptance. Commit/push implementation, evidence and handover as prescribed. If assigned as an explicit ordered sequence, advance only after the current criteria pass and handover is pushed; otherwise stop. If required tests cannot pass, resolve within scope or stop and report the blocker. No unverified claims.

### Implementation requirements

1. Inspect the current packaging and test layout, dependency lock and setup scripts before any change. Record the existing environment (Python/uv, mcp/PyYAML versions, installed RAG entry point/import and baseline regressions in a fresh test environment). Do not run setup over a live RAG instance. Add the Skills implementation under `implementation/src/` as a distinct package (e.g. `haai_skills`). Prefer additive packaging within the existing uv project (include the new package in the build without renaming/removing the RAG package or entry point); exact layout is ordinary implementation discretion. Verify Skills imports without importing haai_rag, ChromaDB or LangChain. Keep RAG-specific data and processes unnecessary for Skills.
2. Implement per-instance configuration/defaults and safe bundle path resolution. Accept an existing empty `skills/` directory without a separate init command; maintain source/runtime-path separation and instance isolation. No hardcoded PRACE, cluster or scheduler metadata requirements.
3. Implement deterministic skill discovery and safe YAML frontmatter parsing using PyYAML. Require singular SKILL.md, valid unique identities matching directory names, name and meaningful description, optional metadata; supporting files/directories optional. Surface invalid packages rather than hiding them from future admin catalogue.
4. Implement reusable package validation: structural, syntactical, mechanically checkable relative references and package/read safety (paths, symlinks, limits, malformed/unreadable inputs). Do not execute scripts or use an LLM; distinguish unvalidated, invalid and validated content. Provide callable library validation and the `haai-skills validate [name]` CLI/entry-point foundation using existing CLI conventions (other commands deferred).
5. Add synthetic valid and invalid fixtures and deterministic tests per capability as implemented. Keep skill content deliberately minimal; no production skills, catalogue/registry mutation, publication or MCP here. Add minimal setup instructions for the new entry point.

### PRACE testing scope

| ID | Criterion | Required evidence |
| --- | --- | --- |
| S01-1 | Approved shared stack; preserved RAG baseline | Reproducible managed 3.12 env, `uv sync --locked`, `uv pip check`, dependency/lock diff review, both entry points import/execute harmless checks; existing RAG baseline and regression chain pass before/after any packaging change. |
| S01-2 | Standalone discovery and configuration (AC1/AC11) | Valid empty and populated directories, manual adds/removes, two distinct config roots, no coupling to RAG or fixed cluster names. |
| S01-3 | Format validation (AC2) | Tests for valid packages, malformed YAML, missing/invalid name/description, duplicate/mismatch identity, missing SKILL.md, missing declared references and unsafe paths/symlinks; script execution sentinel remains untouched. |
| S01-4 | CLI and real environment | Validate one/all, sensible status/exit codes and diagnostics; local and exact-commit PRACE results recorded, fixtures isolated. |
| S01-5 | Incremental evidence and handover | New tests exercised during implementation, complete current suite passes; reproducible test invocation, no sensitive artifacts, progress/commit verified. |

### Acceptance criteria and verification

Run fresh-environment setup/import/CLI and lightweight representative discovery/validation tests on PRACE using the exact pushed commit. Use a disposable user-owned test bundle; validate path and YAML behaviour on the actual filesystem. Run full suites via appropriate bounded CPU jobs if needed. No remote service is needed at this stage.

## 2. Progress Report

- **Status:** Complete (agent-verified); project-lead acceptance pending.
- **Last updated:** 24 December 2026.
- **Implementation summary and files changed:**
  - New independently importable package `implementation/src/haai_skills/` (`config.py`, `discovery`/`validation.py`, `frontmatter.py`, `library.py`, `cli.py`, `errors.py`, `__init__.py`, `__main__.py`): per-instance `config.yaml` with infrastructure defaults (`library.*`, `server.*`, `limits.*`), bundle-confined and non-overlapping path resolution enforced at load time; deterministic discovery of `skills/` entries (sorted, invalid entries surfaced, empty directory valid, missing directory an explicit error); safe PyYAML frontmatter parsing (safe loader only, duplicate keys refused, BOM tolerated) with the Agent Skills field constraints plus optional HAAI `category`/`scope`; validation covering structure (required `SKILL.md`, identity rules, name/directory match, duplicate identity), syntax (fields, types, lengths, empty body), references (inline/reference-style links and backtick paths rooted at package directories; external URLs/anchors skipped; missing/unsafe/hidden references reported; maintainer-test references warned) and package safety (no symlinks anywhere, no special files, no hidden or malformed names, bounded depth/path length/file count/file size/package size); deterministic SHA-256 content checksum per package for later change detection; `haai-skills validate [name] [--json]` CLI with exit codes 0/1/2.
  - Additive packaging: `implementation/pyproject.toml` adds `src/haai_skills` to the wheel packages and the `haai-skills` console script; the `haai-rag` package, its entry point and every dependency pin are unchanged and `uv.lock` did not change (`uv sync --locked` accepted the project as-is). Both entry points install into the same locked environment.
  - Tests `testing/skills01/test_skills01.py` (59 tests) with shared synthetic-fixture helpers in `testing/skills_common/fixtures.py`; runner `testing/skills01/run_tests.sh` (suite + RAG-01 smoke + `uv pip check`) and bounded Slurm script `testing/skills01/prace-job.sh` (adds the complete RAG regression chain).
  - `implementation/README.md`: setup/verification instructions for the new entry point and the bundle layout.
- **Verification:**
  - Environments: WSL (uv 0.14.0, uv-managed CPython 3.12.16) with fresh task-scoped venvs created natively from the committed lock via `UV_PROJECT_ENVIRONMENT=… uv sync --locked` (the RAG development venv was not modified); PRACE login pod + compute node `hpc-lab-lenovo` with `implementation/setup-env.sh` (same uv/Python, mcp 1.30.0, PyYAML 6.0.5).
  - Baseline before the packaging change (WSL, commit `cf315b9`): RAG-06 111, RAG-05 91, RAG-04 21, RAG-03 37, RAG-02 38 tests OK + smoke (`testing/skills01/evidence/wsl-rag-chain-before-packaging.txt`).
  - After the change (WSL, working tree of `9b107eb`, fresh venv, lockfile unchanged, `uv pip check` clean): same chain, 298 tests OK + smoke (`wsl-rag-chain-after-packaging.txt`); SKILLS-01 suite 59/59 (`wsl-skills01-suite.txt`). `haai_skills` imports without `haai_rag`/ChromaDB/LangChain (asserted in a subprocess test).
  - Exact tested implementation commit: `9b107eb360f80607721d50fe3d7f6868bd32cc09` (pushed to `origin/main`, remote SHA verified; `git archive` snapshot transferred to the empty `~/haai-skills-test/skills01-9b107eb`, `sha256sum -c .haai-manifest` all OK, remote state stamp identical).
  - PRACE job 3338 (`cpu`, 4 CPUs, 8 GiB, 20:45, `COMPLETED 0:0`): SKILLS-01 suite 59/59 on the NFS-backed filesystem, smoke + dependency check passed, RAG-06 111 / RAG-05 91 / RAG-04 21 / RAG-03 37 / RAG-02 38 OK (`testing/skills01/evidence/prace-skills01-job-3338.txt`, `prace-skills01-summary.txt`).
  - Criteria: S01-1 PASS, S01-2 PASS, S01-3 PASS, S01-4 PASS, S01-5 PASS. Not run: nothing required by this task.
  - Cleanup/resources: no persistent process or service; the job ended on its own; only the disposable user-owned test tree under `~/haai-skills-test/` was created (kept for the subsequent Skills tasks, removed at the end of the sequence).
- **Remaining work, limitations and blockers:** None for this task. Design notes for later tasks: hidden entries and symlinks inside packages are rejected by validation; unknown frontmatter keys produce warnings; `validate` is read-only and records no evidence (validation evidence is recorded by `refresh`/`publish`).
- **Handover:** SKILLS-02 builds on `haai_skills.library.Library` (add maintenance/retrieval methods), `haai_skills.validation` (checksums) and the CLI conventions established here.
- **Project-lead acceptance:** Pending.
