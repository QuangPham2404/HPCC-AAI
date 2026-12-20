# HAAI RAG — Researcher Guide (PoC 1)

HAAI gives your AI agent access to the cluster's indexed documentation, so it can help you answer HPC questions and understand documented procedures. You do not need to install HAAI itself or manage its knowledge base.

## 1. Initial setup

You need:

- Authorized SSH access to the cluster.
- A working agent harness that supports remote MCP servers using Streamable HTTP. This guide uses OpenCode as the reference harness.
- The SSH destination, service port and MCP endpoint path supplied by your administrator.

The examples use the PRACE SSH alias `prace-login` and the default HAAI endpoint (port 8000, path `/mcp`). Replace these with the details provided for your cluster.

### 1.1 Connect to HAAI

On the workstation where your agent runs, open a terminal:

```bash
# Forward a local port to the HAAI service on the cluster.
ssh -N -L 127.0.0.1:8000:127.0.0.1:8000 prace-login
```

Keep this terminal open while using HAAI. It may show no output while the tunnel is active. The SSH destination must reach the host running the service, using the administrator-approved access path.

Your agent can now reach the remote service at `http://127.0.0.1:8000/mcp` through the SSH tunnel.

If local port 8000 is already in use, pick a free local port (for example, 8001) and change the **first** port in the forwarding command and the URL in the next step. Keep the remote port and endpoint path as supplied by your administrator.

### 1.2 Register the MCP server with OpenCode

In your existing OpenCode configuration, either the project's `opencode.json` or your user configuration at `~/.config/opencode/opencode.json` (Linux/WSL), add:

```json
{
  "mcp": {
    "haai-rag-prace": {
      "type": "remote",
      "url": "http://127.0.0.1:8000/mcp",
      "enabled": true
    }
  }
}
```

If you already have a configuration file, merge this entry into its existing `mcp` section instead of replacing the file. Save it and restart OpenCode.

For another compatible agent harness, register the same local forwarded URL as a remote Streamable HTTP MCP server using that harness's configuration instructions.

### 1.3 Verify your connection

With the SSH tunnel still running, use a second local terminal:

```bash
opencode mcp list
```

Confirm that `haai-rag-prace` is connected. Launch OpenCode normally from your project:

```bash
opencode
```

Ask the agent:

> Use the HAAI PRACE knowledge base (the retrieve_docs MCP tool) to find the instructions for requesting a GPU on this cluster. Show the source documents you used. If nothing relevant is found, tell me.

Use a question about a topic known to be covered in your cluster's documentation. A successful connection means the agent can discover the retrieval tool; the test question verifies that the agent actually uses it. Check the tool call/results and the relevance of the cited documents.

## 2. Daily usage

Once the server is registered, you do not need to edit the configuration every session.

1. Open the SSH tunnel (Section 1.1) and leave it running.
2. Launch your agent harness. Check that HAAI is connected if necessary.
3. Ask your HPC-related question. For cluster-specific guidance, ask the agent to consult HAAI and show its sources.
4. Review the answer and supporting documentation before acting.

Example prompts:

- "Using the PRACE knowledge base, how do I submit a GPU job?"
- "Consult the cluster documentation and explain the options for requesting memory."
- "Use HAAI to help me prepare a Slurm submission script for my job. Cite the relevant cluster documentation and flag anything you are assuming."

Close your agent and stop the local SSH tunnel with Ctrl+C when finished. This closes your connection, not the cluster's HAAI service.

If you use multiple clusters, register a separate MCP entry and local forwarding port for each authorized instance; ask the agent to consult the correct cluster's knowledge base.

## 3. Best practices and expectations

| Best practice | Why |
| --- | --- |
| Name the target cluster and provide relevant context about your task. | Helps the agent find appropriate guidance. |
| Explicitly ask the agent to consult HAAI. | A connected MCP server does not guarantee that the agent will use it for every question. |
| Ask for source references and check them. | Helps you verify the answer against the actual documentation. |
| Include relevant, sanitized error messages when troubleshooting. | Helps locate applicable documented procedures. |
| Review generated commands and scripts before running them. | The agent can misunderstand documentation or make incorrect assumptions. |
| Do not submit passwords, tokens, private keys or other sensitive information. | Use only information permitted by your cluster and agent-provider policies. |

### What to expect from PoC 1

| HAAI RAG can help with | HAAI RAG does not do |
| --- | --- |
| Finding indexed cluster policies, documentation and guides. | Inspect live cluster resource availability or job status. |
| Supporting explanations of documented workflows. | Run commands, submit jobs or perform administrative operations. |
| Helping the agent draft instructions or scripts using relevant documentation. | Automatically update documentation or guarantee that an answer is correct. |

These are the capabilities of the HAAI knowledge service, not the limits of your entire agent harness. Other tools in your agent may provide additional capabilities.

The knowledge base reflects the documents last indexed by the administrator. Information may be missing or outdated, and relevant documents are not always retrieved. If the agent cannot find a reliable source, ask it to say so; do not treat unsupported advice as cluster policy.

## 4. Troubleshooting

| Problem | What to do |
| --- | --- |
| SSH tunnel fails or local port is in use | Check your SSH access and destination. Choose an unused local port if needed and update the MCP URL accordingly. |
| MCP disconnected or connection refused | Ensure the tunnel is running, the MCP URL matches the forwarded port and endpoint path, and the server entry is enabled. Restart the harness after configuration changes. |
| Service remains unavailable | Ask the administrator to confirm the endpoint and whether HAAI is running or undergoing maintenance. |
| Agent does not consult HAAI | Explicitly ask it to use the HAAI retrieval tool and show the source documents. |
| No useful information is retrieved | Rephrase the question, identify the target cluster and provide more relevant context. Contact the administrator if documentation appears missing. |
| Answer conflicts with current cluster guidance | Verify against the official documentation or administrator. Report the source and the discrepancy. |

When reporting a problem, include the cluster name, sanitized error message, relevant time and the question you asked. Do not try to restart or maintain the cluster service yourself.

Administrators manage the service and its documents separately; see the [Administrator Guide](ADMIN-GUIDE.md) if you are responsible for operating HAAI.
