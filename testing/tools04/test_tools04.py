"""TOOLS-04 acceptance tests: a real ``haai-tools serve`` process used through
an independent official MCP SDK client, with the administrator CLI working on
the live library.

    cd testing/tools04 && <python> -m unittest discover -s . -p 'test_*.py' -v
"""

from __future__ import annotations

import asyncio
import http.client
import http.server
import json
import re
import shutil
import signal
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

TESTING = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TESTING))

from tools_common.fixtures import (  # noqa: E402
    ECHO_SH, EMPTY, NUMBERS, SUM_PY, compile_native, make_bundle, make_tool, run_cli, tree_state,
)
from tools_common.service import Service, connect, error_code, free_port, listed  # noqa: E402

from haai_tools.process import start_time  # noqa: E402

PATH_SCHEMA = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"], "additionalProperties": False}
HOLD_PY = """
import json, os, sys, time
path = json.load(sys.stdin)['path']
open(path + '.started', 'w').write(str(os.getpid()))
while not os.path.exists(path + '.release'):
    time.sleep(0.02)
print(json.dumps({'done': True}))
"""


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="tools04-")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.flag = str(self.tmp / "flag")

    def make(self, name: str = "site-a", **execution) -> Path:
        self.port = free_port()
        execution = {"max_calls_per_minute": 1000, "default_timeout_seconds": 20, "max_timeout_seconds": 20,
                     "cleanup_grace_seconds": 0.5, **execution}
        return make_bundle(self.tmp / name, {"name": name, "server": {"port": self.port}, "execution": execution})

    def start(self, bundle: Path) -> Service:
        service = Service(bundle)
        self.addCleanup(lambda: service.stop() if service.process.poll() is None else None)
        return service.wait_ready()

    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/mcp"

    async def cli(self, command: str, bundle: Path, *args, expect: int = 0) -> str:
        done = await asyncio.to_thread(run_cli, command, "--bundle", bundle, *args)
        self.assertEqual(done.returncode, expect, done.stdout + done.stderr)
        return done.stdout + done.stderr

    async def service_state(self, bundle: Path) -> str:
        done = await asyncio.to_thread(run_cli, "status", "--bundle", bundle, "--json")
        return json.loads(done.stdout)["service"]["state"]

    async def until(self, condition, timeout: float = 15) -> None:
        deadline = time.monotonic() + timeout
        while not condition():
            self.assertLess(time.monotonic(), deadline, "condition not reached in time")
            await asyncio.sleep(0.02)

    def started(self) -> int:
        path = Path(self.flag + ".started")
        return int(path.read_text() or 0) if path.exists() else 0

    def registry_state(self, bundle: Path, name: str) -> str:
        return json.loads((bundle / "registry.json").read_text())["tools"][name]["state"]


