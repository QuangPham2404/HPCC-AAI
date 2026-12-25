# Planning

Investigation and design work performed before and during implementation (PLAN.md, Week 1).

## Contents

| Item | Purpose |
| --- | --- |
| [`investigation/`](investigation/) | Reference investigation findings: how existing systems (AMD HPC Assistant, AskALCF) implement RAG, skills, tools and deployment. One document per investigation topic. |
| [`design/`](design/) | Approved component design specifications, including [RAG](design/RAG-DESIGN.md), [Skills Library](design/SKILLS-DESIGN.md) and [Software Tools](design/TOOLS-DESIGN.md). |

### Investigation documents

| Document | Topic | Task |
| --- | --- | --- |
| [`investigation/AMD-RAG.md`](investigation/AMD-RAG.md) | AMD HPC Assistant RAG knowledge base: architecture, ingestion, retrieval, integration, hosting and deployment | W1.2 |
| [`investigation/AMD-RAG-DEPLOYMENT.md`](investigation/AMD-RAG-DEPLOYMENT.md) | AMD HPC Assistant RAG deployment deep-dive: remote MCP vs. local ChromaDB walkthroughs, access modes, maintenance and admin control | W1.2 |
| [`investigation/AMD-RAG-DEPLOYMENT-REMOTE.md`](investigation/AMD-RAG-DEPLOYMENT-REMOTE.md) | Remote RAG deployment and usage path: live-probed LUMI AI Factory MCP service, usage levels, instruction-file policy, HAAI relevance | W1.2 |

Authoritative documents remain [IDEA.md](../IDEA.md) (product concept) and [PLAN.md](../PLAN.md) (implementation plan).
