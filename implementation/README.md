# Implementation

Implementation work for the HAAI shared foundation (Layer 1), the support harness and the researcher-support assistant (PLAN.md, Weeks 2–3).

Authoritative documents remain [IDEA.md](../IDEA.md) (product concept), [PLAN.md](../PLAN.md) and [RAG-DESIGN.md](../planning/design/RAG-DESIGN.md) (approved RAG architecture).

## haai-rag — RAG backend package

`implementation/` holds the `haai-rag` Python package (source in `src/haai_rag/`): the reusable, cluster-agnostic RAG backend — bundle configuration, mixed-format document loading, chunking, embedding, persistent ChromaDB storage, the indexing manifest, maintenance operations and semantic retrieval. Deployment-specific data (document bundles, generated databases) never lives in this directory.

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

Unsupported selectors, unknown keys, wrong types and invalid ranges are rejected with explicit errors; there is no silent fallback. Editing files in the bundle never triggers indexing — all maintenance is explicit (RAG-DESIGN.md §5.3).

### Administrator CLI

```bash
implementation/.venv/bin/haai-rag build --bundle /path/to/my-cluster-rag
```

`build` initializes the persistent knowledge state (documents → chunks → embeddings → `chroma_data/` + `manifest.json`). It refuses to touch existing state and cleans up completely if any document fails to load. Exit codes: 0 success, 1 operational failure, 2 invalid configuration/usage.

`sync`, `rebuild` and `status` (manual maintenance, RAG-03) and `search` (retrieval testing, RAG-04) are being added by their tasks; `serve` (MCP exposure) follows in RAG-05.

### Package layout

```text
implementation/src/haai_rag/
  config.py     # unified per-instance configuration + validation
  loaders.py    # per-format document loaders (LangChain + canonical parsers)
  chunking.py   # recursive character splitting
  store.py      # persistent ChromaDB wrapper (batched inserts, queries)
  manifest.py   # indexing manifest (hashes, chunk IDs, effective config)
  ingest.py     # build orchestration (discovery, load, chunk, embed, persist)
  cli.py        # haai-rag command-line interface
  errors.py     # typed error hierarchy
```

`chunking.py` and `store.py` adapt the AMD HPC Assistant ingestion baseline (`setup/build_db.py`, MIT License, Copyright Advanced Micro Devices, Inc.); the corresponding files carry SPDX attribution headers.

### Excluded from version control

`implementation/.gitignore` covers `.venv/`, `__pycache__/` and `*.pyc`. uv's interpreter installs and caches live outside the repository (`~/.local/share/uv`, `~/.cache/uv`, `~/.cache/chroma`) and are never committed. Generated databases, manifests, model weights and caches are never committed. Sanitized verification evidence is kept under `testing/rag0*/evidence/`.
