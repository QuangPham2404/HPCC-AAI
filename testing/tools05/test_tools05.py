"""TOOLS-05 system tests: packaging and independence, the complete
two-bundle administrator scenario, and handbooks versus implementation.

    cd testing/tools05 && <python> -m unittest discover -s . -p 'test_*.py' -v
"""

from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from importlib.metadata import entry_points
from pathlib import Path

TESTING = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TESTING))

import yaml  # noqa: E402

from tools_common.fixtures import (  # noqa: E402
    ECHO_SH, EMPTY, IMPL_DIR, PYTHON, REPO_ROOT, SUM_PY, compile_native, make_bundle, make_tool, run_cli, tree_state,
)
from tools_common.service import Service, connect, error_code, free_port, listed  # noqa: E402

from haai_tools import config as config_module  # noqa: E402
from haai_tools.cli import _build_parser  # noqa: E402
from haai_tools.config import load_config  # noqa: E402

ADMIN = REPO_ROOT / "docs/TOOLS-ADMIN-GUIDE.md"
RESEARCHER = REPO_ROOT / "docs/TOOLS-RESEARCHER-GUIDE.md"
BASELINE_LOCK = "f9ed7f54370df0abcc9506fdd9b994916d6ad8bcdf603f701bdbd165e4a8a540"
COMMANDS = {"validate", "refresh", "publish", "unpublish", "status", "serve"}


def blocks(path: Path, language: str) -> list[str]:
    return re.findall(rf"^```{language}\n(.*?)^```", path.read_text(encoding="utf-8"), flags=re.M | re.S)


class FoundationTests(unittest.TestCase):
    def test_lock_and_entry_points(self):
        self.assertEqual(hashlib.sha256((IMPL_DIR / "uv.lock").read_bytes()).hexdigest(), BASELINE_LOCK)
        scripts = tomllib.loads((IMPL_DIR / "pyproject.toml").read_text())["project"]["scripts"]
        self.assertEqual(set(scripts), {"haai-rag", "haai-skills", "haai-tools"})
        installed = {item.name for item in entry_points(group="console_scripts")}
        self.assertLessEqual(set(scripts), installed)
        for name in scripts:
            done = subprocess.run([str(Path(PYTHON).parent / name), "--version"], capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_no_dependency_on_other_components(self):
        allowed = {"haai_tools", "yaml", "jsonschema", "mcp", "uvicorn", "starlette", "httpx"} | set(sys.stdlib_module_names)
        for path in (IMPL_DIR / "src/haai_tools").glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                    [node.module] if isinstance(node, ast.ImportFrom) and not node.level else [])
                for name in names:
                    self.assertIn(name.split(".")[0], allowed, path.name)

    def test_works_with_other_components_blocked(self):
        with tempfile.TemporaryDirectory(prefix="tools05-") as root:
            bundle = make_bundle(Path(root) / "bundle")
            make_tool(bundle)
            code = (
                "import asyncio, sys\n"
                "class Block:\n"
                "    def find_spec(self, name, *_):\n"
                "        if name.split('.')[0] in ('haai_rag', 'haai_skills', 'chromadb', 'langchain_community', 'onnxruntime', 'openai', 'anthropic'):\n"
                "            raise ImportError('blocked: ' + name)\n"
                "sys.meta_path.insert(0, Block())\n"
                "import haai_tools.server\n"
                "from haai_tools.execution import Executor\n"
                "from haai_tools.library import Library\n"
                "library = Library(sys.argv[1]); library.refresh(); library.publish('calculate-sum')\n"
                "async def main():\n"
                "    async with Executor(library.config) as e:\n"
                "        print((await e.call('calculate_sum', {'a': 1, 'b': 2})).value)\n"
                "asyncio.run(main())\n"
            )
            done = subprocess.run([PYTHON, "-c", code, str(bundle)], capture_output=True, text=True, timeout=60)
            self.assertEqual((done.returncode, done.stdout), (0, "{'sum': 3}\n"), done.stderr)


