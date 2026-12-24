# TASK — SKILLS-04: System verification, portability and documentation

## 1. Implementation Instructions

**Task ID:** SKILLS-04  
**Objective:** Verify the complete implemented Skills Library against the approved PoC acceptance criteria and prepare an evidence-backed lead acceptance handover.  
**Prerequisites / dependencies:** SKILLS-01–03 verified and pushed; bounded PRACE testing authorization with assignment.  

### References

- [SKILLS-DESIGN.md](../planning/design/SKILLS-DESIGN.md) — §10 AC1–AC11, D1–D6 and deferred scope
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

1. Review prior task evidence and tests; do not repeat unrelated development or defer earlier gates. Resolve only integration defects within approved Skills scope, testing every fix immediately and re-running affected and accumulated regressions. Preserve RAG's approved code/data behavior; any material change requires lead review.
2. Run final full Skills verification and the accepted RAG regression chain in clean native managed Python 3.12 + uv environments (do not touch a live RAG service or bundle). Confirm dependency/lock integrity and both entry points; Skills works without importing RAG/Chroma/LangChain or requiring RAG data, service or LLM. Reproduce installation using committed metadata and lock. Record exact implementation commit tested and distinguish doc-only handover commits.
3. Perform an end-to-end admin scenario using the real CLI and synthetic skill packages on PRACE: manually add files, validate/refresh, inspect generated catalogue, publish, start service, test access, unpublish/edit/republish/remove while service remains running, verify status/dirty checks, invalid publication/failure safety and cleanup. Test from a separate user-side MCP client using the approved tunnel: discovery/search, selected SKILL.md and supporting file, revision checking, denied unavailable content, no admin/write/execute capabilities. A real compatible SDK client suffices for automated protocol evidence; an actual agent harness demonstration is useful if available without incurring unapproved model access/cost. Clearly distinguish actual client evidence from lead's later hands-on agent acceptance; do not claim a harness or LLM check if not run.
4. Portability test: create two independent deployment bundles with different local content and configuration, on the same test environment using identical code; run separate services with unused ports, verify separate registry/catalogue/locks and published discovery/retrieval, and prove publishing in one cannot change the other. No GAAS/Wildfly real deployment; call this simulated independent-instance portability.
5. Document the shared setup, maintainer workflow (including recovery/diagnostic boundaries and Ctrl+C), user MCP setup and progressive retrieval guidance (OpenCode/Codex/Claude Code examples only where supported/verified; distinguish instructions from executed tests), deployment limitations, security boundaries and basic troubleshooting. Extend implementation README and a focused Skills usage guide as appropriate; do not modify approved design or unrelated RAG docs. Provide short hands-on lead acceptance checklist and AC1–AC11 traceability with evidence references. No official deployment, actual production skill authoring, dashboard, tool-library or harness implementation.
6. Report final limitations, all verified/unrun/blocked criteria, exact commit/remote stamp, test counts and cleanup. Mark task Complete only when required design criteria have supporting verification; lead acceptance remains Pending and must not be inferred from green tests.

### PRACE testing scope

| ID | Criterion | Required evidence |
| --- | --- | --- |
| S04-1 | Reproducibility and preservation | Fresh locked environment local and PRACE, dependency integrity/pins and both entry points, complete existing RAG regression chain passes, no changes to accepted RAG functionality or data. |
| S04-2 | Full lifecycle (AC1–AC5, AC8) | Complete CLI/admin workflow on PRACE; actual catalogue, published state, validation/dirty/failure/locking and live maintenance evidence; previous failure cases reverified by suite. |
| S04-3 | Remote consumer (AC6–AC8, AC10–AC11) | Actual local compatible client through SSH tunnel to test service, published-only routing/get/file, unauthorized/unsafe access denied and service shutdown; independent of RAG and specific LLM/harness. |
| S04-4 | Portability (AC9) | Two bundles, same core, differing content, independent configs/ports and mutation isolation; state exactly what was tested. |
| S04-5 | Full design traceability | AC1–AC11 verification matrix links concrete passing test/evidence; full Skills regression chain locally and PRACE, any unrun checks explicitly reported and required blockers resolved before completion. |
| S04-6 | Documentation and handover | Reproducible admin and researcher instructions, lead acceptance checklist, limitations, actual test SHA/evidence and clean process/job shutdown; progress record and pushed handover. |

### Acceptance criteria and verification

Required: exact-commit PRACE isolated test copy and two synthetic bundles in a task-owned fresh workspace. Use bounded CPU Slurm job for heavy regression suites, lightweight login-pod loopback service demo with approved SSH forwarding. Exercise real filesystem publication/locking again in integrated workflow; verify unrelated RAG paths/processes untouched. Collect sanitized evidence, stop task-owned servers/tunnels/jobs, leave only authorized disposable evidence/fixtures or clean the task-owned workspace, never touch unrelated data.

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
