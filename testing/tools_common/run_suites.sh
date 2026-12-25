#!/usr/bin/env bash
set -uo pipefail

# Run Tools suites, then the environment smoke and dependency check:
#
#   run_suites.sh tools02 tools01
#
# Test classes are independent (own temporary bundles and ports) and run as
# separate processes, at most TOOLS_TEST_JOBS (default 4) at a time. Every
# suite's class list is taken from unittest discovery, and the number of tests
# that ran is compared with it. HAAI_PYTHON selects another environment.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export VENV_PY="${HAAI_PYTHON:-$REPO_ROOT/implementation/.venv/bin/python}"
[ -x "$VENV_PY" ] || { echo "missing $VENV_PY; run implementation/setup-env.sh first (or set HAAI_PYTHON)" >&2; exit 1; }
export LOGS="$(mktemp -d)"
trap 'rm -rf "$LOGS"' EXIT
STATUS=0

for suite in "$@"; do
    (cd "$REPO_ROOT/testing/$suite" && "$VENV_PY" - "$REPO_ROOT/testing/$suite" <<'PY'
import collections, sys, unittest
def cases(node):
    for item in node:
        yield from cases(item) if isinstance(item, unittest.TestSuite) else [item]
found = collections.Counter(type(t).__module__ + "." + type(t).__qualname__ for t in cases(unittest.defaultTestLoader.discover(".", "test_*.py")))
for name, count in found.items():
    print(sys.argv[1], name, count)
PY
    ) || STATUS=1
done > "$LOGS/plan"

run_class() {
    cd "$1" && "$VENV_PY" -m unittest -v "$2" > "$LOGS/$2.log" 2>&1
    echo $? > "$LOGS/$2.status"
}
export -f run_class
xargs -P "${TOOLS_TEST_JOBS:-4}" -L 1 bash -c 'run_class "$0" "$1"' < "$LOGS/plan"

for suite in "$@"; do
    echo "=== $suite suite ==="
    EXPECTED=0; RAN=0; FAILED=0
    while read -r _ name count; do
        cat "$LOGS/$name.log"
        EXPECTED=$((EXPECTED + count))
        RAN=$((RAN + $(sed -n 's/^Ran \([0-9]*\) tests\{0,1\} in.*/\1/p' "$LOGS/$name.log" | tail -1)))
        [ "$(cat "$LOGS/$name.status")" = 0 ] || FAILED=$((FAILED + 1))
    done < <(grep "/testing/$suite " "$LOGS/plan")
    echo "SUITE $suite: ran $RAN of $EXPECTED tests, $FAILED failed class(es)"
    [ "$FAILED" -eq 0 ] && [ "$RAN" -eq "$EXPECTED" ] && [ "$RAN" -gt 0 ] || STATUS=1
done
echo "=== environment smoke / dependency consistency ==="
cd "$REPO_ROOT"
"$VENV_PY" testing/rag01/smoke_env.py || STATUS=1
export PATH="$HOME/.local/bin:$PATH"
uv pip check --python "$VENV_PY" || STATUS=1
exit "$STATUS"
