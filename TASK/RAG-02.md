# TASK — RAG-02: Initial Ingestion and Storage

## 1. Implementation Instructions

**Task ID:** RAG-02  
**Objective:** Turn a folder of cluster-specific documents into an independently usable persistent knowledge database with its initial indexing manifest, using the approved AMD-derived baseline.  
**Prerequisites / dependencies:** RAG-01 agent-verified complete (including review follow-up); reproducible uv/Python 3.12 environment; approved RAG design. Project-lead assignment of this task authorizes proceeding from the verified environment.

### References

- [RAG-DESIGN.md](../planning/design/RAG-DESIGN.md): §§2–5, §9.1–9.2, AC1, AC2, AC4 and AC10.
- [RAG-01](RAG-01.md), [RAG implementation plan](../planning/RAG_IMPLEMENTATION_PLAN.md), [implementation setup](../implementation/README.md).
- [AMD-RAG.md](../planning/investigation/AMD-RAG.md), [AMD build_db.py](https://github.com/silogen/hpc-assistant/blob/main/setup/build_db.py) — reference for ingestion; adapt rather than duplicate unnecessary infrastructure.

### Implementation requirements

**O1 — Document input and instance independence**
- Administrators place ordinary document files in an instance's document folder. No special upload interface, manual conversion, external preprocessing or shared mandatory general-HPC corpus. Process TXT, Markdown, RST, PDF and DOCX in one build using suitable existing LangChain loaders.
- Support independent bundles and independently addressed databases/manifests with the same reusable code. Keep generated state separate from the documents and source; ensure generated files cannot accidentally enter the corpus. Document the chosen bundle layout and file-discovery behavior. Unsupported or unreadable files must be handled explicitly, not silently represented as indexed.

**O2 — Unified configuration**
- One optional admin-owned configuration file per instance, e.g. config.yaml, with sections for documents, storage, ingestion and retrieval. No separate mandatory config files per pipeline. A folder-only bundle uses infrastructure defaults; missing parameters inherit defaults. Resolve relative paths consistently relative to the bundle/config rather than arbitrary working directories.
- Set approved defaults: supported formats TXT/MD/RST/PDF/DOCX; recursive character splitter, 1000 characters, overlap 200, batch size 200; Chroma persistent storage and default MiniLM; semantic retrieval, initial Top-K 5 and distance threshold disabled (if offered). Validate supported selections, paths, types, positive sizes/batch/Top-K, overlap less than size and any supported threshold; reject unsupported implementations clearly rather than silently falling back. Retrieval settings are provisioned for RAG-04; no application retrieval pipeline yet. Exact schema is an implementation choice within design §9.1.
- Design for later compatible configuration changes and separate ingestion/retrieval settings; do not implement a generic plugin framework. Document admin editing of the file and defaults.

**O3/O4 — Loading, chunking and embedding**
- Adapt AMD's reference approach using LangChain loaders and RecursiveCharacterTextSplitter, Chroma's default MiniLM embedding function, and bounded batches. Install only parsers or other dependencies needed to support the approved file types. Test actual extracted text from each format, not just imports or extension matching.
- Generate real embeddings on CPU, using original parsed text chunks. Preserve source path/name, chunk ID and page/location metadata where the loader provides them; never invent unavailable page values. Meaningful content and actual model availability must be demonstrated; no fake or substituted embedding backend in the integration tests.

**O5/O6 — Persistent storage, initial manifest and build**
- Use ChromaDB PersistentClient (approved baseline); store original text, embeddings, stable unique IDs and metadata. Verify reopening the store in a new process without rerunning ingestion. Investigate actual PRACE shared-filesystem suitability, including write/reopen and model cache/download behavior; do not claim production scalability from a smoke test.
- During initial build, write a persistent manifest with document identity (instance-relative path), content hashes, associated chunk IDs and effective indexing configuration sufficient for RAG-03's change detection and compatibility checks. Ensure correct document-to-chunk association and database/manifest consistency. Define behavior if build is called on existing or invalid state: never silently overwrite valid data or report a partial failed build as successful.
- Deliver an administrator-callable build operation via the CLI (design command names illustrative), with clear errors, usage instructions and a small reproducible synthetic mixed-format sample bundle. Let the code/module layout emerge during implementation; make configuration, loading/splitting, storage and manifest responsibilities reusable for subsequent stages.

### Execution and scope boundaries

- Follow [AGENTS.md](../AGENTS.md) and **[DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md)**. Use the RAG-01 uv/CPython 3.12 environment. Add only necessary dependencies, documenting the reason and committing `implementation/pyproject.toml` and `implementation/uv.lock` together. Preserve the baseline stack and applicable license notices when adapting AMD code.
- Put reusable implementation and usage instructions under `implementation/`, tests, synthetic fixtures and sanitized evidence under `testing/rag02/`. Do not hardcode cluster names/paths in reusable code. Do not commit actual private cluster documents, credentials, generated indexes, model weights, caches or virtual environments.
- Develop locally in WSL, run the required local checks, commit and push task-scoped implementation/test changes to HPCC-AAI GitHub `main` (unless explicitly directed otherwise), and verify the pushed SHA. Then use **`git archive` from that exact pushed commit**, not a working-tree archive, to selectively synchronize the needed files and verify the remote state stamp before testing. Fix problems locally and repeat the workflow.
- This task authorizes bounded PRACE CPU testing and selective synchronization in a fresh dedicated user-owned test directory under `$HOME` (e.g. `~/haai-rag02-test`), using synthetic fixtures, with disposable outputs confined to authorized storage; check the destination and active jobs before replacing any test tree. Recreate the environment on PRACE from the committed lock. Follow cluster policy: light setup/submission on login pod only; resource-intensive parsing/embedding and database test runs in bounded CPU Slurm jobs, with project account, explicit CPUs/memory/time respecting the approximately 2346 MiB-per-CPU cap, paths resolved from `SLURM_SUBMIT_DIR`. No GPU required. Check actual storage, model-download/CPU compatibility and report failures; no policy bypass.
- **GitHub only. No GitLab edits, commits, pushes, MRs, official deployment, releases, long-running services, or MCP endpoint exposure.** Do not start RAG-05 or unrelated Layer 1 work. No elevated privileges or shared/production paths.
- At this stage's gate, run every required check and record objective evidence. Update this task's Progress Report and `PROGRESS.md`, commit and push handover records, and record tested implementation SHA separately from the documentation commit. If all criteria pass, mark Complete (agent-verified; project-lead acceptance pending unless explicitly given). If and only if the project lead explicitly assigned the ordered sequence including RAG-03, independently proceed to that task after this gate and handover; no additional lead approval is needed to advance within that assigned sequence. If checks fail, fix within scope and rerun; if a required check remains blocked, a material design change or new authorization is needed, or a push fails, record the blocker and stop rather than advancing.

**Out of scope:** incremental sync/full rebuild/status implementation (RAG-03), application retrieval pipeline (RAG-04), MCP/hosting (RAG-05), automatic updates, benchmark optimization. Direct Chroma inspection/query for verification is allowed.

### Acceptance criteria and verification

| ID | Acceptance criterion | Required verification / evidence |
| --- | --- | --- |
| R02-AC1 | Simple mixed-format input and isolated bundles | Build a synthetic corpus with known TXT, MD, RST, PDF and DOCX content; verify meaningful chunks from each, correct source metadata/page where available, explicit error/skip behavior; build two independently addressed small bundles without code changes and verify distinct state. |
| R02-AC2 | One optional config and correct defaults | Build from folder-only defaults; demonstrate overriding supported chunk size/overlap/batch/path settings in one file; validate retrieval settings without implementing retrieval. Test invalid types/ranges/unsupported selectors and path resolution from another working directory; invalid config fails before writing indexing state. |
| R02-AC3 | True baseline ingestion and persistent storage | Run actual CPU embedding using Chroma's default MiniLM, inspect chunk text, IDs, metadata and nonempty embeddings, verify chunking/batching behavior and direct Chroma query for known content; reopen in a fresh process without re-ingestion. Record model/embedding compatibility and actual filesystem used. |
| R02-AC4 | Initial manifest consistent with database | Verify content hashes, source-to-chunk IDs, effective indexing config and equality of manifest/index chunk ID sets, uniqueness and persistence. Test repeated build on existing data, invalid input/failing build and non-misleading failure behavior. |
| R02-AC5 | Reproducible workflow and real PRACE compatibility | Run full local suite plus a bounded PRACE CPU integration test covering mixed-format build, actual embedding, manifest consistency and fresh process reopen on the intended filesystem. Record setup/model-download/cache/storage observations, job results and exact-commit provenance. Rerun RAG-01 environment smoke after dependency changes. |
| R02-AC6 | Usable handover | Document folder layout, config options/defaults, build invocation, dependency additions and how RAG-03 can access the persisted document state. GitHub checkpoint and progress records complete. |

These task-level criteria support design AC1, AC2, AC4, AC8 and AC10; full retrieval, service deployment and all design-level criteria are not established by this stage alone. Required PRACE test failures must be resolved or recorded as blockers before automatic advancement.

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
