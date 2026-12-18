# HAAI — RAG Implementation Plan

**Last updated:** 18 December 2026  
**Scope:** Layer 1 — RAG PoC 1, corresponding to W2.1 in [PLAN.md](../PLAN.md).  
**Architecture authority:** [RAG-DESIGN.md](design/RAG-DESIGN.md).  
**Execution workflow:** [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md).  
**Live implementation status and handover:** [PROGRESS.md](../PROGRESS.md).

## 1. Objective

Implement the approved reusable, cluster-agnostic RAG infrastructure incrementally: administrators plug in a cluster's document bundle, build and maintain its independent persistent vector database, and expose read-only retrieval over MCP to a locally running agent. Establish the working AMD-derived baseline first; postpone optimization and self-improvement until after the PoC.

## 2. Implementation stages

The following sequence is the agreed roadmap. Discuss and approve each stage's objectives before writing its executable task specification. Tests, acceptance criteria and implementation details belong in the respective task files. Future stages are provisional in detail, not assignments.

| Stage | Objective | Deliverables / exit milestone | Prerequisite | Status |
| --- | --- | --- | --- | --- |
| [RAG-01](../TASK/RAG-01.md) — Environment and dependencies | Establish a minimal, reproducible environment, selected through actual PRACE login-pod testing and reused in local WSL. | Tested comparison and choice of environment manager; compatible Python runtime; essential baseline dependencies; reproducible setup and update instructions. No RAG code architecture or pipelines. | Approved design and development workflow | Task prepared; not started |
| RAG-02 — Initial ingestion and storage | Build the first functioning knowledge-bundle-to-database pipeline. | Cluster-specific documents and configuration/defaults; mixed-format loaders; chunking and default embedding; persistent ChromaDB with original text and source metadata; verified initial indexing and persistence. Let the modular codebase evolve during implementation. | RAG-01 | Planned |
| RAG-03 — Manual database maintenance | Enable reliable administrator-controlled knowledge updates. | Manual incremental synchronization with manifest/content hashing (add, change, remove, skip unchanged); full rebuild, status, configuration compatibility and failure preservation. | RAG-02 | Planned |
| RAG-04 — Retrieval | Provide semantic search over an instance's database. | Admin-controlled search settings, original text chunks and structured source metadata/distance; basic functional relevance and input/error checks. | RAG-02, RAG-03 | Planned |
| RAG-05 — Remote MCP exposure | Make retrieval consumable by a local agent using the approved remote topology. | Thin read-only Python MCP SDK server with Streamable HTTP and retrieve_docs(query); independent instances; start/stop/maintenance boundaries; client integration checks. | RAG-04 | Planned |
| RAG-06 — PRACE PoC demonstration and verification | Demonstrate the complete RAG subsystem on the authorized test environment. | Reproducible setup, document-bundle build/maintenance, local OpenCode to remote MCP demonstration, independent instance/portability checks, evidence against design AC1–AC10 and documented limitations. | RAG-05 and explicit service-hosting/test authorization | Planned |

Stage order is the implementation/delegation order; short PRACE compatibility checks may occur earlier when required and authorized. Do not defer environment incompatibilities until RAG-06. Hosting a service on the PRACE login pod remains subject to policy and explicit approval; routine development testing is not official deployment.

## 3. Decisions and notes

| Date | Decision / note | Rationale / follow-up |
| --- | --- | --- |
| 17 Dec 2026 | RAG architecture approved; baseline derives from AMD's ingestion/storage stack with a HAAI-owned remote MCP wrapper. | See RAG-DESIGN.md for all fixed architecture decisions and PoC acceptance criteria. |
| 18 Dec 2026 | RAG-01 narrowed strictly to environment/dependencies. | Choose the bundle management method from practical login-pod tests, then adopt it locally; install only known baseline dependencies. Add others as needed. Codebase structure and bundle/configuration implementation start with RAG-02. |
| 18 Dec 2026 | GitHub remains source of truth; PRACE is a test target. | Follow local implementation → checks → GitHub commit/push → verified selective sync/testing when authorized. No PRACE GitLab changes in routine development. |
| 18 Dec 2026 | AskALCF investigation deferred. | Establish the first working RAG PoC; revisit AskALCF during further implementation, especially evaluation/self-improvement where relevant. |

## 4. Open questions / future work

- Which environment manager, compatible Python version and dependency pins work best on the actual PRACE login pod? Resolve in RAG-01.
- Exact code layout, config keys, loader packages and indexing implementation details: decide during RAG-02/03 within the approved architecture.
- Reliable service hosting and access on the test cluster: resolve before remote MCP deployment/demonstration; obtain appropriate authorization.
- Retrieval benchmarking and optimization, automated synchronization, authentication, robust deployment and AskALCF-inspired improvements: revisit after the baseline as appropriate.

## 5. Record keeping

The project lead maintains this roadmap and design/decision notes. The assigned TASK file governs execution; agents record actual results in its Progress Report and keep PROGRESS.md current. Do not use this roadmap as permission to start unassigned stages or declare passing design acceptance criteria. Update stage status here during lead reviews, with links to task evidence rather than duplicating reports.
