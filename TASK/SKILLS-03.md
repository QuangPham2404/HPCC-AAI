# TASK — SKILLS-03: Retrieval, routing and read-only MCP

## 1. Implementation Instructions

**Task ID:** SKILLS-03  
**Objective:** Provide independent agent-facing discovery, search, selected skill/file retrieval and a locally/ remotely accessible Skills MCP service.  
**Prerequisites / dependencies:** SKILLS-02 verified, including PRACE filesystem/coordination checks.  

### References

- [SKILLS-DESIGN.md](../planning/design/SKILLS-DESIGN.md) — D3.3, D4–D6; AC6–AC8/AC9 (partial), AC11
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

1. Implement read-only discovery and bounded deterministic keyword/metadata search using the library core, no vector store, embeddings, LLM or native skill extension dependency. Return only active published skill identity, concise description and useful optional metadata/revision. Design predictable relevance/no-match handling; do not return arbitrary irrelevant results or full packages during discovery. Use synthetic fixture cases with overlapping concepts/descriptions and distinct tasks.
2. Implement selected retrieval: main SKILL.md, named permitted relative supporting text files/source/templates on demand. Include publication identity/revision, check expected revision (or equivalent mechanism from design), reject stale requests against a replaced/unpublished skill. Validate every path and active revision, reject traversal/absolute/unsupported/oversized paths and package escapes; deny maintainer tests, internal files, source content and unrelated packages. No execution, raw unrestricted file API or administrative operations.
3. Implement a thin Skills-specific server with the existing official `mcp` 1.30.0 SDK and its FastMCP / Streamable HTTP support. Use the tested RAG lifecycle/config/error-handling patterns where appropriate, without dependency on RAG's server/database or RAG's exclusive service-lifetime lock. Explicitly expose only `list_skills()`, `search_skills(query)`, `get_skill(name)`, `get_skill_file(name,path)` (expected revision option or equivalent as needed); strict validated schemas, sanitized bounded results. No separate FastMCP dependency, wrapper service, agent orchestration or skill execution.
4. Complete `haai-skills serve` foreground start/stop (Ctrl+C), approved loopback binding/default port, separate instance config, accurate and bounded status observation without claiming unverified liveness, readiness/invalid-state failures and clean shutdown. Publication/withdrawal is visible to subsequent calls while the server runs; ensure in-flight consistency and no stale cache bypass. No persistent daemon.
5. Incrementally test search and read API, then actual SDK client/server processes and actual concurrent admin publication. Independently invoke every exposed tool and reject malformed requests. Two active instances with isolated configs/ports are required in the accumulated test suite. Add reproducible client registration examples and instructions on discovery→activation→targeted file access; ordinary MCP retrieval is not automatic native skill activation.

### PRACE testing scope

| ID | Criterion | Required evidence |
| --- | --- | --- |
| S03-1 | Discovery and routing (AC6) | Published-only names/descriptions, relevant bounded search, explicit no-match, no full instructions until activation; verify update/withdrawal visible. |
| S03-2 | Progressive retrieval and access safety (AC7) | Main file and individual references/scripts retrieved separately, revision checks, rejected known unpublished names/paths, malformed/oversized/traversal/symlink/test/registry access; execution sentinel untouched. |
| S03-3 | Real MCP contract (AC6–AC8) | Actual SDK client lists exactly the four allowed tools and invokes each; invalid calls sanitized, no admin/write tools; separate core tests. |
| S03-4 | Live maintenance and lifecycle (AC5/AC8) | Foreground Ctrl+C shutdown, truthful status, publish/unpublish/republish during service without restart, concurrent retrieval safe and unrelated skills unaffected. |
| S03-5 | Independent instances (AC9/AC11 partial) | Two distinct bundles/ports, no cross-instance content/state or RAG/LLM/harness dependency; regression suites pass. |
| S03-6 | PRACE remote smoke | Exact pushed commit, actual loopback and tunnel client results, status/stop/cleanup evidence; no persistent service. All accumulated Skills tests pass and record relevant RAG regression results. |

### Acceptance criteria and verification

Required: on PRACE run bounded loopback-only server smoke test with synthetic fixture bundle, verify SDK client from local WSL through approved SSH forwarding on an unused port, exercise discovery, retrieval and publish/unpublish while running. Capture actual remote state stamp, process and tunnel evidence; stop task-owned service/tunnel on completion, failure or timeout. Run tests for remaining cases using local subprocesses or resource-bounded remote CPU job as appropriate. No live user-facing service or RAG endpoint change.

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
