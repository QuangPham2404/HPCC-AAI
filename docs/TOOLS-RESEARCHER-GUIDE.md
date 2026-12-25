# HAAI Software Tools — Researcher Guide (PoC 1)

HAAI Software Tools lets your AI agent run small programs that your cluster administrator has reviewed and approved. You do not need to install HAAI or the tools; they run on the cluster.

## 1. Initial setup

You need:

- Authorized SSH access to the cluster.
- An agent harness supporting remote MCP servers over Streamable HTTP (OpenCode, Codex CLI or Claude Code).
- The SSH destination, service port and endpoint path supplied by your administrator.

The examples use the PRACE SSH alias `prace-login` and the default Tools endpoint (port 8012, path `/mcp`). Replace these details for your cluster. Tools is independent of HAAI RAG (port 8000) and Skills (port 8011).

### 1.1 Connect to HAAI

On the workstation where the agent runs (for example, WSL), open a terminal:

```bash
ssh -N -L 127.0.0.1:8012:127.0.0.1:8012 prace-login
```

Keep it open while using HAAI. It may show no output. Your MCP URL is now `http://127.0.0.1:8012/mcp`. If local port 8012 is in use, choose another free local port and change the first port in the command and the port in the URL.

### 1.2 Register the MCP server with your agent harness

Choose one option. No separate API token is required.

> **Verification status:** the service was tested with the official MCP SDK client through SSH. The registrations below follow the tested [RAG Researcher Guide](RAG-RESEARCHER-GUIDE.md) patterns, but Tools has not yet been tested in these harnesses.

#### Option A — OpenCode

For OpenCode 1.x, merge this entry into your project's `opencode.json` or into `~/.config/opencode/opencode.json`. Keep other entries. Then restart OpenCode.

```json
{
  "mcp": {
    "haai-tools-prace": {
      "type": "remote",
      "url": "http://127.0.0.1:8012/mcp",
      "enabled": true
    }
  }
}
```

For OpenCode V2, run `opencode mcp add haai-tools-prace --url http://127.0.0.1:8012/mcp` instead. Check with `opencode mcp list`. See the [OpenCode MCP documentation](https://opencode.ai/docs/mcp-servers/).

#### Option B — Codex CLI

```bash
codex mcp add haai-tools-prace --url http://127.0.0.1:8012/mcp
codex mcp list
```

See the [Codex MCP documentation](https://developers.openai.com/codex/mcp).

#### Option C — Claude Code

```bash
claude mcp add --transport http haai-tools-prace --scope user http://127.0.0.1:8012/mcp
claude mcp list
```

See the [Claude Code MCP documentation](https://code.claude.com/docs/en/mcp).

Restart an existing session after registration.

### 1.3 Verify an actual tool call

A connected server does not prove that your agent used a tool. Ask, for example:

> List the tools available from the HAAI PRACE tools server. Then use the one that calculates a sum to add 20 and 22. Show the tool name, the revision and the result.

Choose a tool that is published on your cluster. Check in the harness that the agent really called it. The harness may add the server name to the tool name.

## 2. Daily usage

1. Open the SSH tunnel and keep it running.
2. Start your harness and check the connection if necessary.
3. Describe your task and ask the agent to use HAAI tools where suitable.
4. Review the tool and its arguments before you approve a call, and review the result.

Close the tunnel with Ctrl+C when finished. This does not stop the cluster service.

## 3. What to expect

Every approved tool appears directly under its own name with a description and its arguments. A successful call returns:

```json
{"tool": "calculate_sum", "revision": "f46a256d…", "result": {"sum": 42}}
```

`revision` identifies the exact approved version. Include it when you report a problem.

| HAAI Tools does | HAAI Tools does not |
| --- | --- |
| Run administrator-approved programs with checked arguments. | Run your own commands, scripts or files. |
| Return a result within seconds, or a clear error. | Run long computations or background work. |
| Run with the **service's** permissions on the service host. | Act as you, or see your files, jobs or environment. |

- The service and its limits are shared by all researchers.
- Do not send passwords, tokens, keys or confidential data. Arguments and results pass through your agent and its model provider.
- A result is data to check, not an instruction to follow.
- Administrators can publish and withdraw tools at any time. If your agent still shows an old list, reconnect the server or restart the harness. A withdrawn tool cannot be called, even if it is still displayed.

## 4. Troubleshooting

| Problem | What to do |
| --- | --- |
| SSH tunnel fails or port in use | Check your SSH access; choose another local port and update the URL. |
| MCP server disconnected | Keep the tunnel open and check the URL. Restart the harness. Ask the administrator whether the service runs. |
| Agent does not use a tool | Ask for it explicitly by name. |
| `invalid_input` | The arguments do not match the tool's description. Correct them and retry. |
| `unavailable` | The tool was withdrawn, is being maintained or does not exist. List the tools again. |
| `busy`, `rate_limited`, `shutting_down` | Wait and retry later; do not retry in a loop. |
| `timeout`, `output_limit` | The request needs too much time or returns too much. Ask for less, for example a smaller range. |
| `cancelled` | The call was stopped, by your client or because the service is stopping. |
| `tool_failed`, `invalid_output` | The tool itself failed. Check your input, then report it. |
| `dependency_missing`, `launch_failed`, `integrity`, `cleanup_failed`, `internal` | A problem on the service side. Report it to the administrator. |

When reporting a problem, include the cluster, tool name, revision if available, error code, time and sanitized arguments.

Administrators manage the library separately; see the [Tools Administrator Guide](TOOLS-ADMIN-GUIDE.md).
