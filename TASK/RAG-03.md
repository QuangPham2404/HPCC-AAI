# TASK — RAG-03: Manual Database Maintenance

## 1. Implementation Instructions

**Task ID:** RAG-03  
**Objective:** Give administrators reliable manual operations for maintaining an existing persistent cluster-specific knowledge database without unnecessary re-embedding.  
**Prerequisites / dependencies:** RAG-02 all task-level criteria verified and implementation/handover committed and pushed. Reuse its bundle/config, ingestion pipeline, persistent database and manifest. No separate project-lead acceptance is required between stages of an explicitly assigned sequence.

### References

- [RAG-DESIGN.md](../planning/design/RAG-DESIGN.md): §5.2–5.4, §8 lifecycle, §9.1–9.2, AC3, AC4, AC9, AC10.
- [RAG-02](RAG-02.md), [RAG-01](RAG-01.md), [implementation plan](../planning/RAG_IMPLEMENTATION_PLAN.md).

### Implementation requirements

**O1/O2 — Manual incremental indexing**
- Extend the RAG-02 manifest/content-hash mechanism. Administrators add, edit or remove files directly in their document folder, edit the single config file directly, then explicitly invoke sync. No uploader, config-editor CLI, file watcher, scheduler, autonomous trigger or automatic maintenance by retrieval.
- Detect new, changed, deleted and unchanged documents. Insert new chunks; replace all old chunks of changed documents; remove all chunks of deleted documents; skip unchanged documents and retain their IDs and embeddings. Keep manifest, effective ingestion configuration and index consistent on success. Handle same filenames in different source directories, and changes that preserve timestamps or filenames, reliably by content hash. Use actual loader/splitter/embedding behavior from RAG-02; do not reimplement a parallel ingestion stack.

**O3 — Configuration compatibility**
- Compare current effective ingestion settings with persisted indexing settings. Changes to embedding identity/incompatible embedding parameters require a full rebuild; never mix embedding spaces. Chunking size/overlap/strategy changes require reindexing affected documents (all affected if shared parameters change). Explicitly reject unsupported settings. Retrieval-only changes such as Top-K must not trigger re-embedding. Document behavior (e.g. require explicit rebuild on incompatible changes), preserving administrator control.

**O4 — Safe maintenance**
- Preserve last valid database/manifest on failed sync or rebuild, including failures after partial processing/writes. Report clear errors; do not claim success or leave mixed generations. Choose a lightweight safe-write/rollback or staging approach and demonstrate it with injected failures.
- Prevent overlapping conflicting maintenance operations on the same instance; isolate separate instances. The server lifecycle is not implemented here, but leave a clear maintenance coordination boundary for RAG-05 to enforce stop-before-maintenance and refuse conflicting serving. Do not introduce a persistent daemon or MCP service. Document recovery and limitations; never silently rebuild corrupted or incompatible state through a read/status operation.

**O5 — Administrator CLI**
- Complete the existing CLI operations from design §9.2: build (initialize), sync (incremental), rebuild (explicit replacement/recovery from current valid inputs), status (report state without mutation or model downloads). Use the same instance-selecting bundle/config interface. Provide clear summaries, errors and exit statuses. Direct file and YAML editing remains the admin's document/configuration management interface.
- Preserve prior build and configuration behavior, reuse existing modules and document examples for the usual add/modify/remove/rebuild/status workflow. Subsequent retrieval should be able to reopen the updated database without running maintenance.

### Execution and scope boundaries

