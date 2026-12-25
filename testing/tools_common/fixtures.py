"""Shared synthetic fixtures of the Software Tools test suites.

Everything is generated in a temporary directory at test time: harmless tool
packages, bundles and sentinel files. Nothing here is a tool catalogue.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

PYTHON = sys.executable
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
IMPL_DIR = REPO_ROOT / "implementation"

NUMBERS = {
    "type": "object",
    "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
    "required": ["a", "b"],
    "additionalProperties": False,
}
EMPTY = {"type": "object", "properties": {}, "additionalProperties": False}

SUM_PY = (
    "import json, sys\n"
    "args = json.load(sys.stdin)\n"
    "print(json.dumps({'sum': args['a'] + args['b']}))\n"
)
ECHO_SH = "#!/bin/bash\nset -eu\ninput=$(cat)\nprintf '{\"echo\": %s}\\n' \"$input\"\n"
FAKE_ELF = b"\x7fELF" + b"\0" * 60  # structurally a binary; never executed


def make_bundle(root: str | Path, config: dict[str, Any] | None = None, source: str = "tools") -> Path:
    bundle = Path(root)
    (bundle / source).mkdir(parents=True, exist_ok=True)
    if config is not None:
        (bundle / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    return bundle


def make_tool(
    bundle: str | Path,
    name: str = "calculate-sum",
    code: str | bytes = SUM_PY,
    *,
    runtime: str = "python",
    schema: Any = None,
    description: str = "Calculate the sum of two numeric inputs.",
    entrypoint: str | None = None,
    files: dict[str, str | bytes] | None = None,
    source: str = "tools",
    claimed_name: Any = None,
    **overrides: Any,
) -> Path:
    """Write one package. ``overrides`` (and ``claimed_name`` for ``name``)
    replace manifest fields; a value of ``None`` drops the field."""

    package = Path(bundle) / source / name
    package.mkdir(parents=True, exist_ok=True)
    entrypoint = entrypoint or {"python": "tool.py", "bash": "tool.sh", "native": "tool"}.get(str(runtime), "tool.py")
    manifest = {
        "name": claimed_name or name.replace("-", "_"),
        "description": description,
        "runtime": runtime,
        "entrypoint": entrypoint,
        "input_schema": NUMBERS if schema is None else schema,
        **overrides,
    }
    manifest = {key: value for key, value in manifest.items() if value is not None}

    class Plain(yaml.SafeDumper):
        def ignore_aliases(self, data: Any) -> bool:
            return True

    (package / "tool.yaml").write_text(yaml.dump(manifest, Dumper=Plain, sort_keys=False), encoding="utf-8")
    for rel, content in {entrypoint: code, **(files or {})}.items():
        target = package / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    if runtime == "native":
        (package / entrypoint).chmod(0o755)
    return package


def run_cli(*args: Any, cwd: str | Path | None = None, timeout: float = 120) -> subprocess.CompletedProcess:
    """Run the CLI as a real subprocess via ``python -m haai_tools``."""

    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    return subprocess.run(
        [PYTHON, "-m", "haai_tools", *map(str, args)],
        cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env,
    )


def tree_state(root: str | Path) -> dict[str, str]:
    """Every entry below ``root`` with kind, mode and content (never following
    symlinks), for exact before/after comparisons."""

    state: dict[str, str] = {}
    for directory, dirs, files in os.walk(root):
        for name in (*dirs, *files):
            path = Path(directory) / name
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                value = f"link {os.readlink(path)}"
            elif stat.S_ISREG(info.st_mode):
                value = f"file {info.st_mode & 0o7777:o} {hashlib.sha256(path.read_bytes()).hexdigest()}"
            else:
                value = f"other {stat.S_IFMT(info.st_mode):o} {info.st_mode & 0o7777:o}"
            state[path.relative_to(root).as_posix()] = value
    return state


NATIVE_SOURCE = r"""
/* Synthetic native fixture: copies its JSON stdin into {"native": ...}. */
#include <stdio.h>
int main(void) {
    char buffer[65536];
    size_t size = fread(buffer, 1, sizeof buffer, stdin);
    printf("{\"native\": ");
    fwrite(buffer, 1, size, stdout);
    printf("}\n");
    return 0;
}
"""


def compile_native(target: Path, source: str = NATIVE_SOURCE) -> Path:
    """Compile the reviewed native fixture. A missing compiler is a failure,
    not a skip: the native runtime must be verified."""

    compiler = shutil.which("cc") or shutil.which("gcc")
    if compiler is None:
        raise AssertionError("no C compiler available: the required native runtime check is blocked")
    unit = target.with_suffix(".c")
    unit.write_text(source, encoding="utf-8")
    subprocess.run([compiler, "-O1", "-o", str(target), str(unit)], check=True, capture_output=True, timeout=60)
    unit.unlink()
    return target
