Cirrus Storage Guide
====================

Overview
--------

Every Cirrus user receives storage in three places: the home directory, a
project space and the scratch filesystem. This guide explains the quota and
retention rules for each of them.

Home directory
--------------

The home directory holds configuration files, source code and small personal
data. The quota is 50 gigabytes per user and is enforced automatically;
writes fail once the quota is reached. Home is backed up nightly.

Project space
-------------

Each registered project receives one shared directory under
``/projects/<project-name>`` with a one-terabyte quota. Project space is the
correct place for datasets and results shared between project members. Use
POSIX group permissions to control which members may write.

Scratch filesystem
------------------

``/scratch`` is a high-performance Lustre filesystem for job input and
output. Scratch files are purged 30 days after last access, so copy anything
you want to keep back to project space when a job finishes. There are no
per-user quotas on scratch; fair-share scheduling balances heavy users.
