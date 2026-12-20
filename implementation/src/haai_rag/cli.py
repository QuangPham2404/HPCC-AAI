"""Administrator CLI for HAAI RAG instances.

Commands (RAG-DESIGN.md §9.2, RAG-LOCK-DESIGN.md §5): build initializes an
instance's knowledge state from its bundle; sync incrementally reconciles it
with the current documents; rebuild regenerates it from scratch (recovery
and incompatible changes); status reports maintenance state read-only,
including the lock diagnosis; search runs a read-only semantic retrieval
(the local test harness for the RAG-04 pipeline); serve runs the query-only
MCP server exposing retrieve_docs over Streamable HTTP (RAG-05); dashboard
runs the read-only administrator dashboard for one bundle (RAG-06, on-demand
loopback process, observation only); check-lock reports the read-only lock
diagnosis (human or JSON); release-lock is the explicit administrator
recovery of a verified idle bundle's leftover lock — never a live owner's
lock.

Exit codes: 0 success (including 'nothing to release' and 'already
released'); 1 operational failure (including lock conflicts, refusals to
release a live owner's or changed lock, and retrieval state errors);
2 invalid configuration, usage or input errors (including invalid queries).
"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .errors import ConfigError, HaaiRagError, InvalidQueryError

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

    adopt_parser = subparsers.add_parser(
        "adopt",
        help="take verified ownership of a pre-ownership-tracking database (adoption procedure)",
    )
    add_bundle(adopt_parser, "knowledge bundle directory whose storage to adopt")

    search_parser = subparsers.add_parser(
        "search",
        help="run a semantic search against an instance's knowledge base (read-only)",
    )
    add_bundle(search_parser, "knowledge bundle directory to search")
    search_parser.add_argument("query", metavar="QUERY", help="the search query text")
    search_parser.add_argument(
        "--json",
        action="store_true",
        help="print the structured result contract as JSON",
    )

    serve_parser = subparsers.add_parser(
        "serve",
        help="run the query-only MCP server (Streamable HTTP) for a bundle",
    )
    add_bundle(serve_parser, "knowledge bundle directory to serve")
    serve_parser.add_argument(
        "--host",
        default=None,
        metavar="HOST",
        help=(
            "override service.host for this invocation (default: the bundle's "
            "configured host, loopback if unset)"
        ),
    )
    serve_parser.add_argument(
        "--port",
        type=int,
        default=None,
        metavar="PORT",
        help=(
            "override service.port for this invocation (default: the bundle's "
            "configured port, 8000 if unset)"
        ),
    )

    dashboard_parser = subparsers.add_parser(
        "dashboard",
        help=(
            "run the read-only administrator dashboard for a bundle "
            "(on-demand, loopback only; observation only)"
        ),
    )
    add_bundle(dashboard_parser, "knowledge bundle directory to observe")
    dashboard_parser.add_argument(
        "--port",
        type=int,
        default=None,
        metavar="PORT",
        help=(
            "override dashboard.port for this invocation (default: the "
            "bundle's configured port, 8500 if unset)"
        ),
    )

    check_lock_parser = subparsers.add_parser(
        "check-lock",
        help="report the read-only lock diagnosis for a bundle (never mutates anything)",
    )
    add_bundle(check_lock_parser, "knowledge bundle directory whose lock to inspect")
    check_lock_parser.add_argument(
        "--json",
        action="store_true",
        help="print the structured diagnosis as JSON (dashboard-compatible)",
    )

    release_lock_parser = subparsers.add_parser(
        "release-lock",
        help=(
            "explicit administrator recovery: remove a leftover lock of a "
            "verified idle bundle (never a live owner's lock)"
        ),
    )
    add_bundle(release_lock_parser, "knowledge bundle directory to recover")
    release_lock_parser.add_argument(
        "--yes",
        action="store_true",
        help="non-interactive confirmation of the release (for stale locks)",
    )
    release_lock_parser.add_argument(
        "--i-have-verified-idle",
        action="store_true",
        help=(
            "assert that you independently verified (on the recorded host or "
            "via the job system) that no process is serving or maintaining "
            "this bundle; required for locks whose owner cannot be verified "
            "from this host"
        ),
    )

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

def _print_lock_section(
    state: str,
    holder: dict | None,
    detail: str | None,
    action: str | None,
) -> None:
    """Human-readable lock diagnosis, shared by status and check-lock."""
    labels = {
        "unlocked": "free (unlocked)",
        "active": "HELD — owner active",
        "stale": "HELD — STALE (owner gone, recovery required)",
        "unknown": "HELD — owner UNKNOWN (investigate; fails closed)",
    }
    print(f"  lock       : {labels.get(state, state)}")
    if state != "unlocked" and holder is not None:
        print(
            f"    holder: kind={holder.get('kind', 'maintenance (or unknown)')}, "
            f"command={holder.get('command')}, host={holder.get('host')}, "
            f"pid={holder.get('pid')}, started={holder.get('started')}"
        )
    if detail:
        print(f"    diagnosis: {detail}")
    if action:
        print(f"    next    : {action}")

def _print_status(report) -> None:
    print(f"status of bundle {report.bundle_dir} (name: {report.name})")
    print(f"  config      : {report.config_path or 'defaults (no config.yaml)'}")
    print(f"  documents   : {report.documents_directory}")
    print(f"  storage     : {report.storage_directory}")
    if not report.initialized:
        print("  state       : NOT INITIALIZED — run 'haai-rag build'")
        _print_lock_section(
            report.lock_state, report.lock_info, report.lock_detail, report.lock_action
        )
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
    ownership_labels = {
        "verified": "verified",
        "legacy": "LEGACY (no marker) — verify then run 'haai-rag adopt'",
        "missing_marker": "MISSING MARKER — verify then run 'haai-rag adopt'",
        "foreign": "FOREIGN MARKER — not this instance's state",
        "invalid_marker": "UNREADABLE MARKER — inspect manually",
        "not_a_database": "NOT A DATABASE — storage.directory is not a RAG database",
        "unknown": "unknown",
    }
    print(f"  ownership  : {ownership_labels.get(report.ownership, report.ownership)}")
    if report.instance_id:
        print(f"    instance : {report.instance_id}")
    _print_lock_section(
        report.lock_state, report.lock_info, report.lock_detail, report.lock_action
    )

def _print_check_lock(config, diagnosis) -> None:
    print(f"lock diagnosis for bundle {config.bundle_dir} (name: {config.name})")
    print(f"  state      : {diagnosis.state}")
    if diagnosis.state != "unlocked":
        print(f"  kind       : {diagnosis.kind or 'unknown (legacy or malformed payload)'}")
        print(f"  command    : {diagnosis.command}")
        print(f"  host       : {diagnosis.host}")
        print(f"  pid        : {diagnosis.pid}")
        if diagnosis.pid_ns is None or diagnosis.boot_id is None:
            print("  namespace  : not recorded (cannot attribute the PID to this namespace)")
        else:
            print(
                f"  namespace  : pid-ns {diagnosis.pid_ns}, boot "
                f"{diagnosis.boot_id[:8]}…"
            )
        print(f"  started    : {diagnosis.started}")
        if diagnosis.process_start is None:
            print("  identity   : not recorded (cannot verify the original process)")
        else:
            print(
                f"  identity   : {'verified' if diagnosis.identity_verified else 'not verified'}"
                f" (process-start {diagnosis.process_start})"
            )
        if diagnosis.age_seconds is not None:
            print(f"  age        : {round(diagnosis.age_seconds)}s (age is context only, never evidence of death)")
    if diagnosis.detail:
        print(f"  detail     : {diagnosis.detail}")
    print(f"  next action: {diagnosis.recommended_action}")

def _confirm(prompt: str) -> bool:
    try:
        answer = input(f"{prompt} [y/N]: ")
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes")

def _handle_check_lock(args) -> int:
    from .config import load_config
    from .lockdiag import diagnose_lock

    config = load_config(args.bundle)
    diagnosis = diagnose_lock(config.bundle_dir)
    if args.json:
        print(
            json.dumps(
                {
                    "bundle_dir": str(config.bundle_dir),
                    "name": config.name,
                    "lock": diagnosis.to_dict(),
                },
                indent=2,
            )
        )
    else:
        _print_check_lock(config, diagnosis)
    return 0

def _handle_release_lock(args) -> int:
    from .config import load_config
    from .lockdiag import (
        ACTIVE,
        STALE,
        UNLOCKED,
        perform_lock_release,
        read_lock_snapshot,
    )

    config = load_config(args.bundle)

    # One immutable snapshot: the diagnosis displayed to the administrator
    # and the exact bytes any confirmed recovery will be checked against are
    # read together, before any confirmation is requested. A lock that
    # changes while the confirmation is pending no longer matches these
    # bytes and the recovery is refused.
    raw, diagnosis = read_lock_snapshot(config.bundle_dir)

    if diagnosis.state == UNLOCKED:
        print(
            f"no lock present on {config.bundle_dir}; nothing to release "
            f"(this is not proof that the knowledge state is ready — check "
            f"'haai-rag status --bundle {config.bundle_dir}')"
        )
        return 0

    _print_check_lock(config, diagnosis)

    if diagnosis.state == ACTIVE:
        print(
            "refused: the lock's owner is live; an active owner's lock is "
            "never released — stop the owner and let it release its own lock",
            file=sys.stderr,
        )
        return 1

    if diagnosis.state == STALE:
        if not args.yes:
            if not _confirm(
                "Remove this confirmed-stale lock? The knowledge state is "
                "left untouched"
            ):
                print("aborted; the lock was left in place")
                return 1
    else:  # unknown: the administrator must independently establish idleness
        print(
            "\nBefore releasing an unverified lock you must independently "
            "establish that the bundle is idle: on the recorded host (or via "
            "the job system) confirm that no 'haai-rag serve' or maintenance "
            "process is using this bundle."
        )
        confirmed = False
        if args.yes and args.i_have_verified_idle:
            confirmed = True
        else:
            try:
                answer = input(
                    "If you have verified the bundle is idle, type 'release' "
                    "to confirm: "
                )
            except EOFError:
                answer = ""
            confirmed = answer.strip() == "release"
        if not confirmed:
            print(
                "aborted; the lock was left in place. Recover with:\n"
                f"  haai-rag release-lock --bundle {config.bundle_dir} "
                f"--yes --i-have-verified-idle"
            )
            return 1

    result = perform_lock_release(
        config.bundle_dir,
        expected_raw=raw,
        authorized_state=diagnosis.state,
    )
    if result.outcome == "refused":
        print(f"{result.detail}", file=sys.stderr)
        return 1
    print(result.detail)
    if result.outcome == "already-released":
        return 0

    # Design §5.2 step 6: validate the knowledge state after recovery.
    from .maintenance import status as maintenance_status

    try:
        report = maintenance_status(config.bundle_dir)
    except HaaiRagError as exc:
        print(
            f"lock removed, but the knowledge state could not be inspected "
            f"({exc}); run 'haai-rag status --bundle {config.bundle_dir}' "
            f"before restarting the service"
        )
        return 0
    print(
        f"knowledge state: "
        f"{'initialized' if report.initialized else 'NOT INITIALIZED'}, "
        f"{report.documents} document(s), {report.chunks} chunk(s), "
        f"consistency={'ok' if report.consistent else (report.consistency_detail or 'unknown')}, "
        f"compatibility={report.compatibility}"
    )
    if report.compatibility == "rebuild_required":
        print(
            f"  the persisted index is incompatible with the configuration — "
            f"run 'haai-rag rebuild --bundle {config.bundle_dir}' before "
            f"starting the service"
        )
    elif not report.initialized:
        print(
            f"  run 'haai-rag build --bundle {config.bundle_dir}' before "
            f"starting the service"
        )
    elif report.consistent is False:
        print(
            f"  the index and manifest disagree (a crashed maintenance "
            f"operation may have left inconsistent state) — run 'haai-rag "
            f"rebuild --bundle {config.bundle_dir}' before starting the "
            f"service"
        )
    else:
        print(
            f"  validate with 'haai-rag status --bundle {config.bundle_dir}' "
            f"and restart the service when ready"
        )
    return 0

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
            print("  lock              : acquired and released normally")
            return 0
        if args.command == "sync":
            from .maintenance import sync

            _print_sync(sync(args.bundle))
            print("  lock              : acquired and released normally")
            return 0
        if args.command == "rebuild":
            from .maintenance import rebuild

            report = rebuild(args.bundle)
            print(f"rebuilt knowledge state for bundle {report.bundle_dir}")
            for note in report.recovery_notes:
                print(f"  recovery    : {note}")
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
            print("  lock              : acquired and released normally")
            return 0
        if args.command == "status":
            from .maintenance import status

            _print_status(status(args.bundle))
            return 0
        if args.command == "check-lock":
            return _handle_check_lock(args)
        if args.command == "release-lock":
            return _handle_release_lock(args)
        if args.command == "adopt":
            from .maintenance import adopt

            report = adopt(args.bundle)
            if report.already_owned:
                print(
                    f"storage of {report.bundle_dir} is already owned by this "
                    f"instance ({report.instance_id}); nothing to do"
                )
                return 0
            print(f"adopted existing storage of {report.bundle_dir}")
            print(f"  instance id : {report.instance_id}")
            print(f"  documents   : {report.documents}")
            print(f"  chunks      : {report.chunks}")
            print(f"  storage     : {report.storage_directory}")
            print(f"  manifest    : {report.manifest_path}")
            print("  lock        : acquired and released normally")
            return 0
        if args.command == "search":
            from .retrieve import Retriever

            retriever = Retriever(args.bundle)
            response = retriever.search(args.query)
            if args.json:
                print(json.dumps(response.to_dict(), indent=2))
                return 0
            config = retriever.config
            print(
                f"searched bundle {config.bundle_dir} "
                f"(top_k={config.top_k}, "
                f"distance_threshold={config.distance_threshold})"
            )
            if not response.results:
                print("  no results")
            for position, result in enumerate(response.results, start=1):
                page = f" p.{result.page}" if result.page is not None else ""
                print(
                    f"  {position}. [distance {result.distance:.4f}] "
                    f"{result.source}{page} ({result.chunk_id})"
                )
                preview = result.text.replace("\n", " ")
                if len(preview) > 100:
                    preview = preview[:97] + "..."
                print(f"     {preview}")
            return 0
        if args.command == "serve":
            from .serve import serve

            try:
                serve(args.bundle, host=args.host, port=args.port)
            except KeyboardInterrupt:
                pass
            print("service stopped; serving lock released", flush=True)
            return 0
        if args.command == "dashboard":
            from .dashboard import run_dashboard

            try:
                run_dashboard(args.bundle, port=args.port)
            except KeyboardInterrupt:
                pass
            print(
                "dashboard stopped; no bundle state, lock or service was modified",
                flush=True,
            )
            return 0
    except InvalidQueryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except HaaiRagError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 2

if __name__ == "__main__":
    sys.exit(main())
