# HAAI — Skills Library Infrastructure Design (PoC 1)

| Item | Record |
| --- | --- |
| Status | Approved architectural baseline; implementation and verification pending |
| Design review | 23–24 December 2026; software stack confirmed in follow-up review |
| Scope | HAAI Layer 1 — reusable Skills Library infrastructure and read-only MCP exposure |
| Roadmap | [PLAN.md](../../PLAN.md), particularly W2.2 and subsequent W2.4–W2.5 |
| Product context | [IDEA.md](../../IDEA.md) |
| Related design | [RAG-DESIGN.md](RAG-DESIGN.md), [RAG-LOCK-DESIGN.md](RAG-LOCK-DESIGN.md) |
| Authority | Source of truth for Skills Library PoC 1 architecture and subsequent implementation plan and TASK specifications |

This document consolidates the project lead's interactive Skills Library design review. It specifies the required architecture, operational semantics and initial verification boundaries; it is not evidence of implementation or deployment. Illustrative paths, configuration keys, metadata, versions and implementation techniques may be refined during development while preserving the agreed behaviour. Material changes require project-lead review.

## Contents

1. [Objective and scope](#1-objective-and-scope)
2. [Reference implementations](#2-reference-implementations)
3. [System architecture and component boundaries](#3-system-architecture-and-component-boundaries)
4. [D1 — Library organization and skill packages](#4-d1--library-organization-and-skill-packages)
5. [D2 — Catalogue, registry and validation](#5-d2--catalogue-registry-and-validation)
6. [D3 — Publication and maintenance lifecycle](#6-d3--publication-and-maintenance-lifecycle)
7. [D4 — Administrative interfaces and coordination](#7-d4--administrative-interfaces-and-coordination)
8. [D5 — MCP exposure and context engineering](#8-d5--mcp-exposure-and-context-engineering)
9. [D6 — Deployment, permissions and configuration](#9-d6--deployment-permissions-and-configuration)
10. [PoC acceptance criteria](#10-poc-acceptance-criteria)
11. [Deferred work and implementation discretion](#11-deferred-work-and-implementation-discretion)
12. [Decision register](#12-decision-register)

## 1. Objective and scope

The Skills Library is HAAI's reusable repository of **procedural knowledge**: maintained instructions, supporting references and optional helper scripts that teach consuming agents how to approach tasks. The primary engineering deliverable is the infrastructure for storing, discovering, validating, publishing, maintaining and serving skill packages, not a particular collection of skills or a particular researcher-support assistant.

The initial researcher-support harness is the first consumer. Future debugging, monitoring and other administrative applications should be able to use the library without changes to its core.

### Design principles

- **Infrastructure portability, not mandatory content portability:** every cluster uses the same implementation with independently maintained local skill content, analogous to the RAG knowledge bundle. Generic and cluster-specific content can coexist; infrastructure does not determine which skills a cluster administrator should install.
- **Filesystem-first:** packages are ordinary directories, not database records. A database, vector index or dedicated LLM is unnecessary for PoC 1.
- **Admin-controlled publication:** researchers access approved published snapshots; source files and administrative operations remain under administrator control.
- **Application-independent:** neither the library core nor its MCP interface depends on one harness, model, scheduler, hardware vendor or cluster.
- **Progressive disclosure:** agents discover concise descriptions, activate selected skills, and retrieve additional material only as needed.
- **Reuse before building; keep the baseline lightweight:** adopt established skill packaging and relevant infrastructure patterns, not an entire third-party agent ecosystem.
- **Independent verification:** test library behaviour, publication and remote retrieval independently of Layer 2.

### PoC boundary

In scope: filesystem-based skill packages, validation, automatic Markdown catalogue, publication-state registry, individual skill snapshots, manual maintenance CLI, read-only MCP discovery/search/retrieval, admin-controlled configuration and test-cluster hosting, lightweight publication coordination, and independent portability tests.

Out of scope: authoring a comprehensive HPC skill collection, deployment to production clusters, a full support harness, tool execution, privileged operations, automated skill generation, advanced search/benchmarking and production authentication. Initial representative skills are needed to exercise the infrastructure, but their exact selection and content are subsequent decisions.

## 2. Reference implementations

| Reference | Pattern of interest | HAAI decision |
| --- | --- | --- |
| [Agent Skills specification](https://agentskills.io/specification) | Portable `SKILL.md` package format and progressive disclosure | Adopt the standard package structure; keep HAAI metadata extensions optional where possible |
| [AMD HPC Assistant](https://github.com/silogen/hpc-assistant) | Generic and site-specific skills, supporting references, local installation into agent skill directories | Adopt packaging and authoring patterns; do not require users to install a local copy |
| [HPC Skill Hub](https://github.com/hwang595/hpc-skill-hub) | Library discovery, registry, quality gates, optional read-only MCP access | Adapt the registry, validation and discovery ideas; no external registry dependency or community marketplace |
| [RIKEN HPC Agentic SDK](https://github.com/RIKEN-RCCS/HPC-Agentic-SDK) | Independent capabilities and facility-specific packages distributed to different clients | Adopt application-independence and modularity; no mandatory client plugin marketplace |
| [HAAI RAG baseline](RAG-DESIGN.md) | Independent cluster bundles, unified configuration, admin CLI, centralized read-only MCP and maintenance coordination | Reuse appropriate patterns/utilities while respecting the different publication and concurrency requirements |

These are design references, not a commitment to incorporate their code or dependencies. Review licensing and compatibility before any direct code or skill-content reuse; preserve required notices. The native MCP Skills extension is not a requirement for the first PoC; ordinary MCP tools provide a stable baseline for clients already used by HAAI.

## 3. System architecture and component boundaries

```mermaid
flowchart TD
    Admin["Authorized administrator / future admin agent"]
    Source["Editable skills/"]
    CLI["Admin CLI"]
    Core["Library core: discover, validate, reconcile, publish, retrieve"]
    Registry["Publication registry"]
    Catalogue["Generated CATALOG.md"]
    Pub["Published skill snapshots"]
    MCP["Read-only Skills MCP server"]
    Consumer["Researcher agent / other compatible harness"]
    Admin -->|Direct file operations| Source
    Admin --> CLI
    CLI --> Core
    Source --> Core
    Core --> Registry
    Core --> Catalogue
    Core --> Pub
    MCP -->|Read-only core API| Core
    Consumer <-->|MCP over approved connection| MCP
```

| Component | Responsibility |
| --- | --- |
| Editable source library | Authoritative skill package content maintained by administrators |
| Library core | Filesystem discovery, metadata parsing, deterministic validation, catalogue generation, publication and read-only retrieval |
| Registry | Persistent machine-readable publication state, snapshot identity and change detection |
| Catalogue | Human-/agent-readable administrative navigation and overview derived from source packages and registry state |
| Published snapshots | Independent copies of approved packages served to consumers |
| Admin CLI | Manual validation, reconciliation, publication, status and foreground server startup |
| Skills MCP server | Thin read-only interface to discovery, suggestions and retrieval |
| Consuming harness | Selects capabilities, decides context to load, interprets instructions and orchestrates authorized operations |

CLI and MCP are separate interfaces to one library core; do not duplicate core logic or introduce an additional interaction-wrapper service. The MCP layer must not contain harness-specific orchestration.

### Approved baseline software stack

Reuse the runtime and MCP stack already verified for RAG PoC 1; implement the Skills Library core as lightweight Python filesystem-management software. The current RAG baseline is recorded in [PROGRESS.md](../../PROGRESS.md) (RAG-01 and RAG-05), [implementation/pyproject.toml](../../implementation/pyproject.toml) and [implementation/uv.lock](../../implementation/uv.lock).

| Component | Selected baseline | Role / reuse decision |
| --- | --- | --- |
| Runtime | Managed CPython 3.12 | Reuse the RAG runtime; PRACE system Python 3.9 was insufficient for the existing MCP SDK |
| Environment and dependency management | `uv`, reproducibly locked dependencies | Reuse the established environment/setup approach |
| Storage | Native Linux filesystem | Ordinary directories and files; no database, specialized filesystem snapshot service or external storage backend |
| File discovery and path handling | Python `pathlib`, `os` | Discover packages, resolve bounded paths, inspect permissions and perform filesystem operations |
| Snapshot management | Python `shutil`, `pathlib`, `os`; HAAI-owned publication logic | Stage, copy, activate and retire independent per-skill package copies |
| Content integrity and change detection | Python `hashlib` (SHA-256) | Record and compare deterministic package content checksums |
| Registry | JSON, Python `json` | Persistent publication state; atomic replacement of the registry |
| Skill frontmatter and configuration | YAML, PyYAML (RAG baseline: 6.0.5) | Safe parsing of skill metadata and instance configuration |
| Admin catalogue | Markdown generated by Python | Derive navigation and status from actual source packages and registry |
| Validation and search | Python library core | Deterministic package checks and lightweight metadata/keyword matching |
| Admin CLI | Python command-line entry point, following RAG conventions | Expose the six approved operations |
| Maintenance coordination | Native filesystem locking (candidate: Python `fcntl.flock()`) | Verify suitable locking and atomic replacement semantics on the actual PRACE filesystem; exact primitive remains an implementation decision |
| MCP interface | Official Python MCP SDK, `mcp` 1.30.0 (RAG locked baseline), using SDK-provided FastMCP | Reuse the tested SDK and server pattern, with Skills-specific tools calling the library core |
| Remote access | Streamable HTTP over approved SSH forwarding | Reuse the existing remote-access topology |

The SDK handles MCP protocol and transport, not publication, validation or skill search. No LangChain, ChromaDB, Chroma-MCP, embedding model, dedicated LLM, separate interaction wrapper or specialized publication framework is required. PyYAML and the SDK are already dependencies of the verified RAG environment; the Skills Library should reuse compatible versions and remain independently operable without importing the RAG package, accessing its data, or running its server. Share environment/tooling where suitable without coupling the component implementations. Exact packaging layout and any justified dependency changes are implementation details, subject to compatibility verification and preservation of the accepted RAG baseline.

### Relationship to other HAAI components

| Component | Responsibility | Example in job-failure support |
| --- | --- | --- |
| RAG | Retrieve authoritative documentation and facts | Site policy, supported software versions, partition limits |
| Skills | Provide procedural knowledge and decision guidance | How to investigate different failure causes |
| Software Tools | Supply executable, bounded capabilities and operational evidence | Query job status, accounting or logs |
| Layer 2 harness | Decide what to consult and how to combine it | Select a skill, retrieve evidence, reason and answer |

Skills should refer to agreed capability/interface names rather than tool implementation internals; no premature coupling to software tools that have not yet been designed. Avoid unnecessary duplication of cluster facts in skills when RAG can supply them. The library does not invoke RAG or tools, run bundled scripts, or orchestrate workflows. A skill is guidance, not execution authorization. The initial harness will be responsible for using available MCP capabilities and appropriate context-loading instructions.

## 4. D1 — Library organization and skill packages

### D1.1 Independent bundles

One reusable codebase serves independently deployed cluster-specific libraries. Each administrator manually copies, creates, edits and removes the skills appropriate to their own cluster, just as administrators supply different documents to RAG. The same skill may be copied to another deployment and adapted locally. Duplication is acceptable in exchange for clear ownership and isolation.

Do not hardcode PRACE, GAAS, Wildfly, Slurm, PBS or any facility-specific assumptions into the reusable core. Do not require a mandatory classification hierarchy, capability matching, automatic applicability filters, shared multi-cluster registry or cross-cluster synchronization. Optional category and compatibility information is useful for navigation and agent selection, but the administrator's choice of content and publication determines availability.

Conceptual per-deployment layout (not the source repository's fixed implementation tree):

```text
cluster-skills/
  config.yaml          # unified admin configuration
  skills/              # editable canonical skill packages
    job-debugging/
      SKILL.md
      references/
      scripts/
      assets/
      tests/           # optional maintainer tests
    module-management/
      SKILL.md
  published/           # generated active snapshot storage
  registry.json        # generated publication state
  CATALOG.md           # generated admin navigation/dashboard
  ...                  # instance-scoped coordination/runtime artifacts
```

Cluster data, generated state and runtime artifacts are separate from reusable implementation code. Do not commit sensitive cluster files or runtime artifacts into the project source repository.

### D1.2 Package format

Follow the Agent Skills format, with the singular filename `SKILL.md`. Each skill is a uniquely named directory. Only `SKILL.md` is required; other folders need not exist if unused.

| Entry | Purpose |
| --- | --- |
| `SKILL.md` | YAML frontmatter (at least name and description) and Markdown procedural instructions |
| `references/` | Detailed supporting material loaded on demand |
| `scripts/` | Optional executable helper source for use by an authorized consumer; never executed by the library server |
| `assets/` | Templates or other supporting resources |
| `tests/` | Optional HAAI maintainer convention, not a required Agent Skills component or user-facing runtime resource |

Use a flat skill directory layout for initial implementation. Names must be unique and satisfy the format specification. Metadata such as category, author, compatibility and version may be present, but do not make a custom scheduler or cluster taxonomy compulsory. Publication revision tracking is separate from any author-supplied version string.

### D1.3 Skill authoring and context engineering contract

- A description communicates what the skill does **and when it should be used**, using recognizable task/domain terms to support routing.
- The main instructions provide a concise procedure, assumptions, prerequisites, relevant capability references, verification steps and appropriate escalation or uncertainty handling.
- Detailed or specialized material belongs in supporting files. Instructions state when each file is needed rather than asking the agent to load everything.
- Skill guidance must respect cluster policies; it must not be treated as permission to execute operations or bypass restrictions.
- Keep packages reasonably self-contained. Use explicit relative references to packaged resources; use RAG for site documentation and tools for live evidence as applicable.
- Skill descriptions and optional metadata are used for discovery; do not inject every full skill or supporting file into model context.

## 5. D2 — Catalogue, registry and validation

### D2.1 Source-of-truth separation

The editable package files are authoritative for skill content. The registry is authoritative for which validated snapshot is currently published. The catalogue is a generated view, not a separately maintained source of instructions or publication decisions.

The registry records skill identity, publication state, publication revision/checksum and the active snapshot identity when published. It supports detecting added, removed or changed source packages relative to published state. Exact serialization is an implementation detail. Track versions at publication; retaining all historical versions is not required. Checksums identify content, not authorship, safety or correctness.

### D2.2 Admin catalogue

Generate `CATALOG.md` from a scan of the editable library and registry state. It is both a table of contents for humans/future admin agents and a lightweight Markdown overview/dashboard. Include totals and per-skill name/link, concise description, optional category/applicability where provided, publication state, validation state and indication of unpublished changes or missing source where applicable.

Illustrative entry:

| Skill | Description | Category / scope (if declared) | Publication | Validation |
| --- | --- | --- | --- | --- |
| [job-debugging](skills/job-debugging/SKILL.md) | Diagnose failed or pending jobs | Scheduler | Published; source modified | Last checked: passed |

Display unknown/not yet validated or outdated validation evidence honestly rather than reporting a pass for untested or changed source content. If the source is missing, indicate this without inserting a broken link as though it were valid. Include unpublished and invalid packages for administrative visibility. The catalogue is not exposed wholesale through the researcher MCP interface.

Catalogue and registry are generated/maintained by CLI/core operations, never edited by hand as part of normal skill maintenance. Direct filesystem changes become reflected in the catalogue on reconciliation or another successful maintenance action.

### D2.3 Validation

`validate` operates on one skill or all source packages and produces actionable diagnostics.

| Check | PoC behaviour |
| --- | --- |
| Structural | Required file exists, valid identity, matching directory/frontmatter name, no duplicate identity |
| Syntactical | Parse YAML safely; required name and description exist and satisfy the adopted package specification |
| Referential | Check identifiable explicit relative packaged-file references where mechanically feasible; report missing or unsafe references |
| Package/read safety | Reject unsafe paths, symlinks that could escape package boundaries, inappropriate or unsupported entries for published retrieval, and malformed state; apply reasonable resource limits |

Validation does not execute scripts, assess semantic correctness, certify safety, or run an LLM. Script correctness belongs to separate functional tests; skill selection and instruction effectiveness belong to separate behavioural evaluation. Administrator review is still necessary. Tests are development artifacts and are not exposed as user resources by default.

Publication must validate the exact material it will expose, so that edits between validating and copying cannot silently publish unchecked content.

## 6. D3 — Publication and maintenance lifecycle

### D3.1 Snapshot model

A snapshot is an independent copy of an individual skill package at publication time, not a full-library copy or another editable source. Stage and validate the copy before activation. A published snapshot must be immutable to normal HAAI operations until replaced or retired.

MCP exclusively uses the active published snapshot recorded by the registry. It cannot retrieve directly from the editable source, an unpublished snapshot, a temporary staging location or unrelated files. Ordinary source edits never change the existing published view automatically.

Conceptually, an active snapshot may reside under `published/<skill>/<revision>/`, with an atomic registry update selecting that revision. Exact physical layout is flexible; this does not require retaining historical snapshots. Retire and safely clean obsolete copies when no request is using them.

The snapshot mechanism is HAAI-owned Python logic over ordinary Linux files, not a filesystem-native snapshot, backup or version-control service. The expected publication sequence is:

1. Acquire the instance maintenance lock and check the requested source.
2. Stage an independent package copy (e.g. `shutil.copytree()` after safe source/path checks); validate the exact staged contents and compute a deterministic SHA-256 package checksum.
3. Move the valid staged copy into its final immutable revision location before activation.
4. Activate that revision by atomically replacing the registry; the old active revision, if any, is not modified in place.
5. Regenerate the derived catalogue, retire obsolete snapshots when safe, and release coordination locks.

Unpublication first atomically deactivates the registry entry, then safely retires the inaccessible snapshot and updates the catalogue. Neither operation edits the canonical source package or republishes unrelated skills. Validation failures before activation preserve the previous valid state.

Write the complete replacement registry into a temporary file on the same filesystem and use `os.replace()` for atomic activation/deactivation, subject to verified host filesystem semantics. Coordinate writers and readers separately from this atomic replacement; replacing one file alone does not ensure safe snapshot retirement or multi-file crash recovery. Handle interrupted operations without exposing staging or inconsistent state.

### D3.2 State transitions

```mermaid
stateDiagram-v2
    [*] --> Unpublished: add source and refresh
    Unpublished --> Published: validate and publish snapshot
    Published --> Unpublished: unpublish
    Published --> Published: source edit does not alter snapshot
    Unpublished --> [*]: delete source and refresh
```

Normal administrator workflow:

| Operation | Procedure and result |
| --- | --- |
| Add | Copy a new package to `skills/`; refresh discovers it as unpublished. Publish explicitly after review and validation. |
| Edit | Unpublish the skill first for planned maintenance; edit source files; validate and publish to activate a new snapshot. Other skills remain available. |
| Remove | Unpublish, delete the source directory manually, then refresh to remove its inactive registry/catalogue entry. |
| Unpublish | Disable all subsequent discovery and retrieval for this skill, then retire its active snapshot; retain editable source. |
| Publish | Validate source/staged snapshot; activate the new revision of only that skill; update registry and regenerate catalogue. Do not rebuild or change unrelated skills. |
| Refresh | Reconcile filesystem observations, registry and catalogue. Never implicitly publish, unpublish or replace a valid active snapshot. |

If an admin accidentally edits or deletes the source of an active published skill, surface the discrepancy through refresh/status and catalogue; retain the last approved snapshot until explicit maintenance. A missing unpublished source may be removed from the registry on refresh. A missing published snapshot or invalid registry entry is an integrity failure, not permission to fall back to source.

A failed validation or staged publication must not activate an invalid snapshot. Preserve the existing approved state if it was published before the operation; otherwise leave the skill unpublished. Report failures accurately. If catalogue generation fails after activation, disclose the resulting partial outcome and repair the derived catalogue with refresh; the registry and valid snapshot, not a stale catalogue, govern user retrieval.

### D3.3 Consistency expectations

- Each skill can be published/unpublished independently while the service is running.
- Changes are visible to **subsequent** calls without restarting the MCP server. Avoid indefinitely cached discovery metadata.
- Every MCP access path checks active publication state; knowing an unpublished skill's name must not bypass the registry.
- A call already authorized and in flight may complete against its coherent snapshot; unpublication cannot revoke previously retrieved content from an agent's context.
- Return publication identity/revision with retrieved material. A caller should be able to detect changed revisions across calls; support checking the expected revision or an equivalent consistency mechanism when fetching supporting files. If a revision is no longer active, reject the stale request rather than silently combining unrelated revisions.
- Catalogue is derived admin state; it must not be used as a user access-control list.

## 7. D4 — Administrative interfaces and coordination

### D4.1 CLI contract

The CLI is a convenience and consistency layer over the filesystem. Admins add, edit and remove source directories directly. There is no need for separate init, inspect, list, add, edit or delete commands in the first PoC.

```bash
haai-skills validate [name]
haai-skills refresh
haai-skills publish <name>
haai-skills unpublish <name>
haai-skills status
haai-skills serve
```

| Command | Required behaviour |
| --- | --- |
| validate [name] | Deterministic checks on one or all source packages, with failures and useful diagnostics; no publication or script execution |
| refresh | Rescan, detect source/snapshot discrepancies, reconcile registry entries as appropriate and regenerate catalogue; does not change the active published set |
| publish <name> | Validate and stage one reviewed skill, activate its snapshot and update derived state; fail safely |
| unpublish <name> | Deactivate the skill, remove/retire active snapshot access and update derived state; retain source files |
| status | Report library health, available/published/unpublished counts, invalid or dirty source state, snapshot/registry inconsistencies, maintenance condition and server status when determinable |
| serve | Launch an independent read-only MCP server in foreground; stop via Ctrl+C; no implicit publication |

An empty supplied skills directory is valid: runtime-generated files/directories may be created by explicit maintenance as needed, with no distinct init command. Exact CLI flags, diagnostics and output formatting can be selected during implementation. The CLI uses the same library core as the MCP server; only the CLI/authorized host operations mutate state.

### D4.2 Lightweight maintenance lock and atomic activation

Unlike RAG, the Skills Library must permit individual publication maintenance while its read-only server is running. Do not reuse the RAG service-lifetime exclusive-lock rule. Reuse appropriate per-instance coordination and diagnostics patterns only where suitable.

- Serialize mutating CLI operations against the same deployment using a lightweight instance-scoped lock; separate deployments do not share locks.
- Keep snapshots immutable, stage new material off the active path, and atomically activate/deactivate registry state after required checks.
- Coordinate readers with activation/retirement so a request sees a complete, consistent active snapshot, never a partially copied package or half-written registry. Use an appropriate short synchronization mechanism or safe snapshot lifetime discipline; avoid deleting material still in use.
- Reject conflicting mutations or wait in a bounded, documented manner. Normal completion and handled failure must release owned locks. Do not clear a live lock or assume elapsed time proves its owner is dead.
- Do not silently recover corrupt state or expose unvalidated content; report failures and document safe administrator-led recovery. Specific lock primitive, cleanup strategy and recovery details can be selected during implementation. No new lock-management CLI commands are mandated.

Native Linux file locking (e.g. `fcntl.flock()` on a stable per-instance lock file) is the first candidate, not a finalized primitive. Verify contention, reader/retirement coordination, process exit and filesystem support in the actual test environment; do not assume identical semantics on every parallel or shared filesystem. Reuse suitable RAG utilities only if compatible with the shorter coordination lifetime. If the candidate cannot meet the acceptance criteria, choose a suitable lightweight alternative within the approved architecture or escalate a material change.

This is a filesystem coordination mechanism, not a security sandbox or multi-host distributed lock. No service restart should be required to publish/unpublish an individual skill under normal operation.

## 8. D5 — MCP exposure and context engineering

### D5.1 Thin read-only tool interface

Use a simple HAAI-owned MCP server backed by the library core, reusing RAG's official Python MCP SDK 1.30.0 baseline with its built-in FastMCP and Streamable HTTP transport. Confirm compatibility in the Skills implementation; no separate third-party FastMCP package is required. MCP tools are thin wrappers that validate requests and call read-only core functions, analogous to RAG's `retrieve_docs` wrapper. Do not reuse the RAG retrieval backend or expose its administrative functions. Use conventional MCP tools to support existing clients rather than requiring native skill-extension support.

| Tool (logical contract) | Returns |
| --- | --- |
| `list_skills()` | Published skill names, concise descriptions and optional relevant metadata/revision; no full instructions |
| `search_skills(query)` | Bounded, relevant published skill suggestions and the metadata needed to choose; no full instructions |
| `get_skill(name)` | The selected active snapshot's `SKILL.md`, with identity/revision and appropriate resource references |
| `get_skill_file(name, path)` | One explicitly requested, permitted supporting resource from the active snapshot, with revision identity |

Use simple deterministic metadata/keyword search initially. Exact scoring, result limits and optional parameters are implementation details; no vector database, embeddings or additional LLM are required. Return no-match/invalid-request states honestly rather than inventing a skill. Retrieval must be restricted to real, allowed package-relative paths, rejecting traversal, absolute paths and attempts to access files outside an active package. Set reasonable request/result/file-size limits and handle unsupported file types clearly. Text instructions, references and helper source are the initial focus; additional asset formats can be supported as needed.

The MCP server does not expose admin functions or execute scripts, shell commands or tools. Returning a script's contents is not executing it. No direct browse of the editable directory, internal registry or administrative catalogue is exposed. The server must enforce these restrictions by its interface and core access path, not by prompting consumers to behave.

### D5.2 Discovery, activation and expansion

1. Consuming harness receives a task and decides whether procedural guidance is useful.
2. It lists or searches available published skills using concise metadata. The search tool suggests; it does not autonomously pick and execute a workflow.
3. The harness selects a relevant skill and requests only its main instructions.
4. The selected skill guides which additional references, scripts or assets are needed; the harness requests them individually if necessary.
5. The harness combines instructions with RAG evidence and separately authorized software tools to complete the user's task, with verification/escalation as appropriate.

A remote skill returned from ordinary MCP is context data, not necessarily a natively installed skill in every client. Later Layer 2 integration must explicitly instruct agents how/when to consult the library; automatic skill activation is not promised by the protocol alone. Native local distribution or native MCP Skills support may be considered later without changing the canonical package format.

## 9. D6 — Deployment, permissions and configuration

### D6.1 Independent native deployment

Use the same deployment philosophy as RAG: reusable implementation and one independent bundle per cluster, hosted initially on the test-cluster login node under normal user-level permissions and approved policy. Users' agent harnesses run locally and connect over the approved SSH-forwarded path to the read-only MCP service (Streamable HTTP, consistent with RAG). Neither a personal skills repository clone nor a local skill installer is required. Foreground service startup/shutdown via Ctrl+C is sufficient for the first PoC. Persistent hosting or production deployment requires separate authorization.

Use the established managed Python 3.12 / `uv` environment and reproducible dependency locking approach (Section 3). The Skills service is independently deployable and runnable without a RAG database/process; avoid requiring RAG-specific dependencies for Skills functionality. Verify runtime and filesystem behaviour on PRACE before acceptance.

Use one administrator-owned configuration file per instance, with infrastructure defaults, for bundle paths, server binding/port and applicable search/retrieval limits. No mandatory capability-based cluster profile or separate configuration for each subcomponent.

Illustrative example:

```yaml
name: test-cluster
library:
  source: ./skills
  published: ./published
  registry: ./registry.json
  catalogue: ./CATALOG.md
server:
  host: 127.0.0.1
  port: 8011
```

Exact keys and ports are not selected; avoid conflicts with the RAG server and other services. An illustrative tunnel is `ssh -N -L 8011:127.0.0.1:8011 user@test-cluster`. Verify actual Python/dependency compatibility, resource use, filesystem permissions, network path and cluster policy. Do not bypass restrictions if login-node deployment is blocked.

### D6.2 Administrative boundary and data protection

Cluster administrators own the source, snapshots, registry, catalogue, configuration and lifecycle. Enforce ownership/write restrictions using host filesystem permissions; the retrieval interface has no write or administrative operations. Researchers may read approved skill content but cannot modify the canonical or published libraries through the service or ordinary unauthorized filesystem access.

Only content authorized for all intended test consumers should be published. A restricted test endpoint and approved SSH forwarding can follow the RAG PoC's initial deployment boundary; institutional authentication, role-specific publication/access and production security review are deferred. Do not bind an unauthenticated service to an unrestricted public interface. Read-only is not confidentiality: retrieved skills may be copied by clients or sent to their model provider. No secrets, privileged procedures unsuitable for the intended audience, or confidential artifacts should be served indiscriminately. Publication management is not a substitute for actual tool/OS permissions.

## 10. PoC acceptance criteria

These criteria operationalize the agreed design and should become the basis of the subsequent implementation plan. They do not imply any tests have already passed.

| ID | Acceptance criterion | Required evidence |
| --- | --- | --- |
| AC1 | Filesystem-based independent library | Discover valid packages and optional resources without a database; add/remove directories manually; handle empty library |
| AC2 | Deterministic validation | Accept valid examples; reject malformed frontmatter, invalid identity and unsafe/missing explicit package references as applicable; no script execution |
| AC3 | Catalogue/registry | Generated catalogue includes descriptions, admin links and truthful publication/validation/dirty status; refresh detects changes without implicit publication |
| AC4 | Per-skill lifecycle | Exercise add, publish, unpublish, edit, republish and remove; verify snapshots are independent from source, published revision is tracked and unrelated skills remain unchanged |
| AC5 | Maintenance and failure safety | Exercise invalid publication, conflicting admin operations and reads during maintenance; never expose staged, partially copied, corrupt or unpublished material; demonstrate safe failure and recovery |
| AC6 | MCP discovery/routing | List/search return concise published metadata only; task-specific search suggestions and no-match handling; discovery updated after publication changes |
| AC7 | On-demand MCP retrieval | Retrieve one selected SKILL.md and one supporting file separately; revision identifiable; reject stale/unsafe paths and unpublished access even when names are known; do not execute supplied code |
| AC8 | CLI and server lifecycle | Exercise all six commands; foreground launch and Ctrl+C shutdown; status reports real state; publication changes available without server restart |
| AC9 | Portability and isolation | Run two independent configured instances with different content using the same infrastructure code, verify their registries/catalogues and MCP visibility are isolated; no hardcoded cluster changes |
| AC10 | Test-cluster / client demonstration | With appropriate authorization, connect a compatible user-side agent/MCP client via approved connection and demonstrate discovery, selected instruction retrieval and supporting-file retrieval; verify intended read-only exposure |
| AC11 | Foundation independence | Demonstrate library core/CLI/MCP functionality without RAG, other operational tools, a specific LLM or the HAAI support harness running |

Record actual commands, tests, environment and observed failures in assigned TASK progress reports and PROGRESS.md following the repository workflow. Two simulated/local bundles demonstrate configuration isolation, not real deployment on multiple physical clusters. Full agent behavioural effectiveness and integration across all Layer 1 components are separate later milestones.

## 11. Deferred work and implementation discretion

Deferred: embeddings/semantic skill search, automatic skill generation/self-improvement, comprehensive agent behaviour benchmarks, external/community ingestion, native client installation/marketplace, advanced skill dependency resolution, cross-cluster sync or automatic taxonomy/capability filtering, historical snapshot retention and automated rollback, web dashboard, persistent production hosting and institution-level authentication.

Implementation discretion: exact code layout under `implementation/`, runtime artifact paths, file schema/serialization, atomic snapshot/lock implementation, CLI flags, logs, search scoring, precise resource and result bounds, dependency pins, optional supporting asset types and representative test packages. Select ordinary details to meet the agreed constraints; escalate material architecture/security/scope changes. Keep implementation planning and actual task/evidence tracking in separate files.

## 12. Decision register

| Decision | Approved direction |
| --- | --- |
| Stack | Native Linux filesystem, managed Python 3.12 + uv, Python standard library + PyYAML, HAAI-owned publication logic, official MCP SDK/FastMCP with Streamable HTTP; reuse RAG runtime/dependency baseline without a runtime dependency on RAG |
| D1 | Standard filesystem skill packages, shared infrastructure with independent cluster content; no mandatory taxonomy or auto-filtering |
| D2 | Generated admin Markdown catalogue, separate publication registry, deterministic structural/syntactical/referential validation |
| D3 | Manual administration; explicit per-skill publication/unpublication via independent approved snapshots |
| D4 | Six-command CLI, shared library core, lightweight maintenance locking and atomic publication, no server downtime for ordinary skill changes |
| D5 | Read-only ordinary MCP tools, metadata-based suggestions and progressive disclosure; no extra orchestration wrapper or script execution |
| D6 | Per-cluster admin-controlled deployment/configuration, approved remote access and foreground service lifecycle for baseline |
| Integration | Skills = procedure, RAG = documentation/facts, tools = executable capabilities, harness = orchestration |
| Portability verification | Two independent deployments of the same infrastructure with different local content; distinguish simulation from actual cross-cluster verification |

Next: prepare the Skills Library implementation plan and assigned TASK specifications, then implement and verify incrementally. This document does not authorize implementation, production deployment or changes to the accepted RAG subsystem on its own.
