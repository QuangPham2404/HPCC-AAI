# HAAI — Development Workflow (PRACE cluster)

**Status:** Agreed workflow, with environment-specific details pending verification.  
**Scope:** Rapid, user-space development and PoC testing. This is **not** the official deployment process.  
**Source repository:** [HPCC-AAI](https://github.com/QuangPham2404/HPCC-AAI).  
**Companion:** [DEPLOYMENT-WORKFLOW.md](DEPLOYMENT-WORKFLOW.md).

## 1. Operating model

- **GitHub is the source of truth** for HAAI source code, branches, commits, and task documentation.
- **Local WSL is the development workspace.** Coding agents make and verify code changes there, following the assigned `TASK/` file and root [AGENTS.md](../AGENTS.md).
- **PRACE cluster is a remote test target.** An agent running in the configured local WSL environment can access it with key-based SSH using `ssh prace-login`. This alias was successfully used in the user's environment; other agent hosts must independently verify their SSH configuration, VPN/Tailscale connectivity, and authorization.
- **Use file synchronization, not Git on the PRACE cluster**, for rapid tests. Git was confirmed absent from the PRACE login node as of 18 December 2026. Git is used locally.
- Work in an isolated, user-owned test directory on the PRACE cluster, never in production or shared deployment paths.

This workflow does **not** require a GitHub release, GitLab merge request, or cluster redeployment for each iteration.

## 2. Agent procedure

1. **Read the task and design.** Follow `AGENTS.md`, the expressly assigned `TASK/` file, `PROGRESS.md`, and relevant approved design. A task assignment does not implicitly authorize remote execution, changes, or deployment; obtain explicit scope for PRACE testing.
2. **Inspect before syncing.** Confirm local repository root, current changes, destination directory ownership, and available transfer tools; determine which files are necessary. Do not assume project paths or a test command.
3. **Check access and policies.** From local WSL, test `ssh prace-login`. On the PRACE cluster, inspect available runtime, disk/storage limits, scheduler/project allocation, permitted execution locations, and whether `rsync` exists. Use read-only checks first.
4. **Implement locally.** Keep source changes under `implementation/` and test artifacts under `testing/` when applicable. Prefer local unit tests before remote tests.
5. **Synchronize selectively.** Use `rsync` over SSH if installed on both ends; otherwise investigate an approved `scp`/SFTP alternative. First run a dry-run or enumerate the files to transfer. Exclude Git metadata, secrets, local virtual environments, generated indexes/databases, caches, and unrelated artifacts. Never use `--delete` automatically.
6. **Test remotely.** Run only the authorized tests using the cluster's approved execution mechanism. Use Slurm for compute workloads as required by cluster policy; do not run sustained compute on the login node. Do not use `sudo`, change system configurations, install global packages, or access privileged administration interfaces.
7. **Collect evidence.** Record executed commands, host, environment, code revision/working-tree state, test results, job IDs if applicable, and file locations. Bring back only necessary non-sensitive logs or results.
8. **Iterate.** Fix code locally, re-sync the necessary files, and retest. Do not treat remote files as the authoritative codebase or silently copy remote edits back into local source.
9. **Handover.** Update the assigned task's Progress Report and `PROGRESS.md` according to `AGENTS.md`; distinguish verified results from unrun checks. Commit/push only when specifically authorized.

## 3. Example commands (templates, not an approved execution recipe)

Run from **local WSL**, after determining the correct local repository and verifying that the PRACE destination is user-owned and safe:

```bash
ssh prace-login
# On PRACE: inspect directories and tools, then exit.
```

Example **preview** of a transfer, with a *placeholder* destination. Replace it only after verification:

```bash
rsync -av --dry-run \
  --exclude='.git/' \
  --exclude='.venv/' \
  --exclude='.env' \
  --exclude='__pycache__/' \
  --exclude='*.pyc' \
  ./ prace-login:~/PATH_TO_APPROVED_HAAI_TEST_DIRECTORY/
```

After checking the preview and receiving task-level authorization, remove `--dry-run` to transfer. Do **not** assume the PRACE cluster has `rsync`. The list of exclusions must be expanded as needed for project-specific credentials and runtime data. A remote test command should be specified by the task or established through inspection, not invented here.

## 4. Agent boundaries

- The HAAI repo is authoritative; PRACE cluster holds an ephemeral test copy.
- No edits to the PRACE GitLab infrastructure repository, official release publishing, MR creation, shared installations, or persistent services under this workflow.
- No unexplained remote overwrite, destructive synchronization, privilege escalation, or sensitive file transfer.
- Never copy cluster credentials, private documentation, personally identifiable user data, or production cluster data into GitHub.
- If an instruction requires elevated access, a new architectural choice, or unclear policy authorization, stop that operation and report the blocker.

## 5. OPEN — Verify before automating

| Item | Current status / required inspection |
| --- | --- |
| Local WSL repository path | **Unknown** — discover; never hard-code. |
| PRACE cluster test directory | **Unknown** — choose an allowed user-owned path and confirm quotas. |
| `rsync` on PRACE | **Unknown** — check; `scp`/SFTP fallback is not yet tested. |
| Execution environment and Python/package setup | **Not finalized** — inspect modules and approved user-space dependency method. |
| Slurm account, partitions, resource limits, and job templates | **Unknown** — inspect cluster policies and assigned accounts. |
| HAAI test commands / acceptance criteria | **Task-dependent** — define in the assigned task before execution. |
| Sensitive files, runtime state, synchronization exclusions | **Task-dependent** — inspect the actual implementation before transfer. |
| Agent's effective SSH access | **Verified for the user's configured WSL, not arbitrary agent runtimes**. |
| PRACE cluster permissions for specific HAAI operations | **Not established** — confirm before testing. |

Once established, record verified facts and evidence here rather than turning guesses into permanent defaults.
