"""SKILLS-04-FIX regression tests for the project-lead review findings F1–F3.

F1: draft source metadata must never leak through published discovery.
F2: publication state is path- and identity-checked before anything is read,
    written or deleted.
F3: a revision identifies exactly the approved package content.

Every fixture is synthetic and lives in one temporary root per test;
"external" locations are sentinel directories inside that same root. Run:

    cd testing/skills04_fix && <python> -m unittest discover -s . -p 'test_*.py' -v
"""

from __future__ import annotations

import errno
import hashlib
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
from pathlib import Path
from unittest import mock

TESTING_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TESTING_DIR))

from skills_common.fixtures import PYTHON, make_bundle, make_skill, run_cli  # noqa: E402

from haai_skills import maintenance  # noqa: E402
from haai_skills.config import load_config  # noqa: E402
from haai_skills.errors import HaaiSkillsError, InvalidRequestError, LockError, RetrievalError, StateError  # noqa: E402
from haai_skills.library import Library  # noqa: E402
from haai_skills.locking import lock_is_free  # noqa: E402
from haai_skills.search import search_published  # noqa: E402
from haai_skills.serve import validate_serving_state  # noqa: E402
from haai_skills.service import SkillsService  # noqa: E402

NAME = "audit-skill"
OTHER = "other-skill"
DESC_A = "Audit alpha accounting records on the cluster. Use when a user asks about alpha."
DESC_B = "Investigate bravo network outages on the cluster. Use when a user asks about bravo."


