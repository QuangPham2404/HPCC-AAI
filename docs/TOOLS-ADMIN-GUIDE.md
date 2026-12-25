# HAAI Software Tools — Administrator Guide (PoC 1)

This handbook explains how to set up, operate, maintain and recover one HAAI Software Tools Library. Each cluster has its own **bundle** (editable tool packages, configuration and generated publication state). The CLI is the administrator interface; the MCP server only lets researchers' agents list and call approved tools.

> **Tools run code.** Every published tool runs on the service host with the permissions of the account that started the service, not those of the researcher. Validation checks structure, not safety. Review each tool before publishing it, and never expose privileged or user-specific operations in this PoC.

## 1. CLI command reference

The examples assume that the HAAI environment is active and `BUNDLE` points to your instance directory (Section 2).

| Command | Example | Purpose |
| --- | --- | --- |
| `validate` | `haai-tools validate --bundle "$BUNDLE"` | Check all source packages, or append a name to check one. Read-only; never runs a tool. |
| `refresh` | `haai-tools refresh --bundle "$BUNDLE"` | Record validation results, regenerate the catalogue and remove leftovers. Never publishes or withdraws. |
| `publish` | `haai-tools publish --bundle "$BUNDLE" calculate-sum` | Validate and activate an independent snapshot of a tool. |
| `unpublish` | `haai-tools unpublish --bundle "$BUNDLE" calculate-sum` | Refuse new calls, wait for running ones, then withdraw the tool. Keeps the source. |
| `status` | `haai-tools status --bundle "$BUNDLE"` | Inspect publication, integrity, running calls and the service. Read-only. |
| `serve` | `haai-tools serve --bundle "$BUNDLE"` | Run the MCP server in the foreground. |

Use `haai-tools --help` or `haai-tools <command> --help` for options. Exit codes: 0 success; 1 operational failure, invalid package or attention required; 2 invalid configuration or usage. Use `--json` with `validate` or `status` for structured output. There is no command to run a tool.

## 2. First-time setup

### 2.1 Prepare the environment

On the approved cluster host, use the authorized HAAI checkout and version. Replace the example paths with your own.

```bash
# On the host where HAAI will run
export HAAI_REPO="$HOME/HPCC-AAI"
export BUNDLE="$HOME/haai-bundles/prace-tools"

# First setup, or after synchronizing an updated checkout
cd "$HAAI_REPO"
bash implementation/setup-env.sh

# Activate the installed Python environment
source "$HAAI_REPO/implementation/.venv/bin/activate"
haai-tools --version
```

Tools, Skills and RAG use the same locked Python environment (uv and managed Python 3.12). Tools needs no RAG database, no other HAAI service and no LLM. Setup does not require sudo; it requires access to package sources.

For every new terminal, set the variables and activate the environment again. Do not update the environment while a HAAI service is using it.

### 2.2 Create the bundle and add a tool

```bash
mkdir -p "$BUNDLE/tools/calculate-sum"
```

Each tool is a directory with a required `tool.yaml`, its program and optional support files:

```text
calculate-sum/
├── tool.yaml    # The contract: name, description, runtime, input schema
├── tool.py      # The program (entrypoint)
└── data/        # Optional support files, modules, tests
```

Create `$BUNDLE/tools/calculate-sum/tool.yaml`:

```yaml
name: calculate_sum
description: Calculate the sum of two numbers. Use when an exact sum is needed.
runtime: python
entrypoint: tool.py
timeout_seconds: 5
input_schema:
  type: object
  properties:
    a: {type: number, description: First number}
    b: {type: number, description: Second number}
  required: [a, b]
  additionalProperties: false
```

and `$BUNDLE/tools/calculate-sum/tool.py`:

```python
import json
import sys

arguments = json.load(sys.stdin)
print(json.dumps({"sum": arguments["a"] + arguments["b"]}))
```

**Rules for `tool.yaml`**

