# HAAI Skills Library — Researcher Guide (PoC 1)

HAAI gives your AI agent access to administrator-approved procedures and guidance for your cluster, such as how to investigate a failed job or troubleshoot a software environment. You do not need to install HAAI itself or maintain its skill packages.

## 1. Initial setup

You need:

- Authorized SSH access to the cluster.
- An agent harness supporting remote MCP servers over Streamable HTTP (OpenCode, Codex CLI or Claude Code).
- The SSH destination, service port and endpoint path supplied by your administrator.

The examples use the PRACE SSH alias `prace-login` and the default Skills endpoint (port 8011, path `/mcp`). Replace these details for your cluster. The Skills service is independent of RAG (default port 8000).

### 1.1 Connect to HAAI

On the workstation/environment where the agent runs (for example, WSL), open a terminal:

```bash
ssh -N -L 127.0.0.1:8011:127.0.0.1:8011 prace-login
```

Keep this terminal open while using HAAI. It may show no output. The SSH destination must reach the host running the Skills service through the approved access path.

Your MCP URL is now `http://127.0.0.1:8011/mcp`. If local port 8011 is in use, choose another free local port and change the first port in the forward and the MCP URL, not the remote port.

### 1.2 Register the MCP server with your agent harness

Choose one option. No additional HAAI installation or separate API token is required. The registration patterns below follow the [RAG Researcher Guide](RAG-RESEARCHER-GUIDE.md); Skills protocol access was verified with the official MCP SDK, while Skills-specific harness acceptance remains a separate check.

#### Option A — OpenCode

For OpenCode 1.x, merge this entry into your project's `opencode.json` or user configuration at `~/.config/opencode/opencode.json` (Linux/WSL):

```json
{
  "mcp": {
    "haai-skills-prace": {
      "type": "remote",
      "url": "http://127.0.0.1:8011/mcp",
      "enabled": true
    }
  }
}
```

Do not overwrite unrelated MCP entries, including HAAI RAG. Save and restart OpenCode. For OpenCode V2, use its registration command instead (from the project directory):

```bash
opencode mcp add haai-skills-prace --url http://127.0.0.1:8011/mcp
```