def tree_state(root: Path) -> dict[str, str]:
    """Every entry below ``root`` with its kind and content (never following
    symlinks), for exact before/after comparisons."""

    state: dict[str, str] = {}
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(directory) / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                state[rel] = f"link:{os.readlink(path)}"
            elif path.is_dir():
                state[rel] = "dir"
            elif path.is_file():
                state[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
            else:
                state[rel] = "special"
    return state


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class FixTestCase(unittest.TestCase):
    layout: dict | None = None

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skills04-fix-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bundle = make_bundle(self.tmp / "library", config=self.layout)
        self.library = Library(self.bundle)
        self.config = load_config(self.bundle)
        self.outside = self.tmp / "outside"
        self.outside.mkdir()
        (self.outside / "sentinel.txt").write_text("do not touch\n")
        self.skill(NAME, DESC_A)

    # -- helpers ---------------------------------------------------------
    def skill(self, name: str, description: str, extra: str = "", **kwargs) -> Path:
        return make_skill(self.config.source_dir, name, description, extra=extra, **kwargs)

    def publish(self, name: str = NAME):
        self.library.refresh()
        return self.library.publish(name)

    def registry(self) -> dict:
        return json.loads(self.config.registry_path.read_text())

    def forge(self, name: str = NAME, **fields) -> None:
        data = self.registry()
        data["skills"][name].update(fields)
        self.config.registry_path.write_text(json.dumps(data))

    def snapshot(self, name: str = NAME) -> Path:
        return self.config.published_dir / name / self.registry()["skills"][name]["revision"]

    def listed(self) -> dict[str, dict]:
        return {skill.name: skill.to_dict() for skill in self.library.list_published()}

    def found(self, query: str) -> list[str]:
        return [match.name for match in search_published(self.config, query).matches]

    def assert_not_served(self, name: str = NAME, fragment: str = "") -> None:
        """Neither discovery nor either retrieval path exposes ``name``, and
        errors never reveal host paths."""

        self.assertNotIn(name, self.listed())
        self.assertNotIn(name, self.found("audit alpha bravo skill"))
        service = SkillsService(self.config)
        revision = self.registry()["skills"][name]["revision"]
        for tool, arguments in (
            ("get_skill", {"name": name}),
            ("get_skill", {"name": name, "expected_revision": revision}),
            ("get_skill_file", {"name": name, "path": "references/checklist.md"}),
            ("get_skill_file", {"name": name, "path": "references/checklist.md", "expected_revision": revision}),
        ):
            with self.assertRaises(InvalidRequestError) as context:
                service.call(tool, arguments)
            self.assertNotIn(str(self.tmp), str(context.exception))
            if fragment:
                self.assertIn(fragment, str(context.exception))


class PublishedMetadataTests(FixTestCase):
    """F1 / FIX-1."""

    def edit_source(self) -> None:
        self.skill(NAME, DESC_B, extra="category: Draft\nscope: draft scope\n")

    def assert_published_view(self, description: str, revision: str, category=None, scope=None) -> None:
        listed = self.listed()[NAME]
        self.assertEqual((listed["description"], listed["revision"]), (description, revision))
        self.assertEqual((listed.get("category"), listed.get("scope")), (category, scope))
        document = self.library.get_skill(NAME, revision)
        self.assertEqual(document.metadata["description"], description)
        self.assertEqual(document.metadata.get("category"), category)

    def test_refresh_and_status_never_leak_draft_metadata(self):
        self.skill(NAME, DESC_A, extra="category: Approved\nscope: approved scope\n")
        revision = self.publish().revision
        self.edit_source()
        for step in (self.library.refresh, self.library.status, self.library.refresh):
            step()
            self.assert_published_view(DESC_A, revision, "Approved", "approved scope")
            self.assertEqual(self.found("alpha"), [NAME])
            self.assertEqual(self.found("bravo draft"), [])

    def test_catalogue_shows_current_source_and_dirty_publication(self):
        self.publish()
        self.edit_source()
        self.library.refresh()
        text = self.config.catalogue_path.read_text()
        self.assertIn("bravo network outages", text)
        self.assertIn("Draft / draft scope", text)
        self.assertIn("**source modified** since publication", text)

    def test_invalid_and_missing_source_keep_the_published_view(self):
        revision = self.publish().revision
        source = self.config.source_dir / NAME
        self.skill(NAME, DESC_B, body="See [missing](references/none.md).\n")
        self.assertEqual(self.library.refresh().invalid, [NAME])
        self.assert_published_view(DESC_A, revision)
        (source / "SKILL.md").write_text("no frontmatter bravo\n")
        self.library.refresh()
        self.assert_published_view(DESC_A, revision)
        shutil.rmtree(source)
        self.assertEqual(self.library.refresh().missing_source, [NAME])
        self.assert_published_view(DESC_A, revision)
        self.assertIn("alpha accounting", self.config.catalogue_path.read_text())

    def test_republish_and_unpublish_change_the_view_coherently(self):
        first = self.publish().revision
        self.edit_source()
        self.library.refresh()
        second = self.library.publish(NAME).revision
        self.assertNotEqual(first, second)
        self.assert_published_view(DESC_B, second, "Draft", "draft scope")
        self.assertEqual((self.found("bravo"), self.found("alpha")), ([NAME], []))
        self.library.unpublish(NAME)
        self.assertEqual((self.listed(), self.found("bravo")), ({}, []))
        self.assertEqual(self.library.publish(NAME).revision, second)
        self.assert_published_view(DESC_B, second, "Draft", "draft scope")

    def test_contaminated_poc_registry_is_never_trusted_and_is_reconciled(self):
        """A registry written by the reviewed implementation may already hold
        draft metadata for a published skill."""

        revision = self.publish().revision
        self.edit_source()
        self.forge(metadata={"name": NAME, "description": DESC_B, "category": "Draft"})
        self.assert_published_view(DESC_A, revision)
        self.assertEqual(self.found("bravo"), [])
        shutil.rmtree(self.config.source_dir / NAME)
        self.skill(OTHER, "Handle other tasks on the cluster. Use when a user asks about other things.")
        self.library.publish(OTHER)  # regenerates the catalogue only
        catalogue = self.config.catalogue_path.read_text()
        self.assertIn("alpha accounting", catalogue)
        self.assertNotIn("bravo", catalogue)
        self.library.refresh()
        entry = self.registry()["skills"][NAME]
        self.assertEqual((entry["state"], entry["revision"]), ("published", revision))
        self.assertEqual(entry["metadata"], {"name": NAME, "description": DESC_A})


class LiveServiceCase(FixTestCase):
    """One real MCP service per test, observed with the official SDK client."""

    def setUp(self):
        super().setUp()
        self.skill(OTHER, "Handle other tasks on the cluster. Use when a user asks about other things.")
        self.publish(OTHER)
        self.first = self.publish()
        port = free_port()
        self.url = f"http://127.0.0.1:{port}/mcp"
        self.log = open(self.tmp / "serve.log", "w+")
        self.server = subprocess.Popen(
            [PYTHON, "-m", "haai_skills", "serve", "--bundle", str(self.bundle), "--port", str(port)],
            stdout=self.log,
            stderr=subprocess.STDOUT,
        )
        self.addCleanup(self.stop_server)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    return
            except OSError:
                if self.server.poll() is not None:
                    break
                time.sleep(0.1)
        self.fail(f"server not ready: {(self.tmp / 'serve.log').read_text()}")

    def stop_server(self) -> None:
        if self.server.poll() is None:
            self.server.send_signal(signal.SIGINT)
            try:
                self.server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.server.kill()
                self.server.wait(timeout=10)
        self.log.close()

    def view(self) -> dict:
        """One client session: list, search and both retrieval paths."""

        import anyio
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        async def _run():
            async with streamablehttp_client(self.url) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()

                    async def call(tool, **arguments):
                        response = await session.call_tool(tool, arguments)
                        return {"error": response.content[0].text} if response.isError else response.structuredContent

                    return {
                        "list": {s["name"]: s for s in (await call("list_skills"))["skills"]},
                        "alpha": [m["name"] for m in (await call("search_skills", query="alpha"))["matches"]],
                        "bravo": [m["name"] for m in (await call("search_skills", query="bravo"))["matches"]],
                        "get": await call("get_skill", name=NAME),
                        "file": await call("get_skill_file", name=NAME, path="references/checklist.md"),
                        "other": await call("get_skill", name=OTHER),
                    }

        return anyio.run(_run)


class LiveClientTests(LiveServiceCase):
    """F1–F3 through the real MCP service and the official SDK client."""

    def test_live_discovery_stays_on_the_published_revision(self):
        self.skill(NAME, DESC_B)
        self.library.refresh()
        view = self.view()
        self.assertEqual(view["list"][NAME]["description"], DESC_A)
        self.assertEqual(view["list"][NAME]["revision"], self.first.revision)
        self.assertEqual((view["alpha"], view["bravo"]), ([NAME], []))
        self.assertEqual(view["get"]["metadata"]["description"], DESC_A)
        second = self.library.publish(NAME)
        view = self.view()
        self.assertEqual(view["list"][NAME]["description"], DESC_B)
        self.assertEqual({view["list"][NAME]["revision"], view["get"]["revision"]}, {second.revision})
        self.assertEqual((view["alpha"], view["bravo"]), ([], [NAME]))
        self.library.unpublish(NAME)
        view = self.view()
        self.assertNotIn(NAME, view["list"])
        self.assertIn("not published", view["get"]["error"])

    def test_live_corruption_is_refused_and_recovery_needs_no_restart(self):
        target = self.snapshot() / "references" / "checklist.md"
        target.write_text("tampered\n")
        view = self.view()
        self.assertNotIn(NAME, view["list"])
        self.assertEqual(view["alpha"], [])
        for key in ("get", "file"):
            self.assertIn("integrity", view[key]["error"])
            self.assertNotIn(str(self.tmp), view[key]["error"])
        self.assertIn("content", view["other"])
        self.library.publish(NAME)
        view = self.view()
        self.assertEqual(view["get"]["revision"], self.first.revision)
        self.assertNotIn("tampered", view["file"]["content"])

    def test_live_forged_pointer_is_refused(self):
        self.forge(snapshot=f"skills/{NAME}")
        view = self.view()
        self.assertNotIn(NAME, view["list"])
        self.assertIn("not a valid published location", view["get"]["error"])
        self.assertIn("content", view["other"])


class UnsafeStateTests(FixTestCase):
    """F2 / FIX-2."""

    def setUp(self):
        super().setUp()
        self.skill(OTHER, "Handle other tasks on the cluster. Use when a user asks about other things.")
        self.publish(OTHER)
        self.good = self.publish()
        neighbour = make_bundle(self.tmp / "neighbour")
        make_skill(neighbour / "skills", NAME, DESC_A)
        self.neighbour = neighbour
        Library(neighbour).publish(NAME)

    def assert_mutations_refused(self, *, refresh: bool = True) -> None:
        """publish/unpublish (and refresh) of the unsafe skill fail through
        core and CLI and change nothing at all below the temporary root."""

        before = tree_state(self.tmp)
        operations = [lambda: self.library.publish(NAME), lambda: self.library.unpublish(NAME)]
        commands = [("publish", NAME), ("unpublish", NAME)]
        if refresh:
            operations.append(self.library.refresh)
            commands.append(("refresh",))
        for operation in operations:
            with self.assertRaises(HaaiSkillsError):
                operation()
            self.assertEqual(tree_state(self.tmp), before)
        for command, *names in commands:
            result = run_cli(command, "--bundle", str(self.bundle), *names)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("error:", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(tree_state(self.tmp), before)

    def assert_status_unsafe(self, unsafe: bool = True) -> None:
        result = run_cli("status", "--bundle", str(self.bundle), "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        data = json.loads(result.stdout)
        self.assertFalse(data["integrity_ok"])
        if unsafe:
            self.assertIn(NAME, data["unsafe_entries"])
            self.assertNotIn(NAME, data["missing_snapshots"])

    def test_reproduced_unpublish_never_deletes_the_source(self):
        self.forge(snapshot=f"skills/{NAME}")
        self.assert_not_served(fragment="not a valid published location")
        self.assert_status_unsafe()
        self.assert_mutations_refused()
        self.assertTrue((self.config.source_dir / NAME / "SKILL.md").is_file())
        self.assertTrue((self.bundle / self.good.snapshot / "SKILL.md").is_file())

    def test_reproduced_publish_never_writes_through_a_symlink(self):
        """The skill's generated directory is a symlink to a sibling outside
        the bundle; the skill is not currently published."""

        self.library.unpublish(NAME)
        skill_dir = self.config.published_dir / NAME
        if skill_dir.exists():
            shutil.rmtree(skill_dir)
        skill_dir.symlink_to(self.outside, target_is_directory=True)
        before = tree_state(self.tmp)
        with self.assertRaises(HaaiSkillsError):
            self.library.publish(NAME)
        self.assertEqual(run_cli("publish", "--bundle", str(self.bundle), NAME).returncode, 1)
        self.assertEqual(tree_state(self.tmp), before)
        self.assertEqual(sorted(p.name for p in self.outside.iterdir()), ["sentinel.txt"])
        self.assertEqual(list(self.listed()), [OTHER])
        self.assert_status_unsafe(unsafe=False)

    def test_forged_pointers_are_refused_everywhere(self):
        other = self.registry()["skills"][OTHER]
        real = self.good.revision
        cases = {
            "absolute": {"snapshot": str(self.outside)},
            "traversal": {"snapshot": "../outside"},
            "disguised traversal": {"snapshot": f"published/{NAME}/../{NAME}/{real}"},
            "bundle root": {"snapshot": "."},
            "config": {"snapshot": "config.yaml"},
            "registry": {"snapshot": "registry.json"},
            "skill directory": {"snapshot": f"published/{NAME}"},
            "published root": {"snapshot": "published"},
            "other skill": {"snapshot": other["snapshot"]},
            "other revision": {"revision": other["revision"], "checksum": other["checksum"]},
            "other bundle": {"snapshot": f"../neighbour/published/{NAME}/{real}"},
            "short revision": {"revision": real[:12], "checksum": real[:12], "snapshot": f"published/{NAME}/{real[:12]}"},
            "uppercase": {"revision": real.upper(), "checksum": real.upper(), "snapshot": f"published/{NAME}/{real.upper()}"},
            "newline": {"revision": real + "\n", "checksum": real + "\n", "snapshot": f"published/{NAME}/{real}\n"},
            "dotdot revision": {"revision": "..", "checksum": "..", "snapshot": f"published/{NAME}/.."},
            "checksum mismatch": {"checksum": "0" * 64},
        }
        original = self.config.registry_path.read_bytes()
        for label, fields in cases.items():
            with self.subTest(label):
                self.config.registry_path.write_bytes(original)
                self.forge(**fields)
                self.assert_not_served(fragment="not a valid published location")
                self.assertIn(OTHER, self.listed())
                self.assert_status_unsafe()
                self.assert_mutations_refused()
        self.config.registry_path.write_bytes(original)
        self.assertTrue(self.library.status().integrity_ok)
        self.assertEqual(self.library.get_skill(NAME).revision, real)

    def test_coherent_pointer_to_an_absent_revision_never_retires_the_real_snapshot(self):
        """A well-formed identity whose directory is absent is a legitimate
        *missing* snapshot; the approved copy next to it is ambiguous."""

        fake = "0" * 64
        self.forge(revision=fake, checksum=fake, snapshot=f"published/{NAME}/{fake}")
        report = self.library.refresh()
        self.assertEqual(report.retired, [])
        self.assertTrue((self.bundle / self.good.snapshot / "SKILL.md").is_file())
        status = self.library.status()
        self.assertEqual(status.observation.missing_snapshots, [NAME])
        self.assert_not_served(fragment="missing")

    def test_symlinked_locations_are_refused(self):
        skill_dir = self.config.published_dir / NAME
        real = skill_dir / self.good.revision
        for label, link in {
            "published root": self.config.published_dir,
            "skill directory": skill_dir,
            "final path": real,
        }.items():
            for where in (self.outside / "moved", self.bundle / "moved"):
                with self.subTest(label, where=where.parent.name):
                    os.rename(link, where)
                    link.symlink_to(where, target_is_directory=True)
                    try:
                        # self.config/self.library were resolved beforehand,
                        # like those of a long-running service.
                        before = tree_state(self.tmp)
                        self.assertNotIn(NAME, self.listed())
                        with self.assertRaises(RetrievalError):
                            self.library.get_skill(NAME)
                        for operation in (
                            lambda: self.library.publish(NAME),
                            lambda: self.library.unpublish(NAME),
                            self.library.refresh,
                        ):
                            with self.assertRaises(HaaiSkillsError):
                                operation()
                        self.assertFalse(self.library.status().integrity_ok)
                        self.assertEqual(tree_state(self.tmp), before)
                    finally:
                        link.unlink()
                        os.rename(where, link)
        self.assertTrue(self.library.status().integrity_ok)

    def test_snapshot_replaced_by_a_file_is_refused(self):
        real = self.snapshot()
        shutil.rmtree(real)
        real.write_text("not a directory\n")
        self.assert_not_served()
        self.assert_mutations_refused()

    def test_invalid_names_are_refused_before_any_write(self):
        elsewhere = make_bundle(self.tmp / "elsewhere")
        make_skill(elsewhere / "skills", NAME, DESC_A)
        before = tree_state(self.tmp)
        for name in (f"../../elsewhere/skills/{NAME}", str(elsewhere / "skills" / NAME), "..", ".", "", f"{NAME}/", f"{NAME}\n", "Bad_Name"):
            for operation in (self.library.publish, self.library.unpublish):
                with self.subTest(name=name, operation=operation.__name__):
                    with self.assertRaises(HaaiSkillsError):
                        operation(name)
                    self.assertEqual(tree_state(self.tmp), before)

    def test_unexpected_entries_are_reported_and_never_removed(self):
        published = self.config.published_dir
        (published / NAME / "notes").mkdir()
        (published / NAME / "notes" / "admin.txt").write_text("keep\n")
        (published / NAME / ("a" * 64)).mkdir()
        (published / NAME / ("a" * 64) / "admin.txt").write_text("keep\n")
        (published / NAME / ("b" * 64)).symlink_to(self.outside, target_is_directory=True)
        (published / NAME / ".staging-mine").mkdir()
        (published / NAME / ".staging-1-0123456789ab").symlink_to(self.outside, target_is_directory=True)
        (published / "Not A Skill").mkdir()
        (published / "linked-skill").symlink_to(self.outside, target_is_directory=True)
        before = tree_state(published), tree_state(self.outside)
        report = self.library.refresh()
        self.assertEqual(report.retired, [])
        self.assertEqual((tree_state(published), tree_state(self.outside)), before)
        self.assertEqual(
            sorted(self.library.status().observation.unexpected_entries),
            sorted(
                f"published/{rel}"
                for rel in (
                    f"{NAME}/notes", f"{NAME}/{'a' * 64}", f"{NAME}/{'b' * 64}", f"{NAME}/.staging-mine",
                    f"{NAME}/.staging-1-0123456789ab", "Not A Skill", "linked-skill",
                )
            ),
        )
        self.assertEqual(self.library.get_skill(NAME).revision, self.good.revision)
        self.assertIn("unexpected", run_cli("refresh", "--bundle", str(self.bundle)).stdout)

    def test_publish_refuses_an_occupied_unowned_final_path(self):
        self.skill(NAME, DESC_B)
        revision = self.library.validate(NAME).checksum
        squatter = self.config.published_dir / NAME / revision
        squatter.mkdir()
        (squatter / "admin.txt").write_text("keep\n")
        before = tree_state(self.tmp)
        with self.assertRaises(HaaiSkillsError):
            self.library.publish(NAME)
        self.assertEqual(tree_state(self.tmp), before)
        self.assertEqual(self.library.get_skill(NAME).revision, self.good.revision)

    def test_verified_leftovers_are_retired_and_reusable(self):
        self.skill(NAME, DESC_B)
        with mock.patch.object(maintenance, "write_registry", side_effect=OSError("registry write failed")):
            with self.assertRaises(OSError):
                self.library.publish(NAME)
        self.assertEqual(self.library.get_skill(NAME).revision, self.good.revision)
        leftover = self.library.status().observation.orphan_snapshots
        self.assertEqual(len(leftover), 1)
        second = self.library.publish(NAME)  # retry over the verified leftover
        self.assertEqual(second.snapshot, leftover[0])
        self.assertTrue(second.retired_previous)
        staging = self.config.published_dir / NAME / ".staging-123-0123456789ab"
        shutil.copytree(self.config.source_dir / NAME, staging)
        self.assertEqual(self.library.refresh().retired, [f"published/{NAME}/{staging.name}"])
        self.assertTrue(self.library.status().integrity_ok)

    def test_lost_registry_never_retires_approved_snapshots(self):
        self.config.registry_path.unlink()
        self.assertEqual(self.library.refresh().retired, [])
        self.assertTrue((self.bundle / self.good.snapshot / "SKILL.md").is_file())
        self.assertEqual(self.library.list_published(), [])

    def test_symlinked_lock_file_is_refused(self):
        self.config.lock_path.unlink()
        self.config.lock_path.symlink_to(self.outside / "created-by-lock")
        with self.assertRaises(LockError):
            self.library.publish(NAME)
        with self.assertRaises(LockError):
            self.library.list_published()
        self.assertEqual(sorted(p.name for p in self.outside.iterdir()), ["sentinel.txt"])

    def test_removed_skill_leaves_a_clean_library(self):
        self.library.unpublish(NAME)
        shutil.rmtree(self.config.source_dir / NAME)
        self.assertEqual(self.library.refresh().removed, [NAME])
        self.assertTrue(self.library.status().integrity_ok)


class CustomLayoutTests(FixTestCase):
    """The policy is relative to the configured, not the default, layout."""

    layout = {
        "name": "custom",
        "library": {
            "source": "content/packages",
            "published": "state/deep/active",
            "registry": "state/registry.json",
            "catalogue": "state/CATALOG.md",
        },
    }

    def test_lifecycle_and_refusal(self):
        first = self.publish()
        self.assertEqual(first.snapshot, f"state/deep/active/{NAME}/{first.revision}")
        self.assertTrue(self.library.status().integrity_ok)
        self.skill(NAME, DESC_B)
        second = self.library.publish(NAME)
        self.assertTrue(second.retired_previous)
        self.assertEqual(self.listed()[NAME]["description"], DESC_B)
        good = self.config.registry_path.read_bytes()
        self.forge(snapshot=f"published/{NAME}/{second.revision}")
        before = tree_state(self.tmp)
        with self.assertRaises(HaaiSkillsError):
            self.library.unpublish(NAME)
        self.assertEqual(tree_state(self.tmp), before)
        self.config.registry_path.write_bytes(good)
        self.assertEqual(self.library.unpublish(NAME).retired_snapshot, second.snapshot)
        self.assertTrue(self.library.status().integrity_ok)

    def test_symlinked_state_ancestor_is_refused(self):
        self.publish()
        state = self.bundle / "state"
        os.rename(state, self.outside / "state")
        state.symlink_to(self.outside / "state", target_is_directory=True)
        before = tree_state(self.outside)
        for operation in (lambda: self.library.publish(NAME), lambda: self.library.unpublish(NAME), self.library.refresh):
            with self.assertRaises(HaaiSkillsError):
                operation()
        self.assertEqual(tree_state(self.outside), before)
        # The registry itself is below the link, so nothing can be listed.
        with self.assertRaises(StateError):
            self.listed()


class SnapshotIntegrityTests(FixTestCase):
    """F3 / FIX-3."""

    def setUp(self):
        super().setUp()
        self.skill(NAME, DESC_A, files={"scripts/run.sh": "echo run\n", "references/extra.md": "extra\n"})
        self.skill(OTHER, "Handle other tasks on the cluster. Use when a user asks about other things.")
        self.publish(OTHER)
        self.good = self.publish()

    def corruptions(self):
        def edit(rel, text):
            return lambda root: (root / rel).write_text(text)

        def swap_type(root):
            (root / "scripts" / "run.sh").unlink()
            (root / "scripts" / "run.sh").mkdir()

        def same_size(root):
            path = root / "scripts" / "run.sh"
            info = path.stat()
            path.write_text("echo RUN\n")
            os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))

        return {
            "main instructions": lambda root: (root / "SKILL.md").write_text((root / "SKILL.md").read_text() + "\nTampered.\n"),
            "metadata": lambda root: (root / "SKILL.md").write_text((root / "SKILL.md").read_text().replace("alpha", "bravo")),
            "supporting file": edit("references/extra.md", "tampered\n"),
            "same size and mtime": same_size,
            "added file": edit("references/new.md", "new\n"),
            "added hidden file": edit(".hidden", "new\n"),
            "added empty directory": lambda root: (root / "assets").mkdir(),
            "deleted file": lambda root: (root / "references" / "extra.md").unlink(),
            "deleted main file": lambda root: (root / "SKILL.md").unlink(),
            "symlink": lambda root: (root / "references" / "link.md").symlink_to(self.outside / "sentinel.txt"),
            "file replaced by symlink": lambda root: (
                shutil.move(root / "references" / "extra.md", self.outside / "extra.md"),
                (root / "references" / "extra.md").symlink_to(self.outside / "extra.md"),
            ),
            "special file": lambda root: os.mkfifo(root / "references" / "pipe"),
            "entry type": swap_type,
        }

    def assert_corrupt(self) -> None:
        self.assert_not_served(fragment="integrity")
        self.assertIn(OTHER, self.listed())
        status = self.library.status()
        self.assertFalse(status.integrity_ok)
        self.assertEqual(list(status.observation.corrupt_snapshots), [NAME])
        self.assertEqual(status.observation.missing_snapshots, [])

    def test_every_content_change_is_detected_and_republish_recovers(self):
        for label, corrupt in self.corruptions().items():
            with self.subTest(label):
                corrupt(self.snapshot())
                damaged = tree_state(self.snapshot())
                self.assert_corrupt()
                registry = self.registry()["skills"][NAME]
                self.library.refresh()  # reports; never repairs or rewrites
                self.assert_corrupt()
                self.assertEqual(tree_state(self.snapshot()), damaged)
                after = self.registry()["skills"][NAME]
                self.assertEqual([after[k] for k in ("state", "revision", "checksum", "snapshot")],
                                 [registry[k] for k in ("state", "revision", "checksum", "snapshot")])
                self.assertIn("integrity", self.config.catalogue_path.read_text())
                report = self.library.publish(NAME)
                self.assertFalse(report.already_current)
                self.assertEqual(report.revision, self.good.revision)
                self.assertTrue(self.library.status().integrity_ok)
                self.assertEqual(self.library.get_skill_file(NAME, "references/extra.md", self.good.revision).content, "extra\n")
                self.assertTrue(self.library.publish(NAME).already_current)
        self.assertEqual((self.outside / "sentinel.txt").read_text(), "do not touch\n")
        self.assertEqual((self.outside / "extra.md").read_text(), "extra\n")

    def test_unpublish_then_publish_recovers(self):
        (self.snapshot() / "SKILL.md").write_text("tampered\n")
        self.assertEqual(self.library.unpublish(NAME).retired_snapshot, self.good.snapshot)
        with self.assertRaisesRegex(RetrievalError, "not published"):
            self.library.get_skill(NAME)
        self.assertIn("No validation findings or integrity discrepancies.", self.config.catalogue_path.read_text())
        self.assertEqual(self.library.publish(NAME).revision, self.good.revision)
        self.assertTrue(self.library.status().integrity_ok)

    def test_manual_restoration_of_the_exact_content_is_accepted(self):
        target = self.snapshot() / "references" / "extra.md"
        target.write_text("tampered\n")
        self.assert_corrupt()
        target.write_text("extra\n")
        self.assertEqual(self.library.get_skill(NAME, self.good.revision).revision, self.good.revision)
        self.assertTrue(self.library.status().integrity_ok)

    def test_registry_identity_cannot_adopt_modified_content(self):
        """Rewriting the recorded checksum does not legitimise content in the
        original location."""

        (self.snapshot() / "references" / "extra.md").write_text("tampered\n")
        actual = maintenance.validate_package(self.snapshot(), self.config, name=NAME).checksum
        self.forge(checksum=actual)
        self.assert_not_served()
        self.assertFalse(self.library.status().integrity_ok)

    def test_another_skills_package_is_refused_even_with_a_matching_checksum(self):
        entry = self.registry()["skills"][OTHER]
        target = self.config.published_dir / NAME / entry["revision"]
        shutil.copytree(self.bundle / entry["snapshot"], target)
        self.forge(revision=entry["revision"], checksum=entry["checksum"], snapshot=f"published/{NAME}/{entry['revision']}")
        self.assert_corrupt()

    def test_missing_corrupt_and_withdrawn_are_distinguished(self):
        shutil.rmtree(self.snapshot())
        self.assert_not_served(fragment="missing")
        self.assertEqual(self.library.status().observation.missing_snapshots, [NAME])
        report = self.library.publish(NAME)
        self.assertFalse(report.already_current)
        self.assertTrue(self.library.status().integrity_ok)
        self.library.unpublish(NAME)
        with self.assertRaisesRegex(RetrievalError, "not published"):
            self.library.get_skill(NAME)
        self.assertTrue(self.library.status().integrity_ok)

    def test_failed_recovery_activates_nothing_and_keeps_the_registry(self):
        (self.snapshot() / "SKILL.md").write_text("tampered\n")
        registry = self.config.registry_path.read_bytes()
        damaged = tree_state(self.config.published_dir)
        real_rename = os.rename

        def failing_rename(src, dst):
            if Path(dst).name == self.good.revision and not failing_rename.failed:
                failing_rename.failed = True
                raise OSError(errno.EIO, "injected")
            return real_rename(src, dst)

        failing_rename.failed = False
        with mock.patch.object(maintenance.os, "rename", side_effect=failing_rename):
            with self.assertRaises(OSError):
                self.library.publish(NAME)
        self.assertTrue(failing_rename.failed)
        self.assertEqual(self.config.registry_path.read_bytes(), registry)
        self.assertEqual(tree_state(self.config.published_dir), damaged)
        self.assert_corrupt()
        self.skill(NAME, DESC_A, body="See [missing](references/none.md).\n")
        with self.assertRaises(HaaiSkillsError):
            self.library.publish(NAME)
        self.assertEqual(self.config.registry_path.read_bytes(), registry)
        self.assert_corrupt()

    def test_new_revision_replaces_a_corrupt_one(self):
        (self.snapshot() / "SKILL.md").write_text("tampered\n")
        self.skill(NAME, DESC_B)
        report = self.library.publish(NAME)
        self.assertTrue(report.retired_previous)
        self.assertIn("No validation findings or integrity discrepancies.", self.config.catalogue_path.read_text())
        self.assertEqual(self.listed()[NAME]["description"], DESC_B)
        self.assertTrue(self.library.status().integrity_ok)

    def test_oversized_tampered_snapshot_is_refused_without_hashing_it(self):
        with open(self.snapshot() / "references" / "huge.bin", "wb") as handle:
            handle.truncate(1 << 40)  # sparse
        started = time.monotonic()
        self.assert_corrupt()
        self.assertLess(time.monotonic() - started, 5)

    def test_lowered_file_limit_does_not_invalidate_an_approved_snapshot(self):
        make_bundle(self.bundle, config={"limits": {"max_file_bytes": 8}})
        library = Library(self.bundle)
        self.assertIn(NAME, [s.name for s in library.list_published()])
        self.assertEqual(library.get_skill_file(NAME, "references/extra.md").content, "extra\n")
        with self.assertRaisesRegex(RetrievalError, "above the retrieval limit"):
            library.get_skill_file(NAME, "scripts/run.sh")

    def test_change_between_verification_and_read_is_not_served(self):
        """An uncoordinated edit racing with a request is still refused."""

        from haai_skills import retrieval

        real_read = retrieval._read_snapshot_file

        def racing_read(config, snapshot, rel):
            (snapshot / rel).write_text("raced\n")
            return real_read(config, snapshot, rel)

        with mock.patch.object(retrieval, "_read_snapshot_file", side_effect=racing_read):
            with self.assertRaisesRegex(RetrievalError, "integrity"):
                self.library.get_skill_file(NAME, "references/extra.md", self.good.revision)

    def test_startup_and_cli_report_corruption(self):
        (self.snapshot() / "SKILL.md").write_text("tampered\n")
        self.assertEqual(validate_serving_state(self.config)["missing_snapshots"], [NAME])
        result = run_cli("status", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"corrupt snapshot: {NAME}", result.stdout)
        self.assertIn("INTEGRITY FAILURE", result.stdout)
        data = json.loads(run_cli("status", "--bundle", str(self.bundle), "--json").stdout)
        self.assertEqual(list(data["corrupt_snapshots"]), [NAME])
        self.assertEqual(data["counts"]["corrupt_snapshots"], 1)
        self.assertTrue(lock_is_free(self.config))


if __name__ == "__main__":
    unittest.main()
