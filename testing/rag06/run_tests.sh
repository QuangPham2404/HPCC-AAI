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

echo "=== RAG-06 dashboard suite ==="
cd "$SCRIPT_DIR"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v

echo "=== RAG-05 + RAG-04 + RAG-03 + RAG-02 regression suites ==="
bash "$REPO_ROOT/testing/rag05/run_tests.sh"

echo "=== RAG-01 environment smoke / dependency consistency ==="
bash "$REPO_ROOT/testing/rag01/run_smoke.sh"
