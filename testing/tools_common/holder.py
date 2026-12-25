"""Independent process that holds an admission like a running call would
(simulated lifetime only; it launches no tool).

    holder.py hold <bundle> <package>            release on a line from stdin
    holder.py hold-file <bundle> <package> <release-file> <max-seconds>
    holder.py try <bundle> <package>             one admission, released at once
    holder.py churn <bundle> <package> <count>   admit, verify snapshot, release
"""

from __future__ import annotations

import socket
import sys
import time
from pathlib import Path

from haai_tools.config import load_config
from haai_tools.coordination import admit
from haai_tools.errors import HaaiToolsError
from haai_tools.package import inspect_package
from haai_tools.snapshot import snapshot_path


def intact(config, name: str, revision: str) -> bool:
    return inspect_package(snapshot_path(config, name, revision), config, name=name).checksum == revision


def main(argv: list[str]) -> int:
    command, config, name = argv[0], load_config(argv[1]), argv[2]
    if command == "churn":
        admitted = refused = damaged = 0
        for _ in range(int(argv[3])):
            try:
                admission = admit(config, name)
            except HaaiToolsError:
                refused += 1
                time.sleep(0.01)
                continue
            admitted += 1
            damaged += not intact(config, name, admission.revision)
            admission.release()
        print(f"CHURN admitted={admitted} refused={refused} damaged={damaged}", flush=True)
        return 1 if damaged else 0
    try:
        admission = admit(config, name)
    except HaaiToolsError as exc:
        print(f"REFUSED {exc}", flush=True)
        return 3
    print(f"ADMITTED {admission.revision} on {socket.gethostname()}", flush=True)
    if command == "hold":
        sys.stdin.readline()
    elif command == "hold-file":
        deadline = time.monotonic() + float(argv[4])
        while time.monotonic() < deadline:
            try:
                open(argv[3]).close()
                break
            except OSError:
                time.sleep(0.2)
    print(f"INTACT {intact(config, name, admission.revision)}", flush=True)
    admission.release()
    print("RELEASED", flush=True)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    sys.exit(main(sys.argv[1:]))
