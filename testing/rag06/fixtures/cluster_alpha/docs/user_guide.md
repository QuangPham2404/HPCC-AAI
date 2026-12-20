# Alpha cluster user guide

Alpha is a synthetic HPC cluster used for HAAI verification fixtures.

## Requesting resources

Submit jobs with sbatch. Request GPUs using --gres=gpu:N and always name
the project account with -A. The debug partition limits jobs to 30 minutes.

## Storage

User homes are NFS-mounted with a hard quota. Scratch storage is available
under /scratch and is not backed up. Large result sets belong on /projects.

## Partitions

The cpu partition is the default with a 24-hour limit. The gpu partition
hosts the accelerated nodes. The debug partition is for short tests.