- Follow [AGENTS.md](../AGENTS.md) and **[DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md)**. Use the RAG-01 uv/CPython 3.12 environment. Add only necessary dependencies, documenting the reason and committing `implementation/pyproject.toml` and `implementation/uv.lock` together. Preserve the baseline stack and applicable license notices when adapting AMD code.
- Put reusable implementation and usage instructions under `implementation/`, tests, synthetic fixtures and sanitized evidence under `testing/rag03/`. Do not hardcode cluster names/paths in reusable code. Do not commit actual private cluster documents, credentials, generated indexes, model weights, caches or virtual environments.
- Develop locally in WSL, run the required local checks, commit and push task-scoped implementation/test changes to HPCC-AAI GitHub `main` (unless explicitly directed otherwise), and verify the pushed SHA. Then use **`git archive` from that exact pushed commit**, not a working-tree archive, to selectively synchronize the needed files and verify the remote state stamp before testing. Fix problems locally and repeat the workflow.
- This task authorizes bounded PRACE CPU testing and selective synchronization in a fresh dedicated user-owned test directory under `$HOME` (e.g. `~/haai-rag03-test`), using synthetic fixtures, with disposable outputs confined to authorized storage; check the destination and active jobs before replacing any test tree. Recreate the environment on PRACE from the committed lock. Follow cluster policy: light setup/submission on login pod only; resource-intensive parsing/embedding and database test runs in bounded CPU Slurm jobs, with project account, explicit CPUs/memory/time respecting the approximately 2346 MiB-per-CPU cap, paths resolved from `SLURM_SUBMIT_DIR`. No GPU required. Check actual storage, model-download/CPU compatibility and report failures; no policy bypass.
- **GitHub only. No GitLab edits, commits, pushes, MRs, official deployment, releases, long-running services, or MCP endpoint exposure.** Do not start RAG-05 or unrelated Layer 1 work. No elevated privileges or shared/production paths.
- At this stage's gate, run every required check and record objective evidence. Update this task's Progress Report and `PROGRESS.md`, commit and push handover records, and record tested implementation SHA separately from the documentation commit. If all criteria pass, mark Complete (agent-verified; project-lead acceptance pending unless explicitly given). If and only if the project lead explicitly assigned the ordered sequence including RAG-04, independently proceed to that task after this gate and handover; no additional lead approval is needed to advance within that assigned sequence. If checks fail, fix within scope and rerun; if a required check remains blocked, a material design change or new authorization is needed, or a push fails, record the blocker and stop rather than advancing.

**Out of scope:** public retrieval interface (RAG-04), server/hosting/service lifecycle integration (RAG-05), richer CLI editors, automatic sync, advanced storage backends. Direct storage inspection and query for verification are allowed.

### Acceptance criteria and verification

| ID | Acceptance criterion | Required verification / evidence |
| --- | --- | --- |
| R03-AC1 | Incremental sync correctly detects all change types | Build a synthetic corpus, add/modify/delete files and keep another unchanged; verify old/deleted chunks gone, new text searchable at storage level, distinct source identity, manifest/index exact agreement; compare unchanged IDs/embeddings and instrument/report actual processing so skip is demonstrated. |
| R03-AC2 | No-op and compatibility behavior | Test no-change repeat sync (no embeddings regenerated); a same-name content change; chunking-setting change correctly reindexes affected docs; incompatible embedding setting rejected or explicit full rebuild required, with no mixed embeddings; verify retrieval-only config changes do not re-embed. Use a controlled compatibility fixture for unsupported alternate embedding selectors rather than introducing another model. |
| R03-AC3 | Failure preservation and conflict protection | Inject a deterministic failure after partial update/preparation or writes; verify last valid reopenable index, manifest and results unchanged and actionable error; demonstrate failed rebuild protects existing valid state; retry successfully. Exercise overlapping maintenance protection and isolation of separate instances. |
| R03-AC4 | Admin CLI and manual trigger | Exercise build/sync/rebuild/status end to end; validate exit codes, summaries and read-only status, prove editing files/config alone does not mutate the DB, verify explicit rebuild from current corpus. Document commands, recovery and boundaries. |
| R03-AC5 | Local and remote reproducibility | Run RAG-02 regression suite plus RAG-03 tests locally; repeat representative actual CPU build, add/change/delete/no-op, safe failure and reopen/rebuild checks on PRACE under bounded Slurm, with exact-commit provenance. Rerun environment smoke if dependencies change. |
| R03-AC6 | Ready for retrieval | Verified state is independently reopenable by RAG-04; document manifest/config compatibility and maintenance boundary, commit code and handover/evidence to GitHub. |

