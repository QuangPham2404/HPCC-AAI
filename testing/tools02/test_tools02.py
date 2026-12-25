"""TOOLS-02 acceptance tests: registry, catalogue, publication, integrity,
admission and withdrawal. Holders are real independent processes, but only
simulate a running call; real tool processes are covered by TOOLS-03.

    cd testing/tools02 && <python> -m unittest discover -s . -p 'test_*.py' -v
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TESTING = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TESTING))

from tools_common.fixtures import ECHO_SH, EMPTY, PYTHON, SUM_PY, make_bundle, make_tool, run_cli, tree_state  # noqa: E402

from haai_tools import coordination, maintenance, process  # noqa: E402
from haai_tools.config import load_config  # noqa: E402
from haai_tools.coordination import admit, read_executions, reconcile, state_lock  # noqa: E402
from haai_tools.errors import (  # noqa: E402
    ConfigError, DrainError, HaaiToolsError, LockError, PublicationError, StateError, UnavailableError,
)
from haai_tools.library import Library  # noqa: E402

NAME = "calculate-sum"
OTHER = "echo-json"
HOLDER = str(TESTING / "tools_common" / "holder.py")


class Base(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="tools02-")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.bundle = make_bundle(self.tmp / "bundle", {"limits": {"lock_wait_seconds": 5, "drain_wait_seconds": 20}})
        self.source = make_tool(self.bundle, files={"data/table.txt": "one\n"})
        make_tool(self.bundle, OTHER, ECHO_SH, runtime="bash", schema=EMPTY, description="Echo.")
        self.library = Library(self.bundle)

    def registry(self) -> dict:
        return json.loads((self.bundle / "registry.json").read_text())

    def edit_registry(self, name: str = NAME, **values) -> None:
        data = self.registry()
        data["tools"][name].update(values)
        (self.bundle / "registry.json").write_text(json.dumps(data))

    def snapshot(self, name: str = NAME) -> Path:
        return self.bundle / self.registry()["tools"][name]["snapshot"]

    def advertised(self) -> dict[str, str]:
        return {tool.definition.name: tool.definition.description for tool in self.library.discover()[0]}

    def quick(self, **changes):
        """A library whose bounded waits end quickly."""

        library = Library(self.bundle)
        library.config = dataclasses.replace(library.config, **{"drain_wait_seconds": 0.5, "lock_wait_seconds": 0.5, **changes})
        return library

    def set_description(self, text: str) -> None:
        path = self.source / "tool.yaml"
        path.write_text(re.sub(r"^description: .*$", f"description: {text}", path.read_text(), flags=re.M))

    def holder(self, *args) -> subprocess.Popen:
        child = subprocess.Popen([PYTHON, HOLDER, *map(str, args)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

        def stop() -> None:
            if child.poll() is None:
                child.kill()
            child.wait()
            child.stdin.close()
            child.stdout.close()

        self.addCleanup(stop)
        return child

    def background_cli(self, *args) -> subprocess.Popen:
        child = subprocess.Popen([PYTHON, "-m", "haai_tools", *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (child.kill() if child.poll() is None else None, child.communicate()))
        return child

    def wait_for_state(self, state: str, name: str = NAME) -> None:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if self.registry()["tools"][name]["state"] == state:
                return
            time.sleep(0.02)
        self.fail(f"{name} never became {state}")


class LifecycleTests(Base):
    def test_publish_edit_withdraw_republish_remove(self):
        self.library.refresh()
        self.assertEqual(self.advertised(), {}, "refresh must not publish")
        first = self.library.publish(NAME).revision
        self.assertEqual(self.advertised(), {"calculate_sum": "Calculate the sum of two numeric inputs."})
        self.assertEqual(self.snapshot(), self.bundle / "published" / NAME / first)

        self.set_description("Draft text.")
        self.library.refresh()
        self.assertEqual(self.advertised()["calculate_sum"], "Calculate the sum of two numeric inputs.")
        self.assertRaisesRegex(PublicationError, "withdraw it first", self.library.publish, NAME)
        self.assertEqual(self.registry()["tools"][NAME]["revision"], first)

        self.library.unpublish(NAME)
        self.assertEqual(self.advertised(), {})
        self.assertFalse((self.bundle / "published" / NAME).exists())
        self.assertTrue((self.source / "tool.py").exists())

        second = self.library.publish(NAME).revision
        self.assertNotEqual(first, second)
        self.assertEqual(self.advertised(), {"calculate_sum": "Draft text."})
        self.library.unpublish(NAME)
        shutil.rmtree(self.source)
        self.assertEqual(self.library.refresh().details["removed"], [NAME])
        self.assertTrue(self.library.status().healthy)

    def test_snapshot_is_independent_and_not_writable(self):
        (self.source / "data/table.txt").chmod(0o640)
        self.library.publish(NAME)
        snapshot = self.snapshot()
        self.assertNotEqual((snapshot / "tool.py").stat().st_ino, (self.source / "tool.py").stat().st_ino)
        self.assertEqual((snapshot / "data/table.txt").stat().st_mode & 0o777, 0o440, "a copy must not widen access")
        shutil.rmtree(self.source)
        self.assertIn("calculate_sum", self.advertised())
        self.assertEqual(self.library.status().source_state(NAME), "missing")

    def test_unchanged_publish_is_a_verified_no_op(self):
        self.library.publish(NAME)
        before = tree_state(self.bundle)
        self.assertFalse(self.library.publish(NAME).changed)
        self.assertEqual(tree_state(self.bundle), before)

    def test_invalid_source_is_never_published(self):
        (self.source / "tool.py").unlink()
        self.assertRaises(PublicationError, self.library.publish, NAME)
        self.assertRaises(PublicationError, self.library.publish, "absent")
        self.assertFalse((self.bundle / "published").exists())
        self.assertEqual(self.advertised(), {})

    def test_publication_and_maintenance_never_execute_packages(self):
        marker = self.tmp / "marker"
        make_tool(self.bundle, "marker", f"open({str(marker)!r}, 'w')\n", files={"tests/test_x.py": f"open({str(marker)!r}, 'w')\n"})
        self.library.publish("marker")
        self.library.refresh()
        self.library.status()
        self.library.unpublish("marker")
        self.assertFalse(marker.exists())

    def test_custom_layout_and_independent_bundles(self):
        layout = {"source": "pkgs", "published": "state/pub", "registry": "state/reg/r.json", "catalogue": "docs/C.md"}
        other = make_bundle(self.tmp / "other", {"library": layout}, source="pkgs")
        make_tool(other, NAME, source="pkgs", description="Other site.")
        library = Library(other)
        self.library.publish(NAME)
        before = tree_state(self.bundle)
        library.refresh()
        library.publish(NAME)
        self.assertEqual([t.definition.description for t in library.discover()[0]], ["Other site."])
        self.assertIn("../pkgs/calculate-sum/tool.yaml", (other / "docs/C.md").read_text())
        library.unpublish(NAME)
        self.assertEqual(tree_state(self.bundle), before)


class CatalogueTests(Base):
    def test_draft_invalid_missing_and_dirty_state(self):
        self.library.refresh()
        text = (self.bundle / "CATALOG.md").read_text()
        self.assertIn("[calculate-sum](tools/calculate-sum/tool.yaml) | `calculate_sum` | python", text)
        self.assertIn("Unpublished | Passed", text)
        self.library.publish(NAME)
        self.library.publish(OTHER)
        self.set_description("Draft | with *markup*.")
        shutil.rmtree(self.bundle / "tools" / OTHER)
        self.library.refresh()
        text = (self.bundle / "CATALOG.md").read_text()
        self.assertIn(r"Draft \| with \*markup\*.", text)
        self.assertIn("**source modified**", text)
        self.assertRegex(text, r"echo-json \| `echo_json` \| bash \| Echo\. \| Published .*\*\*source missing\*\*")
        self.assertEqual(self.registry()["tools"][NAME]["metadata"]["description"], "Calculate the sum of two numeric inputs.")
        (self.source / "tool.yaml").write_text("name: [")
        report = self.library.refresh()
        self.assertEqual(report.details["published, source invalid"], [NAME])
        self.assertIn("E_MANIFEST", (self.bundle / "CATALOG.md").read_text())
        self.assertEqual(sorted(self.advertised()), ["calculate_sum", "echo_json"])

    def test_validation_record_is_not_claimed_for_changed_content(self):
        self.library.refresh()
        self.set_description("Changed.")
        self.library.publish(OTHER)  # regenerates the catalogue without validating evidence of NAME
        row = next(line for line in (self.bundle / "CATALOG.md").read_text().splitlines() if "[calculate-sum]" in line)
        self.assertIn("Not recorded for the current content", row)

    def test_status_reports_and_changes_nothing(self):
        fresh = make_bundle(self.tmp / "fresh")
        make_tool(fresh)
        before = tree_state(fresh)
        self.assertEqual(run_cli("status", "--bundle", fresh).returncode, 0)
        self.assertEqual(tree_state(fresh), before, "status of a new bundle must not create files")
        self.library.publish(NAME)
        self.set_description("Draft.")
        before = tree_state(self.bundle)
        done = run_cli("status", "--bundle", self.bundle, "--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        counts = json.loads(done.stdout)["counts"]
        self.assertEqual((counts["published"], counts["source_modified"], counts["withdrawing"]), (1, 1, 0))
        self.assertEqual(tree_state(self.bundle), before)


class IntegrityTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.library.publish(NAME)
        self.library.publish(OTHER)
        self.library.refresh()  # every coordination file exists from here on
        self.pristine = self.tmp / "pristine"
        shutil.copytree(self.bundle, self.pristine, symlinks=True)

    def restore(self) -> None:
        shutil.rmtree(self.bundle)
        shutil.copytree(self.pristine, self.bundle, symlinks=True)

    def test_changed_snapshots_are_closed_and_recoverable(self):
        def rewrite(path: Path, text: str) -> None:
            path.chmod(0o644)
            path.write_text(text)

        cases = {
            "entrypoint": lambda s: rewrite(s / "tool.py", "print(1)"),
            "support file": lambda s: rewrite(s / "data/table.txt", "two\n"),
            "manifest": lambda s: rewrite(s / "tool.yaml", (s / "tool.yaml").read_text().replace("Calculate", "Forge")),
            "execute bit": lambda s: (s / "tool.py").chmod(0o744),
            "added file": lambda s: (s / "extra.py").write_text(""),
            "bytecode": lambda s: (s / "__pycache__").mkdir(),
            "removed file": lambda s: (s / "data/table.txt").unlink(),
            "symlink": lambda s: (s / "link").symlink_to("/etc/passwd"),
            "missing": shutil.rmtree,
        }
        for label, damage in cases.items():
            with self.subTest(label):
                self.restore()
                damage(self.snapshot())
                self.assertEqual(list(self.advertised()), ["echo_json"], "only the damaged tool is hidden")
                view = self.library.status()
                self.assertFalse(view.healthy)
                self.assertEqual(view.checks[NAME].state, "missing" if label == "missing" else "corrupt")
                self.assertEqual(run_cli("status", "--bundle", self.bundle).returncode, 1)
                self.assertRaisesRegex(PublicationError, "withdraw it first", self.library.publish, NAME)
                self.library.refresh()
                self.assertNotIn("calculate_sum", self.advertised(), "refresh must not repair")
                self.library.unpublish(NAME)
                self.library.publish(NAME)
                self.assertIn("calculate_sum", self.advertised())
                self.assertTrue(self.library.status().healthy)

    def test_forged_registry_pointers_never_touch_anything(self):
        """SKILLS-04-FIX F2: a pointer must not direct a read or deletion."""

        entry = self.registry()["tools"][NAME]
        other = self.registry()["tools"][OTHER]
        cases = {
            "source": {"snapshot": f"tools/{NAME}"},
            "absolute": {"snapshot": str(self.tmp)},
            "traversal": {"snapshot": f"published/{NAME}/../../tools/{NAME}"},
            "other tool": {"snapshot": other["snapshot"], "revision": other["revision"], "checksum": other["checksum"]},
            "checksum": {"checksum": other["checksum"]},
            "revision path": {"revision": "../../tools", "checksum": "../../tools"},
            "uppercase": {"revision": entry["revision"].upper(), "checksum": entry["checksum"].upper()},
        }
        for label, values in cases.items():
            with self.subTest(label):
                self.restore()
                self.edit_registry(**values)
                before = tree_state(self.tmp)
                self.assertNotIn("calculate_sum", self.advertised())
                self.assertEqual(self.library.status().checks[NAME].state, "unsafe")
                for operation in (self.library.unpublish, self.library.publish):
                    self.assertRaises(StateError, operation, NAME)
                self.assertRaises(StateError, self.library.refresh)
                self.assertEqual(tree_state(self.tmp), before)
                self.assertIn("echo_json", self.advertised())

    def test_malformed_registry_fails_closed(self):
        good = self.registry()
        cases = ["", "{", "[]", '{"version": 9, "tools": {}}', json.dumps({**good, "tools": []}),
                 json.dumps({**good, "tools": {NAME: {"name": OTHER, "state": "published"}}}),
                 json.dumps({**good, "tools": {NAME: {"name": NAME, "state": "open"}}}),
                 json.dumps({**good, "tools": {NAME: {"name": NAME, "state": "published"}}}),
                 json.dumps({**good, "tools": {NAME: {**good["tools"][NAME], "command": "x"}}})]
        for text in cases:
            with self.subTest(text[:60]):
                (self.bundle / "registry.json").write_text(text)
                before = tree_state(self.bundle)
                self.assertRaises(StateError, self.library.discover)
                self.assertRaises(StateError, admit, self.library.config, NAME)
                for operation in (lambda: self.library.publish(NAME), lambda: self.library.unpublish(NAME), self.library.refresh):
                    self.assertRaises(StateError, operation)
                self.assertFalse(self.library.status().healthy)
                self.assertEqual(tree_state(self.bundle), before)

    def test_lost_registry_does_not_delete_snapshots(self):
        (self.bundle / "registry.json").unlink()
        self.assertEqual(self.advertised(), {})
        view = self.library.status()
        self.assertEqual(len(view.unexpected), 2)
        self.library.refresh()
        self.assertTrue(list((self.bundle / "published" / NAME).iterdir()))
        self.library.publish(NAME)
        self.assertEqual(self.registry()["tools"][NAME]["revision"], json.loads((self.pristine / "registry.json").read_text())["tools"][NAME]["revision"])

    def test_symlinked_state_is_refused_at_load_and_at_use(self):
        sentinel = self.tmp / "sentinel"
        shutil.copytree(self.bundle, sentinel)
        for name in ("published", f"published/{NAME}", "registry.json", "CATALOG.md", ".haai-tools",
                     ".haai-tools/state.lock", ".haai-tools/maintenance.lock", ".haai-tools/executions.json"):
            for target in (sentinel / name, self.bundle / "moved"):
                with self.subTest(link=name, inside=target.name == "moved"):
                    self.restore()
                    (sentinel / ".haai-tools/executions.json").touch()
                    path = self.bundle / name
                    if path.exists():
                        path.rename(self.bundle / "moved")
                    else:
                        (self.bundle / "moved").touch()
                    path.symlink_to(target)
                    before = tree_state(self.tmp)
                    for operation in (lambda: self.library.publish(NAME), lambda: self.library.unpublish(NAME)):
                        self.assertRaises(HaaiToolsError, operation)
                    if "CATALOG" not in name and "maintenance" not in name:
                        self.assertRaises(HaaiToolsError, admit, self.library.config, NAME) if "published" not in name else None
                        try:
                            self.assertNotIn("calculate_sum", self.advertised())
                        except StateError:
                            pass
                    self.assertNotEqual(run_cli("unpublish", "--bundle", self.bundle, NAME).returncode, 0)
                    self.assertEqual(tree_state(self.tmp), before)
        self.restore()
        (self.bundle / "published").rename(self.bundle / "moved")
        (self.bundle / "published").symlink_to(self.bundle / "moved")
        self.assertRaises(ConfigError, load_config, self.bundle)

    def test_refresh_retires_only_provable_leftovers(self):
        published = self.bundle / "published"
        revision = self.snapshot().name
        self.library.unpublish(OTHER)
        kept = {
            "loose file": published / "notes.txt",
            "foreign directory": published / "Not A Tool",
            "look-alike staging": published / NAME / ".staging-mine",
            "wrong content": published / NAME / ("0" * 64),
        }
        for path in kept.values():
            path.write_text("keep") if path.suffix else path.mkdir()
        (kept["wrong content"] / "keep.txt").write_text("keep")
        staging = published / NAME / ".staging-123-0123456789ab"
        staging.mkdir()
        (staging / "partial").write_text("x")
        orphan = published / OTHER / json.loads((self.pristine / "registry.json").read_text())["tools"][OTHER]["revision"]
        orphan.parent.mkdir()
        shutil.copytree(self.pristine / orphan.relative_to(self.bundle), orphan)
        self.assertFalse(self.library.status().healthy)
        report = self.library.refresh()
        self.assertEqual(sorted(report.details["retired"]), sorted(str(p.relative_to(self.bundle)) for p in (staging, orphan)))
        self.assertEqual(len(report.details["unexpected"]), 4)
        self.assertTrue(all(path.exists() for path in kept.values()))
        self.assertTrue((published / NAME / revision / "tool.py").exists())

    def test_occupied_unverified_target_is_refused(self):
        self.library.unpublish(NAME)
        target = self.pristine / "published" / NAME
        revision = next(target.iterdir()).name
        blocked = self.bundle / "published" / NAME / revision
        blocked.mkdir(parents=True)
        (blocked / "keep.txt").write_text("keep")
        self.assertRaisesRegex(PublicationError, "not a verified snapshot", self.library.publish, NAME)
        self.assertEqual([p.name for p in blocked.parent.iterdir()], [revision])
        self.assertEqual((blocked / "keep.txt").read_text(), "keep")


class FailureInjectionTests(Base):
    def test_registry_failure_leaves_nothing_active(self):
        with mock.patch.object(maintenance, "write_registry", side_effect=OSError(28, "No space left")):
            self.assertRaisesRegex(PublicationError, "was not published", self.library.publish, NAME)
        self.assertEqual(self.advertised(), {})
        self.assertTrue(self.library.publish(NAME).changed, "the verified leftover is reused")
        self.assertTrue(self.library.status().healthy)

    def test_staging_failures_clean_up(self):
        def tampered(source, target, config):
            real_copy(source, target, config)
            (target / "link").symlink_to("/etc")

        real_copy = maintenance.copy_package
        for fault in ({"side_effect": OSError(28, "No space left")}, {"side_effect": tampered}, {"side_effect": KeyboardInterrupt}):
            with self.subTest(str(fault)):
                with mock.patch.object(maintenance, "copy_package", **fault):
                    self.assertRaises((OSError, PublicationError, KeyboardInterrupt), self.library.publish, NAME)
                self.assertFalse((self.bundle / "published" / NAME).exists())
        self.assertFalse((self.bundle / "registry.json").exists())

    def test_other_publication_survives_a_failure(self):
        self.library.publish(OTHER)
        before = tree_state(self.bundle / "published")
        with mock.patch.object(maintenance, "copy_package", side_effect=OSError(5, "I/O error")):
            self.assertRaises(OSError, self.library.publish, NAME)
        self.assertEqual(tree_state(self.bundle / "published"), before)
        self.assertEqual(list(self.advertised()), ["echo_json"])

    def test_catalogue_failure_is_reported_but_not_a_rollback(self):
        real = maintenance.atomic_write

        def fail(path, data):
            if path.name == "CATALOG.md":
                raise OSError(28, "No space left")
            real(path, data)

        with mock.patch.object(maintenance, "atomic_write", side_effect=fail):
            report = self.library.publish(NAME)
            self.assertTrue(report.changed and report.problems)
            self.assertIn("calculate_sum", self.advertised())
            report = self.library.unpublish(NAME)
            self.assertTrue(report.changed and report.problems)
        self.assertEqual(self.advertised(), {})

    def test_failures_while_withdrawing_never_reopen(self):
        self.library.publish(NAME)
        with mock.patch.object(maintenance, "write_registry", side_effect=OSError(28, "No space left")):
            self.assertRaises(OSError, self.library.unpublish, NAME)
        self.assertIn("calculate_sum", self.advertised(), "the gate never closed, so nothing changed")
        with mock.patch.object(maintenance, "_drain", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, self.library.unpublish, NAME)
        self.assertEqual(self.advertised(), {})
        self.assertTrue(self.snapshot().exists())
        self.assertRaises(UnavailableError, admit, self.library.config, NAME)
        self.assertRaisesRegex(PublicationError, "being withdrawn", self.library.publish, NAME)
        self.library.refresh()
        self.assertEqual(self.registry()["tools"][NAME]["state"], "withdrawing")
        self.assertIn("Withdrawing", (self.bundle / "CATALOG.md").read_text())
        self.assertTrue(self.library.unpublish(NAME).changed)

    def test_failed_deletion_is_reported_and_finished_by_refresh(self):
        self.library.publish(NAME)
        with mock.patch.object(maintenance, "retire", side_effect=OSError(5, "I/O error")):
            report = self.library.unpublish(NAME)
        self.assertTrue(report.changed and report.problems)
        self.assertEqual(self.advertised(), {})
        self.assertEqual(len(self.library.refresh().details["retired"]), 1)
        self.assertTrue(self.library.status().healthy)


class AdmissionTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.library.publish(NAME)
        self.library.publish(OTHER)

    def test_withdrawal_closes_then_drains_then_retires(self):
        holder = self.holder("hold", self.bundle, NAME)
        self.assertTrue(holder.stdout.readline().startswith("ADMITTED"))
        snapshot = self.snapshot()
        cli = self.background_cli("unpublish", "--bundle", self.bundle, NAME)
        self.wait_for_state("withdrawing")

        refused = subprocess.run([PYTHON, HOLDER, "try", str(self.bundle), NAME], capture_output=True, text=True)
        self.assertEqual((refused.returncode, refused.stdout), (3, "REFUSED the tool is being withdrawn\n"))
        self.assertEqual(list(self.advertised()), ["echo_json"])
        other = subprocess.run([PYTHON, HOLDER, "try", str(self.bundle), OTHER], capture_output=True, text=True)
        self.assertEqual(other.returncode, 0, "another tool stays available during the drain")
        self.assertTrue(self.library.unpublish(OTHER).changed, "another tool can be maintained during the drain")
        self.assertTrue(self.library.publish(OTHER).changed)
        self.assertRaises(PublicationError, self.library.publish, NAME)
        self.assertIsNone(cli.poll())
        self.assertTrue(snapshot.exists())
        view = self.library.status()
        self.assertEqual([(r.tool, s) for r, s in view.executions], [(NAME, "active")])

        holder.stdin.write("go\n")
        holder.stdin.flush()
        self.assertEqual(holder.stdout.readline(), "INTACT True\n")
        self.assertEqual(cli.communicate(timeout=20)[1], "")
        self.assertEqual(cli.returncode, 0)
        self.assertFalse(snapshot.exists())
        self.assertEqual(self.registry()["tools"][NAME]["state"], "unpublished")

    def test_bounded_drain_keeps_the_tool_closed_and_is_retryable(self):
        admission = admit(self.library.config, NAME)
        self.assertRaisesRegex(DrainError, "active on host", self.quick().unpublish, NAME)
        self.assertTrue(self.snapshot().exists())
        self.assertRaises(UnavailableError, admit, self.library.config, NAME)
        admission.release()
        admission.release()
        report = self.library.unpublish(NAME)
        self.assertTrue(report.changed)
        self.assertIn("continued the withdrawal", report.notes[0])

    def test_concurrent_withdrawals_retire_once(self):
        holder = self.holder("hold", self.bundle, NAME)
        holder.stdout.readline()
        commands = [self.background_cli("unpublish", "--bundle", self.bundle, NAME) for _ in range(3)]
        self.wait_for_state("withdrawing")
        time.sleep(1)
        self.assertEqual([c.poll() for c in commands], [None] * 3)
        holder.stdin.write("go\n")
        holder.stdin.flush()
        outputs = [c.communicate(timeout=30) for c in commands]
        self.assertEqual([c.returncode for c in commands], [0, 0, 0], outputs)
        self.assertEqual(sum("withdrew" in out for out, _ in outputs), 1)

    def test_admission_race_never_loses_a_pinned_snapshot(self):
        workers = [self.holder("churn", self.bundle, NAME, 80) for _ in range(3)]
        for _ in range(5):
            self.library.unpublish(NAME)
            self.library.publish(NAME)
            time.sleep(0.05)
        for worker in workers:
            out = worker.communicate(timeout=60)[0]
            self.assertEqual(worker.returncode, 0, out)
            self.assertRegex(out, r"admitted=[1-9]\d* .*damaged=0")
        self.assertEqual(read_executions(self.library.config), {})

    def test_killed_owner_without_processes_is_proven_idle(self):
        holder = self.holder("hold", self.bundle, NAME)
        holder.stdout.readline()
        holder.kill()
        holder.wait()
        view = self.library.status()
        self.assertEqual([s for _, s in view.executions], ["idle"])
        self.assertFalse(view.healthy)
        self.assertRaisesRegex(UnavailableError, "not verifiably finished", admit, self.library.config, NAME)
        self.assertNotIn("calculate_sum", self.advertised())
        self.library.refresh()
        self.assertIn("calculate_sum", self.advertised())
        self.assertTrue(self.library.status().healthy)

    def test_killed_owner_with_a_marked_process_blocks_retirement(self):
        """The owner's lock and life are gone, the (stand-in) child is not."""

        holder = self.holder("hold", self.bundle, NAME)
        holder.stdout.readline()
        record = next(iter(read_executions(self.library.config).values()))
        orphan = subprocess.Popen(["sleep", "60"], env={"PATH": os.environ["PATH"], process.MARKER: record.id})
        self.addCleanup(lambda: (orphan.kill(), orphan.wait()))
        holder.kill()
        holder.wait()
        self.assertRaisesRegex(DrainError, "orphaned", self.quick().unpublish, NAME)
        self.assertTrue(self.snapshot().exists())
        self.assertIsNone(orphan.poll(), "an orphan is not stopped before its deadline")
        orphan.kill()
        orphan.wait()
        self.assertTrue(self.library.unpublish(NAME).changed)

    def test_child_still_starting_when_its_owner_died_is_found(self):
        """Its marker becomes visible only after a slow program start."""

        holder = self.holder("hold", self.bundle, NAME)
        holder.stdout.readline()
        record = next(iter(read_executions(self.library.config).values()))
        holder.kill()
        holder.wait()
        slow = subprocess.Popen(["bash", "-c", f"sleep 1; exec env {process.MARKER}={record.id} sleep 60"])
        self.addCleanup(lambda: (slow.kill(), slow.wait()))
        self.assertEqual(coordination.classify(record), "orphaned")

    def test_expired_orphan_is_stopped(self):
        holder = self.holder("hold", self.bundle, NAME)
        holder.stdout.readline()
        record = next(iter(read_executions(self.library.config).values()))
        orphan = subprocess.Popen(["sleep", "60"], env={"PATH": os.environ["PATH"], process.MARKER: record.id})
        bystander = subprocess.Popen(["sleep", "60"])
        for child in (orphan, bystander):
            self.addCleanup(lambda child=child: (child.kill(), child.wait()))
        holder.kill()
        holder.wait()
        with mock.patch.object(coordination.Execution, "expired", True):
            self.library.refresh()
        self.assertEqual(read_executions(self.library.config), {}, "one command is enough")
        self.assertIn("calculate_sum", self.advertised())
        self.assertEqual(orphan.wait(timeout=5), -9)
        self.assertIsNone(bystander.poll())

    def test_execution_of_another_host_is_unknown_until_confirmed(self):
        admission = admit(self.library.config, NAME)
        path = self.bundle / ".haai-tools/executions.json"
        for change in ({"boot_id": "another-boot"}, {"pid_namespace": "pid:[1]"}):
            with self.subTest(str(change)):
                data = json.loads(path.read_text())
                data["executions"][0]["host"] = {**process.current_host().to_dict(), "hostname": "node-b", **change}
                path.write_text(json.dumps(data))
                self.assertEqual([s for _, s in self.library.status().executions], ["unknown"])
                self.assertRaises(UnavailableError, admit, self.library.config, NAME)
                self.assertRaisesRegex(DrainError, "unknown on host node-b", self.quick().unpublish, NAME)
                self.assertRaises(DrainError, self.quick().unpublish, NAME, assume_idle_host="node-c")
        report = self.library.unpublish(NAME, assume_idle_host="node-b")
        self.assertTrue(report.changed)
        self.assertIn("confirmed by the administrator", " ".join(report.notes))
        admission.release()

    def test_confirmation_cannot_override_a_verifiable_execution(self):
        admission = admit(self.library.config, NAME)
        host = process.current_host().hostname
        self.assertRaises(DrainError, self.quick().unpublish, NAME, assume_idle_host=host)
        admission.release()

    def test_malformed_execution_state_fails_closed(self):
        path = self.bundle / ".haai-tools/executions.json"
        for text in ("{", "[]", '{"executions": [{}]}', '{"executions": [{"id": "x"}]}', '{"executions": 5}'):
            with self.subTest(text):
                path.write_text(text)
                self.assertRaises(HaaiToolsError, admit, self.library.config, NAME)
                self.assertRaises(StateError, self.library.unpublish, NAME)
                self.assertTrue(self.snapshot().exists())
                self.assertFalse(self.library.status().healthy)

    def test_forged_scratch_location_is_never_deleted(self):
        admission = admit(self.library.config, NAME)
        victim = self.tmp / "victim"
        victim.mkdir()
        path = self.bundle / ".haai-tools/executions.json"
        original = path.read_text()
        data = json.loads(original)
        data["executions"][0].update(owner=[2**22 + 1, 1], scratch=str(victim))
        path.write_text(json.dumps(data))
        self.assertRaises(StateError, self.library.unpublish, NAME)
        self.assertTrue(victim.exists())
        path.write_text(original)
        admission.release()

    def test_lock_waits_are_bounded(self):
        library = self.quick()
        with state_lock(self.library.config):
            started = time.monotonic()
            self.assertRaises(LockError, admit, library.config, NAME)
            self.assertLess(time.monotonic() - started, 3)
        with coordination.maintenance_lock(self.library.config):
            self.assertRaises(LockError, library.publish, NAME)
            admit(library.config, NAME).release()  # maintenance does not block calls

    def test_reused_session_pid_is_not_ours(self):
        child = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.addCleanup(lambda: (child.kill(), child.wait()))
        started = process.start_time(child.pid)
        self.assertEqual(process.tool_processes("0" * 32, (child.pid, started)), [child.pid])
        self.assertEqual(process.tool_processes("0" * 32, (child.pid, started - 1)), [])
        self.assertEqual(reconcile(self.library.config), [])


class CliTests(Base):
    def test_five_commands_and_exit_codes(self):
        def cli(*args):
            done = run_cli(args[0], "--bundle", self.bundle, *args[1:])
            return done.returncode, done.stdout + done.stderr

        self.assertEqual(cli("validate")[0], 0)
        self.assertEqual(cli("refresh")[0], 0)
        code, text = cli("publish", NAME)
        self.assertEqual(code, 0)
        self.assertRegex(text, r"published calculate-sum\n  revision : [0-9a-f]{64}")
        self.set_description("Draft.")
        self.assertEqual(cli("publish", NAME)[0], 1)
        self.assertIn("source modified", cli("status")[1])
        self.assertEqual(cli("unpublish", NAME)[0], 0)
        self.assertEqual(cli("unpublish", NAME)[0], 0)
        self.assertEqual(cli("publish", "../x")[0], 2)
        self.assertEqual(cli("publish")[0], 2)
        self.assertNotIn(SUM_PY, text)


if __name__ == "__main__":
    unittest.main()
