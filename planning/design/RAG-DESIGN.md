# HAAI — RAG Infrastructure Design (PoC 1)

| Item | Record |
| --- | --- |
| Status | Approved architectural baseline and acceptance criteria; implementation status tracked in [PROGRESS.md](../../PROGRESS.md) |
| Design review | 17 December 2026 |
| Scope | HAAI Layer 1 — knowledge infrastructure (RAG and MCP exposure) |
| Roadmap | [PLAN.md](../../PLAN.md), particularly W1.8–W1.11 and W2.1 |
| Product context | [IDEA.md](../../IDEA.md) |
| Authority | Source of truth for RAG PoC 1 implementation and subsequent TASK specifications; [RAG-LOCK-DESIGN.md](RAG-LOCK-DESIGN.md) governs detailed lock management (19 December 2026); [RAG-DASHBOARD-DESIGN.md](RAG-DASHBOARD-DESIGN.md) governs the optional administrator observability dashboard |

This document consolidates the decisions made during the project lead's interactive RAG design review (D1–D5, questions 1–16, and the ten acceptance criteria approved in question 17). It is a design specification, not a report of completed implementation. Examples illustrate the agreed architecture; exact filenames, configuration keys, dependency versions and internal algorithms that were not finalized remain implementation details. Do not treat illustrative values as measured or optimized results.

## Contents

