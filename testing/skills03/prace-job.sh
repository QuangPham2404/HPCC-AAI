#!/bin/bash
#SBATCH --job-name=haai-skills03
#SBATCH -p cpu
#SBATCH -c 4
#SBATCH -t 30
#SBATCH --mem=8G
#SBATCH -o skills03-job.out

# SKILLS-03 PRACE verification: the complete accumulated Skills test chain
# (SKILLS-03 + SKILLS-02 + SKILLS-01) on a compute node against the
# NFS-backed user workspace, including real `haai-skills serve` subprocesses
# and official-SDK clients over loopback. The login-pod loopback service
# demonstration with an SSH tunnel from the developer workstation is a
# separate bounded manual procedure (testing/skills03/README.md).
# Submit from the root of the synced test tree:
#   sbatch -A <project> testing/skills03/prace-job.sh

set -e
REPO_DIR="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
cd "$REPO_DIR"

echo "=== state stamp ==="
cat .haai-state 2>/dev/null || echo "(no state stamp)"
echo "=== host: $(hostname) ==="
df -T . | tail -n +1
echo "=== run SKILLS-03 + SKILLS-02 + SKILLS-01 suites ==="
bash testing/skills03/run_tests.sh
STATUS=$?
echo "=== suite exit status: $STATUS ==="
exit $STATUS
