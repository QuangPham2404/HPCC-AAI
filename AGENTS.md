# HAAI — Implementation Agent Instructions

## 1. Follow the assigned task

- Work only on the task file explicitly assigned by the project lead in `TASK/`. `TASK/TASK.md` is a template, not an executable task. Do not select or start another task on your own.
- Before implementation, read the assigned task's **Implementation Instructions**, the relevant entries in [PROGRESS.md](PROGRESS.md), and the referenced approved design sections. For RAG work, [RAG-DESIGN.md](planning/design/RAG-DESIGN.md) is the architectural source of truth. Consult [PLAN.md](PLAN.md) for roadmap context if needed.
- Route workflow-specific work using the **Repository map** below: read the applicable workflow before acting, not both by default. Do not treat development/testing authorization as deployment authorization.
- Check prerequisites, existing code and any prior progress report before making changes. Resume from verified state rather than redoing completed work.
- If the task is unclear, conflicts with the approved design, lacks required prerequisites, or requires a material architectural/scope change, report the issue and ask the project lead for a decision. Do not silently change the design.

## 2. Implement and verify

- Put implementation code under `implementation/`. Use the existing `testing/` directory for test artifacts when appropriate, following the assigned task's scope.
- Make ordinary implementation decisions independently within the approved architecture. Reuse existing components where suitable; do not overengineer, introduce unrelated features, or refactor unrelated work.
- Keep changes limited to the assigned task and necessary verification/documentation. Do not change approved design documents, task instructions, or other tasks without explicit authorization.
- Follow [DEVELOPMENT-WORKFLOW.md](workflow/DEVELOPMENT-WORKFLOW.md) for implementation and testing: implement locally → run applicable local checks → commit and push to GitHub → synchronize the exact pushed commit to PRACE and test **only if needed and authorized**. Repeat this sequence for fixes; do not sync uncommitted changes. Ordinary task-scoped commits/pushes to the intended GitHub branch are part of this workflow unless the task or project lead restricts them; never force-push. Stop if the intended branch is unclear or the push fails.
- For official release or PRACE deployment integration, follow [DEPLOYMENT-WORKFLOW.md](workflow/DEPLOYMENT-WORKFLOW.md) only with explicit authorization; routine development does not require a release, GitLab MR or deployment.
- Run the tests and verification required by the task. Record actual commands, results and relevant evidence. Distinguish passed, failed and not-run checks; never claim a check passed without evidence.
- Respect host permissions and cluster policies. Do not commit credentials, private cluster documents, generated databases, or other sensitive/runtime artifacts. Do not deploy to or modify external infrastructure beyond the assigned authorization.

## 3. Record progress and handover

Before finishing or handing off:

1. Append/update the **Progress Report** in the assigned task file. Keep the original implementation instructions unchanged. Record status, work completed, files changed, test evidence, remaining work and blockers.
2. Update [PROGRESS.md](PROGRESS.md) with the task's current status and concise overall progress, including any handover information. Add the task row if not already registered and explicitly assigned.
3. Mark a task complete only when its acceptance criteria have been verified. Otherwise use In progress or Blocked, with the remaining steps and reasons. Distinguish agent verification from project-lead acceptance.
4. Commit and push the task-scoped handover updates following the development workflow, unless the task or project lead restricts this. Record the tested implementation commit separately from any documentation-only handover commit.
5. Report the outcome to the project lead. Stop after the assigned task; wait for further instructions. Do not publish releases, modify PRACE GitLab infrastructure or perform official deployment without explicit authorization.

## Repository map

| Path | Purpose |
| --- | --- |
| [workflow/DEVELOPMENT-WORKFLOW.md](workflow/DEVELOPMENT-WORKFLOW.md) | Implementation, local checks, GitHub checkpoint, optional PRACE sync/testing and evidence collection; read for development tasks |
| [workflow/DEPLOYMENT-WORKFLOW.md](workflow/DEPLOYMENT-WORKFLOW.md) | Versioned releases, GitLab integration/MR and authorized official PRACE deployment; read only for deployment-related tasks |
| `planning/design/` | Approved architecture and design specifications |
| `planning/investigation/` | Reference investigations |
| `TASK/` | Assigned implementation tasks and their progress reports |
| `TASK/TASK.md` | Template for new tasks |
| `PROGRESS.md` | Overall implementation status and handover |
| `implementation/` | Implementation code |
| `testing/` | Existing test/verification workspace |

Keep the workflow lightweight: the task file is the execution specification, the design is the architectural authority, the applicable workflow governs execution, and PROGRESS.md is the overall handover index.
