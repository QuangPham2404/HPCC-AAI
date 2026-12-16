# AMD HPC Assistant — RAG Knowledge Base (Investigation)

| | |
| --- | --- |
| **Task** | PLAN.md W1.2 — Investigate AMD knowledge infrastructure (RAG focus) |
| **Date** | 16 December 2026 |
| **Reference** | [AMD HPC Assistant](https://github.com/silogen/hpc-assistant) (local clone: `AMD-hpc-assistant/`) |
| **Status** | Findings complete; reuse decisions deferred to W1.6/W1.8 |

## TL;DR

AMD **did not build a RAG pipeline of their own**. Their RAG is "retrieval as an MCP tool" (agentic RAG): a small vector database plus a retrieval server, exposed to a coding agent (Claude Code / OpenCode) as tools. The **generator is the agent's own LLM** — there is no separate generation or answer-synthesis step. Everything else in the repository is glue: bash scripts that build the database, register the MCP server, and instruct the agent (via system prompt) to query it before answering.

They offer **two swappable knowledge-base backends**:

| Backend | Default on | What it is |
| --- | --- | --- |
| `remote-mcp` | **LUMI** | CSC's managed LUMI AI Factory MCP — an HTTPS endpoint with a `retrieve_docs` tool. **Entirely outside this repo**; the repo only stores the URL and registers it. |
| `local-chroma` | **Frontier** | Local ChromaDB built from cloned HPC docs, served by the official `chroma-mcp` server inside a Singularity container. Self-contained, per-user. |

## 1. How they implemented it

### Mapping to the four-component RAG model

| RAG component | Their implementation | Source location |
| --- | --- | --- |
| **(1) Vector DB + ingestion** | ChromaDB (persistent, on-disk) + a 95-line Python script using LangChain loaders/splitters, run inside a container | `setup/build_db.py`, `setup/dockerfiles/build-db.dockerfile` |
| **(2) Retrieval pipeline** | The **official `chroma-mcp` server** (MCP wrapper for Chroma) in a container — or CSC's remote `retrieve_docs` MCP | `setup/dockerfiles/chroma-mcp.dockerfile`, `setup/config.sh:82-86` |
| **(3) Integration layer** | Bash glue: site registry (`get_site_config`), setup wizard, init script, MCP registration into agent config, system-prompt injection | `setup/config.sh`, `setup/setup.sh`, `setup/launch.sh`, `scripts/hpc-assistant-init` |
| **(4) Generator** | **The agent framework itself** (OpenCode or Claude Code) with whatever inference backend (Anthropic, Aitta, custom OpenAI endpoint). No dedicated generator. | `docs/backends.md` |

The four roles exist, but they are **distributed**: ingestion is a throwaway container run, retrieval is an MCP server process, integration is bash plus config files, and generation is delegated entirely to the agent.

### Pipeline diagram

```text
INGESTION (one-off, per user)                      RETRIEVAL (per session)              GENERATION
─────────────────────────────                      ──────────────────────              ──────────
site docs repo (GitHub)                            ┌──────────────────────────┐
  │  git clone                                     │ OpenCode / Claude Code   │
  ▼                                                │   (agent + its LLM)      │◄─── inference backend:
build-db.sif container                             │                          │     Anthropic / Aitta /
  • LangChain loader (md / rst)     user asks a    │  calls MCP tool:         │     custom OpenAI
  • split: 1000 chars, 200 overlap  question ─────►│  chroma_query… or        │
  • embed: Chroma default                          │  retrieve_docs(query, k) │
    (no explicit embedder in code;                 └───────────┬──────────────┘
    local ONNX MiniLM)                                         │ tool result = doc chunks
  ▼                                                            ▼
ChromaDB dir (~/.local/share/                       agent writes answer grounded in
hpc-assistant/chroma_data) ──served by──►            retrieved chunks (prompt says:
chroma-mcp.sif (MCP server, stdio)                  "query KB before general knowledge")
```

### Component detail

**(1) Ingestion — `setup/build_db.py` (95 lines total)**

- Document sources are declared per site in `get_site_config` (`setup/config.sh:55-111`):

| Site | Docs repo | Files | Loader | Collection |
| --- | --- | --- | --- | --- |
| LUMI | `Lumi-supercomputer/lumi-userguide` | `docs/**/*.md` | markdown | `LUMI_documentation` |
| Frontier | `olcf/olcf-user-docs` | `systems/frontier_user_guide.rst` | plain text | `FRONTIER_documentation` |

- Chunking: LangChain `RecursiveCharacterTextSplitter`, **1000 chars / 200 overlap**; batch inserts of 200.
- Embedding: `collection.add(documents=…)` with **no explicit embedding function** → ChromaDB's built-in default (a local MiniLM ONNX model inside the container — no API calls, no GPU, works on a login node without internet).
- Metadata: source file paths from the loaders only. No dedup, no incremental updates — **a one-time snapshot**; `ensure_local_chroma_kb` skips the build if the data directory is non-empty (`setup/config.sh:1542`).

**(2) Retrieval**

- Local: the **official `chroma-mcp` package** (by Chroma Inc., installed via `uv tool install` with a `pydantic<2.14` pin), run with `--client-type persistent --data-dir …` → stdio MCP server exposing Chroma query tools. Plain vector top-k similarity — **no reranker, no hybrid search, no query rewriting**.
- Remote: `https://lumi-aif-agents.2.rahtiapp.fi/mcp`, tool `retrieve_docs(query, k)`, maintained and **continuously updated by CSC** from LUMI Docs + the LUMI AI Guide. Zero code in this repo.

**(3) Integration layer (all bash)**

- `KB_BACKEND` ∈ {`remote-mcp`, `local-chroma`, `none`} persisted in `~/.config/hpc-assistant/config.env`.
- Per framework: OpenCode gets an `mcp` block injected into `opencode.json` (`render_opencode_json`, `setup/config.sh:417`); Claude Code gets `claude mcp add` calls (`setup/config.sh:631-662`).
- Prompt-level integration: the rendered `AGENTS.md`/`CLAUDE.md` system prompt sets a task priority — **skills → query the knowledge base → other MCP tools → general knowledge last** (`setup/templates/system-prompt.md:10-15`). *When* to retrieve is a decision the LLM makes, driven by the prompt. This is the whole "RAG orchestration."

**(4) Generator**

- Whatever LLM the agent runs on: Aitta (LUMI's OpenAI-compatible inference service, e.g. `gpt-oss-120b`), Anthropic direct, or any custom OpenAI-compatible endpoint. A LiteLLM proxy container (`aitta-proxy.sif`) translates Anthropic↔OpenAI APIs for the Claude Code + Aitta combination — inference plumbing, not RAG.

### Existing implementations reused (vs built)

| Reused as-is | Built themselves |
| --- | --- |
| ChromaDB (vector store) | `build_db.py` (95-line ingest script) |
| LangChain loaders + splitter | All bash glue: site registry, wizard, init, launch, teardown |
| `chroma-mcp` (official MCP server) | Container recipes (3 Dockerfiles) |
| LUMI AI Factory MCP (external service) | Config templates + system prompts |
| Singularity/Apptainer, MCP protocol, Claude Code / OpenCode | `hpc-mcp` SSH bridge (separate concern — cluster *tools*, not knowledge) |

The genuinely self-written RAG code is tiny — **one short Python file plus ~1500 lines of bash orchestration**.

## 2. Hosting and deployment

### Where the RAG lives

| | `remote-mcp` (LUMI default) | `local-chroma` (Frontier) |
| --- | --- | --- |
| **Vector DB** | CSC's infrastructure (unpublished) | `~/.local/share/hpc-assistant/chroma_data` (user's disk on the login node's filesystem) |
| **Serving stack** | LUMI AI Factory MCP on Rahti (CSC's OpenShift cloud) | `chroma-mcp.sif` Singularity/Apptainer container, run per user |
| **Who operates it** | CSC (site operator), continuously updated | The end user — **no admin, no shared service, nothing privileged** |
| **Ingestion** | CSC's pipeline (outside repo) | `build-db.sif`, run once on first `hpc-assistant-init` |
| **Footprint on cluster** | None — just a URL in the agent config | SIF images + docs clone + chroma data, all under `~/.local/share/hpc-assistant/` |

Key constraint that shaped this: **login nodes allow no `pip install`, no root, no systemd**. Every Python dependency ships as pre-built SIF containers pulled from Docker Hub (`amdenterpriseai/hpc-assistant` tags `build-db-latest`, `chroma-mcp-latest`, `aitta-proxy-latest`), and services run as detached per-user Singularity instances.

### How it is deployed to the user's end

Three install paths, all ending the same way: skills + agent config files **written into the user's project directory** (not the repository).

| Path | Who | Commands | KB outcome |
| --- | --- | --- | --- |
| **A. Lmod module + init** (site install) | Site operator puts the repo on a shared path and registers `modulefiles/` | `module load hpc-assistant` → `cd project` → `hpc-assistant-init` → `export KEY` → `opencode` | Frontier: first init auto-pulls SIFs, clones the OLCF guide, builds the ChromaDB and registers the chroma MCP. LUMI: registers the remote MCP URL only. |
| **B. Setup wizard** (self-serve clone) | User clones repo on the login node | `bash setup/setup.sh` → `bash setup/launch.sh` | Interactive: site / KB backend / inference / framework; clones docs, builds DB, starts chroma-mcp as a detached Singularity instance (needed for Claude Code). `launch.sh` restarts services after a login-node change. |
| **C. Manual** | User | Copy pre-filled templates, `claude mcp add …` | DIY registration |
| **+ Local mode** (recommended) | Agent on user's laptop; cluster reached over SSH via the `hpc-mcp` bridge | `hpc-assistant-local-setup --remote-host lumi …` | **Remote MCP only** — local ChromaDB is not supported in local mode (the public HTTPS URL works from anywhere). |

### Runtime lifecycle (local-chroma)

- **OpenCode**: no persistent service at all. OpenCode itself spawns the chroma-mcp container as a stdio subprocess per session (`"type": "local"`, command array = `apptainer exec --bind … chroma-mcp.sif`, startup timeout 120 s — `setup/config.sh:447`).
- **Claude Code**: `chroma-mcp` runs as a detached Singularity instance started by `setup/launch.sh`, which also health-checks and restarts it.
- **Teardown**: `setup/teardown.sh` removes services, DB, docs clone and config; SIF images and agent binaries are left in place.

## 3. Observations relevant to HAAI

- **The RAG "system" is deliberately minimal**: one ingest script + off-the-shelf vector DB + off-the-shelf MCP wrapper + a prompt instruction. Under this pattern, most of HAAI's Week-2 RAG workstream is *integration and content curation*, not building a retrieval stack.
- **Trade-off made**: remote MCP = always fresh but site-operator-dependent and LUMI-only; local ChromaDB = works anywhere but is a stale snapshot until manually rebuilt, and is per-user (each user pays the build cost; no sharing).
- **No evaluation, reranking or citations framework** — grounding quality rests entirely on the prompt's task-priority ordering.
- **Site-specificity is cleanly isolated** in one function (`get_site_config`): docs repo, glob, loader, collection name and skills per site. This is the pattern that makes the system "cluster-agnostic with site plugins" — directly relevant to HAAI's pluggable cluster-specific document sources.
- Minor documentation discrepancy: `docs/backends.md:101-106` says Frontier configures *no* KB server, but `setup/config.sh:103` pins Frontier to `local-chroma` and `hpc-assistant-init` builds it on first run (README agrees with the code). Trust the code.