1. [Objective and scope](#1-objective-and-scope)
2. [Reference implementation and reuse](#2-reference-implementation-and-reuse)
3. [System architecture](#3-system-architecture)
4. [D1 — Knowledge organization](#4-d1--knowledge-organization)
5. [D2 — Ingestion, embedding and storage](#5-d2--ingestion-embedding-and-storage)
6. [D3 — Retrieval pipeline](#6-d3--retrieval-pipeline)
7. [D4 — MCP interface and administrative boundaries](#7-d4--mcp-interface-and-administrative-boundaries)
8. [D5 — Hosting and deployment](#8-d5--hosting-and-deployment)
9. [Configuration and operational interfaces](#9-configuration-and-operational-interfaces)
10. [Acceptance criteria](#10-acceptance-criteria)
11. [Deferred scope and unresolved details](#11-deferred-scope-and-unresolved-details)
12. [Decision register](#12-decision-register)

## 1. Objective and scope

HAAI is a modular, extensible, cluster-agnostic agentic administration infrastructure. Layer 1 provides three reusable capabilities: knowledge (RAG), skills and software tools. The RAG subsystem is the first implementation priority; skills and operational tools will be designed and implemented separately.

The objective is to implement **reusable RAG infrastructure rather than a single multi-cluster knowledge base**. An administrator should be able to take the same software, provide a cluster-specific document bundle and configuration, generate a persistent vector database and expose retrieval through a remotely accessible MCP server.

A researcher should be able to use an agent harness (initially OpenCode) on their local computer without installing or building a personal knowledge database on an HPC login node. The consuming agent uses the remote knowledge service as a tool and handles reasoning, context augmentation and answer generation itself. SSH-based cluster operations are a separate path and are outside this subsystem.

### Design principles

- **Cluster-agnostic:** no hardcoded GAAS, Wildfly or test-cluster assumptions in the reusable code.
- **Plug-and-play:** a new cluster supplies its own knowledge bundle and configuration to the same infrastructure.
- **Independent deployments:** each cluster-specific RAG instance owns its database, indexing state, configuration and MCP process.
- **Application independence:** different compatible agent harnesses can use the same knowledge service.
- **Admin-controlled:** administrators own documents, configuration, ingestion, synchronization and service lifecycle. Researchers consume retrieval only.
- **Reuse before building:** borrow AMD's proven architectural pattern and available implementation components; write HAAI-specific glue only where needed.
- **Extensible, not prematurely generalized:** support one baseline software stack in PoC 1, with separable responsibilities and configuration that can accommodate additional implementations later.
- **Evidence-based improvement:** establish a working baseline first; use subsequent benchmarking and HPCC feedback to justify improvements.

### PoC boundary

In scope: document loading, chunking, embedding, persistent storage and indexing, manual incremental synchronization, administrator configuration and CLI, semantic retrieval, structured results, remote read-only MCP exposure, and a native user-level deployment on the test cluster (subject to policy).

RAG-06 additionally includes an optional, separate read-only administrator dashboard governed by [RAG-DASHBOARD-DESIGN.md](RAG-DASHBOARD-DESIGN.md). The CLI remains the sole administrator control interface; the dashboard does not alter RAG core logic, the MCP tool surface or lock policy.

Out of scope: Skills Library, operational HPC tools, support harness design beyond basic client integration, a separate generator, self-improvement, advanced retrieval optimization, production-grade deployment, automated updates, and application-level authentication.

## 2. Reference implementation and reuse

Reference investigation:
- [AMD-RAG.md](../investigation/AMD-RAG.md)
- [AMD-RAG-DEPLOYMENT.md](../investigation/AMD-RAG-DEPLOYMENT.md)
- [AMD HPC Assistant repository](https://github.com/silogen/hpc-assistant)
- [AMD ingestion script](https://github.com/silogen/hpc-assistant/blob/main/setup/build_db.py)
- [AMD ingestion Dockerfile](https://github.com/silogen/hpc-assistant/blob/main/setup/dockerfiles/build-db.dockerfile)
- [AMD Chroma-MCP Dockerfile](https://github.com/silogen/hpc-assistant/blob/main/setup/dockerfiles/chroma-mcp.dockerfile)
- [AMD deployment/configuration script](https://github.com/silogen/hpc-assistant/blob/main/setup/config.sh)
- [Official Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk)

AMD exposes knowledge retrieval as MCP tools consumed by an existing agent, rather than deploying a separate RAG-specific LLM. Its Frontier-style local deployment builds an individual ChromaDB snapshot using LangChain document loading/splitting and Chroma's embedding function. Chroma-MCP exposes retrieval through a local process. Its LUMI-style deployment registers an external CSC-operated knowledge MCP service over HTTPS; CSC's actual retrieval/backend implementation is not established by the reference repository.

**HAAI adopts the Frontier implementation stack and the LUMI remote-access topology.** These are independent design decisions. The embedding, ingestion, database and search mechanisms need not change simply because the MCP client runs remotely.

| Component | Reference | HAAI PoC 1 decision |
| --- | --- | --- |
| Language | Python | Reuse |
| Loading/parsing | LangChain loaders | Reuse; extend loader selection for mixed formats |
| Chunking | RecursiveCharacterTextSplitter | Reuse |
| Embedding | Chroma default MiniLM | Reuse baseline |
| Storage | ChromaDB PersistentClient | Reuse |
| Ingestion | setup/build_db.py | Adapt to HAAI bundles, configuration and maintenance |
| Retrieval | Chroma similarity search | Reuse query API |
| MCP | chroma-mcp | Replace wrapper with thin HAAI-owned server using Python MCP SDK |
| Integration | AMD Bash setup and agent configuration | Adapt concepts; do not copy deployment assumptions |
| Maintenance | Local snapshot | Implement manual incremental sync, rebuild and validation |
| Packaging | Docker/Singularity | Native Python for PoC; containerization deferred |
| Generator | Existing agent's LLM | Leave to consuming agent |

AMD's reviewed source is MIT-licensed; retain required copyright and license notices when reusing its code. Review applicable dependency licenses during implementation. Exact dependency compatibility and selected versions must be tested; this design does not establish runtime compatibility.

AskALCF self-improvement is deferred; its evaluation and operational knowledge patterns may be revisited after the baseline. This is a prioritization decision, not a claim that all AskALCF functionality is self-improvement.

## 3. System architecture

### 3.1 Logical components

```mermaid
flowchart TD
    Agent["Researcher laptop: agent harness + MCP client"]
    MCP["HAAI MCP server: retrieve_docs(query)"]
    R["Retrieval pipeline: query embedding + semantic search"]
    DB[("Persistent ChromaDB: chunks, embeddings, metadata")]
    I["Ingestion pipeline: load, chunk, embed, index"]
    B["Cluster knowledge bundle: documents + configuration"]
    A["Admin CLI: build / sync / rebuild / status / lock management"]
    M["Indexing manifest and build configuration"]
    Agent <-->|Streamable HTTP| MCP
    MCP <--> R
    R <--> DB
    B --> I
    A --> I
    I --> DB
    I <--> M
```

The diagram represents logical dependencies, not simultaneous access. The MCP server is stopped during database maintenance. The admin CLI and server are independent processes.

| Component | Responsibility |
| --- | --- |
| Knowledge bundle | Supplies authoritative cluster-specific documents and optional configuration overrides |
| Ingestion pipeline | Loads and splits documents, generates embeddings and creates/maintains the searchable store |
| Persistent store | Stores vectors, original chunks, associated metadata and indexing structures |
| Indexing manifest | Tracks document identity, content hashes, associated chunk IDs and indexing configuration |
| Retrieval pipeline | Embeds the query, executes semantic search using administrative settings and formats results |
| MCP server | Presents a stable query-only interface to consuming agent applications |
| Admin CLI | Provides manually invoked maintenance, status, lock diagnostics and administrator-controlled lock recovery |
| Consuming agent | Determines when to retrieve, calls the tool, incorporates evidence and produces answers |

No dedicated LLM or agent orchestration layer is needed inside the RAG subsystem for PoC 1. Conventional software coordinates the ingestion and retrieval pipelines. The pretrained embedding model is invoked as a component, not as an autonomous agent. MCP is the interface to retrieval, not the database itself.

### 3.2 Runtime retrieval flow

1. A researcher asks a question through their locally running agent.
2. The agent decides to consult the knowledge service and calls the MCP tool with a search query.
3. The agent harness sends the MCP request to the selected cluster's server.
4. The server validates the query and invokes the retrieval pipeline using that instance's admin-defined settings.
5. Chroma generates the query embedding in the same embedding space as the stored chunks and performs semantic similarity search.
6. The retrieval pipeline returns original text chunks and associated metadata, not reconstructed embeddings.
7. The MCP server returns structured tool results to the client.
8. The consuming harness incorporates those results into the LLM's context; the agent interprets the evidence and generates the answer or requests additional retrieval.

The service never has to know the consumer's LLM provider, the user's original prompt template, or how the agent accesses HPC resources.

### 3.3 Ingestion flow

1. Administrator prepares the bundle and configuration.
2. Administrator explicitly invokes the appropriate ingestion command with the MCP server stopped.
3. Pipeline loads and validates configuration and discovers supported documents.
4. For incremental updates, compare the current corpus against persisted indexing state.
5. Load and parse documents requiring indexing; split into text chunks.
6. Generate embeddings using the baseline model and persist chunks, embeddings, IDs and metadata.
7. Synchronize the manifest and database, validate the resulting state and report success or failure.
8. Administrator launches or restarts the MCP server after successful validation.

## 4. D1 — Knowledge organization

### D1.1 Independent cluster-specific RAG instances

One authoritative source repository supplies the reusable implementation. Each deployment is generated from its own knowledge bundle. Do not implement a mandatory shared multi-cluster database or a hardcoded collection registry.

Examples:

```text
HAAI software + GAAS bundle    -> GAAS-RAG    -> GAAS database + MCP
HAAI software + Wildfly bundle -> Wildfly-RAG -> Wildfly database + MCP
HAAI software + Test bundle    -> Test-RAG    -> Test database + MCP
```

The software can use an internal Chroma collection as appropriate; it does not require cross-cluster collections or multi-database retrieval. Each instance is independently maintained. The selected MCP endpoint determines the knowledge corpus being searched.

### D1.2 Documents plus configuration

A knowledge bundle consists of documents and optional administrator configuration overrides. Infrastructure-level defaults allow a simple document-only setup; an explicit configuration enables customization of supported settings.

Conceptual layout (not a frozen directory contract):

```text
gaas-rag/
  config.yaml
  docs/
    user_guide.pdf
    slurm.md
    storage.txt
    onboarding.docx
  chroma_data/       # generated persistent state
  manifest.json      # generated indexing state
```

Keep reusable source code separate from deployment-specific data and generated database files. The configuration determines the corpus and processing parameters; no site-specific code changes should be needed to add a cluster.

### D1.3 Self-contained documents

Each cluster's bundle includes everything the administrator considers relevant, including general HPC guidance if needed. A mandatory shared general-HPC corpus or separate general-HPC database is explicitly rejected.

Duplication of general documentation between clusters is acceptable in exchange for clear ownership, isolation, simple deployment and independent maintenance. Each cluster team can update its own corpus without affecting another cluster.

## 5. D2 — Ingestion, embedding and storage

### D2.1 Baseline stack

Use Python, LangChain loaders, LangChain RecursiveCharacterTextSplitter and persistent ChromaDB with its default MiniLM embedding function as the first baseline. Adapt AMD's build_db.py rather than inventing vector search or embedding algorithms.

AMD's script accepts a directory, glob and one loader type per invocation. HAAI must extend the orchestration to support a mixed-format document bundle in one build/sync workflow.

Initial document formats discussed: TXT, Markdown, RST, PDF and DOCX. Select suitable existing loaders; actual parser behaviour and format compatibility must be verified. The exact parser class for additional formats is not a locked design decision.

Persist each indexed chunk's original text, embedding, identifier and source metadata. Preserve source filename/path and page or other location metadata where available. Do not fabricate unavailable source locations.

### D2.2 Incremental indexing

Incremental indexing is in PoC 1, not deferred. Use document content hashing (e.g. SHA-256) and a persistent indexing manifest to detect changes and associate documents with stored chunks. The precise manifest serialization and ID strategy are implementation details, but the document-to-chunk relationship must be reliable.

| Current state compared with manifest | Required action |
| --- | --- |
| Initial build | Index all documents |
| New document | Load, chunk, embed, insert and record its state |
| Modified document | Replace its previous chunks and update its manifest entry |
| Deleted document | Remove all associated chunks and remove its manifest entry |
| Unchanged document | Skip processing and preserve existing embeddings |
| Embedding model changed | Full database rebuild; do not mix incompatible embeddings |
| Chunking size, overlap or strategy changed | Reindex affected documents; do not silently retain incompatible chunking |
| Update fails | Report failure and preserve the last valid knowledge state |

Example conceptual manifest:

| Document | Content hash (illustrative) | Associated chunks |
| --- | --- | --- |
| slurm.md | a8f29c… | slurm_001–025 |
| storage.pdf | b7d42a… | storage_001–040 |
| onboarding.txt | c9e13b… | onboarding_001–008 |

Store the effective ingestion configuration alongside indexing state so changes affecting embedding or chunk compatibility can be detected. A successful sync must leave the corpus, vector database and manifest mutually consistent.

Retain a full-rebuild operation for recovery and incompatible configuration changes. The exact implementation of safe updates (e.g. staging or rollback) is not yet selected. It must satisfy the agreed failure-preservation requirement; simply logging an error after corrupting the live index is insufficient.

### D2.3 Manual maintenance trigger

All database mutations are explicitly triggered by the administrator. Editing files does not itself trigger indexing.

The synchronization logic automatically identifies additions, modifications and deletions when invoked, but there is no automatic scheduler, file watcher, self-improvement loop or user-agent-triggered maintenance. Keep synchronization independently callable so these trigger mechanisms can be added later if required.

### D2.4 Extensible configuration with one baseline implementation

Expose supported settings through administrator configuration. Infrastructure defaults are inherited unless overridden by a bundle. Explicitly identify the chunking strategy and embedding model so more supported implementations can be introduced later, without requiring multiple backends in PoC 1.

| Setting | Initial baseline/default discussed | Notes |
| --- | --- | --- |
| Supported document formats | TXT, MD, RST, PDF, DOCX | Extend AMD's format coverage |
| Chunking strategy | Recursive character splitting | Only supported strategy initially |
| Chunk size | 1000 characters | AMD baseline, not tokens |
| Chunk overlap | 200 characters | AMD baseline |
| Embedding model | Chroma default MiniLM | Only supported baseline initially |
| Batch size | 200 chunks | AMD baseline |
| Storage backend | ChromaDB persistent storage | Only supported implementation initially |

Reject invalid settings and unsupported component selections with clear errors; do not silently fall back to different implementations. The same embedding model must be used for indexing and query embedding.

These numerical values are starting points, not benchmark-optimized settings. Preserve modular boundaries to permit future changes without building a generic multi-backend plugin framework now.

## 6. D3 — Retrieval pipeline

### D3.1 Semantic search only

Use AMD's baseline semantic vector retrieval through ChromaDB's query API. Embed incoming text queries using the same embedding function as ingestion, then retrieve the nearest stored chunks according to the configured/default distance metric.

Do not implement hybrid search, keyword ranking, reranking or advanced query rewriting in PoC 1. These may be useful for technical identifiers, exact error strings and command flags, but their value should be established through post-PoC evaluation.

Basic functional relevance tests remain mandatory. Advanced quality benchmarking is deferred, not all verification.

### D3.2 Administrator-controlled retrieval parameters

The administrator controls retrieval settings, including strategy and Top-K. A distance threshold may be supported, disabled by default until there is evidence for a meaningful threshold.

The agent supplies the query only. It must not be able to override K, threshold, backend, collection, embedding model or other infrastructure settings. It can issue more searches or reformulate its query when necessary.

Initial illustrative Top-K is 5. The actual distance metric must be consistent with the backend and documented; distance is not a calibrated relevance probability. Retrieval-only setting changes do not inherently require re-embedding.

### D3.3 Structured retrieval result

Return original document chunks plus metadata, without generating a summary or answer on the service side.

Illustrative response:

```json
{
  "results": [
    {
      "text": "Request GPU resources using --gres=gpu:N.",
      "source": "docs/slurm_guide.pdf",
      "page": 12,
      "chunk_id": "slurm_042",
      "distance": 0.18
    }
  ]
}
```

| Field | Meaning |
| --- | --- |
| text | Original chunk for grounding the consuming LLM |
| source | Source attribution and traceability |
| page | Original document page, where available |
| chunk_id | Stable identification for debugging and evaluation |
| distance | Backend distance under the relevant metric |

The example content, ID, page and distance are illustrative. Source metadata should reflect the actual document and loader output. The final encoding of optional metadata and error responses can be determined during implementation.

The agent owns interpretation, answer synthesis and use of source references. The RAG server remains a retrieval service, not a conversational application.

## 7. D4 — MCP interface and administrative boundaries

### D4.1 Thin HAAI-owned MCP wrapper

Implement the server using the official Python MCP SDK (FastMCP is the discussed implementation approach). Use Streamable HTTP for remote access.

The agreed agent-facing tool contract is:

```python
retrieve_docs(query: str)
```

Conceptually:

```python
@mcp.tool()
def retrieve_docs(query: str):
    return retrieval_pipeline.search(query)
```

The MCP SDK handles protocol/transport. HAAI defines the tool schema, validates inputs, calls the retrieval pipeline and returns structured results.

Do not directly expose AMD's general-purpose chroma-mcp tool surface. It exposes operations beyond our intended permissions, including database writes/deletes. A HAAI-owned wrapper provides a stable backend-independent interface and avoids exposing database administration to researchers.

A future replacement of ChromaDB or retrieval strategy should not require a change to the agent-facing contract. The wrapper does not implement its own similarity search algorithms.

### D4.2 Separate management and retrieval interfaces

| Capability | Admin CLI / host access | Researcher MCP |
| --- | --- | --- |
| Configure bundle and service | Yes | No |
| Build database | Yes | No |
| Incrementally sync | Yes | No |
| Rebuild database | Yes | No |
| Inspect maintenance status and lock diagnostics | Yes | No |
| Explicit stale-lock recovery | Yes | No |
| Retrieve knowledge | Available through service | Yes |
| Modify or delete indexed data | Via authorized maintenance | No |

The management plane and data plane are separate. The MCP tool set must be read-only by construction, not merely restricted by a prompt asking the agent not to modify data. Administrator operations are executed through a CLI on the host (including via SSH when appropriate); no administrative MCP tools are part of this PoC.

### D4.3 Authentication deferred

No application-level authentication, tokens, institutional SSO or role-based authorization are required for PoC 1. The service exposes retrieval to intended test clients.

This is a limited test deployment, not approval for an unrestricted public service. Use an approved test environment and only documents authorized for all intended consumers. Prefer restricted connectivity or an SSH tunnel if necessary; read-only retrieval does not protect confidential documents from disclosure.

Keep future authentication/access policy independent of the core ingestion and retrieval logic. Production access control is to be designed after the PoC and HPCC feedback.

## 8. D5 — Hosting and deployment

### D5.1 Native deployment on the test cluster

Initial target: the existing test cluster login node, using the project lead's normal account and user-level permissions. The Python codebase, document bundle, persistent ChromaDB and MCP server process can reside there, subject to host policy and technical feasibility.

Use a native Python environment (e.g. a virtual environment with pinned dependencies). Containerization is optional in the longer term and explicitly deferred for the first PoC. A container packages the execution environment; it is not a requirement of MCP or of the knowledge-bundle architecture.

The RAG core does not need to interact with Slurm or live HPC operations and therefore is not inherently tied to a login node. A dedicated service node, external VM or container platform can host the same software later.

```text
Researcher laptop                      Test cluster login node
+-------------------+                  +-------------------------+
| OpenCode          |  Streamable HTTP | HAAI MCP server         |
| MCP client        | <--------------> | Retrieval + ChromaDB    |
| Agent / LLM calls |                  | Admin CLI + ingestion   |
+-------------------+                  | Bundle + manifest       |
                                       +-------------------------+
```

The separate LLM inference endpoint and SSH-based operational tools are omitted. Only the lightweight knowledge service and its manually triggered ingestion run on the test host, not the researcher's entire agent harness.

**Pre-deployment checks (not yet verified):**

- User-level Python installation and dependencies are available.
- Persistent user server processes and ingestion/query workload are permitted by login-node policy.
- CPU/memory and storage usage are acceptable.
- Persistent database filesystem is suitable for ChromaDB.
- The client can reach the endpoint using an approved network path; SSH forwarding is permitted if required.
- The server can be started and stopped safely with normal user privileges.

If any condition fails, report it and review the hosting plan rather than circumventing restrictions or changing the architecture unilaterally.

For a private demonstration, an illustrative SSH tunnel is:

```bash
ssh -N -L 8000:127.0.0.1:8000 user@test-cluster
```

With the server bound to loopback on that host, a local client could connect to http://localhost:8000/mcp. Hostname, port, path and connectivity are examples, not confirmed environment settings. Direct access is also possible if approved. Do not expose an unauthenticated service on an unrestricted public interface.

### D5.2 Separate processes and maintenance downtime

Normal operation: MCP server is a long-running process serving retrieval; the ingestion process is inactive.

Maintenance:
1. Administrator stops the MCP server.
2. Administrator modifies documents, configuration or code as required.
3. Administrator runs sync or rebuild if indexing is affected.
4. Administrator validates the database, manifest and configuration.
5. Administrator restarts the MCP server only with a valid knowledge state.

Brief service downtime is acceptable. No concurrent mutation while the MCP server uses the same database, hot reload, zero-downtime deployment or automatic service supervision is required for PoC 1. Serving and mutating maintenance operations automatically acquire the same exclusive per-bundle lock for their entire lifetime and release their own lock on normal completion, graceful shutdown or handled failure. Conflicting acquisition must be refused whenever a lock exists, regardless of age or diagnostic state. Stale-lock diagnosis is read-only; recovery is explicitly administrator-controlled, with no automatic expiration or eviction. See [RAG-LOCK-DESIGN.md](RAG-LOCK-DESIGN.md) for the approved detailed lifecycle, diagnostic and recovery requirements.

For software-only changes that do not affect indexing compatibility, a database rebuild is not intrinsically required. Failed maintenance must be reported and must not silently destroy the last valid database.

### D5.3 One source repository, independent deployment instances

Support both physical installation topologies naturally. Do not create a separate code repository per cluster.

**Separate hosts:**

```text
                  One HPCC-AAI repository
                       /           \
                  clone             clone
                    /                 \
           GAAS host                 Wildfly host
           HAAI installation         HAAI installation
           GAAS bundle + DB          Wildfly bundle + DB
           GAAS MCP process          Wildfly MCP process
```

Both hosts clone the same source and install dependencies independently. They can be updated independently.

**Shared service host (future alternative):**

```text
              One HPCC-AAI repository
                         |
                    clone once
                         |
            Shared HAAI software installation
                 /                     \
        GAAS instance              Wildfly instance
        GAAS bundle + DB           Wildfly bundle + DB
        MCP endpoint A             MCP endpoint B
```

Each process selects its bundle, database and endpoint through deployment configuration. A shared host does not imply shared data, a shared vector database, or a unified MCP endpoint.

The software should support either topology without code modification. There is no need for a multi-cluster orchestration service. The initial deployment uses one test-cluster instance; a second sample bundle/instance demonstrates independent plug-and-play operation, not validated deployment on two actual production clusters.

## 9. Configuration and operational interfaces

### 9.1 Configuration ownership and example

The reusable software provides defaults. **Each RAG instance uses one optional, administrator-owned configuration file (e.g. `config.yaml`) as the unified configuration for documents, storage, ingestion/embedding and retrieval.** Components read their relevant sections from this same file; unspecified settings inherit infrastructure defaults. A document-only bundle works without a configuration file. Do not require separate ingestion, database or retrieval configuration files. Add service/endpoint settings in a dedicated section of the same file when implementing RAG-05, as needed. Exact schema and file layout remain to be finalized during implementation.

Illustrative composite configuration from the design discussion:

```yaml
name: gaas

documents:
  directory: ./docs
  formats: [txt, md, rst, pdf, docx]

storage:
  directory: ./chroma_data
  backend: chromadb

ingestion:
  chunking:
    strategy: recursive_character
    size: 1000
    overlap: 200
  embedding:
    model: default_minilm
  batch_size: 200

retrieval:
  strategy: semantic
  top_k: 5
  distance_threshold: null
```

The configuration above illustrates the agreed capabilities, defaults and division of ownership; the exact keys are not a frozen public API.

| Configuration category | Effect of change |
| --- | --- |
| Ingestion/model settings | May require reindexing or full rebuild; detect incompatibility |
| Retrieval settings | Apply through configured retrieval pipeline; generally no re-embedding required |
| Deployment settings | May require service restart or change of host/network path |

### 9.2 Proposed administrative command interface

Command names are illustrative; the capabilities and their separation are required.

```bash
haai-rag build --bundle ./test-cluster
haai-rag sync --bundle ./test-cluster
haai-rag rebuild --bundle ./test-cluster
haai-rag status --bundle ./test-cluster
haai-rag check-lock --bundle ./test-cluster
haai-rag release-lock --bundle ./test-cluster
haai-rag serve --bundle ./test-cluster
```

| Operation | Intended semantics |
| --- | --- |
| build | Initialize persistent knowledge state from a bundle |
| sync | Incrementally reconcile the database and manifest with current documents |
| rebuild | Regenerate the index for recovery or incompatible ingestion changes |
| status | Report indexing/maintenance state, including current lock diagnosis |
| check-lock | Inspect lock and report owner/state; read-only, with structured output reused by the dashboard |
| release-lock | Explicit administrator recovery of a verified idle bundle; never remove a verified active owner's lock |
| serve | Launch the independently running query-only MCP server |

Stopping/restarting the server is an administrative host operation. A service invocation should not silently perform an automatic ingestion, maintenance or stale-lock recovery action. The CLI reports lock status during service and maintenance operations, using the reusable diagnostic interface specified in [RAG-LOCK-DESIGN.md](RAG-LOCK-DESIGN.md).

Example of independently launching two instances on the same host (future topology demonstration):

```bash
haai-rag serve --bundle ./gaas --port 8001
haai-rag serve --bundle ./wildfly --port 8002
```

Only the endpoint and bundle differ. These are proposed CLI syntax and illustrative ports.

### 9.3 Client integration

Register the selected remote MCP endpoint in the local agent harness configuration (OpenCode first). The client discovers the query tool and sends its tool calls over the MCP transport. The server exposes the tool contract in section 7 and returns the structured results in section 6.

Agent instructions may encourage querying authoritative cluster knowledge before relying on general knowledge; these belong to the consuming application/harness, not to the RAG service. Exact OpenCode configuration syntax must match the installed client version and be demonstrated by AC6.

## 10. Acceptance criteria

All ten criteria were approved by the project lead. They define completion of the RAG PoC; none is marked as passed until implementation evidence exists.

| ID | Capability | Required verification |
| --- | --- | --- |
| AC1 | Initial ingestion | Successfully index a mixed-format document bundle. Show that documents become stored, searchable chunks with metadata. |
| AC2 | Persistent storage | Stop and restart the relevant process(es); verify indexed data remains available without rebuilding it. |
| AC3 | Incremental indexing | Add, modify, delete and leave documents unchanged; verify only affected documents are processed, old/deleted chunks are gone, unchanged embeddings are preserved and manifest agrees with the index. |
| AC4 | Configuration | Demonstrate administrator override of supported defaults and rejection of invalid/unsupported settings. Verify ingestion compatibility rules rather than mixing incompatible embeddings or chunks. |
| AC5 | Retrieval | Use representative queries against known documents; return relevant original chunks and structured metadata, including source and chunk ID, and distance/page where applicable. |
| AC6 | MCP integration | Demonstrate OpenCode on the local computer calling the remotely hosted server and receiving usable knowledge results. Document the tested network path. |
| AC7 | Administrative control | Inspect the advertised MCP tools and confirm no database mutation or configuration tools are exposed; the query-only contract does not allow runtime parameter overrides. |
| AC8 | Plug-and-play | Deploy a second independent RAG instance using a different sample knowledge bundle without changing core code. Verify distinct corpora/databases/configurations and no unintended cross-instance retrieval. |
| AC9 | Maintenance | Demonstrate stop, update and restart. Verify safe failure handling, preservation of the last valid knowledge state and prevention of conflicting database maintenance while serving, including fail-closed lock handling, read-only diagnosis and explicit safe administrator recovery per [RAG-LOCK-DESIGN.md](RAG-LOCK-DESIGN.md). |
| AC10 | Reproducibility | Provide setup, configuration, build/sync/rebuild/status, lock inspection/recovery and serving/client-connection instructions sufficient to reproduce the demonstrated deployment. |

Verification should distinguish unit/component behaviour, integrated behaviour, actual test-cluster evidence and any simulated portability checks. Do not infer production scalability, cross-cluster compatibility or optimized retrieval quality from a small demonstration. Record failures and limitations explicitly.

## 11. Deferred scope and unresolved details

### Explicitly deferred until after PoC 1

| Feature | Rationale |
| --- | --- |
| Additional embedding models, chunking strategies and database backends | Establish AMD-derived baseline first |
| Hybrid search, reranking and advanced retrieval optimization | Evaluate actual deficiencies before changing mechanisms |
| Advanced benchmark/quality evaluation | Project lead intends to investigate after baseline; functional testing remains in scope |
| Scheduled sync and file watchers | All updates manually triggered by admins for now |
| Self-improvement and automatic knowledge curation | Not necessary for initial HAAI baseline |
| Application-level authentication/authorization, SSO and agent-assisted admin tools | Revisit with HPCC feedback; restricted test scope |
| Containers, dedicated service hosting, production supervision and orchestration | Defer until environment and team requirements are known |
| Concurrent maintenance / zero-downtime updates | Explicit maintenance interruption is acceptable |
| Automatic stale-lock recovery | Administrator-controlled intervention is safer for PoC 1; revisit only if operational evidence justifies it |
| Automatic cluster-restart hooks and persistent monitoring | Require separate deployment authorization and hosting decisions |
| Shared general HPC corpus or centralized multi-cluster database | Not the selected architecture; independent bundles and databases |
| Other Layer 1 capabilities and application-specific orchestration | Separate HAAI workstreams |

### Unresolved implementation details (not additional approved features)

- Exact repository/package layout, final CLI syntax and configuration schema; to be established during implementation preparation.
- Exact dependency versions, compatibility of LangChain/Chroma/MCP SDK, additional format loaders and packaging of embedding-model dependencies.
- Manifest serialization, document/chunk identity scheme and safe synchronization/rollback mechanism satisfying D2.2 and AC9.
- Exact distance metric, validation rules and optional metadata/error representation; keep agreed semantics.
- Test cluster permissions, resources, filesystem suitability, permitted endpoint/binding and network path.
- Exact service start/stop implementation and lock diagnostic/recovery mechanics within the approved [RAG-LOCK-DESIGN.md](RAG-LOCK-DESIGN.md) policy.
- Lightweight administrator dashboard scope approved for RAG-06 in [RAG-DASHBOARD-DESIGN.md](RAG-DASHBOARD-DESIGN.md); implementation and verification tracked separately from the original AC1–AC10. The dashboard only observes; all administrator controls remain CLI-only.
- Actual content of the test bundle and functional test fixtures.
- Actual deployment, quality and performance measurements.

These items must be resolved without violating the approved architecture. Escalate consequential changes to the project lead, rather than treating them as discretionary coding decisions.

## 12. Decision register

| Review ID | Question | Final decision |
| --- | --- | --- |
| D1.1 / Q1 | Knowledge separation | Independent cluster-specific RAG instances using reusable infrastructure |
| D1.2 / Q2 | Bundle structure | Documents plus one optional unified per-instance configuration file; infrastructure defaults (clarified 18 December 2026) |
| D1.3 / Q3 | General knowledge | Self-contained corpus per cluster, duplication accepted |
| D2.1 / Q4 | Core technology | Reuse AMD's LangChain + ChromaDB stack, adapt for remote deployment |
| D2.2 / Q5 | Database updates | Incremental indexing plus full rebuild |
| D2.3 / Q6 | Update triggers | Manual admin-only triggers |
| D2.4 / Q7 | Parameter exposure | Extensible configuration, only baseline implementations initially |
| D3.1 / Q8 | Search method | Semantic vector search; advanced retrieval deferred |
| D3.2 / Q9 | Retrieval tuning | Administrator only; query-only tool input |
| D3.3 / Q10 | Output | Structured original chunks with metadata; no server-side generation |
| D4.1 / Q11 | MCP implementation | Thin HAAI wrapper using official Python SDK, Streamable HTTP |
| D4.2 / Q12 | Management interface | Separate administrator CLI; query-only MCP |
| D4.3 / Q13 | Authentication | Defer application authentication, bounded test deployment |
| D5.1 / Q14 | Hosting/packaging | Native Python on normal test login-node account, subject to policy; containers deferred |
| D5.2 / Q15 | Lifecycle | Separate processes; stop, maintain, validate, restart |
| D5.2 / follow-up (19 December 2026) | Lock management | Automatic normal acquisition/release; read-only diagnostics, no expiry or automatic stale recovery; explicit administrator intervention, fail closed; see [RAG-LOCK-DESIGN.md](RAG-LOCK-DESIGN.md) |
| D5.3 / Q16 | Instance management | Single repository; independent bundles/DBs/processes on shared or separate hosts |
| Q17 | Completion | AC1–AC10 approved |

**Implementation rule:** use this document as the baseline for task delegation. Coding agents may make ordinary implementation choices within these requirements, but must not substitute a different architectural design, expand deferred scope, or claim acceptance without verification evidence. Any proposed change to an approved decision requires project-lead review.
