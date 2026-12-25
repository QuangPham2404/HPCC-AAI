"""TOOLS-01 acceptance tests: configuration, package discovery, non-executing
validation, content identity, packaging and import independence.

    cd testing/tools01 && <python> -m unittest discover -s . -p 'test_*.py' -v
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools_common.fixtures import (  # noqa: E402
    ECHO_SH, EMPTY, FAKE_ELF, IMPL_DIR, NUMBERS, PYTHON, SUM_PY, make_bundle, make_tool, run_cli, tree_state,
)

from haai_tools.config import load_config  # noqa: E402
from haai_tools.errors import ConfigError, InvalidRequestError, LibraryError  # noqa: E402
from haai_tools.library import Library  # noqa: E402
from haai_tools.manifest import package_name, tool_name, valid_package_name  # noqa: E402
from haai_tools.package import inspect_package  # noqa: E402
from haai_tools.schema import argument_problem, check_input_schema, json_problem  # noqa: E402


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="tools01-")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.bundle = make_bundle(self.tmp / "bundle")

    def config(self, text: str) -> None:
        (self.bundle / "config.yaml").write_text(text, encoding="utf-8")

    def codes(self, name: str = "calculate-sum") -> set[str]:
        return {item.code for item in Library(self.bundle).validate_one(name).errors}


class ConfigTests(TempCase):
    def test_defaults_without_config_file(self):
        config = load_config(self.bundle)
        self.assertEqual(config.name, "bundle")
        self.assertEqual(config.source_dir, self.bundle / "tools")
        self.assertEqual(config.published_dir, self.bundle / "published")
        self.assertEqual(config.registry_path, self.bundle / "registry.json")
        self.assertEqual(config.catalogue_path, self.bundle / "CATALOG.md")
        self.assertEqual(config.endpoint, "http://127.0.0.1:8012/mcp")
        self.assertEqual((config.default_timeout_seconds, config.max_timeout_seconds), (5, 10))
        self.assertIsNone(config.config_path)

    def test_custom_layout_and_values(self):
        self.config(
            "name: site-b\nlibrary: {source: packages, published: state/published, registry: state/r.json, "
            "catalogue: docs/CAT.md}\nserver: {host: '::1', port: 9100, endpoint: /site/tools}\n"
            "execution: {default_timeout_seconds: 1, max_timeout_seconds: 2.5, pass_environment: [LD_LIBRARY_PATH]}\n"
            "limits: {max_packages: 3}\n"
        )
        config = load_config(self.bundle)
        self.assertEqual(config.source_dir, self.bundle / "packages")
        self.assertEqual(config.registry_path, self.bundle / "state/r.json")
        self.assertEqual(config.endpoint, "http://[::1]:9100/site/tools")
        self.assertEqual(config.max_timeout_seconds, 2.5)
        self.assertEqual(config.pass_environment, ("LD_LIBRARY_PATH",))
        self.assertEqual(config.max_packages, 3)

    def test_relative_paths_do_not_depend_on_the_working_directory(self):
        self.config("library: {source: ./packages/../packages}\n")
        (self.bundle / "packages").mkdir()
        done = run_cli("validate", "--bundle", self.bundle, cwd="/")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(str(self.bundle / "packages"), done.stdout)

    def test_invalid_settings_are_rejected(self):
        cases = {
            "unknown top": "extra: 1\n",
            "unknown nested": "server: {hosts: x}\n",
            "section type": "server: [1]\n",
            "not a mapping": "- a\n",
            "bad yaml": "name: [\n",
            "duplicate key": "name: a\nname: b\n",
            "alias": "name: &x a\nlibrary: {source: *x}\n",
            "name type": "name: 5\n",
            "name newline": 'name: "a\\nb"\n',
            "public bind": "server: {host: 0.0.0.0}\n",
            "port range": "server: {port: 70000}\n",
            "port bool": "server: {port: true}\n",
            "endpoint": "server: {endpoint: 'mcp?x'}\n",
            "zero timeout": "execution: {default_timeout_seconds: 0}\n",
            "infinite timeout": "execution: {max_timeout_seconds: .inf}\n",
            "nan timeout": "execution: {max_timeout_seconds: .nan}\n",
            "huge timeout": "execution: {max_timeout_seconds: 100000}\n",
            "default above max": "execution: {default_timeout_seconds: 9, max_timeout_seconds: 3}\n",
            "concurrency": "execution: {max_concurrent_executions: 0}\n",
            "concurrency float": "execution: {max_concurrent_executions: 1.5}\n",
            "rate": "execution: {max_calls_per_minute: -1}\n",
            "output": "execution: {max_output_bytes: 99999999999}\n",
            "environment name": "execution: {pass_environment: ['A=B']}\n",
            "environment reserved": "execution: {pass_environment: [HAAI_TOOLS_EXECUTION]}\n",
            "limit": "limits: {max_package_files: 0}\n",
            "limit null": "limits: {max_package_files: null}\n",
            "path type": "library: {source: 3}\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                self.config(text)
                self.assertRaises(ConfigError, load_config, self.bundle)
                self.assertEqual(run_cli("validate", "--bundle", self.bundle).returncode, 2)

    def test_oversized_config_is_rejected(self):
        self.config("# " + "x" * 70000)
        self.assertRaises(ConfigError, load_config, self.bundle)

    def test_paths_outside_the_bundle_or_overlapping_are_rejected(self):
        cases = [
            "source: ../tools", "source: /etc", "source: .", "published: tools", "published: tools/published",
            "registry: tools/registry.json", "registry: CATALOG.md", "catalogue: published/CATALOG.md",
            "registry: config.yaml", "published: .haai-tools", "registry: .haai-tools/r.json", "source: ''",
            "source: a/../../outside",
        ]
        for case in cases:
            with self.subTest(case):
                key, value = case.split(": ", 1)
                self.config(f"library: {{{key}: {value}}}\n")
                self.assertRaises(ConfigError, load_config, self.bundle)

    def test_missing_bundle(self):
        self.assertRaises(ConfigError, load_config, self.tmp / "absent")

    def test_symlinked_locations_are_refused_before_resolution(self):
        """SKILLS-04-FIX lesson: a link inside the bundle must be seen, not
        resolved away, whether its target is inside or outside the bundle."""

        sentinel = self.tmp / "sentinel"
        sentinel.mkdir()
        (sentinel / "keep.txt").write_text("keep")
        inside = self.bundle / "elsewhere"
        inside.mkdir()
        for target in (sentinel, inside):
            for name in ("tools", "published", ".haai-tools", "state"):
                with self.subTest(link=name, target=target.name):
                    if name == "state":
                        self.config("library: {registry: state/registry.json}\n")
                    link = self.bundle / name
                    if name == "tools":
                        link.rmdir()
                    link.symlink_to(target)
                    before = tree_state(self.tmp)
                    self.assertRaises(ConfigError, load_config, self.bundle)
                    self.assertEqual(run_cli("validate", "--bundle", self.bundle).returncode, 2)
                    self.assertEqual(tree_state(self.tmp), before)
                    link.unlink()
                    (self.bundle / "config.yaml").unlink(missing_ok=True)
                    (self.bundle / "tools").mkdir(exist_ok=True)
        for name in ("registry.json", "CATALOG.md", "config.yaml"):
            with self.subTest(link=name):
                (self.bundle / name).symlink_to(sentinel / "keep.txt")
                self.assertRaises(ConfigError, load_config, self.bundle)
                (self.bundle / name).unlink()

    def test_symlink_to_the_bundle_itself_is_only_another_spelling(self):
        (self.tmp / "alias").symlink_to(self.bundle)
        self.config(f"library: {{source: {self.tmp / 'alias' / 'tools'}}}\n")
        self.assertEqual(load_config(self.tmp / "alias").source_dir, self.bundle / "tools")

    def test_link_created_after_loading_is_refused_at_use(self):
        library = Library(self.bundle)
        make_tool(self.bundle)
        self.assertTrue(library.validate_one("calculate-sum").valid)
        (self.bundle / "tools").rename(self.bundle / "moved")
        (self.bundle / "tools").symlink_to(self.bundle / "moved")
        self.assertRaises(LibraryError, library.validate)
        self.assertRaises(LibraryError, library.validate_one, "calculate-sum")

    def test_non_regular_config_is_refused_without_blocking(self):
        os.mkfifo(self.bundle / "config.yaml")
        self.assertRaises(ConfigError, load_config, self.bundle)


class DiscoveryTests(TempCase):
    def test_empty_library_is_valid(self):
        done = run_cli("validate", "--bundle", self.bundle)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("0 valid, 0 invalid", done.stdout)

    def test_missing_source_is_an_actionable_error(self):
        (self.bundle / "tools").rmdir()
        done = run_cli("validate", "--bundle", self.bundle)
        self.assertEqual(done.returncode, 1)
        self.assertIn("create it", done.stderr)

    def test_all_runtimes_in_deterministic_order(self):
        make_tool(self.bundle, "zeta", FAKE_ELF, runtime="native", entrypoint="bin/zeta")
        make_tool(self.bundle, "echo-json", ECHO_SH, runtime="bash", schema=EMPTY)
        make_tool(self.bundle, files={"references/notes.md": "notes\n", "tests/test_x.py": "raise SystemExit(1)\n"})
        report = Library(self.bundle).validate()
        self.assertEqual([p.name for p in report.packages], ["calculate-sum", "echo-json", "zeta"])
        self.assertEqual(report.invalid_count, 0, [p.errors for p in report.packages])
        self.assertEqual(report.by_name("calculate-sum").definition.name, "calculate_sum")
        self.assertEqual(report.by_name("calculate-sum").file_count, 4)

    def test_adding_and_removing_directories_needs_no_command(self):
        library = Library(self.bundle)
        package = make_tool(self.bundle)
        self.assertEqual(len(library.validate().packages), 1)
        shutil.rmtree(package)
        self.assertEqual(library.validate().packages, [])

    def test_unrelated_entries_are_reported_not_ignored(self):
        make_tool(self.bundle)
        (self.bundle / "tools" / "README.md").write_text("x")
        (self.bundle / "tools" / ".hidden").mkdir()
        (self.bundle / "tools" / "linked").symlink_to(self.bundle / "tools" / "calculate-sum")
        report = Library(self.bundle).validate()
        self.assertEqual(report.valid_count, 1)
        self.assertEqual({p.name: p.errors[0].code for p in report.packages if not p.valid},
                         {"README.md": "E_NOT_DIRECTORY", ".hidden": "E_DIRECTORY_NAME", "linked": "E_SYMLINK"})

    def test_package_count_is_bounded(self):
        self.config("limits: {max_packages: 2}\n")
        for index in range(3):
            make_tool(self.bundle, f"tool-{index}")
        self.assertRaises(LibraryError, Library(self.bundle).validate)

    def test_names_that_are_paths_are_refused(self):
        make_tool(self.bundle)
        for name in ("../tools/calculate-sum", "/etc", ".", "", "calculate_sum", "A", "a--b", "a\n"):
            with self.subTest(name):
                self.assertRaises(InvalidRequestError, Library(self.bundle).validate_one, name)
        self.assertEqual(run_cli("validate", "--bundle", self.bundle, "../x").returncode, 2)

    def test_two_bundles_are_independent(self):
        other = make_bundle(self.tmp / "other", {"library": {"source": "pkgs"}}, source="pkgs")
        make_tool(self.bundle)
        make_tool(other, "site-probe", ECHO_SH, runtime="bash", schema=EMPTY, source="pkgs")
        self.assertEqual([p.name for p in Library(self.bundle).validate().packages], ["calculate-sum"])
        self.assertEqual([p.name for p in Library(other).validate().packages], ["site-probe"])


class ManifestTests(TempCase):
    def test_name_mapping_is_one_to_one(self):
        self.assertEqual(tool_name("calculate-sum"), "calculate_sum")
        self.assertEqual(package_name("calculate_sum"), "calculate-sum")
        for bad in ("calculate-sum", "Calc", "_x", "x_", "a__b", "", "1x", "a/b", "x" * 65, None):
            self.assertIsNone(package_name(bad), bad)
        self.assertFalse(valid_package_name("x" * 65))

    def test_invalid_fields(self):
        cases = {
            "E_NAME": {"claimed_name": "other"},
            "E_MISSING_FIELD": {"description": None},
            "E_UNKNOWN_FIELD": {"command": "rm"},
            "E_DESCRIPTION": {"description": " "},
            "E_RUNTIME": {"runtime": "perl", "entrypoint": "tool.py"},
            "E_TIMEOUT": {"timeout_seconds": 0},
            "E_SCHEMA": {"input_schema": {"type": "array"}},
        }
        for code, overrides in cases.items():
            with self.subTest(code):
                make_tool(self.bundle, **overrides)
                self.assertIn(code, self.codes())
        for overrides in ({"description": "x" * 1025}, {"description": 7}, {"timeout_seconds": "5"},
                          {"timeout_seconds": float("inf")}, {"timeout_seconds": 11}, {"runtime": ["bash"]},
                          {"input_schema": None}, {"claimed_name": 3}):
            with self.subTest(overrides):
                make_tool(self.bundle, **overrides)
                self.assertTrue(self.codes())
        make_tool(self.bundle, timeout_seconds=10)
        self.assertEqual(self.codes(), set())

    def test_malformed_yaml(self):
        package = make_tool(self.bundle)
        for text in (b"name: [", b"- list", b"", b"\xff\xfe", b"a: 1\na: 2", b"name: !!python/object:os.system x",
                     b"x: &a [1]\ny: *a", b"1: x", b"{" * 5000):
            with self.subTest(text[:20]):
                (package / "tool.yaml").write_bytes(text)
                self.assertTrue(self.codes())
        (package / "tool.yaml").unlink()
        self.assertEqual(self.codes(), {"E_MISSING_MANIFEST"})
        (package / "tool.yaml").write_text("# " + "x" * 70000)
        self.assertEqual(self.codes(), {"E_MANIFEST"})

    def test_duplicate_names_are_rejected_without_blocking_the_owner(self):
        make_tool(self.bundle)
        make_tool(self.bundle, "other-tool", claimed_name="calculate_sum")
        report = Library(self.bundle).validate()
        self.assertTrue(report.by_name("calculate-sum").valid)
        self.assertEqual([w.code for w in report.by_name("calculate-sum").warnings], ["W_NAME_CONFLICT"])
        self.assertEqual({e.code for e in report.by_name("other-tool").errors}, {"E_NAME", "E_DUPLICATE_NAME"})

    def test_entrypoints(self):
        cases = {
            "missing": ({"entrypoint": "absent.py"}, "E_ENTRYPOINT_MISSING"),
            "absolute": ({"entrypoint": "/bin/true"}, "E_ENTRYPOINT"),
            "traversal": ({"entrypoint": "../calculate-sum/tool.py"}, "E_ENTRYPOINT"),
            "dot": ({"entrypoint": "./tool.py"}, "E_ENTRYPOINT"),
            "manifest": ({"entrypoint": "tool.yaml"}, "E_ENTRYPOINT"),
            "directory": ({"entrypoint": "references"}, "E_ENTRYPOINT_MISSING"),
            "wrong runtime": ({"runtime": "bash", "entrypoint": "tool.py"}, "E_ENTRYPOINT_TYPE"),
            "script as native": ({"runtime": "native", "entrypoint": "tool.py"}, "E_ENTRYPOINT_TYPE"),
        }
        for label, (overrides, code) in cases.items():
            with self.subTest(label):
                shutil.rmtree(self.bundle / "tools" / "calculate-sum", ignore_errors=True)
                package = make_tool(self.bundle, files={"references/a.md": "a"})
                manifest = (package / "tool.yaml").read_text()
                for key, value in overrides.items():
                    manifest = re.sub(rf"^{key}: .*$", f"{key}: {value}", manifest, flags=re.M)
                (package / "tool.yaml").write_text(manifest)
                self.assertIn(code, self.codes())

    def test_native_needs_execute_permission(self):
        package = make_tool(self.bundle, code=FAKE_ELF, runtime="native")
        self.assertEqual(self.codes(), set())
        (package / "tool").chmod(0o644)
        self.assertEqual(self.codes(), {"E_ENTRYPOINT_MODE"})


class SchemaTests(unittest.TestCase):
    def node(self, **node):
        return {"type": "object", "properties": {"x": node}, "additionalProperties": False}

    def test_supported_schemas(self):
        for schema in (
            NUMBERS, EMPTY, {"type": "object", "additionalProperties": False},
            self.node(type="string", enum=["a", "b"], minLength=1, maxLength=5, title="t", description="d"),
            self.node(type="integer", minimum=0, exclusiveMaximum=5),
            self.node(type="array", items={"type": "boolean"}, minItems=1, maxItems=3),
            self.node(type="object", properties={"y": {"type": "number"}}, additionalProperties=False),
        ):
            self.assertEqual(check_input_schema(schema), [], schema)

    def test_unsupported_or_malformed_schemas(self):
        deep = {"type": "string"}
        for _ in range(8):
            deep = {"type": "array", "items": deep}
        bad = [
            None, [], {}, {"type": "string"}, {"type": "object"}, {"type": "object", "additionalProperties": True},
            {**EMPTY, "$ref": "https://example.invalid/schema.json"}, {**EMPTY, "$defs": {}}, {**EMPTY, "allOf": []},
            {**EMPTY, "required": ["x"]}, {**EMPTY, "required": "x"}, {**EMPTY, "properties": []},
            self.node(), self.node(type=["string", "null"]), self.node(type="null"),
            self.node(type="string", pattern="(a+)+$"), self.node(type="string", format="uri"),
            self.node(type="string", default="x"), self.node(type="string", minimum=1),
            self.node(type="string", enum=[]), self.node(type="string", enum=[1]), self.node(type="string", enum=["a", "a"]),
            self.node(type="string", minLength=5, maxLength=1), self.node(type="string", maxLength=-1),
            self.node(type="integer", minimum=1.5), self.node(type="number", minimum=5, maximum=1),
            self.node(type="number", minimum=float("nan")), self.node(type="number", minimum=True),
            self.node(type="array"), self.node(type="array", items=[{"type": "string"}]),
            self.node(type="object", properties={}), deep and self.node(**deep), self.node(type="string", description="x" * 2000),
            {"type": "object", "properties": {"1x": {"type": "string"}}, "additionalProperties": False},
            {"type": "object", "properties": {f"p{i}": {"type": "string"} for i in range(250)}, "additionalProperties": False},
            self.node(type="string", description="x" * 1000, enum=["y" * 20000]),
        ]
        for schema in bad:
            with self.subTest(str(schema)[:80]):
                self.assertTrue(check_input_schema(schema))

    def test_arguments(self):
        self.assertIsNone(argument_problem(NUMBERS, {"a": 1, "b": 2.5}))
        for bad in ({}, {"a": 1}, {"a": 1, "b": "2"}, {"a": 1, "b": True}, {"a": 1, "b": 2, "c": 3}, [], None):
            self.assertIsNotNone(argument_problem(NUMBERS, bad), bad)
        self.assertLess(len(argument_problem(NUMBERS, {"a": 1, "b": "x" * 5000})), 400)

    def test_strict_json_values(self):
        nested: list = []
        for _ in range(5000):
            nested = [nested]
        self.assertIsNone(json_problem({"a": [1, None, True, "é", 1.5]}))
        for bad in (float("inf"), {"a": float("nan")}, "\ud800", {"\ud800": 1}, {1: 2}, nested, {"a": object()}):
            self.assertIsNotNone(json_problem(bad))


class PackageSafetyTests(TempCase):
    def test_unsafe_entries(self):
        def socket_file(package):
            sock = socket.socket(socket.AF_UNIX)
            self.addCleanup(sock.close)
            cwd = os.getcwd()
            os.chdir(package)
            try:
                sock.bind("s")
            finally:
                os.chdir(cwd)

        def deep(package):
            (package / "/".join("d" * 14)).mkdir(parents=True)

        cases = {
            "E_SYMLINK": lambda p: (p / "link.py").symlink_to("tool.py"),
            "E_HIDDEN_ENTRY": lambda p: (p / ".env").write_text("x"),
            "E_BYTECODE": lambda p: (p / "__pycache__").mkdir(),
            "E_BAD_NAME": lambda p: (p / "a\nb").write_text("x"),
            "E_PRIVILEGED_MODE": lambda p: (p / "tool.py").chmod(0o4755),
            "E_TOO_DEEP": deep,
            "E_SPECIAL_FILE": lambda p: os.mkfifo(p / "fifo"),
        }
        for code, spoil in cases.items():
            with self.subTest(code):
                shutil.rmtree(self.bundle / "tools" / "calculate-sum", ignore_errors=True)
                spoil(make_tool(self.bundle))
                report = Library(self.bundle).validate_one("calculate-sum")
                self.assertIn(code, {e.code for e in report.errors})
                self.assertIsNone(report.checksum)
        with self.subTest("socket"):
            shutil.rmtree(self.bundle / "tools" / "calculate-sum")
            socket_file(make_tool(self.bundle))
            self.assertIn("E_SPECIAL_FILE", self.codes())

    def test_symlinked_entrypoint_manifest_and_directory(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "tool.py").write_text(SUM_PY)
        for name in ("tool.py", "tool.yaml", "lib"):
            with self.subTest(name):
                shutil.rmtree(self.bundle / "tools" / "calculate-sum", ignore_errors=True)
                package = make_tool(self.bundle)
                (package / name).unlink(missing_ok=True)
                (package / name).symlink_to(outside if name == "lib" else outside / "tool.py")
                self.assertIn("E_SYMLINK", self.codes())

    def test_non_utf8_name_is_reported(self):
        package = make_tool(self.bundle)
        with open(os.fsencode(package) + b"/bad\xff", "wb"):
            pass
        done = run_cli("validate", "--bundle", self.bundle, "--json")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(json.loads(done.stdout)["packages"][0]["errors"][0]["code"], "E_BAD_NAME")

    def test_limits(self):
        self.config("limits: {max_package_files: 5, max_package_bytes: 2000}\n")
        package = make_tool(self.bundle)
        self.assertEqual(self.codes(), set())
        (package / "big").write_bytes(b"x" * 2001)
        self.assertEqual(self.codes() - {"E_MISSING_MANIFEST"}, {"E_PACKAGE_TOO_LARGE"})
        (package / "big").unlink()
        for index in range(4):
            (package / f"d{index}").mkdir()
        self.assertIn("E_TOO_MANY_FILES", self.codes())

    def test_unreadable_file_is_reported(self):
        package = make_tool(self.bundle)
        (package / "tool.py").chmod(0)
        self.assertIn("E_UNREADABLE", self.codes())

    def test_validation_never_executes_or_writes(self):
        marker = self.tmp / "marker"
        make_tool(self.bundle, code=f"open({str(marker)!r}, 'w')\n",
                  files={"conftest.py": f"open({str(marker)!r}, 'w')\n", "tests/test_a.py": f"open({str(marker)!r}, 'w')\n"})
        make_tool(self.bundle, "bash-tool", f"#!/bin/bash\ntouch {marker}\n", runtime="bash", schema=EMPTY)
        before = tree_state(self.tmp)
        for extra in ((), ("--json",), ("calculate-sum",)):
            self.assertEqual(run_cli("validate", "--bundle", self.bundle, *extra).returncode, 0)
        self.assertFalse(marker.exists())
        self.assertEqual(tree_state(self.tmp), before)


class IdentityTests(TempCase):
    def checksum(self, path: Path) -> str:
        report = inspect_package(path, load_config(self.bundle), name="calculate-sum")
        self.assertTrue(report.valid, report.errors)
        return report.checksum

    def test_identity_is_deterministic_and_covers_everything(self):
        package = make_tool(self.bundle, files={"data/a.txt": "one", "tests/t.py": "pass"})
        original = self.checksum(package)
        self.assertRegex(original, r"^[0-9a-f]{64}$")
        copy = self.tmp / "copy"
        shutil.copytree(package, copy)
        for path in copy.rglob("*"):
            os.utime(path, (1, 1))
        (copy / "data/a.txt").chmod(0o444)
        self.assertEqual(self.checksum(copy), original, "timestamps and write permission are not identity")

        changes = {
            "support bytes": lambda: (copy / "data/a.txt").write_text("two"),
            "maintainer test": lambda: (copy / "tests/t.py").write_text("raise"),
            "manifest": lambda: (copy / "tool.yaml").write_text((copy / "tool.yaml").read_text().replace("numeric", "decimal")),
            "execute bit": lambda: (copy / "tool.py").chmod(0o755),
            "added file": lambda: (copy / "new.txt").write_text(""),
            "added directory": lambda: (copy / "empty").mkdir(),
            "renamed file": lambda: (copy / "data/a.txt").rename(copy / "data/b.txt"),
            "removed file": lambda: (copy / "tests/t.py").unlink(),
        }
        seen = {original}
        for label, change in changes.items():
            with self.subTest(label):
                shutil.rmtree(copy)
                shutil.copytree(package, copy)
                change()
                value = self.checksum(copy)
                self.assertNotIn(value, seen)
                seen.add(value)


class CliTests(TempCase):
    def test_human_and_json_reports(self):
        make_tool(self.bundle)
        (self.bundle / "tools" / "broken").mkdir()
        done = run_cli("validate", "--bundle", self.bundle)
        self.assertEqual(done.returncode, 1)
        self.assertIn("1 valid, 1 invalid", done.stdout)
        self.assertRegex(done.stdout, r"FAIL broken .*\n\s+error\s+E_MISSING_MANIFEST")
        report = json.loads(run_cli("validate", "--bundle", self.bundle, "--json").stdout)
        self.assertEqual((report["valid"], report["invalid"]), (1, 1))
        one = run_cli("validate", "--bundle", self.bundle, "calculate-sum", "--json")
        self.assertEqual(one.returncode, 0)
        self.assertEqual(json.loads(one.stdout)["tool_name"], "calculate_sum")
        self.assertEqual(run_cli("validate", "--bundle", self.bundle, "absent").returncode, 1)

    def test_usage_help_and_version(self):
        self.assertEqual(run_cli().returncode, 2)
        self.assertEqual(run_cli("validate").returncode, 2)
        self.assertIn("validate", run_cli("--help").stdout)
        self.assertRegex(run_cli("--version").stdout, r"^haai-tools \d")


class PackagingTests(TempCase):
    def test_three_entry_points_share_one_environment(self):
        for script in ("haai-tools", "haai-skills", "haai-rag"):
            done = subprocess.run([Path(PYTHON).parent / script, "--version"], capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn(script, done.stdout)
        data = tomllib.loads((IMPL_DIR / "pyproject.toml").read_text())
        self.assertEqual(data["project"]["scripts"]["haai-tools"], "haai_tools.cli:main")

    def test_validation_works_with_other_components_blocked(self):
        """No RAG, Skills, database or model import, and no running service."""

        make_tool(self.bundle)
        program = (
            "import sys\n"
            "blocked = ('haai_rag', 'haai_skills', 'chromadb', 'langchain_community', 'langchain_text_splitters', 'onnxruntime')\n"
            "for name in blocked: sys.modules[name] = None\n"
            "from haai_tools.cli import main\n"
            f"code = main(['validate', '--bundle', {str(self.bundle)!r}])\n"
            "sys.exit(code)\n"
        )
        done = subprocess.run([PYTHON, "-c", program], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_reusable_core_contains_no_site_assumptions(self):
        pattern = re.compile(r"\b(prace|slurm|pbs|lumi|nvidia|amd)\b", re.IGNORECASE)
        for path in sorted((IMPL_DIR / "src" / "haai_tools").glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    self.assertIsNone(pattern.search(node.value), f"{path.name}: {node.value[:60]!r}")
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    names = [alias.name for alias in node.names] + [getattr(node, "module", "") or ""]
                    self.assertFalse([n for n in names if n.startswith(("haai_rag", "haai_skills"))], path.name)

    def test_validation_of_a_full_library_is_fast(self):
        for index in range(50):
            make_tool(self.bundle, f"tool-{index}", files={"data.bin": b"x" * 100_000})
        started = time.monotonic()
        self.assertEqual(Library(self.bundle).validate().valid_count, 50)
        self.assertLess(time.monotonic() - started, 10)


if __name__ == "__main__":
    unittest.main()
