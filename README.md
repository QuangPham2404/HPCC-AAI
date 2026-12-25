# HAAI

**HPCC Agentic Administration Infrastructure**

> A modular and extensible agentic AI infrastructure that empowers HPCC administrators to automate routine operations, improve operational accuracy, and reduce manual workload while retaining human oversight over critical decisions.

**Project status (21 December 2026):** Layer 1 RAG PoC 1 complete and project-lead accepted on the PRACE test cluster. Administrator CLI, read-only dashboard and remote query-only MCP retrieval are functional; OpenCode, Codex and Claude Code were tested. Skills, software tools and the integrated support application remain planned, not deployed. See [PROGRESS.md](PROGRESS.md) and the [RAG acceptance record](TASK/RAG-06.md#5-project-lead-final-acceptance-and-poc-closeout-21-december-2026). This is not a production release.

## Project overview

HAAI is a cluster-agnostic shared infrastructure for building reliable, specialized agentic administration applications on HPC systems. Rather than developing one universal administrative agent, HAAI provides reusable knowledge, procedural skills and software tools upon which different application-specific harnesses can be built.

The current development objective is a working proof of concept (PoC) of **Layer 1 — Shared Foundation**. A lightweight researcher-support assistant is the initial application used to guide, integrate and validate the foundation.

**The foundation is the product. The researcher-support assistant is its first consumer.**

## Conceptual architecture

~~~mermaid
flowchart BT
    C["Target HPC cluster<br/>Test cluster initially"]
    subgraph F["Layer 1 — Shared Foundation (primary deliverable)"]
        K["Knowledge Base<br/>Pluggable RAG"]
        S["Skills Library<br/>General + cluster-specific skills"]
        T["Software Tools<br/>Common interfaces + cluster-specific implementations"]
    end
    subgraph H["Layer 2 — Specialized Harnesses"]
        SH["Support Harness"]
        FH["Future specialized harnesses"]
    end
    subgraph A["Layer 3 — Applications"]
        SA["Researcher-Support Assistant<br/>Initial PoC"]
        FA["Future administrative applications"]
    end
    C <--> F
    F --> SH
    SH --> SA
    F -.-> FH
    FH -.-> FA
~~~

*Logical architecture. The initial development scope is Layer 1 and the lightweight support harness needed to demonstrate it. Security, permissions, verification and auditability apply across all layers.*

## Shared foundation

| Component | Purpose | Cluster-agnostic direction |
| --- | --- | --- |
| Knowledge Base | Retrieve relevant documentation and policies through RAG. | Reusable ingestion and retrieval infrastructure with pluggable cluster-specific document sources. |
| Skills Library | Provide structured procedural guidance through a ToC and reusable skills. | Separate general HPC skills from cluster-specific procedures. |
| Software Tools | Provide structured access to live information and approved operations. | Reuse common capabilities and interfaces with cluster-specific implementations and adapters. |

The three components are complementary: knowledge informs the agent, skills guide its work, and software tools provide controlled access to the environment.

## Development scope

HAAI will initially be developed and validated on a **test cluster**, rather than GAAS or Wildfly. Cluster independence is a fundamental architectural requirement, with the aim of adapting and deploying the infrastructure on larger and different HPC systems later.

| Scope | Objective |
| --- | --- |
| Long-term vision | A growing ecosystem of specialized administrative applications. |
| Current deliverable | A functional, reusable, cluster-agnostic Layer 1 foundation. |
| Initial application | Researcher-support assistant combining RAG, skills and permitted live cluster tools. |
| Deferred | Cluster debugging, routine checking, other administrative applications and AskALCF-inspired self-improvement. |

The initial researcher-support assistant should demonstrate documentation-grounded answers, current job and resource information, and structured user-level troubleshooting. It should remain lightweight and must not unnecessarily couple the foundation to a particular application or agent client.

Existing cluster-health and diagnostic initiatives remain separate from the current development scope.

## Design principles

- **Cluster-agnostic:** Separate general infrastructure from cluster-specific knowledge, skills, tool implementations and policies.
- **Modular and extensible:** Reuse the foundation across specialized administrative harnesses.
- **Agent legibility:** Provide systematically accessible knowledge, procedures and software capabilities.
- **Agent-agnostic:** Avoid unnecessary dependencies on a specific model or agent runtime.
- **Reliable execution:** Use deterministic software and independent evidence where appropriate.
- **Human oversight:** Enforce permissions through software and retain human authority over sensitive decisions.
- **Reference-driven development:** Build upon existing implementations where appropriate instead of reinventing them.

> Human defines the objective. Agent determines how. Software verifies the outcome and enforces permissions.

## Engineering references

| Reference | Relevance |
| --- | --- |
| [AMD HPC Assistant](https://github.com/silogen/hpc-assistant) | Primary implementation reference for RAG, skills, software tools, site configuration and deployment. |
| [AskALCF](https://docs.alcf.anl.gov/support/get-help/askalcf/) | Primary reference for researcher support, RAG and operations MCP integration. |
| [AskALCF benchmarks](https://github.com/argonne-lcf/askalcf-benchmarks) | Support evaluation and future improvement investigation. |
| [RIKEN HPC Agentic SDK](https://github.com/RIKEN-RCCS/HPC-Agentic-SDK) | Modular skills, plugins and facility-specific integrations. |
| [DOE IRI Facility API](https://github.com/doe-iri/iri-facility-api-python) | Common interfaces and facility-specific adapters. |

Additional foundation, diagnostic, automation and evaluation references are documented in IDEA.md. RAG dependencies are pinned in `implementation/uv.lock`; other foundation components remain to be implemented.

## Repository structure

```text
planning/        Investigation findings and design work (Week 1; see planning/README.md)
implementation/  Foundation, harness and application implementation (Weeks 2–3)
testing/         Component, integration and system testing, verification evidence (Weeks 2–4)
```

Detailed layouts for `implementation/` and `testing/` are decided at the end of Week 1 (PLAN.md W1.12), based on the reference investigation and the agreed architecture.

## Documentation

| Document | Purpose |
| --- | --- |
| [IDEA.md](IDEA.md) | **Source of truth for HAAI V2.** Detailed product concept, motivation, architecture, cluster independence, foundation components, initial PoC, design principles, evaluation criteria, engineering references and open decisions. |
| [PLAN.md](PLAN.md) | **Implementation plan.** Weekly roadmap, investigation tasks, architecture decisions and milestones. |
| [PROGRESS.md](PROGRESS.md) | Current task status, verification records and handover. |
| [RAG implementation plan](planning/RAG_IMPLEMENTATION_PLAN.md) | Completed RAG stages and deferred work. |
| [README.md](README.md) | Concise repository introduction and product overview. |
| [RAG Administrator Guide](docs/RAG-ADMIN-GUIDE.md) | PoC operational handbook: CLI, setup, maintenance, settings, dashboard and recovery. |
| [RAG Researcher Guide](docs/RAG-RESEARCHER-GUIDE.md) | Connect an agent harness to HAAI, use the knowledge service and troubleshoot common issues. |
| [Skills Administrator Guide](docs/SKILLS-ADMIN-GUIDE.md) | Set up, publish, maintain, serve and recover a Skills Library bundle. |
| [Skills Researcher Guide](docs/SKILLS-RESEARCHER-GUIDE.md) | Connect an agent harness, discover published skills and retrieve relevant guidance. |
| [Tools Administrator Guide](docs/TOOLS-ADMIN-GUIDE.md) | Set up, publish, maintain, serve and recover a Software Tools bundle. |
| [Tools Researcher Guide](docs/TOOLS-RESEARCHER-GUIDE.md) | Connect an agent harness and call approved cluster tools. |
| [planning/investigation/](planning/investigation/) | Reference investigation findings (e.g. [AMD-RAG.md](planning/investigation/AMD-RAG.md) — the AMD HPC Assistant RAG knowledge base). |

Future implementation planning should follow the agreed direction in [IDEA.md](IDEA.md) while resolving the open engineering decisions.

## Related HPCC projects

- [HPCC Agent Set-Up Package](https://github.com/QuangPham2404/HPCC-Agent-Set-Up-Package): safe agent connectivity and project setup.
- [ARISE-HPCC](https://github.com/QuangPham2404/HPCC-ARISE): researcher-facing scientific experimentation and discovery.

HAAI is a separate project focused on reusable administrative infrastructure.

---

**Develop the shared foundation through a concrete researcher-support use case, while ensuring that the resulting infrastructure remains application-independent and cluster-agnostic.**
