#!/usr/bin/env bash
set -euo pipefail

# SKILLS-04 verification: the Skills-04 suite (independence with RAG modules
# blocked, packaging/lock reproducibility with a fresh locked environment,
# two-bundle portability) followed by the complete accumulated Skills chain
# (SKILLS-03 → SKILLS-02 → SKILLS-01) and the RAG-01 environment smoke with
# dependency check. The complete RAG regression chain is added by prace-job.sh.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMPL_DIR="${1:-$(cd "$SCRIPT_DIR/../.." && pwd)/implementation}"
VENV_PY="${HAAI_PYTHON:-$IMPL_DIR/.venv/bin/python}"

if [ ! -x "$VENV_PY" ]; then
    echo "missing $VENV_PY; run implementation/setup-env.sh first (or set HAAI_PYTHON)" >&2
    exit 1
fi

REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
export PATH="$HOME/.local/bin:$PATH"

echo "=== SKILLS-04 suite ==="
cd "$SCRIPT_DIR"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v

echo "=== complete accumulated Skills chain (SKILLS-03 → SKILLS-02 → SKILLS-01) ==="
bash "$REPO_ROOT/testing/skills03/run_tests.sh" "$IMPL_DIR"

echo "=== RAG-01 environment smoke / dependency consistency (both entry points) ==="
cd "$REPO_ROOT"
"$VENV_PY" testing/rag01/smoke_env.py
if command -v uv >/dev/null 2>&1; then
    uv pip check --python "$VENV_PY"
else
    echo "uv not found on PATH; skipped uv pip check"
fi
