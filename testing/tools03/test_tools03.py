"""TOOLS-03 acceptance tests: real Python, Bash and native subprocesses under
the governed executor, and their lifetime versus withdrawal and crashes.

    cd testing/tools03 && <python> -m unittest discover -s . -p 'test_*.py' -v
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TESTING = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TESTING))

from tools_common.fixtures import ECHO_SH, EMPTY, PYTHON, compile_native, make_bundle, make_tool, run_cli, tree_state  # noqa: E402

from haai_tools import execution, process  # noqa: E402
from haai_tools.coordination import read_executions  # noqa: E402
from haai_tools.errors import DrainError, LockError, StateError, ToolError  # noqa: E402
from haai_tools.execution import Executor  # noqa: E402
from haai_tools.library import Library  # noqa: E402

HOST = str(TESTING / "tools_common" / "executor_host.py")
TEXT = {"type": "object", "properties": {"v": {"type": "string"}, "list": {"type": "array", "items": {"type": "integer"}}},
        "additionalProperties": False}
FLAG = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"], "additionalProperties": False}

# Records its start and child PID, then waits for the release file.
HOLD_PY = """
import json, os, sys, time
path = json.load(sys.stdin)['path']
open(path + '.started', 'w').write(str(os.getpid()))
while not os.path.exists(path + '.release'):
    time.sleep(0.02)
