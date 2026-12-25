# HAAI RAG — Administrator Guide (PoC 1)

This handbook explains how to set up, operate, maintain and recover one HAAI knowledge base. Each cluster has its own **bundle** (documents, settings and generated database). The CLI performs administrative actions; the dashboard only displays information.

## 1. CLI command reference

The examples below assume that the HAAI environment is active and `BUNDLE` points to your instance directory (see Section 2).

| Command | Example | Purpose |
| --- | --- | --- |
| `build` | `haai-rag build --bundle "$BUNDLE"` | Create the initial database and indexing manifest. Refuses to overwrite existing state. |
| `sync` | `haai-rag sync --bundle "$BUNDLE"` | Index new or changed documents, remove deleted documents from the index and skip unchanged files. |
| `rebuild` | `haai-rag rebuild --bundle "$BUNDLE"` | Recreate the full index when required for recovery or incompatible indexing changes. |
| `serve` | `haai-rag serve --bundle "$BUNDLE"` | Start the researcher-facing MCP server. |
| `dashboard` | `haai-rag dashboard --bundle "$BUNDLE"` | Start the independent, read-only admin dashboard. |
| `status` | `haai-rag status --bundle "$BUNDLE"` | Check database consistency, pending changes, configuration and lock state. Use when the bundle is idle. |
| `search` | `haai-rag search --bundle "$BUNDLE" "GPU allocation"` | Test retrieval directly against the indexed documents. Use when idle. |
| `check-lock` | `haai-rag check-lock --bundle "$BUNDLE"` | Check whether the bundle is in use or has a leftover lock. |
| `release-lock` | `haai-rag release-lock --bundle "$BUNDLE"` | Recover a leftover lock after verifying the bundle is idle (Section 6). |
| `adopt` | `haai-rag adopt --bundle "$BUNDLE"` | Take ownership of an eligible older database after verification; not needed for new bundles. |

Use `haai-rag --help` or `haai-rag <command> --help` for command options.

## 2. First-time setup

### 2.1 Prepare the environment

On the approved cluster host, use the authorized HAAI checkout/install location and version. The example below assumes a source checkout; replace the paths with your own installation and instance locations. Follow local cluster policy for running services and indexing jobs.

```bash
# On the host where HAAI will run
export HAAI_REPO="$HOME/HPCC-AAI"
export BUNDLE="$HOME/haai-bundles/prace"

# From the HAAI checkout (first setup on this host)
cd "$HAAI_REPO"
bash implementation/setup-env.sh

# Activate the installed Python environment
source "$HAAI_REPO/implementation/.venv/bin/activate"
haai-rag --version
```

The setup script installs the locked dependencies into a local environment without sudo. It requires access to the package/download sources. The first indexing or retrieval operation may download the embedding model into `~/.cache/chroma`. If compute nodes have no internet access, prepare the model cache on an approved connected host with access to the same cache before running there.

For every new terminal or SSH session on the host, set the same `HAAI_REPO` and `BUNDLE` variables and activate the environment again. No need to rerun setup for an existing working environment.

### 2.2 Create the bundle and add documents

```bash
mkdir -p "$BUNDLE/docs"

# Copy the approved cluster documentation into docs/
cp /path/to/gpu-guide.pdf "$BUNDLE/docs/"
cp /path/to/cluster-guide.md "$BUNDLE/docs/"
```

Supported formats: TXT, MD, RST, PDF and DOCX. Subdirectories are supported. Keep only documents that researchers using this instance are authorized to access.

An optional `config.yaml` in the bundle defines settings (Section 4). You can omit it to use the defaults. There is no separate initialization command.

### 2.3 Build and validate the database

Run these commands sequentially. Stop if any command fails.

```bash
# Create the database for the first time
haai-rag build --bundle "$BUNDLE"

# Confirm the indexed data is consistent
haai-rag status --bundle "$BUNDLE"

# Try a question that your documentation actually answers
haai-rag search --bundle "$BUNDLE" "How do I request a GPU?"
```

Before serving, confirm that `status` reports:

- Initialized database and expected document/chunk counts.
- Manifest and index agree (consistency).
- Verified ownership and compatible configuration.
- No pending document changes, no reported errors, and a free (unlocked) bundle.

