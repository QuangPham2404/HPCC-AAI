# TASK — SKILLS-02: Publication, registry, catalogue and admin CLI

## 1. Implementation Instructions

**Task ID:** SKILLS-02  
**Objective:** Implement safe, independent per-skill publication and complete the administrative maintenance interfaces.  
**Prerequisites / dependencies:** SKILLS-01 verified and handed over.  

### References

- [SKILLS-DESIGN.md](../planning/design/SKILLS-DESIGN.md) — D2–D4, §9; AC3–AC5 and administrative portion of AC8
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

1. Build on SKILLS-01's core, not a separate library architecture. Implement generated registry.json and CATALOG.md derived from filesystem observations and registry state. Catalogue includes linked names, concise descriptions, optional category/scope, publication/validation state, dirty/missing/invalid packages and honest counts. Persist enough revision/checksum information to detect added/modified/deleted source; do not require manual edits to generated files. Do not treat catalogue as access control.
2. Implement `refresh`, `publish <name>`, `unpublish <name>`, `status` alongside `validate [name]` (five admin maintenance commands total; `serve` in SKILLS-03). Refresh reconciles metadata and never implicitly publishes/unpublishes/replaces an active snapshot. Status reports actual library, registry, dirty/invalid/discrepancy and maintenance state, with service status unknown/not running as appropriate until SKILLS-03.
3. Stage independent copies using Python standard library file operations; validate the exact staged material, compute deterministic SHA-256 package checksums, activate one immutable revision using an atomic same-filesystem registry replacement (e.g. os.replace). Avoid unauthorized writes/removals through malformed path or external symlink. Never copy over active snapshot in place. Keep unrelated snapshots intact. Unpublish removes access before retiring the snapshot; preserve editable source. Handle newly added, edited, removed, missing-active-snapshot and accidental source deletion correctly; no fall back to source, no indiscriminate deletion. Preserve prior valid state on validation/staging failure; report partial derived catalogue failure and repair by refresh. Handle interrupted operations safely.
4. Implement short per-instance coordination for mutating CLI operations and readers/retirement, not a service-lifetime exclusive lock. Evaluate native locking (fcntl.flock on stable per-instance file is candidate) and same-filesystem atomic replacement on actual PRACE storage. Do not assume local ext4 semantics on NFS. Verify interprocess contention, release on exit/failure, reader consistency, retirement, interrupted publication and independence of separate instances; use a suitable lightweight alternative within approved design if needed, escalate material changes. Do not evict live locks by age. Document manual recovery and limits; no new lock-control CLI commands unless separately approved.
5. Establish a read-only core path for checking active revision and reading a coherent approved snapshot (used by SKILLS-03). Test it with concurrent processes/fault injection now. Use only staged/published controlled paths, exclude maintainer tests from user resource exposure, do not execute any scripts. Do not implement MCP yet.
6. Run targeted tests as each feature is built: registry/catalogue, happy-path lifecycle, dirty state, failure injection, path safeguards, concurrency and CLI. Reuse safe utilities from RAG if compatible without importing its backend or changing RAG's locking semantics.

### PRACE testing scope

| ID | Criterion | Required evidence |
| --- | --- | --- |
| S02-1 | Catalogue and registry (AC3) | Add, invalid, modify, delete and empty-state tests; descriptions, navigable links, counts and truthful validation/dirty/publication status; no implicit publication or broken links. |
| S02-2 | Publication lifecycle (AC4) | Add→refresh→publish→unpublish→edit→republish→remove; source edit/delete cannot change active snapshot; revision and hashes correct, unaffected skills preserved; source never served. |
| S02-3 | Failure safety (AC5) | Injection at validation, staging, registry activation and catalogue/publish cleanup boundaries; no partial invalid exposure, previous valid state preserved or accurate reported outcome, safe reconciliation/recovery. |
| S02-4 | Concurrency (AC5) | Real independent process tests locally and on actual PRACE filesystem; conflicting mutations serialized/rejected, readers never see partial copies, timeouts/failure release and retirement safe; independent bundles unaffected. |
| S02-5 | CLI and regression (AC8 partial) | Invoke all five admin commands via real entry point, sensible exit codes/status, no script execution; all SKILLS-01 tests and applicable RAG regressions pass. |
| S02-6 | Evidence | Local and required exact-commit PRACE outcomes, actual lock choice and limitations documented; test during implementation and verified handover. |

### Acceptance criteria and verification

Required on PRACE before this gate: create disposable synthetic packages and run bounded multiprocess filesystem checks of actual lock contention, release, atomic registry replacement, snapshot reader/retirement and per-instance isolation on the NFS-backed user workspace. Record mount/filesystem type and actual verified behaviour (same-host/pod versus cross-host if required/authorized; no unsupported distributed-lock claims). Use bounded Slurm CPU jobs for heavier tests. No persistent process/service; report and stop if safe semantics cannot be established.

## 2. Progress Report

<!-- Agent: replace this comment with the report when work begins. Keep Section 1 unchanged.
- Status: Not started / In progress / Blocked / Complete
- Last updated:
- Implementation summary and files changed:
- Verification: commands, environments, exact tested implementation SHA and remote state stamp (if applicable), actual outcomes, evidence paths, passed/failed/not-run criteria; record relevant regression outcomes and resource/cleanup checks.
- Remaining work, limitations and blockers:
- Handover:
- Project-lead acceptance: Pending / Accepted (only after explicit project-lead confirmation).
Update PROGRESS.md and commit/push task-scoped handover before advancement. -->