print(json.dumps({'done': True}))
"""
# Starts a descendant that ignores SIGTERM and inherits both output pipes.
SPAWN = """
import json, os, subprocess, sys, time
path = json.load(sys.stdin)['path']
code = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('noise', end='', file=__import__('sys').stderr, flush=True); time.sleep(120)"
child = subprocess.Popen([sys.executable, '-c', code]{options})
open(path + '.started', 'w').write(str(child.pid))
{ending}
"""


def alive(pid: int) -> bool:
    return process.start_time(pid) is not None


async def until(condition, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("condition not reached in time")
        await asyncio.sleep(0.02)


class Base(unittest.IsolatedAsyncioTestCase):
    limits = {"default_timeout_seconds": 10, "max_timeout_seconds": 20, "cleanup_grace_seconds": 0.5}

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="tools03-")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.scratch = self.tmp / "scratch"
        self.scratch.mkdir()
        patcher = mock.patch.object(tempfile, "tempdir", str(self.scratch))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.bundle = make_bundle(self.tmp / "bundle")
        self.library = Library(self.bundle)
        self.flag = str(self.tmp / "flag")

    def config(self, **changes):
        return dataclasses.replace(self.library.config, **{**self.limits, **changes})

    def tool(self, name: str, code, **kwargs) -> None:
        make_tool(self.bundle, name, code, **{"schema": EMPTY, "description": "Synthetic.", **kwargs})
        self.library.publish(name)

    async def executor(self, **changes) -> Executor:
        executor = Executor(self.config(**changes))
        await executor.__aenter__()
        self.addAsyncCleanup(executor.close)
        return executor

    async def fails(self, code: str, awaitable) -> ToolError:
        with self.assertRaises(ToolError) as caught:
            await awaitable
        self.assertEqual(caught.exception.code, code, caught.exception)
        return caught.exception

    def started(self) -> int:
        path = Path(self.flag + ".started")
        return int(path.read_text() or 0) if path.exists() else 0

    def release(self) -> None:
        Path(self.flag + ".release").touch()

    def assertClean(self) -> None:
        self.assertEqual(read_executions(self.library.config), {})
        self.assertEqual(list(self.scratch.iterdir()), [])


class RuntimeTests(Base):
    async def test_python_bash_and_native(self):
        self.tool("calculate-sum", make_sum(), schema=None)
        self.tool("echo-json", ECHO_SH, runtime="bash", schema=TEXT)
        self.tool("native-echo", compile_native(self.tmp / "native").read_bytes(), runtime="native", schema=TEXT)
        published = tree_state(self.bundle / "published")
        executor = await self.executor()
        result = await executor.call("calculate_sum", {"a": 2, "b": 3.5})
        self.assertEqual((result.tool, result.value), ("calculate_sum", {"sum": 5.5}))
        self.assertRegex(result.revision, "^[0-9a-f]{64}$")
        hostile = {"v": "$(touch pwned) `id` '; \" \\ \n é", "list": [1, -2]}
        self.assertEqual((await executor.call("echo_json", hostile)).value, {"echo": hostile})
        self.assertEqual((await executor.call("native_echo", hostile)).value, {"native": hostile})
        self.assertEqual((await executor.call("native_echo", {})).value, {"native": {}})
        self.assertEqual(tree_state(self.bundle / "published"), published, "running must not modify a snapshot")
        self.assertClean()

    async def test_support_files_environment_and_working_directory(self):
        code = ("import json, os, sys, helper\n"
                "open('note.txt', 'w').write('x')\n"
                "print(json.dumps({'helper': helper.VALUE, 'env': dict(os.environ), 'cwd': os.getcwd(), 'stdin': sys.stdin.read(),"
                " 'sid': os.getsid(0) == os.getpid()}))\n")
        self.tool("inspect-self", code, files={"helper.py": "VALUE = 7\n"})
        with mock.patch.dict(os.environ, {"SECRET_TOKEN": "s3cret", "SITE_VALUE": "ok", "PYTHONSTARTUP": "/x"}):
            executor = await self.executor(pass_environment=("SITE_VALUE", "NOT_SET"))
            value = (await executor.call("inspect_self", {})).value
        self.assertEqual((value["helper"], value["stdin"], value["sid"]), (7, "{}", True))
        self.assertEqual(value["env"]["SITE_VALUE"], "ok")
        self.assertLessEqual(set(value["env"]), {"PATH", "LANG", "HOME", "TMPDIR", "SITE_VALUE", process.MARKER, "LC_CTYPE"})
        self.assertTrue(value["cwd"].startswith(str(self.scratch)))
        self.assertFalse(Path(value["cwd"]).exists())

    async def test_every_json_value_is_a_valid_result(self):
        self.tool("print-json", "import json, sys\nprint(json.load(sys.stdin)['v'])\n", schema=TEXT)
        executor = await self.executor(max_calls_per_minute=100)
        for text in ("null", "false", "0", '"text"', "[]", " {\"a\": 1.5} \n"):
            self.assertEqual((await executor.call("print_json", {"v": text})).value, json.loads(text))
        for text in ("", "  ", "{", "1 2", "log\n{}", "NaN", "[Infinity]", '{"a":1,"a":2}', '"\\ud800"', "[" * 40 + "]" * 40, "[" * 9000, "1e999"):
            with self.subTest(text[:12]):
                await self.fails("invalid_output", executor.call("print_json", {"v": text}))
        self.assertClean()

    async def test_failures_are_explicit_and_sanitized(self):
        cases = {
            "exit-code": ("import sys\nprint('{}')\nsys.exit('bad \\x1b[31m value in /home/someone/private.txt')\n", "python", "tool_failed"),
            "missing-module": ("import no_such_module_x\n", "python", "dependency_missing"),
            "missing-program": ("no_such_program_x\n", "bash", "dependency_missing"),
            "by-signal": ("kill -SEGV $$\n", "bash", "tool_failed"),
            "not-utf8": ("printf '\"\\xff\"'\n", "bash", "invalid_output"),
        }
        for name, (code, runtime, _) in cases.items():
            self.tool(name, code, runtime=runtime)
        self.tool("bad-binary", b"\x7fELF" + b"\0" * 60, runtime="native")
        executor = await self.executor()
        errors = {}
        for name, (_, _, expected) in cases.items():
            with self.subTest(name):
                errors[name] = await self.fails(expected, executor.call(name.replace("-", "_"), {}))
        self.assertEqual(errors["exit-code"].details["exit_status"], 1)
        self.assertEqual(errors["exit-code"].details["diagnostic"], "bad  [31m value in <path>")
        self.assertIn("SIGSEGV", str(errors["by-signal"]))
        for error in errors.values():
            self.assertNotIn(str(self.tmp), json.dumps([str(error), error.details]))
        await self.fails("launch_failed", executor.call("bad_binary", {}))
        with mock.patch.object(execution, "_BASH_PATHS", ("/nonexistent/bash",)):
            await self.fails("launch_failed", executor.call("by_signal", {}))
        self.assertEqual(executor._active, 0)
        self.assertClean()


def make_sum() -> str:
    return "import json, sys\na = json.load(sys.stdin)\nprint(json.dumps({'sum': a['a'] + a['b']}))\n"


class RefusalTests(Base):
    async def test_nothing_is_launched_for_a_refused_call(self):
        self.tool("calculate-sum", make_sum(), schema=None)
        self.tool("tampered", make_sum(), schema=None)
        make_tool(self.bundle, "draft")
        entry = json.loads((self.bundle / "registry.json").read_text())["tools"]["tampered"]
        target = self.bundle / entry["snapshot"] / "tool.py"
        target.chmod(0o644)
        target.write_text("print(1)")
        executor = await self.executor(max_input_bytes=200, max_calls_per_minute=100)
        good = {"a": 1, "b": 2}
        with mock.patch.object(asyncio, "create_subprocess_exec", side_effect=AssertionError("launched")):
            for arguments in ({}, {"a": 1}, {"a": "1", "b": 2}, {**good, "c": 3}, {"a": True, "b": 1}, None, [], "x", {1: 2},
                              {"a": float("nan"), "b": 1}, {"a": 1, "b": "x" * 300}, {"a": 1, "b": "\ud800"}):
                with self.subTest(str(arguments)[:40]):
                    await self.fails("invalid_input", executor.call("calculate_sum", arguments))
            await self.fails("integrity", executor.call("tampered", good))
            for name in ("draft", "absent", "calculate-sum", "../calculate-sum", "/bin/sh", "bash -c id", "", "x\n"):
                with self.subTest(name):
                    await self.fails("unavailable", executor.call(name, good))
            self.library.unpublish("calculate-sum")
            await self.fails("unavailable", executor.call("calculate_sum", good))
            (self.bundle / "registry.json").write_text("{")
            await self.fails("integrity", executor.call("calculate_sum", good))
        self.assertClean()

    async def test_edited_source_does_not_change_the_running_tool(self):
        self.tool("calculate-sum", make_sum(), schema=None)
        (self.bundle / "tools/calculate-sum/tool.py").write_text("print('\"draft\"')")
        executor = await self.executor()
        self.assertEqual((await executor.call("calculate_sum", {"a": 1, "b": 1})).value, {"sum": 2})


class GovernanceTests(Base):
    async def test_output_is_capped_while_streaming(self):
        endless = "import sys\nwhile True:\n    sys.{}.write('x' * 65536)\n"
        self.tool("noisy-out", endless.format("stdout"))
        self.tool("noisy-err", endless.format("stderr"))
        self.tool("at-limit", "import sys\nsys.stdout.write('\"' + 'x' * 998 + '\"')\n")
        self.tool("over-limit", "import sys\nsys.stdout.write('\"' + 'x' * 998 + '\"')\nsys.stderr.write('x')\n")
        executor = await self.executor(max_output_bytes=1000)
        for name in ("noisy_out", "noisy_err", "over_limit"):
            started = time.monotonic()
            await self.fails("output_limit", executor.call(name, {}))
            self.assertLess(time.monotonic() - started, 6)
        self.assertEqual(len((await executor.call("at_limit", {})).value), 998)
        self.assertClean()

    async def test_unread_large_input_and_early_exit(self):
        self.tool("ignores-input", "print('1')\n", schema=TEXT)
        executor = await self.executor(max_input_bytes=4_000_000)
        self.assertEqual((await executor.call("ignores_input", {"v": "y" * 3_000_000})).value, 1)

    async def test_timeouts(self):
        sleeper = "import time\ntime.sleep(60)\n"
        self.tool("default-limit", sleeper)
        self.tool("own-limit", sleeper, timeout_seconds=1)
        self.tool("above-max", sleeper, timeout_seconds=9)
        executor = await self.executor(default_timeout_seconds=0.5, max_timeout_seconds=2, max_concurrent_executions=3)
        errors = await asyncio.gather(*(self.fails("timeout", executor.call(n, {})) for n in ("default_limit", "own_limit", "above_max")))
        self.assertEqual([str(e).split("limit of ")[1].split(" s")[0] for e in errors], ["0.5", "1", "2"])
        self.assertClean()

    async def test_stubborn_descendants_are_ended(self):
        endings = {"times-out": ("", "time.sleep(60)", "timeout"),
                   "exits-first": ("", "print('{}')", None),
                   "own-session": (", start_new_session=True", "print('{}')", None)}
        for name, (options, ending, _) in endings.items():
            self.tool(name, SPAWN.format(options=options, ending=ending), schema=FLAG, timeout_seconds=2)
        executor = await self.executor()
        for name, (_, _, expected) in endings.items():
            with self.subTest(name):
                call = executor.call(name.replace("-", "_"), {"path": self.flag})
                if expected:
                    await self.fails(expected, call)
                else:
                    self.assertEqual((await call).value, {})
                self.assertFalse(alive(self.started()))
                Path(self.flag + ".started").unlink()
        self.assertClean()

    async def test_concurrency_busy_responsiveness_and_other_tools(self):
        self.tool("hold", HOLD_PY, schema=FLAG)
        self.tool("calculate-sum", make_sum(), schema=None)
        executor = await self.executor(max_concurrent_executions=2)
        held = asyncio.create_task(executor.call("hold", {"path": self.flag}))
        await until(self.started)
        gaps, running = [], True

        async def ticker():
            while running:
                before = time.monotonic()
                await asyncio.sleep(0.01)
                gaps.append(time.monotonic() - before)

        tick = asyncio.create_task(ticker())
        self.assertEqual((await executor.call("calculate_sum", {"a": 1, "b": 2})).value, {"sum": 3})
        second = asyncio.create_task(executor.call("hold", {"path": self.flag}))
        await asyncio.sleep(0)
        started = time.monotonic()
        await self.fails("busy", executor.call("calculate_sum", {"a": 1, "b": 2}))
        self.assertLess(time.monotonic() - started, 0.2)
        self.release()
        self.assertEqual([r.value for r in await asyncio.gather(held, second)], [{"done": True}] * 2)
        running = False
        await tick
        self.assertLess(max(gaps), 0.5)
        self.assertEqual((await executor.call("calculate_sum", {"a": 1, "b": 2})).value, {"sum": 3})
        self.assertClean()

    async def test_rate_limit_counts_accepted_calls_and_recovers(self):
        self.tool("calculate-sum", make_sum(), schema=None)
        executor = await self.executor(max_calls_per_minute=2)
        with mock.patch.object(execution, "_RATE_WINDOW_SECONDS", 3.0):
            await self.fails("invalid_input", executor.call("calculate_sum", {"a": 1}))
            await executor.call("calculate_sum", {"a": 1, "b": 2})
            await self.fails("rate_limited", executor.call("calculate_sum", {"a": 1, "b": 2}))
            await asyncio.sleep(3.1)
            await executor.call("calculate_sum", {"a": 1, "b": 2})

    async def test_only_one_executor_per_bundle(self):
        await self.executor()
        with self.assertRaisesRegex(LockError, "another service already executes"):
            await Executor(self.config()).__aenter__()
        other = await asyncio.to_thread(subprocess.run, [PYTHON, HOST, str(self.bundle)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(other.returncode, 3)
        self.assertIn("REFUSED another service", other.stdout)


class CancellationTests(Base):
    async def test_cancel_stops_the_tool_and_frees_capacity(self):
        self.tool("hold", HOLD_PY, schema=FLAG)
        executor = await self.executor(max_concurrent_executions=1)
        task = asyncio.create_task(executor.call("hold", {"path": self.flag}))
        await until(self.started)
        pid = self.started()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        await until(lambda: executor._active == 0)
        self.assertFalse(alive(pid))
        self.assertClean()

    async def test_cancel_before_launch(self):
        self.tool("hold", HOLD_PY, schema=FLAG)
        executor = await self.executor(max_concurrent_executions=1)
        with mock.patch.object(asyncio, "create_subprocess_exec", side_effect=AssertionError("launched")):
            task = asyncio.create_task(executor.call("hold", {"path": self.flag}))
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await until(lambda: executor._active == 0)
        self.assertClean()

    async def test_shutdown_stops_running_calls_and_refuses_new_ones(self):
        self.tool("spawn", SPAWN.format(options="", ending="time.sleep(60)"), schema=FLAG)
        executor = await self.executor()
        task = asyncio.create_task(executor.call("spawn", {"path": self.flag}))
        await until(self.started)
        started = time.monotonic()
        self.assertEqual(await executor.close(), [])
        self.assertLess(time.monotonic() - started, 5)
        await self.fails("cancelled", task)
        await self.fails("shutting_down", executor.call("spawn", {"path": self.flag}))
        self.assertFalse(alive(self.started()))
        self.assertClean()
        await (await self.executor()).close()  # the guard was released


class WithdrawalTests(Base):
    async def test_cli_withdrawal_waits_for_a_real_call(self):
        self.tool("hold", HOLD_PY, schema=FLAG)
        self.tool("calculate-sum", make_sum(), schema=None)
        executor = await self.executor()
        revision = json.loads((self.bundle / "registry.json").read_text())["tools"]["hold"]["revision"]
        call = asyncio.create_task(executor.call("hold", {"path": self.flag}))
        await until(self.started)
        cli = asyncio.create_task(asyncio.to_thread(run_cli, "unpublish", "--bundle", self.bundle, "hold"))
        await until(lambda: json.loads((self.bundle / "registry.json").read_text())["tools"]["hold"]["state"] == "withdrawing")
        await self.fails("unavailable", executor.call("hold", {"path": self.flag}))
        self.assertEqual((await executor.call("calculate_sum", {"a": 1, "b": 2})).value, {"sum": 3})
        self.assertFalse(cli.done())
        self.assertTrue((self.bundle / "published/hold" / revision).exists())
        self.release()
        self.assertEqual((await call).revision, revision)
        self.assertEqual((await cli).returncode, 0)
        self.assertFalse((self.bundle / "published/hold").exists())
        self.assertClean()

    async def test_withdrawal_ends_with_the_enforced_timeout(self):
        self.tool("hold", HOLD_PY, schema=FLAG, timeout_seconds=1)
        executor = await self.executor()
        call = asyncio.create_task(executor.call("hold", {"path": self.flag}))
        await until(self.started)
        report = await asyncio.to_thread(self.library.unpublish, "hold")
        self.assertTrue(report.changed)
        await self.fails("timeout", call)

    async def test_calls_racing_withdraw_and_republish(self):
        self.tool("calculate-sum", make_sum(), schema=None)
        executor = await self.executor(max_calls_per_minute=6000)
        outcomes: dict[str, int] = {}
        running = True

        async def client():
            while running:
                try:
                    value = (await executor.call("calculate_sum", {"a": 1, "b": 2})).value
                    key = "ok" if value == {"sum": 3} else "wrong"
                except ToolError as exc:
                    key = exc.code
                outcomes[key] = outcomes.get(key, 0) + 1
                await asyncio.sleep(0.005)

        clients = [asyncio.create_task(client()) for _ in range(2)]
        for _ in range(5):
            await asyncio.sleep(0.3)
            self.assertTrue((await asyncio.to_thread(self.library.unpublish, "calculate-sum")).changed)
            await asyncio.sleep(0.05)
            await asyncio.to_thread(self.library.publish, "calculate-sum")
        running = False
        await asyncio.gather(*clients)
        self.assertLessEqual(set(outcomes), {"ok", "unavailable"}, outcomes)
        self.assertGreater(outcomes["ok"], 5)
        self.assertGreater(outcomes["unavailable"], 0)
        self.assertClean()

    async def test_unverified_cleanup_keeps_tool_slot_and_snapshot(self):
        self.tool("hold", HOLD_PY, schema=FLAG, timeout_seconds=1)
        self.tool("calculate-sum", make_sum(), schema=None)
        executor = await self.executor()
        with mock.patch.object(process, "signal_processes", return_value=0):
            await self.fails("cleanup_failed", executor.call("hold", {"path": self.flag}))
            self.assertEqual((executor.unsettled, executor._active), (["hold"], 1))
            await self.fails("unavailable", executor.call("hold", {"path": self.flag}))
            self.assertEqual((await executor.call("calculate_sum", {"a": 1, "b": 2})).value, {"sum": 3})
            quick = Library(self.bundle)
            quick.config = dataclasses.replace(quick.config, drain_wait_seconds=0.3)
            with self.assertRaises(DrainError):
                await asyncio.to_thread(quick.unpublish, "hold")
            self.assertTrue(alive(self.started()))
            self.assertTrue(list((self.bundle / "published/hold").iterdir()))
        await self.fails("unavailable", executor.call("hold", {"path": self.flag}))  # settles, but it is withdrawing now
        self.assertEqual((executor.unsettled, executor._active), ([], 0))
        self.assertFalse(alive(self.started()))
        self.assertTrue((await asyncio.to_thread(self.library.unpublish, "hold")).changed)
        self.assertClean()

    async def test_hidden_descendant_is_noticed_by_its_open_pipe(self):
        """Own session and cleared environment: not findable, but its pipe
        shows that something still runs, so nothing is claimed finished."""

        self.tool("spawn", SPAWN.format(options=", start_new_session=True, env={}", ending="print('{}')"), schema=FLAG)
        executor = await self.executor()
        await self.fails("cleanup_failed", executor.call("spawn", {"path": self.flag}))
        pid = self.started()
        self.assertTrue(alive(pid))
        self.assertEqual(executor.unsettled, ["spawn"])
        await self.fails("unavailable", executor.call("spawn", {"path": self.flag}))
        os.kill(pid, signal.SIGKILL)
        await until(lambda: not alive(pid))
        await self.fails("cleanup_failed", executor.call("spawn", {"path": self.flag}))  # reopened: it ran again
        os.kill(self.started(), signal.SIGKILL)
        await until(lambda: not alive(self.started()))
        self.assertEqual(await executor.close(), [])
        self.assertClean()

    async def test_failed_release_is_retried(self):
        self.tool("calculate-sum", make_sum(), schema=None)
        executor = await self.executor()
        with mock.patch.object(execution.Admission, "release", side_effect=OSError(5, "I/O error")):
            self.assertEqual((await executor.call("calculate_sum", {"a": 1, "b": 2})).value, {"sum": 3})
            self.assertEqual(executor.unsettled, ["calculate-sum"])
        await executor.call("calculate_sum", {"a": 1, "b": 2})
        self.assertEqual((executor.unsettled, executor._active), ([], 0))
        self.assertClean()


class CrashTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.tool("hold", HOLD_PY, schema=FLAG)
        self.tool("calculate-sum", make_sum(), schema=None)

    async def crash(self) -> int:
        """Start a call in another process and SIGKILL that process."""

        host = subprocess.Popen([PYTHON, HOST, str(self.bundle)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.assertEqual(await asyncio.to_thread(host.stdout.readline), "READY\n")
        host.stdin.write(json.dumps({"tool": "hold", "arguments": {"path": self.flag}}) + "\n")
        host.stdin.flush()
        await until(self.started)
        await until(lambda: any(r.process for r in read_executions(self.library.config).values()))
        host.kill()
        host.wait()
        host.stdin.close()
        host.stdout.close()
        pid = self.started()
        self.addCleanup(lambda: os.kill(pid, signal.SIGKILL) if alive(pid) else None)
        self.assertTrue(alive(pid), "the tool must survive its executor for this test")
        self.leftover = Path(next(iter(read_executions(self.library.config).values())).scratch)
        self.assertTrue(self.leftover.is_dir())
        self.assertNotEqual(self.leftover.parent, self.scratch, "the crashed service used another TMPDIR")
        return pid

    async def test_surviving_tool_keeps_its_snapshot(self):
        await self.crash()
        quick = Library(self.bundle)
        quick.config = dataclasses.replace(quick.config, drain_wait_seconds=0.3)
        self.assertEqual([s for _, s in self.library.status().executions], ["orphaned"])
        with self.assertRaisesRegex(DrainError, "orphaned"):
            quick.unpublish("hold")
        self.assertTrue(list((self.bundle / "published/hold").iterdir()))
        executor = await self.executor()  # a restarted service
        await self.fails("unavailable", executor.call("hold", {"path": self.flag}))
        self.assertEqual((await executor.call("calculate_sum", {"a": 1, "b": 2})).value, {"sum": 3})
        self.release()  # the orphan ends by itself
        self.assertTrue((await asyncio.to_thread(self.library.unpublish, "hold")).changed)
        self.assertClean()
        self.assertFalse(self.leftover.exists())

    async def test_restarted_service_reopens_after_proven_idle(self):
        pid = await self.crash()
        executor = await self.executor()
        await self.fails("unavailable", executor.call("hold", {"path": self.flag}))
        os.kill(pid, signal.SIGKILL)
        await until(lambda: not alive(pid))
        self.release()
        self.assertEqual((await executor.call("hold", {"path": self.flag})).value, {"done": True})
        self.assertFalse(self.leftover.exists())

    async def test_confirmation_is_refused_while_the_service_runs(self):
        await self.executor()
        with self.assertRaisesRegex(StateError, "still running"):
            await asyncio.to_thread(self.library.unpublish, "hold", assume_idle_host=process.current_host().hostname)


if __name__ == "__main__":
    unittest.main()
