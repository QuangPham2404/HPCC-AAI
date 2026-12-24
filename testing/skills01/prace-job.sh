#!/bin/bash
#SBATCH --job-name=haai-skills01
#SBATCH -p cpu
#SBATCH -c 4
#SBATCH -t 60
#SBATCH --mem=8G
#SBATCH -o skills01-job.out

# SKILLS-01 PRACE verification: the Skills-01 suite plus the RAG-01 smoke
# (run_tests.sh), followed by the complete accepted RAG regression chain
# (RAG-06 → RAG-05 → RAG-04 → RAG-03 → RAG-02 suites + smoke) to prove the
# additive packaging change preserves the RAG baseline in the same locked
# environment. Requires the MiniLM model cache (~/.cache/chroma) warmed on
# the login pod. Submit from the root of the synced test tree:
#   sbatch -A <project> testing/skills01/prace-job.sh

set -e
REPO_DIR="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
cd "$REPO_DIR"

echo "=== state stamp ==="
cat .haai-state 2>/dev/null || echo "(no state stamp)"
echo "=== host: $(hostname) ==="
echo "=== filesystem of the test tree ==="
df -T . | tail -n +1
echo "=== SKILLS-01 suite + RAG-01 smoke ==="
bash testing/skills01/run_tests.sh
STATUS=$?
echo "=== suite exit status: $STATUS ==="
echo "=== complete RAG regression chain (RAG-06 → RAG-05 → RAG-04 → RAG-03 → RAG-02 + smoke) ==="
bash testing/rag06/run_tests.sh > rag-chain.log 2>&1
RAG_STATUS=$?
grep -E "^Ran |^OK|^FAILED|=== " rag-chain.log || true
echo "=== RAG chain exit status: $RAG_STATUS ==="
if [ "$STATUS" -ne 0 ] || [ "$RAG_STATUS" -ne 0 ]; then
    exit 1
fi
exit 0
