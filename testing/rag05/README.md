# RAG-05 — Remote MCP exposure: tests and operating procedures

Verification of the query-only MCP service (`haai-rag serve`): server/client
protocol tests, lifecycle and maintenance-boundary tests, two-instance
isolation, and the repeatable procedures for live checks (local and PRACE).
Task specification: [TASK/RAG-05.md](../../TASK/RAG-05.md). Architecture:
[RAG-DESIGN.md §7–§9](../../planning/design/RAG-DESIGN.md).

## Layout

| Path | Purpose |
| --- | --- |
| `test_rag05.py` | Acceptance test suite (R05-AC1..AC6, local half of AC4) |
| `mcp_smoke_client.py` | Standalone official-SDK MCP client harness for any live endpoint (init, discovery, call, negative cases) |
| `run_tests.sh` | RAG-05 suite + RAG-04/03/02 regressions |
| `prace-job.sh` | Bounded Slurm job running the same suites on PRACE |
| `fixtures/cluster_alpha/`, `fixtures/cluster_beta/` | Synthetic plug-and-play bundles (fictional clusters; distinct corpora, ports, endpoints, top_k, threshold) |
| `fixtures/gen_fixtures.py` | Deterministic regeneration of the synthetic PDFs |
| `evidence/` | Sanitized local + PRACE verification evidence |

## Local run

```bash
bash implementation/setup-env.sh                    # once per host
bash testing/rag05/run_tests.sh                     # suite + regressions
```

The live tests start real `haai-rag serve` subprocesses on free loopback
ports and connect with the official MCP SDK client (`streamablehttp_client`)
— no in-process server imports. They require the locally cached MiniLM model
(`~/.cache/chroma`, warmed by any prior `build`).

## Manual serving procedures (administrator)

```bash
# start (foreground; Ctrl-C stops gracefully and releases the serving lock)
implementation/.venv/bin/haai-rag serve --bundle /path/to/bundle
# service-only overrides for this invocation (config.yaml remains authoritative)
implementation/.venv/bin/haai-rag serve --bundle /path/to/bundle --port 8021
# stop / restart: SIGTERM (or Ctrl-C) the process; restart with the same command
```

Endpoint, host and port come from the bundle's `config.yaml` `service` section
(defaults: `127.0.0.1:8000/mcp`). Applying configuration changes requires an
explicit restart; retrieval- and service-only changes never trigger reindexing.

### Lock diagnostics and crash recovery (RAG-LOCK-DESIGN.md)

Locks are acquired/released automatically by `serve` and all maintenance
commands; there is no expiry and no automatic stale-lock recovery. After a
hard crash (SIGKILL, host loss, interrupted job, login-pod recreation) a
leftover lock blocks all conflicting operations until explicit recovery:

```bash
haai-rag check-lock --bundle /path/to/bundle            # unlocked/active/stale/unknown + owner info
haai-rag check-lock --bundle /path/to/bundle --json     # structured (dashboard-ready)
# stale (owner confirmed gone): 
haai-rag release-lock --bundle /path/to/bundle --yes
# unknown (owner recorded on another host — verify idleness there / via the job system first):
haai-rag release-lock --bundle /path/to/bundle --yes --i-have-verified-idle
haai-rag status --bundle /path/to/bundle                # validate state before restarting
```

`release-lock` never removes a verified active owner's lock, refuses when the
lock changed since diagnosis, serializes competing recoveries and leaves the
database/documents/manifest/config untouched. See
[implementation/README.md](../../implementation/README.md) for the full policy.

### Smoke-check any live endpoint (independent client)

```bash
implementation/.venv/bin/python testing/rag05/mcp_smoke_client.py \
    --url http://127.0.0.1:8021/mcp --query "how do I request GPUs"
```

Checks MCP initialization, that exactly `retrieve_docs` is advertised, a real
structured retrieval, and the negative/administrative boundaries (empty query,
wrong-typed argument, unsupported extra argument, attempted admin tool call).

## PRACE remote verification (bounded smoke test, task-authorized)

Policy notes: the login pod is for light work; the smoke test below runs a
single MCP server bound to **loopback only** for a few minutes, reached
through an SSH forward from the local workstation — never a public bind.
Process persistence is limited (the pod may be recreated), so this is a
bounded demonstration, not a persistent service.

```bash
# 0. prerequisites (once): synced test tree at ~/haai-rag05-test with the
#    exact pushed commit stamped in ~/haai-rag05-test/.haai-state, and the
#    native environment:  ssh prace-login 'cd ~/haai-rag05-test && bash implementation/setup-env.sh'

# 1. on PRACE (ssh prace-login), build the synthetic bundle and start the
#    server detached on loopback with a bounded lifetime:
cd ~/haai-rag05-test
implementation/.venv/bin/haai-rag build --bundle testing/rag05/fixtures/cluster_alpha
setsid nohup implementation/.venv/bin/haai-rag serve \
    --bundle testing/rag05/fixtures/cluster_alpha \
    > /tmp/haai-rag05-serve.log 2>&1 < /dev/null &
echo $!   # note the PID for cleanup

# 2. on the local workstation, forward the loopback port and run the client:
ssh -N -L 8021:127.0.0.1:8021 prace-login &      # note this PID too
implementation/.venv/bin/python testing/rag05/mcp_smoke_client.py \
    --url http://127.0.0.1:8021/mcp --query "how do I request GPU nodes"

# 3. cleanup (always, failure included):
kill <tunnel-pid>                                 # local SSH forward
ssh prace-login 'kill <server-pid>; rm -f /tmp/haai-rag05-serve.log'
```

The PRACE regression job (all suites on a compute node) is submitted from the
synced tree: `cd ~/haai-rag05-test && sbatch -A <project> testing/rag05/prace-job.sh`.

## OpenCode MCP registration (client side)

Register the remote endpoint in an OpenCode configuration (`opencode.json`,
project-level or global) using the `remote` type for Streamable HTTP —
verified with OpenCode 1.18.35 (`type: "remote"` plus `enabled` are required
by its config schema):

```json
{
  "mcp": {
    "haai-rag-alpha": {
      "type": "remote",
      "url": "http://127.0.0.1:8021/mcp",
      "enabled": true
    }
  }
}
```

With the SSH forward active, `http://127.0.0.1:8021/mcp` reaches the remotely
hosted service; the tunnel command and the exact URL must match the server's
effective endpoint. Verify with `opencode mcp list` (shows `connected`) —
OpenCode discovers `retrieve_docs` automatically. The agent-mediated
demonstration belongs to RAG-06.

## Adding another cluster instance (plug-and-play)

No code changes — one bundle, one build, one serve with a distinct endpoint:

```bash
mkdir -p wildfly-rag/docs && cp wildfly-docs/* wildfly-rag/docs/
cat > wildfly-rag/config.yaml <<'EOF'
name: wildfly
service:
  host: 127.0.0.1
  port: 8023
  endpoint: /mcp
EOF
haai-rag build  --bundle wildfly-rag
haai-rag serve  --bundle wildfly-rag     # separate process, separate database
```

Instances are independent: separate documents, databases, configurations,
locks and MCP processes; stopping or maintaining one never affects another.
