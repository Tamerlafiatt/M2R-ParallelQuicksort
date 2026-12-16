#!/bin/bash
#SBATCH --job-name=qs-latency
#SBATCH --partition=compute
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=8G
#SBATCH --time=04:00:00
#SBATCH --output=qs-latency-%j.out
#SBATCH --error=qs-latency-%j.err

set -euo pipefail

cd "${SLURM_SUBMIT_DIR}"

module load gcc/12.2.0

mkdir -p results

echo "===== QUICKSORT LATENCY STUDY ====="
echo "Job ID: ${SLURM_JOB_ID}"
echo "Node: $(hostname)"
echo "Allocated CPUs: ${SLURM_CPUS_PER_TASK}"
echo "Start: $(date)"
gcc --version | head -n 1

python3 experiments/runner.py \
    --mode latency \
    --output "results/latency_${SLURM_JOB_ID}.csv"

python3 experiments/analyze.py \
    "results/latency_${SLURM_JOB_ID}.csv" \
    --output "results/latency_summary_${SLURM_JOB_ID}.csv"

echo "===== EXPERIMENT FINISHED ====="
echo "End: $(date)"

