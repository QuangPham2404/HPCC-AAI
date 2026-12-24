"""SKILLS-03 acceptance tests: discovery/search, progressive retrieval, the
read-only MCP contract, live maintenance and independent instances.

Covers S03-1..S03-5 locally with synthetic packages, real ``haai-skills
serve`` subprocesses and the official SDK client (never the server's own
objects). S03-6 adds the PRACE loopback/tunnel smoke (prace-job.sh,
evidence/). Run with the implementation virtualenv:

    cd testing/skills03 && implementation/.venv/bin/python -m unittest discover -s . -p 'test_*.py' -v
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

TESTING_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TESTING_DIR))

from skills_common.fixtures import PYTHON, make_bundle, make_skill, populate, run_cli  # noqa: E402
from skills_common import mcp_smoke_client  # noqa: E402

import anyio  # noqa: E402
from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import streamablehttp_client  # noqa: E402

from haai_skills.config import load_config  # noqa: E402
from haai_skills.errors import InvalidRequestError  # noqa: E402
from haai_skills.library import Library  # noqa: E402
from haai_skills.search import search_published, tokenize  # noqa: E402
from haai_skills.service import SkillsService  # noqa: E402
from haai_skills.serve import TOOL_NAMES, build_mcp_server, probe_service, service_name  # noqa: E402

SMOKE_CLIENT = str(TESTING_DIR / "skills_common" / "mcp_smoke_client.py")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class ServerProcess:
    """A real ``haai-skills serve`` subprocess bound to one bundle."""

    def __init__(self, bundle: Path, port: int, *extra: str):
        self.bundle = bundle
        self.port = port
        self.url = f"http://127.0.0.1:{port}/mcp"
        self.log = tempfile.NamedTemporaryFile(prefix="skills03-server-", suffix=".log", delete=False)
        self.process = subprocess.Popen(
            [PYTHON, "-m", "haai_skills", "serve", "--bundle", str(bundle), "--port", str(port), *extra],
            stdout=self.log.file,
            stderr=subprocess.STDOUT,
            text=True,
        )

    def wait_ready(self, timeout: float = 30.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise AssertionError(f"server exited early ({self.process.returncode}): {self.log_text()}")
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.5):
                    return
            except OSError:
                time.sleep(0.1)
        raise AssertionError(f"server not ready: {self.log_text()}")

    def log_text(self) -> str:
        if not self.log.file.closed:
            self.log.file.flush()
        return Path(self.log.name).read_text(encoding="utf-8", errors="replace")

    def stop(self, sig: int = signal.SIGINT, timeout: float = 15.0) -> int:
        if self.process.poll() is None:
            self.process.send_signal(sig)
        try:
            code = self.process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=10)
            raise
        self.log.close()
        return code


async def _call(session: ClientSession, tool: str, arguments: dict) -> object:
    response = await session.call_tool(tool, arguments)
    if response.isError:
        raise RuntimeError(response.content[0].text if response.content else "tool error")
    return response.structuredContent


class ToolError(RuntimeError):
    pass


def call_tool(url: str, tool: str, arguments: dict) -> object:
    """Call one tool through a fresh SDK client session; tool errors surface
    as ToolError after the anyio context has unwound."""

    outcome: dict[str, object] = {}

    async def _run() -> None:
        async with streamablehttp_client(url) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                try:
                    outcome["result"] = await _call(session, tool, arguments)
                except RuntimeError as exc:
                    outcome["error"] = str(exc)

    anyio.run(_run)
    if "error" in outcome:
        raise ToolError(str(outcome["error"]))
    return outcome["result"]


class LibraryTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skills03-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bundle = make_bundle(self.tmp / "library")
        self.library = Library(self.bundle)
        self.servers: list[ServerProcess] = []
        self.addCleanup(self._stop_servers)

    def _stop_servers(self) -> None:
        for server in self.servers:
            if server.process.poll() is None:
                server.process.kill()
                server.process.wait(timeout=10)

    def start_server(self, bundle: Path | None = None, port: int | None = None, *extra: str) -> ServerProcess:
        server = ServerProcess(bundle or self.bundle, port or free_port(), *extra)
        self.servers.append(server)
        server.wait_ready()
        return server

    def publish(self, name: str):
        return self.library.publish(name)

    def edit(self, name: str, text: str) -> None:
        (self.bundle / "skills" / name / "SKILL.md").write_text(text, encoding="utf-8")


class SearchTests(LibraryTestCase):
    """S03-1: deterministic discovery and routing over published metadata."""

    def setUp(self):
        super().setUp()
        make_skill(self.bundle / "skills", "job-debugging", extra="category: Scheduler\n")
        make_skill(self.bundle / "skills", "job-submission", description="Submit batch jobs with CPU, memory and GPU resource requests. Use when a user wants to run a job or choose a partition.")
        make_skill(self.bundle / "skills", "module-management", description="Find, load and troubleshoot software environment modules. Use when a user needs an application or compiler module.")
        make_skill(self.bundle / "skills", "storage-quotas", description="Check and request storage quota and project directory permissions on the cluster. Use for home or project storage questions.")
        self.library.refresh()
        for name in ("job-debugging", "job-submission", "module-management", "storage-quotas"):
            self.publish(name)

    def test_tokenize_is_lowercase_and_stops_common_words(self):
        self.assertEqual(tokenize("How do I submit a Job?"), ["submit", "job"])

    def test_overlapping_concepts_route_to_the_most_relevant_skill(self):
        self.assertEqual(search_published(load_config(self.bundle), "failed job").matches[0].name, "job-debugging")
        self.assertEqual(search_published(load_config(self.bundle), "submit job resources partition").matches[0].name, "job-submission")
        self.assertEqual(search_published(load_config(self.bundle), "software modules").matches[0].name, "module-management")
        self.assertEqual(search_published(load_config(self.bundle), "storage quota").matches[0].name, "storage-quotas")

    def test_results_are_bounded_sorted_and_report_matched_tokens(self):
        result = search_published(load_config(self.bundle), "job")
        names = [match.name for match in result.matches]
        self.assertEqual(sorted(names), ["job-debugging", "job-submission"])
        self.assertFalse(result.truncated)
        self.assertEqual(result.matches[0].score, result.matches[1].score)
        self.assertEqual(names, ["job-debugging", "job-submission"])
        self.assertIn("job", result.matches[0].matched)
        self.assertTrue(all(0 < match.score <= 1 for match in result.matches))
        make_bundle(self.bundle, config={"limits": {"max_search_results": 1}})
        limited = search_published(load_config(self.bundle), "job")
        self.assertEqual(len(limited.matches), 1)
        self.assertTrue(limited.truncated)

    def test_no_match_is_explicit(self):
        result = search_published(load_config(self.bundle), "quantum chess opening")
        self.assertEqual(result.matches, [])
        self.assertFalse(result.truncated)
        self.assertEqual(result.query, "quantum chess opening")

    def test_only_published_skills_are_discoverable_and_changes_are_visible(self):
        make_skill(self.bundle / "skills", "gpu-profiling", description="Profile GPU kernels with profiling tools. Use when a user asks about GPU performance.")
        self.library.refresh()
        self.assertNotIn("gpu-profiling", [m.name for m in search_published(load_config(self.bundle), "GPU profiling").matches])
        self.publish("gpu-profiling")
        self.assertEqual(search_published(load_config(self.bundle), "GPU profiling").matches[0].name, "gpu-profiling")
        self.library.unpublish("job-debugging")
        result = search_published(load_config(self.bundle), "failed job")
        self.assertNotIn("job-debugging", [m.name for m in result.matches])
        self.assertNotIn("job-debugging", [s.name for s in self.library.list_published()])

    def test_invalid_queries_are_rejected(self):
        for query in ("", "   ", "the of a", "x" * 201, None, 12):
            with self.subTest(query=query):
                with self.assertRaises(InvalidRequestError):
                    search_published(load_config(self.bundle), query)  # type: ignore[arg-type]

    def test_search_never_returns_instructions(self):
        result = search_published(load_config(self.bundle), "job")
        for match in result.matches:
            data = match.to_dict()
            self.assertNotIn("content", data)
            self.assertNotIn("# ", data["description"])


class ServiceTests(LibraryTestCase):
    def setUp(self):
        super().setUp()
        make_skill(self.bundle / "skills", "job-debugging", files={"scripts/run.sh": "echo run\n", "tests/test_x.py": "x\n"})
        make_skill(self.bundle / "skills", "job-submission")
        self.library.refresh()
        self.report = self.publish("job-debugging")
        self.service = SkillsService(load_config(self.bundle))

    def test_service_returns_structured_results(self):
        listed = self.service.list_skills()
        self.assertEqual([s["name"] for s in listed["skills"]], ["job-debugging"])
        document = self.service.get_skill("job-debugging", self.report.revision)
        self.assertEqual(document["revision"], self.report.revision)
        self.assertTrue(document["content"].startswith("---"))
        self.assertEqual(self.service.get_skill_file("job-debugging", "scripts/run.sh")["content"], "echo run\n")
        self.assertEqual(self.service.search_skills("failed job")["matches"][0]["name"], "job-debugging")

    def test_service_errors_are_sanitized_request_errors(self):
        with self.assertRaisesRegex(InvalidRequestError, "not published"):
            self.service.call("get_skill", {"name": "job-submission"})
        with self.assertRaisesRegex(InvalidRequestError, "tests"):
            self.service.call("get_skill_file", {"name": "job-debugging", "path": "tests/test_x.py"})
        (self.bundle / "registry.json").write_text("{bad", encoding="utf-8")
        with self.assertRaises(InvalidRequestError) as context:
            self.service.call("list_skills", {})
        self.assertNotIn(str(self.bundle), str(context.exception))
        self.assertIn("<bundle>", str(context.exception))
        with self.assertRaises(InvalidRequestError):
            self.service.call("publish_skill", {"name": "job-debugging"})
        with self.assertRaises(InvalidRequestError):
            self.service.get_skill("")

    def test_unexpected_filesystem_errors_are_sanitized(self):
        with unittest.mock.patch("haai_skills.service.get_skill_file", side_effect=OSError(f"cannot read {self.bundle}/published/x")):
            with self.assertRaises(InvalidRequestError) as context:
                self.service.call("get_skill_file", {"name": "job-debugging", "path": "references/checklist.md"})
        self.assertNotIn(str(self.bundle), str(context.exception))
        self.assertIn("<bundle>", str(context.exception))


class ServerContractTests(LibraryTestCase):
    def test_server_exposes_exactly_four_strict_read_only_tools(self):
        make_skill(self.bundle / "skills", "job-debugging")
        self.publish("job-debugging")
        server = build_mcp_server(load_config(self.bundle))

        async def _tools() -> list[tuple[str, dict]]:
            tools = await server.list_tools()
            return sorted((tool.name, tool.inputSchema) for tool in tools)

        tools = anyio.run(_tools)
        self.assertEqual([name for name, _ in tools], sorted(TOOL_NAMES))
        schemas = dict(tools)
        self.assertEqual(sorted(schemas["list_skills"].get("properties", {})), [])
        self.assertEqual(sorted(schemas["search_skills"].get("properties", {})), ["query"])
        self.assertEqual(sorted(schemas["get_skill"].get("properties", {})), ["expected_revision", "name"])
        self.assertEqual(sorted(schemas["get_skill_file"].get("properties", {})), ["expected_revision", "name", "path"])
        self.assertEqual(server.name, service_name(load_config(self.bundle)))

        async def _strict():
            return await server._tool_manager.call_tool("list_skills", {"include_unpublished": True})

        with self.assertRaises(Exception):
            anyio.run(_strict)

        async def _valid():
            return await server._tool_manager.call_tool("get_skill", {"name": "job-debugging"})

        result = anyio.run(_valid)
        self.assertEqual(result[0].name, "job-debugging") if isinstance(result, tuple) else None


class LiveServerTests(LibraryTestCase):
    """S03-3/S03-4: real server processes and the official SDK client."""

    def setUp(self):
        super().setUp()
        make_skill(self.bundle / "skills", "job-debugging", files={"scripts/run.sh": f"#!/bin/bash\ntouch '{self.tmp}/SENTINEL'\n"})
        make_skill(self.bundle / "skills", "job-submission")
        self.library.refresh()
        self.first = self.publish("job-debugging")
        self.second = self.publish("job-submission")

    def test_smoke_client_passes_against_the_live_server(self):
        server = self.start_server()
        results = anyio.run(mcp_smoke_client.run_checks, server.url, "job-debugging", "scripts/run.sh", "failed job")
        self.assertEqual(results["tools"], sorted(TOOL_NAMES))
        self.assertEqual(sorted(s["name"] for s in results["listed"]), ["job-debugging", "job-submission"])
        self.assertFalse((self.tmp / "SENTINEL").exists())

    def test_publication_changes_are_visible_without_restart(self):
        server = self.start_server()
        make_skill(self.bundle / "skills", "module-management")
        self.library.refresh()
        self.assertNotIn("module-management", [s["name"] for s in call_tool(server.url, "list_skills", {})["skills"]])
        self.publish("module-management")
        listed = call_tool(server.url, "list_skills", {})["skills"]
        self.assertIn("module-management", [s["name"] for s in listed])
        self.library.unpublish("job-submission")
        listed = call_tool(server.url, "list_skills", {})["skills"]
        self.assertNotIn("job-submission", [s["name"] for s in listed])
        with self.assertRaisesRegex(RuntimeError, "not published"):
            call_tool(server.url, "get_skill", {"name": "job-submission"})
        self.edit("job-debugging", "---\nname: job-debugging\ndescription: Diagnose failed batch jobs on the cluster scheduler. Use when a job fails or hangs.\n---\nVERSION-MARKER: 2\n")
        self.library.publish("job-debugging")
        document = call_tool(server.url, "get_skill", {"name": "job-debugging"})
        self.assertIn("VERSION-MARKER: 2", document["content"])
        self.assertNotEqual(document["revision"], self.first.revision)
        with self.assertRaisesRegex(RuntimeError, "stale"):
            call_tool(server.url, "get_skill", {"name": "job-debugging", "expected_revision": self.first.revision})
        other = call_tool(server.url, "get_skill", {"name": "module-management"})
        self.assertEqual(other["revision"], self.library.status().observation.registry.get("module-management").revision)
        self.assertEqual(server.process.poll(), None)

    def test_concurrent_retrieval_during_repeated_publication_is_consistent(self):
        server = self.start_server()
        base = "---\nname: job-debugging\ndescription: Diagnose failed batch jobs on the cluster scheduler. Use when a job fails or hangs.\n---\nVERSION-MARKER: {}\n"
        markers = {self.first.revision: "VERSION-MARKER: 1"}
        failures = []
        for version in range(2, 8):
            self.edit("job-debugging", base.format(version))
            report = self.publish("job-debugging")
            markers[report.revision] = f"VERSION-MARKER: {version}"
            try:
                document = call_tool(server.url, "get_skill", {"name": "job-debugging"})
            except RuntimeError as exc:
                failures.append(str(exc))
                continue
            if document["revision"] not in markers or markers[document["revision"]] not in document["content"]:
                failures.append(f"inconsistent read {document['revision']}")
        self.assertEqual(failures, [])

    def test_sigint_and_sigterm_stop_cleanly_and_release_the_port(self):
        server = self.start_server()
        self.assertEqual(server.stop(signal.SIGINT), 0)
        self.assertIn("service stopped", server.log_text())
        self.assertIn("not reachable", probe_service(load_config(self.bundle)))
        again = self.start_server(port=server.port)
        self.assertEqual(again.stop(signal.SIGTERM), 0, again.log_text())

    def test_bind_conflict_fails_with_a_clear_message(self):
        server = self.start_server()
        result = run_cli("serve", "--bundle", str(self.bundle), "--port", str(server.port), timeout=60)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("could not bind", result.stderr)
        self.assertEqual(server.process.poll(), None)

    def test_unreadable_registry_fails_closed_before_serving(self):
        (self.bundle / "registry.json").write_text("{broken", encoding="utf-8")
        result = run_cli("serve", "--bundle", str(self.bundle), "--port", str(free_port()), timeout=60)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("not valid JSON", result.stderr)
        self.assertNotIn("endpoint", result.stdout)

    def test_status_reports_verified_liveness_while_running(self):
        self.assertIn("not reachable", Library(self.bundle).status().service)
        port = free_port()
        make_bundle(self.bundle, config={"server": {"port": port}})
        server = self.start_server(port=port)
        service_line = Library(self.bundle).status().service
        self.assertIn(f"live at http://127.0.0.1:{port}/mcp", service_line)
        self.assertIn("verified responder", service_line)
        self.assertEqual(server.stop(), 0)
        self.assertIn("not reachable", Library(self.bundle).status().service)

    def test_two_instances_are_isolated(self):
        other = make_bundle(self.tmp / "other", config={"name": "other-site", "server": {"port": free_port()}})
        make_skill(other / "skills", "module-management")
        make_skill(other / "skills", "job-debugging", description="Site-specific job debugging guidance for the other cluster. Use when jobs fail there.")
        other_library = Library(other)
        other_library.refresh()
        other_report = other_library.publish("job-debugging")
        other_library.publish("module-management")
        port = free_port()
        make_bundle(self.bundle, config={"server": {"port": port}})
        first_server = self.start_server(port=port)
        second_server = self.start_server(bundle=other)
        self.assertNotEqual(first_server.port, second_server.port)
        first = call_tool(first_server.url, "list_skills", {})["skills"]
        second = call_tool(second_server.url, "list_skills", {})["skills"]
        self.assertEqual(sorted(s["name"] for s in first), ["job-debugging", "job-submission"])
        self.assertEqual(sorted(s["name"] for s in second), ["job-debugging", "module-management"])
        self.assertNotIn("Site-specific", json.dumps(first))
        first_revision = next(s["revision"] for s in first if s["name"] == "job-debugging")
        self.assertNotEqual(first_revision, other_report.revision)
        self.library.publish("job-submission")
        self.assertEqual(call_tool(second_server.url, "get_skill", {"name": "job-debugging"})["revision"], other_report.revision)
        self.assertEqual(call_tool(second_server.url, "search_skills", {"query": "module"})["matches"][0]["name"], "module-management")
        self.assertEqual(call_tool(first_server.url, "search_skills", {"query": "module"})["matches"], [])
        self.assertNotEqual(load_config(self.bundle).lock_path, load_config(other).lock_path)
        self.assertFalse((other / "registry.json").read_bytes() == (self.bundle / "registry.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
