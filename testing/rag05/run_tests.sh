#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMPL_DIR="${1:-$(cd "$SCRIPT_DIR/../.." && pwd)/implementation}"
VENV_PY="$IMPL_DIR/.venv/bin/python"

if [ ! -x "$VENV_PY" ]; then
    echo "missing $VENV_PY; run implementation/setup-env.sh first" >&2
    exit 1
fi

REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

echo "=== RAG-05 suite (incl. live MCP server/client protocol tests) ==="
cd "$SCRIPT_DIR"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v

echo "=== RAG-04 regression suite ==="
cd "$REPO_ROOT/testing/rag04"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v

echo "=== RAG-03 regression suite ==="
cd "$REPO_ROOT/testing/rag03"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v

echo "=== RAG-02 regression suite ==="
cd "$REPO_ROOT/testing/rag02"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v
