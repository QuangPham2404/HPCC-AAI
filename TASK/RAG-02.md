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

### Status

- **Status:** Complete (agent-verified; project-lead acceptance pending)
- **Last updated:** 18 December 2026
- **Gate decision:** all R02-AC1–R02-AC6 verified on WSL and PRACE; the project lead explicitly assigned the ordered sequence RAG-02 → RAG-03 → RAG-04, so this report hands over to RAG-03 without further lead approval.

### Implementation summary and changed files

Delivered the `haai-rag` package (new `implementation/src/haai_rag/`, installable via the existing `setup-env.sh`; console script `haai-rag`):

- `config.py` — one optional `config.yaml` per bundle with infrastructure defaults, strict validation (types, positive sizes, overlap < size, supported selectors, unknown-key rejection), paths resolved against the bundle directory. Design §9.1 schema: `documents`/`storage`/`ingestion`/`retrieval` (+ optional `name`).
- `loaders.py` — per-format registry: `TextLoader` (txt), `PyPDFLoader` (pdf, page metadata), `Docx2txtLoader` (docx) from LangChain; `MarkdownTextLoader`/`RSTTextLoader` (HAAI `BaseLoader` subclasses) render via the canonical `markdown`/`docutils` parsers then extract plain text through a stdlib HTML stripper. Rationale: the only existing LangChain MD/RST loaders require `unstructured`, whose current base install pulls ~570 MB of transitive dependencies (spaCy, numba, llvmlite, pypandoc-binary) — disproportionate for the PoC; the design leaves the parser class choice open and requires light, explicit parsing behaviour, which this satisfies. All loader failures raise `DocumentLoadError` with the file path (no silent skips of supported files).
- `chunking.py`, `store.py` — recursive character splitting (1000/200 default) and persistent ChromaDB with the default MiniLM embedding function; batched inserts. These adapt AMD `build_db.py` (MIT); SPDX attribution headers included. `store.get_embedding_function()` is the single embedding-function creation point.
- `manifest.py` — JSON manifest at the bundle root: per-document SHA-256 content hash, chunk IDs, counts, effective indexing signature (chunking + embedding + storage + formats/batch + tool versions) for RAG-03 compatibility checks; atomic writes (`tmp` + `os.replace`).
- `ingest.py` — recursive discovery (generated state excluded, hidden/office-lock files ignored, unsupported extensions reported not indexed), load-everything-before-write build flow, per-chunk IDs `{relpath}::{index:05d}` (same basename in different directories stays distinct), cleanup of partial state on failure, refusal to touch existing state.
- `cli.py` — `haai-rag build --bundle DIR` with human-readable report; exit codes 0/1/2 (success/operational/validation).
- `errors.py` — typed error hierarchy shared with RAG-03/04.

Tests/fixtures under `testing/rag02/`: `test_rag02.py` (25 unittest cases), `run_tests.sh`, `prace-job.sh`, `fixtures/` (bundle_alpha mixed-format incl. unsupported file + same-basename nested doc; bundle_beta folder-only; bundle_config override bundle; deterministic stdlib-only binary generator `gen_fixtures.py` + committed PDF/DOCX artifacts + corrupt-PDF fixture). RAG-04's two topic bundles' binary fixtures are also produced by this generator (committed early).

Other changes: `implementation/pyproject.toml` (renamed project `haai-rag-environment` → `haai-rag`, src layout, console script; new deps), `implementation/README.md` (bundle layout, config reference, CLI usage), root `.gitignore` (`__pycache__/`).

### Verification per acceptance criterion (evidence: [testing/rag02/evidence/](../testing/rag02/evidence/))