class DiscoveryTests(Base):
    async def test_live_publish_withdraw_and_republish(self):
        bundle = self.make()
        self.start(bundle)
        async with connect(self.url()) as session:
            self.assertEqual(await listed(session), {})
            make_tool(bundle)
            make_tool(bundle, "draft-tool")
            self.assertEqual(await listed(session), {}, "a draft is never advertised")
            await self.cli("publish", bundle, "calculate-sum")
            tools = await listed(session)
            self.assertEqual(list(tools), ["calculate_sum"])
            self.assertEqual(tools["calculate_sum"].inputSchema, NUMBERS)
            self.assertEqual(tools["calculate_sum"].description, "Calculate the sum of two numeric inputs.")
            first = (await session.call_tool("calculate_sum", {"a": 1, "b": 2})).structuredContent
            self.assertEqual(first["result"], {"sum": 3})

            changed = {**NUMBERS, "properties": {"x": {"type": "integer"}}, "required": ["x"]}
            make_tool(bundle, code="import json, sys\nprint(json.load(sys.stdin)['x'] * 2)\n", schema=changed, description="Double.")
            self.assertEqual((await listed(session))["calculate_sum"].inputSchema, NUMBERS, "edits are not live")
            await self.cli("unpublish", bundle, "calculate-sum")
            self.assertEqual(await listed(session), {})
            self.assertEqual(await error_code(session, "calculate_sum", {"a": 1, "b": 2}), "unavailable")
            await self.cli("publish", bundle, "calculate-sum")
            self.assertEqual((await listed(session))["calculate_sum"].description, "Double.")
            self.assertEqual(await error_code(session, "calculate_sum", {"a": 1, "b": 2}), "invalid_input")
            second = (await session.call_tool("calculate_sum", {"x": 4})).structuredContent
            self.assertEqual(second["result"], 8)
            self.assertNotEqual(first["revision"], second["revision"])

    async def test_damaged_state_is_hidden_and_refused(self):
        bundle = self.make()
        for name in ("calculate-sum", "corrupt-one", "forged-one", "missing-one"):
            make_tool(bundle, name)
            await self.cli("publish", bundle, name)
        registry = json.loads((bundle / "registry.json").read_text())
        good = json.dumps(registry)
        target = bundle / registry["tools"]["corrupt-one"]["snapshot"] / "tool.yaml"
        target.chmod(0o644)
        target.write_text(target.read_text().replace("Calculate", "Forged"))
        shutil.rmtree(bundle / registry["tools"]["missing-one"]["snapshot"])
        registry["tools"]["forged-one"]["snapshot"] = "tools/forged-one"
        (bundle / "registry.json").write_text(json.dumps(registry))
        service = self.start(bundle)
        self.assertEqual(service.output.count("WARNING"), 3)
        async with connect(self.url()) as session:
            self.assertEqual(list(await listed(session)), ["calculate_sum"])
            for name in ("corrupt_one", "forged_one", "missing_one"):
                self.assertEqual(await error_code(session, name, {"a": 1, "b": 2}), "integrity" if name != "forged_one" else None)
            (bundle / "registry.json").write_text("{")
            with self.assertRaisesRegex(Exception, "tool library is unavailable"):
                await session.list_tools()
            self.assertEqual(await error_code(session, "calculate_sum", {"a": 1, "b": 2}), "integrity")
            (bundle / "registry.json").write_text(good)
            self.assertIsNone(await error_code(session, "calculate_sum", {"a": 1, "b": 2}))

    async def test_only_native_tool_operations_exist(self):
        bundle = self.make()
        make_tool(bundle)
        await self.cli("publish", bundle, "calculate-sum")
        self.start(bundle)
        async with connect(self.url()) as session:
            capabilities = session.get_server_capabilities()
            self.assertIsNotNone(capabilities.tools)
            self.assertIsNone(capabilities.resources)
            self.assertIsNone(capabilities.prompts)
            for name in ("publish", "unpublish", "refresh", "status", "execute", "list_tools", "bash", "calculate-sum", "/bin/sh"):
                self.assertEqual(await error_code(session, name, {}), "unavailable")
            for operation in (session.list_resources, session.list_prompts):
                with self.assertRaisesRegex(Exception, "Method not found"):
                    await operation()
        for path in ("/", "/tools", "/mcp/publish", "/registry.json", "/mcp/../registry.json"):
            self.assertEqual(self.http("GET", path), 404)

    def http(self, method: str, path: str, body: bytes | None = None, **headers) -> int:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(method, path, body, {"Accept": "application/json, text/event-stream",
                                                    "Content-Type": "application/json", **headers})
            return connection.getresponse().status
        finally:
            connection.close()

    async def test_transport_rejects_foreign_origin_host_and_oversize(self):
        bundle = self.make(max_input_bytes=1000)
        self.start(bundle)
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}).encode()
        self.assertEqual(self.http("POST", "/mcp", body), 200)
        self.assertEqual(self.http("POST", "/mcp", body, Host="localhost:9999"), 200)  # a forwarded port
        self.assertEqual(self.http("POST", "/mcp", body, Origin="http://evil.example"), 403)
        self.assertEqual(self.http("POST", "/mcp", body, Host="evil.example"), 421)
        self.assertEqual(self.http("POST", "/mcp", b" " * 200_000), 413)


