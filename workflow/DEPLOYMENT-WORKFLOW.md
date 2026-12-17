# HAAI — Deployment Workflow (PRACE cluster)

**Status:** Agreed high-level approach; **not an implemented or validated deployment runbook**.  
**Purpose:** Controlled integration of a released HAAI package into the PRACE cluster.  
**Companion:** [DEVELOPMENT-WORKFLOW.md](DEVELOPMENT-WORKFLOW.md).

## 1. Repository responsibilities

- **GitHub — [HPCC-AAI](https://github.com/QuangPham2404/HPCC-AAI):** HAAI source code, history, development, packaging metadata, tags, and releases. The release should identify the exact application version to install.
- **PRACE cluster GitLab — `HPCC/hpcc-prace-hpc`:** Existing cluster infrastructure repository seen by the user. The proposed change is an installation/deployment integration (potentially multiple files) referencing a specific HAAI release, not copying ongoing HAAI development into this repository.
- **PRACE cluster:** Target environment to which the infrastructure deployment mechanism is expected to install the selected HAAI package.
- **Local WSL:** Git operations and preparation of the GitLab merge request can be done here. The PRACE cluster login node does not currently have Git installed, but the official deployment method must be inspected before deciding whether Git is required.

The exact GitLab repository URL, clone URL, provisioning framework, and deployment triggers have **not** been independently inspected. The user has demonstrated successful `ssh -T prace-gitlab` authentication from local WSL, but this is not proof of project write access.

## 2. Senior's requirements (reported by project lead)

1. Include the software/package integration and required dependencies **in the GitLab merge request**, instead of asking for an ad-hoc manual installation on the PRACE cluster.
2. Configure the mechanism to **pull and deploy the HAAI package only**, rather than requiring unnecessary unrelated changes.
3. **Publish a release** for the package as part of the MR preparation; retrieve a **specific release version**, never a moving `main` or `testing` branch.

These requirements describe the intended outcome; the implementation details and interpretation of “make a release as part of your MR” must be verified against existing PRACE conventions. A GitHub release and a GitLab MR are distinct operations.

## 3. Proposed sequence (subject to inspection)

1. **Complete and verify a milestone** through [the development workflow](DEVELOPMENT-WORKFLOW.md). A development snapshot should not automatically be treated as release-ready.
2. **Prepare HAAI packaging** in GitHub: establish the supported install method, explicit runtime/system dependencies, configuration, entry point, and verification procedure. Use `requirements.txt`, `pyproject.toml`, or container packaging **only if the implementation warrants it**. No format is selected yet.
3. **Create an immutable version reference** (for example `v0.1.0`, illustrative only) to the tested commit, and publish an associated GitHub Release with release notes and any required build artifact. Confirm the artifact can be accessed by the PRACE deployment system; do not assume network, authentication, or package-registry access.
4. **Inspect the PRACE GitLab infrastructure repository read-only** to find the existing package-deployment pattern, provisioning/CI/CD files, branch/MR conventions, dependency installation, version references, verification, and rollback support. Reuse the established method rather than designing a new one. Do not access or alter secrets.
5. **Create a GitLab feature branch on local WSL** and add the minimum PRACE-specific configuration/instructions needed to install HAAI and its dependencies. Pin the exact published release, ideally also verify an artifact checksum or immutable digest where supported. Do not point to a moving branch.
6. **Validate the proposed integration** with available non-destructive checks. Determine whether branch/MR pipeline tests can run without deploying. Do not assume every MR redeploys the cluster.
7. **Open a GitLab Merge Request** explaining HAAI version, source URL, dependency changes, target scope, testing evidence, security impact, expected deployment behavior and rollback method. Obtain required review/approval.
8. **Deploy through the confirmed PRACE process** after approval and at an authorized point. Verify the installed version and a non-destructive smoke test; record evidence and report failures.
9. **Upgrade deliberately** by publishing a new tested HAAI release and submitting a new MR updating the pinned version. Roll back only using the confirmed PRACE mechanism and authorization.

## 4. Example: version pinning (conceptual only)

**Do not copy this as an actual PRACE configuration file:**

```yaml
haai:
  source: "https://github.com/QuangPham2404/HPCC-AAI"
  version: "v0.1.0" # example released version, NOT main/testing
```

A branch such as `main` changes over time. A release tag points to a specific commit, provided it is not moved. For stronger reproducibility, prefer a fixed artifact digest/checksum where the deployment system supports one.

## 5. Release and MR checklist

| Check | Expectation |
| --- | --- |
| HAAI functionality | Acceptance criteria passed; release notes describe included scope and known limits. |
| Package installation | Reproducible installation procedure and dependencies documented and tested. |
| Release reference | Exact published version; no moving branch reference. |
| PRACE conventions | Existing GitLab deployment mechanism inspected and followed. |
| Privileges and security | No embedded credentials or elevated operations outside approvals. |
| Deployment scope | HAAI-specific changes and dependency impact explicitly documented. |
| Validation | MR/pipeline results and deployed smoke-test results recorded separately. |
| Rollback | Procedure and prerequisites verified or clearly declared unresolved. |
| Approval | Merge and production/shared-environment deployment require designated approval. |

## 6. OPEN — Agent investigation required

Inspect **read-only**, starting with the GitLab repository's README, CONTRIBUTING, `.gitlab/`, infrastructure and deployment definitions, and relevant previous MRs. Limit retrieval to files needed.

| Question | Current status |
| --- | --- |
| Exact PRACE GitLab project URL and authorized clone URL | **Unverified**. |
| How the cluster is provisioned/deployed | **Unknown** — no assumption of Ansible, containers or GitOps. |
| Whether an MR triggers tests, deployment, or a complete rebuild | **Unknown**. |
| How an individual package is downloaded and deployed | **Unknown** — inspect existing integrations. |
| Packaging choice and release artifact format | **Undecided** — requires HAAI implementation and PRACE conventions. |
| Package registry/source accessibility from PRACE | **Unknown**. |
| Exact dependency declaration format | **Unknown** — inspect established deployment files. |
| Release naming, tag policies, checksum/digest validation | **Unknown** — inspect conventions. |
| CI/CD permissions, branch protection and reviewers | **Unknown**. |
| Deployment target path, account, permissions, service lifecycle | **Unknown**. |
| How updates and rollback are performed | **Unknown**. |
| Meaning of “release as part of your MR” in senior's process | **Needs confirmation through examples/conventions**. |

**Do not execute a deployment, modify PRACE GitLab, publish a release, create an MR, or install cluster-wide software just to complete this document.** Record evidence first; escalate material uncertainties to the project lead.
