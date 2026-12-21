# HAAI — RAG Implementation Plan

**Last updated:** 21 December 2026  
**Scope:** Layer 1 — RAG PoC 1, corresponding to W2.1 in [PLAN.md](../PLAN.md).  
**Architecture authority:** [RAG-DESIGN.md](design/RAG-DESIGN.md); detailed [lock](design/RAG-LOCK-DESIGN.md) and [dashboard](design/RAG-DASHBOARD-DESIGN.md) designs.  
**Execution workflow:** [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md).  
**Live implementation status and handover:** [PROGRESS.md](../PROGRESS.md).

## 1. Objective

Implement the approved reusable, cluster-agnostic RAG infrastructure incrementally: administrators plug in a cluster's document bundle, build and maintain its independent persistent vector database, and expose read-only retrieval over MCP to a locally running agent. Establish the working AMD-derived baseline first; postpone optimization and self-improvement until after the PoC.

## 2. Implementation stages

The following sequence is the agreed roadmap. Discuss and approve each stage's objectives before writing its executable task specification. Tests, acceptance criteria and implementation details belong in the respective task files. Future stages are provisional in detail, not assignments.

| Stage | Objective | Deliverables / exit milestone | Prerequisite | Status |
| --- | --- | --- | --- | --- |
| [RAG-01](../TASK/RAG-01.md) — Environment and dependencies | Establish a minimal, reproducible environment, selected through actual PRACE login-pod testing and reused in local WSL. | Tested comparison and choice of environment manager; compatible Python runtime; essential baseline dependencies; reproducible setup and update instructions. No RAG code architecture or pipelines. | Approved design and development workflow | Complete (agent-verified and lead accepted) |
| [RAG-02](../TASK/RAG-02.md) — Initial ingestion and storage | Build the first functioning knowledge-bundle-to-database pipeline. | Cluster-specific documents and configuration/defaults; mixed-format loaders; chunking and default embedding; persistent ChromaDB with original text and source metadata; verified initial indexing and persistence. Initial indexing manifest and build CLI; let the modular codebase evolve during implementation. | RAG-01 | Complete (agent-verified and lead accepted) |
| [RAG-03](../TASK/RAG-03.md) — Manual database maintenance | Enable reliable administrator-controlled knowledge updates. | Manual incremental synchronization with manifest/content hashing (add, change, remove, skip unchanged); full rebuild, status, configuration compatibility and failure preservation. | RAG-02 | Complete (agent-verified and lead accepted) |
| [RAG-04](../TASK/RAG-04.md) — Retrieval | Provide semantic search over an instance's database. | Admin-controlled search settings, original text chunks and structured source metadata/distance; basic functional relevance and input/error checks; standalone backend interface and independent instance verification. | RAG-02, RAG-03 | Complete (agent-verified and lead accepted) |
| [RAG-05](../TASK/RAG-05.md) — Remote MCP exposure | Make retrieval consumable by a local agent using the approved remote topology. | Thin read-only Python MCP SDK server with Streamable HTTP and retrieve_docs(query); independent instances; start/stop/maintenance boundaries; live client integration checks and policy-permitted remote smoke test. | RAG-04 | Complete (agent-verified and lead accepted) |
| [RAG-06](../TASK/RAG-06.md) — Dashboard, documentation and final PRACE PoC verification | Implement the approved read-only dashboard, then demonstrate the complete RAG subsystem on the authorized test environment. | Functional dashboard (DB-AC1–DB-AC7); lead review/patches and administrator/researcher documentation prepared in parallel; hands-on OpenCode to remote MCP and admin demonstration, independent instance/portability checks, final evidence against AC1–AC10 and documented limitations. | RAG-05 and explicit service-hosting/test authorization | Complete (agent-verified and lead accepted, 21 December 2026) |

RAG-02 → RAG-03 → RAG-04 may be assigned together in a single explicitly authorized sequential execution session under AGENTS.md. Each retains its own task file, verification gate, GitHub checkpoint and handover; the agent may advance independently only when the current criteria pass. RAG-05 is not part of that sequence.

Stage order is the implementation/delegation order; short PRACE compatibility checks may occur earlier when required and authorized. Do not defer environment incompatibilities until RAG-06. Hosting a service on the PRACE login pod remains subject to policy and explicit approval; routine development testing is not official deployment.

## 3. Decisions and notes

| Date | Decision / note | Rationale / follow-up |
| --- | --- | --- |
| 17 Dec 2026 | RAG architecture approved; baseline derives from AMD's ingestion/storage stack with a HAAI-owned remote MCP wrapper. | See RAG-DESIGN.md for all fixed architecture decisions and PoC acceptance criteria. |
| 18 Dec 2026 | RAG-01 narrowed strictly to environment/dependencies. | Choose the bundle management method from practical login-pod tests, then adopt it locally; install only known baseline dependencies. Add others as needed. Codebase structure and bundle/configuration implementation start with RAG-02. |
| 18 Dec 2026 | GitHub remains source of truth; PRACE is a test target. | Follow local implementation → checks → GitHub commit/push → verified selective sync/testing when authorized. No PRACE GitLab changes in routine development. |
| 18 Dec 2026 | RAG-02–04 form one ordered delegation, with independent task-level gates; single optional per-instance configuration file, direct document/config editing, and initial manifest created in RAG-02. | Complete the functional backend before MCP exposure; no interim lead approval required for an explicitly assigned sequence. |
| 18 Dec 2026 | AskALCF investigation deferred. | Establish the first working RAG PoC; revisit AskALCF during further implementation, especially evaluation/self-improvement where relevant. |
| 19 Dec 2026 | RAG-06 dashboard design approved. | Implement dashboard as an independent, read-only one-bundle observability layer first; no RAG core changes. Lead prepares documentation in parallel, reviews/patches, personally tests both workflows and completes final acceptance. Separate approval required for any backend safety corrections. |

| 21 Dec 2026 | RAG PoC 1 functional development accepted and closed. | All RAG stages and dashboard/UI accepted; administrator and researcher guides and hands-on testing complete. See [final acceptance](../TASK/RAG-06.md#5-project-lead-final-acceptance-and-poc-closeout-21-december-2026). |

## 4. Open questions / future work

- Environment manager and Python runtime resolved by RAG-01: uv + managed CPython 3.12; see its verification report. Add dependencies as actually required by implementation.
- Code layout, configuration and indexing implementation established by completed RAG-02/03; current implementation is the baseline.
- Bounded loopback test hosting and remote access demonstrated; persistent hosting and production deployment authorization remain unresolved.
- Retrieval quality/performance benchmarking, configuration tuning, MCP SDK cosmetic disconnect logging, automated synchronization, authentication, robust deployment and AskALCF-inspired improvements: deferred beyond PoC 1; only start on a separate assignment.

## 5. Record keeping

The project lead maintains this roadmap and design/decision notes. The assigned TASK file governs execution; agents record actual results in its Progress Report and keep PROGRESS.md current. Do not use this roadmap as permission to start unassigned stages or declare passing design acceptance criteria. Update stage status here during lead reviews, with links to task evidence rather than duplicating reports.
