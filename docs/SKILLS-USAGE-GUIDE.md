# HAAI Skills Library — Usage Guide (PoC 1)

This guide explains how to set up, maintain and consume one HAAI Skills Library: the reusable, filesystem-based repository of **procedural knowledge** (skill packages) that agents discover, select and retrieve through a read-only MCP service. Architecture and boundaries: [SKILLS-DESIGN.md](../planning/design/SKILLS-DESIGN.md). Implementation reference: [implementation/README.md](../implementation/README.md).

| Component | Provides | Example |
| --- | --- | --- |
| RAG | Authoritative documentation and facts | Site policy, supported software versions |
| **Skills** | **Procedural knowledge and decision guidance** | **How to investigate a failed job** |
| Software Tools (separate workstream) | Executable, bounded capabilities | Query job status or logs |
| Consuming harness | Decides what to consult and orchestrates | Selects a skill, retrieves evidence, answers |

A skill is guidance, not execution authorization. The library never executes package content, never calls RAG or tools, and never orchestrates workflows.

## 1. Shared setup

The Skills Library ships in the same uv project and locked environment as the RAG backend (`haai-skills` and `haai-rag` console scripts), but it runs independently: no RAG data, service, vector store or LLM is needed.

```bash
bash implementation/setup-env.sh                 # uv + managed CPython 3.12, uv sync --locked (no privileges)
implementation/.venv/bin/haai-skills --version   # Skills Library entry point
implementation/.venv/bin/haai-rag --version      # RAG entry point (unchanged)
bash testing/skills04_fix/run_tests.sh           # complete Skills chain + environment smoke
```

## 2. Administrator workflow

### 2.1 Library bundle

One directory per library instance, anywhere outside the source tree, owned by the administrator:

```text
my-cluster-skills/
  config.yaml          # optional; every setting has an infrastructure default
  skills/              # editable canonical skill packages (an empty directory is a valid library)
    job-debugging/
      SKILL.md        # required: YAML frontmatter (name, description) + Markdown instructions
      references/     # optional supporting material
      scripts/        # optional helper source (served as text, never executed)
      assets/         # optional templates/resources
      tests/          # optional maintainer tests (never served)
  published/          # generated active snapshots (never edit, never commit)
  registry.json       # generated publication state (never edit, never commit)
  CATALOG.md          # generated admin catalogue (never edit, never commit)
  .haai-skills.lock   # coordination file created on first use (never delete)
```

Administrators add, edit and remove packages directly in `skills/`; there is no init/add/edit/delete command.

### 2.2 Configuration (`config.yaml`)

| Key | Default | Meaning |
| --- | --- | --- |
| `name` | bundle directory name | instance name (also part of the MCP server identity) |
| `library.source` | `skills` | editable packages directory (inside the bundle) |
| `library.published` | `published` | generated snapshot storage |
| `library.registry` | `registry.json` | generated publication registry |
| `library.catalogue` | `CATALOG.md` | generated administrative catalogue |
| `server.host` | `127.0.0.1` | MCP service bind address (loopback by default) |
| `server.port` | `8011` | MCP service port (distinct from the RAG default 8000) |
| `server.endpoint` | `/mcp` | MCP Streamable HTTP endpoint path |
| `limits.max_package_bytes` | `67108864` | maximum total size of one package |
| `limits.max_package_files` | `5000` | maximum number of files in one package |
| `limits.max_file_bytes` | `1048576` | maximum size of any file (validation and retrieval) |
| `limits.max_search_results` | `10` | maximum skills returned by a search |
| `limits.max_query_chars` | `200` | maximum search query length |
| `limits.lock_wait_seconds` | `10` | bounded wait of a mutating command for the instance lock |
| `limits.read_wait_seconds` | `5` | bounded wait of a read for the shared lock |

Unknown keys, wrong types, paths outside the bundle and overlapping library paths are rejected with explicit errors; relative paths resolve against the bundle directory.

### 2.3 Skill package format

