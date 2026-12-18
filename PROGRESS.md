# HAAI — Implementation Progress

**Last updated:** 18 December 2026  
**Current workstream:** Layer 1 — RAG PoC 1 (assigned sequence RAG-02 → RAG-03 → RAG-04, in execution)  
**Overall status:** RAG-01 complete pending project-lead acceptance; RAG-02 complete (agent-verified on WSL + PRACE, handover pushed); RAG-03 in progress; RAG-04 pending in the assigned sequence.

Approved architecture: [RAG-DESIGN.md](planning/design/RAG-DESIGN.md). Roadmap: [PLAN.md](PLAN.md), [RAG_IMPLEMENTATION_PLAN.md](planning/RAG_IMPLEMENTATION_PLAN.md). Agent workflow: [AGENTS.md](AGENTS.md). Task template: [TASK/TASK.md](TASK/TASK.md).

## 1. Task tracker

Register actual task files as they are assigned. Keep this table concise; detailed reports and verification evidence belong in the corresponding task file.

| Task ID | Task / link | Status | Verification / review | Next action or blocker |
| --- | --- | --- | --- | --- |
| RAG-01 | [TASK/RAG-01.md](TASK/RAG-01.md) — Environment and dependency setup | **Complete** (agent-verified, incl. review follow-up) | Agent verification on WSL + PRACE (login pod, Slurm jobs 3119/3120); exact-commit `git archive` sync verified; evidence under [testing/rag01/evidence/](testing/rag01/evidence/) | Project-lead acceptance pending |
| RAG-02 | [TASK/RAG-02.md](TASK/RAG-02.md) — Initial ingestion and storage | **Complete** (agent-verified) | 25/25 local tests + PRACE job 3123 (25/25 OK, exact-commit 37aa169, state stamp verified); evidence under [testing/rag02/evidence/](testing/rag02/evidence/) | Project-lead acceptance pending; prerequisites for RAG-03 met — sequence continues |

Status values: **Not started**, **In progress**, **Blocked**, **Complete**. Complete means the task-level acceptance criteria have been verified; project-lead acceptance is tracked separately where applicable.

## 2. Overall implementation state

- RAG architecture and its ten PoC acceptance criteria are approved.
- RAG-01 complete: uv + managed CPython 3.12 selected through live PRACE testing (system Python 3.9 cannot run the MCP SDK); baseline dependencies (chromadb 1.5.5, langchain-community 0.4.1, langchain-text-splitters 1.2.0, mcp 1.30.0) locked in `implementation/uv.lock` and verified reproducible on WSL and PRACE. Details: [RAG-01 progress report](TASK/RAG-01.md).
- RAG-02 complete: the `haai-rag` package under `implementation/src/haai_rag/` implements unified per-instance configuration, mixed-format loading (txt/md/rst/pdf/docx), recursive chunking, Chroma default-MiniLM embedding, persistent ChromaDB storage with batched inserts, the content-hash indexing manifest and the `haai-rag build` CLI. Verified locally (25 tests) and on PRACE (job 3123, 25/25) from pushed commit 37aa169. New parsing dependencies locked; `tokenizers<1` pin required by chromadb 1.5.5's default embedding function. Details: [RAG-02 progress report](TASK/RAG-02.md).
- Design acceptance criteria AC1, AC2, AC4 (config part), AC8 (independent-instance part) and AC10 (reproducibility part) now have supporting backend evidence from RAG-02; full design-level confirmation remains for RAG-06.
- PRACE operational fact: compute nodes cannot reach the embedding-model CDN — the MiniLM cache must be pre-warmed once on the login pod (see RAG-02 report); GPU nodes still drained (not needed for RAG-02–04).
- No retrieval interface (RAG-04, in progress via the assigned sequence), no MCP serving (RAG-05), no maintenance operations yet (RAG-03 in progress).
- Skills and tools are separate workstreams and are not being started.

## 3. Handover

**Last completed work:** RAG-02 — initial ingestion and storage: `haai-rag` package (config, loaders, chunking, store, manifest, build CLI) with 25 local tests and PRACE job 3123 verification from exact pushed commit 37aa169; PRACE model-cache constraint discovered and documented (pre-warm on login pod).  
**Active task:** RAG-03 — manual database maintenance (sync/rebuild/status, compatibility rules, failure preservation, maintenance lock). Prerequisites met; agent continues the explicitly assigned ordered sequence RAG-02 → RAG-03 → RAG-04 per AGENTS.md.  
**Next action:** Implement RAG-03 on top of the RAG-02 state (reuse `ingest.py` helpers, `manifest.py` signatures, `store.py` operations); verify locally, push, then PRACE-verify from the pushed commit. RAG-01/RAG-02 project-lead acceptance remains pending unless explicitly confirmed.  
**Known outstanding constraints:** `mcp` pinned `>=1,<2` (revisit at RAG-05); debug/cpu partition memory cap ~2346 MiB/CPU and `sbatch` spool-copy path behaviour (RAG-01); compute nodes cannot download the embedding model — pre-warm `~/.cache/chroma` on the login pod once (RAG-02); all three PRACE GPU nodes drained on 18 December 2026 (no GPU needed for RAG-02–04); test-cluster service-hosting permissions still unverified (RAG-05/RAG-06 concern).

Update this document when a task starts, changes status, is handed off or completes. Summarize the actual current state; link to task-specific evidence rather than duplicating reports. Do not mark unverified work as complete or claim a project-level acceptance criterion passed without evidence.
