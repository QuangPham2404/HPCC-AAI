#!/usr/bin/env bash
set -euo pipefail

# SKILLS-04-FIX verification: the F1–F3 and G1–G3 reproduction scripts (must report "not
# reproduced"), the regression suite and then the complete accumulated Skills
# chain (SKILLS-04 → SKILLS-01 + environment smoke). The RAG regression chain
# is added by prace-job.sh. HAAI_PYTHON selects another environment.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
IMPL_DIR="${1:-$REPO_ROOT/implementation}"
VENV_PY="${HAAI_PYTHON:-$IMPL_DIR/.venv/bin/python}"

if [ ! -x "$VENV_PY" ]; then
    echo "missing $VENV_PY; run implementation/setup-env.sh first (or set HAAI_PYTHON)" >&2
    exit 1
fi

echo "=== reproduction scripts (F1–F3, follow-up G1–G3) ==="
"$VENV_PY" "$SCRIPT_DIR/reproduce.py"
"$VENV_PY" "$SCRIPT_DIR/reproduce_followup.py"

echo "=== SKILLS-04-FIX regression suite ==="
cd "$SCRIPT_DIR"
"$VENV_PY" -m unittest discover -s . -p 'test_*.py' -v

echo "=== complete accumulated Skills chain ==="
bash "$REPO_ROOT/testing/skills04/run_tests.sh" "$IMPL_DIR"
