# Implementation

Implementation work for the HAAI shared foundation (Layer 1), the support harness and the researcher-support assistant (PLAN.md, Weeks 2–3).

Authoritative documents remain [IDEA.md](../IDEA.md) (product concept) and [PLAN.md](../PLAN.md). The detailed codebase layout is decided during RAG-02; this directory currently holds only the RAG-01 environment specification.

## RAG-01 — Python environment

Shared, user-level dependency environment for the RAG PoC 1 baseline stack, selected through PRACE login-pod testing (see [TASK/RAG-01.md](../TASK/RAG-01.md)):

- **Manager:** [uv](https://docs.astral.sh/uv/) (single static binary; installs into `~/.local/bin`, no privileges needed).
- **Interpreter:** uv-managed CPython 3.12 (`~/.local/share/uv/python/`), created natively on each host. The system Python on the PRACE login pod (3.9) cannot run the baseline: the MCP SDK has no installable distribution for it.
- **Dependencies** (`pyproject.toml`, exact resolution in `uv.lock`): `chromadb` 1.5.5 and `langchain-community` 0.4.1 (the AMD reference pins), `langchain-text-splitters` (splitting), `mcp` `>=1,<2` (official Python MCP SDK with the design's FastMCP API — mcp 2.x renamed `FastMCP` to `MCPServer`, so the v1 line is pinned deliberately).

### Setup (clean checkout, per host)

Prerequisites: `curl`, outbound HTTPS to `astral.sh`, PyPI and GitHub (uv's Python builds download from GitHub releases). No sudo, no system changes.

```bash
bash implementation/setup-env.sh
```

This bootstraps uv if missing, installs the managed CPython 3.12 if missing, and creates/updates `implementation/.venv` exactly from `uv.lock` (`uv sync --locked`; it fails rather than silently resolving differently). Verified on local WSL and on the PRACE login pod; environments are always created natively on the host — never copy `implementation/.venv` between hosts.

### Recreate from scratch

```bash
rm -rf implementation/.venv
bash implementation/setup-env.sh
```

### Verify

```bash
bash testing/rag01/run_smoke.sh          # imports, APIs, versions, uv pip check
```

`testing/rag01/smoke-job.sh` runs the same check as a bounded Slurm job. The script itself requests the `debug` partition, **2 CPUs**, 4 GiB and a 10-minute limit (2 CPUs because the cluster caps job memory at ~2346 MiB per CPU, so a 4 GiB request needs `-c 2`), so submission from the repository root only needs the project account: `sbatch -A <project> testing/rag01/smoke-job.sh`.

### Add or update a dependency

```bash
cd implementation/
uv lock --upgrade-package <name>     # or edit pyproject.toml, then: uv lock
uv sync --locked
bash ../testing/rag01/run_smoke.sh
```

Commit `pyproject.toml` and `uv.lock` together. Both hosts recreate with `setup-env.sh`; `uv sync --locked` verifies the lock still matches the specification.

### Excluded from version control

`implementation/.gitignore` covers `.venv/`, `__pycache__/` and `*.pyc`. uv's interpreter installs and caches live outside the repository (`~/.local/share/uv`, `~/.cache/uv`) and are never committed. Sanitized verification evidence is kept under `testing/rag01/evidence/`.
