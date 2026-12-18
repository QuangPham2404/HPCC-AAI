# HAAI — Implementation Progress

**Last updated:** 18 December 2026  
**Current workstream:** Layer 1 — RAG PoC 1 backend (assigned sequence RAG-02 → RAG-03 → RAG-04 complete)  
**Overall status:** RAG-01, RAG-02, RAG-03 and RAG-04 complete (agent-verified on WSL + PRACE; project-lead acceptance pending for all four). The functional RAG backend with its administrator CLI is finished; MCP exposure (RAG-05) awaits separate assignment.

Approved architecture: [RAG-DESIGN.md](planning/design/RAG-DESIGN.md). Roadmap: [PLAN.md](PLAN.md), [RAG_IMPLEMENTATION_PLAN.md](planning/RAG_IMPLEMENTATION_PLAN.md). Agent workflow: [AGENTS.md](AGENTS.md). Task template: [TASK/TASK.md](TASK/TASK.md).

## 1. Task tracker

Register actual task files as they are assigned. Keep this table concise; detailed reports and verification evidence belong in the corresponding task file.

| Task ID | Task / link | Status | Verification / review | Next action or blocker |
| --- | --- | --- | --- | --- |
| RAG-01 | [TASK/RAG-01.md](TASK/RAG-01.md) — Environment and dependency setup | **Complete** (agent-verified, incl. review follow-up) | Agent verification on WSL + PRACE (login pod, Slurm jobs 3119/3120); exact-commit `git archive` sync verified; evidence under [testing/rag01/evidence/](testing/rag01/evidence/) | Project-lead acceptance pending |
| RAG-02 | [TASK/RAG-02.md](TASK/RAG-02.md) — Initial ingestion and storage | **Complete** (agent-verified) | 25/25 local tests + PRACE job 3123 (25/25 OK, exact-commit 37aa169, state stamp verified); evidence under [testing/rag02/evidence/](testing/rag02/evidence/) | Project-lead acceptance pending |
| RAG-03 | [TASK/RAG-03.md](TASK/RAG-03.md) — Manual database maintenance | **Complete** (agent-verified) | 20/20 local + RAG-02 regression 25/25 + PRACE job 3124 (all OK, exact-commit 63a4737, state stamp verified); evidence under [testing/rag03/evidence/](testing/rag03/evidence/) | Project-lead acceptance pending |
| RAG-04 | [TASK/RAG-04.md](TASK/RAG-04.md) — Semantic retrieval | **Complete** (agent-verified) | 21/21 local + regressions 20/20 + 25/25 + PRACE job 3125 (all OK, exact-commit baeb753, state stamp verified); evidence under [testing/rag04/evidence/](testing/rag04/evidence/) | Project-lead acceptance pending; sequence finished — stop for lead review before RAG-05 |

Status values: **Not started**, **In progress**, **Blocked**, **Complete**. Complete means the task-level acceptance criteria have been verified; project-lead acceptance is tracked separately where applicable.

## 2. Overall implementation state

- RAG architecture and its ten PoC acceptance criteria are approved.
- RAG-01 complete: uv + managed CPython 3.12 selected through live PRACE testing (system Python 3.9 cannot run the MCP SDK); baseline dependencies (chromadb 1.5.5, langchain-community 0.4.1, langchain-text-splitters 1.2.0, mcp 1.30.0) locked in `implementation/uv.lock` and verified reproducible on WSL and PRACE. Details: [RAG-01 progress report](TASK/RAG-01.md).
- RAG-02 complete: the `haai-rag` package under `implementation/src/haai_rag/` implements unified per-instance configuration, mixed-format loading (txt/md/rst/pdf/docx), recursive chunking, Chroma default-MiniLM embedding, persistent ChromaDB storage with batched inserts, the content-hash indexing manifest and the `haai-rag build` CLI. Verified locally (25 tests) and on PRACE (job 3123, 25/25) from pushed commit 37aa169. New parsing dependencies locked; `tokenizers<1` pin required by chromadb 1.5.5's default embedding function. Details: [RAG-02 progress report](TASK/RAG-02.md).
- RAG-03 complete: sync (incremental add/modify/delete/skip with rollback that restores original embeddings), rebuild (staging + atomic swap, never touches valid state on failure), status (read-only, no model instantiation), configuration compatibility rules and the per-bundle maintenance lock that is the RAG-05 coordination boundary. Verified locally (20 tests + 25 RAG-02 regression) and on PRACE (job 3124) from pushed commit 63a4737. Details: [RAG-03 progress report](TASK/RAG-03.md).
- RAG-04 complete: read-only semantic retrieval (`retrieve.py`) with a query-only callable, admin-controlled top_k/threshold, documented squared-L2 distance semantics, structured traceable results (text/source/chunk_id/distance/page) and explicit handling of empty/invalid queries, empty index, missing and incompatible state; `haai-rag search [--json]` as the local test harness. Verified locally (21 tests + 20 + 25 regressions) and on PRACE (job 3125) from pushed commit baeb753. Details: [RAG-04 progress report](TASK/RAG-04.md).
- The assigned sequence is finished: the RAG backend (bundle → build/sync/rebuild/status CLI → independent persistent databases → read-only retrieval) is fully functional and independently verified on both environments. Design AC1, AC2, AC3, AC4, AC5 and the backend aspects of AC8/AC9/AC10 now have supporting evidence from RAG-02–04; remote MCP exposure (AC6, AC7) and the complete PoC demonstration (RAG-05/RAG-06) remain.
- Skills and tools are separate workstreams and are not being started.

## 3. Handover

**Last completed work:** RAG-04 — semantic retrieval: `retrieve.py` (query-only `Retriever.search`, admin-controlled top_k/threshold, structured traceable results, explicit read-only error handling) plus the `haai-rag search [--json]` CLI; 21 local tests + 20 + 25 regressions and PRACE job 3125 verification from exact pushed commit baeb753. The explicitly assigned sequence RAG-02 → RAG-03 → RAG-04 is complete.  
**Active task:** None. The agent stopped after RAG-04 as instructed; RAG-05 (remote MCP exposure) requires a separate explicit assignment.  
**Next action:** Project lead reviews RAG-01–04 (all agent-verified, acceptance pending). When RAG-05 is assigned: initialize instances with `Retriever(bundle_dir)`, expose `retrieve_docs(query)` over Streamable HTTP with the official MCP SDK, enforce the maintenance boundary via `haai_rag.locks.is_locked(bundle_dir)`, and resolve login-pod service-hosting policy (DEVELOPMENT-WORKFLOW §9) plus the `mcp>=1,<2` FastMCP pin decision.  
**Known outstanding constraints:** `mcp` pinned `>=1,<2` (revisit at RAG-05); debug/cpu partition memory cap ~2346 MiB/CPU and `sbatch` spool-copy path behaviour (RAG-01); compute nodes cannot download the embedding model — pre-warm `~/.cache/chroma` on the login pod once (RAG-02); maintenance-lock staleness threshold is 1 h (PID namespaces differ across hosts; RAG-03 report); onnxruntime affinity warnings under 2-CPU Slurm jobs are cosmetic (RAG-03); all three PRACE GPU nodes drained on 18 December 2026 (no GPU needed for RAG-02–04); test-cluster service-hosting permissions still unverified (RAG-05/RAG-06 concern).

Update this document when a task starts, changes status, is handed off or completes. Summarize the actual current state; link to task-specific evidence rather than duplicating reports. Do not mark unverified work as complete or claim a project-level acceptance criterion passed without evidence.
