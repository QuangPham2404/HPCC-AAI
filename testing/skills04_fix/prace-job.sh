#!/bin/bash
#SBATCH --job-name=haai-skills04fix
#SBATCH -p cpu
#SBATCH -c 4
#SBATCH -t 90
#SBATCH --mem=8G
#SBATCH -o skills04-fix-job.out

# SKILLS-04-FIX PRACE verification: the F1–F3 suite and complete Skills chain (SKILLS-04 →
# SKILLS-03 → SKILLS-02 → SKILLS-01, including a fresh `uv sync --locked`
# reproducibility check) and the complete accepted RAG regression chain
# (RAG-06 → RAG-05 → RAG-04 → RAG-03 → RAG-02 + smoke) in one bounded CPU
# job on the exact-commit tree, proving that the Skills Library and the
# accepted RAG baseline coexist in the same locked environment.
# Submit from the root of the synced test tree:
#   sbatch -A <project> testing/skills04_fix/prace-job.sh

set -u
REPO_DIR="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
cd "$REPO_DIR"
export PATH="$HOME/.local/bin:$PATH"

echo "=== state stamp ==="
cat .haai-state 2>/dev/null || echo "(no state stamp)"
echo "=== host: $(hostname) ==="
df -T . /tmp | tail -n +1
echo "=== environment ==="
uv --version
implementation/.venv/bin/python --version
implementation/.venv/bin/haai-skills --version
implementation/.venv/bin/haai-rag --version
echo "=== Skills chain: SKILLS-04-FIX + SKILLS-04 + SKILLS-03 + SKILLS-02 + SKILLS-01 + smoke ==="
# Every synthetic bundle lives on the NFS-backed home, not on node-local /tmp.
mkdir -p "$REPO_DIR/tmp"
TMPDIR="$REPO_DIR/tmp" bash testing/skills04_fix/run_tests.sh
SKILLS_STATUS=$?
echo "=== Skills chain exit status: $SKILLS_STATUS ==="
echo "=== complete RAG regression chain (RAG-06 → RAG-05 → RAG-04 → RAG-03 → RAG-02 + smoke) ==="
bash testing/rag06/run_tests.sh > rag-chain.log 2>&1
RAG_STATUS=$?
grep -E "^Ran |^OK|^FAILED|=== " rag-chain.log || true
echo "=== RAG chain exit status: $RAG_STATUS ==="
if [ "$SKILLS_STATUS" -ne 0 ] || [ "$RAG_STATUS" -ne 0 ]; then
    exit 1
fi
exit 0
