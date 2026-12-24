#!/usr/bin/env bash
set -euo pipefail

# SKILLS-02 verification: the Skills-02 suite (registry, catalogue,
# publication lifecycle, failure injection, real-process coordination,
# read-only core path, CLI) plus the SKILLS-01 regression suite. The
# coordination tests spawn independent interpreter processes that contend
# for the instance lock on the real filesystem this script runs on.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMPL_DIR="${1:-$(cd "$SCRIPT_DIR/../.." && pwd)/implementation}"
VENV_PY="${HAAI_PYTHON:-$IMPL_DIR/.venv/bin/python}"

if [ ! -x "$VENV_PY" ]; then
    echo "missing $VENV_PY; run implementation/setup-env.sh first (or set HAAI_PYTHON)" >&2
    exit 1
fi

REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

echo "=== filesystem of the test area ($(cd "$SCRIPT_DIR/../.." && pwd)) ==="
df -T "$REPO_ROOT" | tail -n +1
stat -f -c 'fs type: %T' "$REPO_ROOT" || true

echo "=== SKILLS-02 suite ==="
cd "$SCRIPT_DIR"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v

echo "=== SKILLS-01 regression suite ==="
cd "$REPO_ROOT/testing/skills01"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v
