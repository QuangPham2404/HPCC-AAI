# GPU Queues and Walltime Policy

Vertex operates two GPU queues with different scheduling policies.

## The `gpu` queue

The `gpu` queue is the general GPU partition. Jobs may request between one
and four accelerators with `--gres=gpu:N`. The maximum walltime for GPU jobs
in this queue is eight hours; longer computations must checkpoint and
resubmit. GPU jobs are charged 2.5 core-hour equivalents per accelerator-hour.

## The `gpulong` queue

The `gpulong` queue accepts single-GPU jobs only, with a maximum walltime of
72 hours. It is intended for long-running simulation and training work that
cannot checkpoint efficiently. Access requires an approved allocation change
request because the queue is heavily oversubscribed.
