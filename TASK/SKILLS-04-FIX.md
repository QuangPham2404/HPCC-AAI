# TASK — SKILLS-04-FIX: Publication correctness and filesystem integrity

## 1. Implementation Instructions

**Task ID:** SKILLS-04-FIX  
**Objective:** Resolve the three independently reproduced findings (F1–F3) from project-lead review before Skills Library PoC 1 acceptance, without redesigning the library or changing the accepted RAG baseline.  
**Prerequisites / dependencies:** SKILLS-01–04 agent-verified; reviewed implementation commit `5697872326adb1d58498c1b56bbfae7f946c579c` (subsequent handover commit is documentation/evidence only). Lead acceptance remains pending.

### References

- [SKILLS-DESIGN.md](../planning/design/SKILLS-DESIGN.md) — D2–D5, especially §§5.1, 6.1–6.3, 7.2, 8.1 and AC3–AC8/AC9.
- [SKILLS-02](SKILLS-02.md), [SKILLS-03](SKILLS-03.md), [SKILLS-04](SKILLS-04.md) and their evidence.
- `implementation/src/haai_skills/` — particularly maintenance.py, registry.py, retrieval.py, catalogue.py, validation.py, search.py, serve.py and locking.py.
- [AGENTS.md](../AGENTS.md), [DEVELOPMENT-WORKFLOW.md](../workflow/DEVELOPMENT-WORKFLOW.md), [PROGRESS.md](../PROGRESS.md), [Skills Administrator Guide](../docs/SKILLS-ADMIN-GUIDE.md).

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

- **Status:** Complete (agent-verified); project-lead acceptance pending.
- **Last updated:** 25 December 2026.
- **Findings and root causes** (all reproduced on the unpatched code before any fix):
  - **F1:** `refresh` overwrote the registry metadata of published entries with source metadata, and list/search read that copy.
  - **F2:** the registry's `snapshot` string was used as a path without an identity check (`unpublish` deleted whatever it named), and publication/cleanup followed or removed whatever existed under `published/`. Related gaps found and closed: orphan cleanup deleted any directory there, including the approved snapshot when the entry pointed elsewhere or the registry was lost; the lock file could be created through a symlink; a skill name containing a path was not rejected before staging.
  - **F3:** intact meant "`SKILL.md` exists"; content was never compared with the recorded revision.
- **Changes:**
  - New `snapshot.py`: one config-aware policy used by status, discovery, retrieval, startup check and every mutation. It classifies a published entry as ok, missing, corrupt or unsafe (canonical `<published>/<name>/<revision>`, revision = checksum, no symlink component, recomputed package hash, metadata read from the verified snapshot). Bytes served are compared with the verified per-file digest. No cache; hashing is bounded by the package limits (measured on WSL: about 26 ms to list 50 skills, about 62 ms for a 63 MiB package).
  - `maintenance.py`: preflight checks before any write; deletion only of policy-checked snapshots, strictly named staging directories and unreferenced snapshots whose content matches their name; everything else is reported. Replacing a corrupt snapshot is rolled back on failure. The catalogue is now generated after retirement, so it no longer lists content that is about to be removed.
  - `retrieval.py`, `catalogue.py`, `cli.py`, `serve.py`, `validation.py`, `locking.py`: use of the policy, corrupt/unsafe reporting, bounded package digest, no-follow lock file. The four MCP tools, CLI commands and exit codes are unchanged; `status --json` gains `corrupt_snapshots` and `unsafe_entries`.
  - One existing test changed: `test_binary_and_symlink_targets_are_refused` (SKILLS-02) planted files inside a published snapshot and expected per-file handling. It now publishes the binary file properly; both refusals are still asserted.
