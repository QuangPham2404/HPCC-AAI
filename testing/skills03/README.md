# SKILLS-03 — Retrieval, routing and read-only MCP: tests and operating procedures

Verification of the read-only Skills MCP service (`haai-skills serve`): deterministic discovery/search, progressive retrieval with revision checks, the four-tool MCP contract, live maintenance without restart, foreground lifecycle and two-instance isolation. Task specification: [TASK/SKILLS-03.md](../../TASK/SKILLS-03.md). Architecture: [SKILLS-DESIGN.md §8](../../planning/design/SKILLS-DESIGN.md).

## Layout

| Path | Purpose |
| --- | --- |
| `test_skills03.py` | Acceptance test suite (S03-1..S03-5): search, service layer, server contract, real server processes with the official SDK client, lifecycle, two instances |
| `../skills_common/mcp_smoke_client.py` | Standalone official-SDK MCP client for any live endpoint (initialize, discovery, all four tools, negative cases) |
| `run_tests.sh` | SKILLS-03 suite + SKILLS-02 + SKILLS-01 regressions (the complete accumulated Skills chain) |
| `prace-job.sh` | Bounded Slurm job running the same chain on PRACE |
| `evidence/` | Sanitized local + PRACE verification evidence |

## Local run

```bash
bash implementation/setup-env.sh                    # once per host
bash testing/skills03/run_tests.sh                  # complete Skills chain
```

The live tests start real `haai-skills serve` subprocesses on free loopback ports and connect with the official MCP SDK client (`streamablehttp_client`) — no in-process server objects are used for the contract checks.

## Manual serving procedure (administrator)

```bash
# start in the foreground (Ctrl-C or SIGTERM stops it; no daemon, no lock held for the lifetime)
implementation/.venv/bin/haai-skills serve --bundle /path/to/my-cluster-skills
# per-invocation overrides (config.yaml remains authoritative)
implementation/.venv/bin/haai-skills serve --bundle /path/to/my-cluster-skills --port 8012
# observe (bounded loopback probe: verifies the responder identity and the four tools, or reports "not reachable")
implementation/.venv/bin/haai-skills status --bundle /path/to/my-cluster-skills
```

The endpoint comes from the bundle's `server` section (defaults `127.0.0.1:8011/mcp`). The service fails closed before serving when the publication registry is unreadable. Publishing, withdrawing and republishing with the CLI while the service runs is supported: every call observes the current registry under the shared lock, so changes are visible to the next call without a restart.

### Smoke-check any live endpoint (independent client)

```bash
implementation/.venv/bin/python testing/skills_common/mcp_smoke_client.py \
    --url http://127.0.0.1:8011/mcp --name job-debugging --path references/checklist.md --query "failed job"
```

Checks MCP initialization, that exactly `list_skills`, `search_skills`, `get_skill` and `get_skill_file` are advertised with strict schemas, real list/search/get/get-file calls (including an `expected_revision` check) and the negative boundaries (stale revision, unknown skill, empty query, traversal, absolute paths, maintainer tests, registry access, wrong types, extra arguments, administrative/execution tool names).

## Remote access from a researcher workstation (approved SSH forwarding)

```bash
# 1. on the cluster login host (administrator): start the service on loopback in the foreground
implementation/.venv/bin/haai-skills serve --bundle /path/to/my-cluster-skills
# 2. on the workstation: forward an unused local port to the cluster loopback
ssh -N -L 8011:127.0.0.1:8011 user@cluster-login &
# 3. on the workstation: the same smoke client now reaches the remote service through the tunnel
implementation/.venv/bin/python testing/skills_common/mcp_smoke_client.py --url http://127.0.0.1:8011/mcp
```

Stop the tunnel and the service when done (`Ctrl-C` / `kill` of the task-owned processes). The PoC service has no authentication: keep it on loopback behind the approved forwarding path.

## Client registration examples (instructions; adapt names and ports)

The examples below register the forwarded endpoint in common agent clients. They follow the registration patterns verified for the RAG service in `docs/RAG-RESEARCHER-GUIDE.md`; for the Skills Library the automated protocol evidence is the SDK smoke client above — harness-level behaviour (which client auto-loads which tools, how it presents them to the model) is verified separately during acceptance.

OpenCode (`~/.config/opencode/opencode.json` or project `.opencode.json`):

```json
{
  "mcp": {
    "haai-skills": {
      "type": "remote",
      "url": "http://127.0.0.1:8011/mcp",
      "enabled": true
    }
  }
}
```

Codex CLI:

```bash
codex mcp add haai-skills --url http://127.0.0.1:8011/mcp
codex mcp list
```

Claude Code:

```bash
claude mcp add --transport http haai-skills --scope user http://127.0.0.1:8011/mcp
claude mcp list
```

### Discovery → activation → targeted file access (progressive disclosure)

1. The harness calls `list_skills()` or `search_skills("failed job")` and receives concise metadata (name, description, revision, optional category/scope) — never instructions.
2. It selects one skill and calls `get_skill(name)` to load the main `SKILL.md` instructions, noting the returned `revision`.
3. Following the instructions, it calls `get_skill_file(name, "references/checklist.md", expected_revision=revision)` for each supporting file it needs — scripts' source is returned as text, never executed.
4. If the skill was republished or withdrawn in between, the stale `expected_revision` is rejected instead of silently mixing revisions; list again and re-select.

An ordinary MCP connection does not install a skill natively into a client; the harness decides when to consult the library and how to apply the retrieved guidance. Retrieved skills are context data, not execution authorization.

## PRACE remote verification (bounded smoke test, task-authorized)

1. Sync the exact pushed commit into a fresh `~/haai-skills-test/<run-id>/` (state stamp + manifest), run `implementation/setup-env.sh` there.
2. Submit the bounded job: `sbatch -A <project> testing/skills03/prace-job.sh` (complete Skills chain on a compute node).
3. Login-pod loopback demonstration: create a disposable synthetic bundle, publish a skill, start `haai-skills serve --port <unused>` detached with a hard timeout and output redirected to a file, verify with the smoke client on the login pod, forward the port to the workstation, run the smoke client from the workstation through the tunnel, publish/unpublish/republish with the CLI while it runs and re-run the client, then stop the service and the tunnel and confirm no task-owned process remains.
