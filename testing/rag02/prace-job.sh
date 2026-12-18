#!/bin/bash
#SBATCH --job-name=haai-rag02
#SBATCH -p debug
#SBATCH -c 2
#SBATCH -t 20
#SBATCH --mem=4G
#SBATCH -o rag02-job.out

# RAG-02 PRACE verification: run the full local suite on a bounded CPU job.
# Submit from the repository root of the synced test tree:
#   sbatch -A <project> testing/rag02/prace-job.sh

REPO_DIR="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
cd "$REPO_DIR"

echo "=== state stamp ==="
cat .haai-state 2>/dev/null || echo "(no state stamp)"
echo "=== host ==="
hostname
echo "=== run RAG-02 suite ==="
bash testing/rag02/run_tests.sh
STATUS=$?
echo "=== suite exit status: $STATUS ==="
exit $STATUS