These checks support design AC3, AC4, AC9 and AC10 (backend maintenance only; service stop/update/restart and serving conflict remain RAG-05/06). Do not advance on an unresolved failed prerequisite or acceptance criterion.

## 2. Progress Report

### Status

- **Status:** Complete (agent-verified; project-lead acceptance pending)
- **Last updated:** 18 December 2026
- **Gate decision:** all R03-AC1–R03-AC6 verified on WSL and PRACE; the project lead explicitly assigned the ordered sequence RAG-02 → RAG-03 → RAG-04, so this report hands over to RAG-04 without further lead approval.

### Implementation summary and changed files

Extended the `haai-rag` package with manual maintenance (no new dependencies — the RAG-01/RAG-02 environment is unchanged):

- `maintenance.py` (new) —
  - **`sync`**: compares the current corpus with the manifest by SHA-256 content hash (timestamp-independent); inserts new documents, replaces all chunks of modified documents, removes chunks of deleted documents, skips unchanged documents entirely (their chunk IDs and stored embeddings are preserved). Verifies manifest↔index agreement before mutating; on any failure after writes started, rolls back every mutation (partially inserted chunks deleted; previously deleted chunks restored **with their original embeddings**, original IDs) and leaves the old manifest in place, so the last valid state survives intact. Updates the manifest atomically only on success.
  - **`rebuild`**: builds fresh into a staging directory (`chroma_data.rebuild-tmp`) plus staging manifest, swaps them in only after everything succeeded, and discards the staging on failure — a failed rebuild never touches existing state. Also the recovery path for inconsistent state and embedding-model changes. After a successful swap it clears chromadb's per-process client cache (chroma caches clients by path; without this, an in-process consumer would silently keep reading the pre-rebuild database).
  - **`status`**: read-only report (state, counts, consistency, pending changes, compatibility, retrieval settings, lock state); never instantiates the embedding function (verified by test that fails if it does).
  - Compatibility rules: chunking changes → sync reindexes all documents; embedding-model mismatch (persisted vs configured) → explicit rejection requiring rebuild; retrieval-only changes → no re-embedding; unsupported selectors rejected at config validation (RAG-02 behavior).
- `locks.py` (new) — per-bundle exclusive maintenance lock (`.haai-maintenance.lock`, O_CREAT|O_EXCL with holder identity, 1-hour staleness threshold with explicit stale-break behaviour). Lockfile-based rather than flock because maintenance may run on the login pod or in a Slurm job on different hosts with distinct PID namespaces. Exposes `is_locked()`/`read_lock()` as the coordination boundary RAG-05's server must enforce (refuse serving during maintenance). Separate bundles lock independently.
- `ingest.py` — refactored into reusable `prepare_documents`/`write_state` helpers shared by build and rebuild; `build` now also holds the maintenance lock.
- `store.py` — `add_chunks` accepts explicit `embeddings` (rollback restores original vectors without re-embedding); fixed the query include-list constants; batch-range helper.
- `cli.py` — `sync`, `rebuild`, `status` subcommands with human-readable summaries; exit codes 0/1/2 as documented.
- `loaders.py` — docutils call updated to the non-deprecated `writer=` form.
- `implementation/README.md` — maintenance workflow, safety/coordination semantics and compatibility rules documented.

Tests under `testing/rag03/`: `test_rag03.py` (20 unittest cases), `run_tests.sh` (runs RAG-03 + RAG-02 regression), `prace-job.sh`, evidence files. Embedding-call instrumentation patches `ONNXMiniLM_L6_V2.__call__` (the single choke point every default-embedding call flows through) — no embedding function is substituted, so classes, chroma's registry and persisted collection configuration stay exactly as in production.

### Verification per acceptance criterion (evidence: [testing/rag03/evidence/](../testing/rag03/evidence/))

