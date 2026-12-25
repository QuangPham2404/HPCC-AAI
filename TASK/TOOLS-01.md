# TASK — TOOLS-01: Library foundation and validation

## 1. Implementation Instructions

**Task ID:** TOOLS-01  
**Objective:** Establish an independently importable filesystem Tools Library core and non-executing package/definition validation using the existing HAAI environment.  
**Prerequisites / dependencies:** Approved TOOLS-DESIGN; current GitHub main; accepted RAG and agent-verified Skills baseline. Skills lead acceptance need not be fabricated or treated as an implementation dependency.

### References

- [TOOLS-DESIGN.md](../planning/design/TOOLS-DESIGN.md) — §§1–5, 9 and AC1–AC2/AC11 (foundation portions)
- [TOOLS_IMPLEMENTATION_PLAN.md](../planning/TOOLS_IMPLEMENTATION_PLAN.md)
- [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md), [PROGRESS.md](../PROGRESS.md)
- [Implementation README](../implementation/README.md), [pyproject.toml](../implementation/pyproject.toml), [uv.lock](../implementation/uv.lock); existing verified Skills/RAG patterns and tests.

### Execution and verification rules

- Read and follow [TOOLS-DESIGN.md](../planning/design/TOOLS-DESIGN.md), [TOOLS_IMPLEMENTATION_PLAN.md](../planning/TOOLS_IMPLEMENTATION_PLAN.md) §3, [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md) and the relevant [PROGRESS.md](../PROGRESS.md) entries before implementation. The approved design is authoritative; the common plan's environment, incremental testing, PRACE and handover rules are required for this task.
- Test each capability during implementation; add reproducible tests, fix/retest immediately, run all accumulated Tools suites at this gate. Use the existing Python 3.12/uv/PyYAML/official MCP SDK stack and locked dependency versions. Protect both RAG and Skills: test in isolated environments; never change the live shared venv, services, data or existing implementation to make tests pass.
- On explicit assignment of this task, perform the bounded PRACE checks below in a fresh disposable task-owned user directory under `~/haai-tools-test/<run-id>/` via `ssh prace-login`. Push and verify exact SHA before archive/sync; verify stamp and manifest; use bounded CPU Slurm jobs for heavier tests, short permitted login-pod checks only. Record evidence before cleanup. Stop if access or policies prevent a required verification.
- No additional frameworks, production deployment, official release/MR, persistent tool-call tracking, privileged operations, actual HPC tool curation or Layer 2 work. Record actual outcomes and limits; only mark agent-verified after the gate passes, push the report and progress update, leave lead acceptance pending.

### Implementation requirements

1. Inspect the existing environment setup, pyproject/lock, RAG and Skills CLI packaging. Verify clean baseline regressions before changes. Add `implementation/src/haai_tools/` and `haai-tools` CLI entry point to the shared project (additive packaging; do not rename packages or break existing entry points). Standalone import and validation must not depend on RAG/Skills imports, DBs, downloaded model or running services.
2. Implement one independent bundle with administrator configuration, source discovery, deterministic reporting and safe resolved locations. Support default and custom paths, empty library, flat package directories, separate generated paths. Input limits must be bounded; reject invalid config/unknown keys/overlap, unsafe filesystem paths and symlinks at configuration load and on relevant use. Review the Skills follow-up safety findings and actual patched modules before choosing path policy.
3. Define and document the HAAI package manifest `tool.yaml`: stable name/identity mapping, unique MCP-compatible name, concise description, runtime (Python/Bash/native executable), package-relative entrypoint, bounded object input schema and optional per-tool timeout. Support a documented compatible JSON Schema subset or appropriate locked validator; reject unsupported/malformed schemas and external references. Choose clear explicit bounds and scalar/array/object rules as needed; no silent unknown constraints. Validate supported runtime and entrypoint type/permissions without running/importing code or probing dependencies.
4. Compute deterministic content identity covering the manifest, all packaged files and execution-relevant permission state; do bounded scanning/hashing, reject symlinks, special files, traversal and ambiguous entries. Keep tests optional and never run them from validation. Inputs are data, not runtime selection or command templates.
5. Implement `haai-tools validate --bundle DIR [NAME]` with human-readable actionable diagnostics and useful JSON report, normal exit codes and version/help. Validation is read-only and non-executing; no registry/publication mutations. Design core APIs for later lifecycle and execution; stop at foundation.
6. Document package/config contract and regression runner in implementation/test README or equivalent, not final handbooks yet. Do not implement publish/serve/execution ahead of their assigned stages.

### Testing during implementation and PRACE scope

