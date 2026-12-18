#!/bin/bash
#SBATCH --job-name=haai-rag01-smoke
#SBATCH -p debug
#SBATCH -t 10
#SBATCH --mem=4G
#SBATCH -o smoke-job.out

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bash "$SCRIPT_DIR/run_smoke.sh" "$(cd "$SCRIPT_DIR/../.." && pwd)/implementation"
