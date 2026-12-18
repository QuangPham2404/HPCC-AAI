# HAAI — Implementation Progress

**Last updated:** 18 December 2026  
**Current workstream:** Layer 1 — RAG PoC 1  
**Overall status:** RAG-01 (environment/dependencies) complete pending project-lead acceptance; RAG-02–04 task specifications prepared, not started.

Approved architecture: [RAG-DESIGN.md](planning/design/RAG-DESIGN.md). Roadmap: [PLAN.md](PLAN.md), [RAG_IMPLEMENTATION_PLAN.md](planning/RAG_IMPLEMENTATION_PLAN.md). Agent workflow: [AGENTS.md](AGENTS.md). Task template: [TASK/TASK.md](TASK/TASK.md).

## 1. Task tracker

Register actual task files as they are assigned. Keep this table concise; detailed reports and verification evidence belong in the corresponding task file.

| Task ID | Task / link | Status | Verification / review | Next action or blocker |
| --- | --- | --- | --- | --- |
| RAG-01 | [TASK/RAG-01.md](TASK/RAG-01.md) — Environment and dependency setup | **Complete** (agent-verified, incl. review follow-up) | Agent verification on WSL + PRACE (login pod, Slurm jobs 3119/3120); exact-commit `git archive` sync verified; evidence under [testing/rag01/evidence/](testing/rag01/evidence/) | Project-lead acceptance pending; RAG-02–04 task files prepared |

Status values: **Not started**, **In progress**, **Blocked**, **Complete**. Complete means the task-level acceptance criteria have been verified; project-lead acceptance is tracked separately where applicable.

## 2. Overall implementation state

- RAG architecture and its ten PoC acceptance criteria are approved.
- RAG-01 complete: uv + managed CPython 3.12 selected through live PRACE testing (system Python 3.9 cannot run the MCP SDK); baseline dependencies (chromadb 1.5.5, langchain-community 0.4.1, langchain-text-splitters 1.2.0, mcp 1.30.0) locked in `implementation/uv.lock` and verified reproducible on WSL and PRACE. Details: [RAG-01 progress report](TASK/RAG-01.md).
- Design acceptance criteria AC1–AC10 remain unverified; RAG-01 establishes only the AC10 reproducibility foundation (task-level criteria R01-AC1–AC6 verified).
- No RAG functionality (ingestion, storage, retrieval, MCP serving) exists yet; those are RAG-02–RAG-05.
- Skills and tools are separate workstreams and are not being started.

## 3. Handover

**Last completed work:** RAG-01 — environment and dependency setup, tested on WSL, the PRACE login pod and bounded Slurm jobs (3119, 3120); project-lead-review follow-up applied and verified (uv/Python 3.12 documented as the standard, smoke job requests 2 CPUs for its 4 GiB, exact-commit `git archive` synchronization enforced and re-verified end-to-end at d8c1423).  
**Active task:** None.  
**Next action:** Project lead explicitly assigns the prepared ordered sequence [RAG-02](TASK/RAG-02.md) → [RAG-03](TASK/RAG-03.md) → [RAG-04](TASK/RAG-04.md). Agent starts from `bash implementation/setup-env.sh` (see [implementation/README.md](implementation/README.md)), verifies and commits each stage before advancing under AGENTS.md. RAG-01 project-lead acceptance remains pending unless explicitly confirmed; its agent-verified completion is the technical prerequisite. Register new tasks when assigned.  
**Known outstanding constraints:** `mcp` pinned `>=1,<2` (design names FastMCP; mcp 2.x renamed it — revisit at RAG-05); debug/cpu partition memory limit ~2346 MiB/CPU and `sbatch` spool-copy path behaviour recorded in RAG-01; all three PRACE GPU nodes were drained on 18 December 2026 (no GPU needed for RAG-01; check `sinfo` before GPU-dependent work); test-cluster service-hosting permissions still unverified (RAG-05/RAG-06 concern).

Update this document when a task starts, changes status, is handed off or completes. Summarize the actual current state; link to task-specific evidence rather than duplicating reports. Do not mark unverified work as complete or claim a project-level acceptance criterion passed without evidence.
