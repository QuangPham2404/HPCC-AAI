#!/usr/bin/env bash
# Cross-host coordination check on the PRACE test tree (run on the login pod
# from the synced tree root, inside the authorized Skills test workspace):
#
#   bash testing/skills02/prace-crosshost.sh <project-account> [bundle-dir]
#
# Direction 1: a lock holder on the login pod, contenders in short Slurm
# jobs on a compute node (both see the bundle through the same NFS mount).
# Direction 2: a holder inside a Slurm job, a contender on the login pod.
# Every step is bounded (debug partition, 1 CPU, <= 2 GiB, <= 3 minutes);
# only processes started by this script are stopped.
set -u
ACCOUNT="${1:?project account required}"
BUNDLE="${2:-$(pwd)/crosshost-bundle}"
PY=implementation/.venv/bin/python
HELPER=testing/skills_common/lock_helper.py

echo "=== cross-host lock check $(date -u +%FT%TZ) ==="
echo "host(login pod): $(hostname)  bundle: $BUNDLE"
df -T "$BUNDLE" 2>/dev/null | tail -1 || true

rm -rf "$BUNDLE"
"$PY" - "$BUNDLE" <<'EOF'
import sys
from pathlib import Path
sys.path.insert(0, "testing")
from skills_common.fixtures import make_bundle, make_skill
bundle = make_bundle(sys.argv[1])
make_skill(bundle / "skills", "job-debugging")
print("bundle ready")
EOF

job_try() {
    srun -A "$ACCOUNT" -p debug -c 1 -t 3 --mem=2G bash -c "cd '$PWD' && $PY $HELPER try '$BUNDLE' 15"
}

echo "--- direction 1: holder on the login pod, contender in a Slurm job ---"
setsid nohup $PY $HELPER hold "$BUNDLE" 150 exclusive > crosshost-holder.log 2>&1 < /dev/null &
HOLDER=$!
for _ in $(seq 1 50); do grep -q HELD crosshost-holder.log 2>/dev/null && break; sleep 0.2; done
echo "login-pod holder pid $HOLDER: $(cat crosshost-holder.log)"
echo "login-pod contender (same host): $($PY $HELPER try "$BUNDLE" 2)"
echo "compute-node contender while held:"; job_try; echo "exit status: $?"
kill "$HOLDER" 2>/dev/null; wait "$HOLDER" 2>/dev/null
sleep 1
echo "holder stopped; compute-node contender afterwards:"; job_try; echo "exit status: $?"

echo "--- direction 2: holder inside a Slurm job, contender on the login pod ---"
sbatch -A "$ACCOUNT" -p debug -c 1 -t 3 --mem=2G -o crosshost-job-holder.out -J haai-skills-xhost \
    --wrap="cd '$PWD' && $PY $HELPER hold '$BUNDLE' 90 exclusive"
JOB=$!
for _ in $(seq 1 150); do grep -q HELD crosshost-job-holder.out 2>/dev/null && break; sleep 1; done
echo "job $JOB holder: $(cat crosshost-job-holder.out 2>/dev/null)"
echo "login-pod contender while the job holds the lock: $($PY $HELPER try "$BUNDLE" 5)"
SCANCEL_OUT=$(scancel "$JOB" 2>&1); echo "job cancelled: ${SCANCEL_OUT:-ok}"
sleep 2
echo "login-pod contender after the job ended: $($PY $HELPER try "$BUNDLE" 10)"
echo "=== done $(date -u +%FT%TZ) ==="
