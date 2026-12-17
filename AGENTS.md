# HAAI — Implementation Agent Instructions

## 1. Follow the assigned task

- Work only on the task file explicitly assigned by the project lead in `TASK/`. `TASK/TASK.md` is a template, not an executable task. Do not select or start another task on your own.
- Before implementation, read the assigned task's **Implementation Instructions**, the relevant entries in [PROGRESS.md](PROGRESS.md), and the referenced approved design sections. For RAG work, [RAG-DESIGN.md](planning/design/RAG-DESIGN.md) is the architectural source of truth. Consult [PLAN.md](PLAN.md) for roadmap context if needed.
- Check prerequisites, existing code and any prior progress report before making changes. Resume from verified state rather than redoing completed work.
- If the task is unclear, conflicts with the approved design, lacks required prerequisites, or requires a material architectural/scope change, report the issue and ask the project lead for a decision. Do not silently change the design.

## 2. Implement and verify

- Put implementation code under `implementation/`. Use the existing `testing/` directory for test artifacts when appropriate, following the assigned task's scope.
- Make ordinary implementation decisions independently within the approved architecture. Reuse existing components where suitable; do not overengineer, introduce unrelated features, or refactor unrelated work.
- Keep changes limited to the assigned task and necessary verification/documentation. Do not change approved design documents, task instructions, or other tasks without explicit authorization.
- Run the tests and verification required by the task. Record actual commands, results and relevant evidence. Distinguish passed, failed and not-run checks; never claim a check passed without evidence.
- Respect host permissions and cluster policies. Do not commit credentials, private cluster documents, generated databases, or other sensitive/runtime artifacts. Do not deploy to or modify external infrastructure beyond the assigned authorization.

## 3. Record progress and handover

Before finishing or handing off:

1. Append/update the **Progress Report** in the assigned task file. Keep the original implementation instructions unchanged. Record status, work completed, files changed, test evidence, remaining work and blockers.
2. Update [PROGRESS.md](PROGRESS.md) with the task's current status and concise overall progress, including any handover information. Add the task row if not already registered and explicitly assigned.
3. Mark a task complete only when its acceptance criteria have been verified. Otherwise use In progress or Blocked, with the remaining steps and reasons. Distinguish agent verification from project-lead acceptance.
4. Report the outcome to the project lead. Stop after the assigned task; wait for further instructions. Do not push/commit or perform remote deployment unless authorized.

## Repository map

| Path | Purpose |
| --- | --- |
| `planning/design/` | Approved architecture and design specifications |
| `planning/investigation/` | Reference investigations |
| `TASK/` | Assigned implementation tasks and their progress reports |
| `TASK/TASK.md` | Template for new tasks |
| `PROGRESS.md` | Overall implementation status and handover |
| `implementation/` | Implementation code |
| `testing/` | Existing test/verification workspace |

Keep the workflow lightweight: the task file is the execution specification, the design is the architectural authority, and PROGRESS.md is the overall handover index.