- Unit and CLI tests throughout: valid Python/Bash/native declarations and fixtures, required metadata and schema errors, duplicate/ambiguous names, missing/malicious entrypoints, non-executable native file, symlinked files and generated paths inside/outside bundle (before config load and after), custom layouts, empty bundle, unsafe/special entries, resource bounds, content/mode hash changes, and validation without writes or script execution. Include marker fixture that would write if run; it must remain absent after validation. Use disposable sentinels.
- Verify clean baseline complete RAG and Skills suites in fresh locked environments locally and on PRACE, then re-run both after additive packaging. Verify all three entry points, uv lock consistency, unchanged dependency resolution and dependency check. Record actual baseline/post-change totals and hashes/diff. Baseline testing may use the already-pushed verified starting commit; sync the post-change implementation only after exact commit push.
- PRACE: isolated locked environment and full TOOLS-01 package/path/config suite on the actual Linux/NFS home; heavy regression chains via bounded CPU jobs. No persistent service, published runtime or privileged operations. Evidence under `testing/tools01/`.

### Acceptance criteria and verification

| ID | Required outcome | Required evidence |
| --- | --- | --- |
| T01-1 (AC1, AC11) | Independent library/config and shared packaging | Empty/custom instance, import independence, all entry points, lock/dependency check |
| T01-2 (AC2) | Deterministic non-executing package validation | Valid/malformed manifests, schema, entrypoint, mode, package bounds, source/path and sentinel tests; no launch |
| T01-3 (AC4 partial) | Deterministic integrity identity | Changed bytes/mode detected and safe paths enforced for later publication |
| T01-4 (AC10, AC11 partial) | Exact-host reproducibility and protected baseline | Local + PRACE Tools-01 and before/after RAG/Skills chains, tested SHAs and cleanup |

## 2. Progress Report

- **Status:** Complete (agent-verified); project-lead acceptance pending.
- **Last updated:** 25 December 2026.
- **Implementation summary:** independent `haai_tools` package: bundle configuration (`config.py`), safe YAML/file/path primitives (`files.py`), `tool.yaml` contract (`manifest.py`), closed input-schema subset (`schema.py`), non-executing validation and content identity (`package.py`), library facade and `haai-tools validate`. The contract and configuration are documented in [implementation/README.md](../implementation/README.md#haai-tools--software-tools-library-package-poc-1).
- **Decisions within the approved design:**
  - Directory `calculate-sum` maps one-to-one to MCP name `calculate_sum`; a package claiming another package's name is invalid, its rightful owner stays valid with a warning.
  - The path policy is stricter than in Skills: symlinks inside the bundle are refused for the source library and `config.yaml` too. Only loopback hosts are accepted, because the service will execute code without authentication.
  - Schemas are evaluated by `jsonschema`, already locked as a requirement of the pinned MCP SDK. It is not declared as a direct dependency, so `uv.lock` stays byte-identical.
- **Files:** `implementation/src/haai_tools/`, `implementation/pyproject.toml` (entry point and package path only), `implementation/README.md`, `testing/tools_common/`, `testing/tools01/`.
- **Existing test changed:** `testing/skills04/test_skills04.py` compared the shipped package list with exactly two entries; it now expects the third, additive one. RAG and Skills sources are unchanged.
- **Verification:** tested commit `cc330e76bf6c79a4c2cd2c3976d450bae56a780f` (pushed, GitHub SHA verified, `git archive` sync, stamp identical, manifest OK before and after testing).

| Check | Before packaging (`e8a51cb`) | After packaging (`cc330e7`) |
| --- | --- | --- |
| Local fresh clone, own locked environment | RAG 298/298, Skills 182/182 | RAG 298/298, Skills 182/182, Tools-01 42/42 |
| PRACE CPU jobs, own locked environment | Job 3407: RAG 298/298, Skills 182/182 | Job 3413: RAG 298/298, Skills 182/182, Tools-01 42/42 (bundles on the NFSv4 home) |
| Smoke, `uv pip check`, entry points | Passed | Passed; all three entry points |
| `uv.lock` SHA-256 | `f9ed7f54…` | Identical |

  Commands: `testing/tools01/run_tests.sh`; `sbatch --array=0-6 testing/tools_common/prace-suites.sh tools01`. Evidence: [testing/tools01/evidence/](../testing/tools01/evidence/).
- **Failures and retests:** the first local run had 4 failing cases, all from the new test fixture helper (it could not override `name`); fixed and rerun. No regression failed.

| Criterion | Status | Evidence (classes in `test_tools01.py`) |
| --- | --- | --- |
| T01-1 | PASS | `ConfigTests`, `DiscoveryTests`, `PackagingTests` |
| T01-2 | PASS | `ManifestTests`, `SchemaTests`, `PackageSafetyTests`, `CliTests` |
| T01-3 | PASS | `IdentityTests`, `PackageSafetyTests` |
| T01-4 | PASS | Table above, evidence directory |

- **Remaining limitations / blockers:** none blocking. Validation proves structure, not semantic safety or available dependencies. Checks and use are separate steps, so this is no sandbox against a process swapping files concurrently.
- **Cleanup:** the PRACE baseline and post-change trees were removed after evidence collection.
- **Handover:** TOOLS-02 may start.
- **Project-lead acceptance:** Pending.
