#!/usr/bin/env python
"""Minimal reproduction of the project-lead review findings F1–F3.

Prints the observed behaviour of the installed ``haai_skills`` package for
each reviewed case in one disposable temporary directory and exits 1 while
any finding reproduces, 0 when none does.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from skills_common.fixtures import make_bundle, make_skill  # noqa: E402

from haai_skills.errors import HaaiSkillsError  # noqa: E402
from haai_skills.library import Library  # noqa: E402

NAME = "audit-skill"
A = "Approved description A for the audit skill. Use when auditing."
B = "Draft description B for the audit skill. Use when drafting."


def published(root: Path) -> tuple[Path, Library]:
    bundle = make_bundle(root)
    make_skill(bundle / "skills", NAME, A)
    library = Library(bundle)
    library.publish(NAME)
    return bundle, library


def attempt(label: str, call):
    try:
        value = call()
        print(f"    {label}: accepted")
        return value
    except HaaiSkillsError as exc:
        print(f"    {label}: refused ({type(exc).__name__})")
        return None


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="skills04-fix-repro-"))
    found: dict[str, bool] = {}
    try:
        print("F1  publish A, edit source to B, refresh")
        bundle, library = published(tmp / "f1")
        make_skill(bundle / "skills", NAME, B)
        library.refresh()
        listed = library.list_published()[0].description
        got = library.get_skill(NAME).metadata["description"]
        print(f"    list: {listed!r}\n    get : {got!r}")
        found["F1 draft metadata in discovery"] = listed != A

        print("F2a registry snapshot forged to skills/audit-skill, unpublish")
        bundle, library = published(tmp / "f2a")
        registry = json.loads((bundle / "registry.json").read_text())
        registry["skills"][NAME]["snapshot"] = f"skills/{NAME}"
        (bundle / "registry.json").write_text(json.dumps(registry))
        attempt("get_skill", lambda: library.get_skill(NAME))
        attempt("unpublish", lambda: library.unpublish(NAME))
        survived = (bundle / "skills" / NAME / "SKILL.md").exists()
        print(f"    editable source survives: {survived}")
        found["F2a unpublish deletes the source"] = not survived

        print("F2b published/audit-skill is a symlink to a sibling outside the bundle, publish")
        bundle = make_bundle(tmp / "f2b")
        make_skill(bundle / "skills", NAME, A)
        outside = tmp / "f2b-outside"
        outside.mkdir()
        (bundle / "published").mkdir()
        (bundle / "published" / NAME).symlink_to(outside, target_is_directory=True)
        library = Library(bundle)
        attempt("publish", lambda: library.publish(NAME))
        written = len(list(outside.iterdir()))
        print(f"    entries written outside the bundle: {written}")
        found["F2b publish writes outside the bundle"] = written > 0

        print("F3  edit the active published SKILL.md in place")
        bundle, library = published(tmp / "f3")
        revision = library.get_skill(NAME).revision
        target = bundle / "published" / NAME / revision / "SKILL.md"
        target.write_text(target.read_text() + "\nTAMPERED\n")
        document = attempt("get_skill with the original expected_revision", lambda: library.get_skill(NAME, revision))
        print(f"    status integrity_ok: {library.status().integrity_ok}; listed: {len(library.list_published())}")
        found["F3 modified content served under the approved revision"] = document is not None and "TAMPERED" in document.content
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for label, reproduced in found.items():
        print(f"{'REPRODUCED' if reproduced else 'not reproduced'}  {label}")
    return 1 if any(found.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
