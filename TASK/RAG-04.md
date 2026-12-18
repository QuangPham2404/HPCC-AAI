# TASK — RAG-04: Semantic Retrieval

## 1. Implementation Instructions

**Task ID:** RAG-04  
**Objective:** Deliver a fully functional local/backend RAG subsystem, independent of MCP, by adding a reusable read-only semantic retrieval interface to the persistent knowledge infrastructure.  
**Prerequisites / dependencies:** RAG-02 and RAG-03 all task-level criteria verified; implementation and handovers committed/pushed. Reuse unified config, persistent database, embedding identity and maintenance operations.

### References

- [RAG-DESIGN.md](../planning/design/RAG-DESIGN.md): §4.1–4.3, §5, §6, §7 query-only contract, §9.1, AC5, AC8, AC10.
- [RAG-02](RAG-02.md), [RAG-03](RAG-03.md), [implementation plan](../planning/RAG_IMPLEMENTATION_PLAN.md).

### Implementation requirements

**O1/O2 — Query embedding and semantic search**
- Implement callable retrieval using the selected instance's existing Chroma database and the same default MiniLM embedding space used during ingestion. Use Chroma's vector query API and the configured/default semantic distance metric. Validate inputs; require a meaningful text query, handle empty corpus, no result, invalid/missing database/config or incompatible indexing state explicitly. Do not silently initialize a missing database, ingest, rebuild or change the store in response to a search.
- Return nearest relevant chunks from the selected instance only; basic relevance must be demonstrated using representative known synthetic HPC documents and paraphrased queries, not just exact string lookup. No separate LLM/generation, hybrid retrieval, reranking, query rewriting or quality optimization.

**O3 — Admin-controlled retrieval configuration**
- Use the retrieval section of the same optional per-instance config created in RAG-02. Use semantic strategy and default Top-K 5, allow admin override, and document effective distance metric; if supporting optional distance threshold, disable it by default and apply its documented semantics consistently, otherwise reject unsupported threshold settings explicitly. No runtime query-side overrides of Top-K/model/backend/instance selection/threshold.
- The public consumer-facing callable takes a query only after binding/initializing the selected instance via administrator configuration; an internal helper/constructor may accept the admin context. Changing retrieval-only config does not change embeddings or require a rebuild. Ensure unsupported configuration fails clearly.

**O4 — Structured output**
- Return original stored text chunks, source path/name, chunk ID, backend distance and page/location where available. Preserve actual metadata and original content without synthesizing answers or fabricating page numbers. Define a stable documented structured result/error contract suitable for the later retrieve_docs(query) MCP wrapper; use unambiguous distance semantics rather than calibrated confidence claims.

**O5/O6 — Independent reusable retrieval interface**
- Demonstrate two different synthetic bundles with distinct persistent databases/configs and corpora, using identical implementation. Verify queries do not return chunks from the other instance; changes/rebuild in one do not change the other. No shared registry or mandatory central database.
- Provide a minimal repeatable local invocation/test harness (e.g. Python call or CLI test entry) for exercising retrieval independent of MCP. Document how RAG-05 can initialize an instance and call the function without reimplementing retrieval.
- Deliver combined backend demonstration: ordinary document folder, unified optional config, manual build/sync/rebuild/status CLI, structured retrieval, persistent independent databases. No additional document/config editor commands needed.

### Execution and scope boundaries