class CallTests(Base):
    async def test_runtimes_results_and_errors(self):
        bundle = self.make(max_output_bytes=2000)
        make_tool(bundle)
        make_tool(bundle, "bash-echo", ECHO_SH, runtime="bash", schema=EMPTY)
        make_tool(bundle, "native-echo", compile_native(self.tmp / "native").read_bytes(), runtime="native")
        make_tool(bundle, "fails", "import sys\nsys.exit('cannot read /home/user/secret.txt')\n", schema=EMPTY)
        make_tool(bundle, "needs-module", "import no_such_module_x\n", schema=EMPTY)
        make_tool(bundle, "bad-json", "print('oops')\n", schema=EMPTY)
        make_tool(bundle, "noisy", "print('x' * 5000)\n", schema=EMPTY)
        make_tool(bundle, "sleeps", "import time\ntime.sleep(60)\n", schema=EMPTY, timeout_seconds=1)
        for package in sorted(p.name for p in (bundle / "tools").iterdir()):
            await self.cli("publish", bundle, package)
        self.start(bundle)
        async with connect(self.url()) as session:
            self.assertEqual(len(await listed(session)), 8)
            result = await session.call_tool("calculate_sum", {"a": 1, "b": 2})
            self.assertFalse(result.isError)
            self.assertEqual(json.loads(result.content[0].text), result.structuredContent)
            self.assertEqual(set(result.structuredContent), {"tool", "revision", "result"})
            self.assertEqual((await session.call_tool("bash_echo")).structuredContent["result"], {"echo": {}})
            self.assertEqual((await session.call_tool("native_echo", {"a": 1, "b": 2})).structuredContent["result"],
                             {"native": {"a": 1, "b": 2}})
            expected = {"fails": "tool_failed", "needs_module": "dependency_missing", "bad_json": "invalid_output",
                        "noisy": "output_limit", "sleeps": "timeout", "no_such_tool": "unavailable"}
            for name, code in expected.items():
                self.assertEqual(await error_code(session, name, {}), code)
            for arguments in ({}, {"a": 1}, {"a": "1", "b": 2}, {"a": 1, "b": 2, "command": "id"}):
                self.assertEqual(await error_code(session, "calculate_sum", arguments), "invalid_input")
            failure = await session.call_tool("fails", {})
            self.assertEqual(failure.structuredContent["error"]["diagnostic"], "cannot read <path>")
            self.assertNotIn(str(self.tmp), failure.content[0].text)

    async def test_concurrent_clients_share_the_limits(self):
        bundle = self.make(max_concurrent_executions=2, max_calls_per_minute=3)
        make_tool(bundle, "hold", HOLD_PY, schema=PATH_SCHEMA)
        await self.cli("publish", bundle, "hold")
        self.start(bundle)
        async with connect(self.url()) as one, connect(self.url()) as two:
            calls = [asyncio.create_task(s.call_tool("hold", {"path": f"{self.flag}{i}"})) for i, s in enumerate((one, two))]
            await self.until(lambda: all(Path(f"{self.flag}{i}.started").exists() for i in range(2)))
            started = time.monotonic()
            self.assertEqual(await error_code(one, "hold", {"path": self.flag}), "busy")
            self.assertEqual(list(await listed(two)), ["hold"])
            self.assertLess(time.monotonic() - started, 2, "the service must stay responsive")
            for i in range(2):
                Path(f"{self.flag}{i}.release").touch()
            self.assertFalse(any(r.isError for r in await asyncio.gather(*calls)))
            Path(self.flag + ".release").touch()
            self.assertIsNone(await error_code(two, "hold", {"path": self.flag}))
            self.assertEqual(await error_code(one, "hold", {"path": self.flag}), "rate_limited")

    async def test_client_timeout_cancels_the_tool(self):
        from datetime import timedelta

        bundle = self.make(max_concurrent_executions=1)
        make_tool(bundle, "hold", HOLD_PY, schema=PATH_SCHEMA)
        make_tool(bundle)
        await self.cli("publish", bundle, "hold")
        await self.cli("publish", bundle, "calculate-sum")
        self.start(bundle)
        async with connect(self.url()) as session:
            from mcp import types

            call = asyncio.create_task(session.call_tool("hold", {"path": self.flag}, read_timeout_seconds=timedelta(seconds=1.5)))
            await self.until(self.started)
            request_id = session._request_id - 1
            await asyncio.gather(call, return_exceptions=True)
            await session.send_notification(types.ClientNotification(types.CancelledNotification(
                params=types.CancelledNotificationParams(requestId=request_id))))
            await self.until(lambda: start_time(self.started()) is None)
            await asyncio.sleep(0.5)
            self.assertIsNone(await error_code(session, "calculate_sum", {"a": 1, "b": 2}), "the slot is free again")


