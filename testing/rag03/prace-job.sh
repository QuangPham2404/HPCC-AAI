#!/bin/bash
#SBATCH --job-name=haai-rag03
#SBATCH -p debug
#SBATCH -c 2
#SBATCH -t 25
#SBATCH --mem=4G
#SBATCH -o rag03-job.out

# RAG-03 PRACE verification: run the RAG-03 suite plus the RAG-02 regression
# suite on a bounded CPU job. Submit from the root of the synced test tree:
#   sbatch -A <project> testing/rag03/prace-job.sh

set -e
REPO_DIR="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
cd "$REPO_DIR"

echo "=== state stamp ==="
cat .haai-state 2>/dev/null || echo "(no state stamp)"
echo "=== host: $(hostname) ==="
echo "=== run RAG-03 + RAG-02 suites ==="
bash testing/rag03/run_tests.sh
STATUS=$?
echo "=== suite exit status: $STATUS ==="
exit $STATUS
