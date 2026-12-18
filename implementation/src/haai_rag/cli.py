"""Administrator CLI for HAAI RAG instances.

Commands (RAG-DESIGN.md §9.2): build initializes an instance's knowledge
state from its bundle. sync/rebuild/status (RAG-03) and search (RAG-04) are
added by their tasks; serve follows with remote MCP exposure (RAG-05).

Exit codes: 0 success; 1 operational failure (including maintenance-lock
conflicts); 2 invalid configuration, usage or input errors.
"""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .errors import ConfigError, HaaiRagError


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="haai-rag",
        description=(
            "HAAI RAG knowledge-base administration. A bundle is a directory "
            "holding documents (default 'docs/'), an optional 'config.yaml' "
            "and generated state ('chroma_data/', 'manifest.json')."
        ),
    )
    parser.add_argument("--version", action="version", version=f"haai-rag {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_parser = subparsers.add_parser(
        "build", help="initialize the persistent knowledge state from a bundle"
    )
    build_parser.add_argument(
        "--bundle",
        required=True,
        metavar="DIR",
        help="knowledge bundle directory (documents plus optional config.yaml)",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "build":
            from .ingest import build

            report = build(args.bundle)
            print(f"built knowledge state for bundle {report.bundle_dir}")
            print(f"  documents indexed : {report.documents_indexed}")
            print(f"  chunks created    : {report.chunks_created}")
            if report.skipped_unsupported:
                print(
                    f"  unsupported files (ignored): {', '.join(report.skipped_unsupported)}"
                )
            if report.ignored_hidden:
                print(
                    f"  hidden/lock files (ignored): {len(report.ignored_hidden)}"
                )
            print(f"  storage           : {report.storage_directory}")
            print(f"  manifest          : {report.manifest_path}")
            print(f"  duration          : {report.duration_seconds:.2f}s")
            return 0
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except HaaiRagError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
