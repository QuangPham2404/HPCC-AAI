# HAAI — Software Tools Infrastructure Design (PoC 1)

| Item | Record |
| --- | --- |
| Status | Approved architectural baseline; implementation and verification pending |
| Design review | 25 December 2026 |
| Scope | HAAI Layer 1 — reusable Software Tools Library, bounded execution and native MCP exposure |
| Roadmap | [PLAN.md](../../PLAN.md), particularly W2.3 and subsequent W2.4–W2.5 |
| Product context | [IDEA.md](../../IDEA.md) |
| Related designs | [RAG-DESIGN.md](RAG-DESIGN.md), [SKILLS-DESIGN.md](SKILLS-DESIGN.md) |
| Authority | Source of truth for the Software Tools PoC 1 architecture and subsequent implementation plan and TASK specifications |

This document consolidates the project lead's approved Software Tools design discussion. It defines architecture, interfaces, maintenance and execution guarantees, and verification requirements. It is not evidence that the implementation or deployment has been performed. Illustrative schema keys, paths, limits and technical mechanisms may be refined within the approved constraints. Material changes require project-lead review.

## Contents

1. [Objective and scope](#1-objective-and-scope)
2. [Reference implementations](#2-reference-implementations)
3. [Architecture and software stack](#3-architecture-and-software-stack)
4. [Tool bundles and package contract](#4-tool-bundles-and-package-contract)
5. [Catalogue, registry and validation](#5-catalogue-registry-and-validation)
6. [Publication, maintenance and coordination](#6-publication-maintenance-and-coordination)
7. [Execution engine and governance](#7-execution-engine-and-governance)
8. [Native MCP exposure](#8-native-mcp-exposure)
9. [Configuration, hosting and permissions](#9-configuration-hosting-and-permissions)
10. [PoC acceptance criteria](#10-poc-acceptance-criteria)
11. [Deferred work and implementation discretion](#11-deferred-work-and-implementation-discretion)
12. [Decision register](#12-decision-register)

## 1. Objective and scope

HAAI Software Tools is a reusable, administrator-managed library of **executable capabilities** which agents can discover and invoke through MCP. A tool is a reviewed package providing a bounded operation with machine-readable arguments and result. Typical future applications include retrieving live operational evidence, reading diagnostic results or querying a facility API. It is not a general shell service, workload scheduler, process manager, monitoring system or application-specific agent harness.

The primary engineering deliverable is the infrastructure to organize, validate, publish, host and safely dispatch approved tool packages on different clusters. The initial PoC does not commit to a collection of production HPC tools. Synthetic, harmless, short-running tools exercise the infrastructure during development; actual HPC tool selection is deferred until discussion with the project lead and senior and experience with the Layer 2 harness.

### Design principles

- **Infrastructure portability, independently maintained content:** one reusable library implementation; each cluster supplies the packages appropriate to its environment. No hardcoded scheduler, hardware vendor or facility assumptions, compulsory taxonomy or shared multi-cluster registry.
- **Filesystem-first and administrator-controlled:** packages are ordinary directories; administrators manage source, publication and execution configuration. Agents receive tool definitions and execution results, not executable source or administrative access.
- **Bounded execution rather than generic command access:** a named published capability determines the executable and allowed arguments. No arbitrary shell/command runner or user-chosen executable. Use only reviewed, short-lived, non-privileged and non-sensitive test capabilities in this PoC.
- **Harness-independent:** native MCP tool discovery and invocation; no model, task-specific orchestration or dependency on the first researcher-support harness.
- **Pragmatic reuse:** reuse the Skills publication, path-safety, maintenance and deployment patterns where applicable and the existing RAG/Skills runtime stack; add execution logic without unnecessary frameworks.
- **Empirical tool selection:** wrapping every Linux/HPC command is not inherently beneficial. Dedicated tools can offer reliability, shared tested procedures and controlled access, but excessive tools may increase context and selection overhead. Select valuable capabilities later based on observed use rather than guessing a comprehensive catalogue now.

A bounded tool path does not prevent other tools or a shell in the consuming harness from running commands. HAAI Software Tools is not a replacement for harness permissions, host controls or site policy.

### PoC boundary

In scope: per-cluster bundle, tool packages and definitions, non-executing validation, registry/catalogue, per-tool immutable publication, live maintenance with execution draining, six-command CLI, native MCP discovery and invocation, asynchronous local subprocess dispatch, JSON input/output, execution limits and errors, foreground test-cluster hosting, reproducible verification with synthetic tools.

Out of scope: production HPC tool curation, arbitrary command execution, workloads or batch-job execution, privileged operations, remediation, per-user execution/authorization, persistent tool-call audit history, dashboards, deployment supervision, resource-monitoring services, custom agent routing and harness integration. See Section 11.

## 2. Reference implementations

| Reference | Relevant pattern | HAAI decision |
| --- | --- | --- |
| [AMD HPC Assistant — hpc-mcp](https://github.com/silogen/hpc-assistant/tree/main/hpc-mcp) | Bounded cluster tools, separation of tool interface, scheduler, transport and policy, testable local/SSH execution | Isolate execution and policy from MCP; use callable named capabilities rather than exposing arbitrary shell execution. HAAI central hosting differs from AMD's user-side SSH bridge. |
| [RIKEN HPC Agentic SDK](https://github.com/RIKEN-RCCS/HPC-Agentic-SDK) | Shared operations interface and modular facility adaptations across clients and schedulers | Adopt shared infrastructure and independently maintained packages, not a client plugin marketplace or mandatory facility integration. |
| [AskALCF](https://docs.alcf.anl.gov/support/get-help/askalcf/) | RAG combined with an HPC operations MCP for live machine and job evidence | Maintain the distinction between documents, procedures and operational evidence; no assumption about the unpublished production backend or hosting details. |
| [HAAI Skills Library](SKILLS-DESIGN.md) | Native filesystem, staged publication, metadata/registry separation, verified snapshots, safe generated paths, live maintenance and CLI/MCP adapters | Adopt these proven patterns; extend the coordination policy to cover subprocess execution and draining. |
| [MCP tools protocol](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) | Native tool definitions, input schemas, discovery, invocation and error results | Use the official SDK and native protocol; do not invent a generic execute-tool wrapper. |

These are architectural references, not a commitment to incorporate third-party code, dependencies or particular tools. Review licensing and compatibility before direct reuse; retain required notices.

## 3. Architecture and software stack

```mermaid
flowchart TD
    Admin["Administrator"]
    Src["Editable tools/"]
    CLI["haai-tools CLI"]
    Core["Library core: validate, reconcile, publish, withdraw"]
    Registry["Publication registry"]
    Cat["Generated CATALOG.md"]
    Snap["Published tool snapshots"]
    MCP["Native MCP list/call interface"]
    Gate["Admission, identity and integrity checks"]
    Policy["Input validation and execution limits"]
    Run["Async subprocess engine"]
    Client["Researcher agent / other MCP client"]
    Admin -->|Direct file operations| Src
    Admin --> CLI
    CLI --> Core
    Src --> Core
    Core --> Registry
    Core --> Cat
    Core --> Snap
    Client <-->|MCP over approved connection| MCP
    MCP --> Gate
    Registry --> Gate
    Snap --> Gate
    Gate --> Policy
    Policy --> Run
    Snap --> Run
    Core <-->|Coordinate maintenance and execution| Gate
    Run -->|Bounded result / error| MCP
```

| Component | Responsibility |
| --- | --- |
| Source library | Canonical editable definitions, executable code and resources |
| Library core | Discovery, validation, registry/catalogue reconciliation and publication/withdrawal |
| Registry | Authoritative active publication state and snapshot identity; coordinates admission/withdrawal |
| Catalogue | Generated administrator navigation and status overview |
| Published snapshots | Independent verified copies of approved definitions and executable material |
| Execution governance | Enforce publication, argument schema, admission, runtime and output limits; maintain only current execution state as required |
| Execution engine | Resolve approved entrypoint/runtime, run local subprocess, collect bounded result and clean up |
| Admin CLI | Manual validation, reconciliation, publication, withdrawal, status and foreground serving |
| MCP interface | Thin adapter for native discovery and invocation through library/execution core |
| Harness | Select tools, interpret outputs, use RAG/Skills and orchestrate authorized workflows |

The same library core is shared by CLI and MCP. Do not duplicate core policy inside the transport, require a separate interaction wrapper, or couple the tool library to a specific harness.

### Approved baseline stack

Reuse the verified RAG and Skills environment and packaging conventions. The source of actual dependency versions is [implementation/pyproject.toml](../../implementation/pyproject.toml) and [implementation/uv.lock](../../implementation/uv.lock).

| Component | Selected baseline |
| --- | --- |
| Runtime / environment | Managed CPython 3.12 and uv; shared reproducibly locked environment |
| Storage / paths | Native Linux filesystem; Python pathlib, os, stat |
| Publication | Python standard library filesystem operations; HAAI-managed copies, atomic registry replacement and SHA-256 identity |
| Registry / contract | JSON and Python json; supported JSON Schema validation using existing compatible locked dependencies where possible |
| Definition / configuration | YAML with existing PyYAML (6.0.5 baseline); safe parsing |
| Catalogue | Generated Markdown |
| Coordination | Native filesystem/process locks and atomic state transitions; verified on PRACE storage |
| Execution | Python asyncio subprocess APIs, fixed runtime dispatch, native OS process and signal facilities |
| MCP | Official Python MCP SDK 1.30.0 locked baseline; use its FastMCP facilities where suitable, or SDK native handlers if necessary for dynamic list/call |
| Transport | Streamable HTTP over approved SSH forwarding |
| Administrator CLI | haai-tools entry point following existing RAG/Skills conventions |

No new DB, language model, vector store, external task queue, separate worker service, process monitor, container engine or orchestration framework. Preserve the accepted RAG and verified Skills runtime/behaviour; do not upgrade shared dependencies or regenerate the lockfile unnecessarily. If additional dependencies are genuinely necessary, justify and verify compatibility before approval. The library must be independently importable and operable without importing RAG/Skills runtime packages, starting their services or accessing their bundles. Reuse patterns and appropriate dependency-neutral utilities rather than introducing coupling or unrelated refactoring.

### Relationship to other components

| Component | Responsibility | Example in job-failure support |
| --- | --- | --- |
| RAG | Authoritative documentation and facts | Site policy |
| Skills | Procedures and decision guidance | How to investigate a failed job |
| Software Tools | Executable bounded capabilities and live evidence | Retrieve approved job status information |
| Layer 2 harness | Select, combine, interpret and verify | Choose the relevant procedure, collect evidence and answer |

The Software Tools Library does not query RAG, interpret skill packages, choose its own tools, run workflows or perform application-level reasoning. Skills remain guidance rather than execution authorization. An MCP connection to the Tools Library does not expose RAG or Skills automatically.

## 4. Tool bundles and package contract

### 4.1 Independent bundles

Each cluster administrator creates and maintains a separate filesystem bundle using the same infrastructure. The example below is a deployment layout, not a mandated source repository tree:

```text
cluster-tools/
  config.yaml
  tools/
    calculate-sum/
      tool.yaml
      tool.py
      tests/
    example-probe/
      tool.yaml
      tool.sh
      references/
      assets/
  published/
  registry.json
  CATALOG.md
  .haai-tools.lock
  ...                 # minimal instance-scoped coordination artifacts if needed
```

The source library contains one directory per tool. Administrators add, remove and edit ordinary files directly; no init, list, inspect, add or remove command is necessary. Generated state and test/operational content must be separated from reusable code and excluded from source control where sensitive or runtime-generated. Different bundles must remain isolated even on one host.

### 4.2 Package format and declaration

Each package has one required declarative definition (`tool.yaml`) and its declared entrypoint. Additional source, binaries, Markdown, config files, references and assets are optional. Maintainer tests are optional, not an MCP resource or automatically executed by validation/publication. Package file layout is flexible except for the required manifest and entrypoint conventions.

One package provides one uniquely named MCP capability for PoC 1. Require a stable MCP-compatible name, concise actionable description, runtime, package-relative entrypoint and JSON input schema. Define and validate the mapping from directory identity to advertised name (e.g. hyphenated directory, underscored MCP name); reject duplicates and ambiguous mappings. Exact schema keys and permitted naming rules are implementation details. Optional metadata may assist admin navigation but does not require a taxonomy.

Illustrative declaration:

```yaml
name: calculate_sum
description: Calculate the sum of two numeric inputs.
runtime: python
entrypoint: tool.py
input_schema:
  type: object
  properties:
    a:
      type: number
    b:
      type: number
  required: [a, b]
  additionalProperties: false
timeout_seconds: 5       # Optional; may not exceed instance maximum
```

The manifest is a contract, not executable code. Tool name, description and schema exposed to consumers must derive from the approved snapshot. Inputs are data, never templates for choosing an interpreter, executable path, shell command or extra flags. Supported input schemas must be unambiguous, validated at publication and applied consistently during calls. Support a documented bounded JSON Schema subset if necessary for PoC; reject unsupported constraints rather than silently ignoring them. Do not resolve external schema references over the network.

### 4.3 Supported runtimes and I/O

| Runtime | Dispatch |
| --- | --- |
| Python | Invoke the approved Python entrypoint using the HAAI environment's interpreter |
| Bash | Invoke the approved script with the configured/trusted Bash executable |
| Native executable | Invoke the approved package binary directly (valid executable permissions and host compatibility required) |

All runtimes follow one contract: one JSON object through stdin; one valid JSON value through stdout, mapped to the MCP result; stderr for diagnostics; exit status for success/failure (zero/nonzero). Document any object-envelope convention needed for MCP structured content. Invalid JSON, missing output, nonzero exit, dependency errors, unsupported executable/runtime and launch failures are explicit tool errors, not successful results. Do not expose stack traces or sensitive raw diagnostics indiscriminately.

No arbitrary interpreter paths, caller-provided executable names or custom unrestricted command strings. Other packaged scripts or APIs may be used internally by trusted reviewed tools, under the same host permissions and short-running scope.

### 4.4 Dependencies

Python tools use the existing shared HAAI venv; tools may rely on administrator-provided executables, libraries and software. Administrators manually test tool dependencies and functionality beforehand. Validation does not execute code, install dependencies, probe by running the tool or claim its dependencies work. If a required dependency is absent or incompatible at execution, return a clear bounded error; never auto-install or modify the environment.

Per-tool environments, package managers and automatic dependency resolution are deferred. New shared dependencies require controlled approval and RAG/Skills compatibility verification. Snapshot identity covers the approved package content, not a guarantee that external system dependencies or live data are unchanged.

## 5. Catalogue, registry and validation

### 5.1 Source of truth

Editable package files are authoritative for source content. Generated registry is authoritative for active publication state and approved snapshot identity; catalogue is a derived administrator view.

Record tool identity, advertised name, publication state, revision/checksum, canonical snapshot identity, validation evidence and source-change state as appropriate. Track revision at publication, not merely author-supplied version. Use deterministic package integrity checks that cover executable bytes, definitions, support files, and execution-relevant metadata such as executable permission bits. A hash establishes content identity, not semantic correctness or authorization.

Keep catalogue and registry machine/human readable respectively. No persistent call history, per-call audit log, execution analytics or historical tracking is required.

### 5.2 Admin catalogue and status

Generate `CATALOG.md` as an admin navigation/dashboard view of source and publication state: totals, names, links, concise description, runtime, validation status, publication state/revision, modified or missing source, integrity/coordination diagnostics where relevant. Unpublished and invalid packages remain visible to administrators. The catalogue may show draft source metadata but the researcher-facing MCP list never uses it.

Validation status must not claim a previous check applies to changed content. The catalogue is not a source of instructions for execution, nor exposed to consumers wholesale.

### 5.3 Non-executing validation

`validate` checks one source package or all packages (empty library is valid), with actionable diagnostics.

| Check | Required behaviour |
| --- | --- |
| Structure / identity | Required manifest, declared entrypoint and unique valid identities; no accidental duplicates or ambiguous names |
| Syntax | Safe YAML, expected types and required fields; valid runtime and bounded settings |
| Input contract | Validate supported JSON Schema, required fields, types and applicable restrictions; reject unsupported or unsafe definitions |
| References / entrypoint | Package-relative regular entrypoint of the declared supported runtime; native executable permission requirements; reject missing, absolute, traversal or redirected locations |
| Package safety | Reject symlinks and unsafe file types/paths inside packages; apply bounded file/count/size limits; reject unsafe layout overlap |
| Publication integrity | Deterministic content identity available for validating staged material before activation |

Validation is read-only and never launches scripts, imports tool modules, loads native code, installs dependencies or runs maintainer tests. It does not prove semantic safety or dependency availability. Separate administrator review and functional testing are required before approving a package. Publication revalidates the exact staged copy; source validation alone is insufficient.

## 6. Publication, maintenance and coordination

### 6.1 Per-tool publication

Reuse the Skills snapshot approach, not a full-library copy or new filesystem snapshot service. Publish validates source, builds a private independent staged copy, verifies exact staged material and identity, atomically activates the canonical revision (e.g. `published/<tool-identity>/<revision>`) in the registry, and updates the derived catalogue. Reusable code remains separate from generated state. Published content is treated as immutable, never edited in place.

Initial publication, withdrawal, edit and later publication are explicit administrator operations. The agreed update procedure is withdraw/drain before editing and republishing an active tool. Refuse replacement of an active changed revision unless withdrawn; do not silently activate source edits or expose staged files. An already-current publish may return a clear no-op if integrity is verified. The source can differ without altering the active approved definition; status/refresh report dirty source. Missing source alone is not withdrawal.

A failed validation or activation must not expose unapproved material. If registry or catalogue writes fail, preserve valid publication state and report the actual outcome, rather than assuming success/rollback. No automatic publication or trust in damaged state. Retire only recognizable, safe, unreferenced HAAI-owned generated directories.

### 6.2 Withdrawal and admission control

The project lead approved an infrastructure-side workflow which permits already admitted executions to finish and blocks further executions before retirement:

```mermaid
stateDiagram-v2
    [*] --> Unpublished
    Unpublished --> Published: validate/stage/publish
    Published --> Withdrawing: close admission
    Withdrawing --> Unpublished: existing calls finish; retire
    Unpublished --> Unpublished: edit/validate/refresh
```

For the target tool:

1. Under appropriate coordination, close its admission gate atomically with respect to tool-call admission. Do not advertise it as available while withdrawing.
2. Refuse all new calls, including calls using a cached tool name. Any call which has not been admitted before the gate closes must fail without launching.
3. Allow already admitted calls to complete or reach their enforced timeout and cleanup. Do not deliberately cancel them simply because withdrawal was requested.
4. Only after all such executions are finished, finalize unpublished state and safely retire the snapshot. Keep editable source. Update the catalogue and return an accurate CLI result.
5. Administrator edits source, validates/reviews it, and publishes the replacement explicitly.

The linearization point for admitting a call and closing admission must be well-defined across the CLI and serving process. A call must pin an approved revision for its entire execution; its snapshot may not be retired while the process or tracked descendants still use it. Avoid starvation by refusing new calls before draining. Do not hold an instance-wide exclusive lock for the duration of a subprocess or drain if that blocks unrelated tools. Other published tools remain available throughout maintenance.

Use lightweight filesystem/process coordination compatible with actual PRACE NFS. An illustrative design is a short global registry/admission lock plus per-tool or per-revision execution-lifetime coordination. Exact implementation is delegated, but in-memory server state alone cannot coordinate a CLI process. Prefer a single active serving process per bundle for PoC, with guard against duplicate servers or equivalent verified shared execution limits; independent bundles can serve simultaneously.

Interrupted withdrawal, failed subprocess cleanup or inconsistent registry must fail closed for affected admission. Do not reopen a withdrawing tool or delete a possibly used snapshot automatically. Report clear state, and define a safe retry/recovery using existing admin operations after proving execution is no longer active. Kernel-released locks do not by themselves prove orphaned subprocesses have stopped; account for server failure and descendant lifetime before retirement. No stale-lock age-based override or manual lock-file deletion. Ordinary maintenance must not require MCP restart.

### 6.3 Filesystem and integrity safety

Apply the lessons from the verified Skills review fixes from the start:

- Generated roots, registry, catalogue, lock and all snapshot/staging paths are instance-confined, nonoverlapping and checked before resolution can hide an unsafe symlink; check again at use. Refuse symlinked generated paths, redirected ancestor directories, nonregular state files and malformed identities; do not follow paths into editable source, config or another bundle.
- Reject forged registry pointers, checksum/revision mismatches and cross-tool references. Only canonical snapshot path for the declared identity/revision may be consumed or retired.
- Verify actual approved package contents (including supporting files and executable permission state) before advertising/launching. Never serve or execute staged copies, draft contents or missing/corrupt/unsafe revisions. No fallback to source or silent checksum repair. Recompute with bounded package limits; any caching must preserve correctness under changes.
- Coordinate verification, admission, launch and retirement; protect previous valid publications and unrelated files on failure. Test fail-closed cases both at configuration load and runtime, with disposable sentinel files. Report missing, corrupt, unsafe, withdrawing and unpublished states distinctly.
- Unknown generated entries are reported, not blindly deleted. Cleanup may retire only provably owned safe material, after admission/lifetime checks.

The admin-owned storage assumption is essential: integrity checks and cooperative locking are not a security sandbox against a malicious process concurrently rewriting files or replacing directories. Do not claim stronger guarantees than implemented; document residual limits.

### 6.4 Six-command CLI

| Command | Purpose |
| --- | --- |
| `haai-tools validate --bundle DIR [NAME]` | Non-executing validation of one/all editable packages |
| `haai-tools refresh --bundle DIR` | Reconcile source and state; generate registry/catalogue; no implicit publish/withdraw |
| `haai-tools publish --bundle DIR NAME` | Validate and activate a reviewed staged copy |
| `haai-tools unpublish --bundle DIR NAME` | Close admission, drain current calls and withdraw; retain source |
| `haai-tools status --bundle DIR` | Report library, publication/integrity, coordination and service health |
| `haai-tools serve --bundle DIR` | Start native MCP service in foreground |

Follow RAG/Skills CLI conventions, including clear exit codes and structured status/validation output where useful. Status is read-only, not a call-history dashboard. Report truthful verified service observations, current maintenance/draining conditions and integrity findings. Restart only for service configuration changes or explicit recovery; Ctrl+C/SIGTERM should stop admission and clean up task-owned processes safely within bounded shutdown.

## 7. Execution engine and governance

### 7.1 Local asynchronous subprocesses

The service itself runs on the cluster host, so it can execute approved Python, Bash or native entrypoints through native asynchronous subprocess APIs. No SSH execution bridge, external worker pool, shell interpreter for arbitrary client commands or background scheduler is needed. Python must remain responsive while subprocesses run.

Per invocation:

1. Resolve the requested MCP name through the active registry; check publication/admission and actual snapshot integrity.
2. Validate argument object against the approved input schema; enforce input bounds and execution configuration.
3. Admit within instance limits and pin the verified revision; reject busy/rate-limited requests without creating an unbounded queue.
4. Launch the fixed runtime/entrypoint with an argument vector (not shell interpolation), serialize JSON to stdin, close stdin, capture stdout and stderr through bounded asynchronous collection, and await completion.
5. Enforce the deadline, terminate/reap the process and descendants on timeout/cancellation as appropriate, validate exit status and JSON result, return result or explicit error, and release execution capacity and lifetime coordination only after cleanup.

Use the current approved environment's Python interpreter, trusted host Bash resolution and approved native executable path. Never construct shell commands from untrusted argument data. Treat stdin data as untrusted; reviewed tools must not reintroduce shell injection or unbounded arbitrary file access themselves. Choose a documented predictable working-directory/environment convention; do not write into snapshots. If temporary scratch is required, isolate and clean up task-owned directories. Do not pass unnecessary secrets to child processes; avoid exposing absolute internal paths, credentials or unrelated diagnostic content.

No automatic retries of executable calls, no deferred jobs, progress polling, continuous process monitoring, htop/ps tracking or persistent output storage. Await completion rather than busy-poll. A tool must not spawn background work or submit jobs in this baseline. Process groups or equivalent native cleanup must cover normal child processes, including cases where a child keeps output pipes open; explicitly document limits against deliberately escaping descendants.

### 7.2 Execution governance

The following controls are required, with positive bounded configurable values and sensible conservative defaults for lightweight login-node tests. Exact numbers are implementation details subject to verification and site policy.

| Control | Required semantics |
| --- | --- |
| Timeout | Instance default and hard maximum; per-tool override may tighten within the maximum. Enforce a bounded wall-clock execution deadline, terminate and reap on failure/timeout. |
| Concurrency | Instance-wide maximum active executions; atomic admission and capacity release. Busy response rather than unlimited work backlog. |
| Invocation rate | Bounded instance-wide accepted invocation rate; no per-user quota or identity in PoC. Reject excessive requests explicitly; no unbounded pending tasks. |
| Input bounds | Check supported schema and reject unknown/unexpected arguments according to that schema; bound request/argument size and complexity. |
| Output bounds | Limit bytes consumed from stdout/stderr while streaming, not merely trim after buffering. Handle oversized output with bounded explicit failure/cleanup; never present partial JSON as a successful result. |
| Integrity and permissions | Only approved current snapshots, fixed entrypoints and supported runtimes. Use current unprivileged service identity and host filesystem permissions. |

Bound package counts/sizes, schema complexity and metadata/request lengths so discovery, validation and execution are sensible on a login node. Limit concurrent admissions/verification as well as subprocess launches; reject work rather than accumulate unlimited internal tasks.

Time, concurrency, rate and output limits are not CPU/memory quotas or a complete sandbox. A short command can still consume substantial resources. Admin-reviewed lightweight operations and cluster hosting policy are prerequisites; arbitrary computational workloads, recursive large filesystem traversal, background services, job submission and privileged writes are out of scope. No continuous CPU/memory monitoring or production resource-isolation framework is required.

### 7.3 Results and errors

Return bounded JSON-derived operational results, with clear errors for invalid input, unknown/withdrawn/unavailable tool, integrity failure, busy/rate limited, launch or dependency failure, nonzero exit, invalid/oversized output, timeout and cleanup failure. Use MCP's native error/result semantics. Where useful include safe tool/revision identity and actionable diagnostics without confidential data.

No persistent tool-call tracking, structured execution audit log, historical invocation counters, timing history or analytics for this PoC. Maintain only ephemeral state necessary for execution limits, admission/drain and current process cleanup. Normal CLI/server error reporting and reproducible developer test evidence are not a production audit system.

## 8. Native MCP exposure

Use native MCP `tools/list` and `tools/call`. Each available publication is advertised directly as its named tool with concise description and approved argument schema. The agent chooses which tool to invoke and supplies the declared inputs. No separate discovery/search/execute meta-tools, source/script delivery, arbitrary path browsing, administrative MCP endpoints or agent orchestration service.

- Discovery derives only from verified active available snapshots, not drafts, staged material, unpublished entries or invalid revisions.
- Call handler verifies the *current* state and schema before dispatch, even for previously advertised names. Unknown or withdrawn tools return an appropriate error; invalid arguments and execution failures are explicit errors.
- Support live infrastructure-side list/call changes without restarting the service. The implementation must use the locked official SDK's supported capabilities; verify dynamic native listing and dispatch, and use low-level SDK handlers if required. Do not require a third-party wrapper.
- Client-side caching, tool list refresh notifications and how an LLM recovers from stale discovery are not acceptance requirements for this PoC. Infrastructure correctness of subsequent native list/call is required; a stale client must never bypass admission. No guarantee that a harness automatically rediscovers tools.

Native exposure is deliberately selected for simplicity and compatibility. A large eventual tool collection may increase context use; advanced routing/progressive loading is a later design decision based on actual agent behaviour.

## 9. Configuration, hosting and permissions

### 9.1 Configuration and service

One administrator-owned config per bundle. Keep defaults for infrastructure, with site-specific overrides. Illustrative only:

```yaml
name: test-cluster-tools
library:
  source: tools
  published: published
  registry: registry.json
  catalogue: CATALOG.md
server:
  host: 127.0.0.1
  port: 8012
  endpoint: /mcp
execution:
  default_timeout_seconds: 5
  max_timeout_seconds: 10
  max_concurrent_executions: 2
  max_output_bytes: 65536
  max_calls_per_minute: 30
```

The numerical values and port are examples, not fixed design decisions or a promise of acceptable load. Choose distinct ports from existing RAG/Skills, enforce bounded positive settings and support reasonable package/request limits as required. Changes to the running server's configuration apply on restart unless explicitly supported. Reject invalid configuration and unsafe path overlap.

Host the service on an approved PRACE login node under the project lead's normal unprivileged user account for development, within authorized cluster policies. Use the existing managed environment, loopback Streamable HTTP and approved SSH forwarding as in RAG/Skills. User-side setup is adding the MCP endpoint to a compatible harness; no local package clone or executable installation required. Foreground start/stop is sufficient for PoC 1; do not bypass restrictions on persistent/login-node hosting.

### 9.2 Execution identity and authorization boundary

The centrally hosted MCP process and its subprocesses execute with the host account's permissions, not those of the researcher's SSH connection. SSH forwarding is not end-user identity delegation. For this PoC, only reviewed non-privileged test tools and outputs authorized for all intended consumers may be exposed. No user-specific/private job or file access, sudo, privilege escalation, arbitrary file probing or production admin writes. The library executes trusted administrator-provided code; validation and publication do not make untrusted executables safe.

Owners/permissions of source, published state, configuration and the software installation are the actual write-control boundary. Use loopback and approved access paths; no unrestricted public service and no claim of production authentication. Tool outputs may be copied into a model provider or user session; preserve confidentiality. Use least privilege and avoid inadvertently inheriting sensitive credentials. Centrally managed per-user execution, service identities and role-based privileges require a separate production discussion with the senior; this document does not authorize privileged hosting.

## 10. PoC acceptance criteria

The following criteria define required evidence, not results already obtained. Use disposable synthetic packages and independently test the library, CLI and MCP service without relying on Layer 2. Relevant safety regressions from Skills must be included from the start.

| ID | Outcome | Required evidence |
| --- | --- | --- |
| AC1 | Filesystem library and portability | Discover one/all, valid empty library, add/remove packages manually, same core with distinct bundle paths/content; no hardcoded scheduler/site assumptions |
| AC2 | Non-executing validation | Reject malformed YAML/schema, duplicate identities, invalid runtime/entrypoint, missing/unsafe paths, limits and symlinks; verify no tool code executes during validation/publication |
| AC3 | Catalogue and registry | Accurate descriptions, admin links, publication/validation/dirty state; refresh never publishes; source changes do not alter approved discovery or call contract |
| AC4 | Publication and integrity | Staged independent snapshots, explicit publish/withdraw/edit/republish/remove, deterministic identity including executable properties; reject corrupt/missing/forged/redirected state, preserve previous valid/unrelated data |
| AC5 | Live withdrawal and failure safety | Real concurrent calls and separate CLI; block new admissions before drain, allow admitted work to finish/timeout, preserve its revision until safe retirement, other tools remain available, interrupted/failed operation does not cause premature deletion or reopen admission |
| AC6 | Execution contract and runtimes | Synthetic Python, Bash and native executable can receive JSON and return expected results, without arbitrary command dispatch; invalid arguments never launch; dependency/launch/nonzero/malformed-output errors handled |
| AC7 | Bounded governance | Deterministic timeout, cleanup of ordinary descendants, output/input caps, concurrency and rate limits, busy/error handling, capacity released, no unbounded queues; independently exercise blocked/failed requests and server shutdown |
| AC8 | Native MCP functionality | Real SDK client sees individual approved definitions and schemas; invokes named tool; list/call reflect publication/withdrawal live; stale-name/invalid calls refused; no admin or code-delivery endpoints |
| AC9 | CLI and service lifecycle | All six commands, foreground startup/shutdown, accurate status and catalogue; no persistent tool-call tracking, background task system or duplicate uncoordinated serving |
| AC10 | Isolation and actual PRACE environment | Two independent bundles with distinct content and ports; real Linux/NFS coordination and bounded login-node remote SDK client using SSH; exact tested commit/environment recorded; no privileged or production changes |
| AC11 | Shared environment and independent foundation | Reproducible environment, RAG and Skills entrypoints and full accumulated regressions preserved; tools run independently without RAG/Skills services/databases or a specific LLM/harness |

Representative synthetic fixtures may include simple numeric calculation, harmless hostname/system probe, Bash/native echo-like JSON contract test, invalid/missing dependency, nonzero/invalid-output, bounded timeout/descendant and concurrent-call scenarios. Use disposable fixtures/sentinels for destructive or unsafe-path regressions. These fixtures are development assets, not an approved HPC tool catalogue. Heavy regression tests run only in appropriately bounded approved CPU jobs; login-node demonstrations remain lightweight. Follow repository exact-commit synchronization, evidence collection, quota and cleanup procedures; protect existing RAG and Skills venvs/services/data. Two bundles on one cluster establish configuration isolation, not multi-cluster production validation.

Record actual commands, tests, failures, tested SHA, remote stamp and cleanup in the assigned TASK reports and PROGRESS.md. Harness-specific tool refresh behaviour, LLM effectiveness, and integrated support scenarios are later milestones; protocol-level verification does not assert those outcomes.

## 11. Deferred work and implementation discretion

Deferred: final HPC tool catalogue and actual production operational probes; institution-level authentication, individual user execution and least-privilege production deployment; privileges, mutating operations and automated remediation; audit/event history and analytics; job execution, persistent workers and progress management; per-tool virtual environments, containers and dependency resolution; advanced routing/progressive discovery, semantic tool search, tool selection benchmarks, dashboard, cross-cluster synchronization, and full Layer 2 integration. Do not duplicate the senior's separate monitoring/health infrastructure.

Implementation discretion: exact module layout, manifest/registry schema keys and naming convention; precise bounded limits and default port; supported JSON Schema subset; atomic lock/admission implementation and safe recovery details meeting Section 6; SDK-native dynamic registration/dispatch technique; subprocess/result envelope, diagnostics and test fixture implementation. Reuse existing utilities where appropriate without refactoring accepted components unnecessarily. Escalate material scope or security changes; no unapproved upgrades or production deployment.

## 12. Decision register

| ID | Approved direction |
| --- | --- |
| D1 | Independent cluster-specific filesystem bundles of tool packages; reusable cluster-agnostic infrastructure |
| D2 | Generated catalogue, registry, instance configuration and six-command administrator CLI |
| D3 | Verified per-tool snapshots and explicit publication/withdrawal |
| D4 | Live maintenance: close admission, allow admitted executions to finish, retire safely, then edit/publish; unaffected tools remain available |
| D5 | Native MCP tool definitions/discovery/invocation, no meta-execution tools or source delivery |
| D6 | Local asynchronous short-lived subprocess execution; no job or background process management |
| D7 | JSON stdin/stdout, stderr diagnostics and exit status |
| D8 | Python, Bash and native executable runtime types |
| D9 | Configurable time, concurrency, rate, input and output bounds; strict validation and cleanup |
| D10 | Shared HAAI environment and admin-provided software; dependencies manually verified; execution errors returned, no automatic package install |
| D11 | Non-executing validation; separate functional tests and reviewed publication |
| D12 | Cluster-side foreground MCP, loopback Streamable HTTP over approved SSH forwarding, development under existing unprivileged account |
| D13 | Linux filesystem, managed Python 3.12 + uv, existing PyYAML and official MCP SDK 1.30.0 baseline; protect RAG/Skills |
| D14 | Synthetic tools, isolated local and PRACE verification, complete RAG and Skills regression protection |
| Explicit exclusion | No persistent tool-call tracking or audit log in PoC 1; no production privileges, HPC tool curation or client-side behaviour testing requirement |

Next: prepare the Software Tools implementation plan and staged TASK specifications, then delegate implementation and verification. This design document alone does not authorize implementation, test-cluster changes, official deployment or modifications to the accepted RAG/verified Skills runtime.
