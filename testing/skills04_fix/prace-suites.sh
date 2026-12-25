#!/bin/bash
#SBATCH --job-name=haai-skills04fu
#SBATCH -p cpu
#SBATCH -c 4
#SBATCH -t 45
#SBATCH --mem=8G
#SBATCH --array=0-5
#SBATCH -o skills04-followup-%a.out

# SKILLS-04-FIX follow-up PRACE verification: the same complete coverage as
# prace-job.sh, split into independent array tasks that run concurrently on
# one exact-commit tree and its locked environment:
#   0    complete Skills chain (reproduction scripts, all suites, smoke)
#   1-5  accepted RAG suites RAG-06 ... RAG-02 (RAG-02 task adds the smoke)
# Submit from the root of the synced test tree:
#   sbatch -A <project> testing/skills04_fix/prace-suites.sh

set -u
REPO_DIR="${SLURM_SUBMIT_DIR:?submit with sbatch}"
cd "$REPO_DIR"
export PATH="$HOME/.local/bin:$PATH"
echo "=== task $SLURM_ARRAY_TASK_ID on $(hostname) — stamp $(cat .haai-state) ==="
if [ "$SLURM_ARRAY_TASK_ID" -eq 0 ]; then
    df -T . | tail -n +1
    # Every synthetic Skills bundle lives on the NFS-backed home.
    mkdir -p "$REPO_DIR/tmp"
    TMPDIR="$REPO_DIR/tmp" bash testing/skills04_fix/run_tests.sh
    STATUS=$?
else
    SUITE="rag0$((7 - SLURM_ARRAY_TASK_ID))"
    echo "=== $SUITE suite ==="
    (cd "testing/$SUITE" && "$REPO_DIR/implementation/.venv/bin/python" -m unittest discover -s . -p 'test_*.py' -v)
    STATUS=$?
    if [ "$SUITE" = rag02 ]; then bash testing/rag01/run_smoke.sh || STATUS=1; fi
fi
echo "=== task $SLURM_ARRAY_TASK_ID exit status: $STATUS ==="
exit "$STATUS"
