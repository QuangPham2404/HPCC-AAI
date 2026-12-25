#!/bin/bash
#SBATCH --job-name=haai-tools
#SBATCH -p cpu
#SBATCH -c 4
#SBATCH -t 45
#SBATCH --mem=8G
#SBATCH -o tools-suites-%a.out

# Bounded PRACE verification of one exact-commit tree and its own locked
# environment, as independent array tasks:
#   0    accumulated Tools suites (synthetic bundles on the NFS-backed home)
#   1    complete Skills chain
#   2-6  accepted RAG suites RAG-02 ... RAG-06
# Submit from the root of the synced test tree, for example:
#   sbatch -A <project> --array=0-6 testing/tools_common/prace-suites.sh tools01

set -u
SUITE="${1:?newest Tools suite directory, e.g. tools01}"
REPO_DIR="${SLURM_SUBMIT_DIR:?submit with sbatch}"
cd "$REPO_DIR"
export PATH="$HOME/.local/bin:$PATH"
echo "=== task $SLURM_ARRAY_TASK_ID on $(hostname) — stamp $(cat .haai-state) ==="
mkdir -p "$REPO_DIR/tmp"
case "$SLURM_ARRAY_TASK_ID" in
0)
    df -T . | tail -n +1
    TMPDIR="$REPO_DIR/tmp" bash "testing/$SUITE/run_tests.sh"
    ;;
1)
    TMPDIR="$REPO_DIR/tmp" bash testing/skills04_fix/run_tests.sh
    ;;
*)
    RAG="rag0$SLURM_ARRAY_TASK_ID"
    echo "=== $RAG suite ==="
    (cd "testing/$RAG" && "$REPO_DIR/implementation/.venv/bin/python" -m unittest discover -s . -p 'test_*.py' -v)
    ;;
esac
STATUS=$?
echo "=== task $SLURM_ARRAY_TASK_ID exit status: $STATUS ==="
exit "$STATUS"