Add `--global` if desired in V2. See the [OpenCode MCP documentation](https://opencode.ai/docs/mcp-servers/) for version-specific options.

Verify and launch:

```bash
opencode mcp list
opencode
```

#### Option B — Codex CLI

```bash
codex mcp add haai-skills-prace --url http://127.0.0.1:8011/mcp
codex mcp list
codex
```

Restart an existing session after registration. Use `/mcp` where available to check connection and available tools. See the [Codex MCP documentation](https://developers.openai.com/codex/mcp).

#### Option C — Claude Code

```bash
claude mcp add --transport http haai-skills-prace --scope user http://127.0.0.1:8011/mcp
claude mcp list
claude
```

The user scope makes the entry available across projects; omit it for the current project's local scope. Restart an existing session and use `/mcp` to inspect tool availability. See the [Claude Code MCP documentation](https://code.claude.com/docs/en/mcp).

For all harnesses, keep the SSH tunnel active and do not expose the endpoint publicly. Normal harness/model-provider setup remains unchanged.

### 1.3 Verify actual skill retrieval (all harnesses)

A connected server entry does not prove that your agent has used the service. Ask the agent:

> Use the HAAI PRACE Skills Library to find a skill for diagnosing a failed Slurm job. Show the matching skill name and revision, load its instructions, and explain the procedure. If a supporting reference is necessary, retrieve only that file. If no relevant skill is published, tell me.

Choose a task known to have a published skill on your cluster. Inspect the tool calls/results and confirm that the agent actually retrieves the skill (and a supporting file if available). The harness may qualify tool names with the MCP server name. Review any requested tool permission before accepting. This verifies the connection and actual retrieval separately from registration.

## 2. Daily usage

1. Open the SSH tunnel and keep it running.
2. Launch the registered harness and check the HAAI connection if necessary.
3. Ask your HPC-related question. For procedural guidance, explicitly ask the agent to use the Skills Library.
4. Review the retrieved guidance, any sources and generated commands before acting.

Example prompts:

- "Use the PRACE Skills Library to guide me through investigating a failed batch job."
- "Find an appropriate skill for troubleshooting environment modules. Load only the instructions and supporting references you need."
- "Consult the Skills Library for the procedure and HAAI RAG for the relevant cluster policy. Flag missing information or conflicting guidance."

Close your agent and stop the local SSH tunnel with Ctrl+C when finished. This does not stop the cluster service. When using multiple clusters, configure distinct MCP entries and local forwarding ports, and identify the correct cluster in your question.

## 3. Best practices and expectations

The Skills server exposes four read-only tools:

| Tool | Purpose |
| --- | --- |
| `list_skills()` | Discover published skill names, descriptions and revisions (plus optional category/scope). |
| `search_skills("failed job")` | Find relevant published skills using bounded keyword search. |
| `get_skill(name)` | Retrieve the selected skill's approved `SKILL.md` and revision. |
| `get_skill_file(name, "references/checklist.md", expected_revision=revision)` | Retrieve one permitted supporting text file on demand, with a revision check. |

The recommended sequence is discovery/search → select a relevant skill → load its instructions → request supporting files only as needed. Pass the revision obtained from `get_skill` when fetching supporting files. If the revision is stale because the administrator republished the skill, re-discover and reload it; do not mix guidance from different revisions.

| Best practice | Why |
| --- | --- |
| State the cluster, task and relevant sanitized context. | Helps the agent select the right skill. |
| Explicitly ask the agent to consult Skills and cite the skill/revision. | Connection alone does not guarantee tool usage; the skill is not installed natively in your harness. |
| Request supporting files only when needed. | Keeps unrelated material out of the agent context. |
| Review commands and scripts before executing them. | Skills provide procedures, not execution authorization; the agent can make mistakes. |
| Avoid passwords, tokens, private keys and other sensitive data. | Retrieved content and prompts may be sent to the model provider; follow cluster and provider policies. |

### What to expect from PoC 1

| HAAI Skills can help with | HAAI Skills does not do |
| --- | --- |
| Discover and retrieve administrator-approved procedures. | Execute scripts, commands or jobs, or inspect live job status. |
| Supply supporting text files and templates on demand. | Expose drafts, withdrawn skills, maintainer tests, hidden entries or binary files. |
| Guide the agent through procedures. | Automatically install skills into your harness, orchestrate workflows or guarantee correctness. |

RAG provides documented facts and policy; Skills provides procedural knowledge. Executable Software Tools are a separate capability. Other tools available to your agent may do more, but the Skills service itself never runs package code.

An administrator controls the approved publication. Updates and withdrawals appear on subsequent calls without requiring a service restart; previously retrieved material may remain in your session. Reload current guidance when necessary. If no relevant skill is published or the guidance is insufficient, ask the agent to say so rather than assume unsupported procedures.

## 4. Troubleshooting

| Problem | What to do |
| --- | --- |
| SSH tunnel fails / port in use | Check the SSH destination and access; choose an unused local port and update the MCP URL. |
| MCP disconnected | Keep the tunnel running, verify the URL and server entry, restart the harness if necessary. |
| Agent does not use skills | Explicitly request discovery/search and retrieval. |
| No skill matches | Rephrase the task, identify the cluster, or ask the administrator whether relevant guidance is published. |
| Stale revision | Reload the skill and its current revision before requesting supporting files again. |
| Skill unavailable or integrity verification refused | Do not bypass the check. Contact the administrator; the skill may be withdrawn, missing or damaged. |
| Supporting file refused | Check the relative path and whether the resource is published text; maintainer tests, binary files, hidden files and path escapes are not accessible. |
| Guidance conflicts with current cluster policy | Verify against the official documentation or administrator and report the skill name and revision. |

When reporting a problem, include the cluster name, skill name/revision if available, sanitized error and relevant time. Do not attempt to maintain or restart the cluster service yourself.

Administrators manage the Skills Library separately; see the [Skills Administrator Guide](SKILLS-ADMIN-GUIDE.md) if you operate HAAI.
