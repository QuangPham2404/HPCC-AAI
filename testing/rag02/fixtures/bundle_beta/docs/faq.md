# Borealis FAQ

**How many CPU cores can one job use?**
A single job may request at most 64 cores on Borealis, because the largest
nodes have 64 cores. Request cores with `#SBATCH --cpus-per-task=16`.

**Is there a GPU?**
No. Borealis has no accelerators; use the regional system for GPU work.

**Where do my job outputs go?**
Standard output and error are written to the file named by
`#SBATCH --output`, or `slurm-%j.out` in the submission directory when no
output file is configured.

**How is usage charged?**
Usage is tracked in core-hours per course group and reported to instructors
each week.
