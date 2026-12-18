# HAAI — Development Workflow (PRACE cluster)

**Status:** Environment-validated 18 December 2026 through read-only cluster checks plus one trivial scheduler job. Commands and facts marked **[Verified]** were executed or observed on that date; **[Inferred]** items are supported by evidence but not directly tested; **[Proposed]** items are recommendations pending authorization; **[Unresolved]** items need a decision or owner action.
**Scope:** Rapid, user-space development and PoC testing. This is **not** the official deployment process.
**Source repository:** [HPCC-AAI](https://github.com/QuangPham2404/HPCC-AAI).
**Companion:** [DEPLOYMENT-WORKFLOW.md](DEPLOYMENT-WORKFLOW.md).

## 1. Operating model

- **GitHub is the source of truth** for HAAI source code, branches, commits, and task documentation.
- **Local WSL is the development workspace.** Coding agents make and verify code changes there, following the assigned `TASK/` file and root [AGENTS.md](../AGENTS.md).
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

## 3. Synchronization procedure (local WSL → cluster)

**[Verified]** `rsync` cannot be used (the remote binary is missing, so the protocol handshake fails before any transfer). **[Verified]** `scp`, `sftp` and `tar` over SSH are available on both ends. **[Proposed]** the following procedure — it uses only verified mechanisms but involves writing to the remote filesystem, so executing it requires task-level authorization.

Sync **only the files the task needs** (typically `implementation/`, the relevant `testing/` files, and configuration), never the whole repository. Exclude Git metadata, secrets, virtual environments, caches, generated databases/indexes, and task/progress documentation that has no role on the cluster.

**Recommended: tar over SSH with full replacement of the remote test tree.** A full replacement (rather than incremental overwrite) is what prevents stale files and mixed local/remote state:

```bash
# 1. From the local repository root, record the exact state being synced (see §5)
git rev-parse HEAD > /tmp/haai-state
git status --porcelain >> /tmp/haai-state   # empty unless the tree is dirty

# 2. Replace the remote test tree in one pass (user-owned directory only)
tar czf - --exclude='.git' --exclude='.venv' --exclude='__pycache__' \
    --exclude='*.pyc' --exclude='.env' \
    implementation/ testing/<needed-files> <config-files> \
  | ssh prace-login 'rm -rf ~/haai-test && mkdir -p ~/haai-test && tar xzf - -C ~/haai-test'

# 3. Attach the state stamp (run after step 2)
scp /tmp/haai-state prace-login:~/haai-test/.haai-state
```

Notes:

- `rm -rf ~/haai-test` is confined to the user-owned test directory; never point it anywhere else, and never run it while a job from another task is using the tree. If concurrent use is a concern, sync to a fresh timestamped directory instead and record its path.
- `scp -r`/`sftp put -r` are workable alternatives for small, flat updates, but they do not remove stale files; if used, stale-file risk must be handled by the state stamp (§5) and by the test scope.
- Do not copy remote edits back into the local source. The GitHub repository is authoritative; the cluster holds an ephemeral test copy.
- Pulling results back works the same way in reverse: `scp 'prace-login:haai-test/slurm-*.out' .` (remote-shell glob, flat directory) or `sftp` with `get -r` for a whole tree.

## 4. Remote execution and testing

**[Verified]** the submission path works from the login pod (§2). The cluster's stated policy is that the login pod is for light interactive work and submission; compute belongs in Slurm jobs. Rules the tests must follow:

- Every job names the project account (`-A <project>`); a user without an association cannot run jobs.
- Always pass `--mem`: the cluster's own examples warn that a job without an explicit memory request can consume the whole node's budget.
- Partition time limits: `cpu` 24 h, `debug` 30 min. Use `debug` for quick iterations, `cpu` for longer runs.
- Output files (`slurm-<jobid>.out` and anything the script writes) land in the submission directory; retrieve them with `scp`/`sftp`.

**[Proposed]** minimal test loop once file transfer is authorized:

```bash
# One-shot synchronous run (from the login pod, inside ~/haai-test):
srun -A <project> -p debug -t 10 --mem=4G bash -lc 'cd ~/haai-test && <test-command>'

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
sbatch ~/haai-test/run-tests.sh

# Status and results (from the login pod):
squeue --me
sacct -u $USER -o JobID,JobName%20,State,ExitCode,Elapsed,MaxRSS
# Then from local WSL:
scp 'prace-login:~/haai-test/slurm-*.out' ./
```

GPU tests additionally need `-p gpu` (or `debug` with `--gres=gpu:1`), and are **blocked until the GPU nodes are restored** (§2) — check `sinfo` before planning GPU-dependent work. **[Unresolved]** who restores the drained GPU nodes and when: that is a cluster-operator action, outside this workflow's authority.

## 5. Python environment and dependencies

**[Verified]** facts that constrain the environment:

- Only Python 3.9.25 exists in the pod (no 3.10/3.11/3.12). Local WSL development may use a newer Python, so **dependency pins must be 3.9-compatible** (or the project must provide its own interpreter — none is currently available).
- `python3 -m venv` and `ensurepip` (pip 21.3.1) work; the system interpreter has no `pip` module, so a venv is the standard way to get pip.
- PyPI is reachable from the pod.
- The `python/3.9` module is the same interpreter with `python`/`python3` on `PATH`.

**[Proposed]** (modifies the remote filesystem — pending task-level authorization):

```bash
ssh prace-login 'python3 -m venv ~/haai-test/.venv && ~/haai-test/.venv/bin/pip install -r ~/haai-test/requirements.txt'
# then run tests with ~/haai-test/.venv/bin/python
```

Keep the venv **inside the test tree** so it is removed with the tree on the next full replacement, and **exclude it from syncs in both directions**. Home-quota budgeting (§2, ~20 GiB hard) must cover the venv, the code, and any generated vector databases.

## 6. Verifying the tested code is the intended code

Before running any remote test, and again when recording evidence, verify the remote state stamp (§3, step 1/3) matches the local commit:

```bash
# Remote, before testing:
cat ~/haai-test/.haai-state
# Local, for comparison:
git rev-parse HEAD && git status --porcelain
```

A dirty tree must be reflected in the stamp (the `git status --porcelain` lines are part of the stamp file). For stronger verification, the sync step can also ship a `sha256sum` manifest of the synced files and the test procedure can start with `sha256sum -c .haai-manifest`. Evidence records (task Progress Report) should quote the stamp contents. If the stamp does not match the intended state, re-sync before testing; never debug a mismatch by editing remote files.

## 7. Agent procedure

1. **Read the task and design.** Follow `AGENTS.md`, the assigned `TASK/` file, `PROGRESS.md`, and the relevant approved design. A task assignment does not implicitly authorize remote execution or file transfer; obtain explicit scope for PRACE testing.
2. **Inspect before syncing.** Confirm the local repository root and current commit; confirm the remote destination is user-owned; check `sinfo` (node states) and the tool list (§2) before planning transfers or jobs.
3. **Implement locally.** Keep source changes under `implementation/` and test artifacts under `testing/` when applicable. Prefer local unit tests before remote tests; keep dependency pins Python-3.9-compatible.
4. **Synchronize selectively** per §3, with the state stamp. There is no dry-run for `tar | ssh`; preview the file list locally first (e.g. `tar cf /dev/null -v implementation/ …` prints the files it would include).
5. **Prepare the remote environment** per §5 (venv + dependencies) — once per full replacement of the test tree.
6. **Test remotely** per §4, within the authorized test scope and the partition limits. Do not run sustained compute on the login pod; do not use `sudo` (unavailable and out of scope); do not install anything outside the user-owned test tree.
7. **Collect evidence.** Record commands, host (login pod vs job node), the state stamp, job IDs, `sacct` output, and result/log paths. Pull logs back with `scp`/`sftp`.
8. **Iterate.** Fix locally, re-sync (full replacement), retest. Remote files are never the fix location.
9. **Handover.** Update the assigned task's Progress Report and `PROGRESS.md` per `AGENTS.md`; distinguish verified results from unrun checks. Commit/push only when specifically authorized.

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
| Push-direction transfer (steps 2–3 of §3) | **[Proposed]**, mechanisms verified, not exercised (would modify remote `$HOME`) | Run once when a task authorizes cluster testing |
| Remote venv + dependency install (§5) | **[Proposed]**, `ensurepip`/PyPI reachability verified | Run once under an authorized task; record versions installed |
| Real `sbatch`/`srun` test with HAAI code | **[Proposed]**; only a trivial `hostname` job was run | First implementation task defines the test command |
| GPU nodes availability | **[Unresolved]** — all three drained since 17 Dec 2026 | Cluster operator action; check `sinfo` before GPU work |
| Effective home quota for this account | **[Inferred]** ~20 GiB hard from cluster config | Confirm empirically if large artifacts are planned |
| Long-running processes (e.g. MCP server) on the login pod | **[Unresolved]** — pod recreation kills processes; `tmux`/`screen` absent; policy for persistent user services not established | Decide in the context of RAG-DESIGN D5 hosting checks; treat as PoC question, not a dev-workflow question |
| Agent SSH access from other hosts | Verified for this WSL environment only | Each agent host verifies its own SSH config and authorization |

Once exercised, record verified facts and evidence here rather than turning guesses into permanent defaults.
