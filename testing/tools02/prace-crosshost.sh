#!/usr/bin/env bash
# Cross-host admission/withdrawal check on one NFS-backed bundle, login pod <->
# compute node, both ordering directions. Holders are simulated calls. Every
# step is bounded; only processes and jobs started here are stopped.
# Run on the login pod from the synced tree root:
#
#   bash testing/tools02/prace-crosshost.sh <project-account>
set -u
ACCOUNT="${1:?project account required}"
PY="$PWD/implementation/.venv/bin/python"
CLI="$PWD/implementation/.venv/bin/haai-tools"
HOLDER="$PWD/testing/tools_common/holder.py"
B="$PWD/crosshost"
FAILURES=0
check() { if [ "$2" -eq 0 ]; then echo "PASS  $1"; else echo "FAIL  $1"; FAILURES=$((FAILURES + 1)); fi; }
state() { "$PY" -c "import json;print(json.load(open('$B/registry.json'))['tools']['$1']['state'])"; }
wait_for() { for _ in $(seq 1 300); do grep -q "$2" "$1" 2>/dev/null && return 0; sleep 0.2; done; return 1; }
remote() { srun -A "$ACCOUNT" -p debug -n 1 -c 1 -t 3 --mem=1G "$@"; }

rm -rf "$B" crosshost-*.out
(cd testing && "$PY" -c "
from tools_common.fixtures import *
b = make_bundle('$B', {'limits': {'drain_wait_seconds': 90}})
make_tool(b); make_tool(b, 'echo-json', ECHO_SH, runtime='bash', schema=EMPTY)")
echo "=== cross-host admission/withdrawal $(date -u +%FT%TZ) — login pod $(hostname), $(df -T "$B" | awk 'NR==2{print $2}') — stamp $(cat .haai-state) ==="
"$CLI" publish --bundle "$B" calculate-sum > /dev/null && "$CLI" publish --bundle "$B" echo-json > /dev/null; check "two tools published on the login pod" $?

echo "--- 1. call held on the compute node, withdrawal on the login pod ---"
remote "$PY" "$HOLDER" hold-file "$B" calculate-sum "$B/release-1" 100 > crosshost-1.out 2>&1 &
JOB=$!
wait_for crosshost-1.out ADMITTED; check "admitted: $(head -1 crosshost-1.out | cut -d' ' -f1,3-)" $?
"$CLI" status --bundle "$B" --json | "$PY" -c "import json,sys;d=json.load(sys.stdin);print('      login pod sees:',d['executions'][0]['state'],'on',d['executions'][0]['host'])"
"$CLI" unpublish --bundle "$B" calculate-sum > crosshost-w1.out 2>&1 &
WITHDRAW=$!
sleep 3
[ "$(state calculate-sum)" = withdrawing ] && kill -0 $WITHDRAW; check "gate closed, withdrawal waits for the remote call" $?
"$PY" "$HOLDER" try "$B" calculate-sum | grep -q "REFUSED the tool is being withdrawn"; check "new call refused on the login pod" $?
remote "$PY" "$HOLDER" try "$B" calculate-sum 2>/dev/null | grep -q "REFUSED the tool is being withdrawn"; check "new call refused on the compute node" $?
remote "$PY" "$HOLDER" try "$B" echo-json 2>/dev/null | grep -q RELEASED; check "other tool available on the compute node" $?
touch "$B/release-1"; wait $JOB
grep -q "INTACT True" crosshost-1.out; check "snapshot intact until the remote call finished" $?
wait $WITHDRAW; check "withdrawal completed after the release: $(head -1 crosshost-w1.out)" $?
[ ! -e "$B/published/calculate-sum" ]; check "snapshot retired" $?

echo "--- 2. call held on the login pod, withdrawal on the compute node ---"
"$CLI" publish --bundle "$B" calculate-sum > /dev/null; check "republished" $?
"$PY" "$HOLDER" hold-file "$B" calculate-sum "$B/release-2" 100 > crosshost-2.out 2>&1 &
HELD=$!
wait_for crosshost-2.out ADMITTED; check "admitted on the login pod" $?
remote "$CLI" unpublish --bundle "$B" calculate-sum > crosshost-w2.out 2>&1 &
WITHDRAW=$!
for _ in $(seq 1 200); do [ "$(state calculate-sum)" = withdrawing ] && break; sleep 0.2; done
[ "$(state calculate-sum)" = withdrawing ] && kill -0 $WITHDRAW; check "gate closed by the compute node, withdrawal waits" $?
"$PY" "$HOLDER" try "$B" calculate-sum | grep -q REFUSED; check "new call refused on the login pod" $?
sleep 2; [ -d "$B/published/calculate-sum" ]; check "snapshot kept while the call is held" $?
touch "$B/release-2"; wait $HELD; grep -q "INTACT True" crosshost-2.out; check "snapshot intact until release" $?
wait $WITHDRAW; check "remote withdrawal completed" $?

echo "--- 3. crashed owner on the compute node: unknown here, provable there ---"
"$CLI" publish --bundle "$B" calculate-sum > /dev/null
remote bash -c "'$PY' '$HOLDER' hold-file '$B' calculate-sum '$B/never' 100 > '$B/crash.out' & p=\$!; until grep -q ADMITTED '$B/crash.out'; do sleep 0.1; done; kill -9 \$p; wait \$p; '$CLI' status --bundle '$B' | grep execution; exit 0" 2>/dev/null | grep -q ": idle"; check "crashed owner is proven idle on its own node" $?
HOSTNAME_REMOTE=$("$CLI" status --bundle "$B" --json | "$PY" -c "import json,sys;d=json.load(sys.stdin);e=d['executions'][0];print(e['host']);assert e['state']=='unknown'"); check "the same execution is unknown on the login pod" $?
printf 'limits: {drain_wait_seconds: 2}\n' > "$B/config.yaml"
"$CLI" unpublish --bundle "$B" calculate-sum > crosshost-w3.out 2>&1; [ $? -eq 1 ] && [ -d "$B/published/calculate-sum" ]; check "withdrawal stays closed and keeps the snapshot" $?
remote "$CLI" unpublish --bundle "$B" calculate-sum > crosshost-w4.out 2>&1; check "the same command on the owner's node completes it" $?

echo "--- 4. race: calls on the compute node, 8 withdraw/publish cycles on the login pod ---"
"$CLI" publish --bundle "$B" calculate-sum > /dev/null
remote "$PY" "$HOLDER" churn "$B" calculate-sum 400 > crosshost-churn.out 2>&1 &
CHURN=$!
sleep 4; CYCLES=0
printf 'limits: {drain_wait_seconds: 30}\n' > "$B/config.yaml"
for _ in $(seq 1 8); do "$CLI" unpublish --bundle "$B" calculate-sum > /dev/null && sleep 0.3 && "$CLI" publish --bundle "$B" calculate-sum > /dev/null && CYCLES=$((CYCLES + 1)); sleep 0.3; done
wait $CHURN; STATUS=$?
echo "      $(grep CHURN crosshost-churn.out); $CYCLES cycles"
[ $STATUS -eq 0 ] && [ $CYCLES -eq 8 ] && ! grep -q "admitted=0 " crosshost-churn.out && ! grep -q "refused=0 " crosshost-churn.out; check "no admitted call ever lost its snapshot" $?
"$CLI" status --bundle "$B" > crosshost-status.out; check "final status healthy" $?
rm -rf "$B" crosshost-*.out
echo "=== result: $FAILURES failure(s) ==="
[ "$FAILURES" -eq 0 ]