class MaintenanceTests(Base):
    async def test_withdrawal_drains_a_live_call(self):
        bundle = self.make()
        make_tool(bundle, "hold", HOLD_PY, schema=PATH_SCHEMA)
        make_tool(bundle)
        for name in ("hold", "calculate-sum"):
            await self.cli("publish", bundle, name)
        self.start(bundle)
        snapshot = next((bundle / "published/hold").iterdir())
        async with connect(self.url()) as session, connect(self.url()) as other:
            call = asyncio.create_task(session.call_tool("hold", {"path": self.flag}))
            await self.until(self.started)
            withdrawal = asyncio.create_task(self.cli("unpublish", bundle, "hold"))
            await self.until(lambda: self.registry_state(bundle, "hold") == "withdrawing")
            self.assertEqual(list(await listed(other)), ["calculate_sum"])
            self.assertEqual(await error_code(other, "hold", {"path": self.flag}), "unavailable")
            self.assertIsNone(await error_code(other, "calculate_sum", {"a": 1, "b": 2}))
            self.assertFalse(withdrawal.done())
            self.assertTrue(snapshot.exists())
            Path(self.flag + ".release").touch()
            self.assertEqual((await call).structuredContent["result"], {"done": True})
            await withdrawal
            self.assertFalse(snapshot.exists())

    async def test_two_instances_are_independent(self):
        first = self.make("site-a")
        make_tool(first)
        await self.cli("publish", first, "calculate-sum")
        self.start(first)
        first_url, before = self.url(), tree_state(first / "published")
        second = self.make("site-b")
        make_tool(second, "calculate-sum", SUM_PY.replace("'sum'", "'total'"), description="Other site.")
        await self.cli("publish", second, "calculate-sum")
        service = self.start(second)
        async with connect(first_url) as a, connect(self.url()) as b:
            self.assertEqual((await a.call_tool("calculate_sum", {"a": 1, "b": 2})).structuredContent["result"], {"sum": 3})
            self.assertEqual((await b.call_tool("calculate_sum", {"a": 1, "b": 2})).structuredContent["result"], {"total": 3})
            await self.cli("unpublish", second, "calculate-sum")
            self.assertEqual((list(await listed(a)), list(await listed(b))), (["calculate_sum"], []))
            self.assertEqual((await self.service_state(first), await self.service_state(second)), ("running", "running"))
        self.assertEqual(service.stop(), 0)
        self.assertEqual((await self.service_state(first), await self.service_state(second)), ("running", "stopped"))
        self.assertEqual(tree_state(first / "published"), before)


