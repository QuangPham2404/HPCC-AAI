# HAAI Skills Library — Administrator Guide (PoC 1)

This handbook explains how to set up, operate, maintain and recover one HAAI Skills Library. Each cluster has its own **bundle** (editable skill packages, configuration and generated publication state). The CLI is the administrator interface; the MCP server only exposes approved skills to researchers.

## 1. CLI command reference

The examples below assume that the HAAI environment is active and `BUNDLE` points to your instance directory (Section 2).

| Command | Example | Purpose |
| --- | --- | --- |
| `validate` | `haai-skills validate --bundle "$BUNDLE"` | Check all source packages, or append a skill name to check one. Read-only; never executes scripts. |
| `refresh` | `haai-skills refresh --bundle "$BUNDLE"` | Reconcile the registry and catalogue with source packages. Does not publish or withdraw skills. |
| `publish` | `haai-skills publish --bundle "$BUNDLE" job-debugging` | Validate and activate an independent snapshot of a skill. |
| `unpublish` | `haai-skills unpublish --bundle "$BUNDLE" job-debugging` | Withdraw a skill from researcher access; retain its editable source. |
| `status` | `haai-skills status --bundle "$BUNDLE"` | Inspect publication, integrity, source changes, lock and service state. |
| `serve` | `haai-skills serve --bundle "$BUNDLE"` | Start the read-only MCP server. |

Use `haai-skills --help` or `haai-skills <command> --help` for options. Exit codes: 0 success; 1 operational failure (including validation or integrity errors); 2 invalid configuration or usage. Use `--json` with `validate` or `status` for structured output.

## 2. First-time setup

### 2.1 Prepare the environment

On the approved cluster host, use the authorized HAAI checkout/install location and version. Replace the example paths with your own.

```bash
# On the host where HAAI will run
export HAAI_REPO="$HOME/HPCC-AAI"
export BUNDLE="$HOME/haai-bundles/prace-skills"

# First setup, or after synchronizing an updated checkout
cd "$HAAI_REPO"
bash implementation/setup-env.sh

# Activate the installed Python environment
source "$HAAI_REPO/implementation/.venv/bin/activate"
haai-skills --version
haai-rag --version
```

Skills and RAG use the same locked Python environment (uv and managed Python 3.12). No separate Skills venv, RAG database, running RAG service, embedding model or LLM is needed to operate the Skills Library. The setup script does not require sudo; it requires access to package/download sources.

For every new terminal or SSH session, set the same variables and activate the environment again. You do not need to rerun setup for an existing, up-to-date working environment. Follow cluster service and job policies; do not disrupt an active installation when updating its environment.

### 2.2 Create the bundle and add skills

```bash
mkdir -p "$BUNDLE/skills"

# Copy an approved skill package into the source directory
cp -r /path/to/job-debugging "$BUNDLE/skills/"
```

There is no initialization or add/delete command. Administrators manage the source directories directly. Keep only packages intended for this cluster; publication is a separate approval step.

Each skill is a directory containing a required `SKILL.md` and optional supporting files:

```text
job-debugging/
├── SKILL.md       # Instructions and YAML metadata
├── references/    # Supporting guidance
├── scripts/       # Helper source (served as text, never executed)
├── assets/        # Templates/resources
└── tests/         # Maintainer tests — never served
```

For a minimal synthetic test skill, create `$BUNDLE/skills/job-debugging/SKILL.md` with:

```markdown
---
name: job-debugging
description: Diagnose failed or pending Slurm jobs. Use when a user asks why a job failed or is waiting.
---

# Job debugging

1. Identify the job ID and relevant error messages.
2. Check the job state with squeue or sacct.
3. Review the job output and error logs.
4. Report findings and consult the site administrator when needed.
```

The directory name and frontmatter `name` must match (1–64 characters; lowercase letters, digits and single hyphens, no leading/trailing hyphen). The `description` (1–1024 characters) should explain what the skill does **and when to use it**, so agents can select relevant skills without loading their entire contents. Optional fields include `license`, `compatibility`, `metadata` (string map), `allowed-tools`, `category` and `scope`. Links to packaged resources must be package-relative. Validation rejects symlinks inside packages, hidden entries, special files, unsafe/missing references and packages exceeding their limits; unknown metadata keys and references to maintainer tests produce warnings. Validation checks structure and safety, not the correctness of HPC guidance; review content before publication.