| ID | Result | Evidence |
| --- | --- | --- |
| R03-AC1 | PASS — add/modify/delete/unchanged all detected and applied; deleted/old chunks gone from the store; new text searchable at storage level; same-basename nested document modified with distinct identity; change detection proven timestamp-independent (mtime restored to the old value, hash still detects the edit); manifest and index chunk-ID sets exactly equal after sync; unchanged documents keep byte-identical IDs/embeddings; instrumented embedding calls equal exactly the re-embedded chunk count (skip is demonstrated, not assumed) | `wsl-rag03-suite.txt` (IncrementalSyncTests), PRACE job 3124 |
| R03-AC2 | PASS — no-change repeat sync: zero embedding calls, manifest byte-identical; retrieval-only config change (top_k, threshold): zero embedding calls; chunking change: all documents reindexed, manifest signature updated, new consistent chunk IDs; unsupported embedding selector rejected at validation; controlled compatibility fixture (manifest with a different embedding model): sync refuses, requires rebuild, zero embeddings regenerated, store untouched | wsl suite (NoopAndCompatibilityTests) |
| R03-AC3 | PASS — injected failure after partial writes (first document's chunks inserted, second add fails): rollback restores the exact previous ID set and original embeddings, manifest unchanged, state reopenable and queryable; injected failure after deletes: rollback restores deleted chunks with original embeddings; failed rebuild leaves manifest/storage byte-identical and staging removed; retry after each failure succeeds; fresh lock blocks sync/rebuild with the holder's identity (CLI exit 1) while status still reports; a second bundle syncs/rebuilds normally during the lock (instance isolation); stale lock (>1 h) is broken with a warning; sync on missing state or manifest↔index disagreement refuses with rebuild guidance | wsl suite (FailurePreservationTests) |
| R03-AC4 | PASS — build→status→edit→status→sync→status→rebuild→status lifecycle via CLI with exit codes 0 and correct summaries; status is read-only (manifest bytes and mtime unchanged, chunk set unchanged, and a test fails if status creates the embedding function); uninitialized bundle reports NOT INITIALIZED without creating anything; editing files/config alone never mutates the database; rebuild from the current corpus reflects deletions/additions with manifest↔index equality; state reopenable in a fresh process after sync | wsl suite (CliAndManualTriggerTests) |
| R03-AC5 | PASS — locally: RAG-03 suite 20/20 + RAG-02 regression 25/25 + RAG-01 smoke (118 packages compatible). PRACE: **job 3124 from exact pushed commit 63a4737 (state stamp verified): 20/20 + 25/25 OK in 6m54s, MaxRSS 557 MB, COMPLETED 0:0**, reusing the login-pod-pre-warmed model cache | `prace-rag03-summary.txt`, `prace-rag03-job-3124.txt` |
| R03-AC6 | PASS — the verified state is independently reopenable (fresh-process test); manifest/config compatibility documented; maintenance boundary for RAG-05 documented in `implementation/README.md` and `locks.py`; code and handover committed/pushed | this report + README |

Failures encountered and resolved during development: (1) chromadb 1.5.5's `Collection._embed` ignores passed `DefaultEmbeddingFunction` instances in favour of the persisted collection-configuration EF, which initially made embedding-call instrumentation invisible — solved by instrumenting `ONNXMiniLM_L6_V2.__call__` directly (no substitution; production behaviour unchanged). (2) chromadb caches client systems per process keyed by path, so after rebuild's directory swap an in-process reopen could serve stale pre-rebuild data — rebuild now clears the shared client cache after a successful swap, and long-running consumers follow the design's stop→maintain→restart lifecycle. (3) Several test-side expectation bugs (chunk-count arithmetic, CLI label padding) fixed. None of these changed the approved architecture.

### GitHub branch, tested SHAs and PRACE state

- Branch: `main`. Tested implementation commit: **63a4737** (`63a4737b342d4790ea8102d2e40c396244908612`), pushed and verified against `git ls-remote` before synchronization.
- Sync: `git archive` from that exact commit → full replacement of the fresh dedicated `~/haai-rag03-test` tree; remote state stamp verified equal to the pushed SHA before testing (quoted in job 3124 output).
- Slurm job: 3124 (debug partition, 2 CPUs, 4 GiB, 25-minute limit) — COMPLETED 0:0.

### New dependencies and reasons

None. The RAG-01/RAG-02 lockfile is unchanged for this task (verified by the passing RAG-01 smoke).

### Remaining work, limitations and blockers

- None within RAG-03 scope. Not established by this task: retrieval interface (RAG-04), MCP exposure and the server-side enforcement of stop-before-maintenance (RAG-05 — the boundary is provided by `locks.is_locked`), production-grade concurrency (single-writer maintenance is the PoC model).
- Maintenance-lock staleness is time-based (1 hour) because PID namespaces differ between the login pod and job nodes; a maintenance job legitimately running longer than an hour on the `cpu` partition could have its lock broken by a concurrent operation — documented in `locks.py` (not exercised by the current bounded debug-partition tests).
- onnxruntime prints cosmetic `pthread_setaffinity_np` warnings under the 2-CPU Slurm cgroup on PRACE; embedding operations complete correctly.
- GPU nodes remain drained (not needed).

### Handover

RAG-04 reuses: `store.VectorStore.query` (semantic search with the same default MiniLM space), `config.Config.retrieval_settings()` (admin-controlled strategy/top_k/threshold, already validated by RAG-02), and the persisted state layout. The retrieval interface must not mutate or auto-initialize state (`status` demonstrates the read-only pattern) and should map `InvalidQueryError`/`StateError`/`RetrievalError` to the future MCP error contract.

**Project-lead acceptance:** Pending (agent verification complete).

### Follow-up (project-lead review, 18 December 2026): failure-protection corrections

The review identified three maintenance-safety defects; all were confirmed in the code, corrected and covered with deterministic failure-injection tests (commit 96dafc4).

**1. Incremental synchronization failure protection.** (a) A batched insertion that failed after early batches were written leaked those chunks past the rollback, because chunk IDs were recorded only after `add_chunks` returned — `sync` now records every intended chunk ID *before* inserting (deleting never-inserted IDs is a backend no-op). (b) The final manifest write sat outside the rollback protection, so a manifest failure after successful database mutations left the index mutated under the old manifest — the manifest write is now inside the protected block (any exception from it occurs while the old manifest is still in place, so the rollback restores full consistency).

**2. Rebuild failure protection.** The old swap could lose the last valid database: if `os.replace` of the manifest failed after the new storage was moved into place, the restore branch was skipped and the unconditional cleanup deleted the `chroma_data.rebuild-old` backup (leaving a new database under the old manifest); the start-of-run pre-clean also blindly deleted any leftover backup. The replacement sequence is now journal-based: previous database aside → staging moved in → **verification** (fresh cache-cleared open, chunk count and staged-manifest check) → atomic manifest commit; only after a successful commit is the backup discarded. Any failure at the swap/verify/commit boundaries restores the previous database and manifest (an incomplete recovery preserves the backup with precise instructions instead of discarding it). Leftovers from an interrupted rebuild are reconciled at the next start: a still-present staged manifest proves the commit never happened, so the previous database is restored and the unverified build set aside; an absent staged manifest with a leftover backup proves the commit happened, so the stale backup is discarded. Recovery notes are reported (`RebuildReport.recovery_notes`).

**3. Storage-path safety** (correction recorded in the [RAG-02 follow-up](RAG-02.md)): configuration-load-time path validation plus guarded instance-owned-path removal, so rebuild/cleanup can never replace or remove documents, unrelated bundle files or another instance's database.

**Verification:** 10 new deterministic tests in `test_rag03.py` (`SyncFailureInjectionTests`, `RebuildFailureInjectionTests`): mid-batch insertion failure (first batch really written, then raise) and manifest-write failure after database writes — both verified to leave IDs, embeddings, documents and manifest byte-identical, with successful retry; swap-rename, manifest-commit and verification failures at the replacement boundaries — previous database/manifest restored intact, no stale backups or derived leftovers; interrupted-before-commit and interrupted-after-commit leftover reconciliation; a leftover backup never deleted when the new staging build fails; unrelated bundle content preserved through rebuild; and a dangerous storage configuration rejected before any destruction. Suites: 30/30 RAG-03 + 36/36 RAG-02 + 21/21 RAG-04 locally and on PRACE (job 3126, exact commit 96dafc4, state stamp verified; MaxRSS 842 MB). Evidence: [wsl-followup-suite.txt](../testing/rag03/evidence/wsl-followup-suite.txt), [prace-followup-summary.txt](../testing/rag03/evidence/prace-followup-summary.txt), [prace-followup-job-3126.txt](../testing/rag03/evidence/prace-followup-job-3126.txt).

### Final follow-up (project-lead review, 18 December 2026): generated-state ownership validation

Containment alone cannot tell an owned database from an unrelated directory configured by accident (the review's `./admin_notes` example) or from another instance's database. Correction at commit **175a52a** (module `ownership.py`; design note: RAG-DESIGN.md leaves manifest/ID strategy as an implementation detail, and this adds no architecture — a marker plus explicit adoption):

- **Identity and marker:** a random instance id is generated at first initialization and stored in an ownership marker inside the storage directory and in `manifest.instance_id`. The marker moves with the directory through every rebuild swap, backup and recovery rename, so ownership stays consistent across build, sync, rebuild and failure recovery (verified: the id survives failed rebuilds and retries).
- **Gates:** `sync` and `rebuild` verify marker/manifest agreement for the existing storage **and** for every staging/backup/failed directory before any destructive step; nonexistent and empty directories are handled normally. Unrecognized directories (no marker, unreadable marker, foreign marker) are refused with actionable guidance and never overwritten or deleted. Checks run **before** any ChromaDB open — opening a non-database directory would create `chroma.sqlite3` inside it, so rejected operations leave every existing file unchanged and add none.
- **Adoption:** `haai-rag adopt --bundle DIR` is the documented, explicit procedure for databases created before ownership tracking: it requires a readable manifest, a real database (`chroma.sqlite3` present), no foreign marker and an **exact chunk-ID match** between storage and manifest before stamping marker + manifest id. Inconsistent storage, unrelated directories and other instances' databases are refused; adopting already-owned state is an idempotent no-op. `status` reports ownership read-only (`verified`/`legacy`/`missing_marker`/`foreign`/`invalid_marker`/`not_a_database`) to support the verify-then-adopt workflow.

**Verification:** 7 new deterministic tests in `test_rag03.py` (`OwnershipValidationTests`) plus updated interrupted-rebuild simulations (real interrupted builds carry markers, so the simulated unverified builds now do too): normal lifecycle (marker/manifest id match; **same instance id preserved across rebuild**); unrelated non-empty directory as storage — sync/rebuild/adopt/build all refuse and the directory's content fingerprint is byte-identical afterwards (and the original database/manifest untouched); another instance's database copied in — refused by sync/rebuild/adopt, content untouched, the owning instance still maintained normally; unrecognized staging/`.rebuild-old`/`.rebuild-failed` directories — rebuild refuses, content untouched; legacy adoption end-to-end — sync/rebuild refuse with adopt guidance until `adopt` succeeds, storage content byte-identical (IDs/embeddings) through adoption, then sync/rebuild work and report `verified`; adopt refusals (no manifest, inconsistent legacy storage, idempotent re-adopt); and ownership preserved through an injected manifest-commit failure and recovery (marker and manifest id intact before and after retry). Suites: 37/37 RAG-03 + 38/38 RAG-02 + 21/21 RAG-04 locally and on PRACE (**job 3127, exact commit 175a52a, state stamp verified, all 96 OK, MaxRSS 900 MB**). Evidence: [wsl-ownership-suite.txt](../testing/rag03/evidence/wsl-ownership-suite.txt), [prace-ownership-summary.txt](../testing/rag03/evidence/prace-ownership-summary.txt), [prace-ownership-job-3127.txt](../testing/rag03/evidence/prace-ownership-job-3127.txt).
