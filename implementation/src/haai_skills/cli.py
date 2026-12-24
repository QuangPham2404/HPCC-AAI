"""Administrator CLI for HAAI Skills Library instances.

Commands (SKILLS-DESIGN.md §7.1): ``validate`` runs deterministic checks on
one or all editable packages. Administrators add, edit and remove packages
directly in the ``skills/`` directory; an existing empty directory is a valid
library and needs no initialisation command.

Exit codes: 0 success; 1 operational failure (invalid packages, failed or
conflicting maintenance, integrity failures); 2 invalid configuration, usage
or input errors.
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


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            return _handle_validate(args)
    except InvalidRequestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except HaaiSkillsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
