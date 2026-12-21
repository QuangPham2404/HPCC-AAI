# HAAI — Implementation Plan

**Period:** 14 December 2026 – 11 January 2027  
**Priority:** HAAI first; ARISE deferred until a progress review in Week 3–4.  
**Source of truth for the product concept:** [IDEA.md](IDEA.md)

**Target:** A working, end-to-end researcher-support assistant on the test cluster, demonstrating all three architectural layers of HAAI. The primary engineering deliverable is the reusable, cluster-agnostic Layer 1 foundation (RAG, Skills Library and Software Tools). The support harness and application are the initial consumers of this foundation.

## 1. Weekly roadmap

Use this table as the main development map. Complete the work in order and review the milestone at the end of each week. Update the status column as work progresses: ☐ Not started · ◐ In progress · ☑ Complete · ⚠ Blocked · Deferred (intentionally postponed).

| Period | Focus | Main activities | Exit milestone | Status |
| --- | --- | --- | --- | --- |
| **Week 1 — 14–20 Dec** | Investigation, learning, architecture and implementation preparation | Study AMD; learn unfamiliar concepts through its implementation; decide what to reuse; establish technical architecture; prepare task files and a lightweight agent-development workflow. AskALCF investigation deferred. | **M1:** Ready to delegate implementation. | ☑ |
| **Week 2 — 21–27 Dec** | Layer 1 development | Implement RAG, skills and software tools according to the agreed architecture. Test components incrementally. | **M2:** Functional and independently tested foundation. | ◐ |
| **Week 3 — 28 Dec–3 Jan** | Harness and application development | Build the lightweight support harness and integrate Layer 1 into a working user assistant. Test as development progresses. | **M3:** End-to-end assistant operational on the test cluster. | ☐ |
| **Week 4 — 4–10 Jan** | System testing, reporting and buffer | Verify the complete system, resolve issues, document results and prepare the senior update. | **M4:** Validated PoC and report ready. | ☐ |
| **11 Jan 2027** | Senior update | Send a progress update covering the implementation, demonstration evidence, validation results, limitations and next steps. | **M5:** Update sent to senior. | ☐ |

**Planning rule:** Week 1 is complete as of 18 December 2026 (project-lead readiness decision). Establish detailed engineering tasks incrementally, starting with the [RAG implementation plan](planning/RAG_IMPLEMENTATION_PLAN.md); retain the weekly objectives and milestones as the overall guide.

## 2. Week 1 — Investigation, learning, design and implementation preparation

**14–20 December 2026**

**Objective:** Understand existing implementations sufficiently to make informed architecture decisions, then prepare the repository and task specifications for agent-driven implementation.

Follow the three stages below in order. There are no rigid daily deadlines within the week.

### Stage 1 — Reference investigation and targeted learning

**Learning method:** Inspect an existing implementation → identify an unfamiliar concept → learn the concept → revisit the implementation → assess its relevance to HAAI.

Learning is guided by actual engineering problems, not by an exhaustive independent syllabus.

