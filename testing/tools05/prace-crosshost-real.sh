#!/usr/bin/env bash
# Cross-host check with a real running tool: an executor on a compute node runs
# it while the login pod observes, is refused as a second executor and withdraws
# the tool. Bounded; stops only what it started. Run from the tree root:
#
#   bash testing/tools05/prace-crosshost-real.sh <project-account>
set -u
ACCOUNT="${1:?project account required}"
BIN="$PWD/implementation/.venv/bin"
B="$PWD/crosshost-real"
OUT="$PWD/crosshost-real.out"
FAILURES=0
check() { if [ "$2" -eq 0 ]; then echo "PASS  $1"; else echo "FAIL  $1"; FAILURES=$((FAILURES + 1)); fi; }
state() { "$BIN/python" -c "import json;print(json.load(open('$B/registry.json'))['tools']['host-pause']['state'])"; }

rm -rf "$B" "$OUT"
(cd testing && "$BIN/python" -c "
from tools_common.fixtures import *
b = make_bundle('$B', {'limits': {'drain_wait_seconds': 60}})
make_tool(b, 'host-pause', 'printf started > \"$B/started\"\nsleep 9\nprintf \'\"%s\"\\\\n\' \"\$(hostname)\"\n', runtime='bash', schema=EMPTY, timeout_seconds=10)")
echo "=== real tool across hosts $(date -u +%FT%TZ) — login pod $(hostname) — stamp $(cat .haai-state) ==="
"$BIN/haai-tools" publish --bundle "$B" host-pause > /dev/null; check "published on the login pod" $?
echo '{"tool": "host_pause", "arguments": {}}' > "$B/request"
srun -A "$ACCOUNT" -p debug -n 1 -c 1 -t 2 --mem=1G bash -c "'$BIN/python' '$PWD/testing/tools_common/executor_host.py' '$B' < '$B/request'" > "$OUT" 2>&1 &
JOB=$!
for _ in $(seq 1 200); do cat "$B/started" > /dev/null 2>&1 && break; sleep 0.2; done
[ -s "$B/started" ]; check "the tool runs on the compute node" $?
"$BIN/haai-tools" status --bundle "$B" | grep -E "service  |execution  " | sed 's/^/     /'
"$BIN/haai-tools" status --bundle "$B" | grep -q "service    : elsewhere"; check "status names the other host instead of guessing" $?
timeout 20 "$BIN/haai-tools" serve --bundle "$B" 2>&1 | grep -q "another service already executes"; check "a second executor on the login pod is refused" $?
"$BIN/haai-tools" unpublish --bundle "$B" host-pause > "$B/withdraw" 2>&1 &
WITHDRAW=$!
for _ in $(seq 1 50); do [ "$(state)" = withdrawing ] && break; sleep 0.1; done
[ "$(state)" = withdrawing ] && kill -0 $WITHDRAW && [ -d "$B/published/host-pause" ]; check "closed, waiting, snapshot kept" $?
wait $WITHDRAW; check "withdrawal completed: $(head -1 "$B/withdraw")" $?
[ ! -e "$B/published/host-pause" ]; check "snapshot retired" $?
wait $JOB
grep -q '"value"' "$OUT"; check "the remote call returned its result: $(grep value "$OUT" | cut -c1-40)" $?
"$BIN/haai-tools" status --bundle "$B" > /dev/null; check "final status healthy" $?
rm -rf "$B" "$OUT"
echo "=== result: $FAILURES failure(s) ==="
[ "$FAILURES" -eq 0 ]
