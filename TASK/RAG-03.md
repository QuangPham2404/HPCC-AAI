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
