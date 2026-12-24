"""SKILLS-01 acceptance tests: library core and validation.

Covers S01-2 (standalone discovery and configuration), S01-3 (format
validation) and S01-4 (CLI) locally; S01-1 and S01-5 add the fresh-
environment and PRACE evidence (see run_tests.sh, prace-job.sh and
evidence/). Run with the implementation virtualenv:

    implementation/.venv/bin/python -m unittest discover -s testing/skills01 -t . -v
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

TESTING_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TESTING_DIR))

from skills_common.fixtures import PYTHON, make_bundle, make_skill, populate, run_cli  # noqa: E402

from haai_skills import cli  # noqa: E402
from haai_skills.config import LOCK_FILENAME, load_config  # noqa: E402
from haai_skills.errors import ConfigError, InvalidRequestError, LibraryError, ValidationError  # noqa: E402
from haai_skills.frontmatter import parse_skill_markdown  # noqa: E402
from haai_skills.library import Library  # noqa: E402
from haai_skills.validation import validate_package  # noqa: E402


class BundleTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="skills01-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bundle = make_bundle(self.tmp / "library")


class ConfigTests(BundleTestCase):
    """Per-instance configuration, defaults and safe path resolution."""

    def test_defaults_without_config_file(self):
        config = load_config(self.bundle)
        self.assertEqual(config.name, "library")
        self.assertEqual(config.source_dir, self.bundle / "skills")
        self.assertEqual(config.published_dir, self.bundle / "published")
        self.assertEqual(config.registry_path, self.bundle / "registry.json")
        self.assertEqual(config.catalogue_path, self.bundle / "CATALOG.md")
        self.assertEqual(config.lock_path, self.bundle / LOCK_FILENAME)
        self.assertIsNone(config.config_path)
        self.assertEqual((config.server_host, config.server_port, config.server_endpoint), ("127.0.0.1", 8011, "/mcp"))
        self.assertEqual(config.endpoint, "http://127.0.0.1:8011/mcp")

    def test_custom_configuration_and_relative_path_resolution(self):
        make_bundle(
            self.bundle,
            config={
                "name": "site-a",
                "library": {"source": "./packages", "published": "state/published", "registry": "state/reg.json", "catalogue": "state/CATALOG.md"},
                "server": {"host": "127.0.0.1", "port": 8123, "endpoint": "/skills"},
                "limits": {"max_file_bytes": 4096, "max_search_results": 3, "lock_wait_seconds": 2.5},
            },
        )
        config = load_config(self.bundle)
        self.assertEqual(config.name, "site-a")
        self.assertEqual(config.source_dir, self.bundle / "packages")
        self.assertEqual(config.published_dir, self.bundle / "state" / "published")
        self.assertEqual(config.registry_path, self.bundle / "state" / "reg.json")
        self.assertEqual(config.catalogue_path, self.bundle / "state" / "CATALOG.md")
        self.assertEqual(config.server_port, 8123)
        self.assertEqual(config.server_endpoint, "/skills")
        self.assertEqual(config.max_file_bytes, 4096)
        self.assertEqual(config.max_search_results, 3)
        self.assertEqual(config.lock_wait_seconds, 2.5)
        self.assertEqual(config.config_path, self.bundle / "config.yaml")

    def test_two_bundles_have_independent_configuration(self):
        other = make_bundle(self.tmp / "other", config={"name": "other-site", "server": {"port": 8200}})
        first = load_config(self.bundle)
        second = load_config(other)
        self.assertNotEqual(first.bundle_dir, second.bundle_dir)
        self.assertNotEqual(first.source_dir, second.source_dir)
        self.assertNotEqual(first.lock_path, second.lock_path)
        self.assertNotEqual(first.registry_path, second.registry_path)
        self.assertEqual((first.name, second.name), ("library", "other-site"))
        self.assertEqual((first.server_port, second.server_port), (8011, 8200))

    def _assert_config_error(self, text: str, fragment: str):
        (self.bundle / "config.yaml").write_text(text, encoding="utf-8")
        with self.assertRaisesRegex(ConfigError, fragment):
            load_config(self.bundle)

    def test_unknown_keys_are_rejected(self):
        self._assert_config_error("unknown: 1\n", "unknown top-level key")
        self._assert_config_error("library:\n  extra: x\n", "unknown 'library' key")
        self._assert_config_error("server:\n  extra: x\n", "unknown 'server' key")
        self._assert_config_error("limits:\n  extra: 1\n", "unknown 'limits' key")

    def test_wrong_types_and_ranges_are_rejected(self):
        self._assert_config_error("name: 12\n", "'name'")
        self._assert_config_error("server:\n  port: 70000\n", "between 1 and 65535")
        self._assert_config_error("server:\n  port: true\n", "'server.port'")
        self._assert_config_error("server:\n  endpoint: mcp\n", "absolute path")
        self._assert_config_error("server:\n  host: ''\n", "'server.host'")
        self._assert_config_error("limits:\n  max_file_bytes: 0\n", "limits.max_file_bytes")
        self._assert_config_error("limits:\n  lock_wait_seconds: -1\n", "limits.lock_wait_seconds")
        self._assert_config_error("limits: list\n", "must be a mapping")
        self._assert_config_error("- a\n- b\n", "must contain a YAML mapping")
        self._assert_config_error("a: [unclosed\n", "invalid YAML")

    def test_missing_or_non_directory_bundle_is_rejected(self):
        with self.assertRaisesRegex(ConfigError, "bundle directory not found"):
            load_config(self.tmp / "missing")
        (self.tmp / "file").write_text("x")
        with self.assertRaisesRegex(ConfigError, "not a directory"):
            load_config(self.tmp / "file")

    def test_paths_outside_the_bundle_are_rejected(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (self.bundle / "config.yaml").write_text(f"library:\n  source: {outside}\n", encoding="utf-8")
        with self.assertRaisesRegex(ConfigError, "outside the bundle"):
            load_config(self.bundle)
        (self.bundle / "config.yaml").write_text("library:\n  registry: ../escape.json\n", encoding="utf-8")
        with self.assertRaisesRegex(ConfigError, "outside the bundle"):
            load_config(self.bundle)

    def test_symlink_escape_is_rejected(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        os.symlink(outside, self.bundle / "link")
        (self.bundle / "config.yaml").write_text("library:\n  published: ./link\n", encoding="utf-8")
        with self.assertRaisesRegex(ConfigError, "outside the bundle"):
            load_config(self.bundle)

    def test_overlapping_layouts_are_rejected(self):
        cases = {
            "library:\n  published: ./skills\n": "must not overlap",
            "library:\n  published: ./skills/pub\n": "must not overlap",
            "library:\n  source: ./published/skills\n": "must not overlap",
            "library:\n  registry: ./skills/registry.json\n": "must not overlap",
            "library:\n  catalogue: ./published/CATALOG.md\n": "must not overlap",
            "library:\n  registry: ./CATALOG.md\n": "same file",
            "library:\n  source: .\n": "cannot be the bundle root",
            "library:\n  registry: ./config.yaml\n": "cannot be the configuration file",
        }
        for text, fragment in cases.items():
            with self.subTest(text=text):
                (self.bundle / "config.yaml").write_text(text, encoding="utf-8")
                with self.assertRaisesRegex(ConfigError, fragment):
                    load_config(self.bundle)
        (self.bundle / "config.yaml").unlink()

    def test_config_is_resolved_independently_of_cwd(self):
        (self.bundle / "config.yaml").write_text("library:\n  source: ./packages\n", encoding="utf-8")
        previous = os.getcwd()
        try:
            os.chdir(self.tmp)
            config = load_config(self.bundle)
        finally:
            os.chdir(previous)
        self.assertEqual(config.source_dir, self.bundle / "packages")


class DiscoveryTests(BundleTestCase):
    """S01-2: standalone discovery without RAG or cluster coupling."""

    def test_empty_skills_directory_is_valid(self):
        report = Library(self.bundle).scan()
        self.assertEqual(report.packages, [])
        self.assertEqual((report.valid_count, report.invalid_count), (0, 0))

    def test_populated_library_is_discovered_in_deterministic_order(self):
        populate(self.bundle, ("module-management", "job-debugging", "job-submission"))
        names = [package.name for package in Library(self.bundle).scan().packages]
        self.assertEqual(names, ["job-debugging", "job-submission", "module-management"])
        again = [package.name for package in Library(self.bundle).scan().packages]
        self.assertEqual(names, again)

    def test_manual_add_and_remove_are_reflected(self):
        library = Library(self.bundle)
        self.assertEqual(library.scan().packages, [])
        make_skill(self.bundle / "skills", "job-debugging")
        self.assertEqual([p.name for p in library.scan().packages], ["job-debugging"])
        shutil.rmtree(self.bundle / "skills" / "job-debugging")
        self.assertEqual(library.scan().packages, [])

    def test_two_libraries_do_not_share_packages(self):
        other = make_bundle(self.tmp / "other")
        make_skill(self.bundle / "skills", "job-debugging")
        make_skill(other / "skills", "module-management")
        first = [p.name for p in Library(self.bundle).scan().packages]
        second = [p.name for p in Library(other).scan().packages]
        self.assertEqual(first, ["job-debugging"])
        self.assertEqual(second, ["module-management"])

    def test_missing_skills_directory_is_an_explicit_error(self):
        shutil.rmtree(self.bundle / "skills")
        with self.assertRaisesRegex(LibraryError, "skills directory not found"):
            Library(self.bundle).scan()

    def test_discovery_never_imports_rag_or_vector_store_modules(self):
        code = (
            "import sys; import haai_skills.library, haai_skills.cli, haai_skills.validation; "
            "print([m for m in sys.modules if m.split('.')[0] in "
            "('haai_rag', 'chromadb', 'langchain', 'langchain_community', 'langchain_text_splitters')])"
        )
        result = subprocess.run([PYTHON, "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "[]")

    def test_package_metadata_is_parsed_from_frontmatter(self):
        make_skill(self.bundle / "skills", "job-debugging", extra="category: Scheduler\nmetadata:\n  author: test\n  version: \"1\"\n")
        report = Library(self.bundle).scan()
        package = report.by_name("job-debugging")
        self.assertTrue(package.valid, package.errors)
        self.assertEqual(package.metadata.name, "job-debugging")
        self.assertIn("failed, pending or timeout", package.metadata.description)
        self.assertEqual(package.metadata.category, "Scheduler")
        self.assertEqual(package.metadata.metadata, {"author": "test", "version": "1"})
        self.assertEqual(package.file_count, 2)
        self.assertGreater(package.total_bytes, 0)
        self.assertEqual(len(package.checksum), 64)


class FrontmatterTests(unittest.TestCase):
    """Safe YAML frontmatter parsing."""

    def test_minimal_and_full_frontmatter(self):
        parsed = parse_skill_markdown("---\nname: a\ndescription: b\n---\nBody\n")
        self.assertEqual(parsed.metadata_raw, {"name": "a", "description": "b"})
        self.assertEqual(parsed.body, "Body")
        full = (
            "---\nname: pdf\ndescription: Extract text.\nlicense: Apache-2.0\n"
            "compatibility: Requires git\nallowed-tools: Bash\nmetadata:\n  author: x\n---\n# T\n"
        )
        parsed = parse_skill_markdown(full)
        self.assertEqual(parsed.metadata_raw["metadata"], {"author": "x"})
        self.assertEqual(parsed.metadata_raw["allowed-tools"], "Bash")

    def test_bom_is_tolerated(self):
        parsed = parse_skill_markdown("\ufeff---\nname: a\ndescription: b\n---\n")
        self.assertEqual(parsed.metadata_raw["name"], "a")

    def test_missing_or_unclosed_frontmatter(self):
        with self.assertRaisesRegex(ValidationError, "must start with a YAML frontmatter"):
            parse_skill_markdown("# Title\n")
        with self.assertRaisesRegex(ValidationError, "not closed"):
            parse_skill_markdown("---\nname: a\n")

    def test_invalid_yaml_is_reported(self):
        with self.assertRaisesRegex(ValidationError, "invalid YAML"):
            parse_skill_markdown("---\nname: [unclosed\n---\n")

    def test_non_mapping_frontmatter_is_rejected(self):
        with self.assertRaisesRegex(ValidationError, "must be a YAML mapping"):
            parse_skill_markdown("---\n- a\n- b\n---\n")

    def test_duplicate_keys_are_rejected(self):
        with self.assertRaisesRegex(ValidationError, "duplicate key"):
            parse_skill_markdown("---\nname: a\nname: b\ndescription: d\n---\n")

    def test_unsafe_tags_are_not_constructed(self):
        with self.assertRaises(ValidationError):
            parse_skill_markdown("---\nname: !!python/object/apply:os.system ['echo x']\ndescription: d\n---\n")


class PackageHelpers:
    def validate(self, name="job-debugging"):
        return validate_package(self.bundle / "skills" / name, load_config(self.bundle))

    def codes(self, report, severity="error"):
        return [d.code for d in (report.errors if severity == "error" else report.warnings)]


class PackageValidationTests(PackageHelpers, BundleTestCase):
    """S01-3: deterministic package validation."""

    def test_valid_package_with_optional_resources(self):
        make_skill(
            self.bundle / "skills",
            "job-debugging",
            files={"scripts/inspect.sh": "#!/bin/bash\necho inspect\n", "assets/template.txt": "template\n", "tests/test_x.py": "def test_x(): pass\n"},
        )
        report = self.validate()
        self.assertTrue(report.valid, report.errors)
        self.assertEqual(report.warnings, [])
        self.assertEqual(report.file_count, 5)

    def test_missing_skill_md(self):
        (self.bundle / "skills" / "no-skill-md").mkdir()
        report = self.validate("no-skill-md")
        self.assertEqual(self.codes(report), ["E_MISSING_SKILL_MD"])
        self.assertFalse(report.valid)

    def test_malformed_yaml(self):
        make_skill(self.bundle / "skills", "broken-yaml", raw_frontmatter="name: [unclosed\ndescription: x\n")
        self.assertIn("E_FRONTMATTER", self.codes(self.validate("broken-yaml")))

    def test_missing_name_or_description(self):
        make_skill(self.bundle / "skills", "no-name", raw_frontmatter="description: A sufficiently long description\n")
        self.assertIn("E_NAME_MISSING", self.codes(self.validate("no-name")))
        make_skill(self.bundle / "skills", "no-desc", raw_frontmatter="name: no-desc\n")
        self.assertIn("E_DESCRIPTION_MISSING", self.codes(self.validate("no-desc")))
        make_skill(self.bundle / "skills", "blank-desc", raw_frontmatter="name: blank-desc\ndescription: '  '\n")
        self.assertIn("E_DESCRIPTION_INVALID", self.codes(self.validate("blank-desc")))

    def test_invalid_names(self):
        for bad in ("Upper", "-lead", "trail-", "double--hyphen", "under_score", "a" * 65):
            with self.subTest(name=bad):
                make_skill(self.bundle / "skills", "bad-name", raw_frontmatter=f"name: {bad}\ndescription: A long enough description\n")
                self.assertIn("E_NAME_INVALID", self.codes(self.validate("bad-name")))

    def test_name_directory_mismatch(self):
        make_skill(self.bundle / "skills", "real-name", raw_frontmatter="name: other-name\ndescription: A long enough description\n")
        report = self.validate("real-name")
        self.assertIn("E_NAME_MISMATCH", self.codes(report))
        self.assertFalse(report.valid)

    def test_invalid_directory_name(self):
        (self.bundle / "skills" / "Bad_Name").mkdir()
        (self.bundle / "skills" / "Bad_Name" / "SKILL.md").write_text("---\nname: bad_name\ndescription: x\n---\nbody")
        self.assertIn("E_INVALID_DIRECTORY_NAME", self.codes(self.validate("Bad_Name")))

    def test_description_bounds(self):
        make_skill(self.bundle / "skills", "long-desc", description="x" * 1025)
        self.assertIn("E_DESCRIPTION_TOO_LONG", self.codes(self.validate("long-desc")))
        make_skill(self.bundle / "skills", "short-desc", description="short")
        self.assertIn("W_DESCRIPTION_SHORT", self.codes(self.validate("short-desc"), "warning"))
        self.assertTrue(self.validate("short-desc").valid)

    def test_empty_body_is_invalid(self):
        make_skill(self.bundle / "skills", "no-body", body="   \n")
        self.assertIn("E_EMPTY_BODY", self.codes(self.validate("no-body")))

    def test_optional_field_types_and_lengths(self):
        make_skill(self.bundle / "skills", "bad-compat", extra="compatibility: 12\n")
        self.assertIn("E_FIELD_INVALID", self.codes(self.validate("bad-compat")))
        make_skill(self.bundle / "skills", "long-compat", extra=f"compatibility: {'x' * 501}\n")
        self.assertIn("E_FIELD_TOO_LONG", self.codes(self.validate("long-compat")))
        make_skill(self.bundle / "skills", "bad-meta", extra="metadata:\n  author: 12\n")
        self.assertIn("E_FIELD_INVALID", self.codes(self.validate("bad-meta")))
        make_skill(self.bundle / "skills", "bad-meta-map", extra="metadata: list\n")
        self.assertIn("E_FIELD_INVALID", self.codes(self.validate("bad-meta-map")))

    def test_unknown_frontmatter_key_is_a_warning(self):
        make_skill(self.bundle / "skills", "unknown-key", extra="future-field: yes\n")
        report = self.validate("unknown-key")
        self.assertTrue(report.valid)
        self.assertIn("W_UNKNOWN_FIELD", self.codes(report, "warning"))

    def test_metadata_category_fallback(self):
        make_skill(self.bundle / "skills", "meta-cat", extra="metadata:\n  category: Storage\n  scope: login nodes\n")
        self.assertEqual(self.validate("meta-cat").metadata.category, "Storage")
        self.assertEqual(self.validate("meta-cat").metadata.scope, "login nodes")

    def test_symlinks_are_rejected_anywhere(self):
        make_skill(self.bundle / "skills", "link-file")
        os.symlink("checklist.md", self.bundle / "skills" / "link-file" / "references" / "shortcut.md")
        self.assertIn("E_SYMLINK", self.codes(self.validate("link-file")))
        make_skill(self.bundle / "skills", "link-dir")
        (self.tmp / "outside").mkdir()
        os.symlink(self.tmp / "outside", self.bundle / "skills" / "link-dir" / "assets")
        self.assertIn("E_SYMLINK", self.codes(self.validate("link-dir")))
        os.symlink(self.bundle / "skills" / "link-dir", self.bundle / "skills" / "link-package")
        self.assertEqual(self.codes(self.validate("link-package")), ["E_SYMLINK_PACKAGE"])

    def test_special_hidden_and_malformed_entries(self):
        make_skill(self.bundle / "skills", "odd-entries")
        package = self.bundle / "skills" / "odd-entries"
        os.mkfifo(package / "references" / "pipe")
        (package / ".hidden").write_text("x")
        (package / ".hidden-dir").mkdir()
        report = self.validate("odd-entries")
        codes = self.codes(report)
        self.assertIn("E_SPECIAL_FILE", codes)
        self.assertIn("E_HIDDEN_ENTRY", codes)

    def test_resource_limits(self):
        limits = {"max_file_bytes": 64, "max_package_files": 2, "max_package_bytes": 400}
        make_bundle(self.bundle, config={"limits": limits})
        make_skill(self.bundle / "skills", "many", files={"notes/a.txt": "x" * 100, "notes/b.txt": "y" * 100})
        config = load_config(self.bundle)
        many = validate_package(self.bundle / "skills" / "many", config)
        self.assertIn("E_FILE_TOO_LARGE", [d.code for d in many.errors])
        self.assertIn("E_PACKAGE_TOO_LARGE", [d.code for d in many.errors])
        self.assertIn("E_TOO_MANY_FILES", [d.code for d in many.errors])
        self.assertFalse(many.valid)
        wider = dict(limits, max_file_bytes=10000, max_package_bytes=100000, max_package_files=10)
        make_bundle(self.bundle, config={"limits": wider})
        self.assertTrue(validate_package(self.bundle / "skills" / "many", load_config(self.bundle)).valid)

    def test_undeclared_directories_are_allowed(self):
        make_skill(self.bundle / "skills", "extra-dir", files={"notes/todo.txt": "todo\n"})
        self.assertTrue(self.validate("extra-dir").valid)

    def test_checksum_is_deterministic_and_content_sensitive(self):
        make_skill(self.bundle / "skills", "stable", files={"scripts/run.sh": "echo one\n"})
        first = self.validate("stable").checksum
        (self.bundle / "skills" / "stable" / "scripts" / "run.sh").write_text("echo two\n")
        second = self.validate("stable").checksum
        self.assertNotEqual(first, second)
        (self.bundle / "skills" / "stable" / "scripts" / "run.sh").write_text("echo one\n")
        os.utime(self.bundle / "skills" / "stable" / "scripts" / "run.sh", (1, 1))
        self.assertEqual(self.validate("stable").checksum, first)
        other = Path(tempfile.mkdtemp(prefix="skills01-copy-"))
        self.addCleanup(shutil.rmtree, other, ignore_errors=True)
        shutil.copytree(self.bundle / "skills" / "stable", other / "stable")
        self.assertEqual(validate_package(other / "stable", load_config(self.bundle)).checksum, first)

    def test_validation_never_executes_scripts(self):
        sentinel = self.tmp / "SENTINEL"
        make_skill(self.bundle / "skills", "with-script", files={"scripts/run.sh": f"#!/bin/bash\ntouch '{sentinel}'\n"})
        script = self.bundle / "skills" / "with-script" / "scripts" / "run.sh"
        script.chmod(0o755)
        self.assertTrue(self.validate("with-script").valid)
        Library(self.bundle).validate()
        self.assertFalse(sentinel.exists())


class ReferenceTests(PackageHelpers, BundleTestCase):
    """Explicit relative references in Markdown."""

    def test_missing_reference_is_reported(self):
        make_skill(self.bundle / "skills", "missing-ref", body="See [guide](references/missing.md).\n")
        self.assertIn("E_REFERENCE_MISSING", self.codes(self.validate("missing-ref")))

    def test_unsafe_references_are_reported(self):
        body = "See [a](/etc/passwd), [b](../outside.md), [c](references/../../escape.md) and [d](references\\x.md).\n"
        make_skill(self.bundle / "skills", "unsafe-ref", body=body)
        self.assertGreaterEqual(self.codes(self.validate("unsafe-ref")).count("E_REFERENCE_UNSAFE"), 3)

    def test_external_anchors_and_directories_are_accepted(self):
        body = (
            "See [site](https://example.com/docs), [mail](mailto:a@b.c), [anchor](#section), "
            "[dir](references/), [ref][guide] and [sp](<references/checklist.md>).\n\n[guide]: references/checklist.md\n"
        )
        make_skill(self.bundle / "skills", "good-links", body=body)
        report = self.validate("good-links")
        self.assertTrue(report.valid, report.errors)

    def test_references_in_supporting_markdown_are_checked(self):
        make_skill(self.bundle / "skills", "nested-ref", files={"references/deep.md": "[lost](missing.md)\n"})
        self.assertIn("E_REFERENCE_MISSING", self.codes(self.validate("nested-ref")))

    def test_code_span_paths_into_package_directories_are_checked(self):
        make_skill(self.bundle / "skills", "code-span", body="Run `scripts/run.sh` then `scripts/absent.sh`; ignore `config.yaml`.\n", files={"scripts/run.sh": "echo\n"})
        report = self.validate("code-span")
        self.assertEqual(self.codes(report), ["E_REFERENCE_MISSING"])

    def test_references_to_maintainer_tests_warn(self):
        make_skill(self.bundle / "skills", "tests-ref", body="See [tests](tests/test_x.py).\n", files={"tests/test_x.py": "x\n"})
        report = self.validate("tests-ref")
        self.assertTrue(report.valid)
        self.assertIn("W_REFERENCE_TESTS", self.codes(report, "warning"))

    def test_maintainer_test_files_are_not_reference_checked(self):
        make_skill(self.bundle / "skills", "tests-md", files={"tests/notes.md": "[lost](missing.md)\n"})
        self.assertTrue(self.validate("tests-md").valid)


class NonDirectoryEntriesTests(BundleTestCase):
    def test_files_in_skills_directory_are_surfaced_as_invalid(self):
        (self.bundle / "skills" / "README.md").write_text("notes\n")
        os.symlink(self.tmp, self.bundle / "skills" / "linked")
        report = Library(self.bundle).scan()
        self.assertEqual([p.name for p in report.packages], ["README.md", "linked"])
        self.assertEqual([d.code for p in report.packages for d in p.errors], ["E_NOT_DIRECTORY", "E_SYMLINK_PACKAGE"])
        self.assertEqual(report.invalid_count, 2)


class CliTests(BundleTestCase):
    """S01-4: the real command-line entry point."""

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_validate_all_valid(self):
        populate(self.bundle)
        code, out, err = self.run_main("validate", "--bundle", str(self.bundle))
        self.assertEqual(code, 0, err)
        self.assertIn("validated 3 package(s)", out)
        self.assertIn("3 valid, 0 invalid", out)
        self.assertEqual(out.count("OK   job-debugging"), 1)
        self.assertIn("Diagnose failed, pending or timeout", out)

    def test_validate_all_with_invalid_package(self):
        make_skill(self.bundle / "skills", "good-skill")
        (self.bundle / "skills" / "bad-skill").mkdir()
        code, out, err = self.run_main("validate", "--bundle", str(self.bundle))
        self.assertEqual(code, 1)
        self.assertIn("1 valid, 1 invalid", out)
        self.assertIn("FAIL bad-skill", out)
        self.assertIn("E_MISSING_SKILL_MD", out)

    def test_validate_one_package(self):
        populate(self.bundle, ("good-skill",))
        (self.bundle / "skills" / "bad-skill").mkdir()
        code, out, _ = self.run_main("validate", "--bundle", str(self.bundle), "good-skill")
        self.assertEqual(code, 0)
        self.assertIn("validated package good-skill", out)
        self.assertNotIn("bad-skill", out)
        code, out, _ = self.run_main("validate", "--bundle", str(self.bundle), "bad-skill")
        self.assertEqual(code, 1)
        self.assertIn("INVALID", out)

    def test_validate_unknown_package_is_a_usage_error(self):
        code, _, err = self.run_main("validate", "--bundle", str(self.bundle), "nope")
        self.assertEqual(code, 2)
        self.assertIn("not found", err)

    def test_validate_json_output(self):
        make_skill(self.bundle / "skills", "json-skill")
        code, out, _ = self.run_main("validate", "--bundle", str(self.bundle), "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual((data["total"], data["valid"], data["invalid"]), (1, 1, 0))
        self.assertEqual(data["packages"][0]["name"], "json-skill")
        self.assertEqual(len(data["packages"][0]["checksum"]), 64)

    def test_invalid_configuration_exit_code(self):
        (self.bundle / "config.yaml").write_text("server:\n  port: 0\n", encoding="utf-8")
        code, _, err = self.run_main("validate", "--bundle", str(self.bundle))
        self.assertEqual(code, 2)
        self.assertIn("error:", err)
        code, _, err = self.run_main("validate", "--bundle", str(self.tmp / "missing"))
        self.assertEqual(code, 2)

    def test_missing_skills_directory_is_reported(self):
        shutil.rmtree(self.bundle / "skills")
        code, _, err = self.run_main("validate", "--bundle", str(self.bundle))
        self.assertEqual(code, 1)
        self.assertIn("skills directory not found", err)

    def test_subprocess_entry_point_matches_in_process_results(self):
        make_skill(self.bundle / "skills", "proc-skill")
        (self.bundle / "skills" / "broken").mkdir()
        result = run_cli("validate", "--bundle", str(self.bundle))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("1 valid, 1 invalid", result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(run_cli("validate", "--bundle", str(self.bundle), "proc-skill").returncode, 0)
        self.assertEqual(run_cli("validate", "--bundle", str(self.bundle), "ghost").returncode, 2)
        self.assertEqual(run_cli("--version").returncode, 0)
        self.assertIn("haai-skills", run_cli("--version").stdout)

    def test_console_script_is_installed_alongside_rag(self):
        scripts = Path(PYTHON).parent
        skills_script = scripts / "haai-skills"
        rag_script = scripts / "haai-rag"
        self.assertTrue(skills_script.exists(), "haai-skills console script missing from the environment")
        self.assertTrue(rag_script.exists(), "haai-rag console script must be preserved")
        result = subprocess.run([str(skills_script), "--version"], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("haai-skills", result.stdout)
        result = subprocess.run([str(rag_script), "--version"], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("haai-rag", result.stdout)


if __name__ == "__main__":
    unittest.main()
