#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMPL_DIR="${1:-$(cd "$SCRIPT_DIR/../.." && pwd)/implementation}"
VENV_PY="$IMPL_DIR/.venv/bin/python"

if [ ! -x "$VENV_PY" ]; then
    echo "missing $VENV_PY; run implementation/setup-env.sh first" >&2
    exit 1
fi

"$VENV_PY" "$SCRIPT_DIR/smoke_env.py"

export PATH="$HOME/.local/bin:$PATH"
if command -v uv >/dev/null 2>&1; then
    uv pip check --python "$VENV_PY"
else
    echo "uv not found on PATH; skipped uv pip check"
fi