Agent Skills format: one directory per skill named like its frontmatter `name` (1–64 characters, lowercase letters, digits and single hyphens, no leading/trailing hyphen); `SKILL.md` with YAML frontmatter `name` and `description` (1–1024 characters; describe what the skill does **and when to use it**) followed by Markdown instructions. Optional fields: `license`, `compatibility`, `metadata` (string map), `allowed-tools`, and the HAAI extensions `category` and `scope`. References to packaged files must be relative paths inside the package. Validation rejects symlinks, hidden entries, special files and oversized packages; unknown frontmatter keys and references into `tests/` produce warnings.

### 2.4 Commands

```bash
B=/path/to/my-cluster-skills
implementation/.venv/bin/haai-skills validate  --bundle "$B" [name]   # read-only checks; exit 0 valid / 1 invalid
implementation/.venv/bin/haai-skills refresh  --bundle "$B"           # reconcile registry + catalogue; never publishes
implementation/.venv/bin/haai-skills publish   --bundle "$B" NAME      # validate, stage, activate a new snapshot
implementation/.venv/bin/haai-skills unpublish --bundle "$B" NAME      # withdraw NAME (source retained)
implementation/.venv/bin/haai-skills status    --bundle "$B" [--json]  # health, integrity, lock, service observation
implementation/.venv/bin/haai-skills serve     --bundle "$B" [--port]  # read-only MCP service, foreground
```

Exit codes: 0 success; 1 operational failure (invalid packages, failed/conflicting maintenance, integrity failures, filesystem errors); 2 invalid configuration or usage.

| Task | Procedure |
| --- | --- |
| Add a skill | Copy the package into `skills/` → `validate` → `refresh` (registry/catalogue) → review `CATALOG.md` → `publish NAME`. |
| Edit a skill | Edit the source; `status` shows *source modified* (the published snapshot is unchanged) → `publish NAME` activates a new revision. For planned downtime `unpublish` first. |
| Withdraw a skill | `unpublish NAME` (access removed immediately, source retained). |
| Remove a skill | `unpublish NAME`, delete the source directory, `refresh` drops the withdrawn entry. |
| Inspect | `status` (counts, dirty/invalid/missing source, integrity, lock, service) and `CATALOG.md` (links, descriptions, publication/validation state, diagnostics). |

Failure safety: an invalid source or staged copy never activates; the previous valid state is preserved. A catalogue failure after activation is reported and repaired by `refresh`. Leftovers of an interrupted publication are reported by `status` and retired by `refresh` when they are provably HAAI's own (strictly named staging directories, or snapshot directories whose content matches the checksum they are named after); everything else in `published/` is only reported.

Discovery always describes the approved snapshot: `list_skills`/`search_skills` read name, description, category and scope from the verified active snapshot, so a source edit followed by `refresh` changes `CATALOG.md` (which shows the current source plus *source modified*) but not what agents see until you `publish`.

### 2.5 Maintenance boundaries and recovery

