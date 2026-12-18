# HAAI — Deployment Workflow (PRACE cluster)

**Status:** Infrastructure investigated read-only on 18 December 2026 against the PRACE GitLab repository (`hpcc/hpcc-prace-hpc`, `main` at that date) and the live cluster. The HAAI-specific integration steps are **[Proposed]** and require the repository's normal review and authorization. This is still **not an implemented runbook**.
**Purpose:** Controlled integration of a released HAAI package into the PRACE cluster.
**Companion:** [DEVELOPMENT-WORKFLOW.md](DEVELOPMENT-WORKFLOW.md).

Evidence labels: **[Verified]** = read directly from repository files, configuration or a live cluster check; **[Inferred]** = reasonable interpretation supported by evidence; **[Proposed]** = recommendation not yet implemented or approved; **[Unresolved]** = insufficient information.

## 1. Repository responsibilities

- **GitHub — [HPCC-AAI](https://github.com/QuangPham2404/HPCC-AAI):** HAAI source code, history, packaging metadata, tags and **versioned releases**. The release identifies the exact application version to install.
- **PRACE GitLab — `hpcc/hpcc-prace-hpc`:** **[Verified]** the authoritative infrastructure repository. It is an Ansible codebase that provisions and configures the whole cluster; `main` is protected and changes only through merge requests with CI. The HAAI change is an installation/deployment integration referencing a specific HAAI release — not a copy of HAAI development.
- **PRACE cluster:** target environment. **[Verified]** the user-facing login pod has no `git` and no `rsync`; users cannot install system software; `/apps` is read-only. All software deployment is done by the infrastructure's Ansible roles, as root, from the operator's controller.
- **Local WSL:** used for read-only inspection and for preparing the GitLab branch/MR. **[Verified]** SSH access to the GitLab host works from the configured environment (`ssh -T prace-gitlab` authenticates successfully); push/write access to the project is expected from the project lead's account but has not been exercised.

## 2. Verified infrastructure architecture

How the cluster is provisioned and deployed (from the repository's own documentation and code):

- **Ansible from a dedicated controller.** **[Verified]** Convergence runs on the cluster owner's workstation through `infra/tools/run-ansible.sh`, using a pinned `ansible-core` (2.19.13) virtual environment. Nothing is installed from arbitrary machines; the controller holds the only root/admin keys for the nodes.
- **`infra/playbooks/fleet.yml` is the main playbook.** **[Verified]** It is **armed-only**: without `-e fleet_armed=true` the play matches no hosts. It enforces a cluster lease check, then applies roles in a fixed order, each behind a tag (`net`, `repo`, `base`, `storage`, `accounts`, `quota`, `nfs`, `apps`, `gpu`, `k3s`, `slinky`, `observer`, plus `never`-tagged opt-in roles).
- **Merge does not deploy.** **[Verified]** CI cannot reach the lab. After a merge, the authorized operator applies the change from the controller in an agreed window: scoped preview with `--check --diff`, apply, re-run expecting `changed=0`, then functional verification and evidence recording. This is documented in the repository's `CONTRIBUTING.md` and `docs/overview/making-changes.md`.
- **`/apps` is the shared software area.** **[Verified]** A dedicated volume on the login node, NFS-exported **read-only** to the workers, mounted inside the job/login pods, root-owned. Roles write into `/apps` only on the login node, and only after asserting the filesystem is mounted from the expected device (fail-closed `findmnt` checks in `roles/apps_env` and `roles/apptainer`). `/apps` persists across login-pod recreation.
- **Offline package repository.** **[Verified]** The login node hosts a package repository (`roles/fleet_repo`) that downloads pinned artifacts from upstream while it has campus network access, verifies signatures/hashes, and serves the compute nodes, which otherwise have no internet transit. Download steps are separated from deployment steps by tags so a deployment never needs the internet.

## 3. Verified package integration patterns (pick from these — do not invent a new architecture)

Four established ways software reaches `/apps` or the cluster, with the repository files that implement them:

| Pattern | Mechanism | Reference files | Version pinning |
| --- | --- | --- | --- |
| **A. Pinned download + unpack into `/apps`** (Apptainer, GCC, BeeGFS) | Exact upstream files listed with `sha256` in role defaults; downloaded by a dedicated repository step; unpacked — **never installed** — into a versioned `/apps` tree by a checksum-manifest, fail-closed unpack script; Lmod modulefile optional | `infra/roles/fleet_repo/defaults/main.yml` (`fleet_repo_extra_packages`, `fleet_repo_apps_packages`), `infra/roles/apps_env/` (incl. `files/nscc-apps-unpack.sh`), `infra/roles/apptainer/` | NEVRA + `sha256` per file |
| **B. Pinned upstream URL download** (OpenHPC release RPM) | `ansible.builtin.get_url` with `checksum: sha256:…` directly in the task | `infra/roles/fleet_repo/tasks/main.yml` (OpenHPC release block) | URL + `sha256` |
| **C. Revision-pinned vendored copy** (PRACE harness helpers) | Files live in the GitLab repository; the role refuses unless the controller's checkout is **clean and exactly at a 40-hex revision pin**, then copies them into `/apps/prace/<revision>/` | `infra/roles/harness_helper/` | Git commit SHA + clean-tree assertion; **[Verified]** live on the cluster (`/apps/prace/<40-hex-sha>/`) |
| **D. Digest-pinned container images** (Slurm/Slinky stack) | Images referenced by digest in role defaults; deployed as K3s `HelmChart` manifests; workers import pinned archives | `infra/roles/slinky/`, `infra/roles/k3s/` | Image digests + chart archives |

**[Inferred] HAAI should follow Pattern A/B** (pinned download of a released artifact from GitHub, unpacked into a versioned `/apps` tree): it matches the senior's "pull … a particular version" wording, keeps HAAI source out of the infrastructure repository (only pins and glue live there), and reuses the exact Apptainer/GCC precedent. Pattern C would mean copying HAAI code into the infrastructure repository, which the agreed approach explicitly avoids; Pattern D applies only if HAAI is eventually containerized as a cluster service.

## 4. GitLab branches and merge requests

**[Verified]** from `CONTRIBUTING.md`, `AGENTS.md` and `.gitlab/`:

- **Workflow per change:** open a *Task* issue (claim) → shared resource: *Lease* issue → destructive action: *Change request* issue with human approval → branch → MR → CI green → review by someone other than the author → a Maintainer merges to `main`.
- **Branch naming:** `git switch -c <you>/<task>-<topic>`; agents use worktrees with `agent/<who>/<topic>`.
- **Every clone must enable the secret-scan hook:** `git config core.hooksPath .githooks`. **[Verified]** this is **not yet set** in the local clone used for this investigation.
- **MR template** (`.gitlab/merge_request_templates/Default.md`) requires: what/why (closing an issue, task ID), evidence ("a claim is not evidence"), verified vs not-verified, risk and rollback, and a checklist (no credentials; records updated; Ansible previewed with `--check` and re-run `changed=0`; reviewed by a different person).
- **Evidence is append-only** under `evidence/YYYY-MM-DD/<topic>/` with `SHA256SUMS`; CI verifies the checksums. Work is recorded in `docs/plan/LOG.md` (dated entry) and `docs/plan/TASKS.md`.
- **CI (`.gitlab-ci.yml`):** stages `check`/`test`/`lab`. Repository jobs on every push: secret scan, evidence checksums, Ansible syntax, the offline Python test suite (four parallel jobs, skipped with a warning on documentation-only branches), audit checks, Python/role tests, GitHub-export gate. The only lab job is a **read-only** drift audit that runs on `main` on a schedule or manually. No CI job deploys anything.
- **Target branch for the HAAI MR: `main`** (protected; Maintainer merges).

**Assessment of the existing HAAI branches** **[Verified]:** local `HAAI-development` and `HAAI-deployment` are both pure pointers at `main` (no commits, never pushed). `HAAI-deployment` is suitable in substance as the MR source branch for the deployment integration, but the established convention is `<owner>/<task>-<topic>` naming; **[Unresolved]** whether to rename before pushing (recommended, e.g. `<owner>/haai-deployment`) is a project-lead decision. `HAAI-development` has no role in the deployment path — development iterations do not touch the infrastructure repository (see the development workflow).

## 5. Release and version pinning (the senior's requirement)

> "Include it as part of your merge, then it will pull and deploy your package only. And can you make a release as part of your MR so that it downloads a particular version and not just whatever is on the main or testing branch."

**[Verified] how the repository expresses this today:**

- Nothing in the infrastructure tracks a moving branch of anything. Every integration names exact versions: `sha256`-pinned files (Pattern A/B), digests (Pattern D) or commit SHAs (Pattern C). Upstream repos that move superseded files force pin renewal — pins are never loosened.
- "Pull and deploy your package only" maps to the **opt-in role tag** precedent: roles that must never run in a default converge are tagged `[<name>, never]` in `fleet.yml` (exactly how Apptainer is wired) and are applied with a scoped `--tags <name>` run. A scoped converge changes only that package.
- **[Inferred] "make a release as part of your MR"** means: the versioned, immutable artifact the MR pins must be **published before the MR is submitted** — for HAAI that is a **GitHub release** on HPCC-AAI (tag `vX.Y.Z` plus release archive). The MR then contains the pins (URL + `sha256`), so the deployment downloads that exact artifact. A GitHub release and the GitLab MR remain two operations, joined by the pinned checksum.
- **[Verified]** GitHub is reachable from the cluster's login pod over HTTPS and SSH (see the development workflow). **[Inferred]** the login node host (where Ansible downloads run) can also reach GitHub: it already downloads from other upstream HTTPS repositories through campus access. **[Unresolved]** a direct `curl` check from the login node host is an owner action; if GitHub were blocked there, the artifact can be staged through the established repository step instead.

Checksums/immutability: the GitHub source tarball URL for a tag is fixed, and the `sha256` pin makes the artifact content immutable regardless of URL stability — consistent with the repository's existing practice.

## 6. Dependency management

- **System-level dependencies** (RPMs) are declared in `infra/roles/fleet_repo/defaults/main.yml`, downloaded into the offline repository with signature verification, and installed only by the roles that need them, version-locked where it matters (e.g. the GPU stack). **[Verified]**
- **Application-level dependencies** are unpacked into versioned `/apps` trees, never installed into the host OS (Apptainer ships its own libraries inside its `/apps` tree for exactly this reason). **[Verified]**
- **Git is not required on the cluster** for any deployment pattern: downloads happen on the login node via the roles, and vendored copies come from the operator's controller checkout. **[Verified]**
- **[Unresolved] HAAI's Python dependencies.** There is **no pip/PyPI precedent** in the infrastructure repository, and the login pod only has Python 3.9 with no system pip. Options, in the order currently recommended: (a) the HAAI release archive bundles a pinned, Python-3.9-compatible wheel set and a bootstrap script that builds a private venv under the `/apps` tree — self-contained, offline, follows the "carry your dependencies in `/apps`" precedent; (b) the MR documents an admin-run venv build from PyPI (requires network at apply time — weaker); (c) a containerized HAAI (Pattern D) sidesteps the question but changes the hosting architecture. **This needs a project-lead decision with the senior before the MR.**

## 7. Deployment lifecycle (verified from the repository's records)

1. **MR opened:** CI runs repository-only checks; reviewers verify evidence.
2. **MR merged by a Maintainer:** nothing happens on the cluster.
3. **Operator applies in an agreed window:** scoped, armed converge from the controller (`--check --diff` preview, apply, re-run `changed=0`), respecting the cluster lease conventions.
4. **Verification:** role-internal fail-closed assertions plus operator checks on the cluster; acceptance evidence recorded under `evidence/` with checksums; `LOG.md`/`TASKS.md` updated; if any drift-tracked file changed, the audit baseline is re-recorded in a follow-up MR.
5. **Upgrades:** new pinned version in a new MR; the old version's `/apps` tree remains (versioned directories coexist), so **rollback** is either repointing to the previous pin (revert MR: `git revert -m 1 <merge-sha>` on a new branch, same converge procedure) or simply leaving the old tree in place while the service uses it.
6. **Scope isolation:** an opt-in-tagged role (§5) means an HAAI deployment touches only the HAAI tree under `/apps` — no wider cluster provisioning.

## 8. Proposed procedure for the first HAAI deployment MR

All steps are **[Proposed]**; each needs the repository's normal review. Steps 1–2 are HAAI-side; 3–8 GitLab-side.

1. **Reach a verified milestone** through the [development workflow](DEVELOPMENT-WORKFLOW.md); the release must not be a development snapshot.
2. **Publish the GitHub release** on HPCC-AAI: tag `vX.Y.Z`, release notes (scope, known limits, verification evidence), and a release archive that contains the installable package (code + bundled dependencies per the §6 decision + install/verification instructions). Record the archive's `sha256`.
3. **Open a Task issue** in the GitLab project for the HAAI integration; claim it. (A Lease issue is not expected to be needed for an additive `/apps` install, but follow the owner's judgment.)
4. **Branch** from a fresh `main` following the naming convention (e.g. `<owner>/haai-deployment`); enable the secret-scan hook.
5. **Add the integration, following Pattern A/B:**
   - a new role (working name `infra/roles/haai`) with defaults pinning: release tag, archive URL, `sha256`, install prefix `/apps/haai/<version>` (or `/apps/sw/haai/<version>`), optional Lmod modulefile;
   - tasks asserting the `/apps` mount (copy the `apps_env`/`apptainer` fail-closed pattern), downloading with `get_url` + checksum (Pattern B) or via a dedicated `fleet_repo` pin (Pattern A), unpacking idempotently into the versioned prefix, root-owned `0755`;
   - wire into `infra/playbooks/fleet.yml` as `{role: haai, tags: [haai, never], when: "fleet_role == 'login'"}` — opt-in only;
   - an offline test script (`infra/tools/test-haai-*.py`) and its CI wiring, following the existing `test-apps-env.py` precedent.
6. **Validate locally:** syntax check, the new offline tests, secret scan; document the preview/apply/verify commands for the operator in the MR.
7. **Submit the MR** using the template: state the HAAI version and release link, the pinned checksum, dependency impact, expected deployment behavior (scoped `--tags haai` converge on the login node), verification plan, and rollback (revert MR; previous tree remains). CI must pass; obtain a non-author review; a Maintainer merges.
8. **After merge:** the owner applies the scoped converge in an agreed window and records evidence; HAAI-side verification (e.g. module load / CLI version / MCP server smoke test per the release's instructions) is executed and archived. Upgrades repeat from step 2 with a new pinned version.

## 9. Security and privacy constraints (this repository is public)

- Never commit infrastructure addresses, hostnames, network details, account lists, credentials, tokens or cluster configuration values into HPCC-AAI. This document deliberately references only repository-relative paths, the GitLab project path and generic role names.
- The MR itself lives in the private GitLab repository and can carry operational detail; its evidence directory must still follow that repository's append-only, checksummed, no-secrets rules.
- HAAI release archives must not embed cluster-specific configuration, private document bundles or credentials — cluster-specific content is supplied at deployment/configuration time, not baked into the public package.

## 10. OPEN — remaining questions

| Question | Status |
| --- | --- |
| Python dependency strategy for the deployed package (§6 options a/b/c) | **[Unresolved]** — project-lead decision with the senior; recommended: bundled wheels (a) |
| GitHub reachability from the login node host (where downloads run) | **[Inferred]** available; direct check is an owner action |
| Where the deployed HAAI service runs and its lifecycle (login-pod user process vs K3s service) | **[Unresolved]** — tied to RAG-DESIGN D5 hosting checks; package install into `/apps` is deployable independently of this |
| Rename of `HAAI-deployment` to convention-compliant branch naming before pushing | **[Unresolved]** — project-lead decision |
| Modulefile (Lmod) exposure for HAAI, or plain `/apps/haai/<version>/bin` PATH use | **[Proposed]** modulefile for consistency; decide with the senior |
| Whether the senior expects the GitHub release itself to be linked/reviewed inside the GitLab MR | **[Inferred]** yes (pins + link in MR); confirm at MR time |
| GitLab project write access for the project lead's account | **[Verified]** SSH auth works; push not yet exercised |

**Do not execute a deployment, modify the PRACE GitLab repository, publish a release, create an MR, or install cluster-wide software just to complete this document.** Record evidence first; escalate material uncertainties to the project lead.
