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

### Status

- **Status:** Complete (agent-verified; project-lead acceptance pending)
- **Last updated:** 18 December 2026
- **Gate decision:** all R04-AC1–R04-AC6 verified on WSL and PRACE. RAG-04 is the last task of the explicitly assigned sequence RAG-02 → RAG-03 → RAG-04; the agent stops here for lead review. RAG-05 requires a separate assignment.

### Implementation summary and changed files

- `retrieve.py` (new) — the read-only semantic retrieval pipeline:
  - `Retriever(bundle_dir)` binds one instance from its administrator configuration (constructor = admin context); `search(query)` is the public query-only callable — signature inspection is part of the test suite, and Top-K/threshold/strategy/instance selection come exclusively from the instance config (no runtime overrides).
  - Query embedding goes through ChromaDB's query API with the same default MiniLM space used at ingestion; results are the original stored chunks with `text`, `source`, `chunk_id`, `distance` and `page` (loader-provided location, `null` when unavailable, never fabricated).
  - Documented distance semantics: ChromaDB's default `l2` space (squared L2; smaller = more similar; not a calibrated probability). Optional `retrieval.distance_threshold` is disabled by default and keeps only chunks with `distance <= threshold`.
  - Explicit handling: empty/whitespace/invalid queries (`InvalidQueryError`), empty index (empty results, not an error), fewer chunks than K, missing manifest/storage (`StateError`; search never auto-initializes, ingests or rebuilds — asserted by tests that verify no state is created), embedding-incompatible state (`StateError` directing to rebuild).
  - Stable result/error contract documented in the module docstring and README for the future `retrieve_docs(query)` MCP wrapper.
- `cli.py` — `haai-rag search --bundle DIR [--json] QUERY` as the minimal repeatable local invocation/test harness; exit codes extended (invalid query → 2).
- `implementation/README.md` — retrieval interface, structured result contract, distance semantics and the RAG-05 integration note (`Retriever(bundle).search(query)`).
- No new dependencies (RAG-01/02 lockfile unchanged; RAG-01 smoke rerun passes).

Tests under `testing/rag04/`: `test_rag04.py` (21 unittest cases), `run_tests.sh` (RAG-04 + RAG-03 + RAG-02 suites), `prace-job.sh`, fixtures `bundle_gpu` (GPU scheduling/queues/monitoring topic; folder-only defaults, top_k 5) and `bundle_storage` (storage/transfer/backup topic; config.yaml with top_k 3) whose PDFs are generated by the committed `testing/rag02/fixtures/gen_fixtures.py`.

### Verification per acceptance criterion (evidence: [testing/rag04/evidence/](../testing/rag04/evidence/))

| ID | Result | Evidence |
| --- | --- | --- |
| R04-AC1 | PASS — documented 6-query paraphrased test set (never exact-string lookups) against two topic-distinct synthetic bundles; every expected source document appears in the returned top-k; returned text verified byte-identical to the stored chunk of the returned chunk ID; manifest confirms the `default_minilm` embedding identity; real CPU embedding through the same model as ingestion | `wsl-rag04-suite.txt` (SemanticRelevanceTests), PRACE job 3125 |
| R04-AC2 | PASS — default top_k 5 and override 3 both applied; fewer-chunks-than-K returns exactly the available count; empty index returns empty results; invalid retrieval settings (top_k 0, negative threshold) rejected; query-side overrides impossible (signature test) ; empty/whitespace/None/int queries rejected; missing state explicit and never auto-initialized (no manifest/chroma_data created by failed searches); embedding-incompatible state explicit; searches (in-process and CLI) leave chunk IDs, embeddings and manifest byte-identical | wsl suite (ConfigurationAndBoundaryTests) |
| R04-AC3 | PASS — stable documented schema (query/results; text/source/chunk_id/distance/page); text identical to stored chunks; PDF page preserved (0-based) and `null` for formats without location data; distance metric documented (squared L2); `--json` CLI output matches the contract exactly | wsl suite (StructuredResultTests) |
| R04-AC4 | PASS — two bundles built with unchanged core code and different admin configurations (top_k 5 vs 3); queries across both instances never return foreign chunks; syncing an addition into one instance is immediately retrievable there while the other instance's database and manifest stay byte-identical; deleted documents disappear from retrieval; fresh-process reopen via CLI `search --json` works | wsl suite (IndependentInstanceTests) |
| R04-AC5 | PASS — locally: RAG-04 21/21 + RAG-03 20/20 + RAG-02 25/25 + RAG-01 smoke. PRACE: **job 3125 from exact pushed commit baeb753 (state stamp verified): 21/21 + 20/20 + 25/25 OK in 9m42s, MaxRSS 627 MB, COMPLETED 0:0** — the suite covers build → search → sync → search, rebuild/status, independent instances and fresh-process reopen with real embeddings on the PRACE filesystem | `prace-rag04-summary.txt`, `prace-rag04-job-3125.txt` |
| R04-AC6 | PASS — README documents setup, bundle/config, all CLI operations, the callable retrieval interface with example, the structured result/error contract and testing; implementation + evidence + handover committed/pushed; stopping for lead review before RAG-05 | this report + README |

