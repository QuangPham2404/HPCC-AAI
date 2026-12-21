# TASK — RAG-06-PROBE: Collect PRACE facts for the PoC test corpus

## 1. Implementation Instructions

**Task ID:** RAG-06-PROBE (data gathering only)  
**Objective:** Collect enough real, researcher-relevant information from the PRACE test cluster to prepare four synthetic documentation files for HAAI's RAG acceptance testing. This task collects facts and evidence only; the project lead will create the documents and test questions separately.  
**Environment:** Local OpenCode session in `~/HPCC/HAAI/HPCC-AAI`; existing authorized SSH alias `prace-login`. No Git operations are permitted on the cluster. Use the existing authorized account and access path only.

### 1.1 Non-negotiable boundaries

**READ/PROBE ONLY on PRACE.** Do not change the cluster, its settings, software, scheduler, accounts, services, jobs, files or HAAI runtime state in any way.

- Use ordinary, lightweight, non-interactive read-only information commands on the login host. Only query scheduler information already accessible to the current account.
- No sudo, privileged access, installations, configuration edits, file creation/deletion/editing on PRACE, uploads, Git operations, builds, service changes, job submissions, allocations, cancellations, compute-node SSH, or benchmarks. Do not create temporary files on PRACE or redirect output to a remote file. Collect stdout locally over SSH.
- No broad filesystem scans, recursive directory walks, network discovery, repeated controller polling or inspection of other users' files, jobs, credentials or account details.
- Do not access secrets, private configuration or restricted infrastructure information. Keep only researcher-relevant facts; omit/redact internal hostnames, addresses, usernames, full personal paths and other sensitive details where not needed. Do not copy complete system configuration dumps.
- Respect the senior's cluster restrictions and tool-approval boundaries. If a command is unavailable, denied, slow or outside authorized scope, stop that probe and report the gap. Do not find a bypass.
- This task does not authorize deployments or modifications to the repository, guides, BUNDLE, generated database or RAG implementation. Only the local reports described below may be created.

### 1.2 Main agent and delegation

The main agent is the orchestrator. Confirm ordinary SSH connectivity first, then explicitly delegate the four topics below to four separate subagents and execute them concurrently if OpenCode supports it. Each subagent owns one unique report file. Pass the full read-only boundaries and reporting template to each agent.

Cap concurrency at four lightweight probing sessions in total; do not launch additional subagents or duplicate their work. Coordinate overlap in scheduler queries: Agent 2 owns partition/limit collection, Agent 1 owns node hardware summaries. Reuse findings during consolidation rather than repeatedly querying the controller. Use bounded commands (e.g. a local timeout for each SSH command) and avoid retry loops. If parallel execution is unsupported or the cluster policy disallows it, run the same four workstreams sequentially and disclose the fallback.

### 1.3 Investigation workstreams

The listed commands are suggestions, not a mandatory checklist. Use fewer probes if sufficient. Do not run example job-submission commands.

| Agent | Topic | Collect, where safely observable | Suggested lightweight commands |
| --- | --- | --- | --- |
| 1 | Cluster overview and hardware | Linux distribution; distinguish login and compute roles; compute node resource classes, CPU architecture/model if exposed, configured CPU count, memory and GPU resources/types; aggregate node counts by class or partition if available | `cat /etc/os-release`, `lscpu`, `free -h` (login host only); one bounded `sinfo -N` or targeted read-only `scontrol show node` query for compute resources |
| 2 | Slurm and job submission | Slurm version, partition names, default partition, configured CPU/GPU resource requests, time/memory/node limits and defaults; which options a researcher would use; known restrictions only when actually visible | `scontrol --version`, `sinfo` with selected fields, one bounded `scontrol show partition` query, `sbatch --help` (help only) |
| 3 | Software environment | Available module system; available versions of Python, compilers, MPI and CUDA (or other relevant software); relevant module names, dependencies or usage help if observed; distinguish installed/available modules from loaded modules | `module avail`, `module list`, targeted `module show` or `module help`, `command -v`, bounded version checks of already available commands |
| 4 | Storage and filesystem | Researcher-accessible home/shared/scratch locations if visible and authorized; filesystem type, total capacity and visible user quota; distinguish observed paths/mounts from officially supported storage policies | Targeted `df -h` / `df -T` on known accessible paths, `findmnt -T` with selected fields, `quota -s` for own account, `ls -ld` on approved directories |

Additional guidance:

- Hardware: never use login-host `lscpu` or `free` values as evidence of compute-node hardware. Distinguish configured Slurm resources from physical hardware; a GPU count does not establish GPU model.
- Scheduler: separate partition configuration from current availability and from user/account/QOS-specific effective limits. Do not infer access permissions, resource entitlement or cluster policy from defaults. Only gather configuration useful to researchers, not live job data.
- Software: do not load/unload modules, modify initialization files or install packages. Available module versions do not necessarily establish that binaries were executed successfully. If module commands are unavailable in a normal non-interactive shell, use an approved read-only login-shell invocation or report the limitation.
- Storage: distinguish filesystem-wide capacity from individual allocation/quota and transient free space. Do not infer acceptable usage, retention or backup policy from a mount path. Do not test writes.