Check the search results for relevant source documents. An empty or irrelevant search result calls for checking the documents and retrieval settings. A successful command exit alone is not proof of database consistency; read the report.

The default bundle layout after building is:

```text
prace/
├── config.yaml       # Optional; administrator-owned settings
├── docs/             # Administrator-owned source documents
├── chroma_data/       # Generated database — do not edit
└── manifest.json     # Generated indexing record — do not edit
```

### 2.4 Start the MCP server

In one host terminal, with the same environment and bundle:

```bash
haai-rag serve --bundle "$BUNDLE"
```

The default endpoint is `http://127.0.0.1:8000/mcp`. Keep the terminal open while serving. The server holds an exclusive serving lock while running. Researchers connect through an approved access path (normally SSH port forwarding).

Stop the server with **Ctrl+C in its own terminal**, or send SIGTERM to the verified server process if running it under an approved background arrangement. This allows it to release its lock. Start it again with the same `serve` command.

### 2.5 Start and access the dashboard

In a second host terminal, set the variables and activate the environment as in Section 2.1.

```bash
haai-rag dashboard --bundle "$BUNDLE"
```

The dashboard listens on loopback, port 8500 by default. On your **local workstation**, open a separate terminal:

```bash
# Replace prace-login with your configured SSH login/alias.
# Keep this tunnel open while using the dashboard.
ssh -N -L 127.0.0.1:8500:127.0.0.1:8500 prace-login
```

