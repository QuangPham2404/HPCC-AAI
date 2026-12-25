#!/usr/bin/env python
"""Minimal reproduction of the follow-up review cases G1–G3 (symlinked
generated state).

G1 and G2 use a fresh CLI process, G3 a library object configured before the
replacement (like a running service). Works in one disposable temporary
directory; exits 1 while any case reproduces, 0 when none does.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from skills_common.fixtures import make_bundle, make_skill, run_cli  # noqa: E402

from haai_skills.errors import HaaiSkillsError  # noqa: E402
from haai_skills.library import Library  # noqa: E402

NAME = "audit-skill"


def bundle_at(root: Path) -> Path:
    bundle = make_bundle(root)
    make_skill(bundle / "skills", NAME)
    return bundle


def publish(bundle: Path) -> None:
    result = run_cli("publish", "--bundle", str(bundle), NAME)
    output = (result.stdout + result.stderr).strip().replace(str(bundle.parent), "<tmp>")
    print(f"    publish exit {result.returncode}: {output.splitlines()[0]}")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="skills04-followup-"))
    found: dict[str, bool] = {}
    try:
        print("G1  published/ -> unrelated/ inside the bundle before the CLI starts, publish")
        bundle = bundle_at(tmp / "g1")
        (bundle / "unrelated").mkdir()
        (bundle / "unrelated" / "notes.txt").write_text("unrelated\n")
        (bundle / "published").symlink_to("unrelated", target_is_directory=True)
        publish(bundle)
        entries = sorted(p.name for p in (bundle / "unrelated").iterdir())
        print(f"    unrelated/ now holds: {entries}")
        found["G1 publication writes into an unrelated directory"] = entries != ["notes.txt"]

        print("G2  CATALOG.md -> NOTES.md inside the bundle before the CLI starts, publish")
        bundle = bundle_at(tmp / "g2")
        (bundle / "NOTES.md").write_text("unrelated notes\n")
        (bundle / "CATALOG.md").symlink_to("NOTES.md")
        publish(bundle)
        first = (bundle / "NOTES.md").read_text().splitlines()[0]
        print(f"    NOTES.md now starts with: {first!r}")
        found["G2 publication overwrites an unrelated file"] = first != "unrelated notes"

        print("G3  registry.json replaced by a symlink while the library is in use")
        bundle = bundle_at(tmp / "g3")
        library = Library(bundle)
        library.publish(NAME)
        os.rename(bundle / "registry.json", bundle / "elsewhere.json")
        (bundle / "registry.json").symlink_to("elsewhere.json")
        try:
            library.get_skill(NAME)
            served = True
        except HaaiSkillsError as exc:
            served = False
            print(f"    get_skill refused: {exc}")
        healthy = library.status().integrity_ok
        print(f"    get_skill served: {served}; status integrity_ok: {healthy}")
        found["G3 redirected registry is followed or reported healthy"] = served or healthy
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for label, reproduced in found.items():
        print(f"{'REPRODUCED' if reproduced else 'not reproduced'}  {label}")
    return 1 if any(found.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