### 2.3 Validate, generate the catalogue and publish

Run sequentially. Stop and investigate a failed command.

```bash
haai-skills validate --bundle "$BUNDLE"
haai-skills refresh --bundle "$BUNDLE"
cat "$BUNDLE/CATALOG.md"

# After reviewing the source and catalogue
haai-skills publish --bundle "$BUNDLE" job-debugging
haai-skills status --bundle "$BUNDLE"
```

Confirm that the skill is published, the expected revision is present, integrity is OK and no unexpected state is reported. Refresh does not make a skill discoverable; publication must be explicit for each skill.

The default layout after publication is:

```text
prace-skills/
├── config.yaml        # Optional; administrator-owned settings
├── skills/            # Administrator-owned editable packages
├── published/         # Generated snapshots; never edit
│   └── job-debugging/
│       └── <revision>/
├── registry.json      # Generated publication state; never edit
├── CATALOG.md         # Generated admin catalogue; never edit
└── .haai-skills.lock   # Coordination file; never delete
```

An active snapshot is a copy of the approved package. Its revision is the deterministic SHA-256 package checksum. The registry selects the active revision; the MCP server reads that verified snapshot, not the editable directory.

### 2.4 Start the MCP server

In one host terminal, with the same environment and bundle:

```bash
haai-skills serve --bundle "$BUNDLE"
```

The default endpoint is `http://127.0.0.1:8011/mcp` (RAG defaults to port 8000). Keep the terminal open and follow the approved cluster hosting policy.

In a second host terminal, set the variables and activate the environment as in Section 2.1:

```bash
haai-skills status --bundle "$BUNDLE"
```

Confirm the service is verified live. The status probe uses the configured endpoint; a CLI port override may make it report not reachable despite a running service. Give researchers the approved SSH destination, remote port and endpoint path; see the [Skills Researcher Guide](SKILLS-RESEARCHER-GUIDE.md).

Stop the server with **Ctrl+C in its own terminal**, or SIGTERM to the verified process under an approved background arrangement. Unlike RAG, Skills takes a shared lock per read rather than holding a serving lock for its lifetime. Routine publication and withdrawal do not require a restart.

## 3. Routine maintenance — add, edit or withdraw skills

### 3.1 Add a skill

```bash
cp -r /path/to/module-management "$BUNDLE/skills/"
haai-skills validate --bundle "$BUNDLE" module-management
haai-skills refresh --bundle "$BUNDLE"
cat "$BUNDLE/CATALOG.md"
haai-skills publish --bundle "$BUNDLE" module-management
haai-skills status --bundle "$BUNDLE"
```

Review the package and catalogue before publishing. No user-facing change occurs until publish succeeds.

### 3.2 Edit and republish a skill

Edit the source, not the snapshot:

```bash
nano "$BUNDLE/skills/job-debugging/SKILL.md"
haai-skills validate --bundle "$BUNDLE" job-debugging
haai-skills refresh --bundle "$BUNDLE"
haai-skills status --bundle "$BUNDLE"
```

The catalogue describes the current source; the status reports *source modified*. Researchers still see the previous approved instructions and metadata. After reviewing the changes:

```bash
haai-skills publish --bundle "$BUNDLE" job-debugging
haai-skills status --bundle "$BUNDLE"
```

The new revision becomes active for subsequent MCP calls without restarting the server. The previous revision is retired after activation. If source validation or the staged copy fails, it never activates and the previous valid publication stays available.

If the old skill must not remain accessible during editing, withdraw it first (Section 3.3), then publish the reviewed replacement.

### 3.3 Withdraw or remove a skill

```bash
haai-skills unpublish --bundle "$BUNDLE" job-debugging
haai-skills status --bundle "$BUNDLE"
```

Withdrawal immediately removes the skill from subsequent discovery and retrieval, but keeps its editable source. Clients may retain material already retrieved. Publish again to restore access.

For permanent removal, withdraw first, then remove the reviewed source directory (confirm the path), and run:

```bash
haai-skills refresh --bundle "$BUNDLE"
haai-skills status --bundle "$BUNDLE"
```