- **Migration and recovery:** no registry format change and no migration step. Contaminated metadata is never served and the next `refresh` replaces it from the approved snapshot (checked with a bundle written by the reviewed code). Missing/corrupt snapshot: `publish` or `unpublish` the skill. Unsafe state: all operations on it, and `refresh`, are refused until an administrator inspects it. Procedures: [Skills Administrator Guide §6](../docs/SKILLS-ADMIN-GUIDE.md#6-troubleshooting-and-recovery).
- **Fail-before / pass-after:** `testing/skills04_fix/reproduce.py` reproduced 4/4 review cases before and 0/4 after. Regression suite on unpatched code: 57 failures and 10 errors including subtests, over 34 tests; after the patches 35/35 (one test added during F3). Each patch was tested with the SKILLS-02/03 suites before the next. Commits: F1 `5662ea3`, F2 and F3 in the two following `fix(skills)` commits.
- **Verification:** tested commit `c2dc4b7723d1b16affc85727020d27d546d1283b` (pushed, GitHub SHA verified, `git archive` sync, manifest OK, remote stamp identical). The later handover commit is documentation/evidence only.

| Check | Result |
| --- | --- |
| Local, isolated clone with its own locked environment (`01fe3b8`; `c2dc4b7` adds one evidence file only) | Skills 35 + 7 + 19 + 47 + 59 = 167/167; RAG 111 + 91 + 21 + 37 + 38 = 298/298; smoke and `uv pip check` passed |
| PRACE job 3349 (CPU, `COMPLETED 0:0`, 21:58; Skills bundles on the NFSv4 home) | Skills 167/167; RAG 298/298; smoke and dependency check passed |
| PRACE login-pod admin scenario (two bundles, two services) | 43/43 |
| PRACE cross-host: login pod publishes, compute node reads | 400 reads over 16/16 revisions; 0 mixed, 0 refused |
| Workstation SDK client through SSH forwarding | F1, F2, F3, recovery without restart and withdrawal behave as required |
| RAG source, `uv.lock`, `pyproject.toml` | Unchanged; RAG source and lockfile identical to the accepted baseline `cf315b9` |

  Evidence: [testing/skills04_fix/evidence/](../testing/skills04_fix/evidence/).
- **Incident:** job 3347 (first run, same commit) also passed, but a failed log copy was followed by removal of the task-owned test tree, so only condensed output remains. The tree was re-synced and all login-pod checks and the full job were rerun (3349), except the tunnel demonstration, whose transcript had been captured locally. No other data was affected.
- **Not run:** agent-harness/LLM demonstration (lead acceptance); GPU (not required).
- **Cleanup:** task-owned services, tunnel, jobs and `~/haai-skills-test` removed. The existing local `.venv` and all RAG bundles/services were not touched.

| Criterion | Status | Evidence (suite classes in `test_skills04_fix.py`) |
| --- | --- | --- |
| FIX-1 (AC3/AC4/AC6/AC7) | PASS | `PublishedMetadataTests`, `LiveClientTests`, tunnel client, upgrade check |
| FIX-2 (AC4/AC5/AC7/AC9) | PASS | `UnsafeStateTests`, `CustomLayoutTests`, `LiveClientTests` |
| FIX-3 (AC4/AC5/AC6/AC7) | PASS | `SnapshotIntegrityTests`, `LiveClientTests`, tunnel client |
| FIX-4 (AC5/AC8/AC9) | PASS | Full Skills chain on WSL and PRACE, admin scenario, cross-host check |
| FIX-5 | PASS | Full RAG chain on WSL and PRACE; empty source/lockfile diff |
| FIX-6 | PASS | This report, evidence directory, `PROGRESS.md` |

- **Remaining work and limitations:** no blockers. Coordination is cooperative: checks detect uncoordinated edits, but are not a sandbox against another process changing files at the same moment. Lowering the package limits below the size of a published snapshot makes it unverifiable, so it is reported as corrupt.
- **Handover:** ready for project-lead review and hands-on acceptance ([Skills Administrator Guide §8](../docs/SKILLS-ADMIN-GUIDE.md#8-hands-on-acceptance-checklist-project-lead)). No Software Tools or deployment work was started.
- **Project-lead acceptance:** Pending.

### Follow-up: symlinked generated state (second project-lead review)

- **Status:** Complete (agent-verified); project-lead acceptance pending.
- **Last updated:** 25 December 2026.
- **Root cause:** the F2 policy checked paths that had already been resolved. `load_config` called `resolve()` on every configured location, so a link inside the bundle was replaced by its target before any check saw it, and only targets outside the bundle were refused. At runtime the policy covered the published directory and the parent directories used by mutations, but not the registry and catalogue files themselves, and no registry read used it.
- **Changes:**
  - `config.py`: the published directory, registry and catalogue are resolved component by component; a symlink inside the bundle is a configuration error (exit 2) naming the link. The existing component check moved here (`state_path_problem`), now also covers the bundle root and requires a regular file for the registry and catalogue.
  - `snapshot.py`: `read_registry` is the only registry read path of the library (retrieval, `status`, maintenance, service start); `require_safe_layout` includes both files. `status` of an already configured library reports a redirected registry or catalogue as an integrity failure.
  - `locking.py`: the lock file is not opened through a bundle root replaced by a symlink.
  - `catalogue.py`, `cli.py`: "unexpected entries" wording only. No change to CLI commands, exit-code meanings, MCP tools, registry format, RAG, `pyproject.toml` or `uv.lock`.
- **Behaviour to know:** with a redirected location, a fresh `status` stops with exit 2 and the link's name instead of a full report. In a running service a redirected registry makes all four tools return an error, a redirected `published/` hides the skills, and a redirected catalogue affects maintenance only. Moving the real file or directory back restores service without a restart.
- **Still accepted:** nested, absolute and `..` spellings; a symlink to the bundle or above it; a symlinked `config.yaml`; an editable source directory linking to another directory inside the bundle (HAAI only reads it, and overlap with generated state is still refused on the resolved path).
- **Tests:** new `test_symlinked_state.py` (15 tests: every location and ancestor, targets inside and outside the bundle, before loading and after, real CLI, real MCP service, non-regular files, custom layouts, sentinels compared by complete tree state) and `reproduce_followup.py`. One existing test changed: `test_symlinked_state_ancestor_is_refused` expected an empty list although the registry was itself behind the link; it now expects the refusal.
- **Fail-before / pass-after:** `reproduce_followup.py` 3/3 cases reproduced on `e9e2263`, 0/3 after. Suite on the unpatched code: 57 failures and 7 errors including subtests; 15/15 after. The three legitimate-layout tests pass on both.
- **Verification:** tested commit `c712362a9af2c9c0fd07bd7054f594ffa40d4565` (pushed, GitHub SHA verified, `git archive` sync, manifest OK, stamp identical).

| Check | Result |
| --- | --- |
| Local, isolated clone with its own locked environment | Skills 50 + 7 + 19 + 47 + 59 = 182/182; RAG 111 + 91 + 21 + 37 + 38 = 298/298; smoke and `uv pip check` passed |
| PRACE job array 3351 (CPU, 6 tasks, all `COMPLETED 0:0`; Skills bundles on the NFSv4 home) | Skills 182/182; RAG 298/298; smoke and dependency check passed |
| PRACE admin scenario (two bundles, two services) | 43/43 |
| PRACE cross-host: login pod publishes, compute node reads | 400 reads over 16/16 revisions; 0 mixed, 0 refused |
| Running service on PRACE, workstation SDK client through SSH forwarding | Registry, `published/` and catalogue each redirected and restored: behaviour as above, 12/12 CLI commands refused, every file unchanged |
| RAG source and `uv.lock` | Identical to the accepted baseline `cf315b9` |

  Evidence: `followup-*` files in [testing/skills04_fix/evidence/](../testing/skills04_fix/evidence/). The suites ran as independent parallel tasks (`prace-suites.sh`) instead of one sequential chain; coverage is the same.
- **After the tested commit:** documentation, evidence and `remote_view.py` only. That demonstration client crashed on a refused `list_skills`, so the live check was run again with the corrected client; the committed transcript is the second run.
- **Remaining limitations:** checks and use are separate steps and coordination is cooperative, so this is not a sandbox against a process swapping paths at the same moment. Hard links and bind mounts are not detected (writes replace the file and never modify a hard-linked target). Agent-harness/LLM demonstration and GPU were not run (not required).
- **Cleanup:** task-owned services, tunnel, jobs and `~/haai-skills-test` removed.
- **Handover:** ready for project-lead review; no Software Tools or deployment work was started. **Project-lead acceptance:** Pending.
