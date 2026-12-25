"""Workstation side of the PRACE demonstration: use services on the login pod
through SSH port forwarding with the official SDK client, while the
administrator CLI changes the library over a separate SSH connection.

    ssh_demo.py <ssh-host> <remote-tree>

The services are started and stopped by this script and never outlive it.
"""

from __future__ import annotations

import asyncio
import shlex
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools_common.service import connect, error_code, free_port, listed  # noqa: E402

HOST, TREE = sys.argv[1:3]
PORTS = {"demo-a": 18412, "demo-b": 18413}
SETUP = f"""
from tools_common.fixtures import *
root = IMPL_DIR.parent / 'demo'
for name, port, key in (('demo-a', {PORTS['demo-a']}, 'sum'), ('demo-b', {PORTS['demo-b']}, 'total')):
    b = make_bundle(root / name, {{'name': name, 'server': {{'port': port}}}})
    make_tool(b, code=SUM_PY.replace("'sum'", repr(key)))
    make_tool(b, 'native-echo', compile_native(root / 'native').read_bytes(), runtime='native')
    make_tool(b, 'pause', "import time\\ntime.sleep(4)\\nprint('true')\\n", schema=EMPTY, runtime='python')
"""
failures = 0


def check(label: str, passed: bool) -> None:
    global failures
    failures += not passed
    print("PASS " if passed else "FAIL ", label, flush=True)


async def remote(command: str) -> str:
    process = await asyncio.create_subprocess_exec(
        "ssh", HOST, f"cd {TREE} && {command}", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return (await process.communicate())[0].decode()


async def cli(command: str, bundle: str, *args: str) -> str:
    return await remote(shlex.join(["implementation/.venv/bin/haai-tools", command, "--bundle", f"demo/{bundle}", *args]))


async def start(bundle: str, local: int) -> asyncio.subprocess.Process:
    """Foreground service in one SSH session that also forwards its port. The
    remote side stops it when this session's stdin closes."""

    script = (f"cd {TREE} || exit 9; implementation/.venv/bin/haai-tools serve --bundle demo/{bundle} & pid=$!; "
              f"timeout 150 cat > /dev/null; kill -TERM $pid; wait $pid; echo exit $?")
    process = await asyncio.create_subprocess_exec(
        "ssh", "-o", "ExitOnForwardFailure=yes", "-L", f"127.0.0.1:{local}:127.0.0.1:{PORTS[bundle]}", HOST, script,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    async with asyncio.timeout(40):
        while b"stop      :" not in (line := await process.stdout.readline()):
            if not line:
                raise RuntimeError(f"{bundle} did not start")
            print("      ", line.decode().rstrip())
    return process


async def main() -> None:
    print("=== login pod services through SSH forwarding", time.strftime("%FT%TZ", time.gmtime()), "===")
    print("stamp", (await remote("cat .haai-state")).strip())
    await remote("cd testing && ../implementation/.venv/bin/python -c " + shlex.quote(SETUP))
    await asyncio.gather(*(cli("publish", b, "calculate-sum") for b in PORTS), cli("publish", "demo-a", "pause"))
    local = {bundle: free_port() for bundle in PORTS}
    services = dict(zip(PORTS, await asyncio.gather(*(start(b, local[b]) for b in PORTS))))
    try:
        async with (connect(f"http://127.0.0.1:{local['demo-a']}/mcp") as a,
                    connect(f"http://127.0.0.1:{local['demo-b']}/mcp") as b):
            check("native list shows exactly the published tools", (sorted(await listed(a)), sorted(await listed(b)))
                  == (["calculate_sum", "pause"], ["calculate_sum"]))
            results = [(await s.call_tool("calculate_sum", {"a": 20, "b": 22})).structuredContent["result"] for s in (a, b)]
            check(f"two independent instances answer: {results}", results == [{"sum": 42}, {"total": 42}])
            check("invalid arguments are refused", await error_code(a, "calculate_sum", {"a": "x"}) == "invalid_input")
            check("an unpublished tool is unavailable", await error_code(a, "native_echo", {"a": 1, "b": 2}) == "unavailable")
            await cli("publish", "demo-a", "native-echo")
            check("a tool published live is listed", "native_echo" in await listed(a))
            native = (await a.call_tool("native_echo", {"a": 1, "b": 2})).structuredContent
            check(f"and runs a compiled binary: {native['result']}", native["result"] == {"native": {"a": 1, "b": 2}})
            running = asyncio.create_task(a.call_tool("pause", {}))
            await asyncio.sleep(0.7)
            report = await cli("unpublish", "demo-a", "pause")
            check("withdrawal during a call: the call completed", (await running).structuredContent.get("result") is True)
            check(f"and the CLI reported: {report.splitlines()[0]}", report.startswith("withdrew pause"))
            check("the withdrawn name is refused and no longer listed",
                  await error_code(a, "pause", {}) == "unavailable" and "pause" not in await listed(a))
            await cli("publish", "demo-a", "pause")
            check("republished without a restart", "pause" in await listed(a))
            check("the other instance is unchanged", list(await listed(b)) == ["calculate_sum"])
            status = await cli("status", "demo-a")
            check("status verifies the service: " + next(x for x in status.splitlines() if "service  " in x).strip(),
                  "service    : running" in status)
            check("a second service is refused", "already executes" in await cli("serve", "demo-a"))
    finally:
        for name, process in services.items():
            async with asyncio.timeout(30):
                output = (await process.communicate(b""))[0].decode()
            check(f"{name} stopped cleanly", output.rstrip().endswith("stopped\nexit 0"))
    status = await cli("status", "demo-a")
    check("status after the stop: " + next(x for x in status.splitlines() if "service  " in x).strip(), "stopped" in status)
    print(f"=== result: {failures} failure(s) ===")


asyncio.run(main())
sys.exit(failures != 0)