Failures encountered and resolved during development: one test-side signature-expectation bug (bound-method signature excludes `self`); a drafting artifact in the threshold test. No production-code changes were needed after the initial implementation.

### GitHub branch, tested SHAs and PRACE state

- Branch: `main`. Tested implementation commit: **baeb753** (`baeb753ce5d367e8a785653b3d14bf127d92a84f`), pushed and verified against `git ls-remote` before synchronization.
- Sync: `git archive` from that exact commit → full replacement of the fresh dedicated `~/haai-rag04-test` tree; remote state stamp verified equal to the pushed SHA before testing (quoted in job 3125 output).
- Slurm job: 3125 (debug partition, 2 CPUs, 4 GiB, 30-minute limit) — COMPLETED 0:0.

### New dependencies and reasons

None.

### Remaining work, limitations and blockers

- None within RAG-04 scope. Not established by this task (by design): MCP server/transport, remote hosting, OpenCode client integration, authentication, coordinated service stop/start and the end-to-end remote demonstration (RAG-05/RAG-06).
- Retrieval quality is the unoptimized baseline: functional relevance is demonstrated on a small synthetic corpus; no accuracy benchmarking, hybrid search or reranking (deferred per design).
- The relevance test set is deliberately small (6 paraphrased queries over two bundles); MiniLM distances are not calibrated scores.
- GPU nodes remain drained (not needed); model cache on PRACE reused from the RAG-02 login-pod pre-warm.

### Handover for RAG-05 (MCP exposure)

- Initialize an instance with `Retriever(bundle_dir)`; expose `retriever.search(query)` as `retrieve_docs(query)`. The result/error contract is documented in `retrieve.py` and `implementation/README.md`; map `InvalidQueryError` → tool input error, `StateError` → service-state error.
- Enforce the maintenance boundary with `haai_rag.locks.is_locked(bundle_dir)` (refuse serving during maintenance) and the design's stop → maintain → restart lifecycle.
- Known PRACE constraint for the hosting decision: compute nodes have no outbound model-CDN access (pre-warmed cache lives in `$HOME`), and persistent user-service policy on the login pod remains unresolved (DEVELOPMENT-WORKFLOW §9).

**Project-lead acceptance:** Pending (agent verification complete).

### Follow-up (project-lead review, 18 December 2026): regression verification

The retrieval pipeline itself was unchanged by the review follow-up (corrections were confined to RAG-03 maintenance safety and RAG-02 configuration validation; the public `Retriever`/`search` interface is untouched). The full RAG-04 suite was rerun as regression against corrected commit 96dafc4: 21/21 locally and on PRACE (job 3126, state stamp verified), alongside the corrected RAG-03 (30/30) and RAG-02 (36/36) suites. Evidence: [testing/rag03/evidence/prace-followup-summary.txt](../testing/rag03/evidence/prace-followup-summary.txt).

### Final follow-up (ownership validation, 18 December 2026): regression verification

The public retrieval interface is again untouched (ownership gates apply only to maintenance operations; search remains read-only and works on any readable database, including legacy state — useful for verifying before adoption). Full RAG-04 suite rerun as regression against commit 175a52a: 21/21 locally and on PRACE (job 3127, state stamp verified), alongside RAG-03 (37/37) and RAG-02 (38/38). Evidence: [testing/rag03/evidence/prace-ownership-summary.txt](../testing/rag03/evidence/prace-ownership-summary.txt).
