# AMD HPC Assistant — Remote RAG Deployment and Usage Path (Investigation)

| | |
| --- | --- |
| **Task** | PLAN.md W1.2 — Investigate AMD knowledge infrastructure (remote MCP focus) |
| **Date** | 17 December 2026 |
| **Reference** | [AMD HPC Assistant](https://github.com/silogen/hpc-assistant) (local clone: `AMD-hpc-assistant/`), [LUMI AIF Knowledge MCP Server docs](https://docs.lumi-supercomputer.eu/laif/software/agent-infrastructure/knowledge-mcp/) |
| **Companions** | [AMD-RAG.md](AMD-RAG.md), [AMD-RAG-DEPLOYMENT.md](AMD-RAG-DEPLOYMENT.md) |
| **Status** | Findings complete, including live probe of the production service; reuse decisions deferred to W1.6/W1.8 |

## Big picture

The remote deployment method in three steps:

1. The database and its retrieval tools are available only through an **MCP server hosted remotely by CSC** (LUMI AI Factory). The database itself is never exposed directly.
2. The researcher registers the MCP server URL in their agent's config — the **agent framework becomes the MCP client** (not the researcher). This works identically from a login node or a personal laptop.
3. The researcher works with their agent as normal; the **LLM decides when to call the retrieval tool**, steered by an instruction file that setup writes into the project.

Key architectural fact: AMD's repository contains only the **consumer side** of this deployment. The production side — ingestion, embedding, serving, updating, hosting — is CSC's service, described in one documentation page, exposing two tools.

## 1. What the service is (live-probed 17 Dec 2026)

Verified against the production endpoint with a manual MCP session (`initialize` → `tools/list` → `tools/call` over streamable HTTP):

| | |
| --- | --- |
| **URL** | `https://lumi-aif-agents.2.rahtiapp.fi/mcp` |
| **Server** | "LUMI AIF Server" v4.0.5 — Python/FastMCP on uvicorn |
| **Hosted on** | Rahti = CSC's OpenShift (Kubernetes) cloud, off-cluster |
| **Auth** | None — public, read-only |
| **Knowledge base** | LUMI Documentation (lumi-userguide) + the LUMI AI Guide, kept current by CSC |
| **Search** | Embedding model + vector search on the server host (semantic, not keyword) |

### Tools exposed (from live `tools/list`)

| Tool | Signature | What it does |
| --- | --- | --- |
| `retrieve_docs` | `query` (string, 1–100 chars, required), `k` (int, default 4, max 10) | "Search LUMI documentation and return the most relevant passages" |
| `get_service_status` | `query` ∈ `status` / `maintenance` / `incidents` | Live status from status.lumi.csc.fi — node availability, response time, outages (not RAG; live operational data as a companion tool) |

### Verified response shape

Live call `retrieve_docs(query="how to check my project billing units on LUMI", k=2)` returned chunks of this form:

```json
{
  "page_content": "Billing policy\n\nRunning jobs on the compute nodes ... use the following command:\n\nlumi-allocations\n...",
  "source": "https://github.com/Lumi-supercomputer/lumi-userguide/blob/31e6d50/docs/runjobs/lumi_env/billing.md",
  "score": 0.761
}
```

Notable: every chunk carries a `source` URL **pinned to a specific commit** of the docs repository — each passage is publicly citable, and the tracked commit implies CSC's ingestion follows the docs repo. This is stronger grounding than AMD's local ChromaDB mode, which stores only local file paths.

## 2. How a user uses it — three levels

### Level 1 — researcher using the AMD HPC Assistant (intended path)

The user does nothing knowledge-base-related. `hpc-assistant-init` (or `setup.sh`) writes the registration, and the launch path attaches the instructions:

- **OpenCode**: `opencode.json` gets `{"lumi-aif": {"type": "remote", "url": "https://lumi-aif-agents.2.rahtiapp.fi/mcp"}}` (`render_opencode_json`, `setup/config.sh:440-441`), plus `"instructions": ["AGENTS.md"]`.
- **Claude Code**: `claude mcp add --transport http lumi-aif https://…` (`register_claude_remote_mcp`, `setup/config.sh:631-642`); `launch.sh` additionally passes the same instructions via `--append-system-prompt` (`setup/launch.sh:50-73`).

One question's journey:

```text
[LUMI login node OR laptop]              [CSC Rahti cloud]           [LLM cloud]
agent (MCP client) ──HTTPS──► initialize + tools/list (at session start)
       │
user asks ──► LLM emits retrieve_docs("billing units", k=4)
       │
       └──HTTPS POST──► FastMCP server: embeds query, vector-search,
                        returns top-k chunks + source URLs + scores
       │
LLM reads chunks ──► grounded answer in the TUI
```

### Level 2 — any MCP client, no AMD assistant

Because the service is just a public URL, a researcher can register it in VS Code Copilot, Claude web/desktop connectors, Cursor, or any OpenCode project — CSC's documentation lists these paths explicitly. The remote knowledge base is **agent-agnostic infrastructure, fully decoupled from AMD's stack**.

### Level 3 — direct calls, no agent

A human can query it from a shell (documented by CSC; equivalent verified via curl):

```bash
pip install fastmcp
fastmcp call https://lumi-aif-agents.2.rahtiapp.fi/mcp \
    retrieve_docs 'query=how to use pytorch on lumi' 'k=2'
```

## 3. Are instruction files required?

**Strictly: no. Practically: AMD always writes one, and it is what makes retrieval consistent.**

The MCP registration alone gives the agent the capability: at session start the framework fetches the tool list, so the LLM sees `retrieve_docs` and its description and may call it on its own — but whether and when is model-dependent. AMD's setup therefore always writes an instruction file into the project; this prompt is the entire "RAG orchestration" (no code decides when to retrieve):

| Framework | Instruction file | Mechanism |
| --- | --- | --- |
| OpenCode | `AGENTS.md` in the project | `opencode.json` points at it: `"instructions": ["AGENTS.md"]` |
| Claude Code | `CLAUDE.md` in the project | Picked up automatically; `launch.sh` also passes the same text via `--append-system-prompt` |

Rendered per KB backend (`prepare_system_prompt_vars`, `setup/config.sh:391-400`) from `setup/templates/system-prompt.md`:

```markdown
## Task Priority
1. **Use skills** — list `skills/` and read the matching `SKILL.md` files.
2. **Query the knowledge base** — use the `retrieve_docs` tool from the `lumi-aif`
   MCP server (LUMI AI Factory MCP — LUMI Docs + LUMI AI Guide, managed by CSC)
   for site-specific documentation not covered by skills.
3. **Use other MCP tools** — if applicable.
4. **General knowledge** — only as a last resort; clearly state it is not site-specific.
```

Division of labor:

| Piece | Required? | Role |
| --- | --- | --- |
| MCP server registration (URL in agent config) | **Required** | Gives the agent the *capability* — the tools exist |
| Instruction file (`AGENTS.md`/`CLAUDE.md`) | Optional, always written | Gives the agent the *policy* — when to query, with what priority, and to admit when answering from general knowledge |
| Skills files | Optional (separate concern) | Ranked above the KB in the priority order — the KB answers what skills don't cover |

## 4. Properties of the remote mode

| Property | Why |
| --- | --- |
| **Zero cluster footprint** | No data, no containers, no processes on LUMI except the agent TUI itself |
| **Always fresh** | CSC re-ingests as docs change (commit-pinned sources) — no user action ever |
| **Citable** | Every chunk carries a public source URL |
| **Works anywhere** | Login node, laptop, home — outbound HTTPS, so NAT/firewalls don't matter |
| **One service, all users** | Multi-tenant by design; shared cost instead of N per-user DB builds |
| **No user control** | Content, embedding model, ranking, freshness are all CSC's choices; if the service is down, everyone's RAG is down |

## 5. Relevance to HAAI

- **Role clarity for W1.8:** AMD's repository demonstrates the *consumer* side (one URL registration + one instruction file). For HAAI on the test cluster, we would be building the *producer* side — the role CSC plays: a centrally hosted MCP knowledge service over our cluster's documentation. CSC's example shows the producer side is small (a FastMCP service with two tools), not a large RAG platform.
- **Pluggability mechanism:** in remote mode, cluster-specificity lives entirely in *which URL the client registers* — nothing is installed on the cluster. This matches HAAI's "pluggable cluster-specific document sources" requirement.
- **Docs + live data bundling:** pairing `retrieve_docs` (static knowledge) with `get_service_status` (live operational data) behind one MCP endpoint is a pattern worth considering for HAAI's knowledge service.
- **Grounding pattern:** commit-pinned source URLs in tool results give the agent citable evidence — stronger than local file paths, and a natural place for HAAI's "cite your sources / don't answer beyond the KB" guardrails.