Refresh drops the removed unpublished entry from the registry and catalogue. Deleting a source directory without first withdrawing does not remove the active snapshot.

## 4. Configuration management

All settings live in one optional file, `$BUNDLE/config.yaml`. Unspecified settings use the defaults. Edit the file directly on the host.

```yaml
name: prace-skills

library:
  source: skills
  published: published
  registry: registry.json
  catalogue: CATALOG.md

server:
  host: 127.0.0.1
  port: 8011
  endpoint: /mcp

limits:
  max_package_bytes: 67108864
  max_package_files: 5000
  max_file_bytes: 1048576
  max_search_results: 10
  max_query_chars: 200
  lock_wait_seconds: 10
  read_wait_seconds: 5
```

| Setting | Meaning / applying a change |
| --- | --- |
| `name` | Instance name (defaults to bundle directory name); restart service after a change. |
| `library.*` | Source and generated state locations inside the bundle. Choose before publication; changing paths is not an automatic migration. Withdraw active skills before changing the published location or restore the original setting. |
| `server.host`, `port`, `endpoint` | MCP address. Keep loopback for this PoC; restart service and update client connection details after changes. |
| `limits.max_package_bytes`, `max_package_files` | Total package limits. Lowering them below an active snapshot's size/file count makes it unverifiable. Restore the limits or republish a smaller package. |
| `limits.max_file_bytes` | Per-file validation/retrieval limit; lowering it affects retrieval of larger files without invalidating approved snapshots. |
| `limits.max_search_results`, `max_query_chars` | Bound search output and query length. |
| `limits.lock_wait_seconds`, `read_wait_seconds` | Maximum waits for exclusive maintenance and shared read locks. |

Relative paths resolve against the bundle. Paths outside it, overlap, invalid types and unknown keys are rejected. Generated locations and their ancestors inside the bundle must not be symlinks. Stop the service before changing configuration, validate the resulting bundle, and restart to apply new service settings. Prefer persistent port settings in the config to CLI overrides.

## 5. Catalogue and status quick reference

| Interface | What to look for |
| --- | --- |
| `CATALOG.md` | Skill names, concise source descriptions, links, validation diagnostics, publication state and dirty/missing source. |
| `status` | Counts, active revisions, dirty or invalid source, missing source, snapshot integrity and unexpected generated entries. |
| `status` | Instance lock availability and verified service probe. |
| `status --json` | Structured details for administration and future automation. |

Use `refresh` after source changes to update the catalogue; it is a generated admin view, not the source of truth for user-facing discovery. Researchers see metadata from verified active snapshots only. A healthy source does not prove publication integrity; check status. The Skills PoC has no separate dashboard.

## 6. Troubleshooting and recovery

### 6.1 Common problems

| Problem | What to do |
| --- | --- |
| `E_NAME_MISMATCH` / `E_NAME_INVALID` | Correct directory/frontmatter names (Section 2.2). |
| `E_REFERENCE_MISSING` / `E_REFERENCE_UNSAFE` | Fix missing or unsafe package-relative Markdown references. |
| Invalid package / validation failure | Correct findings and revalidate before publishing. |
| Source modified, missing or invalid | Active snapshot stays available; restore/fix the source, publish a reviewed version or withdraw. |
| Not validated for current content in catalogue | Run refresh. |
| Missing or corrupt snapshot | Follow Section 6.2. |
| Unsafe publication or redirected generated path | Follow Section 6.3. |
| Cannot acquire lock within timeout | Wait for the other operation/reader and retry; do not delete the lock file. |
| Serve cannot bind / status reports not reachable | Check port, actual endpoint, server output and SSH destination. Prefer a distinct configured port for each service. |
| Catalogue write failed after publication | Check status; the activation may already have succeeded. Refresh after resolving the cause. |

### 6.2 Recover missing or corrupt snapshots

Every read verifies the full package checksum. Changes, additions or deletions in the snapshot cause discovery to hide that skill and retrieval to refuse it, even if the requested file was unchanged. Other verified skills can remain available. There is no source fallback or automatic repair by refresh.

Review and validate the editable source, then explicitly publish it again:

```bash
haai-skills validate --bundle "$BUNDLE" job-debugging
haai-skills publish --bundle "$BUNDLE" job-debugging
haai-skills status --bundle "$BUNDLE"
```

