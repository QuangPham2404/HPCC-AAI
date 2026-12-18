# Cirrus Job Submission Guide

The scheduler on Cirrus is Slurm. All compute work runs through it, either as
batch jobs or interactive sessions.

## Submitting batch jobs

Submit batch jobs with `sbatch` and interactive sessions with `srun --pty bash`.
A batch script starts with `#SBATCH` directives:

```bash
#SBATCH --job-name=demo
#SBATCH --time=04:00:00
#SBATCH --mem=8G

python train.py
```

## Partitions and limits

The `batch` partition is the default queue and has a 48-hour walltime limit.
Short test jobs belong on the `debug` partition, which is limited to thirty
minutes. Every job must request memory explicitly with `--mem`, because jobs
without an explicit request can consume the whole node budget and be killed.

## Monitoring jobs

Use `squeue --me` to list your running and pending jobs. Once a job finishes,
`sacct -j <jobid>` reports its state, elapsed time and peak memory. Output
written to standard output and error lands in `slurm-<jobid>.out` in the
directory the job was submitted from.