| ID | Result | Evidence |
| --- | --- | --- |
| R02-AC1 | PASS — all five formats indexed with verified parsed content (known needles per format), PDF page metadata correct and never fabricated for non-PDF, unsupported `.dat` reported and not indexed, two independent bundles (alpha/beta) build with no code changes and zero shared state/chunk IDs | `wsl-rag02-suite.txt` (MixedFormatBuildTests), `prace-rag02-summary.txt` job 3123 |
| R02-AC2 | PASS — folder-only defaults verified; overrides (docs dir, storage dir, chunk 300/30, batch 2, top_k 3) applied incl. chunk-size ceiling on stored text and manifest signature; 27 invalid-config cases (types, ranges, selectors, unknown keys, malformed YAML) all rejected with exit 2 and **no state written**; relative paths resolve against the bundle from a foreign working directory | wsl suite (ConfigurationTests incl. CLI subprocess runs from another cwd) |
| R02-AC3 | PASS — real 384-dim MiniLM embeddings stored (all chunks, dim verified), metadata complete, direct Chroma query returns the correct source; configured chunk size respected; batched-insert unit test; fresh-process reopen reproduces count and retrieves known content without re-ingestion; RAG-01 smoke rerun passed after dependency changes (118 packages, `uv pip check` clean) | wsl suite (RealIngestionTests); `wsl-rag02-suite.txt` smoke section |
| R02-AC4 | PASS — recomputed SHA-256 equals manifest hashes; manifest ↔ index chunk-ID sets exactly equal and unique; effective indexing config recorded; repeated build refuses with state byte-identical; corrupt-PDF build fails naming the file with **no manifest and no chroma_data left**; injected mid-write storage failure cleans up; missing docs dir gives a clear error | wsl suite (ManifestConsistencyTests, CliTests) |
| R02-AC5 | PASS — full local suite (25 tests, 38 s) plus PRACE integration from the exact pushed commit: fresh `~/haai-rag02-test` tree, env recreated from the committed lock (3.2 s), login-pod smoke OK, **job 3123 on the compute node: 25/25 tests OK in 127 s, MaxRSS 460 MB, COMPLETED 0:0** on the NFS home filesystem (write/reopen verified inside the suite) | `prace-rag02-summary.txt`, `prace-rag02-job-3123.txt` |
| R02-AC6 | PASS — `implementation/README.md` documents bundle layout, all config options/defaults, build invocation, dependency additions and the state RAG-03 consumes (manifest schema, storage layout); GitHub checkpoint and this handover complete | this report + PROGRESS.md |

Failures encountered and resolved: (1) chromadb 1.5.5's built-in MiniLM function is incompatible with `tokenizers>=1` (`enable_truncation` removed) → pinned `tokenizers<1` (0.23.3) with a documented reason in `pyproject.toml`. (2) First PDF fixture generator had object-numbering bugs → rewritten with asserted numbering. (3) A `__pycache__` artifact was accidentally committed and removed before push.

### PRACE observations (recorded for later tasks)

- **Compute nodes have no outbound HTTPS to the chroma model CDN** (job 3121: `httpx.ConnectTimeout` downloading `onnx.tar.gz` from `hpc-lab-lenovo`). The MiniLM cache (~80 MB) must be pre-warmed once on the login pod; `$HOME` is NFS-shared, after which jobs embed fully offline (job 3122: 6 s, 384-dim). Any future task that wipes `~/.cache/chroma` must repeat the login-pod warm-up.
- ChromaDB persistent writes/reads on the NFS home work correctly under the bounded-job pattern (single writer, no concurrency) — verified by the full suite on the compute node.
- The login-pod model warm-up (~31 s incl. download) and smoke checks stayed within the "light interactive work" policy; all embedding/build work ran in Slurm jobs (debug partition, 2 CPUs, 4 GiB, ≤20 min).

### GitHub branch, tested SHAs and PRACE state

- Branch: `main`. Tested implementation commit: **37aa169** (`37aa16909491f1d4fa4537dfdd8ad477126941d0`), pushed and verified against `git ls-remote` before synchronization.
- Sync: `git archive` from that exact commit → full replacement of `~/haai-rag02-test`; remote state stamp verified equal to the pushed SHA before testing (quoted in job 3123 output).
- Slurm jobs: 3121 (model-download probe, failure evidence), 3122 (warm-cache embed probe, COMPLETED 0:0), 3123 (full suite, COMPLETED 0:0).

### New dependencies and reasons

