#!/usr/bin/env bash
set -euo pipefail

# SKILLS-03 verification: the Skills-03 suite (search, read-only service
# layer, MCP contract, live server processes with the official SDK client,
# live maintenance, lifecycle, two-instance isolation) plus the SKILLS-02
# and SKILLS-01 regression suites — i.e. the complete accumulated Skills
# chain. The live tests start real `haai-skills serve` subprocesses on free
# loopback ports.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMPL_DIR="${1:-$(cd "$SCRIPT_DIR/../.." && pwd)/implementation}"
VENV_PY="${HAAI_PYTHON:-$IMPL_DIR/.venv/bin/python}"

if [ ! -x "$VENV_PY" ]; then
    echo "missing $VENV_PY; run implementation/setup-env.sh first (or set HAAI_PYTHON)" >&2
    exit 1
fi

REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

echo "=== SKILLS-03 suite ==="
cd "$SCRIPT_DIR"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v

echo "=== SKILLS-02 regression suite ==="
cd "$REPO_ROOT/testing/skills02"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v

echo "=== SKILLS-01 regression suite ==="
cd "$REPO_ROOT/testing/skills01"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v
