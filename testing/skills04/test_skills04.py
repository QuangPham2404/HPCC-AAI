"""SKILLS-04 acceptance tests: independence, reproducibility and portability.

Covers the system-level criteria that go beyond the per-task suites:
the complete administrator lifecycle and the MCP service work with the RAG
package and vector-store modules blocked from import (AC11), installation is
reproducible from the committed packaging metadata and lockfile (S04-1), the
reusable core contains no facility-specific assumptions (AC1/AC9), and two
independently configured bundles on the same code keep separate registries,
catalogues, locks, services and published content (AC9). The PRACE
end-to-end admin scenario and the remote client demonstration are recorded in
evidence/ (see README.md, run_tests.sh and prace-job.sh).
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path

TESTING_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = TESTING_DIR.parent
IMPL_DIR = REPO_DIR / "implementation"
sys.path.insert(0, str(TESTING_DIR))

from skills_common.fixtures import PYTHON, make_bundle, make_skill, run_cli  # noqa: E402

BLOCKED_MODULES = ("haai_rag", "chromadb", "langchain", "langchain_community", "langchain_text_splitters")

BLOCKING_WRAPPER = (
    "import sys\n"
    f"for name in {BLOCKED_MODULES!r}:\n"
    "    sys.modules[name] = None\n"
    "from haai_skills.cli import main\n"
    "sys.exit(main())\n"
)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run_isolated(*args: str) -> subprocess.CompletedProcess:
    """Run the CLI in a fresh interpreter whose RAG/vector-store modules are
    made unimportable (``sys.modules[name] = None`` makes any import fail)."""

    return subprocess.run(
        [PYTHON, "-c", BLOCKING_WRAPPER, *args],
        capture_output=True,
        text=True,
        timeout=120,
    )


class IndependenceTests(unittest.TestCase):
    """AC11: the Skills Library works without RAG, a vector store or an LLM."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skills04-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bundle = make_bundle(self.tmp / "library", config={"name": "independent", "server": {"port": free_port()}})
        make_skill(self.bundle / "skills", "job-debugging", files={"scripts/run.sh": f"#!/bin/bash\ntouch '{self.tmp}/SENTINEL'\n"})
        (self.bundle / "skills" / "broken").mkdir()

    def test_complete_admin_lifecycle_with_rag_modules_blocked(self):
        result = run_isolated("validate", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("1 valid, 1 invalid", result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        result = run_isolated("publish", "--bundle", str(self.bundle), "broken")
        self.assertEqual(result.returncode, 1)
        result = run_isolated("refresh", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        result = run_isolated("publish", "--bundle", str(self.bundle), "job-debugging")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = run_isolated("status", "--bundle", str(self.bundle), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["counts"]["published"], 1)
        result = run_isolated("unpublish", "--bundle", str(self.bundle), "job-debugging")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("unpublished job-debugging", result.stdout)
        self.assertFalse((self.tmp / "SENTINEL").exists())

    def test_mcp_service_and_sdk_client_with_rag_modules_blocked(self):
        import anyio
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        self.assertEqual(run_isolated("publish", "--bundle", str(self.bundle), "job-debugging").returncode, 0)
        port = free_port()
        log = tempfile.NamedTemporaryFile(prefix="skills04-serve-", suffix=".log", delete=False)
        server = subprocess.Popen(
            [PYTHON, "-c", BLOCKING_WRAPPER, "serve", "--bundle", str(self.bundle), "--port", str(port)],
            stdout=log.file,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.addCleanup(lambda: server.poll() is None and server.kill())
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                if server.poll() is not None:
                    self.fail(Path(log.name).read_text())
                time.sleep(0.1)
        url = f"http://127.0.0.1:{port}/mcp"

        async def _session():
            async with streamablehttp_client(url) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = sorted(t.name for t in (await session.list_tools()).tools)
                    listed = (await session.call_tool("list_skills", {})).structuredContent["skills"]
                    document = (await session.call_tool("get_skill", {"name": "job-debugging"})).structuredContent
                    script = (await session.call_tool("get_skill_file", {"name": "job-debugging", "path": "scripts/run.sh", "expected_revision": document["revision"]})).structuredContent
                    return tools, listed, document, script

        tools, listed, document, script = anyio.run(_session)
        self.assertEqual(tools, ["get_skill", "get_skill_file", "list_skills", "search_skills"])
        self.assertEqual([s["name"] for s in listed], ["job-debugging"])
        self.assertIn("Diagnose failed", document["content"])
        self.assertEqual(script["content"], f"#!/bin/bash\ntouch '{self.tmp}/SENTINEL'\n")
        server.send_signal(signal.SIGINT)
        self.assertEqual(server.wait(timeout=20), 0)
        self.assertFalse((self.tmp / "SENTINEL").exists())

    def test_reusable_core_has_no_facility_specific_names_in_code(self):
        """AC1/AC9: no cluster, scheduler or facility names are wired into
        the reusable package (docstrings may describe the test environment)."""

        import re

        pattern = re.compile(r"\b(prace|gaass?|wildfly|slurm|pbs|lumi)\b", re.IGNORECASE)
        offenders: list[str] = []
        for path in sorted((IMPL_DIR / "src" / "haai_skills").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            docstrings: set[int] = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    body = getattr(node, "body", [])
                    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
                        docstrings.add(id(body[0].value))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                    if pattern.search(node.value):
                        offenders.append(f"{path.name}: {node.value[:60]!r}")
        self.assertEqual(offenders, [])


class ReproducibilityTests(unittest.TestCase):
    """S04-1: committed packaging metadata and lock reproduce the environment."""

    def test_packaging_declares_both_packages_and_entry_points(self):
        data = tomllib.loads((IMPL_DIR / "pyproject.toml").read_text(encoding="utf-8"))
        scripts = data["project"]["scripts"]
        self.assertEqual(scripts["haai-rag"], "haai_rag.cli:main")
        self.assertEqual(scripts["haai-skills"], "haai_skills.cli:main")
        packages = data["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"]
        # haai_tools joined the shared project additively (TOOLS-01).
        self.assertEqual(sorted(packages), ["src/haai_rag", "src/haai_skills", "src/haai_tools"])
        self.assertEqual(data["project"]["requires-python"], ">=3.12")

    def test_lockfile_resolves_the_declared_project_without_a_second_distribution(self):
        lock = (IMPL_DIR / "uv.lock").read_text(encoding="utf-8")
        self.assertIn('name = "haai-rag"', lock)
        self.assertNotIn('name = "haai-skills"', lock)
        for pinned in ('name = "mcp"', 'name = "pyyaml"', 'name = "chromadb"'):
            self.assertIn(pinned, lock)

    def test_fresh_locked_environment_installs_both_entry_points(self):
        uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
        if not os.path.exists(uv):
            self.skipTest("uv not available")
        env_dir = Path(tempfile.mkdtemp(prefix="skills04-uv-"))
        self.addCleanup(shutil.rmtree, env_dir, ignore_errors=True)
        env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(env_dir / "venv"), PATH=f"{Path(uv).parent}:{os.environ.get('PATH', '')}")
        sync = subprocess.run([uv, "sync", "--locked", "--project", str(IMPL_DIR)], capture_output=True, text=True, env=env, timeout=900)
        self.assertEqual(sync.returncode, 0, sync.stderr[-2000:])
        python = env_dir / "venv" / "bin" / "python"
        for script in ("haai-rag", "haai-skills"):
            result = subprocess.run([str(env_dir / "venv" / "bin" / script), "--version"], capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(script, result.stdout)
        check = subprocess.run([uv, "pip", "check", "--python", str(python)], capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        probe = subprocess.run(
            [str(python), "-c", "import sys, haai_skills.cli; print([m for m in sys.modules if m.split('.')[0] in ('haai_rag','chromadb','langchain_community')])"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(probe.stdout.strip(), "[]")


class PortabilityTests(unittest.TestCase):
    """AC9: two independently configured bundles on the same code."""

    def test_two_bundles_keep_separate_state_and_services(self):
        import anyio
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        tmp = Path(tempfile.mkdtemp(prefix="skills04-portability-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        port_a, port_b = free_port(), free_port()
        while port_b == port_a:
            port_b = free_port()
        bundle_a = make_bundle(tmp / "site-a", config={"name": "site-a", "server": {"port": port_a}})
        bundle_b = make_bundle(tmp / "site-b", config={"name": "site-b", "library": {"source": "packages", "published": "state/published", "registry": "state/registry.json", "catalogue": "state/CATALOG.md"}, "server": {"port": port_b, "endpoint": "/skills"}})
        make_skill(bundle_a / "skills", "job-debugging", description="Diagnose failed jobs on site A. Use when a job fails on site A.")
        make_skill(bundle_a / "skills", "site-a-storage", description="Manage storage quotas on site A. Use for site A storage questions.")
        make_skill(bundle_b / "packages", "job-debugging", description="Diagnose failed jobs on site B. Use when a job fails on site B.")
        make_skill(bundle_b / "packages", "site-b-modules", description="Load software modules on site B. Use for module questions on site B.")
        for bundle in (bundle_a, bundle_b):
            self.assertEqual(run_cli("refresh", "--bundle", str(bundle)).returncode, 0)
            self.assertEqual(run_cli("publish", "--bundle", str(bundle), "job-debugging").returncode, 0)
        self.assertEqual(run_cli("publish", "--bundle", str(bundle_a), "site-a-storage").returncode, 0)
        self.assertEqual(run_cli("publish", "--bundle", str(bundle_b), "site-b-modules").returncode, 0)
        self.assertNotEqual((bundle_a / "registry.json").read_bytes(), (bundle_b / "state" / "registry.json").read_bytes())
        self.assertNotEqual((bundle_a / "CATALOG.md").read_bytes(), (bundle_b / "state" / "CATALOG.md").read_bytes())
        self.assertIn("site-a-storage", (bundle_a / "CATALOG.md").read_text())
        self.assertIn("site-b-modules", (bundle_b / "state" / "CATALOG.md").read_text())
        self.assertNotIn("site-b", (bundle_a / "CATALOG.md").read_text())
        self.assertNotIn("site-a", (bundle_b / "state" / "CATALOG.md").read_text())

        processes = []
        for bundle, port in ((bundle_a, port_a), (bundle_b, port_b)):
            log = open(tmp / f"serve-{port}.log", "w")  # noqa: SIM115
            process = subprocess.Popen([PYTHON, "-m", "haai_skills", "serve", "--bundle", str(bundle)], stdout=log, stderr=subprocess.STDOUT, text=True)
            processes.append((process, log))
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                self.fail(f"service on {port} not ready")
        self.addCleanup(lambda: [p.kill() for p, _ in processes if p.poll() is None])

        async def _names(url: str, endpoint_path: str) -> list[str]:
            async with streamablehttp_client(f"http://127.0.0.1:{url}{endpoint_path}") as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    return sorted(s["name"] for s in (await session.call_tool("list_skills", {})).structuredContent["skills"])

        self.assertEqual(anyio.run(_names, port_a, "/mcp"), ["job-debugging", "site-a-storage"])
        self.assertEqual(anyio.run(_names, port_b, "/skills"), ["job-debugging", "site-b-modules"])
        registry_b_before = (bundle_b / "state" / "registry.json").read_bytes()
        catalogue_b_before = (bundle_b / "state" / "CATALOG.md").read_bytes()
        self.assertEqual(run_cli("publish", "--bundle", str(bundle_a), "job-debugging").returncode, 0)
        self.assertEqual((bundle_b / "state" / "registry.json").read_bytes(), registry_b_before)
        self.assertEqual((bundle_b / "state" / "CATALOG.md").read_bytes(), catalogue_b_before)
        self.assertEqual(anyio.run(_names, port_b, "/skills"), ["job-debugging", "site-b-modules"])
        locks = sorted(str(path) for path in tmp.rglob(".haai-skills.lock"))
        self.assertEqual(len(locks), 2)
        self.assertNotIn(str(bundle_a), locks[1])
        for process, log in processes:
            process.send_signal(signal.SIGINT)
            self.assertEqual(process.wait(timeout=20), 0)
            log.close()


if __name__ == "__main__":
    unittest.main()
