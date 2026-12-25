"""Independent process that owns an Executor, for duplicate and crash tests.

    executor_host.py <bundle>      prints READY or REFUSED, then runs one call
                                   per stdin line {"tool": ..., "arguments": ...}
"""

from __future__ import annotations

import asyncio
import json
import sys

from haai_tools.config import load_config
from haai_tools.errors import HaaiToolsError, ToolError
from haai_tools.execution import Executor


async def main(bundle: str) -> int:
    try:
        async with Executor(load_config(bundle)) as executor:
            print("READY", flush=True)
            while line := await asyncio.to_thread(sys.stdin.readline):
                request = json.loads(line)
                try:
                    result = await executor.call(request["tool"], request["arguments"])
                    print(json.dumps({"value": result.value, "revision": result.revision}), flush=True)
                except ToolError as exc:
                    print(json.dumps({"error": exc.code}), flush=True)
    except HaaiToolsError as exc:
        print(f"REFUSED {exc}", flush=True)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1])))