| ID | Task | What to investigate / do | Expected outcome | Status |
| --- | --- | --- | --- | --- |
| W1.1 | Understand the reference architecture | Start with [AMD HPC Assistant](https://github.com/silogen/hpc-assistant). Map its overall architecture, repository structure and agent-to-infrastructure interaction. | Understand how the system fits together and locate the relevant implementation components. | ☑ |
| W1.2 | Investigate AMD knowledge infrastructure | Inspect available RAG backends, document ingestion/indexing, retrieval and knowledge MCP integration. Learn the relevant RAG concepts as encountered. | Understand the knowledge pipeline and identify reusable components or design patterns. | ☑ |
| W1.3 | Investigate AMD skills | Inspect generic and site-specific skills, references, discovery and installation mechanisms. Learn the relevant context and skills engineering concepts as encountered. | Understand how procedural guidance is organized, loaded and adapted across facilities. | ☑ |
| W1.4 | Investigate AMD software tools | Inspect the HPC MCP bridge, tool definitions, execution mechanisms, site configuration, permission boundaries and tests. Learn the relevant MCP and tool engineering concepts as encountered. | Understand how structured cluster access works and what can be adapted for HAAI. | ☑ |
| W1.5 | Investigate AskALCF | Study the [official documentation](https://docs.alcf.anl.gov/support/get-help/askalcf/), [research publication](https://sc26.supercomputing.org/proceedings/workshops/workshop_pages/ws_hust123.html), [benchmark repository](https://github.com/argonne-lcf/askalcf-benchmarks) and any available implementation artifacts. Focus on RAG, live operations MCP, orchestration and answer evaluation. | Understand its support architecture and identify available software or architectural patterns. | Deferred |
| W1.6 | Assess component reuse | For each relevant component, decide whether it is a candidate to adopt, adapt or build. Record source locations, suitability, limitations, licensing and adaptation effort. Consult supporting references from IDEA.md only where useful. | A concrete reference assessment that guides design decisions. | ☑ |

**AskALCF (W1.5): deferred to further implementation.** Its complete production source availability is not yet established. Revisit available code, documentation and publications later, particularly for evaluation and self-improvement after the baseline PoC. Do not treat this investigation as completed.

### Stage 2 — Technical architecture and design

| ID | Task | What to decide / do | Expected outcome | Status |
| --- | --- | --- | --- | --- |
| W1.7 | Understand the test environment | Establish the test cluster's available scheduler, access conditions, documentation and relevant user-level operations. | Known development environment and constraints. | ☑ |
| W1.8 | Discuss component selection | Review Stage 1 findings and decide what existing functionality to adopt, adapt or build. | Agreed component choices and rationale. | ☑ |
| W1.9 | Design Layer 1 | Define the technical architecture of RAG, the Skills Library, software tools, interfaces and cluster-specific resources. | Detailed foundation design with clear responsibilities and boundaries. | ☑ |
| W1.10 | Design the initial application | Define how the lightweight support harness consumes the foundation, manages context, selects capabilities, grounds answers and respects permissions. | Coherent end-to-end PoC architecture. | ☑ |
| W1.11 | Define verification and PoC scope | Identify essential support scenarios and how to independently verify component functionality, integration, safety and portability. | Agreed acceptance criteria and bounded PoC scope. | ☑ |

Keep the architecture cluster-agnostic and application-independent. The test cluster is the first implementation environment, not the permanent target. Do not add privileged cluster diagnostics, routine health-monitoring deployment or self-improvement to the baseline PoC.

### Stage 3 — Implementation preparation

Prepare a simple workflow for implementation delegation. The workflow should be sufficient for reliable development without becoming a separate engineering project.

| ID | Task | What to decide / do | Expected outcome | Status |
| --- | --- | --- | --- | --- |
| W1.12 | Establish repository structure | Decide the initial code, test and documentation organization according to the agreed architecture. | Simple, implementation-ready repository layout. | ☑ |
| W1.13 | Establish documentation rules | Decide which documents are authoritative, where architecture decisions and reference findings are recorded, and when implementation agents must update documentation. | Clear and lightweight documentation conventions. | ☑ |
| W1.14 | Establish agent operating boundaries | Define what coding agents can decide independently, what modifications are permitted, and when they must escalate architectural decisions. | Clear delegation and review workflow. | ☑ |
| W1.15 | Establish TASK files | Decide the task-file format and organization; define objectives, architectural context, references, boundaries, acceptance criteria and verification evidence. | Task specifications ready for implementation delegation. | ☑ |
| W1.16 | Finalize detailed Weeks 2–4 plans | Break the agreed architecture into implementation and testing tasks, establish dependencies and sequence the work within the weekly milestones. | A concrete execution plan based on the Week 1 findings. | ☑ |
| W1.17 | Review implementation readiness | Check that reference choices, architecture, task files and verification criteria are sufficiently clear for coding agents to begin. | **M1 — Implementation readiness.** | ☑ |

**M1 review (18 December 2026):** Week 1 is marked complete for implementation readiness, with W1.5 deferred by the project lead. This is a milestone-level decision, not evidence that all later component designs or investigations are finalized: refine skills, tools, harness and their detailed tasks when those workstreams begin. The approved RAG baseline and first task are ready; see [RAG-DESIGN.md](planning/design/RAG-DESIGN.md) and [RAG_IMPLEMENTATION_PLAN.md](planning/RAG_IMPLEMENTATION_PLAN.md).

## 3. Week 2 — Layer 1 development

**21–27 December 2026**

**Objective:** Implement the shared foundation and verify its components incrementally.

The table below is a high-level execution map. RAG stages and dependencies are recorded in [RAG_IMPLEMENTATION_PLAN.md](planning/RAG_IMPLEMENTATION_PLAN.md); detailed tasks for other workstreams will be defined when their design is ready.

| ID | Workstream | Target outcome | Status |
| --- | --- | --- | --- |
| W2.1 | Knowledge Base | Functional pluggable RAG infrastructure for general and cluster-specific documentation. | ☑ (RAG PoC 1 accepted 21 Dec 2026) |
| W2.2 | Skills Library | Functional reusable general HPC skills and cluster-specific guidance. | ☐ |
| W2.3 | Software Tools | Functional common capabilities and the necessary test-cluster implementations. | ☐ |
| W2.4 | Foundation integration | The three components can be accessed coherently through the agreed interfaces, with cluster-specific resources separated from the core. | ☐ |
| W2.5 | Incremental verification and review | Test each component as it is implemented; record results and address discrepancies before accepting work. | ☐ |

**M2 — Layer 1 operational:** Functional, independently tested shared foundation. RAG (W2.1) is complete and accepted; skills, tools and foundation integration remain open. See [RAG implementation plan](planning/RAG_IMPLEMENTATION_PLAN.md) and [PROGRESS.md](PROGRESS.md).

## 4. Week 3 — Harness and application development

**28 December 2026 – 3 January 2027**

**Objective:** Develop the lightweight researcher-support harness and integrate the foundation into a working end-to-end assistant.

| ID | Workstream | Target outcome | Status |
| --- | --- | --- | --- |
| W3.1 | Support harness | Implement the agreed application-specific guidance, context management, capability selection, controls and verification. | ☐ |
| W3.2 | Assistant integration | Connect the harness to RAG, skills and software tools through the agreed interaction interface. | ☐ |
| W3.3 | Incremental end-to-end testing | Test representative researcher-support requests against the test cluster as development progresses. | ☐ |
| W3.4 | Review and refine | Resolve integration issues and verify that the foundation remains reusable outside the support application. | ☐ |

**M3 — Assistant operational:** Working end-to-end researcher-support assistant on the test cluster.

Detailed implementation tasks and test cases will be determined by Week 1's architecture and updated based on Week 2 results.

## 5. Week 4 — System testing, reporting and buffer

**4–10 January 2027**

**Objective:** Validate the entire PoC, resolve outstanding issues and prepare the progress update. Preserve time for unexpected integration and adaptation work.

| ID | Workstream | Target outcome | Status |
| --- | --- | --- | --- |
| W4.1 | System-level testing | Verify complete researcher-support scenarios and coherent use of RAG, skills and live software tools. | ☐ |
| W4.2 | Accuracy and safety | Verify source grounding, operational evidence and authorized information/tool scope. | ☐ |
| W4.3 | Portability review | Demonstrate separation of reusable infrastructure from cluster-specific resources using the agreed validation approach. | ☐ |
| W4.4 | Refinement and buffer | Resolve outstanding defects, incomplete integrations and unforeseen work. Prioritize baseline reliability rather than new features. | ☐ |
| W4.5 | Documentation and reporting | Prepare reproducible setup/usage instructions, demonstration evidence, verification results, current limitations and next steps. | ☐ |

**M4 — PoC validated:** Working, documented PoC and progress report ready for the senior update.

Testing on one cluster does not establish full cross-cluster compatibility. Report exactly what was validated and distinguish any simulated portability checks from actual cross-cluster testing.

## 6. January 11 — Senior update

| ID | Task | Expected outcome | Status |
| --- | --- | --- | --- |
| U1 | Consolidate progress | Summarize the architecture, reference reuse decisions, implemented components and end-to-end demonstration. | ☐ |
| U2 | Summarize validation | Report test evidence, cluster-agnostic design, known limitations and remaining work. | ☐ |
| U3 | Send update | Send the progress update to the senior on **11 January 2027**. | ☐ |

**M5 — Senior update sent.**

## 7. Development principles and delegation

| Principle | Working rule |
| --- | --- |
| Reference-driven learning | Study implementations first; learn unfamiliar concepts when they arise and use the knowledge to inform architectural decisions. |
| Reuse before building | Adopt existing implementations where suitable, adapt where necessary, and build only where justified. |
| Human-led design | The project lead studies, discusses and decides objectives, architecture, interfaces, boundaries and acceptance criteria. |
| Agent-driven implementation | Coding agents handle implementation within approved boundaries without unnecessary micromanagement. |
| Incremental testing | Test as implementation progresses; accept completed work based on evidence rather than an agent's claim of success. |
| Architectural review | Significant changes to the agreed design or scope require review rather than unilateral agent decisions. |
| Lightweight workflow | Keep task files and documentation useful, simple and consistent with the approved architecture. |

A task specification should define the objective, relevant architecture and references, permitted scope, acceptance criteria and required verification. The exact format will be established in Week 1.

## 8. ARISE priority and review

HAAI is the higher-priority project. ARISE implementation is deferred until HAAI's implementation process is progressing smoothly.

| Period / decision point | Direction | Status |
| --- | --- | --- |
| Weeks 1–2 and early Week 3 | Focus on HAAI. Do not begin ARISE implementation. | Deferred |
| Mid-Week 3 to Week 4 | Reassess actual HAAI progress, remaining work and confidence in the PoC timeline. | ☐ Review pending |
| After review | Start ARISE only if HAAI is progressing smoothly and sufficient capacity remains; otherwise continue deferring ARISE. | Not decided |

The review is a decision point, not a commitment to begin ARISE on a particular date. HAAI remains the priority.

---

**Immediate next step:** RAG PoC 1 is accepted and closed (21 December 2026). Await the project lead's next workstream decision; do not begin skills/tools or RAG optimization without a new assignment.