class LifecycleTests(Base):
    async def test_startup_failures_are_explicit(self):
        bundle = self.make()
        self.start(bundle)
        self.assertRegex(await self.cli("serve", bundle, expect=1), "another service already executes")
        other = self.make("site-b")
        config = (other / "config.yaml").read_text()
        taken = re.search(r"port: (\d+)", (bundle / "config.yaml").read_text())[1]
        (other / "config.yaml").write_text(re.sub(r"port: \d+", f"port: {taken}", config))
        self.assertIn("cannot bind", await self.cli("serve", other, expect=1))
        self.assertEqual(await self.service_state(other), "conflict", "another library's service is not mistaken for ours")
        (other / "config.yaml").write_text(config)
        (other / "registry.json").write_text("{")
        self.assertIn("registry is unreadable or invalid", await self.cli("serve", other, expect=1))
        (other / "registry.json").unlink()
        (other / "config.yaml").write_text("server: {host: 0.0.0.0}\n")
        await self.cli("serve", other, expect=2)
        await self.cli("serve", self.tmp / "absent", expect=2)

    async def test_signals_stop_running_tools(self):
        for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signum.name):
                bundle = self.make(f"site-{signum.name}")
                self.flag = str(self.tmp / signum.name)
                make_tool(bundle, "hold", HOLD_PY, schema=PATH_SCHEMA)
                await self.cli("publish", bundle, "hold")
                service = self.start(bundle)
                async with connect(self.url()) as session:
                    call = asyncio.create_task(session.call_tool("hold", {"path": self.flag}))
                    await self.until(self.started)
                    pid = self.started()
                    started = time.monotonic()
                    self.assertEqual(await asyncio.to_thread(service.stop, signum), 0, service.output)
                    self.assertLess(time.monotonic() - started, 8)
                    self.assertEqual((await call).structuredContent["error"]["code"], "cancelled")
                self.assertIsNone(start_time(pid))
                self.assertNotIn("Traceback", service.output)
                self.assertIn("stopped", service.output.splitlines()[-1])
                status = json.loads(await self.cli("status", bundle, "--json"))
                self.assertEqual((status["service"]["state"], status["executions"]), ("stopped", []))

    async def test_killed_service_keeps_its_running_tool_closed(self):
        bundle = self.make()
        make_tool(bundle, "hold", HOLD_PY, schema=PATH_SCHEMA)
        make_tool(bundle)
        for name in ("hold", "calculate-sum"):
            await self.cli("publish", bundle, name)
        service = self.start(bundle)
        try:
            async with connect(self.url()) as session:
                call = asyncio.create_task(session.call_tool("hold", {"path": self.flag}))
                await self.until(self.started)
                await self.until(lambda: '"process": [' in (bundle / ".haai-tools/executions.json").read_text())
                service.process.kill()
                service.finish()
                call.cancel()
                await asyncio.gather(call, return_exceptions=True)
        except Exception:
            pass  # the connection is gone
        pid = self.started()
        self.assertIsNotNone(start_time(pid), "the tool must survive for this test")
        text = await self.cli("status", bundle, expect=1)
        self.assertIn("orphaned", text)
        self.assertIn("service    : stopped", text)
        self.start(bundle)
        async with connect(self.url()) as session:
            self.assertEqual(list(await listed(session)), ["calculate_sum"])
            self.assertEqual(await error_code(session, "hold", {"path": self.flag}), "unavailable")
            Path(self.flag + ".release").touch()
            await self.until(lambda: start_time(pid) is None)
            self.assertIsNone(await error_code(session, "hold", {"path": self.flag}), "reopened once proven idle")
        self.assertEqual(json.loads(await self.cli("status", bundle, "--json"))["executions"], [])

    async def test_status_does_not_mistake_other_responders(self):
        bundle = self.make()
        self.assertEqual(await self.service_state(bundle), "stopped")

        class Silent(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.send_error(404)

            def log_message(self, *_):
                pass

        web = http.server.HTTPServer(("127.0.0.1", self.port), Silent)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.assertEqual(await self.service_state(bundle), "stopped")
        web.shutdown()
        web.server_close()
        with socket.socket() as mute:  # accepts, never answers
            mute.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            mute.bind(("127.0.0.1", self.port))
            mute.listen()
            started = time.monotonic()
            self.assertEqual(await self.service_state(bundle), "stopped")
            self.assertLess(time.monotonic() - started, 12)
        service = self.start(bundle)
        service.process.send_signal(signal.SIGSTOP)
        try:
            self.assertEqual(await self.service_state(bundle), "unresponsive")
        finally:
            service.process.send_signal(signal.SIGCONT)
        self.assertEqual(await self.service_state(bundle), "running")


if __name__ == "__main__":
    unittest.main()
