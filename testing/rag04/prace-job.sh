#!/bin/bash
#SBATCH --job-name=haai-rag04
#SBATCH -p debug
#SBATCH -c 2
#SBATCH -t 30
#SBATCH --mem=4G
#SBATCH -o rag04-job.out

# RAG-04 PRACE verification: retrieval suite plus RAG-03/RAG-02 regressions
# on a bounded CPU job (build -> search -> sync -> search, independent
# instances, fresh-process reopen all included in the suite).
# Submit from the root of the synced test tree:
#   sbatch -A <project> testing/rag04/prace-job.sh

set -e
REPO_DIR="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
cd "$REPO_DIR"

echo "=== state stamp ==="
cat .haai-state 2>/dev/null || echo "(no state stamp)"
echo "=== host: $(hostname) ==="
echo "=== run RAG-04 + RAG-03 + RAG-02 suites ==="
bash testing/rag04/run_tests.sh
STATUS=$?
echo "=== suite exit status: $STATUS ==="
exit $STATUS