- **Dirty source** (*source modified*): the published snapshot stays active until you `publish` or `unpublish`; editing never changes what consumers see.
- **Missing or invalid source of a published skill**: the active snapshot is retained and served; `status`/`CATALOG.md` report it. Restore the source or `unpublish`.
- **Missing or corrupt active snapshot**: integrity failure of that skill; other skills stay available. Every read recomputes the package checksum, so any changed, added or deleted file in `published/` (even one that was not requested) makes `status` report *corrupt snapshot*, hides the skill from discovery and refuses both retrieval tools. Nothing falls back to the source, and `refresh` never repairs it. Recover explicitly: review the source, then `publish NAME` (unchanged source restores the same revision, edited source activates a new one), or `unpublish NAME` to withdraw it. If the recovery fails, the skill simply stays unavailable.
- **Unsafe state** (*unsafe published entry*): the registry entry does not name the skill's own canonical snapshot (`<published>/<name>/<revision>`, revision = checksum), or part of that path is a symlink or not a directory. Retrieval, `publish`, `unpublish` and `refresh` all refuse and change nothing. Inspect it manually: remove the symlink, or restore `registry.json` from your backup. Without a backup, stop the service, move `registry.json` aside (every skill is then unpublished) and `publish` each reviewed skill again. The same state results from changing `library.published` while skills are published; unpublish first or change it back.
- **Redirected generated state**: `registry.json`, `CATALOG.md` (or their configured names), `published/` and every directory above them inside the bundle must be real files and directories, not symlinks — wherever the link points. With such a link every command, including `status`, stops with exit code 2 and names it; a running service answers with an error (a redirected `published/` hides the skills; a redirected catalogue affects maintenance only). Nothing is written to the link or its target. Remove the link and move the real file or directory back, or set `library.*` to the real location inside the bundle; no service restart is needed after moving it back. Still allowed: a symlink to the bundle itself or above it (`--bundle` is resolved once at start), a symlinked `config.yaml`, and an editable source directory that links to another directory inside the bundle.
- **Unreadable or lost registry**: an unreadable registry stops the whole library until you restore it. With an absent registry nothing is published and the first `refresh` keeps all existing snapshots, reported as unexpected, so a backup can still be restored; once a new registry exists, a later `refresh` retires verified, unreferenced snapshots.
- **Unexpected entries in `published/`**: never deleted automatically, including other snapshots of a skill whose active snapshot is missing or corrupt. `publish` refuses a target location that is occupied by unverified content. Inspect and remove them manually.
- **Lowered package limits**: a published snapshot larger than `limits.max_package_bytes`/`max_package_files` can no longer be verified and is reported as corrupt; restore the limit or republish a smaller package. Lowering `limits.max_file_bytes` only affects retrieval of the larger files.
- **Registries written before SKILLS-04-FIX**: no migration step and no format change. Draft metadata recorded for a published skill is never served, and the next `refresh` replaces it with the approved snapshot's metadata; publication state and revisions are preserved.
- **Coordination**: mutating commands serialize on the instance lock (bounded wait, then an error); the service only takes the shared lock per call. The kernel releases the lock when a process exits or is killed, so there is no stale-lock recovery. Never delete `.haai-skills.lock`. Verified with real processes on local ext4 and on the PRACE NFSv4.2 home, including login-pod ↔ compute-node contention.
- **Service lifecycle**: `serve` is a foreground process; stop it with Ctrl-C (or SIGTERM). It holds no lock, so maintenance works while it runs; configuration changes to host/port/endpoint apply on the next start.

## 3. Serving and remote access

```bash
implementation/.venv/bin/haai-skills serve --bundle "$B"            # http://127.0.0.1:8011/mcp
implementation/.venv/bin/haai-skills status --bundle "$B"           # bounded probe: verified live / not reachable / another responder
```

Researchers reach the loopback service through approved SSH forwarding only:

```bash
ssh -N -L 8011:127.0.0.1:8011 user@cluster-login &     # workstation → cluster loopback
```

Security boundary (PoC): no authentication; bind loopback only (a non-loopback bind prints a warning and must be restricted by other means). Read-only is not confidentiality — retrieved skills may be copied by clients or sent to their model provider; publish only content authorized for all intended consumers. Filesystem permissions remain the actual protection of source, snapshots and registry.

## 4. Agent/client usage

### 4.1 Registering the service (instructions)

The endpoint is a standard MCP Streamable HTTP URL. Adapted from the patterns verified for the RAG service ([RESEARCHER-GUIDE.md](RESEARCHER-GUIDE.md)); for the Skills Library the automated protocol evidence is the official SDK smoke client (`testing/skills_common/mcp_smoke_client.py`), not a harness run.

```json
// OpenCode (~/.config/opencode/opencode.json or .opencode.json)
{ "mcp": { "haai-skills": { "type": "remote", "url": "http://127.0.0.1:8011/mcp", "enabled": true } } }
```

