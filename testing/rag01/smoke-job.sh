#!/bin/bash
#SBATCH --job-name=haai-rag01-smoke
#SBATCH -p debug
#SBATCH -c 2
#SBATCH -t 10
#SBATCH --mem=4G
#SBATCH -o smoke-job.out

if [ -n "${SLURM_SUBMIT_DIR:-}" ]; then
    REPO_DIR="$SLURM_SUBMIT_DIR"
else
    REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
fi
bash "$REPO_DIR/testing/rag01/run_smoke.sh" "$REPO_DIR/implementation"
