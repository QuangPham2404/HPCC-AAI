# Implementation

Implementation work for the HAAI shared foundation (Layer 1), the support harness and the researcher-support assistant (PLAN.md, Weeks 2–3).

Authoritative documents remain [IDEA.md](../IDEA.md) (product concept), [PLAN.md](../PLAN.md) and [RAG-DESIGN.md](../planning/design/RAG-DESIGN.md) (approved RAG architecture).

## haai-rag — RAG backend package

`implementation/` holds the `haai-rag` Python package (source in `src/haai_rag/`): the reusable, cluster-agnostic RAG backend — bundle configuration, mixed-format document loading, chunking, embedding, persistent ChromaDB storage, the indexing manifest, manual maintenance operations and read-only semantic retrieval. Deployment-specific data (document bundles, generated databases) never lives in this directory.

### Environment (RAG-01 standard)

- **Manager:** [uv](https://docs.astral.sh/uv/) (single static binary; installs into `~/.local/bin`, no privileges needed).
- **Interpreter:** uv-managed CPython 3.12 (`~/.local/share/uv/python/`), created natively on each host. The system Python on the PRACE login pod (3.9) cannot run the baseline: the MCP SDK has no installable distribution for it.
- **Dependencies** (`pyproject.toml`, exact resolution in `uv.lock`): `chromadb` 1.5.5, `langchain-community` 0.4.1, `langchain-text-splitters` (parsing/splitting stack); `pypdf`, `docx2txt`, `markdown`, `docutils` (per-format parsers for PDF, DOCX, Markdown, RST); `pyyaml` (bundle configuration); `mcp` `>=1,<2` (official Python MCP SDK with the design's FastMCP API — mcp 2.x renamed `FastMCP` to `MCPServer`, so the v1 line is pinned deliberately); `tokenizers<1` (chromadb 1.5.5's built-in MiniLM embedding function requires the pre-1.0 tokenizers API).

#### Setup (clean checkout, per host)

Prerequisites: `curl`, outbound HTTPS to `astral.sh`, PyPI and GitHub. No sudo, no system changes.

```bash
bash implementation/setup-env.sh
```

This bootstraps uv if missing, installs the managed CPython 3.12 if missing, and creates/updates `implementation/.venv` exactly from `uv.lock` (`uv sync --locked`, which also installs the `haai-rag` package and its `haai-rag` console script into the venv). Environments are always created natively on the host — never copy `implementation/.venv` between hosts.

#### Recreate from scratch

```bash
rm -rf implementation/.venv
bash implementation/setup-env.sh
```

#### Verify

```bash
bash testing/rag01/run_smoke.sh      # imports, APIs, versions, uv pip check
bash testing/rag02/run_tests.sh      # RAG-02 suite (build/ingestion/manifest)
bash testing/rag03/run_tests.sh      # RAG-03 suite (sync/rebuild/status) + RAG-02 regression
bash testing/rag04/run_tests.sh      # RAG-04 suite (retrieval) + RAG-03/02 regressions
```

`testing/rag01/smoke-job.sh` runs the smoke check as a bounded Slurm job (2 CPUs, 4 GiB, 10 min; submit from the repository root with `sbatch -A <project> testing/rag01/smoke-job.sh`).

#### Add or update a dependency

```bash
cd implementation/
uv lock --upgrade-package <name>     # or edit pyproject.toml, then: uv lock
uv sync --locked
bash ../testing/rag01/run_smoke.sh
```

Commit `pyproject.toml` and `uv.lock` together.

### Knowledge bundles (RAG-DESIGN.md §4, §9.1)

One bundle directory per RAG instance, anywhere the administrator chooses (outside the source tree):

```text
my-cluster-rag/
  config.yaml       # optional; every setting has an infrastructure default
  docs/             # documents (TXT, MD, RST, PDF, DOCX), discovered recursively
  chroma_data/      # generated persistent ChromaDB (never edit, never commit)
  manifest.json     # generated indexing manifest (never edit, never commit)
```

`config.yaml` sections and defaults:

| Section / key | Default | Meaning |
| --- | --- | --- |
| `name` | bundle directory name | informational instance name |
| `documents.directory` | `docs` | document folder, relative paths resolve against the bundle |
| `documents.formats` | `[txt, md, rst, pdf, docx]` | supported extensions to index |
| `storage.directory` | `chroma_data` | generated database location |
| `storage.backend` | `chromadb` | only supported backend |
| `ingestion.chunking.strategy` | `recursive_character` | only supported strategy |
| `ingestion.chunking.size` | `1000` | chunk size in characters |
| `ingestion.chunking.overlap` | `200` | chunk overlap in characters (must be < size) |
| `ingestion.embedding.model` | `default_minilm` | Chroma default MiniLM (all-MiniLM-L6-v2 ONNX, 384-dim, downloads ~80 MB into `~/.cache/chroma` on first use) |
| `ingestion.batch_size` | `200` | insert batch size |
| `retrieval.strategy` | `semantic` | only supported strategy (effective from RAG-04) |
| `retrieval.top_k` | `5` | results per query (effective from RAG-04) |
| `retrieval.distance_threshold` | `null` | optional Chroma distance cutoff, disabled by default (effective from RAG-04) |

Unsupported selectors, unknown keys, wrong types and invalid ranges are rejected with explicit errors; there is no silent fallback. Storage-path safety rules (see below) are enforced at the same point. Editing files in the bundle never triggers indexing — all maintenance is explicit (RAG-DESIGN.md §5.3).

### Administrator CLI

```bash
implementation/.venv/bin/haai-rag build   --bundle /path/to/my-cluster-rag
implementation/.venv/bin/haai-rag sync   --bundle /path/to/my-cluster-rag
implementation/.venv/bin/haai-rag rebuild --bundle /path/to/my-cluster-rag
implementation/.venv/bin/haai-rag status --bundle /path/to/my-cluster-rag
```

| Command | Semantics |
| --- | --- |
| `build` | Initialize `chroma_data/` + `manifest.json` from the bundle. Refuses to touch existing state; cleans up completely on failure. |
| `sync` | Incrementally reconcile database and manifest with the current documents: insert new, replace modified (detected by SHA-256 content hash, independent of timestamps), remove deleted, skip unchanged (their chunk IDs and stored embeddings are preserved — no re-embedding). No-op when nothing changed. |
| `rebuild` | Regenerate the whole index from the current documents into a staging directory and swap it in only on success. Recovery path for corrupted state and for embedding-model changes (embedding spaces are never mixed). Existing storage and rebuild leftovers must carry a verified ownership marker. |
| `status` | Read-only report: state, document/chunk counts, manifest↔index consistency, pending changes, configuration compatibility, ownership, retrieval settings, lock state. Never mutates, never instantiates the embedding function (no model downloads). |
| `adopt` | Take verified ownership of a pre-ownership-tracking database (adoption procedure; see storage-path safety and ownership below). |
| `search` | Read-only semantic retrieval (the local test entry for the RAG-04 pipeline): embeds the query with the same default MiniLM space used at ingestion and returns the nearest stored chunks. `--json` prints the structured result contract. |

### Semantic retrieval interface (RAG-04)

```python
from haai_rag.retrieve import Retriever

retriever = Retriever("/path/to/my-cluster-rag")   # binds the instance (admin context)
response = retriever.search("how do I request GPUs?")  # query-only callable
for result in response.results:
    print(result.text, result.source, result.chunk_id, result.distance, result.page)
```

Structured result contract (`SearchResponse.to_dict()`, stable for the future `retrieve_docs(query)` MCP wrapper):

```json
{
  "query": "how do I request GPUs?",
  "results": [
    {"text": "…original chunk text…", "source": "docs/gpu_guide.pdf",
     "chunk_id": "docs/gpu_guide.pdf::00000", "distance": 0.71, "page": 0}
  ]
}
```

- `text` is the original stored chunk, byte-identical to the index; `page` is the loader-provided location (PDF pages, 0-based) and `null` when the format provides none — never fabricated.
- `distance` is ChromaDB's squared-L2 distance (`l2` space, the default). Smaller means more similar; it is not a calibrated relevance probability.
- `retrieval.top_k` (default 5) limits the number of results; `retrieval.distance_threshold` (default `null` = disabled) keeps only chunks with `distance <= threshold`.
- Errors: `InvalidQueryError` (empty/whitespace query), `StateError` (not initialized, missing storage, or embedding-incompatible state — search never auto-initializes or rebuilds), `StoreError`/`RetrievalError` (backend failures). All derive from `HaaiRagError`.
- Search performs no ingestion or mutation: the persisted chunk IDs, embeddings and manifest are byte-identical before and after any number of searches (backend-internal bookkeeping aside).

RAG-05 initializes the instance with `Retriever(bundle_dir)` and wraps `retriever.search(query)` — retrieval itself needs no reimplementation.

Compatibility rules (RAG-DESIGN.md §5.2): changing `ingestion.chunking.*` makes `sync` reindex all documents; a different embedding model in persisted state versus configuration is rejected with an explicit rebuild requirement; retrieval-only settings (`retrieval.*`) never trigger re-embedding.

Exit codes: 0 success; 1 operational failure (including maintenance-lock conflicts); 2 invalid configuration/usage.

#### Storage-path safety and ownership

Configuration load-time validation (before any maintenance operation) guarantees that generated state can only ever live in the instance's own bundle:

- `documents.directory` and `storage.directory` must resolve (symlinks followed) **inside the bundle** — absolute paths, `..` escapes and symlinks pointing outside are rejected;
- `storage.directory` must not be the bundle root, must not collide with the manifest, and must not overlap the documents directory in either direction (equal to, containing, or inside it).

On top of containment, generated state carries **ownership**: `build` stamps the storage directory with an ownership marker (`.haai_ownership.json` inside it) containing an instance identifier that is also recorded in `manifest.json`. The marker travels with the storage directory through every rebuild swap, backup and recovery rename. Maintenance operations enforce it:

- `sync` and `rebuild` only operate on existing storage whose marker matches the manifest's instance id; storage, staging, backup and failed-rebuild directories without a verified matching marker are refused before a single destructive step. A directory configured by accident (e.g. pointing `storage.directory` at `./admin_notes`) or another instance's database is never overwritten or deleted, and no files are created inside it.
- All removals additionally pass through a guarded instance-owned-path check (`ingest.remove_generated_path`).
- `status` reports ownership (`verified`, `legacy`, `missing_marker`, `foreign`, `invalid_marker`, `not_a_database`) read-only.

**Adopting pre-ownership-tracking databases.** Databases built before this mechanism (no marker, no manifest instance id) are not trusted automatically: `sync`/`rebuild` refuse with guidance. Verify the state, then adopt explicitly:

```bash
haai-rag status --bundle ./my-cluster-rag    # confirm consistency and ownership: legacy
haai-rag adopt  --bundle ./my-cluster-rag    # verified adoption (see below)
```

`adopt` only stamps the marker after confirming that the storage is a readable database (contains `chroma.sqlite3`) whose chunk IDs exactly match the bundle's manifest, and that it carries no foreign marker. Inconsistent storage, unrelated directories and other instances' databases are refused; adopting already-owned state is an idempotent no-op.

#### Maintenance safety and coordination

- All mutating commands hold an exclusive per-bundle lock file (`.haai-maintenance.lock` in the bundle root) while running; overlapping maintenance on the same instance is refused with the holder's identity. Locks older than one hour are treated as stale (e.g. left by a killed job) and are broken with a warning. Separate bundles lock independently.
- `sync` records every intended chunk ID **before** inserting it and protects the whole mutation sequence including the final manifest write: any failure — including a mid-batch insertion failure or a manifest-write failure after successful database writes — rolls back every mutation (partially inserted chunks removed, previously deleted chunks restored **with their original embeddings**), so the last valid database and manifest survive byte-identical.
- `rebuild` builds into a staging directory, swaps it in, **verifies** the swapped database (chunk count and staged manifest) and only then commits the new manifest with an atomic replace. The previous database is kept aside as `chroma_data.rebuild-old` until the commit succeeds; any failure during staging, the swap, verification or the manifest replacement restores the previous valid database and manifest, and an incomplete recovery preserves the backup with precise instructions. Leftovers from an interrupted rebuild (e.g. a killed job) are reconciled at the next rebuild start: if the commit never happened the previous database is restored, if it did the stale backup is discarded.
- `sync` refuses to run when the manifest and index disagree, or when a document's rollback data cannot be captured — it tells you to run `rebuild` instead of silently healing inconsistent state.
- After a `rebuild`, any process that still holds the old database open must reopen it (the CLI does; long-running consumers follow the stop → maintain → restart lifecycle of RAG-DESIGN.md §8.2).
- The maintenance lock is the coordination boundary for the future MCP server (RAG-05): `haai_rag.locks.is_locked(bundle_dir)` reports whether maintenance holds an instance, so serving can refuse during maintenance.

#### Typical maintenance workflow

```bash
haai-rag status --bundle ./my-cluster-rag     # inspect state and pending changes
# ... edit documents and/or config.yaml directly (editing alone never mutates the database) ...
haai-rag sync --bundle ./my-cluster-rag       # apply changes incrementally
haai-rag status --bundle ./my-cluster-rag     # verify consistency
# recovery / embedding-model change:
haai-rag rebuild --bundle ./my-cluster-rag
```

### Package layout

```text
implementation/src/haai_rag/
  config.py       # unified per-instance configuration + validation
  loaders.py      # per-format document loaders (LangChain + canonical parsers)
  chunking.py     # recursive character splitting
  store.py        # persistent ChromaDB wrapper (batched inserts, queries, restores)
  manifest.py     # indexing manifest (hashes, chunk IDs, effective config, instance id)
  ingest.py       # discovery, load/chunk helpers, ownership-aware cleanup and the build operation
  maintenance.py  # sync, rebuild, status and adopt operations
  ownership.py    # generated-state ownership marker (instance identity)
  locks.py        # per-instance maintenance lock (RAG-05 coordination boundary)
  retrieve.py     # read-only semantic retrieval pipeline (RAG-04)
  cli.py          # haai-rag command-line interface
  errors.py       # typed error hierarchy
```

`chunking.py` and `store.py` adapt the AMD HPC Assistant ingestion baseline (`setup/build_db.py`, MIT License, Copyright Advanced Micro Devices, Inc.); the corresponding files carry SPDX attribution headers.

### Excluded from version control

`implementation/.gitignore` covers `.venv/`, `__pycache__/` and `*.pyc`. uv's interpreter installs and caches live outside the repository (`~/.local/share/uv`, `~/.cache/uv`, `~/.cache/chroma`) and are never committed. Generated databases, manifests, model weights and caches are never committed. Sanitized verification evidence is kept under `testing/rag0*/evidence/`.
