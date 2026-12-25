"""Start and stop a real ``haai-tools serve`` process, and use it through an
independent official MCP SDK client."""

from __future__ import annotations

import contextlib
import queue
import signal
import socket
import subprocess
import threading
import time
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from .fixtures import PYTHON


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Service:
    """One foreground service process with captured output."""

    def __init__(self, bundle: Any) -> None:
        self.process = subprocess.Popen(
            [PYTHON, "-m", "haai_tools", "serve", "--bundle", str(bundle)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, stdin=subprocess.DEVNULL,
        )
        self.lines: list[str] = []
        self._queue: queue.Queue = queue.Queue()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        for line in self.process.stdout:
            self.lines.append(line)
            self._queue.put(line)
        self._queue.put(None)

    def wait_ready(self, timeout: float = 30) -> "Service":
        deadline = time.monotonic() + timeout
        while (line := self._queue.get(timeout=max(0.1, deadline - time.monotonic()))) is not None:
            if "stop      :" in line:
                return self
        raise AssertionError(f"the service did not start: {self.output}")

    @property
    def output(self) -> str:
        return "".join(self.lines)

    def stop(self, signum: int = signal.SIGTERM, timeout: float = 30) -> int:
        if self.process.poll() is None:
            self.process.send_signal(signum)
        return self.finish(timeout)

    def finish(self, timeout: float = 30) -> int:
        try:
            status = self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            raise
        self._reader.join(5)
        self.process.stdout.close()
        return status


@contextlib.asynccontextmanager
async def connect(url: str):
    async with streamable_http_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


async def listed(session: ClientSession) -> dict[str, Any]:
    return {tool.name: tool for tool in (await session.list_tools()).tools}


async def error_code(session: ClientSession, name: str, arguments: dict[str, Any]) -> str | None:
    """Error code of a call, or None when it succeeded."""

    result = await session.call_tool(name, arguments)
    return result.structuredContent["error"]["code"] if result.isError else None