Open [http://127.0.0.1:8500](http://127.0.0.1:8500) in your local browser. If HAAI is running on your workstation, no SSH tunnel is needed. The forward must reach the same host running the dashboard; adjust ports if you configured different ones.

Check System Health for the expected serving state, reachable verified instance, active serving lock, initialized database and no unexpected alerts. Check Knowledge Base for your indexed documents. The dashboard does not verify live database consistency; that was checked using `status` while idle.

The dashboard may run independently of the MCP server, including during maintenance. Ctrl+C in the dashboard terminal stops only the dashboard; Ctrl+C in the SSH tunnel terminal closes only the tunnel.

## 3. Routine maintenance — add, delete or replace documents

Document edits do not automatically update the database. Use this procedure for every update:

**1. Stop the server** gracefully in its own terminal (Ctrl+C). Confirm that no other service or maintenance command uses this bundle.

```bash
haai-rag check-lock --bundle "$BUNDLE"
# Continue only if the bundle is unlocked. Otherwise see Section 6.
```

**2. Edit the source documents.** Use the configured documents directory (`docs/` by default). The following are examples; replace filenames with your actual documents.

```bash
# Add a new document
cp /path/to/new-guide.pdf "$BUNDLE/docs/"

# Delete an outdated document (confirm the filename first)
rm -i -- "$BUNDLE/docs/old-guide.pdf"

# Replace an existing document using the same filename
cp -i -- /path/to/updated-guide.pdf "$BUNDLE/docs/guide.pdf"
```

**3. Apply and verify the changes.**

```bash
haai-rag sync --bundle "$BUNDLE"
haai-rag status --bundle "$BUNDLE"
# Review the sync report and the consistency/pending/ownership checks.
# Restart only when the checks in Section 2.3 pass.
```

**4. Restart the server** in its terminal and check the dashboard.

```bash
haai-rag serve --bundle "$BUNDLE"
```

Use the dashboard's Refresh control to update its observations if needed. Same-filename content replacements are detected by `sync` and `status`, but not by the dashboard's path-level inventory.

If synchronization fails, do not continue blindly. Inspect the error and follow Section 6. Normal updates use `sync`, not `rebuild`.

## 4. Configuration management

All settings live in one optional file: `$BUNDLE/config.yaml`. Edit it directly on the host (for example, `nano "$BUNDLE/config.yaml"`). Unspecified settings use defaults.

There are two practical categories: **knowledge base configuration** (what is indexed and how) and **runtime configuration** (how knowledge is retrieved and served). The following example contains the supported settings and defaults, with an example instance name.

```yaml
name: prace                     # Instance name; optional

# Knowledge base configuration
documents:
  directory: docs
  formats: [txt, md, rst, pdf, docx]
storage:
  directory: chroma_data
  backend: chromadb
ingestion:
  chunking:
    strategy: recursive_character
    size: 1000
    overlap: 200
  embedding:
    model: default_minilm
  batch_size: 200

# Runtime configuration
retrieval:
  strategy: semantic
  top_k: 5
  distance_threshold: null
service:
  host: 127.0.0.1
  port: 8000
  endpoint: /mcp
dashboard:
  host: 127.0.0.1
  port: 8500
```

### 4.1 Knowledge base configuration

| Setting | Meaning | Applying a change |
| --- | --- | --- |
| `documents.directory`, `formats` | Source folder and included file types | Stop service, update the setting, run sync, validate, restart. Review the new corpus before syncing. |
| `storage.directory` | Database location | Choose before build; do not change an existing bundle's storage path casually. A new location is not an automatic migration. |
| `storage.backend` | Database type | Only ChromaDB is supported in PoC 1. |
| `ingestion.chunking.strategy` | Method for splitting documents | Only `recursive_character` is supported. |
| `ingestion.chunking.size`, `overlap` | Chunk length and shared characters between chunks | Stop, sync (reindexes all documents), validate, restart. Size must be positive; overlap must be nonnegative and smaller than size. |
| `ingestion.embedding.model` | Model used to represent text for retrieval | Only `default_minilm` is supported. A future supported incompatible model change requires a rebuild, not sync. |
| `ingestion.batch_size` | Number of chunks processed per index-write batch | Applies on the next indexing operation; no reindex solely for this setting. |

Keep document and storage paths inside the bundle, separate from each other. Never point storage at an unrelated directory.

### 4.2 Runtime configuration

| Setting | Meaning | Applying a change |
| --- | --- | --- |
| `retrieval.strategy` | Retrieval method | Only `semantic` is supported. |
| `retrieval.top_k` | Maximum number of retrieved chunks | Positive integer; restart MCP server. |
| `retrieval.distance_threshold` | Optional distance cutoff; lower distances represent closer matches | Positive number or `null` (disabled); restart MCP server. |
| `service.host`, `port`, `endpoint` | MCP server address | Restart MCP server; update researcher connection details if needed. Keep loopback for this PoC. |
| `dashboard.host`, `port` | Dashboard address | Restart dashboard; adjust SSH forwarding if needed. Loopback only. |

Runtime changes do not require reindexing. Stop the affected process before editing and restart after validation. If editing the shared instance name, restart serving so the advertised name matches the configuration. Prefer persistent settings in `config.yaml` instead of CLI port overrides: the dashboard cannot establish the actual MCP endpoint from overrides alone.

## 5. Dashboard quick reference

| Tab | Section | What to look for |
| --- | --- | --- |
| System Health | Overall health | Highest active alert severity, summary and observation times. |
| System Health | Operational status | Operating mode (serving, maintenance or idle), MCP endpoint/instance availability and whether the database is initialized. |
| System Health | Alerts | Prioritized problems and suggested CLI actions. |
| System Health | Detailed checks and diagnostics | Lock, configuration, manifest and storage ownership findings; failed or unverified observations. |
| System Health | Process details | Recorded host, PID, lock owner and endpoint details. |
| Knowledge Base | Overview and composition | Manifest-recorded document/chunk counts, last index update and format breakdown. |
| Knowledge Base | Document inventory | Search/filter documents, pending path additions/deletions and indexed metadata. |
| Knowledge Base | Configuration overview | Effective configured settings and defaults. |

Normal maintenance or an intentionally stopped server is not automatically a fault. **Unknown, stale or failed** means the dashboard could not establish the current result; investigate rather than assume healthy or broken. Pending additions/deletions compare current document paths to the last recorded index, not a change history. Click Refresh to request new observations (never to change the database). No database content is exposed by the dashboard, and a green dashboard alone does not establish index consistency.

## 6. Troubleshooting and recovery

### 6.1 Common problems

| Dashboard alert / problem | What to do |
| --- | --- |
| E1 — Stale or unverifiable lock | Use `check-lock`; follow Section 6.2. |
| E2 — Expected MCP service unavailable | Check the serving process, actual endpoint, port and terminal/log output. An unreachable configured endpoint alone does not prove the service has failed. |
| E3 — Invalid configuration | Correct `config.yaml` using Section 4. Restart the affected service only after validation. |
| E4 — Invalid knowledge state | With the bundle idle, inspect `status`. Use build only for genuinely new state, adopt only for verified eligible legacy storage, and rebuild for supported recovery. Do not overwrite unrelated/foreign storage. |
| E5 — Incompatible indexing configuration | Stop the service; use sync or rebuild as indicated by the compatibility report. |
| E6 — Pending document changes | Follow the routine maintenance procedure (Section 3). |
| E7 — Interrupted maintenance | Verify that the bundle is idle. Follow the reported recovery instructions, including rebuild where indicated; validate before serving again. A suspected interruption is not proof of corruption. |
| Dashboard or MCP cannot bind / tunnel fails | Check the configured port, process output and SSH destination/forward. Use unused ports for multiple instances. Do not expose the service publicly. |

### 6.2 Recover a leftover lock

A lock prevents serving and maintenance from running simultaneously against the same bundle. Locks are handled automatically in normal operation. A crash or abrupt process termination may leave a lock behind.

```bash
haai-rag check-lock --bundle "$BUNDLE"
```

| Lock state | Meaning | Action |
| --- | --- | --- |
| Unlocked | No lock present | No lock action needed; still validate the database when required. |
| Active | Owner confirmed running | Never release manually. Wait for maintenance or gracefully stop the owning service. |
| Stale | Original owner confirmed gone | Review owner details, confirm the bundle is idle and run the recovery command below. |
| Unknown | Owner cannot be verified from this host/session | Independently verify that no process is serving or maintaining the bundle on the recorded host or through the cluster job system. If you cannot verify idleness, stop and investigate. |

For a confirmed stale lock:

```bash
haai-rag release-lock --bundle "$BUNDLE"
# Read the displayed diagnosis and confirm only if correct.
```

For an unknown owner, **only after independently verifying idleness**:

```bash
haai-rag release-lock --bundle "$BUNDLE" --i-have-verified-idle
# Read and confirm the specific lock being recovered.
```

Never remove a lock based on its age. Never delete the lock file manually. The command refuses a verified live owner and rechecks the confirmed lock before release.

After recovery, read its validation report and run `check-lock` and `status` again while idle. Resolve any indicated errors before restarting. If interrupted indexing requires rebuild, use Section 6.3.

### 6.3 Rebuild or adopt when explicitly required

For an idle bundle when the diagnostic report recommends rebuilding:

```bash
haai-rag check-lock --bundle "$BUNDLE"
# Continue only when unlocked and idle with the correct bundle/storage.
haai-rag rebuild --bundle "$BUNDLE"
haai-rag status --bundle "$BUNDLE"
# Restart serving only after the validation checks in Section 2.3 pass.
```

Rebuild regenerates the full index from source documents and replaces the previous index only through the supported recovery procedure. For verified eligible legacy databases only, use `haai-rag adopt --bundle "$BUNDLE"` after inspecting consistency and ownership with `status`; validate again afterward. Do not use adopt to bypass a foreign or invalid ownership marker.

## 7. Essential operational rules

- Use one separate bundle per cluster; use distinct service/dashboard ports when running multiple instances on the same host.
- Edit source documents and configuration, never generated database or manifest files.
- Stop serving before document/index maintenance and before full CLI database validation; never overlap maintenance operations.
- Never delete a lock manually or override an owner whose idleness you cannot establish.
- Validate after maintenance and before restarting. Stop and investigate any failure.
- Keep the dashboard and MCP endpoint restricted to approved access paths. PoC 1 has no built-in login/authentication; loopback and SSH forwarding are not a substitute for authorization of local host users. Do not expose either service publicly.
- Follow cluster hosting/job policies; persistent service supervision and production deployment are outside this handbook.

For implementation details and test procedures, see [Implementation README](../implementation/README.md), [RAG design](../planning/design/RAG-DESIGN.md), [Lock design](../planning/design/RAG-LOCK-DESIGN.md) and [Dashboard design](../planning/design/RAG-DASHBOARD-DESIGN.md).
