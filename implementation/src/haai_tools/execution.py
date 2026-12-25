"""Governed asynchronous execution of published tools (TOOLS-DESIGN.md §7).

:class:`Executor` takes a tool name and a JSON object — never a command, path
or interpreter — and runs the approved entrypoint of the admitted revision as
a local subprocess: arguments on stdin, one JSON value on stdout, diagnostics
on stderr, success by exit status.

Order of one call: size check → rate and capacity (refused at once, never
queued) → admission, which pins the revision → verification of the snapshot →
argument validation → launch → bounded collection → cleanup → release.

The work of a call runs in a task owned by the executor. A cancelled caller
therefore never interrupts cleanup. A call is finished only when no process of
it exists *and* its output pipes reached end-of-file. If that cannot be shown,
its capacity and its pinned snapshot stay reserved and the tool is refused
until a later check succeeds.

Limits are on time, concurrency, rate and I/O. They are neither CPU or memory
quotas nor a sandbox.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Config
from .coordination import Admission, admit, reconcile, service_guard
from .errors import HaaiToolsError, LockError, StateError, ToolError, UnavailableError
from .manifest import BASH, PYTHON, ToolDefinition, package_name
from .process import MARKER, remove_scratch, start_time, stop_processes, tool_processes
from .registry import PUBLISHED, ToolState
from .schema import argument_problem, json_problem
from .snapshot import inspect_snapshot, snapshot_path

_BASH_PATHS = ("/usr/bin/bash", "/bin/bash")
_DEFAULT_PATH = "/usr/local/bin:/usr/bin:/bin"
_READ_CHUNK = 64 * 1024
_STDERR_TAIL = 4096
_MAX_DIAGNOSTIC_CHARS = 300
_RATE_WINDOW_SECONDS = 60.0
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]+")
_ABSOLUTE_PATH = re.compile(r"(?<![\w.:/])/(?:[^\s/'\":,;()]+/)*[^\s/'\":,;()]+")
_MISSING_DEPENDENCY = re.compile(r"(ModuleNotFoundError|ImportError)\b")


@dataclass(frozen=True)
class ToolResult:
    """Successful outcome of one call."""

    tool: str
    revision: str
    value: Any


@dataclass
class _Output:
    """Bounded collection of both output streams of one process."""

    limit: int
    stop: asyncio.Event
    stdout: bytearray = field(default_factory=bytearray)
    stderr_tail: bytes = b""
    total: int = 0

    async def collect(self, stream: asyncio.StreamReader, is_stdout: bool) -> None:
        # Past the limit data is still read, but dropped, to reach EOF.
        while chunk := await stream.read(_READ_CHUNK):
            self.total += len(chunk)
            if self.total > self.limit:
                self.stdout.clear()
                self.stop.set()
            elif is_stdout:
                self.stdout += chunk
            if not is_stdout:
                self.stderr_tail = (self.stderr_tail + chunk)[-_STDERR_TAIL:]

    @property
    def exceeded(self) -> bool:
        return self.total > self.limit


@dataclass
class _Call:
    """Everything that must be settled before a call is forgotten."""

    package: str
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    cancelled: bool = False
    admission: Admission | None = None
    session: tuple[int, int] | None = None
    readers: list[asyncio.Task] = field(default_factory=list)

    def abort(self) -> None:
        self.cancelled = True
        self.stop.set()


class Executor:
    """The one execution service of a bundle. Use as an async context manager;
    entering fails when another process already executes this bundle."""

    def __init__(self, config: Config, **service_details: Any) -> None:
        self.config = config
        self._details = service_details
        self._guard: AbstractContextManager | None = None
        self._pool = ThreadPoolExecutor(config.max_concurrent_executions + 2, "haai-tools")
        self._accepting = False
        self._active = 0
        self._accepted: deque[float] = deque()
        self._calls: dict[asyncio.Task, _Call] = {}
        self._unsettled: list[_Call] = []
        self._settling = asyncio.Lock()

    async def _thread(self, function: Any, *args: Any) -> Any:
        return await asyncio.get_running_loop().run_in_executor(self._pool, lambda: function(*args))

    async def __aenter__(self) -> "Executor":
        guard = service_guard(self.config, self._details)
        try:
            await self._thread(guard.__enter__)
        except BaseException:
            self._pool.shutdown(wait=False)
            raise
        self._guard = guard
        try:
            # Clear what a crashed predecessor left, as far as it is provable.
            await self._thread(reconcile, self.config)
        except BaseException:
            await self.close()
            raise
        self._accepting = True
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()

    def begin_shutdown(self) -> None:
        """Refuse new calls and stop the running ones."""

        self._accepting = False
        for call in self._calls.values():
            call.abort()

    async def wait_idle(self) -> None:
        """Wait until every accepted call has ended."""

        if self._calls:
            await asyncio.wait(set(self._calls))

    async def close(self) -> list[str]:
        """Stop within bounded time. Returns the packages whose cleanup could
        not be verified; their records stay and keep those tools closed."""

        self.begin_shutdown()
        if self._guard is None:
            return self.unsettled
        guard, self._guard = self._guard, None
        try:
            await self.wait_idle()
            await self._settle_all()
        finally:
            await self._thread(guard.__exit__, None, None, None)
            self._pool.shutdown(wait=False)
        return self.unsettled

    @property
    def unsettled(self) -> list[str]:
        """Packages closed because an earlier cleanup is not verified."""

        return sorted({call.package for call in self._unsettled})

    async def call(self, tool: str, arguments: Any) -> ToolResult:
        """Run one published tool. Raises ToolError for every refusal or
        failure of the call."""

        package = package_name(tool)
        if package is None:
            raise ToolError("unavailable", "no such tool is published")
        payload = self._encode(arguments)
        if package in self.unsettled or (self._unsettled and self._active >= self.config.max_concurrent_executions):
            await asyncio.shield(asyncio.ensure_future(self._settle_all()))
        # No await from here to create_task: the checks and the reservation
        # are atomic on the event loop.
        if not self._accepting:
            raise ToolError("shutting_down", "the service is shutting down")
        if self._active >= self.config.max_concurrent_executions:
            raise ToolError("busy", "all execution slots are in use; retry later")
        now = time.monotonic()
        while self._accepted and self._accepted[0] <= now - _RATE_WINDOW_SECONDS:
            self._accepted.popleft()
        if len(self._accepted) >= self.config.max_calls_per_minute:
            raise ToolError("rate_limited", f"more than {self.config.max_calls_per_minute} calls within a minute; retry later")
        self._accepted.append(now)
        self._active += 1
        call = _Call(package)
        task = asyncio.create_task(self._perform(call, tool, arguments, payload))
        self._calls[task] = call
        task.add_done_callback(self._forget)
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            call.abort()
            raise

    def _forget(self, task: asyncio.Task) -> None:
        self._calls.pop(task, None)
        if not task.cancelled():
            task.exception()  # retrieved, even if the caller has gone

    def _encode(self, arguments: Any) -> bytes:
        if not isinstance(arguments, dict):
            raise ToolError("invalid_input", "arguments must be a JSON object")
        problem = json_problem(arguments)
        if problem:
            raise ToolError("invalid_input", f"arguments: {problem}")
        payload = json.dumps(arguments, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(payload) > self.config.max_input_bytes:
            raise ToolError("invalid_input", f"arguments exceed {self.config.max_input_bytes} bytes")
        return payload

    async def _perform(self, call: _Call, tool: str, arguments: dict[str, Any], payload: bytes) -> ToolResult:
        try:
            definition = await self._thread(self._prepare, call, arguments)
            if call.cancelled:
                raise ToolError("cancelled", "the call was cancelled before the tool started")
            value = await self._run(call, definition, payload)
            return ToolResult(tool, call.admission.revision, value)
        except ToolError:
            raise
        except LockError:
            raise ToolError("busy", "the library is being maintained; retry later") from None
        except UnavailableError as exc:
            raise ToolError("unavailable", str(exc)) from None
        except StateError:
            raise ToolError("integrity", "the library state could not be verified; contact the administrator") from None
        except OSError as exc:
            raise ToolError("internal", f"the call failed: {exc.strerror}") from None
        finally:
            if not await self._settle(call):
                self._unsettled.append(call)

    # -- before launch -----------------------------------------------------

    def _prepare(self, call: _Call, arguments: dict[str, Any]) -> ToolDefinition:
        """Admit the call, then verify exactly the pinned revision."""

        config, package = self.config, call.package
        if package in self.unsettled:
            raise ToolError("unavailable", "cleanup of a previous execution of the tool is not verified")
        try:
            call.admission = admit(config, package)
        except UnavailableError:
            if not reconcile(config, package):  # e.g. a leftover now proven idle
                call.admission = admit(config, package)
            else:
                raise
        revision = call.admission.revision
        snapshot = ToolState(package, PUBLISHED, revision, revision, f"{config.relative(config.published_dir)}/{package}/{revision}")
        check = inspect_snapshot(config, snapshot)
        if not check.ok or check.definition is None:
            raise ToolError("integrity", f"the published tool failed verification ({check.state}); contact the administrator")
        problem = argument_problem(check.definition.input_schema, arguments)
        if problem:
            raise ToolError("invalid_input", problem)
        return check.definition

    def _command(self, definition: ToolDefinition, revision: str, package: str) -> list[str]:
        entrypoint = str(snapshot_path(self.config, package, revision) / definition.entrypoint)
        if definition.runtime == PYTHON:
            # No bytecode into the snapshot, no user site, no PYTHON* settings.
            return [sys.executable, "-B", "-E", "-s", "-X", "utf8", entrypoint]
        if definition.runtime == BASH:
            shell = next((path for path in _BASH_PATHS if os.access(path, os.X_OK)), None)
            if shell is None:
                raise ToolError("launch_failed", "the Bash runtime is not available on this host")
            return [shell, "--noprofile", "--norc", entrypoint]
        return [entrypoint]

    def _environment(self, execution_id: str, scratch: Path) -> dict[str, str]:
        """A minimal environment instead of the service's own."""

        passed = {name: os.environ[name] for name in self.config.pass_environment if name in os.environ}
        return {
            "PATH": os.environ.get("PATH", _DEFAULT_PATH),
            "LANG": "C.UTF-8",
            "HOME": str(scratch),
            "TMPDIR": str(scratch),
            **passed,
            MARKER: execution_id,
        }

    # -- running -----------------------------------------------------------

    async def _run(self, call: _Call, definition: ToolDefinition, payload: bytes) -> Any:
        config, admission = self.config, call.admission
        execution_id = admission.execution.id
        timeout = min(definition.timeout_seconds or config.default_timeout_seconds, config.max_timeout_seconds)
        command = self._command(definition, admission.revision, call.package)
        scratch = Path(admission.execution.scratch)
        scratch.mkdir(mode=0o700)
        deadline = asyncio.get_running_loop().time() + timeout
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=scratch,
                env=self._environment(execution_id, scratch),
                start_new_session=True,
            )
        except OSError as exc:
            raise ToolError("launch_failed", f"the tool could not be started on this host ({exc.strerror})") from None
        call.session = (process.pid, start_time(process.pid) or 0)
        output = _Output(config.max_output_bytes, call.stop)
        call.readers = [
            asyncio.create_task(output.collect(process.stdout, True)),
            asyncio.create_task(output.collect(process.stderr, False)),
        ]
        feeder = asyncio.create_task(self._feed(process.stdin, payload))
        recorder = asyncio.create_task(self._thread(admission.record_process, process.pid))
        exited = asyncio.create_task(self._exit(process))
        stopped = asyncio.create_task(call.stop.wait())
        remaining = max(0.0, deadline - asyncio.get_running_loop().time())
        await asyncio.wait({exited, stopped}, timeout=remaining, return_when=asyncio.FIRST_COMPLETED)
        finished = exited.done()
        timed_out = not finished and not call.stop.is_set()

        # A finished tool may not leave background work: end its descendants.
        gone = await self._thread(
            lambda: stop_processes(execution_id, call.session, config.cleanup_grace_seconds, ask_first=not finished)
        )
        await asyncio.wait({exited, *call.readers}, timeout=config.cleanup_grace_seconds)
        ended = exited.done()
        for task in (feeder, stopped, exited):
            task.cancel()
        await asyncio.gather(feeder, stopped, exited, return_exceptions=True)
        try:
            await recorder
        except (HaaiToolsError, OSError):
            raise ToolError("internal", "the execution could not be recorded; its result was discarded") from None
        if not gone or not ended or not all(reader.done() for reader in call.readers):
            raise ToolError("cleanup_failed", "the tool was stopped, but its processes are not verifiably gone; it stays unavailable")
        if output.exceeded:
            raise ToolError("output_limit", f"the tool produced more than {config.max_output_bytes} bytes of output")
        if call.cancelled and not finished:
            raise ToolError("cancelled", "the call was cancelled and the tool was stopped")
        if timed_out:
            raise ToolError("timeout", f"the tool exceeded its time limit of {timeout:g} s and was stopped")
        if process.returncode != 0:
            raise self._failure(process.returncode, output.stderr_tail)
        return await self._thread(_parse_result, bytes(output.stdout))

    @staticmethod
    async def _exit(process: asyncio.subprocess.Process) -> None:
        """Wait for the direct child only: ``process.wait()`` may also wait
        for the pipes, which a descendant can keep open."""

        loop = asyncio.get_running_loop()
        try:
            fd = os.pidfd_open(process.pid)
        except ProcessLookupError:
            fd = None  # already reaped; asyncio is about to report the status
        if fd is not None:
            ended = asyncio.Event()
            loop.add_reader(fd, ended.set)
            try:
                await ended.wait()
            finally:
                loop.remove_reader(fd)
                os.close(fd)
        while process.returncode is None:  # a moment, until asyncio reaped it
            await asyncio.sleep(0.001)

    @staticmethod
    async def _feed(stdin: asyncio.StreamWriter, payload: bytes) -> None:
        try:
            stdin.write(payload)
            await stdin.drain()
        except OSError:
            pass  # the tool may legitimately exit without reading its input
        finally:
            stdin.close()

    def _failure(self, status: int, stderr: bytes) -> ToolError:
        """Error of a failed tool with the last line of its diagnostics."""

        lines = [line for line in stderr.decode("utf-8", "replace").splitlines() if line.strip()]
        last = _CONTROL.sub(" ", lines[-1]).strip() if lines else ""
        diagnostic = _ABSOLUTE_PATH.sub("<path>", last)[:_MAX_DIAGNOSTIC_CHARS]
        details = {"diagnostic": diagnostic} if diagnostic else {}
        if status < 0:
            try:
                name = signal.Signals(-status).name
            except ValueError:
                name = str(-status)
            return ToolError("tool_failed", f"the tool was terminated by signal {name}", **details)
        if status == 127 or _MISSING_DEPENDENCY.match(last):
            return ToolError("dependency_missing", "a program, module or library required by the tool is not available",
                             exit_status=status, **details)
        return ToolError("tool_failed", f"the tool failed with exit status {status}", exit_status=status, **details)

    # -- after the run -----------------------------------------------------

    async def _settle(self, call: _Call) -> bool:
        """Release the call's admission and capacity if nothing of it is
        left. False keeps both reserved."""

        if call.admission is not None:
            execution_id = call.admission.execution.id
            if not all(reader.done() for reader in call.readers):
                return False
            if call.session is not None and await self._thread(tool_processes, execution_id, call.session):
                return False
            await self._thread(remove_scratch, call.admission.execution.scratch)
            try:
                await self._thread(call.admission.release)
            except (HaaiToolsError, OSError):
                return False
        self._active -= 1
        return True

    async def _settle_all(self) -> None:
        """Try again to finish calls whose cleanup was not verified."""

        async with self._settling:
            for call in list(self._unsettled):
                if call.session is not None:
                    await self._thread(
                        lambda: stop_processes(call.admission.execution.id, call.session,
                                               self.config.cleanup_grace_seconds, ask_first=False)
                    )
                if call.readers:
                    await asyncio.wait(call.readers, timeout=0.1)
                if await self._settle(call):
                    self._unsettled.remove(call)


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate object key")
    return result


def _parse_result(data: bytes) -> Any:
    """Exactly one strict JSON value; anything else is a failure."""

    if not data.strip():
        raise ToolError("invalid_output", "the tool succeeded without printing a result")
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise ToolError("invalid_output", "the tool did not print exactly one valid JSON value") from None
    problem = json_problem(value)
    if problem:
        raise ToolError("invalid_output", f"the tool's result {problem}")
    return value
