# HAAI — Skills Library Implementation Plan

**Scope:** Layer 1 — Skills Library PoC 1 (W2.2 in [PLAN.md](../PLAN.md)); initial implementation agent-verified; follow-up review patches and lead acceptance pending.  
**Authority:** [SKILLS-DESIGN.md](design/SKILLS-DESIGN.md), [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md).  
**Live status:** [PROGRESS.md](../PROGRESS.md).

## 1. Objective

Implement the independent, reusable, administrator-managed filesystem skills library using the approved RAG-compatible stack: managed CPython 3.12, uv and the existing lockfile baseline, Python standard library, PyYAML, official MCP SDK/FastMCP and Streamable HTTP. Preserve accepted RAG functionality and dependency compatibility. Each cluster supplies its own content and configuration; no mandatory taxonomy, database, vector retrieval, specific harness or RAG process dependency.

## 2. Stages and gate sequence

| Stage and task | Deliverable / exit milestone | Dependency | Design verification focus | Status |
| --- | --- | --- | --- | --- |
| [SKILLS-01](../TASK/SKILLS-01.md) | Independent library core, package/config discovery, validation and CLI foundation; compatible additive packaging | Approved design / RAG environment | AC1–AC2, AC11 | Agent-verified |
| [SKILLS-02](../TASK/SKILLS-02.md) | Registry, catalogue, immutable per-skill snapshots, publication lifecycle, safe coordination and five maintenance commands | SKILLS-01 | AC3–AC5, AC8 partial; required actual PRACE filesystem locking/publication checks | Agent-verified |
| [SKILLS-03](../TASK/SKILLS-03.md) | Published metadata/search, revision-aware targeted retrieval, four MCP tools and foreground serve | SKILLS-02 | AC5–AC8, AC9/AC11 partial; real client and remote smoke | Agent-verified |
| [SKILLS-04](../TASK/SKILLS-04.md) | Complete infrastructure verification, independent-instance portability, RAG regressions, admin/user docs and acceptance handover | SKILLS-03 | AC1–AC11, final PRACE client demonstration | Agent-verified |
| [SKILLS-04-FIX](../TASK/SKILLS-04-FIX.md) | Review patches F1–F3; incremental regression and final PRACE verification | SKILLS-04 + lead review | AC3–AC9; preserve RAG | Agent-verified |

The project lead may explicitly assign SKILLS-01 → SKILLS-02 → SKILLS-03 → SKILLS-04 as one ordered execution session under AGENTS.md. This plan/task preparation is not an implementation assignment. In a named sequence the agent advances independently only after passing the current task's tests, completing GitHub checkpoints, recording evidence/progress and pushing handover. Lead acceptance is a separate final decision; no interim lead review required for progression when the sequence is authorized.

## 3. Testing and environment safeguards

- Test incrementally during each task; build deterministic unit/integration tests with synthetic skills and invalid fixtures, run as capabilities are added, fix/retest and run accumulated regressions before each gate. SKILLS-04 is integration verification, not first testing.
- Reuse existing RAG environment/dependency patterns. Do not mutate a live RAG venv, uninstall or upgrade pinned dependencies, modify accepted RAG logic/data or recreate an active service environment. Use isolated task test copies and fresh native uv environments with existing locked baseline, additive packaging changes reviewed for compatibility. Run dependency checks, RAG baseline/regressions when shared packaging changes, and the full RAG regression chain at final verification.
- When explicitly assigned, each task authorizes its described bounded PRACE testing under the existing development workflow: exact pushed commit → selective git archive/sync → state-stamp verification → isolated user-owned workspace under $HOME, e.g. ~/haai-skills-test/<run-id>/. Use synthetic files only. Actual PRACE NFS-backed filesystem coordination tested during SKILLS-02, not deferred.
- Login pod for short permitted checks and bounded loopback demos; heavier suites in resource-bounded CPU Slurm jobs. Use approved SSH forwarding for local MCP client tests. Do not overwrite existing RAG env, test bundle, service or shared deployment directories, use sudo/GPU/production data, or leave persistent servers/jobs. Verify scope/policy and stop/report if blocked. Clean only task-owned temporary resources after collecting sanitized evidence.
- Follow task file evidence requirements: exact implementation commit and remote state stamp, commands, outcomes, logs, actual environment, limitations, failure/retest results and final process cleanup. Distinguish two independent bundles from multi-physical-cluster testing, SDK client from harness or LLM testing, and agent verification from lead acceptance.

## 4. Boundaries

No official release, GitLab MR, cluster-wide deployment, comprehensive actual skill library, operational tool workstream, Layer 2 harness, dashboard, advanced semantic search or production authentication. Implementation details can be decided within approved design; escalate material changes. Follow [PROGRESS.md](../PROGRESS.md) for actual status.
