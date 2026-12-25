"""SKILLS-04-FIX follow-up: generated state is never reached through a symlink.

Covers the registry, the catalogue, the published directory and their
ancestors, with the symlink created before configuration loading (fresh CLI
or service start) and after it (a long-running service). Sentinel files prove
that whatever a link points to stays untouched.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import test_skills04_fix as base
from test_skills04_fix import DESC_B, NAME, OTHER, tree_state

from skills_common.fixtures import make_bundle, make_skill, run_cli
from haai_skills.config import load_config
from haai_skills.errors import ConfigError, InvalidRequestError, LockError, StateError
from haai_skills.library import Library
from haai_skills.serve import serve, validate_serving_state
from haai_skills.service import SkillsService

STATE_LAYOUT = {
    "library": {
        "published": "state/deep/active",
        "registry": "state/reg/registry.json",
        "catalogue": "state/cat/CATALOG.md",
    }
}


def redirect(link: Path, target: Path) -> None:
    """Move ``link`` to ``target`` and leave a symlink behind, so following
    it would still find completely valid state."""

    os.rename(link, target)
    link.symlink_to(target, target_is_directory=target.is_dir())


class RedirectCase(base.FixTestCase):
    layout = STATE_LAYOUT

    def setUp(self):
        super().setUp()
        self.good = self.publish()
        (self.bundle / "unrelated").mkdir()
        (self.bundle / "unrelated" / "sentinel.txt").write_text("do not touch\n")

    def locations(self) -> dict[str, Path]:
        return {
            "registry": self.config.registry_path,
            "catalogue": self.config.catalogue_path,
            "published": self.config.published_dir,
            "registry parent": self.config.registry_path.parent,
            "catalogue parent": self.config.catalogue_path.parent,
            "published parent": self.config.published_dir.parent,
            "common ancestor": self.bundle / "state",
        }

    def each_redirect(self, check) -> None:
        """Run ``check(label)`` with every generated location redirected inside and outside the
        bundle, restoring the original layout afterwards."""

        for label, link in self.locations().items():
            for where in (self.bundle / "unrelated" / "moved", self.outside / "moved"):
                with self.subTest(label, target=where.parent.name):
                    redirect(link, where)
                    try:
                        before = tree_state(self.tmp)
                        check(label)
                        self.assertEqual(tree_state(self.tmp), before)
                    finally:
                        link.unlink()
                        os.rename(where, link)
        self.assertTrue(self.library.status().integrity_ok)
        self.assertEqual(self.library.get_skill(NAME).revision, self.good.revision)

    def mutations(self):
        return (lambda: self.library.publish(NAME), lambda: self.library.unpublish(NAME), self.library.refresh)


class BeforeLoadingTests(RedirectCase):
    def test_every_redirected_location_is_refused_at_load(self):
        self.skill(NAME, DESC_B)

        def check(label):
            with self.assertRaisesRegex(ConfigError, "is a symlink"):
                load_config(self.bundle)
            with self.assertRaises(ConfigError):
                serve(self.bundle)

        self.each_redirect(check)

    def test_every_cli_command_refuses_and_changes_nothing(self):
        commands = (("status",), ("refresh",), ("publish", NAME), ("unpublish", NAME), ("validate",), ("serve",))
        for link, target in (
            (self.config.registry_path, self.bundle / "unrelated" / "moved"),
            (self.config.catalogue_path, self.bundle / "unrelated" / "moved"),
            (self.config.published_dir, self.bundle / "unrelated" / "moved"),
            (self.bundle / "state", self.bundle / "unrelated" / "moved"),
        ):
            redirect(link, target)
            before = tree_state(self.tmp)
            for command, *names in commands:
                with self.subTest(link=link.name, command=command):
                    result = run_cli(command, "--bundle", str(self.bundle), *names, timeout=20)
                    self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                    self.assertIn("is a symlink", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(tree_state(self.tmp), before)
            link.unlink()
            os.rename(target, link)

    def test_dangling_and_looping_links_are_refused(self):
        registry = self.config.registry_path
        registry.unlink()
        for target in ("absent.json", registry.name):
            with self.subTest(target):
                registry.symlink_to(target)
                with self.assertRaisesRegex(ConfigError, "is a symlink"):
                    load_config(self.bundle)
                registry.unlink()


class DefaultLayoutTests(base.FixTestCase):
    """The reviewed cases exactly as reported, before the first publication."""

    def assert_publish_refused(self) -> None:
        before = tree_state(self.tmp)
        result = run_cli("publish", "--bundle", str(self.bundle), NAME)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(tree_state(self.tmp), before)

    def test_reproduced_published_directory_symlink(self):
        (self.bundle / "unrelated").mkdir()
        (self.bundle / "unrelated" / "sentinel.txt").write_text("do not touch\n")
        (self.bundle / "published").symlink_to("unrelated", target_is_directory=True)
        self.assert_publish_refused()

    def test_reproduced_catalogue_symlink(self):
        (self.bundle / "NOTES.md").write_text("do not touch\n")
        (self.bundle / "CATALOG.md").symlink_to("NOTES.md")
        self.assert_publish_refused()

    def test_reproduced_registry_symlink_at_runtime(self):
        self.publish()
        redirect(self.config.registry_path, self.bundle / "elsewhere.json")
        with self.assertRaisesRegex(StateError, "registry.json is a symlink"):
            self.library.get_skill(NAME)
        status = self.library.status()
        self.assertFalse(status.integrity_ok)
        self.assertIn("is a symlink", status.observation.registry_error)


class AfterLoadingTests(RedirectCase):
    """``self.library`` was configured before the link appeared."""

    def test_mutations_are_refused_and_status_reports(self):
        self.skill(NAME, DESC_B)

        def check(label):
            for operation in self.mutations():
                with self.assertRaisesRegex(StateError, "is a symlink"):
                    operation()
            self.assertFalse(self.library.status().integrity_ok)

        self.each_redirect(check)

    def test_reads_are_refused_when_served_state_is_redirected(self):
        service = SkillsService(self.config)
        revision = self.good.revision
        calls = (
            ("get_skill", {"name": NAME, "expected_revision": revision}),
            ("get_skill_file", {"name": NAME, "path": "references/checklist.md"}),
        )

        def check(label):
            if label.startswith("catalogue"):
                # Not part of the read path: consumers are unaffected.
                self.assertEqual(service.call("get_skill", {"name": NAME})["revision"], revision)
                return
            for tool, arguments in calls:
                with self.assertRaises(InvalidRequestError) as context:
                    service.call(tool, arguments)
                self.assertNotIn(str(self.tmp), str(context.exception))
            if label.startswith("published"):
                self.assertEqual(service.call("list_skills", {}), {"skills": []})
                return
            for tool, arguments in (("list_skills", {}), ("search_skills", {"query": "alpha"})):
                with self.assertRaisesRegex(InvalidRequestError, "is a symlink"):
                    service.call(tool, arguments)
            with self.assertRaises(StateError):
                validate_serving_state(self.config)

        self.each_redirect(check)

    def test_redirected_bundle_root_is_refused(self):
        moved = self.tmp / "moved-library"
        redirect(self.bundle, moved)
        (moved / ".haai-skills.lock").unlink()
        before = tree_state(self.tmp)
        for operation in (*self.mutations(), self.library.status, self.library.list_published):
            with self.assertRaises(LockError):
                operation()
        self.assertEqual(tree_state(self.tmp), before)
        # A fresh start may name the bundle through a link: it is resolved once.
        self.assertEqual(load_config(self.bundle).bundle_dir, moved)

    def test_non_regular_state_files_are_refused(self):
        for path in (self.config.registry_path, self.config.catalogue_path):
            saved = path.read_bytes()
            for label, create in {"directory": Path.mkdir, "fifo": os.mkfifo}.items():
                with self.subTest(path.name, kind=label):
                    path.unlink()
                    create(path)
                    before = tree_state(self.tmp)
                    for operation in self.mutations():
                        with self.assertRaisesRegex(StateError, "not a regular file"):
                            operation()
                    self.assertFalse(self.library.status().integrity_ok)
                    self.assertEqual(tree_state(self.tmp), before)
                    path.rmdir() if label == "directory" else path.unlink()
                    path.write_bytes(saved)


class LiveRedirectTests(base.LiveServiceCase):
    """The link appears while the real MCP service is running."""

    def assert_error(self, result: dict, fragment: str) -> None:
        self.assertIn(fragment, result.get("error", ""))
        self.assertNotIn(str(self.tmp), result["error"])

    def raw(self, tool: str, **arguments) -> dict:
        import anyio
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        async def _run():
            async with streamablehttp_client(self.url) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    response = await session.call_tool(tool, arguments)
                    return {"error": response.content[0].text} if response.isError else response.structuredContent

        return anyio.run(_run)

    def test_live_registry_redirect_is_refused_and_recovers(self):
        moved = self.bundle / "elsewhere.json"
        redirect(self.config.registry_path, moved)
        before = tree_state(self.bundle)
        for tool, arguments in (
            ("list_skills", {}),
            ("search_skills", {"query": "alpha"}),
            ("get_skill", {"name": NAME}),
            ("get_skill_file", {"name": NAME, "path": "references/checklist.md"}),
        ):
            self.assert_error(self.raw(tool, **arguments), "registry.json is a symlink")
        self.assertEqual(tree_state(self.bundle), before)
        self.config.registry_path.unlink()
        os.rename(moved, self.config.registry_path)
        self.assertEqual(self.view()["get"]["revision"], self.first.revision)

    def test_live_published_redirect_is_refused_and_catalogue_is_irrelevant(self):
        redirect(self.config.catalogue_path, self.outside / "CATALOG.md")
        self.assertEqual(self.view()["get"]["revision"], self.first.revision)
        redirect(self.config.published_dir, self.outside / "published")
        self.assertEqual(self.raw("list_skills"), {"skills": []})
        self.assert_error(self.raw("get_skill", name=NAME), "published is a symlink")


class LegitimateLayoutTests(base.FixTestCase):
    """Configurations that are not redirections keep working."""

    def lifecycle(self, bundle: Path, real: Path, source: Path) -> None:
        library = Library(bundle)
        self.assertEqual(library.config.bundle_dir, real)
        make_skill(source, OTHER)
        library.refresh()
        first = library.publish(OTHER)
        self.assertEqual(library.get_skill(OTHER, first.revision).revision, first.revision)
        self.assertEqual(library.get_skill_file(OTHER, "references/checklist.md").revision, first.revision)
        self.assertTrue(library.config.registry_path.is_file() and library.config.catalogue_path.is_file())
        make_skill(source, OTHER, DESC_B)
        self.assertTrue(library.publish(OTHER).retired_previous)
        self.assertEqual([s.description for s in library.list_published()], [DESC_B])
        self.assertTrue(library.unpublish(OTHER).changed)
        self.assertEqual(library.list_published(), [])
        self.assertTrue(library.status().integrity_ok)

    def test_custom_spellings_and_bundle_aliases(self):
        alias = self.tmp / "alias"
        alias.symlink_to(self.tmp, target_is_directory=True)
        for number, form in enumerate(("nested", "dotdot", "absolute", "absolute-alias")):
            with self.subTest(form):
                real = self.tmp / f"site-{number}"
                prefix = {
                    "nested": "generated/state",
                    "dotdot": f"not-there/../../site-{number}/state",
                    "absolute": f"{real}/state",
                    "absolute-alias": f"{alias}/site-{number}/state",
                }[form]
                make_bundle(real, config={"library": {
                    "published": f"{prefix}/published",
                    "registry": f"{prefix}/registry.json",
                    "catalogue": f"{prefix}/CATALOG.md",
                }})
                self.lifecycle(real, real, real / "skills")
                self.lifecycle(alias / real.name, real, real / "skills")
                state = real / ("generated/state" if form == "nested" else "state")
                self.assertEqual(load_config(real).registry_path, state / "registry.json")

    def test_source_directory_may_be_a_link_inside_the_bundle(self):
        """The editable source is administrator input that HAAI never writes."""

        real = self.tmp / "linked-source"
        make_bundle(real, with_skills=False)
        (real / "packages-v2").mkdir()
        (real / "skills").symlink_to("packages-v2", target_is_directory=True)
        self.lifecycle(real, real, real / "packages-v2")
        shutil.rmtree(real / "published", ignore_errors=True)
        os.rename(real / "packages-v2", self.outside / "packages")
        (real / "skills").unlink()
        (real / "skills").symlink_to(self.outside / "packages", target_is_directory=True)
        with self.assertRaisesRegex(ConfigError, "outside the bundle"):
            load_config(real)

    def test_source_link_cannot_hide_an_overlap(self):
        self.publish()
        shutil.rmtree(self.bundle / "skills")
        (self.bundle / "skills").symlink_to("published", target_is_directory=True)
        with self.assertRaisesRegex(ConfigError, "must not overlap"):
            load_config(self.bundle)
