#!/usr/bin/env bash
set -uo pipefail

# Run Tools suites concurrently (every suite uses its own temporary bundles
# and ports), then the environment smoke and dependency check:
#
#   run_suites.sh tools02 tools01
#
# HAAI_PYTHON selects another environment.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VENV_PY="${HAAI_PYTHON:-$REPO_ROOT/implementation/.venv/bin/python}"
[ -x "$VENV_PY" ] || { echo "missing $VENV_PY; run implementation/setup-env.sh first (or set HAAI_PYTHON)" >&2; exit 1; }
LOGS="$(mktemp -d)"
trap 'rm -rf "$LOGS"' EXIT
STATUS=0
declare -A PIDS
for suite in "$@"; do
    (cd "$REPO_ROOT/testing/$suite" && exec "$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v) > "$LOGS/$suite" 2>&1 &
    PIDS[$suite]=$!
done
for suite in "$@"; do
    wait "${PIDS[$suite]}" || STATUS=1
    echo "=== $suite suite ==="
    cat "$LOGS/$suite"
done
echo "=== environment smoke / dependency consistency ==="
cd "$REPO_ROOT"
"$VENV_PY" testing/rag01/smoke_env.py || STATUS=1
export PATH="$HOME/.local/bin:$PATH"
uv pip check --python "$VENV_PY" || STATUS=1
exit "$STATUS"
