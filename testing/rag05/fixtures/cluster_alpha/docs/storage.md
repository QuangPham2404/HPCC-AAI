# AlphaGrid Storage Guide

Every AlphaGrid user receives a home directory of 50 gigabytes on the NFS
backed `home` filesystem. The home directory is backed up nightly, and
deleted files can be restored from the snapshots under `/home/.snapshots`
for 14 days.

Bulk data belongs on the scratch filesystem `/scratch/alpha`, which is hosted
on parallel lustre storage with an aggregate bandwidth of 80 gigabytes per
second. Scratch is not backed up: files that have not been accessed for 60
days are purged automatically, and a weekly report of purge candidates is
emailed to every user.

Project space under `/projects/alpha` is granted per research group through
the resource allocation committee. Project quotas start at one terabyte and
can be extended with a short justification to the allocation committee.

Data staged for publication is kept in the archive tier `/archive/alpha`.
Archive storage is replicated on tape in two separate machine rooms. The
archive is read-mostly; modifying archived data requires the amigrate
command and is audited.
