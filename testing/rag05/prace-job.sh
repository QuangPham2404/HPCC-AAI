#!/bin/bash
#SBATCH --job-name=haai-rag05
#SBATCH -p cpu
#SBATCH -c 4
#SBATCH -t 60
#SBATCH --mem=8G
#SBATCH -o rag05-job.out

# RAG-05 PRACE verification: the full RAG-05 suite (service configuration,
# lock coordination, readiness validation, live MCP server + independent
# client over Streamable HTTP on loopback, lifecycle and two-instance
# isolation) plus the RAG-04/03/02 regression suites, on a bounded CPU job.
# The live MCP tests start many short-lived server subprocesses; 4 CPUs and
# a 60-minute bound keep the run well inside the cpu partition's limit
# (a 2-CPU/30-minute debug attempt in job 3128 was too tight).
# Submit from the root of the synced test tree:
#   sbatch -A <project> testing/rag05/prace-job.sh

set -e
REPO_DIR="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
cd "$REPO_DIR"

echo "=== state stamp ==="
cat .haai-state 2>/dev/null || echo "(no state stamp)"
echo "=== host: $(hostname) ==="
echo "=== run RAG-05 + RAG-04 + RAG-03 + RAG-02 suites ==="
bash testing/rag05/run_tests.sh
STATUS=$?
echo "=== suite exit status: $STATUS ==="
exit $STATUS
