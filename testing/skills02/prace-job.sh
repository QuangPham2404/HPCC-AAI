#!/bin/bash
#SBATCH --job-name=haai-skills02
#SBATCH -p cpu
#SBATCH -c 4
#SBATCH -t 30
#SBATCH --mem=8G
#SBATCH -o skills02-job.out

# SKILLS-02 PRACE verification: the Skills-02 suite (including the
# real-process coordination, interrupted-operation and reader-consistency
# tests) and the SKILLS-01 regression suite, executed on a compute node
# against the NFS-backed user workspace. Records the filesystem type so the
# evidence states exactly which storage the locking checks exercised.
# Submit from the root of the synced test tree:
#   sbatch -A <project> testing/skills02/prace-job.sh

set -e
REPO_DIR="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
cd "$REPO_DIR"

echo "=== state stamp ==="
cat .haai-state 2>/dev/null || echo "(no state stamp)"
echo "=== host: $(hostname) ==="
echo "=== mount of the test tree ==="
df -T . | tail -n +1
mount | grep " $(df --output=target . | tail -1) " || true
echo "=== run SKILLS-02 suite + SKILLS-01 regression ==="
bash testing/skills02/run_tests.sh
STATUS=$?
echo "=== suite exit status: $STATUS ==="
exit $STATUS
