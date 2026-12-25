"""Administrator CLI for HAAI Skills Library instances.

Commands (SKILLS-DESIGN.md §7.1): ``validate`` runs deterministic checks on
one or all editable packages; ``refresh`` reconciles the registry and the
catalogue with the filesystem; ``publish`` validates, stages and activates
one skill's snapshot; ``unpublish`` withdraws one skill; ``status`` reports
library health, publication state, integrity and a bounded service
observation read-only; ``serve`` runs the read-only MCP server in the
foreground (SKILLS-03). Administrators
add, edit and remove packages directly in the ``skills/`` directory; an
existing empty directory is a valid library and needs no initialisation
command. None of the commands executes package content.

Exit codes: 0 success; 1 operational failure (invalid packages, failed or
conflicting maintenance, integrity failures, filesystem errors); 2 invalid
configuration, usage or input errors.
"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .errors import ConfigError, HaaiSkillsError, InvalidRequestError


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="haai-skills",
        description=(
            "HAAI Skills Library administration. A library is a directory holding "
            "editable skill packages (default 'skills/'), an optional 'config.yaml' "
            "and generated state ('published/', 'registry.json', 'CATALOG.md')."
        ),
    )
    parser.add_argument("--version", action="version", version=f"haai-skills {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_bundle(subparser: argparse.ArgumentParser, help_text: str) -> None:
        subparser.add_argument("--bundle", required=True, metavar="DIR", help=help_text)

    validate_parser = subparsers.add_parser(
        "validate", help="run deterministic validation checks on one or all packages (read-only)"
    )
    add_bundle(validate_parser, "library bundle directory to validate")
    validate_parser.add_argument(
        "name",
        nargs="?",
        default=None,
        metavar="NAME",
        help="validate only this package (default: all packages)",
    )
    validate_parser.add_argument(
        "--json",
        action="store_true",
        help="print the structured validation report as JSON",
    )

    refresh_parser = subparsers.add_parser(
        "refresh",
        help="rescan the library, reconcile the registry and regenerate the catalogue (never publishes)",
    )
    add_bundle(refresh_parser, "library bundle directory to refresh")

    publish_parser = subparsers.add_parser(
        "publish", help="validate and publish one skill package as a new immutable snapshot"
    )
    add_bundle(publish_parser, "library bundle directory holding the skill")
    publish_parser.add_argument("name", metavar="NAME", help="skill package (directory name) to publish")

    unpublish_parser = subparsers.add_parser(
        "unpublish", help="withdraw one published skill (source files are retained)"
    )
    add_bundle(unpublish_parser, "library bundle directory holding the skill")
    unpublish_parser.add_argument("name", metavar="NAME", help="skill package (directory name) to unpublish")

    serve_parser = subparsers.add_parser(
        "serve", help="run the read-only MCP server (Streamable HTTP) in the foreground; stop with Ctrl-C"
    )
    add_bundle(serve_parser, "library bundle directory to serve")
    serve_parser.add_argument(
        "--host",
        default=None,
        metavar="HOST",
        help="override server.host for this invocation (default: the bundle's configured host, loopback if unset)",
    )
    serve_parser.add_argument(
        "--port",
        type=int,
        default=None,
        metavar="PORT",
        help="override server.port for this invocation (default: the bundle's configured port, 8011 if unset)",
    )

    status_parser = subparsers.add_parser(
        "status", help="report library health, publication state and integrity (read-only)"
    )
    add_bundle(status_parser, "library bundle directory to inspect")
    status_parser.add_argument(
        "--json",
        action="store_true",
        help="print the structured status report as JSON",
    )
    return parser


def _print_diagnostic(prefix: str, diagnostic) -> None:
    location = f" [{diagnostic.path}]" if diagnostic.path else ""
    print(f"{prefix} {diagnostic.code:<22} {diagnostic.message}{location}")


def _print_package(package) -> None:
    status = "OK  " if package.valid else "FAIL"
    description = package.metadata.description if package.metadata else "(no valid description)"
    summary = description if len(description) <= 100 else description[:97] + "..."
    print(f"  {status} {package.name}  - {summary}")
    for diagnostic in package.errors:
        _print_diagnostic("    error  ", diagnostic)
    for diagnostic in package.warnings:
        _print_diagnostic("    warning", diagnostic)


def _handle_validate(args) -> int:
    from .library import Library
    from .validation import LibraryReport, PackageReport

    library = Library(args.bundle)
    result = library.validate(args.name)
    if isinstance(result, LibraryReport):
        valid = result.invalid_count == 0
    else:
        valid = result.valid
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0 if valid else 1
    if isinstance(result, LibraryReport):
        print(
            f"validated {len(result.packages)} package(s) in {library.config.source_dir} "
            f"(library {library.config.name}): {result.valid_count} valid, {result.invalid_count} invalid"
        )
        for package in result.packages:
            _print_package(package)
    else:
        print(
            f"validated package {result.name} in {library.config.source_dir} "
            f"(library {library.config.name}): {'valid' if result.valid else 'INVALID'}"
        )
        _print_package(result)
    return 0 if valid else 1


def _handle_refresh(args) -> int:
    from .library import Library

    report = Library(args.bundle).refresh()
    print(f"refreshed library {report.registry_path.parent} (registry and catalogue regenerated)")
    print(f"  registry  : {report.registry_path}")
    print(f"  catalogue : {report.catalogue_path}")
    print(f"  packages  : {len(report.added) + len(report.updated)} tracked ({len(report.added)} new)")
    if report.invalid:
        print(f"  invalid   : {', '.join(report.invalid)} (not publishable until fixed)")
    if report.dirty:
        print(f"  modified  : {', '.join(report.dirty)} (published; source changed since publication)")
    if report.missing_source:
        print(f"  missing   : {', '.join(report.missing_source)} (published; source directory missing)")
    if report.removed:
        print(f"  removed   : {', '.join(report.removed)} (unpublished entries without source)")
    if report.retired:
        print(f"  retired   : {', '.join(report.retired)} (unreferenced snapshot/staging leftovers)")
    if report.inconsistent:
        print(f"  integrity : active snapshot missing or corrupt for {', '.join(report.inconsistent)} (not served; republish or unpublish)")
    if report.unexpected:
        print(f"  unexpected: {', '.join(report.unexpected)} (left untouched; inspect manually)")
    for note in report.retirement_errors:
        print(f"  warning   : could not retire {note}")
    if report.catalogue_error:
        print(
            f"  warning   : registry updated but the catalogue could not be regenerated "
            f"({report.catalogue_error}); run 'haai-skills refresh' again",
            file=sys.stderr,
        )
        return 1
    print("  lock      : acquired and released normally")
    return 0


def _handle_publish(args) -> int:
    from .library import Library

    report = Library(args.bundle).publish(args.name)
    if report.already_current:
        print(f"{report.name} is already published at revision {report.revision} (content unchanged)")
    else:
        print(f"published {report.name} at revision {report.revision}")
        print(f"  snapshot  : {report.snapshot}")
        if report.previous_revision:
            print(f"  previous  : {report.previous_revision} ({'retired' if report.retired_previous else 'retirement pending'})")
    for note in report.notes:
        print(f"  note      : {note}")
    if report.catalogue_error:
        print(
            f"  warning   : the snapshot is active but the catalogue could not be regenerated "
            f"({report.catalogue_error}); run 'haai-skills refresh' to repair it",
            file=sys.stderr,
        )
        return 1
    print("  lock      : acquired and released normally")
    return 0


def _handle_unpublish(args) -> int:
    from .library import Library

    report = Library(args.bundle).unpublish(args.name)
    if not report.changed:
        for note in report.notes:
            print(note)
        return 0
    print(f"unpublished {report.name}; access removed and source retained")
    if report.retired_snapshot:
        print(f"  retired   : {report.retired_snapshot}")
    for note in report.notes:
        print(f"  note      : {note}")
    if report.catalogue_error:
        print(
            f"  warning   : the skill is withdrawn but the catalogue could not be regenerated "
            f"({report.catalogue_error}); run 'haai-skills refresh' to repair it",
            file=sys.stderr,
        )
        return 1
    print("  lock      : acquired and released normally")
    return 0


def _handle_status(args) -> int:
    from .library import Library

    library = Library(args.bundle)
    report = library.status()
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
        return 0 if report.integrity_ok else 1
    observation = report.observation
    counts = observation.counts()
    config = library.config
    print(f"status of library {config.bundle_dir} (name: {config.name})")
    print(f"  config      : {config.config_path or 'defaults (no config.yaml)'}")
    print(f"  source      : {config.source_dir}")
    print(f"  published   : {config.published_dir}")
    if observation.registry_error:
        print(f"  registry    : INVALID — {observation.registry_error}")
    elif observation.registry is None:
        print("  registry    : absent (no publication state yet; run 'haai-skills refresh')")
    else:
        print(f"  registry    : {config.registry_path} (updated {observation.registry.updated_at})")
    print(f"  catalogue   : {config.catalogue_path if config.catalogue_path.exists() else 'not generated yet'}")
    print(
        f"  packages    : {counts['total']} found, {counts['valid']} valid, {counts['invalid']} invalid; "
        f"{counts['published']} published, {counts['unpublished']} unpublished"
    )
    print(
        f"  attention   : {counts['published_dirty']} published with modified source, "
        f"{counts['published_source_invalid']} published with invalid source, "
        f"{counts['published_missing_source']} published with missing source"
    )
    print(
        f"  integrity   : {counts['missing_snapshots']} missing active snapshots, "
        f"{counts['corrupt_snapshots']} corrupt active snapshots, "
        f"{counts['unsafe_entries']} unsafe published entries, "
        f"{counts['orphan_staging']} orphaned staging directories, "
        f"{counts['orphan_snapshots']} orphaned snapshots, "
        f"{len(observation.unexpected_entries or [])} unexpected published entries"
    )
    for name in observation.missing_snapshots or []:
        print(f"    missing snapshot: {name}")
    for name, detail in (observation.corrupt_snapshots or {}).items():
        print(f"    corrupt snapshot: {name} ({detail}); republish or unpublish it")
    for name, detail in (observation.unsafe_entries or {}).items():
        print(f"    unsafe state: {name} ({detail}); inspect it manually")
    for rel in (observation.orphan_staging or []) + (observation.orphan_snapshots or []):
        print(f"    orphan: {rel}")
    for rel in observation.unexpected_entries or []:
        print(f"    unexpected: {rel}")
    for package in observation.scan.packages:
        if not package.valid:
            print(f"    invalid package: {package.name} ({len(package.errors)} error(s))")
        elif observation.is_dirty(package.name):
            print(f"    modified source: {package.name} (published revision differs from source)")
    print(f"  lock        : {'free' if report.lock_free else 'HELD by another maintenance operation or reader'}")
    print(f"  service     : {report.service}")
    print(f"  result      : {'ok' if report.integrity_ok else 'INTEGRITY FAILURE — see above'}")
    return 0 if report.integrity_ok else 1


def _handle_serve(args) -> int:
    from .serve import serve

    try:
        serve(args.bundle, host=args.host, port=args.port)
    except KeyboardInterrupt:
        pass
    print("service stopped; no lock, registry or snapshot was modified by the service", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            return _handle_validate(args)
        if args.command == "refresh":
            return _handle_refresh(args)
        if args.command == "publish":
            return _handle_publish(args)
        if args.command == "unpublish":
            return _handle_unpublish(args)
        if args.command == "status":
            return _handle_status(args)
        if args.command == "serve":
            return _handle_serve(args)
    except InvalidRequestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except HaaiSkillsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: filesystem operation failed: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