Unchanged source restores the same revision; edited source creates a different revision. Alternatively, withdraw the skill with `unpublish`. If repair fails, do not assume the skill is available.

### 6.3 Unsafe state, redirected paths or registry loss

- An active pointer must identify exactly its own canonical revision directory, with matching revision/checksum and no symlink components. Unsafe entries are refused by retrieval and affected mutations; refresh refuses unsafe registry state. Inspect the path and registry rather than forcing publication or deletion.
- The registry, catalogue, published directory and all generated-path ancestors inside the bundle must be real files/directories. A redirected location makes fresh CLI commands (including status) exit 2. A running service refuses redirected registry reads, hides skills whose published directory is redirected, and refuses maintenance if the catalogue is redirected. Restore the actual location; service restart is not required when the original location is restored. A symlink to the bundle itself or above it, a symlinked config, and a source-directory link inside the bundle are allowed under the existing layout checks.
- If the registry is unreadable, restore a verified backup. If no backup exists and the registry is lost or unsafe, stop the service, preserve the old registry (if present) and snapshots for inspection, move the unusable registry aside, then publish each reviewed source again. With no registry, no skills are published; the first refresh preserves existing snapshots as unexpected, allowing backup restoration. Later refresh can retire verified unreferenced snapshots once a registry exists. Back up before recovery.
- Refresh retires only recognized staging directories and verified unreferenced snapshots where the state is unambiguous. Unexpected content is reported, not automatically removed; inspect it manually. Publish refuses an occupied unverified target. Do not remove unknown directories simply to clear a warning.
- Pre-SKILLS-04-FIX registries need no migration: discovery uses verified snapshot metadata; refresh reconciles older recorded draft metadata from the approved revision.

### 6.4 Locks and coordination

Mutations take a bounded exclusive lock; retrieval takes a shared lock per call. Kernel locks release when the owning process exits or is killed, so no stale-lock deletion or manual release command is needed. Never delete `.haai-skills.lock`; a persistent lock file is normal. Coordination was verified on local storage and PRACE NFSv4.2 across login and compute hosts. It is cooperative, not a sandbox against a process concurrently changing paths; hard links and bind mounts are not detected.

## 7. Essential operational rules

- Keep one separate administrator-owned Skills bundle per cluster; use distinct ports for multiple instances.
- Edit source packages and configuration only, never generated snapshots, registry or catalogue. Back up source, config and publication state securely.
- Validate and review before publishing. Withdraw first when guidance must be unavailable during editing.
- The service is read-only: scripts are served as text, not executed, and the library never orchestrates a workflow. A skill is guidance, not authorization.
- Keep the endpoint on approved access paths. PoC 1 has no authentication; loopback and SSH forwarding are not a substitute for authorization of local host users. Filesystem permissions are the actual protection against user edits. Publish only content authorized for consumers and their model providers.
- No persistent hosting, production deployment, semantic search, dashboard or harness integration is implied by this PoC.

## 8. Hands-on acceptance checklist (project lead)

1. Prepare the environment; verify both entry points. For the complete Skills regression chain and environment smoke, run `bash testing/skills04_fix/run_tests.sh` from the checkout in an approved test environment (follow cluster job policy).
2. Add a synthetic package; validate, refresh, inspect the catalogue and publish.
3. Serve and verify status; use the [Skills Researcher Guide](SKILLS-RESEARCHER-GUIDE.md) to connect through SSH and list/search, retrieve instructions and one supporting file with a revision check.
4. With the service running, edit the source; confirm the old revision remains visible after refresh. Publish, confirm the new revision without restart, withdraw and confirm disappearance. Request an unsafe file path and a nonexistent administrative MCP tool; both must be refused.
5. Test a second bundle with different content and port; confirm isolated state and services. Two bundles on one host demonstrate configuration isolation, not multi-cluster deployment.
6. Stop serving with Ctrl+C, confirm status reports not reachable and no task-owned process remains.

For architecture and implementation details, see [Skills design](../planning/design/SKILLS-DESIGN.md), [Implementation README](../implementation/README.md) and [Skills Researcher Guide](SKILLS-RESEARCHER-GUIDE.md).