class AdministratorScenarioTests(unittest.IsolatedAsyncioTestCase):
    """AC1–AC10 as one workflow through CLI and MCP, on two live services."""

    async def cli(self, command: str, bundle: Path, *args, expect: int = 0) -> str:
        done = await asyncio.to_thread(run_cli, command, "--bundle", bundle, *args)
        self.assertEqual(done.returncode, expect, done.stdout + done.stderr)
        return done.stdout + done.stderr

    async def test_two_bundles_end_to_end(self):
        temp = tempfile.TemporaryDirectory(prefix="tools05-")
        self.addCleanup(temp.cleanup)
        tmp = Path(temp.name).resolve()
        ports = free_port(), free_port()
        a = make_bundle(tmp / "cluster-a", {"name": "cluster-a", "server": {"port": ports[0]}, "execution": {"max_output_bytes": 4000}})
        layout = {"source": "packages", "published": "state/live", "registry": "state/registry.json", "catalogue": "docs/TOOLS.md"}
        b = make_bundle(tmp / "cluster-b", {"name": "cluster-b", "library": layout, "server": {"port": ports[1], "endpoint": "/tools/mcp"}},
                        source="packages")

        services = [Service(a).wait_ready(), Service(b).wait_ready()]
        for service in services:
            self.addCleanup(lambda s=service: s.stop() if s.process.poll() is None else None)

        make_tool(a)
        make_tool(a, "host-kernel", "#!/bin/bash\nprintf '{\"kernel\": \"%s\"}\\n' \"$(uname -s)\"\n", runtime="bash", schema=EMPTY)
        make_tool(a, "native-echo", compile_native(tmp / "native").read_bytes(), runtime="native")
        make_tool(a, "slow-answer", "import time\ntime.sleep(3)\nprint('\"finished\"')\n", schema=EMPTY)
        make_tool(a, "too-chatty", "print('x' * 9000)\n", schema=EMPTY)
        make_tool(a, "broken", runtime="perl")
        make_tool(b, "calculate-sum", SUM_PY.replace("'sum'", "'total'"), source="packages", description="Cluster B variant.")
        self.assertIn("E_RUNTIME", await self.cli("validate", a, expect=1))
        await self.cli("refresh", a)
        await self.cli("refresh", b)
        catalogue = (a / "CATALOG.md").read_text()
        self.assertEqual(catalogue.count("| Unpublished |"), 6)
        await self.cli("publish", a, "broken", expect=1)
        good = ("calculate-sum", "host-kernel", "native-echo", "slow-answer", "too-chatty")
        await asyncio.gather(*(self.cli("publish", a, name) for name in good), self.cli("publish", b, "calculate-sum"))

        async with connect(f"http://127.0.0.1:{ports[0]}/mcp") as one, connect(f"http://127.0.0.1:{ports[1]}/tools/mcp") as two:
            self.assertEqual(sorted(await listed(one)), sorted(name.replace("-", "_") for name in good))
            self.assertEqual({k: v.description for k, v in (await listed(two)).items()}, {"calculate_sum": "Cluster B variant."})
            numbers = {"a": 1, "b": 2}
            results = [(await s.call_tool("calculate_sum", numbers)).structuredContent["result"] for s in (one, two)]
            self.assertEqual(results, [{"sum": 3}, {"total": 3}])
            self.assertEqual((await one.call_tool("host_kernel", {})).structuredContent["result"], {"kernel": "Linux"})
            self.assertEqual((await one.call_tool("native_echo", numbers)).structuredContent["result"], {"native": numbers})
            self.assertEqual(await error_code(one, "too_chatty", {}), "output_limit")
            self.assertEqual(await error_code(one, "calculate_sum", {"a": 1}), "invalid_input")
            self.assertEqual(await error_code(two, "host_kernel", {}), "unavailable", "content of the other bundle")
            untouched = tree_state(b)

            call = asyncio.create_task(one.call_tool("slow_answer", {}))
            await asyncio.sleep(1)
            started = time.monotonic()
            withdrawal = asyncio.create_task(self.cli("unpublish", a, "slow-answer"))
            while json.loads((a / "registry.json").read_text())["tools"]["slow-answer"]["state"] != "withdrawing":
                self.assertLess(time.monotonic() - started, 10)
                await asyncio.sleep(0.02)
            self.assertEqual(await error_code(one, "slow_answer", {}), "unavailable")
            self.assertIsNone(await error_code(one, "calculate_sum", numbers))
            self.assertEqual((await call).structuredContent["result"], "finished")
            self.assertIn("withdrew slow-answer", await withdrawal)

            make_tool(a, code=SUM_PY.replace("'sum'", "'answer'"), description="Second version.")
            await self.cli("refresh", a)
            self.assertIn("source modified", await self.cli("status", a))
            self.assertEqual((await one.call_tool("calculate_sum", numbers)).structuredContent["result"], {"sum": 3})
            await self.cli("publish", a, "calculate-sum", expect=1)
            await self.cli("unpublish", a, "calculate-sum")
            await self.cli("publish", a, "calculate-sum")
            self.assertEqual((await listed(one))["calculate_sum"].description, "Second version.")
            self.assertEqual((await one.call_tool("calculate_sum", numbers)).structuredContent["result"], {"answer": 3})

            snapshot = a / json.loads((a / "registry.json").read_text())["tools"]["host-kernel"]["snapshot"]
            (snapshot / "tool.sh").chmod(0o644)
            (snapshot / "tool.sh").write_text("echo '\"tampered\"'\n")
            self.assertNotIn("host_kernel", await listed(one))
            self.assertEqual(await error_code(one, "host_kernel", {}), "integrity")
            self.assertIn("corrupt snapshot of host-kernel", await self.cli("status", a, expect=1))
            await self.cli("unpublish", a, "host-kernel")
            shutil.rmtree(a / "tools/host-kernel")
            shutil.rmtree(a / "tools/broken")
            self.assertIn("removed: broken, host-kernel", await self.cli("refresh", a))
            self.assertNotIn("host-kernel", (a / "CATALOG.md").read_text())

            for bundle in (a, b):
                self.assertIn("service    : running", await self.cli("status", bundle))
            await self.cli("serve", a, expect=1)
            self.assertEqual({k: v for k, v in tree_state(b).items() if ".haai-tools" not in k},
                             {k: v for k, v in untouched.items() if ".haai-tools" not in k}, "bundle B is unaffected")

        self.assertEqual([service.stop() for service in services], [0, 0])
        for bundle in (a, b):
            self.assertIn("service    : stopped", await self.cli("status", bundle))
            self.assertEqual(json.loads((bundle / ".haai-tools/executions.json").read_text())["executions"], [])
        self.assertEqual({p.name for p in a.iterdir()}, {"config.yaml", "tools", "published", "registry.json", "CATALOG.md", ".haai-tools"})
        self.assertEqual({p.name for p in (a / ".haai-tools").iterdir()},
                         {"state.lock", "maintenance.lock", "service.lock", "executions.json"}, "no call history is kept")


class HandbookTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="tools05-")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)

    def test_documented_configuration_is_the_default(self):
        example = next(text for text in blocks(ADMIN, "yaml") if "drain_wait_seconds" in text)
        documented, default = self.tmp / "prace-tools", self.tmp / "default" / "prace-tools"
        documented.mkdir()
        default.mkdir(parents=True)
        (documented / "config.yaml").write_text(example)

        def settings(bundle: Path) -> dict:
            root = str(bundle.resolve())
            return {k: str(v).replace(root, "") for k, v in load_config(bundle).settings().items() if k != "config_path"}

        self.assertEqual(settings(documented), settings(default))
        data = yaml.safe_load(example)
        self.assertEqual(set(data["execution"]), {*config_module.EXECUTION_BOUNDS, "pass_environment"})
        self.assertEqual(set(data["limits"]), set(config_module.LIMIT_BOUNDS))

    def test_documented_tool_works_with_the_documented_commands(self):
        bundle = self.tmp / "bundle"
        package = bundle / "tools/calculate-sum"
        package.mkdir(parents=True)
        (package / "tool.yaml").write_text(next(t for t in blocks(ADMIN, "yaml") if "entrypoint" in t))
        (package / "tool.py").write_text(blocks(ADMIN, "python")[0])
        done = subprocess.run([PYTHON, "-B", str(package / "tool.py")], input='{"a": 2, "b": 3}', capture_output=True, text=True)
        self.assertEqual(json.loads(done.stdout), {"sum": 5})
        script = "\n".join(line for text in blocks(ADMIN, "bash") if "CATALOG.md" in text for line in text.splitlines())
        done = subprocess.run(["bash", "-euc", script], capture_output=True, text=True, timeout=60,
                              env={"BUNDLE": str(bundle), "PATH": f"{Path(PYTHON).parent}:/usr/bin:/bin", "HOME": str(self.tmp)})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("published calculate-sum", done.stdout)

    def test_commands_options_error_codes_and_links(self):
        parser = _build_parser()
        choices = next(action.choices for action in parser._actions if action.choices)
        self.assertEqual(set(choices), COMMANDS)
        admin, researcher = ADMIN.read_text(), RESEARCHER.read_text()
        self.assertEqual(set(re.findall(r"^\| `(\w+)` \| `haai-tools", admin, flags=re.M)), COMMANDS)
        for text in (admin, researcher):
            for line in re.findall(r"haai-tools (\w+) --bundle[^`\n]*", text):
                self.assertIn(line, COMMANDS)
        known = {option for sub in choices.values() for action in sub._actions for option in action.option_strings}
        used = set(re.findall(r"haai-tools [^`\n]*?(--[a-z-]+)", admin)) | {"--assume-idle", "--json"}
        self.assertLessEqual(used, known | {"--version", "--help"})
        source = (IMPL_DIR / "src/haai_tools/execution.py").read_text()
        codes = set(re.findall(r'ToolError\(\s*"(\w+)"', source))
        self.assertGreater(len(codes), 12)
        reference = (IMPL_DIR / "README.md").read_text()
        for code in codes:
            self.assertIn(f"`{code}`", researcher)
            self.assertIn(f"`{code}`", reference)
        for page in (ADMIN, RESEARCHER, REPO_ROOT / "README.md", IMPL_DIR / "README.md"):
            for link in re.findall(r"\]\((?!https?://|#)([^)#\s]+)", page.read_text()):
                self.assertTrue((page.parent / link).exists(), f"{page.name}: {link}")


if __name__ == "__main__":
    unittest.main()
