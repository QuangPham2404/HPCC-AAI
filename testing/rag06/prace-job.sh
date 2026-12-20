#!/bin/bash
#SBATCH --job-name=haai-rag06
#SBATCH -p cpu
#SBATCH -c 4
#SBATCH -t 60
#SBATCH --mem=8G
#SBATCH -o rag06-job.out

# RAG-06 PRACE verification: the full RAG-06 dashboard suite (config
# integration, seven-alert accuracy with deterministic clocks, inventory
# accuracy, read-only preservation with forbidden-call instrumentation and
# content fingerprints, refresh/caching efficiency, real dashboard/serve
# subprocess lifecycle and two-instance isolation, packaged-asset check)
# plus the RAG-05..02 regression suites and the RAG-01 smoke, on a bounded
# CPU job. Requires the MiniLM model cache (~/.cache/chroma) warmed on the
# login pod. Submit from the root of the synced test tree:
#   sbatch -A <project> testing/rag06/prace-job.sh

set -e
REPO_DIR="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
cd "$REPO_DIR"

echo "=== state stamp ==="
cat .haai-state 2>/dev/null || echo "(no state stamp)"
echo "=== host: $(hostname) ==="
echo "=== run RAG-06 + RAG-05..02 suites + RAG-01 smoke ==="
bash testing/rag06/run_tests.sh
STATUS=$?
echo "=== suite exit status: $STATUS ==="
exit $STATUS
