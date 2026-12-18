"""Administrator CLI for HAAI RAG instances.

Commands (RAG-DESIGN.md §9.2): build initializes an instance's knowledge
state from its bundle; sync incrementally reconciles it with the current
documents; rebuild regenerates it from scratch (recovery and incompatible
changes); status reports maintenance state read-only. search (RAG-04) and
serve (RAG-05) follow with their tasks.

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

    def add_bundle(subparser: argparse.ArgumentParser, help_text: str) -> None:
        subparser.add_argument(
            "--bundle",
            required=True,
            metavar="DIR",
            help=help_text,
        )

    build_parser = subparsers.add_parser(
        "build", help="initialize the persistent knowledge state from a bundle"
    )
    add_bundle(build_parser, "knowledge bundle directory (documents plus optional config.yaml)")

    sync_parser = subparsers.add_parser(
        "sync",
        help="incrementally reconcile database and manifest with current documents",
    )
    add_bundle(sync_parser, "knowledge bundle directory to synchronize")

    rebuild_parser = subparsers.add_parser(
        "rebuild",
        help="regenerate the index from the current documents (recovery, incompatible changes)",
    )
    add_bundle(rebuild_parser, "knowledge bundle directory to rebuild")

    status_parser = subparsers.add_parser(
        "status", help="report maintenance state (read-only)"
    )
    add_bundle(status_parser, "knowledge bundle directory to inspect")

    return parser


def _print_sync(report) -> None:
    print(f"synced knowledge state for bundle {report.bundle_dir}")
    for label, items, note in (
        ("added", report.added, None),
        ("modified", report.modified, None),
        ("deleted", report.deleted, None),
    ):
        for item in items:
            print(f"  {label:9s}: {item}")
    print(f"  unchanged : {len(report.unchanged)} document(s) skipped")
    if report.reindexed_all:
        print("  note      : chunking settings changed; all documents were reindexed")
    if report.skipped_unsupported:
        print(
            f"  unsupported files (ignored): {', '.join(report.skipped_unsupported)}"
        )
    print(
        f"  chunks    : {report.chunks_before} -> {report.chunks_after} "
        f"(+{report.chunks_added}/-{report.chunks_removed})"
    )
    print(f"  duration  : {report.duration_seconds:.2f}s")


def _print_status(report) -> None:
    print(f"status of bundle {report.bundle_dir} (name: {report.name})")
    print(f"  config      : {report.config_path or 'defaults (no config.yaml)'}")
    print(f"  documents   : {report.documents_directory}")
    print(f"  storage     : {report.storage_directory}")
    if not report.initialized:
        print("  state       : NOT INITIALIZED — run 'haai-rag build'")
        return
    print(f"  state       : initialized {report.created_at}, last update {report.updated_at}")
    print(
        f"  indexed    : {report.documents} document(s), {report.chunks} chunk(s) "
        f"(manifest: {report.manifest_chunks})"
    )
    if report.consistent is True:
        print("  consistency : manifest and index agree")
    elif report.consistent is False:
        print(f"  consistency : INCONSISTENT — {report.consistency_detail}")
    elif report.consistency_detail:
        print(f"  consistency : {report.consistency_detail}")
    print(
        f"  pending    : {len(report.pending_added)} added, "
        f"{len(report.pending_modified)} modified, "
        f"{len(report.pending_deleted)} deleted (run 'haai-rag sync')"
    )
    for item in report.pending_added:
        print(f"    + {item}")
    for item in report.pending_modified:
        print(f"    ~ {item}")
    for item in report.pending_deleted:
        print(f"    - {item}")
    compat = {
        "ok": "compatible",
        "reindex_required": "chunking changed — sync will reindex all documents",
        "rebuild_required": "EMBEDDING INCOMPATIBLE — rebuild required",
        "not_initialized": "not initialized",
    }.get(report.compatibility, report.compatibility)
    print(f"  compatibility: {compat}")
    if report.compatibility_detail and report.compatibility != "ok":
        print(f"    {report.compatibility_detail}")
    print(
        f"  retrieval  : strategy={report.retrieval.get('strategy')}, "
        f"top_k={report.retrieval.get('top_k')}, "
        f"distance_threshold={report.retrieval.get('distance_threshold')}"
    )
    print(f"  lock       : {'HELD' if report.lock_held else 'free'}")
    if report.lock_info:
        print(f"    {report.lock_info}")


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
        if args.command == "sync":
            from .maintenance import sync

            _print_sync(sync(args.bundle))
            return 0
        if args.command == "rebuild":
            from .maintenance import rebuild

            report = rebuild(args.bundle)
            print(f"rebuilt knowledge state for bundle {report.bundle_dir}")
            print(f"  documents indexed : {report.documents_indexed}")
            print(f"  chunks created    : {report.chunks_created}")
            if report.previous_chunks >= 0:
                print(
                    f"  previous state    : {report.previous_documents} document(s), "
                    f"{report.previous_chunks} chunk(s)"
                )
            print(f"  storage           : {report.storage_directory}")
            print(f"  manifest          : {report.manifest_path}")
            print(f"  duration          : {report.duration_seconds:.2f}s")
            return 0
        if args.command == "status":
            from .maintenance import status

            _print_status(status(args.bundle))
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