| Field | Rule |
| --- | --- |
| `name` | The directory name with underscores: directory `calculate-sum`, name `calculate_sum`. Lowercase letters, digits and single separators, starting with a letter; at most 64 characters. |
| `description` | 1–1024 characters. Say what the tool does **and when to use it**: agents choose tools by it. |
| `runtime` | `python` (HAAI's Python 3.12), `bash`, or `native` (a compiled executable with its execute bit set). |
| `entrypoint` | Path of the program inside the package. |
| `input_schema` | A JSON Schema object. Types: `object`, `array`, `string`, `integer`, `number`, `boolean`. Every object needs `additionalProperties: false`; other unsupported keywords are rejected. |
| `timeout_seconds` | Optional; not above `execution.max_timeout_seconds`. |

**Rules for the program**

- Read one JSON object from standard input. Print exactly one JSON value to standard output. Write messages to standard error. Exit 0 on success and nonzero on failure.
- Start no background work: remaining processes are ended when the program exits. Do not detach or hide processes from the service.
- The working directory is private and deleted after the call. Find support files relative to the program, for example `Path(__file__).parent` or `$(dirname "$0")`.
- Only basic environment variables are available (Section 4). Never put credentials in a package.
- Symlinks, hidden files, special files and Python bytecode (`__pycache__`) are rejected.

**Test the program first**, on the host where the service will run. HAAI never installs or checks dependencies; a missing module, command or library appears only when the tool runs.

```bash
echo '{"a": 2, "b": 3}' | python -B "$BUNDLE/tools/calculate-sum/tool.py"
```

### 2.3 Validate, generate the catalogue and publish

Run sequentially. Stop and investigate a failed command.

```bash
haai-tools validate --bundle "$BUNDLE"
haai-tools refresh --bundle "$BUNDLE"
cat "$BUNDLE/CATALOG.md"

# After reviewing the code, the description and the catalogue
haai-tools publish --bundle "$BUNDLE" calculate-sum
haai-tools status --bundle "$BUNDLE"
```

Each tool must be published explicitly. The layout afterwards:

```text
prace-tools/
├── config.yaml        # Optional; administrator-owned settings
├── tools/             # Administrator-owned editable packages
├── published/         # Generated snapshots; never edit
│   └── calculate-sum/<revision>/
├── registry.json      # Generated publication state; never edit
├── CATALOG.md         # Generated admin catalogue; never edit
└── .haai-tools/       # Coordination files; never delete
```

The service runs only the snapshot, never the editable source. The revision is a SHA-256 identity of all files and their execute bits.

### 2.4 Start the MCP server

In one host terminal, with the same environment and bundle:

```bash
haai-tools serve --bundle "$BUNDLE"
```

The default endpoint is `http://127.0.0.1:8012/mcp` (Skills uses port 8011, RAG 8000). Keep the terminal open and follow the approved cluster hosting policy. Only one service can run per bundle.

In a second host terminal, prepared as in Section 2.1:

```bash
haai-tools status --bundle "$BUNDLE"
```

Confirm `service : running — verified`. Give researchers the approved SSH destination, port and endpoint path; see the [Tools Researcher Guide](TOOLS-RESEARCHER-GUIDE.md).

Stop the server with **Ctrl+C in its own terminal** or SIGTERM. Running tools are stopped, normally within a few seconds. Publishing and withdrawing need no restart; configuration changes do.

## 3. Routine maintenance — add, edit or withdraw tools

### 3.1 Add a tool

Copy the package to `$BUNDLE/tools/`, test its program, then:

```bash
haai-tools validate --bundle "$BUNDLE" calculate-sum
haai-tools refresh --bundle "$BUNDLE"
haai-tools publish --bundle "$BUNDLE" calculate-sum
```

### 3.2 Edit and republish a tool

A published tool must be withdrawn before a changed version can be published. This differs from Skills. It ensures that no call runs a mixture of versions.

```bash
nano "$BUNDLE/tools/calculate-sum/tool.py"      # the approved version stays in use
haai-tools validate --bundle "$BUNDLE" calculate-sum
haai-tools unpublish --bundle "$BUNDLE" calculate-sum
haai-tools publish --bundle "$BUNDLE" calculate-sum
haai-tools status --bundle "$BUNDLE"
```

Until you withdraw the tool, `status` reports *source modified* and calls keep using the approved version.

### 3.3 Withdraw or remove a tool

```bash
haai-tools unpublish --bundle "$BUNDLE" calculate-sum
```

New calls are refused at once. Running calls finish or reach their time limit; then the snapshot is deleted. Other tools stay available. The command waits up to `limits.drain_wait_seconds`. If it stops earlier, the tool stays closed as `withdrawing`: run the same command again.

For permanent removal, withdraw first, then delete the reviewed source directory (confirm the path) and run `haai-tools refresh --bundle "$BUNDLE"`. Deleting only the source does not withdraw the tool.

## 4. Configuration management

All settings live in one optional file, `$BUNDLE/config.yaml`. These are the defaults, except `name`:

```yaml
name: prace-tools

library:
  source: tools
  published: published
  registry: registry.json
  catalogue: CATALOG.md

server:
  host: 127.0.0.1
  port: 8012
  endpoint: /mcp

execution:
  default_timeout_seconds: 5
  max_timeout_seconds: 10
  max_concurrent_executions: 2
  max_calls_per_minute: 30
  max_input_bytes: 65536
  max_output_bytes: 65536
  cleanup_grace_seconds: 2
  pass_environment: []

limits:
  max_packages: 100
  max_package_files: 200
  max_package_bytes: 8388608
  lock_wait_seconds: 10
  drain_wait_seconds: 30
```

| Setting | Meaning |
| --- | --- |
| `name` | Instance name; defaults to the bundle directory name. |
| `library.*` | Locations inside the bundle. Choose before publishing; withdraw all tools before changing `published` or `registry`. |
| `server.*` | MCP address. Only loopback hosts are accepted. Use a different port for each service. |
| `execution.default_timeout_seconds`, `max_timeout_seconds` | Time limit of a tool without its own, and the upper limit for all. |
| `execution.max_concurrent_executions`, `max_calls_per_minute` | Limits for the whole service, shared by all researchers. Calls above them are refused, not queued. |
| `execution.max_input_bytes`, `max_output_bytes` | Size of the arguments, and of standard output and error together. |
| `execution.cleanup_grace_seconds` | Time between asking a stopped tool to end and killing it. |
| `execution.pass_environment` | Names of service environment variables that tools may see. Never list credentials. Otherwise tools get only `PATH`, `LANG`, a private `HOME` and `TMPDIR`, and an internal marker. |
| `limits.max_package*` | Library and package size. Lowering them below a published tool's size makes that tool unavailable. |
| `limits.lock_wait_seconds`, `drain_wait_seconds` | How long commands wait for each other, and how long `unpublish` waits for running calls. |

Unknown keys, wrong types and out-of-range values are rejected. Stop the service, change the file, run `validate`, then start it again. The limits do not restrict CPU or memory.

## 5. Catalogue and status quick reference

| Interface | What to look for |
| --- | --- |
| `CATALOG.md` | All packages with links, MCP names, publication and validation state, and diagnostics. It shows the *source* descriptions, possibly drafts, and is not what researchers see. |
| `status` | Counts, revisions, changed or missing sources, snapshot integrity, running calls, and every problem with its next step. |
| `status`, `service` line | `running` (verified), `stopped`, `unresponsive` (process exists but does not answer), `conflict` (another program answers at the endpoint), `elsewhere` (running on another host). |

HAAI keeps no history of tool calls. `status` lists only calls that are running now.

## 6. Troubleshooting and recovery

### 6.1 Common problems

| Problem | What to do |
| --- | --- |
| `validate` reports `E_…` | Correct the named field or file (Section 2.2). `E_BYTECODE`: delete `__pycache__`. `E_ENTRYPOINT_MODE`: `chmod +x` the native program. |
| "published at another revision" | Withdraw first, then publish (Section 3.2). |
| Researcher sees `dependency_missing` or `launch_failed` | Test the program on the service host (Section 2.2). |
| Researcher sees `tool_failed` or `invalid_output` | Run the program by hand with the same input; check for extra text on standard output. |
| Researcher sees `busy` or `rate_limited` | Retry later, or review the execution limits. |
| "another service already executes the tools" | Stop the service named in the message. |
| "cannot bind" | Choose another `server.port`. |
| "another operation holds the … lock" | Wait for the other command and retry. Locks end with their process; never delete `.haai-tools/`. |
| Catalogue could not be regenerated | The publication result stands. Fix the cause, then run `refresh`. |

### 6.2 Missing or corrupt snapshots

Every listing and call verifies the complete snapshot. If anything in it changed, that tool is hidden and refused; other tools stay available. Nothing is repaired automatically. Review the source, then:

```bash
haai-tools unpublish --bundle "$BUNDLE" calculate-sum
haai-tools publish --bundle "$BUNDLE" calculate-sum
```

### 6.3 Unfinished executions

A tool stays closed until its earlier processes are proven gone. `status` shows such calls:

| State | Meaning and action |
| --- | --- |
| `active` | Running normally. |
| `idle` | The service died; nothing runs any more. `refresh`, `unpublish` or a service restart clears it. |
| `orphaned` | The service died, but the tool still runs. It is stopped after its time limit by the same commands. |
| `unknown` | Started on another host, or before a reboot or container restart. It cannot be checked here. If the `service` line says `elsewhere`, it may simply be a running call. Otherwise run `refresh` or `unpublish` on that host. |

If that host no longer exists, first verify that nothing started there still runs. Then confirm it for this tool:

```bash
haai-tools unpublish --bundle "$BUNDLE" calculate-sum --assume-idle <host shown by status>
haai-tools publish --bundle "$BUNDLE" calculate-sum
```

If the service reports at its end that processes "are not verifiably gone", use `status` in the same way.

### 6.4 Unsafe state or registry loss

- **Unsafe** means that the registry points somewhere unexpected, or a library location is a symlink. Every command refuses it and changes nothing. Restore the real location or a registry backup.
- **Unreadable registry:** listing and calls fail. Restore a backup of `registry.json`. Without one, stop the service, move the damaged file aside and publish each reviewed source again.
- **Unreadable `.haai-tools/executions.json`:** stop the service, verify that no tool process runs, then move that file aside.
- **"unexpected entry":** never removed automatically. Inspect it before deleting anything.

## 7. Essential operational rules

- Keep one administrator-owned bundle per cluster. Write access to the bundle means permission to run code as the service account.
- Review the code of every tool. Publish only tools whose output all researchers, and their model providers, may see.
- No sudo, privileged accounts, credentials, or access to one user's private files or jobs.
- Edit only source packages and `config.yaml`. Back up sources, configuration and `registry.json`.
- Keep the endpoint on loopback behind approved SSH access. There is no authentication: every local user of the service host can reach it.
- HAAI is not a sandbox. Timeouts and output limits protect the service from mistakes, not from malicious tools.
- This PoC does not authorize persistent hosting or production use.

## 8. Hands-on acceptance checklist (project lead)

1. Prepare the environment and check `haai-tools --version`. For the complete Tools tests, run `bash testing/tools05/run_tests.sh` in an approved test environment (use a CPU job on the cluster).
2. Create `calculate-sum` from Section 2.2; test, validate, refresh, inspect the catalogue and publish it.
3. Start the service and check `status`. Connect as described in the [Tools Researcher Guide](TOOLS-RESEARCHER-GUIDE.md); list and call the tool, also with a wrong argument.
4. With the service running, edit the source and confirm that the old result remains. Withdraw it, confirm that a call is refused, publish again and confirm the new result.
5. Publish a test tool that sleeps a few seconds. Call it and run `unpublish` meanwhile: the call finishes, then the command completes.
6. Start a second bundle with other content and another port; confirm that both are independent.
7. Stop both services with Ctrl+C and confirm `service : stopped`.

For details, see [Tools design](../planning/design/TOOLS-DESIGN.md) and [Implementation README](../implementation/README.md).
