"""Shared helpers for the Skills Library test suites.

Every fixture is generated synthetically in a temporary directory at test
time; nothing here is committed as a pre-built bundle. Skill content is
deliberately minimal and carries no cluster-specific data.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

PYTHON = sys.executable

DEFAULT_DESCRIPTIONS = {
    "job-debugging": "Diagnose failed, pending or timeout batch jobs on the cluster scheduler. Use when a job fails, hangs or never starts.",
    "job-submission": "Prepare and submit batch jobs with resource requests. Use when a user asks how to run a job on the cluster.",
    "module-management": "Find, load and troubleshoot software environment modules. Use when a user needs an application or compiler module.",
}


def make_bundle(root: str | Path, config: dict[str, Any] | None = None, with_skills: bool = True) -> Path:
    """Create an empty library bundle (``skills/`` directory plus optional
    ``config.yaml``); return the bundle path."""

    bundle = Path(root)
    bundle.mkdir(parents=True, exist_ok=True)
    if with_skills:
        (bundle / "skills").mkdir(exist_ok=True)
    if config is not None:
        lines = []
        for key, value in config.items():
            if isinstance(value, dict):
                lines.append(f"{key}:")
                for sub_key, sub_value in value.items():
                    lines.append(f"  {sub_key}: {sub_value}")
            else:
                lines.append(f"{key}: {value}")
        (bundle / "config.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return bundle


def skill_markdown(
    name: str,
    description: str | None = None,
    body: str | None = None,
    *,
    extra: str = "",
    raw_frontmatter: str | None = None,
) -> str:
    """Render a synthetic ``SKILL.md``."""

    description = description or DEFAULT_DESCRIPTIONS.get(
        name, f"Work with {name.replace('-', ' ')} on the cluster. Use when a user asks about {name.replace('-', ' ')}."
    )
    if raw_frontmatter is not None:
        frontmatter = raw_frontmatter
    else:
        frontmatter = f"name: {name}\ndescription: >-\n  {textwrap.indent(description, '  ').strip()}\n"
        if extra:
            frontmatter += extra if extra.endswith("\n") else extra + "\n"
    if body is None:
        body = (
            f"# {name.replace('-', ' ').title()}\n\n"
            "1. Confirm the request with the user and check the site policy.\n"
            "2. Follow the checklist in [the reference guide](references/checklist.md).\n"
            "3. Report findings and escalate when the evidence is inconclusive.\n"
        )
    return f"---\n{frontmatter}---\n\n{body}"


def make_skill(
    skills_dir: str | Path,
    name: str,
    description: str | None = None,
    body: str | None = None,
    *,
    files: dict[str, str] | None = None,
    extra: str = "",
    raw_frontmatter: str | None = None,
    with_references: bool = True,
) -> Path:
    """Create one synthetic skill package under ``skills_dir`` and return
    its directory."""

    package = Path(skills_dir) / name
    package.mkdir(parents=True, exist_ok=True)
    (package / "SKILL.md").write_text(
        skill_markdown(name, description, body, extra=extra, raw_frontmatter=raw_frontmatter),
        encoding="utf-8",
    )
    if with_references:
        (package / "references").mkdir(exist_ok=True)
        (package / "references" / "checklist.md").write_text(
            "# Checklist\n\n- [x] Identify the job identifier\n- [ ] Read the logs\n", encoding="utf-8"
        )
    for rel, content in (files or {}).items():
        target = package / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return package


def populate(bundle: str | Path, names: tuple[str, ...] = ("job-debugging", "job-submission", "module-management")) -> Path:
    for name in names:
        make_skill(Path(bundle) / "skills", name)
    return Path(bundle)


def run_cli(*args: str, cwd: str | Path | None = None, python: str | None = None, timeout: int = 120) -> subprocess.CompletedProcess:
    """Run the CLI as a real subprocess via ``python -m haai_skills``."""

    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    return subprocess.run(
        [python or PYTHON, "-m", "haai_skills", *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )
