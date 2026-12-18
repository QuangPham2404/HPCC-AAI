# Advanced Job Topics on Cirrus

This page collects advanced job patterns: job arrays, dependencies and
resource-efficient packing of many small tasks.

## Job arrays

Use job arrays with `#SBATCH --array=1-100` to submit a parameter sweep as
one array job. Each array element becomes a separate scheduled job with its
own index available as `$SLURM_ARRAY_TASK_ID`. Arrays share one submission
record, which keeps the queue readable.

## Job dependencies

Chain jobs with `sbatch --dependency=afterok:<jobid>` so the next step only
starts when the previous one succeeded. Use `afterany` when the follow-up
should run regardless of the outcome, for example to archive results.

## Packing small tasks

Many short tasks should be packed into fewer jobs with GNU parallel or a
task loop inside one job, because scheduler overhead dominates when each
task runs for less than a minute.
