"""Real-process helper for coordination tests.

Runs in an independent interpreter so lock contention, release on exit and
reader consistency are exercised across processes, not threads:

    lock_helper.py hold <bundle> <seconds> [exclusive|shared]
    lock_helper.py try <bundle> <wait-seconds> [exclusive|shared]
    lock_helper.py read-loop <bundle> <name> <iterations> <delay>
    lock_helper.py crash-after-rename <bundle> <name>
"""

from __future__ import annotations

import dataclasses
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main(argv: list[str]) -> int:
    from haai_skills.config import load_config
    from haai_skills.errors import HaaiSkillsError, LockError, RetrievalError
    from haai_skills.locking import maintenance_lock, read_lock
    from haai_skills.maintenance import _stage_copy
    from haai_skills.library import Library
    from haai_skills.validation import validate_package

    command = argv[0]
    config = load_config(argv[1])
    if command == "hold":
        seconds = float(argv[2])
        kind = argv[3] if len(argv) > 3 else "exclusive"
        context = maintenance_lock(config) if kind == "exclusive" else read_lock(config)
        with context:
            print("HELD", flush=True)
            time.sleep(seconds)
        print("RELEASED", flush=True)
        return 0
    if command == "try":
        wait = float(argv[2])
        kind = argv[3] if len(argv) > 3 else "exclusive"
        config = dataclasses.replace(load_config(argv[1]), lock_wait_seconds=wait, read_wait_seconds=wait)
        started = time.monotonic()
        try:
            context = maintenance_lock(config) if kind == "exclusive" else read_lock(config)
            with context:
                print(f"ACQUIRED {time.monotonic() - started:.2f}", flush=True)
            return 0
        except LockError:
            print(f"TIMEOUT {time.monotonic() - started:.2f}", flush=True)
            return 3
    if command == "read-loop":
        name, iterations, delay = argv[2], int(argv[3]), float(argv[4])
        library = Library(argv[1])
        failures = 0
        for _ in range(iterations):
            try:
                document = library.get_skill(name)
                marker = [line for line in document.content.splitlines() if line.startswith("VERSION-MARKER:")]
                print(f"READ {document.revision} {marker[0] if marker else 'NONE'}", flush=True)
            except RetrievalError as exc:
                failures += 1
                print(f"READ-ERROR {exc}", flush=True)
            except LockError:
                print("BUSY", flush=True)
            time.sleep(delay)
        return 1 if failures else 0
    if command == "crash-after-rename":
        name = argv[2]
        source = config.source_dir / name
        staged = _stage_copy(config, source, name)
        report = validate_package(staged, config, name=name)
        final = config.published_dir / name / report.checksum
        os.rename(staged, final)
        os._exit(9)
    print(f"unknown command {command!r}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