### 1.4 Evidence and verification — lightweight by design

The purpose is to capture enough reliable facts for a useful test corpus, not to audit the entire cluster.

- **One direct observation is normally sufficient.** A successful, relevant command output with scope and timestamp is acceptable evidence. Do not repeat routine version/module/path queries merely to verify them.
- **Cross-check selectively** when evidence is ambiguous, conflicting or important for researcher decisions (e.g. partition time/memory limits, GPU availability by partition, login versus compute specifications, quota versus filesystem capacity). Prefer comparing existing outputs across workstreams. If necessary, make one targeted additional read-only query; if still unresolved, mark the uncertainty.
- No need to independently verify every field, run an actual workload, test access by writing, or exhaustively enumerate all cluster features.
- Label findings as **Observed**, **Qualified inference**, or **Unavailable/uncertain**. Distinguish relatively stable configuration from a time-sensitive snapshot. Do not promote inferred facts, command help or general HPC knowledge into verified cluster-specific policy.
- Include the command and only the relevant sanitized output excerpt. Preserve units and exact version numbers. Record observation dates/times (with timezone); report failed/denied commands concisely, not as assumed absence.

## 2. Deliverables and report structure

Create a new directory on the **local workstation, outside the Git clone and outside the RAG BUNDLE**, e.g. `~/HPCC/HAAI/prace-probe-YYYY-MM-DD/`. If it already exists, use a new unique directory; never overwrite an existing report. No cluster-side files are to be created.

Each subagent writes one Markdown file:

- `01-cluster-hardware.md`
- `02-slurm-job-submission.md`
- `03-software-environment.md`
- `04-storage-filesystem.md`

Use this common template in each report:

```markdown
# [Topic] — PRACE test cluster probe

- Collection date/time and timezone:
- Observation scope:
- Status: Complete / Partial / Blocked

## 1. Researcher-relevant findings

| ID | Finding (value + unit where applicable) | Scope | Configuration / snapshot | Confidence | Evidence ID |
| --- | --- | --- | --- | --- | --- | --- |

## 2. Evidence

### E1 — [Short description]
- Command:
- Collection time:
- Scope:

Relevant sanitized output excerpt (code block).

[Repeat only as necessary; reference shared evidence rather than duplicate it.]

## 3. Ambiguities and limitations

- Missing/unavailable information, failed probes or contradictory findings.
- Any qualified inference and its basis.
- Items requiring administrator confirmation, including policies that cannot be established by probing.

## 4. Suggested documentation content

- Short list of supported facts and practical topics that can be turned into a researcher guide.
- No polished guide, fabricated example result, or claims of official cluster policy.
```

The main agent reviews the four reports for consistency, resolves material disagreements where safe, and writes one self-contained `PRACE-PROBE-REPORT.md` in the same local directory. Include:
- Collection scope, dates, overall status and whether parallelism was used.
- A concise summary of the four topics with enough actual values, units and evidence references/excerpts to prepare documents without needing additional cluster access.
- Important limitations and discrepancies; retain uncertainty rather than fill gaps.
- Relative links to the four detailed reports and a short confirmation of safety boundaries.

The Markdown reports are working research artifacts, not official PRACE documentation. Do not index them, generate the four final documents, create the evaluation questions, or run RAG tests as part of this task.

## 3. Acceptance criteria

| ID | Criterion | Evidence |
| --- | --- | --- |
| PROBE-AC1 | Read-only, authorized probing throughout | Short summary of commands used and confirmation of no remote mutations, jobs, Git or privileged actions. |
| PROBE-AC2 | Four investigation topics covered as far as permitted | Four consistent Markdown reports including facts and explicit gaps. Missing inaccessible data is acceptable; fabrication is not. |
| PROBE-AC3 | Findings traceable and correctly scoped | Relevant command excerpts, timestamps and confidence labels. Targeted checks only for significant ambiguous/conflicting values. |
| PROBE-AC4 | Main-agent consolidation ready for document preparation | One sanitized, self-contained consolidated report, cross-topic checks and paths to all four local reports. |

A partial or blocked workstream must remain explicit; do not take unauthorized actions to meet coverage. There is no requirement to run automated regression tests or independently reproduce every observation.

## 4. Handover

This is a one-off data collection assignment, not an implementation/deployment task. The local report is the progress record. **For this task, do not edit or commit the task file, PROGRESS.md or any other repository files, and do not push the collected data to GitHub or GitLab.** This specifically restricts the normal task handover workflow to avoid publishing cluster observations.

Report to the lead:
- Status of each workstream and whether four subagents actually ran in parallel.
- Local absolute paths of all reports.
- Main findings, important uncertainties, and any blocked probes.
- Explicit confirmation of read-only behavior; disclose any deviation immediately.

Stop at this point. The project lead will review the report before producing test documents.
