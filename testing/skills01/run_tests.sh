#!/usr/bin/env bash
set -euo pipefail

# SKILLS-01 verification: the Skills-01 suite (configuration, discovery,
# frontmatter, package validation, references, CLI/entry point) plus the
# RAG-01 environment smoke and dependency consistency check, which exercises
# both console scripts (haai-rag and haai-skills) installed from the shared
# locked environment. The complete RAG regression chain is run by
# prace-job.sh (PRACE) and by the SKILLS-04 final verification.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMPL_DIR="${1:-$(cd "$SCRIPT_DIR/../.." && pwd)/implementation}"
VENV_PY="${HAAI_PYTHON:-$IMPL_DIR/.venv/bin/python}"

if [ ! -x "$VENV_PY" ]; then
    echo "missing $VENV_PY; run implementation/setup-env.sh first (or set HAAI_PYTHON)" >&2
    exit 1
fi

REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

echo "=== SKILLS-01 suite ==="
cd "$SCRIPT_DIR"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v

echo "=== RAG-01 environment smoke / dependency consistency (both entry points) ==="
cd "$REPO_ROOT"
"$VENV_PY" testing/rag01/smoke_env.py
export PATH="$HOME/.local/bin:$PATH"
if command -v uv >/dev/null 2>&1; then
    uv pip check --python "$VENV_PY"
else
    echo "uv not found on PATH; skipped uv pip check"
fi
