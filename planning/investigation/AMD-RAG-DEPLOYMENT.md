# AMD HPC Assistant — RAG Deployment Methods (Investigation)

| | |
| --- | --- |
| **Task** | PLAN.md W1.2 — Investigate AMD knowledge infrastructure (RAG deployment focus) |
| **Date** | 17 December 2026 |
| **Reference** | [AMD HPC Assistant](https://github.com/silogen/hpc-assistant) (local clone: `AMD-hpc-assistant/`) |
| **Companion** | [AMD-RAG.md](AMD-RAG.md) — RAG architecture, ingestion and integration |
| **Status** | Findings complete; reuse decisions deferred to W1.6/W1.8 |

## Overview

AMD's RAG knowledge base has two deployment methods: **remote MCP** (default on LUMI) and **local ChromaDB** (default on Frontier). They share one interface — retrieval exposed to the agent as MCP tools — but have opposite topologies.

Clarification worth recording: in **remote** mode the database is *not* ChromaDB — it is whatever CSC runs behind the LUMI AI Factory MCP (implementation unpublished; the repository only knows a URL). ChromaDB + `chroma-mcp` is only the **local** mode. In both modes the "MCP client" is the agent framework process itself (OpenCode / Claude Code) — wherever the researcher runs the agent, that is where the client lives.

## 1. Where things live

| Component | Remote (LUMI default) | Local ChromaDB (Frontier default) |
| --- | --- | --- |
| **MCP client** (agent framework) | Login node **or** researcher's laptop | Login node **only** |
| **MCP server** | CSC's cloud (Rahti/OpenShift, off-cluster) | Login node — a per-session container child process |
| **Vector DB** | CSC's infrastructure (off-cluster) | Login node filesystem: `~/.local/share/hpc-assistant/chroma_data` |
| **Ingestion** (chunk + embed) | CSC's pipeline, continuous | Login node, one-time at first `hpc-assistant-init` |
| **Query-time compute** (embed query + similarity search) | CSC's side | Login node, inside the chroma-mcp container |
| **LLM (generator)** | Aitta / Anthropic cloud | Anthropic cloud |
| **Containers needed** | None (with OpenCode) | 2 SIFs (`build-db.sif`, `chroma-mcp.sif`) |

Same interface, opposite placement: remote = *everything about knowledge leaves the cluster*; local = *everything about knowledge stays on the login node, only the LLM call leaves*.

## 2. How the MCP server is reached (three access modes)

| Mode | Who runs the server | Transport | When |
| --- | --- | --- | --- |
| Local stdio subprocess (default) | The agent framework spawns the SIF per session | stdio (JSON-RPC over stdin/stdout) | OpenCode + Claude Code, `local-chroma` |
| Detached Singularity instance | `launch.sh` / `setup.sh` starts `instance://chroma-mcp` | `apptainer exec` into the instance | "Generic" framework path (`setup/launch.sh:145`) |
| Remote MCP (LUMI) | Nobody locally — CSC's service | HTTPS (`--transport http`), URL in agent config | `remote-mcp`; the only mode that works from a laptop |

Registration written into the user's project `opencode.json` at init time (`render_opencode_json`, `setup/config.sh:447`):

```jsonc
"mcp": { "servers": { "chroma": {
  "type": "local",
  "command": ["apptainer", "exec",
              "--bind", "~/.local/share/hpc-assistant/chroma_data:/workspace/chroma_data",
              "~/.local/share/hpc-assistant/sif/chroma-mcp.sif",
              "uvx", "--with", "pydantic<2.14", "chroma-mcp",
              "--client-type", "persistent", "--data-dir", "/workspace/chroma_data"],
  "timeout": { "startup": 120000, "request": 60000 }
}}}
```

The server's lifetime is the agent session: OpenCode kills it when the session ends and spawns a fresh one next time (`setup/config.sh:443`: *"OpenCode starts this process itself, so no chroma-mcp instance is required"*). Nothing listens on a port; nothing runs between sessions.

## 3. Researcher A — remote MCP on LUMI

**Setup (seconds, nothing built):**

1. On the login node (or laptop): `module load hpc-assistant`, `cd ~/projects/myapp`, `hpc-assistant-init`.
2. What it writes: skills into `.opencode/skills/`, an `AGENTS.md` prompt, and an `opencode.json` whose entire KB config is one URL — `{"lumi-aif": {"type": "remote", "url": "https://lumi-aif-agents.2.rahtiapp.fi/mcp"}}`. **No clone, no build, no containers, no data.** The cluster holds only text files in the project dir.
3. `export AITTA_TOKEN=…` → `opencode`.

**One question's journey** ("how do I get billing info on LUMI?"):

```text
[LUMI login node]                    [CSC Rahti cloud]                 [CSC Aitta cloud]
opencode (MCP client) ── HTTPS ──────────────────────────────────► LLM (gpt-oss-120b etc.)
       ▲                              "call retrieve_docs(query,k)"        │
       │◄────── tool call result ───────────────────────────────────────────┘
       │
       └── HTTPS ──► lumi-aif MCP server ──► CSC's KB (their DB, their search)
                          returns doc chunks over the same HTTPS connection

   LLM sees chunks → writes grounded answer → rendered in the TUI
```

The LUMI cluster is just a convenient place to run the TUI. Swap the login node for the researcher's laptop (local mode) and the picture is identical — the KB URL is public, so it works from anywhere.

## 4. Researcher B — local ChromaDB on Frontier

**Setup (minutes, real work happens on the login node):**

1. Must be on the login node (this mode is login-node-only; it does not exist in local mode).
2. One-time prep: pull two SIFs from Docker Hub into `~/.local/share/hpc-assistant/sif/`.
3. `module load hpc-assistant/1.0-frontier`, `cd /lustre/orion/<project>/scratch/$USER/myapp`, `hpc-assistant-init`.
4. **First run does the ingestion right there**: `git clone` of the OLCF user-docs into `~/.local/share/hpc-assistant/docs`, then `build-db.sif` runs on the login node — LangChain chunks the RST (1000 chars / 200 overlap), a local ONNX MiniLM model embeds it on CPU, ChromaDB writes to `~/.local/share/hpc-assistant/chroma_data`. This is a snapshot; it never refreshes itself (`ensure_local_chroma_kb` skips the build if the data dir is non-empty).
5. `opencode.json` gets the *local stdio* registration — a command array that says "spawn the chroma-mcp container with my chroma_data bind-mounted."
6. `export ANTHROPIC_API_KEY=…` → `opencode`.

**One question's journey** ("how do I bind GPUs in a job?"):

```text
[Frontier login node]                                                     [Anthropic cloud]
opencode (MCP client) ── HTTPS ─────────────────────────────────────────► Claude LLM
   │                                          "call chroma_query_documents(…)"│
   │ spawns as a CHILD PROCESS:                                                  │
   ▼                                                                             │
chroma-mcp.sif (apptainer exec --bind …/chroma_data)                            │
   │  embeds the query with the same local MiniLM (CPU)                          │
   │  vector-searches chroma_data on the login-node filesystem                   │
   └── chunks returned over stdio (stdin/stdout, no network) ────────────────────┘
                                                                              LLM answers
```

## 5. The difference in a nutshell

- **What the cluster must host:** remote = nothing; local = the whole RAG stack (DB + server + ingestion), but all in *unprivileged, per-user files and processes* — the trick that makes it installable without any admin.
- **Who does the RAG compute:** remote = CSC (fresh, centrally maintained, invisible); local = the login node itself (query embedding + search run on CPU on a shared machine, DB goes stale until the user rebuilds).
- **Support matrix:** remote works from login node *and* laptop; local works from login node *only* (the DB is a directory — it cannot be reached over SSH by design; local mode deliberately keeps it unavailable rather than proxy it).
- **Failure mode:** remote breaks when the service or network is down (for everyone at once); local breaks when the user's snapshot ages or their container/data dir breaks (for that user only).

## 6. Maintenance and admin control

For the local ChromaDB there is essentially **no admin-side maintenance and control — by design**. The architecture splits into two extremes and avoids the middle:

| | `local-chroma` (Frontier) | `remote-mcp` (LUMI) |
| --- | --- | --- |
| Who owns the data | The **user** (per-user copy in `$HOME`) | The **site operator** (CSC) |
| Updates | **None.** One-time snapshot; refresh = user deletes `chroma_data` and re-inits | CSC updates it **continuously** from LUMI Docs — out of band, invisible to this repo |
| Access control | Filesystem permissions only. No auth on the DB, no per-collection permissions, no audit, no telemetry | The service's concern (currently a public URL) |
| Failure/ops | User-level: `launch.sh` health-checks/restarts the instance; `teardown.sh` removes everything | CSC's SRE concern |

The admin levers that *do* exist in the local path are indirect:

- **Site operators control distribution, not data.** They install the repo on a shared path + Lmod module — so they control which *version* of the assistant, skills, templates and site config users get. Which docs get indexed (repo, glob, loader, collection name) is pinned in `get_site_config` — a code change, deployed by updating the module. "Admin maintenance" = *maintaining the assistant package*, not the DB.
- **AMD upstream controls the artifacts**: prebuilt SIF images on Docker Hub (`amdenterpriseai/hpc-assistant:*-latest`). That is the channel that makes a no-`pip`, no-root login node workable — and it is also the version pin point (e.g. the pinned `pydantic<2.14` workaround inside the image).
- **Users own extensibility**: `docs/backends.md` explicitly frames local-chroma as the path for pointing `DOCS_DIR` at private/internal documentation — curation is delegated to whoever cares.

Philosophy: **administration is pushed either down to the user (self-service, disposable, blast radius = one user's own files) or up to a managed service (fresh, centralized, but the site must operate it).** The repo itself never requires an admin process on the cluster — which is precisely what makes it deployable on locked-down login nodes.

### Two gaps relevant to HAAI

1. **The agent gets *write* access to the KB.** `chroma-mcp` exposes all 12 tools — including `chroma_add_documents`, `chroma_update_documents`, `chroma_delete_documents`, `chroma_delete_collection` — and AMD registers it with **no permission gating** (the `opencode.json` permission block covers bash and `hpc_*` tools only; chroma tools are ungated). The design is safe only because the DB is a disposable per-user copy. If HAAI's KB is shared/curated, a read-only tool surface or permission gating is needed — a real control point their design skips.
2. **The central-admin path already exists in the component, unused.** `chroma-mcp --client-type http --host … --port …` connects to a self-hosted central Chroma server. AMD does not use it, but it means the "local" design could be re-pointed at a shared, admin-operated Chroma instance by changing one command line — a cheap escape hatch for a centrally maintained DB still served over MCP.

### Decision spectrum for HAAI (W1.8)

User-owned local DB ↔ centrally hosted MCP service, with the trade-off being freshness/ops burden vs. zero footprint — plus the write-permission question as a must-solve if the KB is shared.