```bash
codex mcp add haai-skills --url http://127.0.0.1:8011/mcp                       # Codex CLI
claude mcp add --transport http haai-skills --scope user http://127.0.0.1:8011/mcp   # Claude Code
```

### 4.2 Discovery → activation → targeted file access

1. `list_skills()` or `search_skills("failed job")` → concise metadata (name, description, revision, optional category/scope); an empty match list means nothing published fits.
2. `get_skill(name)` → the active `SKILL.md` instructions and the publication `revision`.
3. `get_skill_file(name, "references/checklist.md", expected_revision=revision)` → individual supporting files on demand; script source is returned as text and never executed.
4. A stale `expected_revision` is rejected instead of silently mixing revisions — list again and re-select.

The service exposes exactly these four tools. There is no browse, write, administrative or execution capability; `tests/`, hidden entries, binary files and paths outside the active snapshot are refused. An ordinary MCP connection does not install a skill natively into a client: the harness decides when to consult the library and how to apply the guidance.

## 5. Troubleshooting

| Symptom | Cause and action |
| --- | --- |
| `validate` reports `E_NAME_MISMATCH` / `E_NAME_INVALID` | Directory name and frontmatter `name` must be identical and follow the naming rules. |
| `E_REFERENCE_MISSING` / `E_REFERENCE_UNSAFE` | Fix relative links in Markdown; absolute paths, `..` and hidden targets are rejected. |
| `publish` exits 1 with "source package is invalid" | Run `validate NAME`, fix the findings, publish again (nothing was activated). |
| `status` shows *source modified* | Edit detected after publication; `publish` to activate a new revision. |
| `status` shows *SOURCE MISSING* or *missing snapshot* | Published skill without source/snapshot: restore, republish or unpublish; no automatic fallback. |
| `status` shows *corrupt snapshot* / a client gets "failed integrity verification" | Files under `published/` were changed after approval; review the source and `publish` (or `unpublish`) the skill (§2.5). |
| `status` shows *unsafe state* / a client gets "not a valid published location" | Registry entry or published path was altered or redirected; all maintenance of it is refused until you inspect it (§2.5). |
| `cannot acquire the ... lock within Ns` | Another maintenance operation or reader holds the instance; wait and retry (bounded by `limits.*_wait_seconds`). |
| `serve`: "could not bind" | Port in use; choose another `server.port` / `--port`. |
| `serve` exits 1 before the banner (registry error) | Registry unreadable: restore it from backup; nothing is repaired automatically. |
| `status` service line says *not reachable* while you expect the service | The service is not running on the configured loopback port, or it runs on another port (`serve --port` overrides are not observable by the probe). |
| `not validated for current content` in `CATALOG.md` | The source changed after the last `refresh`/`publish`; run `refresh`. |

## 6. Hands-on acceptance checklist (project lead)

1. Setup: `bash implementation/setup-env.sh`; both `haai-skills --version` and `haai-rag --version` work; `bash testing/skills04/run_tests.sh` is green.
2. Add a synthetic package to `skills/`, run `validate`, `refresh`, inspect `CATALOG.md`, `publish`.
3. Start `serve`, run `status` (verified live), connect a client through SSH forwarding, list/search, retrieve `SKILL.md` and one supporting file with a revision check.
4. While the service runs: edit the source (`status` → modified), `publish`, confirm the new revision without restart; `unpublish` and confirm the skill disappears; attempt an unsafe path and an administrative tool name (both refused).
5. Create a second bundle with different content and port; confirm separate registries/catalogues and no cross-instance content.
6. Stop the service with Ctrl-C; confirm `status` reports *not reachable* and no process remains.

## 7. Scope and limitations

PoC 1 covers filesystem packages, validation, catalogue/registry, per-skill publication, the maintenance CLI and the read-only MCP service. Two bundles on one host demonstrate configuration isolation ("simulated independent-instance portability"), not deployment on multiple physical clusters. No authentication, persistent hosting, harness integration, semantic search, dashboard, skill authoring at scale or production deployment is included; these are separate decisions.