`pypdf` (PDF via PyPDFLoader), `docx2txt` (DOCX via Docx2txtLoader), `markdown` + `docutils` (MD/RST parsing in the HAAI loaders), `pyyaml` (config.yaml; previously only a transitive dep), `tokenizers<1` (keeps chromadb 1.5.5's default embedding function API-compatible). All committed together in `pyproject.toml` + `uv.lock`.

### Remaining work, limitations and blockers

- None within RAG-02 scope. Not established by this task (by design): incremental sync/rebuild/status (RAG-03), the retrieval interface (RAG-04), MCP exposure (RAG-05), production scalability or retrieval-quality benchmarking.
- MiniLM semantic quality is baseline; only functional relevance was required and tested so far.
- GPU nodes remain drained (not needed for this task).

### Handover

RAG-03 reuses: `ingest.discover_documents` / `load_document_chunks` (same loaders/splitter/embedding), `manifest.py` (hashes, chunk IDs, `compatibility_relevant()` for compatibility checks), `store.VectorStore` (add/delete/fetch for incremental updates), `config.py` (validation), and the `bundle/manifest.json` + `bundle/<storage>/` state layout documented in `implementation/README.md`.

**Project-lead acceptance:** Pending (agent verification complete).

### Follow-up (project-lead review, 18 December 2026): storage-path safety

The review asked for validation that database storage can never overlap the document directory or bundle root, that resolved paths (including symlinks) cannot target unrelated directories or another instance's database, and that invalid configurations fail before any destructive operation.

**Correction (commit 96dafc4):** `config.load_config` now validates the resolved state paths at configuration load time — `documents.directory` and `storage.directory` must resolve inside the bundle (rejecting absolute paths, `..` escapes and symlink escapes); `storage.directory` must not be the bundle root, must not collide with `manifest.json`, and must not overlap the documents directory in either direction (equal, containing or contained). As defense in depth, `ingest.remove_generated_path` verifies every path removed by build/rebuild cleanup is instance-owned generated state inside the bundle.

**Verification:** 11 new regression tests in `test_rag02.py` (`StoragePathSafetyTests`): bundle-root/equal/containing/contained storage, manifest collision, documents outside the bundle, absolute storage and `..` escape, storage and documents symlink escapes against a decoy directory holding another "instance's" files (decoy verified untouched after every rejection), and a legitimate inside-bundle symlinked storage still building successfully. All rejections happen at config load with CLI exit 2 and no state written. Suites: 36/36 local and PRACE job 3126 (exact commit 96dafc4, state stamp verified). Evidence: [testing/rag03/evidence/wsl-followup-suite.txt](../testing/rag03/evidence/wsl-followup-suite.txt), [prace-followup-summary.txt](../testing/rag03/evidence/prace-followup-summary.txt).

### Final follow-up (project-lead review, 18 December 2026): generated-state ownership

Path containment does not establish ownership: a storage directory accidentally reconfigured to an unrelated non-empty directory could still be replaced by maintenance. Correction at commit **175a52a**: `build` now establishes instance identity — a random instance id stored in an ownership marker (`.haai_ownership.json` inside the storage directory) **and** in `manifest.instance_id`. The marker travels with the storage directory through every rebuild swap, backup and recovery rename, keeping ownership consistent across the whole lifecycle. `write_state` stamps the marker before any ChromaDB writes, so partial state is always attributable and safely cleanable; `ingest.remove_generated_path` accepts an instance id and only removes non-empty directories whose marker matches.

**Verification:** 2 new tests in `test_rag02.py` (`OwnershipMarkerTests`): build writes the marker with the manifest-matching instance id (store readable with the marker present), and a pre-existing *empty* storage directory is initialized safely (marker written, database usable). Nonexistent directories are created normally by every existing build test. Suites: 38/38 local and PRACE job 3127 (exact commit 175a52a, state stamp verified). Evidence: [wsl-ownership-suite.txt](../testing/rag03/evidence/wsl-ownership-suite.txt), [prace-ownership-summary.txt](../testing/rag03/evidence/prace-ownership-summary.txt).
