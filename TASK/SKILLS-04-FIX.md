# TASK — SKILLS-04-FIX: Publication correctness and filesystem integrity

## 1. Implementation Instructions

**Task ID:** SKILLS-04-FIX  
**Objective:** Resolve the three independently reproduced findings (F1–F3) from project-lead review before Skills Library PoC 1 acceptance, without redesigning the library or changing the accepted RAG baseline.  
**Prerequisites / dependencies:** SKILLS-01–04 agent-verified; reviewed implementation commit `5697872326adb1d58498c1b56bbfae7f946c579c` (subsequent handover commit is documentation/evidence only). Lead acceptance remains pending.

### References

- [SKILLS-DESIGN.md](../planning/design/SKILLS-DESIGN.md) — D2–D5, especially §§5.1, 6.1–6.3, 7.2, 8.1 and AC3–AC8/AC9.
- [SKILLS-02](SKILLS-02.md), [SKILLS-03](SKILLS-03.md), [SKILLS-04](SKILLS-04.md) and their evidence.
- `implementation/src/haai_skills/` — particularly maintenance.py, registry.py, retrieval.py, catalogue.py, validation.py, search.py, serve.py and locking.py.
- [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md), [PROGRESS.md](../PROGRESS.md), [Skills usage guide](../docs/SKILLS-USAGE-GUIDE.md).

### Execution rules

- Follow the approved architecture and existing stack/packaging; use Python 3.12, uv, existing lockfile, PyYAML and official MCP SDK/FastMCP. No dependency upgrades, RAG changes, new databases, new frameworks, or unrelated refactors. Protect live RAG venvs/services/data; use an isolated locked test environment.
- Reproduce each finding with synthetic fixtures **before** patching, add regression tests, implement and test each fix incrementally, and run all accumulated tests at the final gate. Preserve core/CLI/MCP contracts and live per-skill maintenance. Ordinary implementation choices remain delegated; escalate material design changes.
- All potentially destructive failure tests must be confined to disposable synthetic directories, including external-path sentinel directories created within the same temporary test root. Never construct tests targeting actual cluster/user files, shared installations or real bundles.
- Preserve proof of failing-before/passing-after cases. A previously green suite does not establish correctness of these edge cases.

### F1 — Source metadata must not leak through published discovery

**Reproduced:** Publish a skill with description A, edit the source description to B, then run `refresh`. `list_published` returns B while `get_skill` returns the approved A snapshot. `maintenance.refresh` overwrites the registry metadata read by discovery/search. This violates publication isolation and misroutes agents.

**Required behaviour:**
- Separate editable-source metadata/validation observations from published snapshot metadata; choose an appropriately small schema or retrieval implementation. Every researcher-facing discovery/search result must be derived solely from the active verified snapshot/revision; never use draft metadata even if source is invalid, missing or changed.
- Keep the admin catalogue informative about current source descriptions/validation/dirty state and actual publication state. Refresh does not change active published metadata or contents. Republish updates metadata and contents coherently; unpublish hides them.
- Handle existing PoC registries safely: if stored metadata may have been contaminated, consult or reconstruct from the approved snapshot rather than silently trusting it. Document any necessary compatible migration/reconciliation, preserving publication state and failing closed on integrity error.
- Tests: publish A, edit only description/category/scope or other relevant metadata to B, refresh/status, assert list/search/get consistency at old revision and no draft leak; test invalid and missing source; republish then assert new metadata/routing, and unpublish/republish. Include real MCP client checks while server is running.

### F2 — Strict filesystem safety across publication and retirement

**Reproduced cases (in disposable fixtures):**
1. Set an otherwise valid published registry entry's snapshot to `skills/audit-skill`. Retrieval refuses it, but `unpublish` accepts it and removes the editable source directory.
2. Replace `published/audit-skill` with a symlink to a disposable sibling outside the configured bundle. `publish` creates the snapshot outside the bundle and activates a registry entry that retrieval rejects.

**Required behaviour:**
- Apply one consistent, config-aware publication path/identity validation policy to registry reading/consumption, status, discovery, retrieval and every mutating operation. Enforce valid skill identity, revision/checksum format and consistency, exact canonical active snapshot location for the declared skill/revision below the configured published root (including nondefault layouts), no absolute/traversal paths or symlink components, no other skill's snapshot, source, config, registry, catalogue, or other instance data. Distinguish a missing legitimate active snapshot from a malformed path; refuse unsafe state before mutation.
- Prevent writes/deletes through symlinked or unexpected generated directories. Check staging/final paths, publication retries, unpublication, old-revision retirement and refresh/orphan cleanup. Do not delete arbitrary unexpected directories, follow symlinks or assume a directory is HAAI-owned just because it is inside published/. Refuse or report ambiguous state for administrator inspection.
- If unsafe state or path is detected, fail closed with clear sanitized diagnostics; leave source, unrelated/other-instance files and previous valid publication intact. Safe retirement is limited to validated, owned snapshot/staging locations, respecting the existing reader/mutation locks. Ensure failures during activation/recovery do not delete the previous valid snapshot or accidentally expose unpublished material.
- Tests: the two reproduced cases, absolute/relative traversal, cross-skill/revision or cross-bundle pointers, symlinked ancestors/final paths, malformed revision/checksum, unexpected orphan entries, normal configured custom layout, legitimate cleanup and failed operation safety. Verify sentinel data and previous approved state survive every unsafe operation. Test list/search/get/status and CLI as applicable; do not rely solely on retrieval denial.

