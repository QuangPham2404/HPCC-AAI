# HAAI — Development Workflow (PRACE cluster)

**Status:** Environment-validated 18 December 2026 through read-only cluster checks; synchronization, environment setup and remote testing were exercised end-to-end during RAG-01 and its project-lead-review follow-up (same day). Commands and facts marked **[Verified]** were executed or observed on that date; **[Inferred]** items are supported by evidence but not directly tested; **[Proposed]** items are recommendations pending authorization; **[Unresolved]** items need a decision or owner action.
**Scope:** Rapid, user-space development and PoC testing. This is **not** the official deployment process.
**Source repository:** [HPCC-AAI](https://github.com/QuangPham2404/HPCC-AAI).
**Companion:** [DEPLOYMENT-WORKFLOW.md](DEPLOYMENT-WORKFLOW.md).

## 1. Operating model

- **GitHub is the source of truth** for HAAI source code, branches, commits, and task documentation.
- **Local WSL is the development workspace.** Coding agents make changes and run applicable local checks there, following the assigned `TASK/` file and root [AGENTS.md](../AGENTS.md). Commit and successfully push task-scoped changes to GitHub before synchronizing code to PRACE for testing, if needed. PRACE tests are optional unless required by the task or necessary to verify its acceptance criteria.
- **PRACE cluster is a remote test target.** Access uses key-based SSH with the `ssh prace-login` alias. **[Verified]** this alias lands in the **user-facing Slurm login pod** (a Kubernetes-managed container), not the physical login node host and not a shell on any compute node. Everything in this workflow happens inside that pod, or inside Slurm jobs submitted from it.
- **Use file synchronization, not Git on the cluster.** **[Verified]** `git` is absent from the login pod (reconfirmed 18 December 2026). `rsync` is also absent (see §3), so synchronization uses `scp`/`sftp`/`tar` over SSH.
- Work in an isolated, user-owned test directory under the cluster account's `$HOME`. Never write to production, shared deployment paths, or `/apps` (read-only for users).

This workflow does **not** require a GitHub release, GitLab merge request, or cluster redeployment for each iteration.

## 2. Verified environment facts (18 December 2026)

All items below were established by direct inspection of the login pod through `ssh prace-login`.

| Item | Finding | Evidence |
| --- | --- | --- |
| SSH access | `ssh prace-login` authenticates with a key and opens a shell in the login pod | Interactive session |
| Host environment | Rocky Linux 9.8 userland; the account is a normal unprivileged user | `cat /etc/os-release`, `whoami` |
| `git` | **Not installed** | `command -v git` → not found |
| `rsync` | **Not installed** — an `rsync --dry-run` from local WSL fails with `rsync: command not found` on the remote side | Local rsync 3.2.8 attempt |
| `scp`, `sftp` | Installed and working (pull direction tested round-trip) | `scp prace-login:.bashrc …`, `sftp … get` |
| `tar`, `curl`, `nohup`, `setsid` | Installed | `command -v` each |
| `wget`, `tmux`, `screen`, `pip3`, `quota` | **Not installed** | `command -v` each |
| Python | Only **Python 3.9.25** (`/usr/bin/python3`). `python3 -m venv` supported; `ensurepip` bundles pip 21.3.1; the system interpreter has **no `pip` module** | `python3 --version`, `python3 -m venv --help`, `python3 -m ensurepip --version`, `python3 -m pip --version` |
| Modules (Lmod) | `cuda/12.9`, `gcc/11.5`, `openmpi/4.1`, `python/3.9` under `/apps/modulefiles` | `module avail`, `module show python/3.9` |
| Filesystems | `$HOME` and `/projects` are NFS mounts from the login node (200 GiB and 250 GiB volumes); `/apps` is a 150 GiB read-only NFS mount | `df -h /home /projects /apps`; `touch /apps/…` → read-only filesystem |
| Write access | `$HOME` and the project directory assigned to this account are writable; `/apps` is not | Write probe (removed immediately) |
| Home quota | **[Inferred]** team accounts have an enforced hard quota of 20 GiB and project directories 50 GiB, per the cluster's storage configuration; the `quota` command is not available in the pod, so the effective value was not read directly | Infrastructure repository storage configuration |
| Slurm | 25.11.8; partitions `cpu` (default, 24 h limit), `gpu`, `debug` (30 min), `payg`; this account is associated with exactly one project account, so **jobs must name it with `-A`** | `sinfo`, `sbatch --version`, `sacctmgr show assoc` |
| Scheduler execution | **Verified end-to-end**: `srun -A <project> -p debug -t 1 hostname` completed on the CPU worker; `sacct` shows the job `COMPLETED 0:0` | Job run 18 Dec 2026 |
| GPU nodes | All three GPU nodes were **DOWN+DRAIN** ("pod is terminating", since 17 December 2026) at investigation time. GPU-dependent tests are blocked until the cluster operator restores them | `scontrol show node`, `sinfo -N` |
| Outbound network | GitHub reachable over HTTPS (HTTP/2 200) and SSH (`ssh -T git@github.com` authenticates as the HAAI GitHub account); PyPI reachable (HTTP/2 200) | `curl -sI`, `ssh -T git@github.com` |
| Process persistence | The login pod is a Kubernetes-managed container that can be recreated (the infrastructure repository explicitly designs `/apps` to persist across login-pod recreation, which confirms recreation happens); user processes do **not** survive recreation. `$HOME` and `/projects` are NFS-backed and **do** persist. `tmux`/`screen` are absent, so detached processes rely on `nohup`/`setsid` only | Pod process table; infrastructure repository |

Cluster-internal identifiers (account names, node names, addresses) are deliberately kept out of this public document; the agent finds them in its own SSH configuration and session output.

## 3. Commit, push and synchronize (local WSL → GitHub → PRACE cluster, if needed)

**[Verified]** `rsync` cannot be used (the remote binary is missing, so the protocol handshake fails before any transfer). **[Verified]** `scp`, `sftp` and `tar` over SSH are available on both ends. **[Verified]** the archive-and-transfer procedure below was exercised end-to-end during RAG-01 and its follow-up (the follow-up used `git archive` from the verified pushed commit). Executing it still requires task-level authorization because it writes to the remote filesystem.

**GitHub checkpoint (required before any PRACE synchronization):** Review and stage only the assigned task's changes; commit them locally and push to the intended GitHub branch. Record the intended SHA (`COMMIT=$(git rev-parse HEAD)`), confirm the push succeeded, and compare that SHA with the intended GitHub remote branch (`git ls-remote origin refs/heads/<branch>`). Do not sync if the push fails or the commit cannot be verified on GitHub. Never force-push or bypass branch protections. If PRACE testing is unnecessary, skip synchronization and remote execution entirely.

Sync **only the files the task needs** (typically `implementation/`, the relevant `testing/` files, and configuration), never the whole repository. Select paths from the pushed commit, not from the working tree. Review the selected archive contents before transfer; omit Git metadata, secrets, virtual environments, caches, generated databases/indexes, and task/progress documentation that has no role on the cluster, even if accidentally tracked. Stop if any required test input is uncommitted or sensitive; handle cluster-specific private input separately within the authorized test scope.

**Recommended: `git archive` the pushed commit, then transfer over SSH with full replacement of the remote test tree.** A full replacement (rather than incremental overwrite) prevents stale files and mixed local/remote state. **The archive must be generated directly from the verified pushed commit with `git archive`; never archive the working tree, even when it appears clean** — a clean-looking tree is not proof of committed content (RAG-01's first sync used a working-tree `tar` at a clean, pushed HEAD; the follow-up corrected this to `git archive`, and the working-tree path is now disallowed).

```bash
# 1. From the local repository root, AFTER the successful push and remote SHA check above:
# COMMIT must be the SHA recorded and verified above; do not recompute from a later HEAD.
SYNC_DIR=$(mktemp -d)
printf '%s\n' "$COMMIT" > "$SYNC_DIR/haai-state"

# 2. Build and inspect an archive from that exact committed snapshot.
git archive --format=tar.gz "$COMMIT" implementation/ testing/<needed-files> <config-files> > "$SYNC_DIR/haai.tar.gz"
tar -tzf "$SYNC_DIR/haai.tar.gz"
# Proceed only after successful archive creation and review for sensitive content.

# 3. Replace the remote test tree ONLY if authorized, idle and safe to replace.
ssh prace-login 'rm -rf ~/haai-test && mkdir -p ~/haai-test && tar xzf - -C ~/haai-test' < "$SYNC_DIR/haai.tar.gz"

# 4. Attach the state stamp ONLY after successful extraction.
scp "$SYNC_DIR/haai-state" prace-login:~/haai-test/.haai-state
```

Notes:

- Prefer a fresh task-specific test directory if the existing tree might contain active jobs, evidence, or files from another task. The example `rm -rf ~/haai-test` is permitted only for an explicitly authorized replacement of that dedicated, disposable, user-owned tree; check the destination and active jobs first. Never delete unrelated data. Substitute the actual chosen directory consistently throughout this workflow.
- `scp`/`sftp` are alternatives for transferring the archive built from the pushed commit, not for syncing arbitrary working-tree files. Extract into an empty test tree to prevent stale files.
- Never sync uncommitted implementation or tests, even if the working tree contains other changes. `git archive` takes only the verified commit; the state stamp records that commit, not merely a description of a dirty tree.
- Do not copy remote edits back into the local source. GitHub is authoritative; the cluster holds a disposable test copy.
- Pulling results back works in reverse: `scp 'prace-login:haai-test/slurm-*.out' .` or `sftp` with `get -r` for a whole tree.

## 4. Remote execution and testing

**[Verified]** the submission path works from the login pod (§2). The cluster's stated policy is that the login pod is for light interactive work and submission; compute belongs in Slurm jobs. Rules the tests must follow:

- Every job names the project account (`-A <project>`); a user without an association cannot run jobs.
- Always pass `--mem`: the cluster's own examples warn that a job without an explicit memory request can consume the whole node's budget.
- **[Verified]** job memory is capped per CPU on the `cpu`/`debug` partitions (≈2346 MiB per CPU; a `-c 1 --mem=4G` request was rejected with "at most 2346 MiB per CPU on CPU nodes"). Request matching CPUs (e.g. `-c 2` with `--mem=4G`) or lower the memory.
- **[Verified]** `sbatch` copies the batch script to a spool directory and executes it from there: resolve repository paths from `SLURM_SUBMIT_DIR` (the submission directory), never from the script's own location (`BASH_SOURCE`) — a `BASH_SOURCE`-based script failed with exit 127 in RAG-01 (job 3118; fixed and passed as job 3119).
- Partition time limits: `cpu` 24 h, `debug` 30 min. Use `debug` for quick iterations, `cpu` for longer runs.
- Output files (`slurm-<jobid>.out`, `#SBATCH -o` targets and anything the script writes) land in the submission directory; retrieve them with `scp`/`sftp`.

**[Verified]** minimal test loop (exercised in RAG-01, commit-pinned sync + Slurm job):

```bash
# One-shot synchronous run (from the login pod, inside ~/haai-test):
srun -A <project> -p debug -c 2 -t 10 --mem=4G bash -lc 'cd ~/haai-test && <test-command>'

# Or a batch script:
cat > ~/haai-test/run-tests.sh <<'EOF'
#!/bin/bash
#SBATCH -A <project>
#SBATCH -p debug
#SBATCH -t 10
#SBATCH --mem=4G
cd "$SLURM_SUBMIT_DIR"
<test-command>
EOF
cd ~/haai-test && sbatch run-tests.sh

# Status and results (from the login pod):
squeue --me
sacct -u $USER -o JobID,JobName%20,State,ExitCode,Elapsed,MaxRSS
# Then from local WSL:
scp 'prace-login:~/haai-test/slurm-*.out' ./
```

GPU tests additionally need `-p gpu` (or `debug` with `--gres=gpu:1`), and are **blocked until the GPU nodes are restored** (§2) — check `sinfo` before planning GPU-dependent work. **[Unresolved]** who restores the drained GPU nodes and when: that is a cluster-operator action, outside this workflow's authority.

## 5. Python environment and dependencies

**[Verified]** the system Python 3.9 in the login pod **cannot run the HAAI baseline** (RAG-01 evidence): the official MCP SDK (`mcp`) has no installable distribution for 3.9, and the LangChain side resolves only to the superseded 0.3.x line rather than the approved 1.x/0.4.x pins. Do not build HAAI environments on the system interpreter.

**[Verified] Standard HAAI environment (RAG-01 selection, used consistently on WSL and PRACE): uv + uv-managed CPython 3.12.**

- `bash implementation/setup-env.sh` performs the whole setup without privileges: it installs uv from the official installer if missing (`~/.local/bin`), installs the managed CPython 3.12 if missing (`~/.local/share/uv`), and recreates `implementation/.venv` strictly from the committed lockfile (`uv sync --locked`). Measured on PRACE: ~15 s cold, ~3 s with a warm uv cache; venv ≈ 460 MiB.
- The dependency specification is `implementation/pyproject.toml` with the full resolution in `implementation/uv.lock`; add or update dependencies with `uv lock` (+ `uv lock --upgrade-package <name>`) then `uv sync --locked`, committing both files together. Consistency: `uv pip check --python implementation/.venv/bin/python`. Full instructions: [implementation/README.md](../implementation/README.md).
- Environments are created **natively on each host**; never copy `.venv` between hosts, and exclude it from syncs in both directions. Dependency pins must be compatible with the declared interpreter (Python 3.12). PyPI is reachable from the login pod.
- Keep home-quota budgeting in mind (§2, ~20 GiB hard): venv + managed interpreter + uv cache ≈ 1 GiB, plus any generated databases.

## 6. Verifying the tested code is the intended code

Before running any remote test, and again when recording evidence, verify the remote state stamp (§3, steps 1 and 4) matches the exact commit successfully pushed to GitHub and selected for synchronization:

```bash
# Remote, before testing:
cat ~/haai-test/.haai-state
# Local, for comparison:
printf '%s\n' "$COMMIT"   # use the commit recorded at synchronization
```

The stamp identifies the committed snapshot, not the working tree. It is a provenance record, not proof of file integrity by itself. For stronger verification, generate a `sha256sum` manifest from the extracted local archive, transfer it with the snapshot, and verify using `sha256sum -c .haai-manifest` before testing. Evidence records (task Progress Report) should quote the pushed commit SHA, GitHub branch and remote stamp. If the stamp does not match the intended pushed commit, re-sync before testing; never debug a mismatch by editing remote files.

## 7. Agent procedure

1. **Read the task and design.** Follow `AGENTS.md`, the assigned `TASK/` file, `PROGRESS.md`, and the relevant approved design. A task assignment does not implicitly authorize remote execution or file transfer; obtain explicit scope for PRACE testing where needed.
2. **Implement locally.** Keep source changes under `implementation/` and test artifacts under `testing/` when applicable. Run applicable local checks; keep dependency pins compatible with the declared interpreter (§5, Python 3.12).
3. **Commit and push to GitHub.** Review and commit task-scoped changes, push to the intended branch, and verify the pushed commit SHA per §3. This is an implementation checkpoint, not a claim that cluster testing has passed. If the task prohibits pushing or the branch is unclear, stop before synchronization.
4. **Decide whether PRACE testing is needed.** If not, skip steps 5–8 and proceed to handover. If required but not authorized, record the blocker. Otherwise confirm the remote destination is user-owned; check `sinfo` and required tools (§2).
5. **Synchronize selectively** per §3, using only the pushed snapshot, with the state stamp. Inspect the archive file list before transfer.
6. **Prepare the remote environment** per §5 (`bash implementation/setup-env.sh`) — once per full replacement of the test tree.
7. **Test remotely** per §4, within the authorized test scope and partition limits. Verify the state stamp (§6); do not run sustained compute on the login pod, use `sudo`, or install outside the user-owned test tree.
8. **Collect evidence.** Record commands, host (login pod vs job node), pushed commit SHA, state stamp, job IDs, `sacct` output, and result/log paths. Pull logs back with `scp`/`sftp`. If fixes are needed, return to step 2: implement locally → commit and push → synchronize the new pushed commit → retest. Remote files are never the fix location.
9. **Handover.** Update the assigned task's Progress Report and `PROGRESS.md` per `AGENTS.md`; distinguish verified results from unrun checks. Commit and push the task-scoped handover records, subject to the same branch and task restrictions. A documentation-only handover does not require another PRACE sync or test; record the exact implementation commit tested.

## 8. Agent boundaries

- The HAAI repo is authoritative; the cluster holds an ephemeral test copy under `$HOME`.
- No edits to the PRACE GitLab infrastructure repository, official release publishing, MR creation, shared installations, persistent services, or changes outside the user-owned test directory under this workflow.
- No unexplained remote overwrite outside the test tree, no privilege escalation (none is available), no sensitive file transfer.
- Never copy cluster credentials, private documentation, personally identifiable user data, or production cluster data into GitHub.
- GPU-node state, quotas and storage policy are the cluster owner's domain: report blockers (e.g. drained GPU nodes) rather than working around them.
- If an instruction requires elevated access, a new architectural choice, or unclear policy authorization, stop and report the blocker.

## 9. OPEN — remaining items

| Item | Status | Next action |
| --- | --- | --- |
| GPU nodes availability | **[Unresolved]** — all three drained since 17 Dec 2026 | Cluster operator action; check `sinfo` before GPU work |
| Effective home quota for this account | **[Inferred]** ~20 GiB hard from cluster config | Confirm empirically if large artifacts are planned |
| Long-running processes (e.g. MCP server) on the login pod | **[Unresolved]** — pod recreation kills processes; `tmux`/`screen` absent; policy for persistent user services not established | Decide in the context of RAG-DESIGN D5 hosting checks; treat as PoC question, not a dev-workflow question |
| Agent SSH access from other hosts | Verified for this WSL environment only | Each agent host verifies its own SSH config and authorization |

Verified during RAG-01 (no longer open): push-direction transfer and state-stamp procedure (§3; the follow-up re-verified it with `git archive` from the pushed commit), remote environment setup via `implementation/setup-env.sh` (§5), and a real `sbatch` smoke test through Slurm (§4, jobs 3118–3119; corrected script re-run in the follow-up). Evidence: [TASK/RAG-01.md](../TASK/RAG-01.md) and [testing/rag01/evidence/](../testing/rag01/evidence/).

Once exercised, record verified facts and evidence here rather than turning guesses into permanent defaults.
