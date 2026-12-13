# HAAI — V2 Project Concept

**HPCC Agentic Administration Infrastructure**

**Status:** Refined concept agreed for implementation planning (December 2026). The original concept received senior approval; V2 records the agreed narrowing of development scope and the architectural emphasis on cluster independence. This is a product concept and engineering reference, not a finalized implementation specification or a claim of deployed functionality.

**Purpose:** This document is the source of truth for HAAI's product identity, motivations, architecture, initial proof of concept (PoC), design principles, engineering references and open decisions. Future planning and implementation should be consistent with it. Examples and candidate technologies are not mandatory deliverables unless explicitly identified as agreed scope.

## Contents

1. [Product goal](#1-product-goal)
2. [Development context and refined scope](#2-development-context-and-refined-scope)
3. [Motivation](#3-motivation)
4. [Overall architecture](#4-overall-architecture)
5. [Cluster-agnostic design](#5-cluster-agnostic-design)
6. [Layer 1 — Shared Foundation](#6-layer-1--shared-foundation)
7. [Layer 2 — Specialized Harnesses](#7-layer-2--specialized-harnesses)
8. [Layer 3 — Administrative applications](#8-layer-3--administrative-applications)
9. [Initial PoC — Researcher-support assistant](#9-initial-poc--researcher-support-assistant)
10. [Design philosophy and operational boundaries](#10-design-philosophy-and-operational-boundaries)
11. [Development environment and PoC evaluation](#11-development-environment-and-poc-evaluation)
12. [Future vision and self-improvement](#12-future-vision-and-self-improvement)
13. [Engineering references](#13-engineering-references)
14. [Expected impact](#14-expected-impact)
15. [Relationship with other HPCC agentic projects](#15-relationship-with-other-hpcc-agentic-projects)
16. [Concept decisions and open implementation decisions](#16-concept-decisions-and-open-implementation-decisions)
17. [Consolidated concept](#17-consolidated-concept)

## 1. Product goal

**A modular and extensible agentic AI infrastructure that empowers HPCC administrators to automate routine operations, improve operational accuracy, and reduce manual workload while retaining human oversight over critical decisions.**

HAAI is a cluster-agnostic shared foundation for building and deploying specialized agentic administration tools and applications.

HAAI is not intended to be one universal administrative agent, a single all-purpose harness or merely a researcher-facing chatbot. The long-term vision is a growing ecosystem of administrative capabilities that reuse common knowledge, procedural skills and software tools while introducing task-specific execution and verification mechanisms.

The central engineering contribution is the reusable infrastructure, not any one application.

> We are not building an administrative agent. We are building the infrastructure that enables HPCC to continuously develop reliable administrative agents and applications.

For V2, the primary development objective is a functional proof of concept of Layer 1: Knowledge Base (RAG), Skills Library and Software Tools. A lightweight researcher-support assistant provides the concrete use case through which these components are developed, integrated and validated.

**The foundation is the product. The researcher-support assistant is its first consumer.**

## 2. Development context and refined scope

### 2.1 Original direction

HAAI emerged from a discussion about helping HPCC administrators with manual, repetitive and time-consuming operational work. Examples included user onboarding, storage management, fault management, routine checks and answering researchers' questions about cluster usage and bugs.

The initial proposal separated a reusable foundation from specialized application harnesses because different administrative tasks have different requirements for reasoning, execution and verification.

The senior approved the concept and encouraged studying existing implementations rather than developing every component from scratch.

### 2.2 Senior feedback and V2 refinement

The senior explicitly identified Layer 1 as the area of interest: a working baseline infrastructure comprising RAG, a skills library and software tools, which could serve as the basis for further development.

Cluster diagnostics and cluster-health monitoring are already areas of separate operational work. The senior is knowledgeable in this area and is pursuing Kubernetes and cluster-health tooling independently. HAAI should not duplicate, replace or interfere with those efforts. Future administrative applications could potentially consume information from such systems when appropriate, but no such integration is part of the baseline commitment.

The development environment is also clarified: HAAI will initially be developed and tested on a test cluster, not on GAAS or Wildfly. The resulting architecture should be cluster-agnostic so that it can subsequently be adapted and deployed on larger systems.

### 2.3 Three levels of scope

| Scope | Objective |
| --- | --- |
| Long-term product vision | A comprehensive, growing ecosystem of specialized administrative applications built upon reusable infrastructure. |
| Current development objective | A functional cluster-agnostic Layer 1 foundation comprising RAG, skills and software tools. |
| Initial demonstration | A lightweight researcher-support assistant that exercises and validates the three foundation components. |

| Architectural layer | V2 development priority |
| --- | --- |
| Layer 1 — Shared Foundation | Primary engineering deliverable and focus of the PoC. |
| Layer 2 — Specialized Harnesses | Develop only the support-specific guidance, controls and verification necessary to demonstrate the foundation. |
| Layer 3 — Applications | One initial researcher-support application; other applications remain future possibilities. |

Developing the foundation with a specific application in mind is intentional. Implementing infrastructure in isolation can make it difficult to determine which capabilities are necessary, whether the components work together, and whether the result is actually useful.

The researcher-support use case provides a coherent development guide without redefining HAAI as a support chatbot.

### 2.4 Reference-driven development

The refined scope prioritizes two complementary references:

- [AMD HPC Assistant](https://github.com/silogen/hpc-assistant): primary implementation reference and potential source of reusable components across knowledge retrieval, skills, tools, site configuration and deployment.
- [AskALCF](https://docs.alcf.anl.gov/support/get-help/askalcf/): primary researcher-support and RAG-plus-MCP architecture reference, with evaluation and self-improvement ideas for later consideration.

Other investigated projects remain useful supporting references, particularly RIKEN HPC Agentic SDK for modular skills and facility integrations, and the DOE IRI Facility API for cluster-independent interfaces.

No dependency, framework or codebase has been selected for adoption wholesale. Reuse requires examining the actual implementation, suitability and licensing before deciding what to adopt, adapt or develop independently.

## 3. Motivation

### 3.1 Administrative work and operational reliability

HPC facilities maintain heterogeneous systems, documentation, software environments, resource policies and operational procedures. Administrators regularly gather information, investigate issues, perform routine work and support researchers who may have limited familiarity with the infrastructure.

Many administrative tasks involve a combination of established procedures and situations requiring adaptive reasoning. The agent can interpret requests, gather evidence, select an investigative approach, explain findings and propose appropriate actions. Conventional software can perform or verify well-defined operations reliably.

HAAI seeks to improve operational efficiency, accuracy and consistency rather than merely introducing AI into existing processes.

The guiding philosophy is:

> Human defines the objective. Agent determines how. Software verifies the outcome.

For privileged operations, software must also enforce what the agent is permitted to do. Instructions alone are not a sufficient security boundary.

### 3.2 Why not one universal administrative harness?

Different administrative tasks demand different execution styles:

| Task | Nature of work |
| --- | --- |
| Answer a researcher question | Retrieve authoritative knowledge, reason about context, explain and cite evidence. |
| Investigate a cluster fault | Adaptively collect live evidence, correlate observations, identify likely causes and escalate. |
| Perform routine checks | Execute known procedures deterministically, compare against expected conditions and report abnormalities. |

A universal harness would have to account for these distinct requirements, permissions, failure modes and verification mechanisms. HAAI instead allows each application to introduce an appropriate specialized harness while reusing common infrastructure.

### 3.3 Why a shared foundation?

Knowledge, skills and software tools are frequently useful across multiple applications. A job-status query, for example, may be relevant to researcher support, incident investigation and routine checks. Documentation about resource policies may be relevant to both users and administrators, subject to the relevant permissions.

Maintaining such capabilities independently in every application would duplicate effort and make consistency, updates and portability more difficult.

HAAI makes the environment systematically accessible to agents through maintained common components rather than depending on unrestricted terminal exploration or scattered instructions.

### 3.4 Why a concrete PoC application?

The initial researcher-support assistant provides a practical way to demonstrate each component independently and together:

- Knowledge retrieval for documentation and policy questions.
- Structured skills for common procedures and user-level troubleshooting.
- Live cluster tools for current operational information.
- Combined reasoning across all three sources when resolving a user's issue.

This is a relatively low-risk entry point compared with privileged administrative changes and avoids overlapping with existing cluster-health initiatives.

The aim is not to build the most comprehensive support assistant possible. It is to demonstrate a foundation that can support this application and remain useful to subsequent ones.

## 4. Overall architecture

HAAI retains the original three-layer architectural model.

~~~mermaid
flowchart BT
    C["Target HPC cluster<br/>Test cluster initially; larger clusters later"]
    subgraph F["Layer 1 — Shared Foundation (primary PoC deliverable)"]
        K["Knowledge Base<br/>RAG"]
        S["Skills Library<br/>ToC + SKILL.md"]
        T["Software Tools<br/>Scripts / APIs / MCP"]
    end
    subgraph H["Layer 2 — Specialized Harnesses"]
        SH["Support Harness<br/>Initial PoC"]
        DH["Debugging Harness<br/>Future example"]
        RH["Routine Check Harness<br/>Future example"]
    end
    subgraph A["Layer 3 — Administrative Applications"]
        SA["Researcher Support<br/>Initial PoC"]
        DA["Cluster Debugging<br/>Future example"]
        RA["Routine Checking<br/>Future example"]
    end
    C <--> F
    F --> SH
    F -.-> DH
    F -.-> RH
    SH --> SA
    DH -.-> DA
    RH -.-> RA
~~~

*Logical architecture, not a finalized deployment diagram. Solid application paths indicate the initial PoC focus; dashed paths indicate illustrative future scope. Security, access control, verification and auditability apply throughout.*

| Layer | Responsibility |
| --- | --- |
| Layer 1 — Shared Foundation | Maintain reusable knowledge, procedural expertise and software tools. |
| Layer 2 — Specialized Harnesses | Combine shared capabilities with task-specific workflows, execution controls and verification. |
| Layer 3 — Administrative Applications | Deliver useful operational capabilities for particular administrative needs. |

### 4.1 Functional separation

| Component | Question it addresses |
| --- | --- |
| Knowledge Base | What does the agent need to know? |
| Skills Library | How should the agent carry out a task? |
| Software Tools | How does the agent observe and interact with the environment? |
| Specialized Harness | How should this particular application operate, what is permitted, and how should results be verified? |
| Application | What useful capability is delivered to the user or administrator? |

These components are complementary rather than competing alternatives. Skills may instruct agents to retrieve documents or invoke tools. Harnesses may combine all three foundation components with additional application-specific logic.

### 4.2 Responsibility split

| Actor or component | Responsibility |
| --- | --- |
| Administrator / facility | Define policies, maintain authoritative knowledge and approve sensitive operations. |
| Researcher | Ask questions and provide relevant context for the support application. |
| Agent | Interpret intent, select appropriate skills and tools, reason over available information and communicate findings. |
| HAAI foundation | Make knowledge, procedures and controlled software operations reusable and accessible. |
| Specialized harness | Apply task-specific guidance, access scope, execution and verification requirements. |
| Deterministic software and cluster systems | Provide live evidence, execute permitted operations, enforce boundaries and verify appropriate outcomes. |

HAAI is intended to be agent-agnostic at the infrastructure level. A particular initial agent client may be chosen for convenience, but the foundation should not be inherently dependent on that client.

## 5. Cluster-agnostic design

Cluster independence is a key pillar of V2 and must inform implementation decisions from the beginning.

The original concept described portability as a desirable future capability. V2 elevates it to a fundamental architectural requirement: the infrastructure should be reusable across HPC systems rather than designed around the commands, files or assumptions of one cluster.

The initial development cluster is a test environment, not a permanent architectural dependency. GAAS and Wildfly are examples of larger target environments, not the initial development platforms.

### 5.1 Reusable core and cluster-specific extensions

The agreed direction is to separate the general infrastructure from the knowledge, procedures, configurations and software implementations specific to a facility.

A **Cluster Profile** is the proposed conceptual abstraction for organizing these cluster-specific resources. It does not imply a finalized directory structure, configuration schema, deployment mechanism or runtime profile-switching feature.

~~~mermaid
flowchart TB
    subgraph CORE["HAAI — Cluster-Agnostic Core"]
        K["Reusable RAG engine<br/>General HPC knowledge"]
        S["General HPC skills"]
        T["Common tools and interfaces"]
    end
    subgraph P["Cluster Profile — conceptual abstraction"]
        D["Cluster documents<br/>Manuals, policies, guides"]
        CS["Cluster-specific skills<br/>Local procedures"]
        A["Tool adapters and specific tools<br/>Scheduler, storage, monitoring"]
    end
    K <--> D
    S <--> CS
    T <--> A
    P <--> C["Selected target cluster"]
~~~

| Component | General / reusable part | Cluster-specific part |
| --- | --- | --- |
| Knowledge Base | Ingestion, indexing and retrieval infrastructure; relevant general HPC documentation | Local manuals, architecture, policies, known issues and site documentation |
| Skills Library | General HPC procedures and reusable investigative guidance | Site-specific workflows, resource rules, software environment and escalation guidance |
| Software Tools | Shared capabilities, normalized interfaces and reusable software | Scheduler, storage, monitoring and other system-specific implementations and tools |
| Harnesses | Reusable application-level logic where possible | Applicable procedures, controls, validation rules and permissions |

Cluster-specific knowledge and procedures should take precedence over conflicting generic guidance when they govern the target environment.

Portability does not mean that switching clusters requires only updating the RAG database. Skills, software adapters, policies, expected states and verification requirements may also need adaptation.

### 5.2 What portability does and does not mean

Portability means that adapting HAAI to a different cluster should primarily involve configuration or extension of its reusable foundation rather than a redesign of the entire infrastructure or each consuming application.

It does not mean universal compatibility without integration effort. Clusters differ in schedulers, filesystem interfaces, software environments, monitoring systems, permissions and supported capabilities. Some operations will remain genuinely cluster-specific.

We should design for extensibility, implement what the test cluster and initial use case require, and validate the abstraction. There is no commitment to support every scheduler or storage system during the PoC.

## 6. Layer 1 — Shared Foundation

Layer 1 is the primary engineering focus. It comprises exactly three core components: Knowledge Base, Skills Library and Software Tools.

The foundation makes the environment legible and systematically accessible to agents. It should not be tightly coupled to the initial support application, even though that application guides its development.

### 6.1 Knowledge Base — Pluggable RAG

#### Purpose

A cluster has a large and heterogeneous body of documentation. Loading every relevant file into an agent's context is impractical, while unrestricted document exploration is not a reliable general retrieval strategy.

Retrieval-Augmented Generation (RAG) provides a common mechanism for supplying relevant knowledge on demand across different tasks and applications.

| Knowledge category | Examples |
| --- | --- |
| General HPC knowledge | Linux, scheduler manuals, scientific software documentation, general HPC practices |
| Infrastructure | Cluster architecture, compute nodes, networking and storage |
| Software | Installed applications, environment modules and local software documentation |
| Policies | Resource allocation, job limits, access permissions and usage restrictions |
| User and administrator documentation | Usage guides, administrator manuals and operational instructions |
| Historical knowledge | Known issues, previous incidents and verified solutions |
| Operational procedures | Onboarding, maintenance, troubleshooting and escalation documentation |

The baseline PoC should prioritize knowledge needed by the researcher-support use case. The complete administrative corpus is not an initial deliverable.

#### Reusable retrieval infrastructure and pluggable sources

~~~mermaid
flowchart TB
    G["General HPC documentation"]
    C["Cluster-specific documents"]
    I["Reusable ingestion pipeline<br/>Import · Parse · Chunk · Index · Update · Remove"]
    D["Knowledge database<br/>Cluster-scoped document collections"]
    R["Retrieval interface<br/>MCP / API / other compatible interface"]
    A["Agent or harness"]
    G --> I
    C --> I
    I --> D
    D <--> R
    R <--> A
~~~

The intention is to build a reusable RAG pipeline, not one immutable knowledge index associated with a single cluster.

When adapting to another cluster, the infrastructure should support:

1. Registering the relevant document sources.
2. Importing and indexing those sources.
3. Updating documents when upstream information changes.
4. Removing outdated or irrelevant information, including its indexed representation.
5. Retrieving knowledge applicable to the selected cluster and authorized user.
6. Reusing the underlying ingestion and retrieval software.

The exact ingestion pipeline, file formats, indexing strategy, embeddings, database and collection mechanism are open implementation decisions.

General HPC information may remain reusable across environments, while local documentation must be identifiable and appropriately scoped. Retrieval should distinguish source identity, authority, cluster applicability and freshness.

For example, generic scheduler documentation may describe an operation that a local cluster policy restricts. The support assistant should ground its answer in the applicable site policy, not blindly rely on generic documentation.

#### Static knowledge versus live information

| Knowledge retrieved through RAG | Current evidence retrieved through software tools |
| --- | --- |
| How the cluster operates | Current node or scheduler state |
| Which resource and access policies apply | Current jobs, resources and storage utilization |
| Documented failure patterns and prior solutions | Current logs, errors and operational conditions |
| Expected procedures and escalation guidance | Actual outcomes of permitted operations |

RAG provides knowledge about the environment, not authoritative real-time state. Live tools provide current evidence. The two must be used together when the question requires both.

Confidential administrative material must not become accessible to the researcher-support application merely because it shares the same underlying RAG infrastructure.

#### References

AMD HPC Assistant demonstrates a shared managed knowledge-retrieval MCP and an alternative local ChromaDB index. AskALCF demonstrates documentation-grounded support, integration of knowledge and live tools, and indexing of documentation across facilities.

These are potential foundations for the ingestion and retrieval design, not preselected technologies.

### 6.2 Skills Library — General HPC skills and cluster-specific skills

#### Purpose

The Skills Library provides reusable procedural expertise. Skills can contain task guidelines, diagnostic procedures, decision criteria, tool references, reporting requirements and escalation instructions.

RAG and structured skills are complementary:

| RAG | ToC / Skills |
| --- | --- |
| Retrieve relevant information across a broad corpus. | Guide the agent through a known task or procedure. |
| Answers: what should the agent know? | Answers: how should the agent work? |
| Useful for questions with varying knowledge requirements. | Useful for repeatable workflows with established guidance. |

The original ToC-based navigation and structured SKILL.md approach is retained. A skill can contain concise guidance and point to more detailed references that the agent loads when needed.

#### General and cluster-specific separation

~~~mermaid
flowchart TB
    G["General HPC skills<br/>Job management, environment discovery, log investigation, user assistance"]
    C["Cluster-specific skills<br/>Local scheduler procedures, resource rules, software setup, escalation"]
    L["Active skills library for target cluster<br/>ToC + SKILL.md packages"]
    A["Agent or specialized harness"]
    G --> L
    C --> L
    L <--> A
~~~

| General skills (illustrative) | Cluster-specific skills (illustrative) |
| --- | --- |
| Investigate a failed job | Interpret site-specific scheduler records and error patterns |
| Discover an execution environment | Follow local software module and environment setup procedures |
| Understand job and resource management | Apply local queue, account and allocation rules |
| Handle researcher support requests | Follow facility-specific reporting and escalation procedures |
| Interpret operational evidence | Use local tool references and known issue guidance |

A general failed-job investigation skill could guide the agent to identify the job, retrieve its status, inspect permitted logs, determine whether resource or environment errors are involved and explain the evidence.

The cluster-specific counterpart supplies relevant local procedures, scheduler details, log locations, known issues and escalation channels. The general investigative methodology should remain reusable.

#### Illustrative skill organization

~~~text
failed-job-investigation/
├── SKILL.md
└── references/
    ├── diagnostic-procedure.md
    ├── tool-reference.md
    ├── escalation-rules.md
    └── report-format.md
~~~

This is a conceptual example, not an approved directory specification. General and cluster-specific resources may be packaged or discovered in different ways during implementation.

Skills can instruct the agent to retrieve relevant documents from the RAG system or invoke appropriate software tools. They provide structured guidance while allowing the agent to adapt its reasoning.

A skill is not a security boundary. Tool authorization and operational constraints must be enforced outside the agent's textual instructions.

#### References

AMD's generic and site-specific skills, RIKEN's modular plugin and facility skill packs, and AMD's separate skill-based training-job diagnosis work provide relevant precedents.

The earlier GVSoC development skill work also informs the preference for structured guidance, references and navigation rather than loading a large undifferentiated knowledge corpus into the model context.

### 6.3 Software Tools — Common interfaces and cluster-specific implementations

#### Purpose

The third component provides executable, reusable software that allows agents to observe live cluster information and carry out approved operations systematically.

Instead of forcing the agent to discover the environment by generating arbitrary shell commands, HAAI should expose common operations as structured capabilities.

Illustrative shared capabilities include scheduler queries, job status and permitted log access, node information, storage usage and software environment discovery.

The initial support assistant should primarily need read-only tools. Privileged administrative writes, automated remediation and comprehensive health-management tooling are outside the baseline PoC.

#### Interface abstraction

~~~mermaid
flowchart TB
    A["Agent / specialized harness"]
    I["Common software tool interface"]
    subgraph T["Reusable capability families"]
        J["Scheduler and job tools"]
        S["Storage tools"]
        E["Environment and operational tools"]
    end
    subgraph B["Cluster-specific implementations"]
        L["Slurm adapter"]
        P["PBS adapter"]
        O["Other / future adapters"]
    end
    C["Target HPC environment"]
    A <--> I
    I <--> T
    T <--> B
    B <--> C
~~~

A common interface should express what an agent wants to accomplish rather than require the application to hard-code the target cluster's exact commands for ordinary operations.

The following are examples of possible interfaces, not finalized names or schemas:

| Illustrative interface | Slurm implementation example | PBS implementation example |
| --- | --- | --- |
| get_job_status() | Query squeue or sacct | Query qstat |
| get_available_queues() | Query partitions | Query queues |
| get_node_status() | Query Slurm node information | Query PBS node information |
| get_storage_usage() | Use relevant filesystem or quota integration | Use relevant filesystem or quota integration |
| get_job_logs() | Resolve and retrieve authorized logs | Resolve and retrieve authorized logs |

The adapter would interpret results in a form that is meaningful to the consuming agent or harness. The degree of normalization and the treatment of scheduler-specific semantics remain implementation decisions.

Not all operations can be meaningfully generalized. Genuinely cluster-specific tools may be exposed separately when relevant to the selected environment.

The objective is not to implement every possible adapter during the PoC. It is to establish a reusable interface and a working implementation for the test environment without unnecessarily binding applications to that environment.

#### Skills, MCP and plugins

These are complementary mechanisms rather than consecutive development stages:

| Mechanism | Purpose |
| --- | --- |
| Skills | Provide task expertise and procedural guidance. |
| Scripts and APIs | Implement actual executable operations and programmatic interfaces. |
| Model Context Protocol (MCP) | Expose tools, resources or retrieval capabilities through a standardized interface to compatible agents. |
| Plugins | Package and distribute skills and tool integrations. |

A skill may instruct an agent to invoke an MCP-exposed tool; a plugin may distribute both. The underlying tool implementation does not need to be synonymous with a particular agent runtime.

No final packaging or interface mechanism has been selected.

#### References

AMD HPC Assistant's local HPC MCP bridge provides an especially relevant reference for structured, bounded cluster interaction. RIKEN and Purdue RCAC provide additional examples of common and facility-specific integrations. The DOE IRI Facility API and PSI/J illustrate reusable interfaces backed by system-specific implementations.

These precedents should guide a source-level investigation rather than automatically determine the implementation stack.

## 7. Layer 2 — Specialized Harnesses

The long-term architecture places specialized harnesses above the shared foundation. Each harness combines common capabilities with the application-specific requirements needed for reliable operation.

Depending on the application, a harness may include additional software tools, task-specific guidelines, hooks, linters, execution controls, approval mechanisms, validation tests, reporting and escalation procedures.

~~~mermaid
flowchart LR
    A["Understand task"] --> P["Plan"]
    P --> E["Execute approved actions"]
    E --> V["Verify outcome"]
    V --> R["Report or escalate"]
~~~

*Illustrative administrative execution pattern, not a mandatory sequence for every harness.*

Knowledge tells the agent what to know. Skills provide procedural guidance. Tools provide executable capabilities. Harnesses determine how a specific application operates, how its actions are controlled and how its outcomes are verified.

For V2, only the lightweight support harness required by the initial PoC is in scope. It should combine retrieval, skills, live tool selection, evidence-based answering and escalation without becoming a monolithic framework.

Application-specific logic should not be placed in the shared foundation merely because the first application uses it. Conversely, capabilities that are genuinely reusable should not be trapped in the support application.

## 8. Layer 3 — Administrative applications

The original application examples remain part of the long-term vision, but they are not all part of the current development backlog.

### 8.1 Researcher support — Initial application

**Purpose:** Help researchers answer questions about cluster usage, policies, job issues and common failures through authoritative documentation, structured procedures and permitted live information.

The application aims to reduce repetitive support effort while providing useful, evidence-grounded guidance to researchers.

It is the initial demonstration because it exercises all three components of the foundation without requiring privileged administrative operations.

### 8.2 Cluster debugging — Future illustrative application

**Purpose:** Assist administrators in investigating operational faults, collecting diagnostic evidence and identifying possible causes.

A future debugging harness could combine relevant documentation, site-specific skills, logs, metrics, incident records and structured diagnostic tools. It would distinguish diagnosis from corrective action and escalate sensitive operations for appropriate approval.

This is not a V2 implementation target. Existing Kubernetes and cluster-health initiatives are separate. HAAI should not duplicate them; any later integration must be considered in the context of those systems and actual administrative needs.

### 8.3 Automated routine checking — Future illustrative application

**Purpose:** Reduce repetitive manual checks and improve operational consistency.

A future harness could run deterministic checks on a schedule or in response to events, assess results against expected conditions, and use agent reasoning to investigate abnormalities or explain outcomes.

Established health checks should not be replaced by LLM reasoning simply because HAAI is an agentic infrastructure.

This application is also deferred.

### 8.4 Why the harnesses differ

| Dimension | Researcher support | Cluster debugging | Routine checking |
| --- | --- | --- | --- |
| Harness type | Assistance-oriented | Investigative | Automation-oriented |
| Trigger | Researcher question | Administrator request or incident | Scheduled or event-driven check |
| Agent reasoning | Medium to high | High | Low to medium |
| Execution style | Retrieve, interpret and explain | Adaptive investigation | Mostly predefined checks |
| Verification | Source and answer accuracy | Diagnostic evidence | Deterministic tests |
| Human involvement | Escalate unresolved requests | Review and approve corrective actions | Review abnormalities |
| V2 priority | Initial PoC | Deferred | Deferred |

Additional administrative needs, such as onboarding, storage management and reporting, remain potential future applications. Their priorities will be determined later.

## 9. Initial PoC — Researcher-support assistant

### 9.1 Purpose and rationale

The initial assistant is a concrete application to guide and validate Layer 1 development. It is not the final product identity of HAAI.

| Foundation requirement | How the support use case exercises it |
| --- | --- |
| RAG | Retrieve authoritative documentation and policies. |
| Skills | Follow structured support and troubleshooting procedures. |
| Software Tools | Retrieve current job, resource and environment information. |
| Integration | Combine knowledge, procedural guidance and operational evidence in a single request. |
| Cluster independence | Adapt the resources and tools to a different environment without redesigning the application. |
| Operational safety | Begin with permitted, primarily read-only information access. |
| Reuse of existing work | Study and adapt AMD HPC Assistant and AskALCF where appropriate. |

The initial assistant should be useful enough to provide a coherent demonstration while keeping the engineering effort centered on the shared foundation.

### 9.2 Proposed logical architecture

~~~mermaid
flowchart TB
    U["Researcher question"]
    A["Researcher-support assistant<br/>Lightweight support harness"]
    subgraph F["Reusable Layer 1 foundation"]
        K["Knowledge Base<br/>Documentation and policies"]
        S["Skills Library<br/>Procedural guidance"]
        T["Software Tools<br/>Live cluster information"]
    end
    P["General HPC resources + active cluster-specific resources"]
    C["Test cluster"]
    R["Evidence-grounded answer<br/>Sources, explanation, next steps or escalation"]
    U --> A
    A <--> K
    A <--> S
    A <--> T
    P --> F
    T <--> C
    A --> R
    R --> U
~~~

The assistant determines which capabilities are appropriate for the request. Some questions need only documentation; others require live evidence and structured investigation.

The support harness should be scoped to authorized user-level information and operations. A researcher-facing application must not inherit privileged administrative access from the shared infrastructure.

### 9.3 Illustrative user scenarios

These scenarios demonstrate intended behavior rather than functionality already implemented. Exact support questions, tool contracts and evaluation cases will be selected during implementation planning.

#### Scenario A — Knowledge retrieval

**Researcher:** What are the maximum job durations and resource allocation policies on this cluster?

The assistant identifies the applicable cluster, retrieves the relevant authoritative policy from RAG and provides an answer with supporting sources. Generic scheduler information should not override local rules.

~~~mermaid
flowchart LR
    Q["Policy question"] --> R["Retrieve applicable documents"]
    R --> E["Check source and applicability"]
    E --> A["Answer with sources"]
~~~

This primarily demonstrates pluggable knowledge retrieval and site-specific grounding.

#### Scenario B — Live information

**Researcher:** Why is my job still waiting in the queue?

The assistant retrieves the authorized current job state and relevant scheduler information. If necessary, it retrieves local scheduling policies to explain the observed state.

It should distinguish evidence returned by the scheduler from inferred explanations and avoid promising an exact start time when the system does not provide one.

~~~mermaid
flowchart LR
    Q["Pending job question"] --> T["Retrieve current job state"]
    T --> K["Retrieve relevant policies if needed"]
    K --> A["Explain evidence and limitations"]
~~~

This demonstrates the combination of live software tools and documentation.

#### Scenario C — Integrated investigation

**Researcher:** My job failed shortly after starting. Can you help me understand what went wrong?

~~~mermaid
flowchart TB
    Q["Failed-job question"]
    A["Support assistant"]
    R["RAG<br/>Relevant documentation and known issues"]
    S["Skills<br/>Structured investigation procedure"]
    T["Software tools<br/>Permitted job records and logs"]
    E["Correlate evidence"]
    O["Explain likely cause, supporting evidence and suggested next steps<br/>Escalate when unresolved"]
    Q --> A
    A <--> R
    A <--> S
    A <--> T
    R --> E
    S --> E
    T --> E
    E --> O
~~~

The skill guides the investigation, the tools supply current or historical evidence from the user's job, and the knowledge base supplies applicable documentation and known issue guidance. The assistant reasons over these inputs to explain likely causes and propose appropriate next steps.

This is the most complete illustration of why HAAI requires all three foundation components, rather than only a RAG chatbot.

It is user-level troubleshooting, not privileged cluster diagnosis.

### 9.4 Keep the initial application lightweight

The main development effort belongs to the infrastructure rather than the presentation layer.

A compatible existing agent can potentially provide the initial interaction interface. A separate chatbot frontend, Slack integration, sophisticated multi-agent architecture and comprehensive support workflow are not necessary baseline deliverables.

The support harness only needs enough task-specific guidance, permissions, verification and reporting to demonstrate that the foundation works coherently.

The deployment location, agent client and interaction interface remain open.

## 10. Design philosophy and operational boundaries

### 10.1 Cluster independence

Keep general infrastructure separate from cluster-specific knowledge, procedures, software implementations and policies. The test cluster must not dictate the permanent architecture.

Cluster-specific adaptation is expected. Universal compatibility without appropriate integration and validation is not assumed.

### 10.2 Modularity and application independence

Build reusable components rather than a monolithic administrative assistant. The three foundation components should be separately maintainable and extensible, with specialized harnesses consuming them through appropriate interfaces.

Develop the foundation through the initial support application, but do not couple it unnecessarily to that application.

### 10.3 Agent legibility

The architecture draws on the concept of agent legibility discussed in OpenAI's [Harness Engineering article](https://openai.com/index/harness-engineering/): make the environment systematically understandable, navigable and accessible to agents.

HAAI applies this to HPC operations through retrieval, structured skills, and executable tools.

### 10.4 Agent-agnostic design

The reusable infrastructure should not inherently depend on one LLM or agent runtime. Compatible agent clients should be able to consume relevant capabilities through appropriate interfaces.

The choice of initial model, agent framework, client and distribution mechanism remains open. Agent-agnostic design does not mean all agents will have identical capabilities or behavior.

### 10.5 Deterministic execution and independent verification

Use software for operations that can be reliably performed and verified deterministically. Use agents where interpretation, reasoning, planning and adaptation add value.

A task is not complete merely because an agent reports success. Outcomes should be verified against appropriate evidence, acceptance criteria or software checks.

For researcher support, answer quality includes whether claims are supported by applicable sources and actual tool evidence.

### 10.6 Human oversight, permissions and auditability

Security applies across all layers; it is not a fourth core component of Layer 1.

Each application should receive only the knowledge and operations needed for its role. The support assistant's scope is distinct from a privileged administrator's scope.

Sensitive actions require appropriate authorization, software-enforced boundaries and human oversight. Text instructions and agent-side permission prompts alone do not constitute a sufficient server-side security boundary.

The exact authentication, authorization, auditing and deployment mechanisms have not been selected.

### 10.7 Build on existing implementations

Study relevant codebases, extract or adapt useful components where feasible, and avoid developing existing capabilities unnecessarily.

The goal is not to recreate AMD HPC Assistant or AskALCF as a whole. It is to develop a coherent, reusable infrastructure for multiple possible administrative applications.

Existing non-agentic software should also be considered when it already solves an operational problem reliably.

## 11. Development environment and PoC evaluation

### 11.1 Test-cluster-first development

**HAAI will initially be developed and validated on a test cluster, rather than GAAS or Wildfly. After development and suitable validation, the platform can be adapted and brought to larger HPC systems.**

The aim is an infrastructure usable across different clusters, subject to the relevant adaptations and validation. The target cluster's scheduler, storage, software environment, policies and access controls may differ from those of future deployments.

| Environment | Role |
| --- | --- |
| Test cluster | Initial development and validation of the foundation and support PoC. |
| GAAS / Wildfly | Examples of larger target systems for later adaptation and deployment. |
| Other clusters | Potential future deployments through reusable infrastructure and relevant cluster-specific integrations. |

The actual test-cluster configuration, initial workload and deployment sequence beyond the test-cluster-first direction remain to be established.

### 11.2 What constitutes a successful PoC?

The PoC should demonstrate the foundation rather than only show that an LLM can answer a few questions.

| Evaluation dimension | Intended demonstration |
| --- | --- |
| Modularity | Knowledge, skills and software tools can be maintained and extended separately. |
| Knowledge portability | Document sources can be added, updated, removed or replaced without rewriting the retrieval pipeline. |
| Skill portability | General skills can be reused and cluster-specific skills configured separately. |
| Tool portability | Common tool interfaces are separated from cluster-specific implementations. |
| Integration | A support request can use RAG, skills and live tools coherently. |
| Accuracy | Answers are grounded in authoritative documentation and actual operational evidence. |
| Safety | The support assistant cannot exceed its authorized knowledge and operation scope. |
| Reusability | The infrastructure is not tightly coupled to the first application. |

These are concept-level success criteria, not a finalized test plan or quantified acceptance thresholds.

A working PoC on one cluster establishes baseline functionality, but does not independently prove cluster portability.

An alternative cluster profile or mocked adapter was discussed as a possible additional way to exercise configuration and abstraction before deploying on a second actual cluster. Such tests can demonstrate parts of the portability design but do not replace real cross-cluster validation.

### 11.3 Deployment remains open

AMD's local-agent and login-node deployment models provide useful references. HAAI has not committed to either model, nor to a managed service, hybrid architecture or particular hosting location.

Agent runtime placement, model inference location, data exposure, cluster access and service deployment are separate concerns.

Shared login nodes should not become hosts for unrestricted, resource-consuming agent services. Operational access and any heavy computation must respect the facility's policies.

### 11.4 Evaluation beyond the baseline

AIOpsLab's controlled fault-injection and evaluation methodology, and AOBench's emphasis on role-aware operational correctness, were identified as possible future references for administrative harness evaluation.

They do not introduce a commitment to build a fault-injection system or privileged diagnostic application during the current PoC. The test environment can support further controlled evaluation when that becomes relevant.

## 12. Future vision and self-improvement

### 12.1 A growing ecosystem

The original vision is that HAAI's value accumulates as future applications reuse and contribute to the foundation.

~~~mermaid
flowchart LR
    subgraph P["Initial PoC"]
        direction BT
        F1["Shared foundation"] --> H1["Support harness"] --> A1["Support application"]
    end
    subgraph E["Expansion"]
        direction BT
        F2["Expanded foundation"] --> H2["Existing harness"]
        F2 --> H3["Additional harness"]
        H2 --> A2["Existing application"]
        H3 --> A3["New application"]
    end
    subgraph V["Future ecosystem"]
        direction BT
        F3["Continuously maintained foundation"] --> H4["Collection of specialized harnesses"]
        H4 --> A4["Growing collection of applications"]
    end
    P --> E --> V
~~~

*Conceptual evolution, not a fixed roadmap.*

| Component | Potential growth |
| --- | --- |
| Knowledge Base | Additional documentation, policies, known issues and operational knowledge. |
| Skills Library | More reusable procedures and specialized expertise. |
| Software Tools | Additional structured operational interfaces and cluster adapters. |
| Harnesses | Task-specific workflows, execution controls and verification. |
| Applications | Additional administrative capabilities based on actual facility needs. |

A new application may reveal reusable capabilities that can be incorporated into the shared foundation after review, rather than duplicated across projects.

### 12.2 AskALCF-inspired self-improvement — Deferred

AskALCF's research on evaluating production interactions and attributing failures to specific components provides a useful future direction.

Once the baseline works, HAAI could potentially analyze interactions, execution traces and feedback to identify which part of the system needs improvement.

~~~mermaid
flowchart TB
    A["Applications using HAAI<br/>Interactions, traces and feedback"]
    F["Failure analysis"]
    K["Knowledge gap<br/>Missing or outdated information"]
    S["Skill gap<br/>Incomplete procedural guidance"]
    T["Tool gap<br/>Missing or unreliable operation"]
    O["Other failure sources<br/>Retrieval, model or harness"]
    R["Review, validate and approve proposed improvements"]
    B["Update appropriate foundation component or application"]
    A --> F
    F --> K & S & T & O
    K & S & T & O --> R
    R --> B
    B --> A
~~~

| Possible failure source | Example |
| --- | --- |
| Knowledge | Necessary documentation is missing, outdated or inappropriate for the cluster. |
| Retrieval | Relevant documentation exists but is not retrieved. |
| Skill or guidance | The procedure is incomplete or fails to direct the agent to appropriate evidence. |
| Tool | The operation is unavailable, fails or returns insufficient information. |
| Model or harness | The agent misinterprets evidence or application logic fails. |

Not every incorrect response implies that the foundation should change. Failure attribution is necessary to avoid introducing inappropriate modifications.

For example, repeated incorrect answers about storage quotas might reveal missing policy documentation. The system could propose adding a relevant authoritative source, which an administrator reviews before inclusion.

A human-reviewed improvement process is preferable to unrestricted autonomous self-modification, particularly for operational knowledge, access rules and privileged tools.

**Self-improvement is explicitly deferred until the baseline infrastructure is functional.** It is a future idea, not an initial PoC deliverable.

## 13. Engineering references

This section preserves the relevant findings from the HAAI reference investigation. The primary references guide current development; supporting and deferred references remain available for future planning.

The described capabilities reflect the documentation and repository information reviewed during concept development, not a new source-code audit or validation on the test cluster. No project is a selected dependency solely by appearing in this section.

### 13.1 AMD HPC Assistant — Primary implementation reference

Repository: [silogen/hpc-assistant](https://github.com/silogen/hpc-assistant)

AMD's agent-agnostic HPC Assistant targets facilities including LUMI and Frontier, primarily supporting HPC users and AMD GPU performance workflows. Its combination of knowledge retrieval, generic and site-specific skills, and bounded cluster operations closely resembles the proposed HAAI foundation.

| HAAI component | AMD implementation discussed |
| --- | --- |
| Knowledge Base | Managed remote document-retrieval MCP or locally built ChromaDB index |
| Skills Library | Generic and site-specific SKILL.md packages and supporting references |
| Software Tools | HPC MCP bridge exposing controlled cluster operations over SSH |
| Cluster portability | Reuse of common architecture with site-specific skills and configuration |
| Deployment | Local-agent and login-node modes |
| Safety | Bounded tool operations, path limits, output/rate limits and agent permission rules |

The HPC MCP bridge exposes operations for scheduler information, job submission, compute execution and bounded file/log access. It uses existing SSH authentication and can reuse SSH connections through multiplexing.

#### Local deployment

~~~mermaid
flowchart LR
    A["Local agent + skills"] --> M["Local HPC MCP bridge"]
    M <-->|"SSH"| L["Login node"]
    L --> S["Slurm scheduler"] --> C["Compute nodes"]
    A <--> K["Knowledge retrieval MCP"]
~~~

The documented local mode installs the bridge alongside the user's agent and communicates with the cluster through SSH; no agent runtime or bridge installation is required on the cluster for this mode.

Local code exploration can avoid repeatedly traversing the shared filesystem, provided that the working copy is actually local. The setup workflow registers tools, configures the agent and verifies connectivity. The documented synchronization scripts use rsync with a dry-run default and no deletion mirroring.

This is relevant both to the HAAI software-tool component and to the existing HPCC Agent Set-Up Package's local-agent approach.

References: [Local mode](https://github.com/silogen/hpc-assistant/blob/main/docs/LOCAL-MODE.md), [HPC MCP bridge](https://github.com/silogen/hpc-assistant/tree/main/hpc-mcp).

#### Login-node deployment

AMD also supports running the agent process on the login node with skills, knowledge MCP and agent permission rules. Model inference may be served elsewhere; agent runtime location and LLM inference location are different.

The documented setup routes include Lmod environment modules, a setup wizard and manual configuration. AMD nevertheless recommends local deployment for wider use, noting the potential impact of unrestricted agent filesystem exploration and the limitations of prompt-based or command-pattern permission rules.

Data staying on the cluster filesystem does not necessarily mean that it is never sent to an external model provider.

References: [On-cluster setup](https://github.com/silogen/hpc-assistant/blob/main/docs/on-cluster-setup.md), [Safety](https://github.com/silogen/hpc-assistant/blob/main/docs/safety.md).

#### RAG and backend configuration

The LUMI deployment demonstrates a shared knowledge-retrieval service exposed through MCP. The local ChromaDB alternative illustrates how sites may maintain their own index.

Earlier inspection found a discrepancy between parts of the Frontier documentation and the setup code: the inspected configuration used a local ChromaDB backend while some older documentation described no knowledge-base server. The actual runtime behavior was not tested.

References: [Backend documentation](https://github.com/silogen/hpc-assistant/blob/main/docs/backends.md), [Setup configuration](https://github.com/silogen/hpc-assistant/blob/main/setup/config.sh).

#### Relevance and limitations

AMD is the strongest initial candidate for investigating reusable components across all three foundation pillars. We should examine what can be reused, what requires generalization and what remains specific to the existing assistant.

The reviewed AMD integrations emphasize Slurm, AMD GPU workflows and ordinary researcher permissions. They cannot simply be assumed to support all schedulers, hardware environments or privileged administrative operations.

HAAI should learn from the implementation without inheriting a fixed facility, scheduler, model or agent-client dependency unnecessarily.

### 13.2 AskALCF — Primary support and RAG architecture reference

References: [Official documentation](https://docs.alcf.anl.gov/support/get-help/askalcf/), [SC26 research](https://sc26.supercomputing.org/proceedings/workshops/workshop_pages/ws_hust123.html), [Benchmark repository](https://github.com/argonne-lcf/askalcf-benchmarks).

Argonne's AskALCF combines documentation-grounded retrieval with an HPC operations MCP server. Its orchestration layer selects whether a request requires knowledge retrieval, live machine/job information, or both.

~~~mermaid
flowchart TB
    U["Researcher question"] --> A["AskALCF orchestration LLM"]
    A <--> R["RAG over facility documentation"]
    A <--> M["HPC operations MCP<br/>Live information"]
    A --> O["Grounded support response"]
~~~

This directly informs the initial HAAI support use case and the distinction between static knowledge and live evidence.

The reviewed descriptions also identify documentation from multiple facilities and common retrieval capabilities exposed through web and MCP interfaces. This is relevant to managing reusable knowledge infrastructure across different clusters.

The SC26 self-improvement research examines production interactions and attributes failures to categories such as missing knowledge, retrieval problems, prompting, model behavior and tool execution. This is the inspiration for the deferred improvement process in Section 12.2.

The public benchmark repository is a concrete starting point for investigating support evaluation. Availability of the complete production implementation has not been established.

HAAI differs in its explicit Skills Library and in treating the reusable foundation as the main deliverable rather than the support application alone.

### 13.3 RIKEN HPC Agentic SDK — Modular skills and facility integrations

Repository: [RIKEN-RCCS/HPC-Agentic-SDK](https://github.com/RIKEN-RCCS/HPC-Agentic-SDK).

RIKEN's SDK focuses mainly on HPC software development, benchmarking, profiling and optimization, while also providing facility-specific skills and shared operations/documentation MCP capabilities.

Relevant findings include modular plugins, the bundled HPC Rookery integration, facility-specific packs for Fugaku, HOKUSAI, R-CCS Cloud and RIKYU, and distribution to multiple agent clients through plugin mechanisms.

Its strongest relevance is the separation of common capabilities from specialized and facility-specific extensions. It is a supporting reference for the Skills Library, tool organization and distribution rather than an administrative application selected for adoption.

### 13.4 DOE IRI Facility API — Cluster-independent interfaces

References: [Architecture](https://doe-iri.github.io/iri-facility-api-docs/architecture/), [Python implementation](https://github.com/doe-iri/iri-facility-api-python).

The IRI Facility API provides standardized interfaces through which different facilities expose resources, capabilities, status and operations. The reference implementation separates common API contracts from facility-specific implementations.

~~~mermaid
flowchart TB
    A["Application or agent"] <--> I["Common facility interface"]
    I <--> X["Facility A adapter"]
    I <--> Y["Facility B adapter"]
    I <--> Z["Facility C adapter"]
~~~

This is a useful architectural precedent for HAAI's common software interfaces and cluster-specific adapters.

It is not assumed to cover every privileged administrative operation HAAI might eventually need. The abstraction pattern is the key reference.

### 13.5 Additional foundation references

| Project | Relevance |
| --- | --- |
| [AMD Agentic Diagnosis for LLM Training at Scale](https://rocm.blogs.amd.com/software-tools-optimization/maxtext-slurm-agentic-diagnosis/README.html) | Composable diagnostic skills for job-log triage, time-series system diagnosis and performance analysis; useful for procedural skill design, not a commitment to cluster diagnostics. |
| [Purdue RCAC MCP infrastructure](https://docs.rcac.purdue.edu/agentic-ai/mcp_servers/) / [rcac-mcp](https://github.com/PurdueRCAC/rcac-mcp) | Separate operations, documentation and data-transfer MCP services. The previously discussed plugin-based redesign was described as planned, not verified as shipped. |
| [ExaWorks PSI/J](https://github.com/ExaWorks/psij-python) | Portable job-submission interface across schedulers such as Slurm and PBS; useful precedent for scheduler abstraction, not comprehensive administration. |
| [CSCS FirecREST](https://github.com/eth-cscs/firecrest-v2) | Programmatic REST access to HPC resources. |
| [HPC Skill Hub](https://github.com/hwang595/hpc-skill-hub) | Reusable skill packaging, metadata, examples and validation information; local applicability still requires review. |

### 13.6 Deferred administrative application and evaluation references

These projects were identified during the broader reference investigation. They remain useful for the long-term vision, but should not expand the current Layer 1 scope or duplicate existing cluster-health work.

| Project | Relevance and limitation |
| --- | --- |
| [NERSC Perlmutter-Agent](https://sc26.supercomputing.org/proceedings/workshops/workshop_pages/ws_odalt102.html) | HPC incident investigation using orchestration, specialized agents, site-specific skills and operational data tools. The earlier review found a publication, not a confirmed public codebase. Reported workflow completion was distinguished from independently established diagnostic accuracy. |
| [HolmesGPT](https://github.com/HolmesGPT/holmesgpt) | Configurable incident-investigation toolsets, evidence gathering, alerts and reporting; HPC adaptation and authorization would be required. |
| [NVIDIA Alert Triage Agent](https://github.com/NVIDIA/NeMo-Agent-Toolkit/tree/develop/examples/advanced_agents/alert_triage_agent) | Event-driven diagnostic workflow with monitoring and hardware-related tools. Earlier research noted the toolkit's end-of-life status; use as architectural inspiration rather than a selected dependency. |
| [Microsoft AIOpsLab](https://github.com/microsoft/AIOpsLab) | Controlled test environments, fault injection and independent evaluation of operational agents; microservice-oriented, not a ready-made HPC validation system. |
| [AOBench](https://mskazemi.gitlab.io/projects/aobench/) | Proposed HPC operations benchmark emphasizing reproducible state, permissions and task correctness; described as research in preparation, with full artifacts not established as available. |
| [LBNL Node Health Check](https://github.com/mej/nhc) | Conventional deterministic node-health checks; a potential future integration rather than functionality to recreate. |
| [Event-Driven Ansible](https://docs.ansible.com/projects/rulebook/en/latest/introduction.html) | Event-triggered deterministic operational automation and approved actions. |

### 13.7 Reference-to-component mapping

| HAAI component | Main references for current investigation |
| --- | --- |
| Knowledge Base | AMD HPC Assistant, AskALCF |
| Skills Library | AMD HPC Assistant, RIKEN HPC Agentic SDK, AMD Agentic Diagnosis |
| Software Tools | AMD HPC Assistant, IRI Facility API, Purdue RCAC, PSI/J, FirecREST |
| Initial support harness | AMD HPC Assistant, AskALCF |
| Cluster independence | IRI Facility API, AMD site configurations, RIKEN facility packs |
| Future improvement | AskALCF |
| Future diagnostic and routine-check applications | Perlmutter-Agent, HolmesGPT, NVIDIA Alert Triage, NHC, Ansible |
| Future evaluation methodology | AIOpsLab, AOBench |

**Current priority:** AMD HPC Assistant and AskALCF. Supporting references should be consulted where they address concrete design questions, not treated as a requirement to integrate every project.

## 14. Expected impact

| Impact | Intended benefit |
| --- | --- |
| Operational efficiency | Reduce repetitive administrative work and routine support effort. |
| Accuracy and consistency | Ground actions and answers in established procedures, authoritative information and independent evidence. |
| Knowledge retention | Maintain operational documentation, procedures and verified solutions in reusable infrastructure. |
| Researcher support | Provide more consistent assistance and potentially faster resolution of common usage issues. |
| Development reuse | Reduce duplication when building subsequent administrative applications. |
| Portability | Reuse the foundation when supporting different HPC clusters. |
| Extensibility | Add capabilities and specialized harnesses without redesigning the whole platform. |

These are intended outcomes, not demonstrated performance improvements. Actual usefulness, accuracy, adoption and workload reduction must be assessed through selected applications and evaluation.

The immediate PoC demonstrates the baseline infrastructure and its integration; it does not establish every long-term benefit.

## 15. Relationship with other HPCC agentic projects

HAAI is a separate project from ARISE and the existing HPCC Agent Set-Up Package.

| Project | Primary purpose |
| --- | --- |
| [HPCC Agent Set-Up Package](https://github.com/QuangPham2404/HPCC-Agent-Set-Up-Package) | Establish safe agent connectivity, workspace integration and project operating practices for researchers. |
| [ARISE-HPCC](https://github.com/QuangPham2404/HPCC-ARISE) | Provide researcher-facing scientific workflow assistance, experimentation and advanced optimization capabilities. |
| HAAI | Provide reusable infrastructure upon which specialized administrative tools and applications can be developed. |

All three share related principles of agent legibility, structured access, modularity and reliable software verification. They are not assumed to have mandatory technical dependencies on one another or to require a merger.

The HAAI support PoC is a consumer of an administrative foundation, not a replacement for ARISE's scientific research workflow platform.

## 16. Concept decisions and open implementation decisions

### 16.1 Agreed concept decisions

| Decision | Agreed direction |
| --- | --- |
| Product identity | Shared agentic administration infrastructure, not one universal administrative agent. |
| Long-term architecture | Shared Foundation → Specialized Harnesses → Administrative Applications. |
| Current priority | Layer 1 baseline PoC comprising RAG, Skills Library and Software Tools. |
| Initial use case | Researcher-support assistant to guide, integrate and validate the foundation. |
| Application scope | Lightweight support-specific harness; primarily read-only user-level support. |
| Cluster diagnostics | Deferred; avoid duplication or interference with existing cluster-health and Kubernetes initiatives. |
| Development environment | Develop and validate on a test cluster first, not GAAS or Wildfly. |
| Cluster portability | Fundamental architectural pillar; separate general resources and interfaces from cluster-specific resources and implementations. |
| RAG direction | Reusable ingestion and retrieval with pluggable, cluster-scoped document sources. |
| Skills direction | General HPC skills plus cluster-specific skills, retaining structured skill and ToC guidance. |
| Tools direction | General reusable capabilities and interfaces plus cluster-specific implementations or tools. |
| Reference-driven development | Investigate and reuse existing implementations where suitable rather than start everything from scratch. |
| Principal references | AMD HPC Assistant and AskALCF. |
| Verification | Use deterministic software and authoritative evidence where appropriate. |
| Security and oversight | Software-enforced permissions, appropriate access scopes and human oversight. |
| Future improvement | AskALCF-inspired reviewed improvement is deferred until the baseline works. |

The Cluster Profile is the accepted conceptual way of discussing the separation of cluster-specific resources; its concrete representation is not selected.

### 16.2 Open implementation decisions

| Engineering area | Decisions to investigate |
| --- | --- |
| Test environment | Actual test-cluster characteristics, access conditions and first supported operations. |
| Knowledge sources | Initial document corpus, formats, authority, freshness and permission scopes. |
| RAG pipeline | Ingestion, chunking, indexing, retrieval, update/removal, database and embedding choices. |
| Cluster profiles | Concrete representation, configuration/loading and how cluster-specific resources are selected. |
| Skills | Organization, ToC/navigation, initial skill set, distribution and general/site-specific separation. |
| Software tools | Common contracts, adapter design, cluster-specific tools, initial tool set and result normalization. |
| Tool interfaces | Scripts, APIs, MCP, plugins or combinations; how to expose them to compatible agents. |
| Reuse | Which AMD, AskALCF or other components are available and suitable to adopt or adapt. |
| Support harness | Minimal workflows, source verification, evidence handling, escalation and response behavior. |
| Agent and deployment | Initial client/model, local or managed architecture, runtime placement and data handling. |
| Security | Concrete authentication, authorization, access boundaries, audit and resource safeguards. |
| Evaluation | Detailed cases, acceptance criteria, tests for accuracy, integration, permissions and portability. |
| Further applications | Which additional harnesses to develop after the baseline PoC and senior feedback. |
| Self-improvement | Whether and how to implement failure attribution, reviewed updates and evaluation after the baseline is functional. |

No final technical stack, package structure, development milestone schedule or implementation dependency has been selected.

## 17. Consolidated concept

HAAI is a modular, extensible and cluster-agnostic infrastructure for developing reliable agentic administration applications on HPC systems.

The long-term architecture separates a shared foundation of knowledge, skills and software tools from specialized harnesses and the applications they support.

The primary development objective is a functional Layer 1 PoC. The knowledge infrastructure should support pluggable cluster-specific documents; the Skills Library should separate reusable general HPC procedures from local guidance; and the software-tool infrastructure should distinguish common capabilities and interfaces from cluster-specific implementations.

Development will initially take place on a test cluster, with the aim of adapting the infrastructure to larger and different systems after validation. Cluster independence is a core design requirement throughout development.

A lightweight researcher-support assistant is the initial application. It provides a focused use case that exercises documentation retrieval, procedural skills and live operational tools while avoiding unnecessary privileged access and overlap with existing cluster-health initiatives.

AMD HPC Assistant is the principal implementation reference for the foundation. AskALCF is the principal architectural reference for support, knowledge retrieval and live operations integration. Other existing projects inform specific design questions. A self-improvement process inspired by AskALCF remains a deferred possibility.

The initial assistant is not the ultimate product. HAAI's reusable infrastructure should remain application-independent so that future administrative harnesses can build upon it.

**Develop the shared foundation through a concrete researcher-support use case, while ensuring that the resulting infrastructure remains application-independent and cluster-agnostic.**

This V2 concept is the basis for subsequent implementation planning and development.