### F3 — Published snapshot content integrity and revision guarantees

**Reproduced:** Edit published SKILL.md directly within a disposable test bundle. The active snapshot is still considered intact, and its changed content is returned with the original revision, including when that exact expected_revision is provided. Current checks establish presence but not content integrity.

**Required behaviour:**
- Verify actual active snapshot contents against recorded publication identity/checksum using the existing deterministic SHA-256 package hash semantics. Detect changed, added or deleted files, including supporting files, and unsafe entry types. A revision identifies the exact approved package; a matching expected_revision string alone is insufficient.
- Ensure status reports inconsistent snapshot state accurately; list/search do not advertise inconsistent snapshots as valid and get/get-file refuse to serve modified content, even when the requested file itself has not changed. Never fall back to editable source or silently rewrite checksums. Distinguish missing, corrupt and withdrawn state. A missing or corrupt snapshot must not be considered an unchanged already-current publication.
- Perform integrity checks within appropriate shared/exclusive coordination, preserving coherent check/read/retirement behaviour. Choose a bounded, efficient implementation suitable for small skill packages; if caching is used, demonstrate it cannot mask changes. No expensive unbounded work, external database or new dependency.
- Define and document a safe explicit recovery path for corrupted generated state using existing admin commands (e.g. validated unpublish/republish); do not automatically trust or repair corrupted content. A failed recovery must not delete unrelated files or activate an invalid version.
- Tests: modify main instructions, modify supporting files, add/delete a supporting file, change metadata in snapshot, unsafe symlink, corrupt registry checksum/revision and same-content republish recovery; assert status, discovery/search and both retrieval paths fail safely and old revision cannot return inconsistent content. Exercise valid, unchanged packages, clean restoration and live publication.

### Verification and PRACE scope

- Add tests in a dedicated follow-up suite (e.g. `testing/skills04_fix/`) or the relevant existing suites, with reproducible runners. Demonstrate all F1–F3 regressions locally as implemented, then run the full accumulated Skills suite, complete RAG regression chain, environment smoke/dependency integrity and lockfile diff.
- On explicit assignment, authorize bounded PRACE testing in a fresh user-owned `~/haai-skills-test/<run-id>/` workspace only. Follow exact pushed commit → verified SHA → git archive/sync → state stamp and integrity manifest → native locked environment. Retest filesystem/path/atomicity/locking on actual NFS-backed storage and exercise live MCP discovery/retrieval, publication, withdrawal, two-bundle isolation and admin scenario through bounded loopback/SSH-forwarded client. Heavy regression suites use bounded CPU Slurm jobs; no GPU, sudo, production bundle, shared installation or persistent service.
- Avoid repeating the quota incident: one task-owned test environment at a time, collect evidence before cleaning only the task-owned tree, stop task-owned processes/tunnels/jobs. Record exact commands, outcomes and tested SHA/remote stamp, job IDs, sanitized evidence, cleanup and any unrun checks. Fix/retest within scope; stop if blocked.
- Update usage/recovery documentation only where changed behaviour requires it; preserve original approved design and prior TASK reports. No official release, GitLab MR, software tools workstream, harness implementation or production deployment.

### Acceptance criteria and verification

| ID | Required outcome | Verification |
| --- | --- | --- |
| FIX-1 | Published metadata/routing immutable until explicit publication (AC3/AC4/AC6/AC7) | F1 fail-before/pass-after tests, admin catalogue and actual live MCP list/search/get consistency |
| FIX-2 | Filesystem mutations and cleanup fail closed on malformed/unsafe publication state (AC4/AC5/AC7/AC9) | F2 both reproductions, path/symlink/identity/cross-instance and sentinel preservation tests, legitimate publish/unpublish/refresh and failure cases |
| FIX-3 | Revision/content integrity (AC4/AC5/AC6/AC7) | F3 fail-before/pass-after tests for all content changes, status, list/search/get/get-file and explicit recovery |
| FIX-4 | Concurrency and established behaviour preserved | Full Skills suite including real concurrent reads/publication, live admin workflow, separate bundles and MCP protocol tests locally and on PRACE |
| FIX-5 | RAG baseline retained | Original RAG source and lockfile unchanged; dependency integrity and full existing RAG regression chain, no live RAG modification |
| FIX-6 | Evidence and handover | Exact tested SHA, remote state stamp, test counts, failures/retests, cleanup and AC3–AC9 traceability; update PROGRESS.md and this report, commit/push; lead acceptance pending |

Mark Complete (agent-verified) only if all criteria pass. Do not mark the Skills Library lead-accepted or proceed to another workstream.

## 2. Progress Report

<!-- Agent: replace this comment when work starts; preserve Section 1.
- Status:
- Last updated:
- Findings and root causes:
- Changes and migration/recovery implications:
- Fail-before/pass-after evidence per F1–F3:
- Verification: actual commands, counts, tested commit, remote stamp, job IDs, evidence, environment/dependency checks, regressions, cleanup, failed/not-run checks:
- Remaining work and blockers:
- Handover:
- Project-lead acceptance: Pending.
Update PROGRESS.md and commit/push. -->
