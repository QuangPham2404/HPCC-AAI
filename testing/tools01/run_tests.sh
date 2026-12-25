#!/usr/bin/env bash
set -euo pipefail

# TOOLS-01 verification: the Tools-01 suite (configuration, validation,
# identity, packaging) plus the environment smoke and dependency check. The
# RAG and Skills regression chains are separate array tasks in prace-suites.sh.
# HAAI_PYTHON selects another environment.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
VENV_PY="${HAAI_PYTHON:-$REPO_ROOT/implementation/.venv/bin/python}"
[ -x "$VENV_PY" ] || { echo "missing $VENV_PY; run implementation/setup-env.sh first (or set HAAI_PYTHON)" >&2; exit 1; }

echo "=== TOOLS-01 suite ==="
cd "$SCRIPT_DIR"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v

echo "=== environment smoke / dependency consistency ==="
cd "$REPO_ROOT"
"$VENV_PY" testing/rag01/smoke_env.py
export PATH="$HOME/.local/bin:$PATH"
uv pip check --python "$VENV_PY"
