"""Administrator CLI of the HAAI Software Tools Library.

Administrators add, edit and remove packages directly in the ``tools/``
directory; the CLI validates and maintains the generated state. No maintenance
command executes package content.

Exit codes: 0 success; 1 operational failure (invalid packages, failed
maintenance, integrity failures); 2 invalid configuration or usage.
"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .errors import ConfigError, HaaiToolsError, InvalidRequestError


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="haai-tools",
        description=(
            "HAAI Software Tools Library administration. A library is a directory with editable tool "
            "packages (default 'tools/'), an optional 'config.yaml' and generated state."
        ),
    )
    parser.add_argument("--version", action="version", version=f"haai-tools {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, handler, help_text: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=help_text, description=help_text)
        command.add_argument("--bundle", required=True, metavar="DIR", help="library bundle directory")
        command.set_defaults(handler=handler)
        return command

    validate = add("validate", _handle_validate, "check one or all editable packages (read-only; never executes them)")
    validate.add_argument("name", nargs="?", metavar="NAME", help="package directory name (default: all packages)")
    validate.add_argument("--json", action="store_true", help="print the structured report as JSON")
    return parser


def _print_package(package) -> None:
    summary = package.definition.description if package.definition else "(no valid definition)"
    summary = " ".join(summary.split())
    print(f"  {'OK  ' if package.valid else 'FAIL'} {package.name}  - {summary[:97] + '...' if len(summary) > 100 else summary}")
    for item in [*package.errors, *package.warnings]:
        location = f" [{item.path}]" if item.path else ""
        print(f"    {item.severity:<7} {item.code:<20} {item.message}{location}")


def _handle_validate(args) -> int:
    from .library import Library

    library = Library(args.bundle)
    config = library.config
    if args.name is None:
        report = library.validate()
        valid, packages = report.invalid_count == 0, report.packages
        headline = f"validated {len(packages)} package(s) in {config.source_dir} (library {config.name}): " + (
            f"{report.valid_count} valid, {report.invalid_count} invalid"
        )
    else:
        report = library.validate_one(args.name)
        valid, packages = report.valid, [report]
        headline = f"validated package {report.name} in {config.source_dir} (library {config.name}): " + (
            "valid" if valid else "INVALID"
        )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
        return 0 if valid else 1
    print(headline)
    for package in packages:
        _print_package(package)
    return 0 if valid else 1


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (ConfigError, InvalidRequestError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except HaaiToolsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: filesystem operation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