- Follow [AGENTS.md](../AGENTS.md) and **[DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md)**. Use the RAG-01 uv/CPython 3.12 environment. Add only necessary dependencies, documenting the reason and committing `implementation/pyproject.toml` and `implementation/uv.lock` together. Preserve the baseline stack and applicable license notices when adapting AMD code.
- Put reusable implementation and usage instructions under `implementation/`, tests, synthetic fixtures and sanitized evidence under `testing/rag04/`. Do not hardcode cluster names/paths in reusable code. Do not commit actual private cluster documents, credentials, generated indexes, model weights, caches or virtual environments.
- Develop locally in WSL, run the required local checks, commit and push task-scoped implementation/test changes to HPCC-AAI GitHub `main` (unless explicitly directed otherwise), and verify the pushed SHA. Then use **`git archive` from that exact pushed commit**, not a working-tree archive, to selectively synchronize the needed files and verify the remote state stamp before testing. Fix problems locally and repeat the workflow.
- This task authorizes bounded PRACE CPU testing and selective synchronization in a fresh dedicated user-owned test directory under `$HOME` (e.g. `~/haai-rag04-test`), using synthetic fixtures, with disposable outputs confined to authorized storage; check the destination and active jobs before replacing any test tree. Recreate the environment on PRACE from the committed lock. Follow cluster policy: light setup/submission on login pod only; resource-intensive parsing/embedding and database test runs in bounded CPU Slurm jobs, with project account, explicit CPUs/memory/time respecting the approximately 2346 MiB-per-CPU cap, paths resolved from `SLURM_SUBMIT_DIR`. No GPU required. Check actual storage, model-download/CPU compatibility and report failures; no policy bypass.
- **GitHub only. No GitLab edits, commits, pushes, MRs, official deployment, releases, long-running services, or MCP endpoint exposure.** Do not start RAG-05 or unrelated Layer 1 work. No elevated privileges or shared/production paths.
- At this stage's gate, run every required check and record objective evidence. Update this task's Progress Report and `PROGRESS.md`, commit and push handover records, and record tested implementation SHA separately from the documentation commit. If all criteria pass, mark Complete (agent-verified; project-lead acceptance pending unless explicitly given). Stop after RAG-04, even if all criteria pass; RAG-05 requires a separate assignment. If checks fail, fix within scope and rerun; if a required check remains blocked, a material design change or new authorization is needed, or a push fails, record the blocker and stop rather than advancing.

**Out of scope:** MCP server/wrapper/transport, remote service hosting, agent-client configuration, authentication, coordinated service stop/start, end-to-end remote agent demonstration; RAG-05/06 are separate assignments. A bounded test on PRACE does not authorize a persistent service.

### Acceptance criteria and verification

| ID | Acceptance criterion | Required verification / evidence |
| --- | --- | --- |
| R04-AC1 | Real semantic retrieval | Build synthetic labeled corpus with distinct topics and representative paraphrased queries; predefine expected relevant source(s), verify relevant original chunks among returned top-k for a concise documented test set, actual same-model embedding and Chroma search. Report results, distances and limitations; no claims of optimized accuracy. |
| R04-AC2 | Admin configuration and read-only query boundary | Test default and overridden Top-K, invalid settings, optional threshold behavior if implemented, rejection of query-side overrides; validate empty/invalid query, fewer chunks than K, empty index, missing/incompatible state. Verify retrieval performs no ingestion/mutation by comparing persisted IDs/embeddings/manifest and observing no write operations to index state (backend internal bookkeeping is not a document mutation). |
| R04-AC3 | Structured traceable result | Verify returned text is identical to stored source chunks; source/chunk ID/distance valid and location/page preserved when available, omitted or explicitly null otherwise; document distance metric and result/error schema. |
| R04-AC4 | Independent instances and updated results | Build two synthetic bundles using unchanged core code, query both, demonstrate no cross-instance results and different admin configurations; sync changes in one and confirm retrieval reflects new/deleted content while other instance stays unchanged. Verify reopen in a new process. |
| R04-AC5 | Complete backend verification on both environments | Run RAG-02/03 regression suites plus retrieval suite locally. Run bounded CPU PRACE integration from exact pushed snapshot: build → search → manual sync/rebuild/status → search/reopen, including independent instance checks and real embedding. Record state stamp, job results and limitations; rerun environment smoke if dependencies change. |
| R04-AC6 | Handover ready for MCP | Document clean setup, bundle and single config, all admin CLI operations, callable retrieval interface, example structured results and testing; commit/push implementation and handover, mark actual task criteria verified only. Stop for lead review before RAG-05. |

These criteria support design AC5 and backend aspects of AC8/AC10 and earlier ACs. Do not claim remote MCP/client access, service maintenance or complete PoC acceptance before RAG-05/06.

## 2. Progress Report

<!-- Agent: replace this comment when execution begins. Keep Section 1 unchanged.
- Status: Not started / In progress / Blocked / Complete
- Last updated:
- Implementation summary and changed files
- Exact commands/tests and results per acceptance ID, evidence paths, regression results; explicitly identify failures and unrun checks
- GitHub branch and tested implementation SHA(s), archive paths, matching PRACE state stamp, job IDs/status/logs
- New dependencies and reasons (if any), setup/usage notes
- Remaining work, limitations, blockers
- Handover and gate decision: advance only if explicitly assigned next stage and all required criteria verified; otherwise stop
- Project-lead acceptance: Pending / Accepted only on explicit confirmation
Update ../PROGRESS.md and commit/push task-scoped handover records before advancement. -->
