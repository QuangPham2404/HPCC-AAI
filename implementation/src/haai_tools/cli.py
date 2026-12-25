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

    add("refresh", _handle_refresh, "reconcile registry and catalogue with the source packages (never publishes)")
    publish = add("publish", _handle_publish, "validate one package and activate an independent verified copy")
    publish.add_argument("name", metavar="NAME", help="package directory name")
    unpublish = add("unpublish", _handle_unpublish, "stop new calls, wait for running ones and withdraw one tool (keeps the source)")
    unpublish.add_argument("name", metavar="NAME", help="package directory name")
    unpublish.add_argument(
        "--assume-idle",
        metavar="HOST",
        help="recovery only: you verified that no execution started by HOST still runs, and HOST cannot run this command",
    )
    status = add("status", _handle_status, "report publication, integrity and coordination state (read-only)")
    status.add_argument("--json", action="store_true", help="print the structured report as JSON")
    add("serve", _handle_serve, "run the MCP service of this library in the foreground; stop with Ctrl-C")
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


def _finish(report, headline: str) -> int:
    print(headline)
    if report.revision:
        print(f"  revision : {report.revision}")
    for key, values in report.details.items():
        print(f"  {key}: {', '.join(values)}")
    for note in report.notes:
        print(f"  note     : {note}")
    for problem in report.problems:
        print(f"  PROBLEM  : {problem}", file=sys.stderr)
    return 1 if report.problems else 0


def _handle_refresh(args) -> int:
    from .library import Library

    library = Library(args.bundle)
    report = library.refresh()
    return _finish(report, f"refreshed {library.config.registry_path} and {library.config.catalogue_path}")


def _handle_publish(args) -> int:
    from .library import Library

    report = Library(args.bundle).publish(args.name)
    return _finish(report, f"{'published' if report.changed else 'unchanged:'} {args.name}")


def _handle_unpublish(args) -> int:
    from .library import Library

    try:
        report = Library(args.bundle).unpublish(args.name, assume_idle_host=args.assume_idle)
    except KeyboardInterrupt:
        print(f"interrupted; check 'haai-tools status' and run the command again to complete a started withdrawal of {args.name}",
              file=sys.stderr)
        return 1
    return _finish(report, f"{'withdrew' if report.changed else 'unchanged:'} {args.name} (source kept)")


def _handle_status(args) -> int:
    from .catalogue import describe_problems
    from .library import Library
    from .server import observe_service

    library = Library(args.bundle)
    config, view = library.config, library.status()
    service = observe_service(config)
    if args.json:
        print(json.dumps({**view.to_dict(), "service": service}, indent=2))
        return 0 if view.healthy else 1
    print(f"library {config.name} ({config.bundle_dir})")
    print(f"  config     : {config.config_path or 'defaults (no config.yaml)'}")
    print(f"  service    : {service['state']} — {service['detail']}")
    updated = view.registry.updated_at if view.registry else None
    print(f"  registry   : {'INVALID' if view.registry_error else f'updated {updated}' if updated else 'none yet; run refresh'}")
    print("  " + "\n  ".join(f"{key.replace('_', ' '):<22}: {value}" for key, value in view.counts().items()))
    for name in view.names():
        entry = view.entry(name)
        package = view.scan.by_name(name)
        state = entry.state if entry else "unpublished"
        extra = [f"revision {str(entry.revision)[:12]}"] if entry and entry.is_active else []
        source = view.source_state(name) or (None if package is None or package.valid else "invalid")
        extra += [f"source {source}"] if source else []
        extra += [f"since {entry.withdrawing_since}; rerun unpublish if no command is waiting"] if state == "withdrawing" else []
        print(f"  {state:<11} {name}{'  (' + '; '.join(extra) + ')' if extra else ''}")
    for record, state in view.executions:
        print(f"  execution   {record.tool} on {record.host.hostname}: {state}")
    for line in describe_problems(view):
        print(f"  PROBLEM  {line}")
    print(f"  result     : {'ok' if view.healthy else 'ATTENTION REQUIRED — see above'}")
    return 0 if view.healthy else 1


def _handle_serve(args) -> int:
    from .config import load_config
    from .server import serve

    serve(load_config(args.bundle))
    return 0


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
