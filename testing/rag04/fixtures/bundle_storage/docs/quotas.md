# Storage Quotas on Stratus

Every Stratus user receives three storage areas with distinct quotas and
policies.

## Home directory

The home directory is limited to 100 gigabytes and 100,000 files. The quota
is enforced automatically: once you reach the limit, writes fail with "Disk
quota exceeded" until you free space. Home is snapshotted hourly.

## Project space

Each project shares a directory under `/projects/<name>` with a 5-terabyte
quota measured across all members. Project quotas are reviewed each quarter;
extensions are requested through the allocation portal with a short
justification.

## Scratch

Scratch has no per-user quota but is subject to the 30-day purge policy.
Check your current usage with "stratus-quota --human" from any login host.
