"""Short, harmless demonstration of real execution on the current host."""

import asyncio
import platform
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools_common.fixtures import ECHO_SH, EMPTY, compile_native, make_bundle, make_tool  # noqa: E402

from haai_tools.errors import ToolError  # noqa: E402
from haai_tools.execution import Executor  # noqa: E402
from haai_tools.library import Library  # noqa: E402


async def main() -> None:
    with tempfile.TemporaryDirectory(dir=".", prefix="probe-") as root:
        bundle = make_bundle(Path(root).resolve() / "bundle")
        make_tool(bundle)
        make_tool(bundle, "bash-echo", ECHO_SH, runtime="bash", schema=EMPTY)
        make_tool(bundle, "native-echo", compile_native(Path(root) / "native").read_bytes(), runtime="native")
        make_tool(bundle, "sleeps", "import time\ntime.sleep(30)\n", schema=EMPTY, timeout_seconds=1)
        library = Library(bundle)
        for name in ("calculate-sum", "bash-echo", "native-echo", "sleeps"):
            library.publish(name)
        async with Executor(library.config) as executor:
            for tool, arguments in (("calculate_sum", {"a": 2, "b": 3}), ("bash_echo", {}), ("native_echo", {"a": 1, "b": 2}),
                                    ("calculate_sum", {"a": "x"}), ("sleeps", {})):
                try:
                    print(tool, arguments, "->", (await executor.call(tool, arguments)).value)
                except ToolError as exc:
                    print(tool, arguments, "->", f"{exc.code}: {exc}")
        print("remaining executions:", len(library.status().executions), "| host kernel", platform.release())


asyncio.run(main())
