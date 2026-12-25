"""SKILLS-02 acceptance tests: registry, catalogue, publication lifecycle,
failure safety, coordination and the administrative CLI.

Covers S02-1..S02-5 locally with synthetic packages generated in temporary
directories and real independent processes for lock contention, release,
interrupted operations and reader consistency. S02-4 additionally requires
the PRACE NFS-backed filesystem run (prace-job.sh, evidence/). Run with the
implementation virtualenv:

    cd testing/skills02 && implementation/.venv/bin/python -m unittest discover -s . -p 'test_*.py' -v
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TESTING_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TESTING_DIR))

from skills_common.fixtures import PYTHON, make_bundle, make_skill, populate, run_cli  # noqa: E402
from skills_common import lock_helper  # noqa: E402,F401

from haai_skills import maintenance  # noqa: E402
from haai_skills.catalogue import render_catalogue  # noqa: E402
from haai_skills.config import load_config  # noqa: E402
from haai_skills.errors import LockError, PublicationError, RetrievalError, StateError  # noqa: E402
from haai_skills.library import Library  # noqa: E402
from haai_skills.locking import lock_is_free, maintenance_lock, read_lock  # noqa: E402
from haai_skills.registry import PUBLISHED, UNPUBLISHED, atomic_write_bytes, load_registry, write_registry  # noqa: E402
from haai_skills.validation import validate_package  # noqa: E402

HELPER = str(Path(__file__).resolve().parent.parent / "skills_common" / "lock_helper.py")


def helper(*args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run([PYTHON, HELPER, *args], capture_output=True, text=True, timeout=timeout)


def start_helper(*args: str) -> subprocess.Popen:
    return subprocess.Popen([PYTHON, HELPER, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def wait_for_line(process: subprocess.Popen, expected: str, timeout: float = 10.0) -> str:
    line = process.stdout.readline()
    assert line, f"helper exited early: {process.stderr.read()}"
    assert line.strip().startswith(expected), f"unexpected helper output {line!r}"
    return line


def _dir_digest(path: Path) -> str:
    hasher = hashlib.sha256()
    for item in sorted(p for p in path.rglob("*") if p.is_file()):
        hasher.update(item.relative_to(path).as_posix().encode())
        hasher.update(hashlib.sha256(item.read_bytes()).digest())
    return hasher.hexdigest()


class LibraryTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skills02-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bundle = make_bundle(self.tmp / "library")
        self.library = Library(self.bundle)

    def publish(self, name: str):
        self.library.refresh()
        return self.library.publish(name)

    def edit(self, name: str, text: str, rel: str = "SKILL.md"):
        path = self.bundle / "skills" / name / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class RegistryTests(LibraryTestCase):
    def test_absent_registry_is_none_and_invalid_registry_is_an_error(self):
        self.assertIsNone(load_registry(self.bundle / "registry.json"))
        (self.bundle / "registry.json").write_text("{not json", encoding="utf-8")
        with self.assertRaisesRegex(StateError, "not valid JSON"):
            load_registry(self.bundle / "registry.json")
        (self.bundle / "registry.json").write_text(json.dumps({"version": 99, "skills": {}}), encoding="utf-8")
        with self.assertRaisesRegex(StateError, "unsupported version"):
            load_registry(self.bundle / "registry.json")

    def test_entry_validation(self):
        cases = {
            json.dumps({"version": 1, "skills": {"a": {"state": "published"}}}): "lacks required key",
            json.dumps({"version": 1, "skills": {"a": {"name": "b", "state": "unpublished"}}}): "claims name",
            json.dumps({"version": 1, "skills": {"a": {"name": "a", "state": "weird"}}}): "unsupported state",
            json.dumps({"version": 1, "skills": {"a": {"name": "a", "state": "published"}}}): "lacks a valid revision",
            json.dumps({"version": 1, "skills": []}): "must be an object",
            json.dumps([1, 2]): "must contain a JSON object",
        }
        for payload, fragment in cases.items():
            with self.subTest(fragment=fragment):
                (self.bundle / "registry.json").write_text(payload, encoding="utf-8")
                with self.assertRaisesRegex(StateError, fragment):
                    load_registry(self.bundle / "registry.json")

    def test_atomic_write_leaves_no_temporary_files(self):
        target = self.bundle / "state.json"
        atomic_write_bytes(target, b"one")
        atomic_write_bytes(target, b"two")
        self.assertEqual(target.read_bytes(), b"two")
        self.assertEqual(sorted(p.name for p in self.bundle.iterdir()), ["skills", "state.json"])
        with mock.patch("os.replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                atomic_write_bytes(target, b"three")
        self.assertEqual(target.read_bytes(), b"two")
        self.assertEqual(sorted(p.name for p in self.bundle.iterdir()), ["skills", "state.json"])


class CatalogueTests(LibraryTestCase):
    """S02-1: generated catalogue and registry."""

    def catalogue(self) -> str:
        return (self.bundle / "CATALOG.md").read_text(encoding="utf-8")

    def test_empty_library_catalogue(self):
        report = self.library.refresh()
        self.assertTrue((self.bundle / "registry.json").exists())
        self.assertTrue((self.bundle / "CATALOG.md").exists())
        self.assertIn("| Packages in `skills/` | 0 |", self.catalogue())
        self.assertIn("| Published skills | 0 |", self.catalogue())
        self.assertEqual(report.added, [])

    def test_catalogue_describes_valid_invalid_and_published_skills(self):
        make_skill(self.bundle / "skills", "job-debugging", extra="category: Scheduler\nscope: batch jobs\n")
        make_skill(self.bundle / "skills", "job-submission")
        (self.bundle / "skills" / "broken").mkdir()
        self.publish("job-debugging")
        text = self.catalogue()
        self.assertIn("| Packages in `skills/` | 3 |", text)
        self.assertIn("| Valid packages | 2 |", text)
        self.assertIn("| Invalid packages | 1 |", text)
        self.assertIn("| Published skills | 1 |", text)
        self.assertIn("[job-debugging](skills/job-debugging/SKILL.md)", text)
        self.assertIn("Diagnose failed, pending or timeout batch jobs", text)
        self.assertIn("Scheduler / batch jobs", text)
        self.assertIn("Published — revision `", text)
        self.assertIn("[job-submission](skills/job-submission/SKILL.md)", text)
        self.assertIn("| Unpublished | Passed (checked ", text)
        self.assertIn("broken (SKILL.md missing)", text)
        self.assertNotIn("[broken]", text)
        self.assertIn("- error `E_MISSING_SKILL_MD`", text)

    def test_catalogue_links_resolve_to_existing_files(self):
        make_skill(self.bundle / "skills", "job-debugging")
        self.library.refresh()
        links = re.findall(r"\]\(([^)]+)\)", self.catalogue())
        self.assertTrue(links)
        for link in links:
            self.assertTrue((self.bundle / link).exists(), link)

    def test_validation_evidence_is_honest(self):
        make_skill(self.bundle / "skills", "job-debugging")
        self.library.refresh()
        self.assertRegex(self.catalogue(), r"\| Passed \(checked ")
        self.edit("job-debugging", (self.bundle / "skills" / "job-debugging" / "SKILL.md").read_text() + "\nMore.\n")
        status = self.library.status()
        self.assertEqual(status.observation.counts()["published_dirty"], 0)
        live = render_catalogue(status.observation, load_config(self.bundle), "now")
        self.assertIn("Not validated for current content (last checked ", live)
        self.assertIn("| Passed (checked ", self.catalogue())
        self.library.refresh()
        self.assertIn("| Passed (checked ", self.catalogue())
        self.assertNotIn("Not validated", self.catalogue())

    def test_refresh_detects_add_modify_delete_without_publishing(self):
        make_skill(self.bundle / "skills", "job-debugging")
        self.publish("job-debugging")
        before = load_registry(self.bundle / "registry.json").get("job-debugging")
        make_skill(self.bundle / "skills", "new-skill")
        self.edit("job-debugging", "---\nname: job-debugging\ndescription: Diagnose failed batch jobs on the cluster scheduler. Use when a job fails.\n---\nChanged body\n")
        report = self.library.refresh()
        after = load_registry(self.bundle / "registry.json")
        self.assertEqual(after.get("job-debugging").revision, before.revision)
        self.assertEqual(after.get("job-debugging").snapshot, before.snapshot)
        self.assertEqual(after.get("new-skill").state, UNPUBLISHED)
        self.assertEqual(report.dirty, ["job-debugging"])
        self.assertIn("job-debugging", report.updated)
        self.assertIn("new-skill", report.added)
        self.assertIn("**source modified** since publication", self.catalogue())
        self.assertIn("| Published, source modified since publication | 1 |", self.catalogue())
        shutil.rmtree(self.bundle / "skills" / "new-skill")
        report = self.library.refresh()
        self.assertEqual(report.removed, ["new-skill"])
        self.assertIsNone(load_registry(self.bundle / "registry.json").get("new-skill"))

    def test_missing_published_source_is_reported_without_broken_link(self):
        make_skill(self.bundle / "skills", "job-debugging")
        self.publish("job-debugging")
        shutil.rmtree(self.bundle / "skills" / "job-debugging")
        report = self.library.refresh()
        self.assertEqual(report.missing_source, ["job-debugging"])
        entry = load_registry(self.bundle / "registry.json").get("job-debugging")
        self.assertEqual(entry.state, PUBLISHED)
        text = self.catalogue()
        self.assertIn("job-debugging (source missing)", text)
        self.assertNotIn("[job-debugging]", text)
        self.assertIn("**SOURCE MISSING**", text)
        self.assertIn("| Published, source missing | 1 |", text)
        self.assertEqual(self.library.get_skill("job-debugging").name, "job-debugging")

    def test_catalogue_is_regenerated_not_hand_edited(self):
        make_skill(self.bundle / "skills", "job-debugging")
        self.library.refresh()
        (self.bundle / "CATALOG.md").write_text("hand edited", encoding="utf-8")
        self.library.refresh()
        self.assertIn("# Skills Library catalogue", self.catalogue())

    def test_pipes_and_newlines_in_descriptions_are_escaped(self):
        make_skill(self.bundle / "skills", "odd", description="Handles a | b\nand newlines for odd | packages on the cluster. Use when needed.")
        self.library.refresh()
        row = next(line for line in self.catalogue().splitlines() if line.startswith("| [odd]"))
        self.assertIn("a \\| b", row)
        self.assertNotIn("\n", row)


class PublicationLifecycleTests(LibraryTestCase):
    """S02-2: the per-skill lifecycle."""

    def test_add_refresh_publish_unpublish_edit_republish_remove(self):
        make_skill(self.bundle / "skills", "job-debugging")
        make_skill(self.bundle / "skills", "job-submission")
        self.library.refresh()
        self.assertEqual(self.library.list_published(), [])
        self.assertFalse(self.library.unpublish("job-debugging").changed)
        report = self.publish("job-debugging")
        self.assertEqual(len(report.revision), 64)
        snapshot = self.bundle / report.snapshot
        self.assertTrue((snapshot / "SKILL.md").is_file())
        self.assertEqual(load_registry(self.bundle / "registry.json").get("job-debugging").checksum, report.checksum)
        listed = self.library.list_published()
        self.assertEqual([s.name for s in listed], ["job-debugging"])
        self.assertEqual(listed[0].revision, report.revision)
        self.assertIn("failed, pending or timeout", listed[0].description)

        unpublish = self.library.unpublish("job-debugging")
        self.assertTrue(unpublish.changed)
        self.assertEqual(load_registry(self.bundle / "registry.json").get("job-debugging").state, UNPUBLISHED)
        self.assertFalse(snapshot.exists())
        self.assertTrue((self.bundle / "skills" / "job-debugging" / "SKILL.md").exists())
        self.assertEqual(self.library.list_published(), [])
        with self.assertRaisesRegex(RetrievalError, "not published"):
            self.library.get_skill("job-debugging")
        self.assertFalse(self.library.unpublish("job-debugging").changed)

        self.edit("job-debugging", "---\nname: job-debugging\ndescription: Diagnose failed batch jobs on the cluster scheduler. Use when a job fails or hangs.\n---\nNew instructions\n")
        second = self.publish("job-debugging")
        self.assertNotEqual(second.revision, report.revision)
        self.assertIsNone(second.previous_revision)
        self.assertFalse(snapshot.exists())
        third = self.publish("job-debugging")
        self.assertTrue(third.already_current)
        self.assertEqual(third.previous_revision, second.revision)
        self.assertIn("New instructions", self.library.get_skill("job-debugging").content)

        shutil.rmtree(self.bundle / "skills" / "job-debugging")
        self.library.unpublish("job-debugging")
        refresh = self.library.refresh()
        self.assertEqual(refresh.removed, ["job-debugging"])
        self.assertIsNone(load_registry(self.bundle / "registry.json").get("job-debugging"))
        self.assertEqual([s.name for s in self.library.list_published()], [])

    def test_snapshot_is_independent_from_source_edits(self):
        make_skill(self.bundle / "skills", "job-debugging")
        report = self.publish("job-debugging")
        snapshot = self.bundle / report.snapshot
        before = _dir_digest(snapshot)
        self.edit("job-debugging", "---\nname: job-debugging\ndescription: Diagnose failed batch jobs on the cluster scheduler. Use when a job fails or hangs.\n---\nTampered\n")
        self.edit("job-debugging", "tampered\n", rel="references/checklist.md")
        (self.bundle / "skills" / "job-debugging" / "references" / "extra.md").write_text("extra\n")
        self.assertEqual(_dir_digest(snapshot), before)
        document = self.library.get_skill("job-debugging")
        self.assertNotIn("Tampered", document.content)
        self.assertEqual(document.revision, report.revision)
        self.assertNotIn("tampered", self.library.get_skill_file("job-debugging", "references/checklist.md").content)
        status = self.library.status()
        self.assertEqual(status.observation.counts()["published_dirty"], 1)
        self.assertTrue(status.integrity_ok)

    def test_source_is_never_served_even_when_known(self):
        make_skill(self.bundle / "skills", "job-debugging", files={"references/secret.md": "unpublished draft\n"})
        self.library.refresh()
        with self.assertRaisesRegex(RetrievalError, "not published"):
            self.library.get_skill("job-debugging")
        with self.assertRaisesRegex(RetrievalError, "not published"):
            self.library.get_skill_file("job-debugging", "references/secret.md")
        self.publish("job-debugging")
        self.edit("job-debugging", "draft change\n", rel="references/secret.md")
        self.assertEqual(self.library.get_skill_file("job-debugging", "references/secret.md").content, "unpublished draft\n")

    def test_publishing_one_skill_leaves_others_untouched(self):
        make_skill(self.bundle / "skills", "job-debugging")
        make_skill(self.bundle / "skills", "job-submission")
        first = self.publish("job-debugging")
        second = self.publish("job-submission")
        first_snapshot = self.bundle / first.snapshot
        stat_before = first_snapshot.stat().st_mtime_ns
        content_before = _dir_digest(first_snapshot)
        entry_before = load_registry(self.bundle / "registry.json").get("job-debugging")
        self.publish("job-submission")
        self.assertEqual(first_snapshot.stat().st_mtime_ns, stat_before)
        self.assertEqual(_dir_digest(first_snapshot), content_before)
        entry_after = load_registry(self.bundle / "registry.json").get("job-debugging")
        self.assertEqual(entry_after.revision, entry_before.revision)
        self.assertEqual(entry_after.published_at, entry_before.published_at)
        self.assertTrue((self.bundle / second.snapshot).exists())
        self.assertEqual(sorted(p.name for p in (self.bundle / "published" / "job-debugging").iterdir()), [first.revision])

    def test_republishing_unchanged_content_is_a_noop(self):
        make_skill(self.bundle / "skills", "job-debugging")
        first = self.publish("job-debugging")
        second = self.publish("job-debugging")
        self.assertTrue(second.already_current)
        self.assertEqual(second.revision, first.revision)
        self.assertEqual(len(list((self.bundle / "published" / "job-debugging").iterdir())), 1)

    def test_publish_requires_valid_existing_source(self):
        with self.assertRaisesRegex(PublicationError, "source package not found"):
            self.library.publish("ghost")
        (self.bundle / "skills" / "broken").mkdir()
        self.library.refresh()
        registry_before = (self.bundle / "registry.json").read_bytes()
        with self.assertRaisesRegex(PublicationError, "invalid"):
            self.library.publish("broken")
        self.assertEqual((self.bundle / "registry.json").read_bytes(), registry_before)
        self.assertFalse((self.bundle / "published" / "broken").exists())

    def test_publication_validates_staged_material_not_earlier_check(self):
        make_skill(self.bundle / "skills", "job-debugging")
        real_validate = maintenance.validate_package

        def validate_then_break(path, config, **kwargs):
            report = real_validate(path, config, **kwargs)
            if ".staging-" in str(path):
                (path / "SKILL.md").write_text("broken after validation\n", encoding="utf-8")
                report = real_validate(path, config, **kwargs)
            return report

        with mock.patch.object(maintenance, "validate_package", side_effect=validate_then_break):
            with self.assertRaisesRegex(PublicationError, "staged copy failed validation"):
                self.publish("job-debugging")
        self.assertIsNone(load_registry(self.bundle / "registry.json").get("job-debugging").revision)
        self.assertFalse((self.bundle / "published" / "job-debugging").exists())

    def test_publication_checksum_matches_snapshot_and_revision_is_content_address(self):
        make_skill(self.bundle / "skills", "job-debugging")
        report = self.publish("job-debugging")
        snapshot = self.bundle / report.snapshot
        snapshot_report = validate_package(snapshot, load_config(self.bundle), name="job-debugging")
        self.assertEqual(snapshot_report.checksum, report.checksum)
        self.assertEqual(report.revision, report.checksum)
        self.assertEqual(validate_package(self.bundle / "skills" / "job-debugging", load_config(self.bundle)).checksum, report.checksum)


class FailureSafetyTests(LibraryTestCase):
    """S02-3: injection at the publication boundaries."""

    def setUp(self):
        super().setUp()
        make_skill(self.bundle / "skills", "job-debugging")
        self.good = self.publish("job-debugging")
        self.edit("job-debugging", "---\nname: job-debugging\ndescription: Diagnose failed batch jobs on the cluster scheduler. Use when a job fails or hangs.\n---\nEdited\n")

    def registry_bytes(self) -> bytes:
        return (self.bundle / "registry.json").read_bytes()

    def test_staging_failure_preserves_previous_state(self):
        before = self.registry_bytes()
        with mock.patch.object(maintenance.shutil, "copytree", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.library.publish("job-debugging")
        self.assertEqual(self.registry_bytes(), before)
        self.assertEqual(self.library.get_skill("job-debugging").revision, self.good.revision)
        self.assertEqual([p.name for p in (self.bundle / "published" / "job-debugging").iterdir()], [self.good.revision])
        self.assertTrue(lock_is_free(load_config(self.bundle)))

    def test_activation_failure_leaves_previous_snapshot_active_and_reports_orphan(self):
        before = self.registry_bytes()
        with mock.patch.object(maintenance, "write_registry", side_effect=OSError("registry write failed")):
            with self.assertRaises(OSError):
                self.library.publish("job-debugging")
        self.assertEqual(self.registry_bytes(), before)
        self.assertEqual(self.library.get_skill("job-debugging").revision, self.good.revision)
        status = self.library.status()
        self.assertFalse(status.integrity_ok)
        self.assertEqual(len(status.observation.orphan_snapshots), 1)
        report = self.library.refresh()
        self.assertEqual(len(report.retired), 1)
        self.assertTrue(self.library.status().integrity_ok)
        self.assertEqual(sorted(p.name for p in (self.bundle / "published" / "job-debugging").iterdir()), [self.good.revision])

    def test_catalogue_failure_after_activation_is_reported_and_repaired(self):
        with mock.patch.object(maintenance, "write_catalogue", side_effect=OSError("catalogue io")):
            report = self.library.publish("job-debugging")
        self.assertIsNotNone(report.catalogue_error)
        self.assertNotEqual(report.revision, self.good.revision)
        self.assertEqual(self.library.get_skill("job-debugging").revision, report.revision)
        self.assertIn("Edited", self.library.get_skill("job-debugging").content)
        self.library.refresh()
        self.assertIn(report.revision[:12], (self.bundle / "CATALOG.md").read_text())

    def test_unpublish_removes_access_before_retirement_and_reports_retirement_failure(self):
        real_retire = maintenance._retire_path

        def failing_retire(path):
            if path.name == self.good.revision:
                raise OSError("busy")
            return real_retire(path)

        with mock.patch.object(maintenance, "_retire_path", side_effect=failing_retire):
            report = self.library.unpublish("job-debugging")
        self.assertTrue(report.changed)
        self.assertIsNone(report.retired_snapshot)
        self.assertTrue(any("could not be retired" in note for note in report.notes))
        with self.assertRaisesRegex(RetrievalError, "not published"):
            self.library.get_skill("job-debugging")
        status = self.library.status()
        self.assertEqual(status.observation.orphan_snapshots, [f"published/job-debugging/{self.good.revision}"])
        refresh = self.library.refresh()
        self.assertEqual(refresh.retired, [f"published/job-debugging/{self.good.revision}"])
        self.assertFalse((self.bundle / "published" / "job-debugging" / self.good.revision).exists())
        self.assertTrue(self.library.status().integrity_ok)

    def test_invalid_registry_blocks_mutation_and_reading(self):
        (self.bundle / "registry.json").write_text("{broken", encoding="utf-8")
        with self.assertRaisesRegex(StateError, "not valid JSON"):
            self.library.refresh()
        with self.assertRaisesRegex(StateError, "not valid JSON"):
            self.library.publish("job-debugging")
        with self.assertRaisesRegex(StateError, "not valid JSON"):
            self.library.get_skill("job-debugging")
        with self.assertRaisesRegex(StateError, "not valid JSON"):
            self.library.unpublish("job-debugging")
        status = self.library.status()
        self.assertFalse(status.integrity_ok)
        self.assertIn("not valid JSON", status.observation.registry_error)

    def test_missing_active_snapshot_is_an_integrity_failure_not_a_fallback(self):
        shutil.rmtree(self.bundle / self.good.snapshot)
        status = self.library.status()
        self.assertFalse(status.integrity_ok)
        self.assertEqual(status.observation.missing_snapshots, ["job-debugging"])
        self.assertEqual(self.library.list_published(), [])
        with self.assertRaisesRegex(RetrievalError, "missing"):
            self.library.get_skill("job-debugging")
        self.library.refresh()
        self.assertEqual(load_registry(self.bundle / "registry.json").get("job-debugging").state, PUBLISHED)

    def test_forged_snapshot_path_is_refused(self):
        registry = load_registry(self.bundle / "registry.json")
        entry = registry.get("job-debugging")
        entry.snapshot = "skills/job-debugging"
        write_registry(registry, self.bundle / "registry.json")
        with self.assertRaisesRegex(RetrievalError, "not a valid published location"):
            self.library.get_skill("job-debugging")

    def test_refresh_never_touches_unexpected_entries(self):
        (self.bundle / "published" / "notes.txt").write_text("keep me\n")
        report = self.library.refresh()
        self.assertEqual(report.retired, [])
        self.assertTrue((self.bundle / "published" / "notes.txt").exists())
        status = self.library.status()
        self.assertEqual(status.observation.unexpected_entries, ["published/notes.txt"])
        self.assertFalse(status.integrity_ok)


class InterruptedOperationTests(LibraryTestCase):
    def test_crash_between_rename_and_activation_is_safe(self):
        make_skill(self.bundle / "skills", "job-debugging")
        self.edit("job-debugging", "---\nname: job-debugging\ndescription: Diagnose failed batch jobs on the cluster scheduler. Use when a job fails or hangs.\n---\nVERSION-MARKER: 1\n")
        good = self.publish("job-debugging")
        self.edit("job-debugging", "---\nname: job-debugging\ndescription: Diagnose failed batch jobs on the cluster scheduler. Use when a job fails or hangs.\n---\nVERSION-MARKER: 2\n")
        result = helper("crash-after-rename", str(self.bundle), "job-debugging")
        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertEqual(self.library.get_skill("job-debugging").revision, good.revision)
        status = self.library.status()
        self.assertFalse(status.integrity_ok)
        self.assertEqual(len(status.observation.orphan_snapshots), 1)
        self.assertTrue(lock_is_free(load_config(self.bundle)))
        report = self.library.refresh()
        self.assertEqual(len(report.retired), 1)
        self.assertEqual(self.library.get_skill("job-debugging").revision, good.revision)

    def test_killed_lock_holder_releases_the_lock(self):
        process = start_helper("hold", str(self.bundle), "30")
        try:
            wait_for_line(process, "HELD")
            self.assertFalse(lock_is_free(load_config(self.bundle)))
            process.kill()
            process.wait(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not lock_is_free(load_config(self.bundle)):
            time.sleep(0.05)
        self.assertTrue(lock_is_free(load_config(self.bundle)))
        make_skill(self.bundle / "skills", "job-debugging")
        self.assertEqual(len(self.publish("job-debugging").revision), 64)


class CoordinationTests(LibraryTestCase):
    """S02-4: real independent processes on the local filesystem."""

    def test_conflicting_mutation_is_refused_after_bounded_wait(self):
        holder = start_helper("hold", str(self.bundle), "3")
        try:
            wait_for_line(holder, "HELD")
            started = time.monotonic()
            result = helper("try", str(self.bundle), "0.5")
            self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
            self.assertIn("TIMEOUT", result.stdout)
            self.assertLess(time.monotonic() - started, 3)
            with self.assertRaises(LockError):
                with _short_wait(self.bundle):
                    pass
        finally:
            holder.kill()
            holder.wait(timeout=10)

    def test_mutation_waits_for_a_running_operation_and_then_proceeds(self):
        make_skill(self.bundle / "skills", "job-debugging")
        self.library.refresh()
        holder = start_helper("hold", str(self.bundle), "2")
        try:
            wait_for_line(holder, "HELD")
            started = time.monotonic()
            config = load_config(self.bundle)
            with maintenance_lock(config):
                elapsed = time.monotonic() - started
            self.assertGreaterEqual(elapsed, 1.5)
            self.assertTrue(lock_is_free(config))
        finally:
            holder.kill()
            holder.wait(timeout=10)

    def test_readers_share_the_lock_and_block_retirement(self):
        first = start_helper("hold", str(self.bundle), "3", "shared")
        second = start_helper("hold", str(self.bundle), "3", "shared")
        try:
            wait_for_line(first, "HELD")
            wait_for_line(second, "HELD")
            started = time.monotonic()
            result = helper("try", str(self.bundle), "1")
            self.assertEqual(result.returncode, 3, result.stdout)
            self.assertLess(time.monotonic() - started, 2.5)
            shared = helper("try", str(self.bundle), "1", "shared")
            self.assertEqual(shared.returncode, 0, shared.stdout)
        finally:
            for process in (first, second):
                process.kill()
                process.wait(timeout=10)

    def test_publish_waits_for_a_reader_to_finish(self):
        make_skill(self.bundle / "skills", "job-debugging")
        self.publish("job-debugging")
        reader = start_helper("hold", str(self.bundle), "2", "shared")
        try:
            wait_for_line(reader, "HELD")
            started = time.monotonic()
            report = self.library.unpublish("job-debugging")
            self.assertTrue(report.changed)
            self.assertGreaterEqual(time.monotonic() - started, 1.5)
        finally:
            reader.kill()
            reader.wait(timeout=10)

    def test_separate_instances_lock_independently(self):
        other = make_bundle(self.tmp / "other")
        make_skill(other / "skills", "job-debugging")
        holder = start_helper("hold", str(self.bundle), "3")
        try:
            wait_for_line(holder, "HELD")
            self.assertFalse(lock_is_free(load_config(self.bundle)))
            self.assertTrue(lock_is_free(load_config(other)))
            other_report = Library(other).publish("job-debugging")
            self.assertEqual(len(other_report.revision), 64)
        finally:
            holder.kill()
            holder.wait(timeout=10)

    def test_reader_sees_only_complete_revisions_during_repeated_publication(self):
        make_skill(self.bundle / "skills", "job-debugging")
        base = "---\nname: job-debugging\ndescription: Diagnose failed batch jobs on the cluster scheduler. Use when a job fails or hangs.\n---\nVERSION-MARKER: {}\n"
        self.edit("job-debugging", base.format(0))
        self.publish("job-debugging")
        reader = start_helper("read-loop", str(self.bundle), "job-debugging", "40", "0.02")
        markers = {}
        try:
            for version in range(1, 6):
                self.edit("job-debugging", base.format(version))
                report = self.publish("job-debugging")
                markers[report.revision] = f"VERSION-MARKER: {version}"
                time.sleep(0.05)
        finally:
            stdout, stderr = reader.communicate(timeout=30)
        self.assertEqual(reader.returncode, 0, stdout + stderr)
        reads = [(parts[1], " ".join(parts[2:])) for parts in (line.split() for line in stdout.splitlines() if line.startswith("READ "))]
        self.assertGreater(len(reads), 5, stdout)
        for revision, marker in reads:
            self.assertIn(revision, markers, f"reader saw unknown revision {revision}")
            self.assertEqual(marker, markers[revision])
        self.assertNotIn("READ-ERROR", stdout)


class ReadCoreTests(LibraryTestCase):
    """Read-only core path used by the MCP layer."""

    def setUp(self):
        super().setUp()
        make_skill(self.bundle / "skills", "job-debugging", files={"scripts/run.sh": "echo run\n", "tests/test_x.py": "x\n", "assets/logo.png": "not really png\n", "references/big.txt": "x" * 5000})
        make_skill(self.bundle / "skills", "job-submission")
        self.report = self.publish("job-debugging")
        self.library.refresh()

    def test_list_published_returns_only_published_metadata(self):
        listed = self.library.list_published()
        self.assertEqual([s.name for s in listed], ["job-debugging"])
        self.assertEqual(listed[0].revision, self.report.revision)
        self.assertNotIn("# ", listed[0].description)
        self.assertEqual(listed[0].to_dict()["name"], "job-debugging")

    def test_get_skill_returns_snapshot_markdown_with_revision(self):
        document = self.library.get_skill("job-debugging", expected_revision=self.report.revision)
        self.assertEqual(document.revision, self.report.revision)
        self.assertEqual(document.content, (self.bundle / self.report.snapshot / "SKILL.md").read_text())
        self.assertEqual(document.metadata["name"], "job-debugging")
        self.assertIn("revision", document.to_dict())

    def test_get_skill_file_returns_named_resources_separately(self):
        checklist = self.library.get_skill_file("job-debugging", "references/checklist.md", expected_revision=self.report.revision)
        self.assertEqual(checklist.content, "# Checklist\n\n- [x] Identify the job identifier\n- [ ] Read the logs\n")
        script = self.library.get_skill_file("job-debugging", "scripts/run.sh")
        self.assertEqual(script.content, "echo run\n")
        self.assertEqual(script.revision, self.report.revision)

    def test_stale_revision_is_rejected(self):
        with self.assertRaisesRegex(RetrievalError, "stale revision"):
            self.library.get_skill("job-debugging", expected_revision="0" * 64)
        with self.assertRaisesRegex(RetrievalError, "stale revision"):
            self.library.get_skill_file("job-debugging", "references/checklist.md", expected_revision="0" * 64)

    def test_unsafe_and_denied_paths(self):
        for path in ("/etc/passwd", "../outside", "references/../../x", "references\\x", "", ".", "references/./x", "a//b", "references/.hidden", ".git/config", "tests/test_x.py", "http://x/y", "~/x", "references/nonexistent.md", "scripts", "SKILL.md", "assets/logo.png"):
            with self.subTest(path=path):
                with self.assertRaises(RetrievalError):
                    self.library.get_skill_file("job-debugging", path)
        with self.assertRaises(RetrievalError):
            self.library.get_skill_file("job-debugging", None)  # type: ignore[arg-type]
        with self.assertRaises(RetrievalError):
            self.library.get_skill_file("job-debugging", "x" * 2000)

    def test_oversized_file_is_rejected_by_the_effective_limit(self):
        make_bundle(self.bundle, config={"limits": {"max_file_bytes": 100000}})
        self.assertEqual(len(Library(self.bundle).get_skill_file("job-debugging", "references/big.txt").content), 5000)
        make_bundle(self.bundle, config={"limits": {"max_file_bytes": 1000}})
        with self.assertRaisesRegex(RetrievalError, "above the retrieval limit"):
            Library(self.bundle).get_skill_file("job-debugging", "references/big.txt")

    def test_binary_and_symlink_targets_are_refused(self):
        with self.assertRaisesRegex(RetrievalError, "unsupported file type"):
            self.library.get_skill_file("job-debugging", "assets/logo.png")
        # Published non-text content is refused on its own; a snapshot altered
        # after publication is refused as a whole (SKILLS-04-FIX F3).
        (self.bundle / "skills" / "job-debugging" / "references" / "binary.md").write_bytes(b"\xff\xfe\x00\x01")
        snapshot = self.bundle / self.publish("job-debugging").snapshot
        with self.assertRaisesRegex(RetrievalError, "not UTF-8"):
            self.library.get_skill_file("job-debugging", "references/binary.md")
        (snapshot / "references" / "link.md").symlink_to(snapshot / "references" / "checklist.md")
        with self.assertRaisesRegex(RetrievalError, "symlink"):
            self.library.get_skill_file("job-debugging", "references/link.md")

    def test_unpublished_and_unknown_skills_are_refused_by_name(self):
        self.library.unpublish("job-debugging")
        with self.assertRaisesRegex(RetrievalError, "not published"):
            self.library.get_skill("job-debugging")
        with self.assertRaisesRegex(RetrievalError, "not published"):
            self.library.get_skill_file("job-debugging", "references/checklist.md")
        with self.assertRaisesRegex(RetrievalError, "not published"):
            self.library.get_skill("job-submission")
        self.assertEqual(self.library.list_published(), [])

    def test_reads_never_mutate_state(self):
        before = _dir_digest(self.bundle / "published")
        registry_before = (self.bundle / "registry.json").read_bytes()
        self.library.list_published()
        self.library.get_skill("job-debugging")
        self.library.get_skill_file("job-debugging", "scripts/run.sh")
        self.library.status()
        self.assertEqual(_dir_digest(self.bundle / "published"), before)
        self.assertEqual((self.bundle / "registry.json").read_bytes(), registry_before)
        self.assertTrue(lock_is_free(load_config(self.bundle)))


class CliMaintenanceTests(LibraryTestCase):
    """S02-5: five maintenance commands through the real entry point."""

    def test_full_cli_lifecycle(self):
        make_skill(self.bundle / "skills", "job-debugging", files={"scripts/run.sh": f"#!/bin/bash\ntouch '{self.tmp}/SENTINEL'\n"})
        sentinel = self.tmp / "SENTINEL"
        result = run_cli("validate", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        result = run_cli("refresh", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1 tracked (1 new)", result.stdout)
        result = run_cli("publish", "--bundle", str(self.bundle), "job-debugging")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("published job-debugging at revision", result.stdout)
        revision = result.stdout.split("revision ")[1].split()[0]
        result = run_cli("status", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1 published", result.stdout)
        self.assertIn("lock        : free", result.stdout)
        self.edit("job-debugging", "---\nname: job-debugging\ndescription: Diagnose failed batch jobs on the cluster scheduler. Use when a job fails or hangs.\n---\nEdited\n")
        result = run_cli("status", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 0)
        self.assertIn("1 published with modified source", result.stdout)
        self.assertIn("modified source: job-debugging", result.stdout)
        result = run_cli("refresh", "--bundle", str(self.bundle))
        self.assertIn("modified  : job-debugging", result.stdout)
        result = run_cli("publish", "--bundle", str(self.bundle), "job-debugging")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("retired", result.stdout)
        result = run_cli("unpublish", "--bundle", str(self.bundle), "job-debugging")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("unpublished job-debugging", result.stdout)
        result = run_cli("unpublish", "--bundle", str(self.bundle), "job-debugging")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("nothing to do", result.stdout)
        self.assertFalse(sentinel.exists())

    def test_cli_exit_codes_for_failures(self):
        (self.bundle / "skills" / "broken").mkdir()
        self.assertEqual(run_cli("publish", "--bundle", str(self.bundle), "broken").returncode, 1)
        self.assertEqual(run_cli("publish", "--bundle", str(self.bundle), "ghost").returncode, 1)
        (self.bundle / "registry.json").write_text("{bad", encoding="utf-8")
        result = run_cli("status", "--bundle", str(self.bundle), "--json")
        self.assertEqual(result.returncode, 1)
        data = json.loads(result.stdout)
        self.assertFalse(data["integrity_ok"])
        self.assertIn("not valid JSON", data["registry_error"])
        self.assertEqual(run_cli("refresh", "--bundle", str(self.bundle)).returncode, 1)
        self.assertEqual(run_cli("status", "--bundle", str(self.tmp / "missing")).returncode, 2)

    def test_status_json_structure(self):
        make_skill(self.bundle / "skills", "job-debugging")
        self.publish("job-debugging")
        result = run_cli("status", "--bundle", str(self.bundle), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["counts"]["published"], 1)
        self.assertTrue(data["lock_free"])
        self.assertTrue(data["integrity_ok"])
        self.assertEqual(data["registry"]["skills"]["job-debugging"]["state"], "published")


def _short_wait(bundle):
    return maintenance_lock(dataclasses.replace(load_config(bundle), lock_wait_seconds=0.2))


if __name__ == "__main__":
    unittest.main()
