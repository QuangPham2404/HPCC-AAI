# Implementation

Implementation work for the HAAI shared foundation (Layer 1), the support harness and the researcher-support assistant (PLAN.md, Weeks 2–3).

Authoritative documents remain [IDEA.md](../IDEA.md) (product concept), [PLAN.md](../PLAN.md) and [RAG-DESIGN.md](../planning/design/RAG-DESIGN.md) (approved RAG architecture).

## haai-rag — RAG backend package

`implementation/` holds the `haai-rag` Python package (source in `src/haai_rag/`): the reusable, cluster-agnostic RAG backend — bundle configuration, mixed-format document loading, chunking, embedding, persistent ChromaDB storage, the indexing manifest, manual maintenance operations and read-only semantic retrieval. Deployment-specific data (document bundles, generated databases) never lives in this directory.

### Environment (RAG-01 standard)

- **Manager:** [uv](https://docs.astral.sh/uv/) (single static binary; installs into `~/.local/bin`, no privileges needed).
- **Interpreter:** uv-managed CPython 3.12 (`~/.local/share/uv/python/`), created natively on each host. The system Python on the PRACE login pod (3.9) cannot run the baseline: the MCP SDK has no installable distribution for it.
- **Dependencies** (`pyproject.toml`, exact resolution in `uv.lock`): `chromadb` 1.5.5, `langchain-community` 0.4.1, `langchain-text-splitters` (parsing/splitting stack); `pypdf`, `docx2txt`, `markdown`, `docutils` (per-format parsers for PDF, DOCX, Markdown, RST); `pyyaml` (bundle configuration); `mcp` `>=1,<2` (official Python MCP SDK with the design's FastMCP API — mcp 2.x renamed `FastMCP` to `MCPServer`, so the v1 line is pinned deliberately); `starlette`/`uvicorn` (RAG-06 dashboard server; already transitive dependencies of the pinned mcp line, declared directly at their locked versions); `tokenizers<1` (chromadb 1.5.5's built-in MiniLM embedding function requires the pre-1.0 tokenizers API).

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
bash testing/rag05/run_tests.sh      # RAG-05 suite (MCP service, locks) + RAG-04/03/02 regressions
bash testing/rag06/run_tests.sh      # RAG-06 dashboard suite + RAG-05..02 regressions + smoke
bash testing/skills01/run_tests.sh   # SKILLS-01 suite (core/validation/CLI) + smoke/dependency check
bash testing/skills02/run_tests.sh   # SKILLS-02 suite (registry, catalogue, publication, coordination) + SKILLS-01 regression
bash testing/skills03/run_tests.sh   # SKILLS-03 suite (search, MCP service, live maintenance) + SKILLS-02/01 regressions
bash testing/skills04_fix/run_tests.sh  # SKILLS-04-FIX F1–F3 regressions + the complete Skills chain below
bash testing/skills04/run_tests.sh   # SKILLS-04 suite (independence, reproducibility, portability) + complete Skills chain + smoke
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

## haai-skills — Skills Library package (PoC 1)

`implementation/src/haai_skills/` holds the `haai_skills` package: the reusable, cluster-agnostic Skills Library core (SKILLS-DESIGN.md) — per-instance configuration, filesystem discovery and deterministic validation of Agent Skills packages, and the `haai-skills` administrator CLI. It is shipped by the same uv project and installed into the same locked environment as `haai-rag` (additive packaging: the `haai-rag` package and its entry point are unchanged), but it is independently operable: it never imports `haai_rag`, a vector store, an embedding model or an LLM, and needs no RAG data or service.

### Setup and verification (SKILLS-01)

The standard environment setup installs both entry points; no extra step is needed beyond [Setup](#setup-clean-checkout-per-host):

```bash
bash implementation/setup-env.sh                       # uv sync --locked installs haai-rag and haai-skills
implementation/.venv/bin/haai-skills --version         # Skills Library entry point
implementation/.venv/bin/haai-rag --version            # RAG entry point (unchanged)
bash testing/skills01/run_tests.sh                     # SKILLS-01 suite + environment smoke/dependency check
```

A library *bundle* is a directory holding the editable skill packages and generated state, anywhere outside the source tree:

```text
my-cluster-skills/
  config.yaml       # optional; every setting has an infrastructure default
  skills/           # editable canonical skill packages (one directory per skill; an empty directory is valid)
    job-debugging/
      SKILL.md      # required: YAML frontmatter (name, description) + Markdown instructions
      references/   # optional supporting material
      scripts/      # optional helper source (never executed by the library)
  published/        # generated active snapshot storage (never edit, never commit)
  registry.json     # generated publication state (never edit, never commit)
  CATALOG.md        # generated admin catalogue (never edit, never commit)
```

`haai-skills validate --bundle /path/to/my-cluster-skills [name]` runs deterministic structural, syntactical, referential and safety checks on all or one package and exits 0 (valid) or 1 (invalid); `--json` prints the structured report. Validation never executes package scripts. See the [Skills Administrator Guide](../docs/SKILLS-ADMIN-GUIDE.md) for configuration, maintenance, recovery and serving, and the [Skills Researcher Guide](../docs/SKILLS-RESEARCHER-GUIDE.md) for client registration and troubleshooting.

### Administrator CLI (SKILLS-02)

```bash
implementation/.venv/bin/haai-skills validate  --bundle /path/to/my-cluster-skills [name]   # read-only checks; 0 valid / 1 invalid
implementation/.venv/bin/haai-skills refresh  --bundle /path/to/my-cluster-skills           # reconcile registry + catalogue
implementation/.venv/bin/haai-skills publish   --bundle /path/to/my-cluster-skills NAME      # validate, stage, activate a snapshot
implementation/.venv/bin/haai-skills unpublish --bundle /path/to/my-cluster-skills NAME      # withdraw NAME (source retained)
implementation/.venv/bin/haai-skills status    --bundle /path/to/my-cluster-skills [--json]  # read-only health/integrity report
```

| Command | Semantics |
| --- | --- |
| `validate [name]` | Deterministic checks on one or all editable packages (structure, safe YAML frontmatter, relative references, package safety). Read-only; records nothing; never executes scripts. |
| `refresh` | Rescans `skills/`, records validation evidence per package in `registry.json`, removes registry entries of deleted *unpublished* packages, retires verified leftovers of interrupted publications and regenerates `CATALOG.md`. Never publishes, unpublishes or replaces an active snapshot, and refuses while any published entry is in an unsafe state. |
| `publish <name>` | Validates the source, stages an independent copy under `published/<name>/.staging-*`, validates exactly that staged material, computes its SHA-256 checksum (the revision), moves it to the immutable location `published/<name>/<revision>/`, activates it by atomically replacing `registry.json`, retires the previous revision and regenerates the catalogue. Invalid source or staged material fails before activation and preserves the previous valid state. |
| `unpublish <name>` | Deactivates the registry entry first (access removed), retires the snapshot, then regenerates the catalogue. Editable source is retained. |
| `status` | Read-only report: package/valid/invalid/published counts, published skills with modified, invalid or missing source, registry validity, missing, corrupt and unsafe active snapshots, orphaned staging/snapshot directories, unexpected entries in the generated state, lock state and service observation. Exit 1 when an integrity failure exists. |

Typical workflow: copy a package into `skills/` → `validate` → `refresh` (catalogue/registry) → `publish` → later edit the source → `status` shows *source modified* → `publish` activates a new revision (or `unpublish` first for planned downtime) → delete the source and `refresh` to drop a withdrawn entry. Every mutating command holds the instance's exclusive lock only for its own duration, so publication and withdrawal work while the read-only MCP service (`serve`, below) is running.

#### Publication state, snapshots and recovery boundaries

- `registry.json` is authoritative for which validated snapshot is published; `CATALOG.md` is a derived administrative view (never an access list); the editable `skills/` tree is authoritative for content and is never served.
- A published snapshot is an independent copy; editing or deleting the source never changes it. `status`/`refresh` surface *source modified*, *source invalid* or *source missing* for published skills, and the active snapshot is retained until explicit `publish`/`unpublish`. A missing or corrupt active snapshot or an unreadable registry is an integrity failure: retrieval is refused (never a fallback to source) and nothing is repaired automatically — fix the cause, then `publish` again or restore the registry from your own backup.
- One policy (`snapshot.py`) guards every reader and mutation: the active snapshot must be the canonical `<published>/<name>/<revision>` directory, reached without symlinks, and its recomputed package checksum must equal the revision. Discovery metadata is read from that verified snapshot, never from the source or the registry copy. Entries with a malformed identity or redirected path are *unsafe*: nothing is read, written or deleted. Verification runs on every call without a cache and is bounded by the package limits. The registry and catalogue follow the same path rule: a symlink inside the bundle on the way to any generated location is refused when the configuration is loaded and again at every use by a running service (`config.py`). Recovery procedures: [Skills Administrator Guide §6](../docs/SKILLS-ADMIN-GUIDE.md#6-troubleshooting-and-recovery).
- Failures before activation leave the previous valid state untouched. A failure after activation (catalogue generation, retirement of the previous revision) is reported by the command and reconciled by `refresh`; the registry and the valid snapshot, not a stale catalogue, govern retrieval.
- Leftovers of an interrupted publication (strictly named staging directories, unreferenced snapshot directories whose content matches their checksum name) are reported by `status` and retired by `refresh`; anything else in `published/` is only reported and must be inspected manually.

#### Coordination, locking and its limits

- One stable per-instance lock file, `.haai-skills.lock` in the bundle root, coordinates HAAI processes with native `fcntl.flock()`: mutating commands take an exclusive lock for the duration of the operation; read-only access (the MCP service, `status`) takes a shared lock per observation, so readers always see a complete registry entry with a complete snapshot and a snapshot is never retired while a reader is using it.
- Acquisition waits a bounded time (`limits.lock_wait_seconds`, default 10 s; readers `limits.read_wait_seconds`, default 5 s) and then fails with an actionable error — a conflicting operation is never silently skipped. Conflicting mutations are therefore serialized or rejected, never interleaved.
- The kernel releases the lock when the holder exits, crashes or is killed, so there is no stale-lock state, no expiry and no recovery command. **Never delete the lock file** (a new file would be a different inode and would not coordinate with current holders); it is safe to leave in place forever.
- Verified behaviour: contention, release on exit/kill, shared readers, retirement after readers and per-instance isolation pass with real processes on local ext4 and on the PRACE NFS-backed home filesystem (see `testing/skills02/evidence/`). The mechanism is cooperative between HAAI processes on hosts that share the bundle through one filesystem; it is not a security sandbox and no claim is made for filesystems that do not support `flock` consistently across hosts.

### Remote MCP service (SKILLS-03)

`haai-skills serve` exposes one library's published skills to agent clients over MCP Streamable HTTP (SKILLS-DESIGN.md §8):

```bash
implementation/.venv/bin/haai-skills serve --bundle /path/to/my-cluster-skills
implementation/.venv/bin/haai-skills serve --bundle /path/to/my-cluster-skills --port 8012   # per-invocation override
implementation/.venv/bin/haai-skills status --bundle /path/to/my-cluster-skills             # bounded service observation
```

- **Tool contract:** exactly four read-only tools — `list_skills()`, `search_skills(query)`, `get_skill(name, expected_revision=None)` and `get_skill_file(name, path, expected_revision=None)` — returning concise published metadata, bounded keyword matches with scores, the active snapshot's `SKILL.md` and one permitted supporting text file, each with its publication revision. Input schemas are strict (extra arguments are rejected); results are bounded (`limits.max_search_results`, `limits.max_file_bytes`, `limits.max_query_chars`) and errors are sanitized. There are no administrative, write or execution tools; returning a script's source never executes it.
- **Retrieval policy:** only the active snapshot recorded in the registry is served (never the editable source, staging areas or unrelated revisions); paths must be package-relative text files — absolute paths, `..`, hidden entries, the `tests/` directory, symlinks, binary types and oversized files are refused. A stale `expected_revision` is rejected instead of mixing revisions.
- **Lifecycle:** foreground process, stop with Ctrl-C or SIGTERM (exit 0). The service holds no lock for its lifetime: each call reads one coherent observation under the shared lock, so `publish`/`unpublish`/`refresh` run while it serves and the next call observes the change without a restart. Startup fails closed when the registry is unreadable.
- **Configuration:** `server.host` (default `127.0.0.1`), `server.port` (default `8011`), `server.endpoint` (default `/mcp`) in the bundle's `config.yaml`; a non-loopback bind prints an explicit warning (no authentication in the PoC — expose it only on an approved, restricted network path such as SSH forwarding).
- **Status observation:** `status` performs a bounded MCP initialization and tool discovery against the configured loopback endpoint and reports only what it verified (`live … verified responder … four read-only tools`, `not reachable`, or `another responder … not verified`); non-loopback binds are not probed.
- **Instances:** one bundle and one `serve` process per library (distinct ports); the same unchanged code serves independent registries, catalogues, locks and content. Client registration and the discovery → activation → file-access workflow: [testing/skills03/README.md](../testing/skills03/README.md).

### Skills package layout

```text
implementation/src/haai_skills/
  config.py       # unified per-instance configuration, defaults and bundle-confined path validation
  frontmatter.py  # safe SKILL.md frontmatter parsing and field validation (Agent Skills format + optional category/scope)
  validation.py   # package discovery/validation (structure, syntax, references, safety) and SHA-256 content checksums
  registry.py     # generated publication registry: load/validate and atomic same-filesystem replacement
  catalogue.py    # generated CATALOG.md (observation model + Markdown rendering)
  maintenance.py  # observation, refresh, publish, unpublish and status operations
  locking.py      # per-instance flock coordination (exclusive mutations, shared reads, bounded waits)
  snapshot.py     # publication path/identity/content policy for active snapshots (ok, missing, corrupt, unsafe)
  retrieval.py    # read-only active-snapshot access (listing, SKILL.md, permitted supporting files)
  search.py       # deterministic bounded keyword search over published metadata
  service.py      # stateless, sanitized read-only service layer behind the MCP tools
  serve.py        # read-only MCP server (FastMCP/Streamable HTTP) and the bounded status probe
  library.py      # library core facade shared by the CLI and the service
  cli.py          # haai-skills command-line interface
  errors.py       # typed error hierarchy
```

Excluded from version control: `.venv/`, caches and every generated bundle artifact (`published/`, `registry.json`, `CATALOG.md`, `.haai-skills.lock`); libraries live outside the source tree.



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
| `service.host` | `127.0.0.1` | MCP server bind address (effective from RAG-05); loopback by default — bind elsewhere only on an approved, restricted network path (no authentication in the PoC) |
| `service.port` | `8000` | MCP server port (effective from RAG-05) |
| `service.endpoint` | `/mcp` | MCP Streamable HTTP endpoint path (effective from RAG-05) |
| `dashboard.host` | `127.0.0.1` | Dashboard bind address (effective from RAG-06); loopback only, enforced |
| `dashboard.port` | `8500` | Dashboard port (effective from RAG-06) |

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
| `status` | Read-only report: state, document/chunk counts, manifest↔index consistency, pending changes, configuration compatibility, ownership, retrieval settings, lock diagnosis. Never mutates, never instantiates the embedding function (no model downloads). |
| `check-lock` | Read-only lock diagnosis (`unlocked`/`active`/`stale`/`unknown` with owner metadata and recommended action); `--json` emits the dashboard-ready structured report. Never mutates anything. |
| `release-lock` | Explicit administrator recovery of a leftover lock: requires confirmation (plus `--i-have-verified-idle` for unverifiable owners), refuses live owners and changed locks, serializes competing recoveries, leaves knowledge state untouched and validates it read-only afterwards. |
| `adopt` | Take verified ownership of a pre-ownership-tracking database (adoption procedure; see storage-path safety and ownership below). |
| `search` | Read-only semantic retrieval (the local test entry for the RAG-04 pipeline): embeds the query with the same default MiniLM space used at ingestion and returns the nearest stored chunks. `--json` prints the structured result contract. |
| `serve` | Run the query-only MCP server (RAG-05): Streamable HTTP, exactly one tool `retrieve_docs(query)`, bound to one bundle for the process lifetime. Optional `--host`/`--port` override `service.*` for this invocation. Ctrl-C/SIGTERM stops it gracefully and releases the serving lock. |
| `dashboard` | Run the read-only administrator dashboard (RAG-06): an independent on-demand Starlette/Uvicorn process bound to one bundle, loopback only. Optional `--port` overrides `dashboard.port` for this invocation. Observes health/alerts/knowledge inventory by reusing the existing backend diagnostics; no controls, no database access, no locks, no retrieval queries. Ctrl-C/SIGTERM stops only the dashboard. |

### Read-only administrator dashboard (RAG-06)

`haai-rag dashboard` observes one bundle for an administrator: is the instance
healthy, and what knowledge is indexed? It is a presentation/observability
layer only — **the dashboard observes, the CLI controls, the backend enforces**
(RAG-DASHBOARD-DESIGN.md):

```bash
implementation/.venv/bin/haai-rag dashboard --bundle /path/to/my-cluster-rag
implementation/.venv/bin/haai-rag dashboard --bundle /path/to/my-cluster-rag --port 8501
# browser: http://127.0.0.1:8500
```

- **Two tabs:** System Health (overall status, operational mode, MCP endpoint
  observation, the seven alert categories E1–E7 ordered by severity, detailed
  checks, lock-owner/process details) and Knowledge Base (manifest-recorded
  document/chunk counts, pending path additions/deletions, searchable document
  inventory with manifest-backed chunk identifiers, composition by format,
  effective configuration overview with defaults flagged).
- **Reuse, not reimplementation:** lock diagnosis comes from the same
  `check-lock` engine, configuration from the same loader, manifest/ownership/
  compatibility from the same backend helpers; pending changes are a
  path-level comparison (no content hashing). Index consistency is
  deliberately **not** verified from the dashboard — run
  `haai-rag status` with the service stopped and the bundle idle.
- **MCP reachability** is a bounded, loopback-only protocol check
  (initialize + tool discovery, then clean disconnect; never a retrieval). It
  distinguishes the *configured* endpoint from a *verified live* one:
  `serve --host/--port` CLI overrides are not observable, and the interface
  says so rather than fabricating a service failure.
- **Observation cadence:** lock/owner every 5 s; MCP probe every 15 s while
  serving is expected; configuration/manifest reloaded on file-metadata change
  (checked every 30 s); document inventory on first Knowledge Base view,
  manifest/config change or explicit refresh, cached in between. One
  process-local cache is shared across requests and browser sessions; work is
  coalesced and bounded; monitoring stops with the process.
- **Boundaries:** loopback binding only (enforced), no authentication (PoC
  scope), no arbitrary file reads or bundle switching over HTTP, all displayed
  strings rendered as data. Starting or stopping the dashboard never mutates
  knowledge state and never touches the bundle lock. Full verification
  procedures: [testing/rag06/README.md](../testing/rag06/README.md).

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

### Remote MCP service (RAG-05)

`haai-rag serve` exposes one instance's knowledge base to remote agent clients over MCP Streamable HTTP (RAG-DESIGN.md §7, §8):

```bash
implementation/.venv/bin/haai-rag serve --bundle /path/to/my-cluster-rag
# optional per-invocation overrides (config.yaml stays authoritative):
implementation/.venv/bin/haai-rag serve --bundle /path/to/my-cluster-rag --port 8001
```

- **Tool contract:** exactly one tool, `retrieve_docs(query: str)`, returning the structured chunks of `Retriever.search` (`query` + `results` with `text`, `source`, `chunk_id`, `distance`, `page`) — both as MCP structured content and JSON text. No admin, mutation or configuration tools; the input schema accepts only `query` (extra arguments are rejected, not ignored), and Top-K/threshold/instance selection are administrator-configured only.
- **Effective endpoint:** printed at startup (default `http://127.0.0.1:8000/mcp`; configured through the bundle's `service` section). Bind failures and port conflicts exit with code 1 and a clear message. A non-loopback bind prints an explicit warning (the PoC has no authentication — never expose it publicly).
- **Lifecycle:** native foreground process with ordinary user permissions — no container, daemon supervisor or separate mandatory configuration file. Start: `serve`; stop: Ctrl-C or `SIGTERM` (graceful, releases the serving lock, exit 0); restart: run `serve` again. Configuration/service changes apply only after an explicit restart; retrieval- and service-only changes never require reindexing.
- **Readiness:** before serving, ownership, manifest, indexing compatibility, manifest↔index consistency and interrupted-rebuild leftovers are validated (fail closed with the corrective admin action; nothing is auto-built/adopted/synced/recovered).
- **Maintenance boundary:** the server holds the bundle's exclusive lock (`.haai-maintenance.lock`, `kind: serving`) for its whole lifetime — atomically mutually exclusive with `build`/`sync`/`rebuild`/`adopt` and with a second server on the same bundle, in both directions. There is **no lock expiry and no automatic stale-lock recovery** (RAG-LOCK-DESIGN.md): a leftover lock from a hard crash blocks all conflicting operations regardless of age until an administrator recovers it explicitly with `haai-rag release-lock` (see [Lock diagnostics and recovery](#lock-diagnostics-and-recovery)).
- **Agreed workflow:** stop → edit documents/configuration → `sync`/`rebuild` → `status`/validate → restart. No hot reload, no concurrent database mutation, brief downtime expected.
- **Client registration** (OpenCode, Streamable HTTP `url` type; SSH-forward `127.0.0.1` reaches a remote server): see [testing/rag05/README.md](../testing/rag05/README.md) for the configuration snippet, the independent smoke client and the PRACE remote-check procedure.
- **Plug-and-play instances:** one bundle + one `serve` process per cluster (distinct `service` settings/ports); same unchanged code, independent databases, locks and endpoints. Stopping or maintaining one instance never affects another.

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

- All mutating commands hold an exclusive per-bundle lock file (`.haai-maintenance.lock` in the bundle root) while running; overlapping maintenance on the same instance is refused with the holder's identity. Separate bundles lock independently.
- `sync` records every intended chunk ID **before** inserting it and protects the whole mutation sequence including the final manifest write: any failure — including a mid-batch insertion failure or a manifest-write failure after successful database writes — rolls back every mutation (partially inserted chunks removed, previously deleted chunks restored **with their original embeddings**), so the last valid database and manifest survive byte-identical.
- `rebuild` builds into a staging directory, swaps it in, **verifies** the swapped database (chunk count and staged manifest) and only then commits the new manifest with an atomic replace. The previous database is kept aside as `chroma_data.rebuild-old` until the commit succeeds; any failure during staging, the swap, verification or the manifest replacement restores the previous valid database and manifest, and an incomplete recovery preserves the backup with precise instructions. Leftovers from an interrupted rebuild (e.g. a killed job) are reconciled at the next rebuild start: if the commit never happened the previous database is restored, if it did the stale backup is discarded.
- `sync` refuses to run when the manifest and index disagree, or when a document's rollback data cannot be captured — it tells you to run `rebuild` instead of silently healing inconsistent state.
- After a `rebuild`, any process that still holds the old database open must reopen it (the CLI does; long-running consumers follow the stop → maintain → restart lifecycle of RAG-DESIGN.md §8.2).
- The bundle lock is the coordination boundary between maintenance and the MCP server (RAG-05): every mutating command holds it while running, and `haai-rag serve` holds it as the live service (`kind: serving`) for its whole lifetime, so serving and maintenance are mutually exclusive in both directions. Overlapping maintenance on the same instance is refused with the holder's identity. Per [RAG-LOCK-DESIGN.md](../planning/design/RAG-LOCK-DESIGN.md) there is no expiry and no automatic stale-lock recovery — see the next section.

#### Lock diagnostics and recovery (RAG-LOCK-DESIGN.md)

Locks are acquired and released automatically by `serve`, `build`, `sync`, `rebuild` and `adopt` — administrators never manage them manually during ordinary operation. A hard crash (SIGKILL, host loss, interrupted Slurm job, login-pod recreation) can leave the lock behind; its presence then blocks every conflicting operation **regardless of its age, content or diagnostic state**, until explicit administrator recovery:

```bash
haai-rag check-lock --bundle ./my-cluster-rag          # read-only diagnosis (human)
haai-rag check-lock --bundle ./my-cluster-rag --json   # structured (dashboard-ready)
haai-rag release-lock --bundle ./my-cluster-rag        # explicit recovery (asks for confirmation)
haai-rag status --bundle ./my-cluster-rag              # includes the same lock diagnosis
```

`check-lock`/`status` report one of four states, computed from the recorded owner metadata (kind, command, host, PID, **PID-namespace identity, boot identity**, process-start identity, acquisition time — age is context only, never evidence of death). Hostnames alone are insufficient: a recreated login pod or another container shares the hostname while having a distinct PID namespace, and a rebooted node recycles PIDs and namespace inode numbers — so liveness conclusions require a full identity match, and everything else fails closed:

| State | Meaning | Recovery |
| --- | --- | --- |
| `unlocked` | no lock present | nothing to do (not proof of readiness) |
| `active` | owner confirmed running (same host **and** PID namespace and boot identity; recorded PID exists with matching process-start identity — PID reuse is distinguished) | never remove — stop the owner and let it release its own lock |
| `stale` | owner confirmed gone (same host, PID namespace and boot identity; recorded PID absent or reused by a different process) | `release-lock` after confirmation |
| `unknown` | identity/liveness not verifiable from here (different host; same hostname but different PID namespace — e.g. a recreated pod — or changed boot identity; legacy payloads predating identity recording; malformed payload; permission failure) | verify idleness on the recorded host (or via the job system), then `release-lock --i-have-verified-idle` |

A recorded PID being absent from a *different* process namespace never makes a lock `stale` — that is exactly the `unknown` case.

`release-lock` is the only sanctioned removal path for a lock its owner did not release. It takes one immutable snapshot (diagnosis + exact lock bytes) **before** asking for confirmation, so the administrator always confirms precisely what was displayed. After confirmation (`--yes` or interactive; `--i-have-verified-idle` additionally for `unknown`), and under a release-coordination file that serializes competing recoveries, it takes a fresh snapshot and removes the lock only if all of the following hold: the owner is not demonstrably active; the diagnostic state still matches the confirmed one (a release authorized for a `stale` lock is refused if the same lock now diagnoses as `unknown` — renewed verification required; the reverse, stronger-verified direction is allowed); and the lock bytes are byte-identical to the confirmed snapshot, so a lock replaced or newly acquired while the confirmation was pending can never be removed. The database, documents, manifest and configuration are never touched, and the command finishes with a read-only knowledge-state validation plus the recommended next step (`status`/`rebuild`/`build`) before the service is restarted. A verified active owner has no bypass.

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
  locks.py        # per-instance bundle lock: atomic acquisition, normal release, no expiry
  lockdiag.py     # read-only lock diagnostics + administrator-controlled recovery (RAG-LOCK-DESIGN)
  retrieve.py     # read-only semantic retrieval pipeline (RAG-04)
  serve.py        # query-only MCP server over Streamable HTTP (RAG-05)
  dashboard.py    # read-only administrator dashboard (RAG-06)
  dashboard_assets/  # packaged static HTML/CSS/vanilla-JS frontend (no CDN)
  cli.py          # haai-rag command-line interface
  errors.py       # typed error hierarchy
```

`chunking.py` and `store.py` adapt the AMD HPC Assistant ingestion baseline (`setup/build_db.py`, MIT License, Copyright Advanced Micro Devices, Inc.); the corresponding files carry SPDX attribution headers.

### Excluded from version control

`implementation/.gitignore` covers `.venv/`, `__pycache__/` and `*.pyc`. uv's interpreter installs and caches live outside the repository (`~/.local/share/uv`, `~/.cache/uv`, `~/.cache/chroma`) and are never committed. Generated databases, manifests, model weights and caches are never committed. Sanitized verification evidence is kept under `testing/rag0*/evidence/`.

## haai-tools — Software Tools Library package (PoC 1)

Operation is described in the [Tools Administrator Guide](../docs/TOOLS-ADMIN-GUIDE.md) and [Tools Researcher Guide](../docs/TOOLS-RESEARCHER-GUIDE.md); this section covers the implementation contract.

`implementation/src/haai_tools/` holds the Software Tools Library core and the `haai-tools` CLI ([TOOLS-DESIGN.md](../planning/design/TOOLS-DESIGN.md)). It ships in the same uv project and locked environment as `haai-rag` and `haai-skills` (additive packaging, unchanged `uv.lock`) and never imports either of them. Argument schemas are evaluated with `jsonschema`, which the pinned MCP SDK already requires.

### Bundle and package contract

```text
my-cluster-tools/
  config.yaml             # optional; every setting has a default
  tools/                  # editable packages, one directory per tool (an empty directory is valid)
    calculate-sum/
      tool.yaml           # required manifest
      tool.py             # declared entrypoint
      references/ tests/  # optional; never run by the library
  published/  registry.json  CATALOG.md  .haai-tools/   # generated state, never edit or commit
```

```yaml
# tool.yaml — unknown fields, duplicate keys, anchors and aliases are rejected
name: calculate_sum          # the directory name with '_' instead of '-'
description: Calculate the sum of two numeric inputs.
runtime: python              # python (.py) | bash (.sh, .bash) | native (ELF, owner-executable)
entrypoint: tool.py          # package-relative regular file
input_schema:
  type: object
  properties:
    a: {type: number}
    b: {type: number}
  required: [a, b]
  additionalProperties: false
timeout_seconds: 5           # optional; at most execution.max_timeout_seconds
```

- **Identity:** directory names are 1–64 lowercase letters, digits and single hyphens, starting with a letter. The mapping to the MCP name is one-to-one, so valid packages cannot collide.
- **Input schema:** a closed subset of JSON Schema 2020-12. Every node declares one `type` (`object`, `array`, `string`, `integer`, `number`, `boolean`); every object declares `additionalProperties: false`; arrays declare `items`. Supported constraints: `properties`, `required`, `enum`, `minLength`/`maxLength`, `minItems`/`maxItems`, `minimum`/`maximum`, `exclusiveMinimum`/`exclusiveMaximum`, plus `title`/`description`. Anything else (`$ref`, `pattern`, `format`, `default`, `anyOf`, …) is an error. Bounds: 16 KiB, 6 levels, 200 nodes. As in JSON Schema, `2.0` is a valid `integer`.
- **Package safety:** no symlinks, special files, hidden entries, setuid/setgid files or Python bytecode; at most `limits.max_package_files` entries and `limits.max_package_bytes` bytes.
- **Content identity:** SHA-256 over every relative path, owner-execute bit, size and content. Timestamps, ownership and read/write permissions are not part of it.

`haai-tools validate --bundle DIR [NAME] [--json]` checks one or all packages. It only reads: it never runs, imports or compiles package code, and does not check dependencies. Exit codes: 0 success, 1 invalid package or operational failure, 2 invalid configuration or usage.

### Configuration

| Key | Default | Allowed |
| --- | --- | --- |
| `name` | bundle directory name | 1–64 letters, digits, spaces, `._-` |
| `library.source` / `published` / `registry` / `catalogue` | `tools` / `published` / `registry.json` / `CATALOG.md` | inside the bundle, no symlinks, no overlap |
| `server.host` / `port` / `endpoint` | `127.0.0.1` / `8012` / `/mcp` | loopback only |
| `execution.default_timeout_seconds` / `max_timeout_seconds` | 5 / 10 | 0.1–300 |
| `execution.max_concurrent_executions` | 2 | 1–32 |
| `execution.max_calls_per_minute` | 30 | 1–6000 |
| `execution.max_input_bytes` / `max_output_bytes` | 65536 / 65536 | up to 1 MiB / 8 MiB |
| `execution.cleanup_grace_seconds` | 2 | 0.1–30 |
| `execution.pass_environment` | `[]` | names of service variables handed to tools |
| `limits.max_packages` / `max_package_files` / `max_package_bytes` | 100 / 200 / 8 MiB | up to 1000 / 5000 / 256 MiB |
| `limits.lock_wait_seconds` / `drain_wait_seconds` | 10 / 30 | up to 120 / 900 |

### Publication, withdrawal and recovery

| Command | Effect |
| --- | --- |
| `haai-tools validate --bundle DIR [NAME]` | Check packages; changes nothing |
| `haai-tools refresh --bundle DIR` | Record validation evidence, regenerate `CATALOG.md`, remove provable leftovers; never publishes or withdraws |
| `haai-tools publish --bundle DIR NAME` | Validate, copy, re-validate the copy, activate `published/<NAME>/<revision>/`. Refused while another revision is active |
| `haai-tools unpublish --bundle DIR NAME` | Close the tool, wait for running calls, withdraw, then delete the snapshot; the source is kept |
| `haai-tools status --bundle DIR [--json]` | Read-only report; exit 1 when attention is required |

- **Updating a tool:** `unpublish` → edit → `validate` → `publish`. Editing the source alone never changes the approved tool.
- **Integrity:** every use re-hashes the snapshot. A changed (`corrupt`) or `missing` snapshot is not served; `unpublish`, then `publish` the reviewed source. `unsafe` state (forged pointer, symlinked location) is refused by every command until inspected manually. Nothing is repaired automatically and there is no fallback to the source.
- **Interrupted or timed-out withdrawal:** the tool stays `withdrawing`: closed, snapshot kept. Run the same `unpublish` again.
- **Lost or damaged state:** restore `registry.json` from a backup. If `.haai-tools/executions.json` is unreadable, stop the service, verify that no tool process runs, then move the file aside.

**Admission and lifetime** (`coordination.py`). A call is admitted by recording it in `.haai-tools/executions.json` under a short exclusive `flock`; a withdrawal closes the tool under the same lock. Every call therefore either precedes the closed gate and is waited for, or is refused. No lock is held while a call runs or drains. A record is dropped only after the owner's own cleanup, or when the owner is provably dead and none of its processes exist. That proof needs the owner's host, boot and PID namespace; elsewhere the record is `unknown` and the tool stays closed. If that host no longer exists (for example a recreated login pod), verify that nothing runs and use `unpublish --assume-idle HOST`. It never affects executions that can be checked from the current host.

Locks are released by the kernel with their holder: never delete `.haai-tools/`. Coordination is cooperative between HAAI processes and is not a sandbox against other processes changing files at the same moment.

### Execution and governance

`execution.py` provides `Executor`, the asynchronous core used by the MCP service. There is deliberately no command that runs a tool.

```python
async with Executor(load_config(bundle)) as executor:
    result = await executor.call("calculate_sum", {"a": 2, "b": 3})  # ToolResult(tool, revision, value)
```

**Protocol of a tool process**

- The arguments arrive as one JSON object on stdin, which is then closed. The tool prints exactly one JSON value on stdout and exits 0. Diagnostics go to stderr.
- Python tools run with the HAAI interpreter (`-B -E -s`), Bash tools with `/usr/bin/bash` or `/bin/bash` without startup files, native tools directly. There is no shell interpolation and no installation of dependencies.
- The working directory, `HOME` and `TMPDIR` are a private per-call directory that is deleted afterwards. The environment contains only `PATH`, `LANG`, those two, `HAAI_TOOLS_EXECUTION` and the variables named in `execution.pass_environment`. Support files are found relative to the entrypoint, not the working directory.
- A tool may start helper processes but may not leave any behind: they are ended when the tool exits.

**Limits** (`execution:` in `config.yaml`; defaults in the configuration table above). Timeouts per tool are capped at `max_timeout_seconds`. The output limit covers stdout and stderr together and is enforced while reading. Calls above the concurrency or rate limit are refused at once, not queued. Only one process may execute the tools of a bundle (`service.lock`), so limits cannot be multiplied. These are not CPU or memory quotas and not a sandbox.

**Error codes** (`ToolError.code`)

| Code | Meaning |
| --- | --- |
| `invalid_input` | Arguments violate the schema or a size/depth limit; nothing was started |
| `unavailable` | Unknown, unpublished or withdrawing tool, or an earlier execution is not verifiably finished |
| `busy`, `rate_limited`, `shutting_down` | Refused; retry later |
| `integrity` | The snapshot or library state failed verification |
| `launch_failed`, `dependency_missing` | The runtime, architecture, program or module is not available on the service host |
| `tool_failed` | Nonzero exit status or signal; `details.diagnostic` has the last stderr line without absolute paths |
| `invalid_output`, `output_limit` | No, several, malformed or too large results |
| `timeout`, `cancelled` | The tool was stopped |
| `cleanup_failed` | Processes are not verifiably gone; the tool stays closed |
| `internal` | Host I/O failure |

**Cleanup.** At timeout, cancellation or shutdown, all processes of the call get SIGTERM, then SIGKILL after `cleanup_grace_seconds`. Processes are found through their session and the marker variable. A call is finished only when none exists and its output pipes are closed. Otherwise its slot, record and snapshot stay reserved, and the next use of the tool checks again. After a service crash, surviving processes keep the tool closed until they end, or until `refresh`, `unpublish` or a call finds their deadline expired and stops them. A process that leaves its session, clears its environment *and* closes its pipes cannot be detected; reviewed tools must not do that.

### MCP service

`haai-tools serve --bundle DIR` runs one library's service in the foreground at `server.host:port/endpoint` (loopback only, default `http://127.0.0.1:8012/mcp`). There are no host or port options; change `config.yaml` and restart. Remote users connect through SSH port forwarding.

- **Discovery:** `tools/list` returns every published, verified tool under its own name with its approved description and input schema. Publishing and withdrawing take effect at the next request, without a restart. If the registry is unreadable, listing fails instead of returning an empty list.
- **Calls:** `tools/call` always checks the current state, so a name remembered by a client after withdrawal is refused.
- **Result:** `structuredContent` (and the same JSON as text) is `{"tool", "revision", "result"}`. A failure has `isError: true` and `{"error": {"code", "message", ...}}` with the codes above.
- **Not offered:** search, execute or administration tools, resources, prompts, or files.
- **Stopping:** Ctrl-C, SIGTERM or SIGHUP refuse new calls, stop running tools within the cleanup bound and exit 0. Exit 1 means that a tool's processes are not verifiably gone; that tool stays closed.
- **`status`** performs a real MCP handshake and reports `running` only when the process holding the service lock is the one that answers. Other states: `stopped`, `unresponsive` (lock held, no answer), `conflict` (another program answers), `elsewhere` (running on another host).

The service has no authentication; it relies on loopback and SSH. Every tool runs with the service account's permissions, not the researcher's.

### Tests

`bash testing/tools05/run_tests.sh` runs the accumulated Tools suites concurrently, then the environment smoke and dependency check. Set `HAAI_PYTHON` to use an isolated environment. `testing/tools_common/prace-suites.sh` runs the Tools, Skills and RAG chains as bounded Slurm array tasks; `testing/tools02/prace-crosshost.sh` checks coordination between two hosts on NFS. `testing/tools04/ssh_demo.py` demonstrates two services on the login pod through SSH forwarding with the official SDK client.
