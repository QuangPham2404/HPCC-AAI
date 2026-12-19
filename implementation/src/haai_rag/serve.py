"""Remote MCP exposure of one instance's knowledge base (RAG-05).

A thin HAAI-owned wrapper around the official Python MCP SDK's FastMCP
(RAG-DESIGN.md §7): each ``haai-rag serve`` process binds to exactly one
administrator-selected knowledge bundle and exposes exactly one public tool,
``retrieve_docs(query: str)``, which delegates to the RAG-04 retrieval
pipeline (:class:`haai_rag.retrieve.Retriever`) and returns its structured
results (original chunk text, source, chunk id, distance, page when present)
unchanged. The server generates no answers, performs no ingestion, holds no
admin tools and accepts no per-query configuration overrides — Top-K,
threshold and instance selection come exclusively from the bundle's
administrator configuration.

Lifecycle (RAG-DESIGN.md §8.2; RAG-LOCK-DESIGN.md):

1. Acquire the bundle's exclusive lock as the live service (``serving_lock``)
   — atomic, held for the whole service lifetime, mutually exclusive with
   build/sync/rebuild/adopt in both directions. No expiry, no automatic
   stale-lock recovery: a leftover lock from a previous crash blocks startup
   until an administrator recovers it explicitly with ``haai-rag release-lock``.
2. Validate readiness (ownership, manifest, indexing compatibility,
   manifest↔index consistency, no interrupted rebuild) — fail closed with
   corrective admin actions; never auto-build, adopt, sync or rebuild.
3. Serve Streamable HTTP until SIGINT/SIGTERM, then release the lock.

Service settings (host/port/endpoint) come from the bundle's unified
``config.yaml`` ``service`` section with safe defaults (loopback, ``/mcp``);
the CLI can override host and port for the invocation. Applying service or
configuration changes always requires an explicit restart; retrieval- and
service-only changes never require reindexing.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any, TypedDict

from .config import Config, load_config
from .errors import HaaiRagError, InvalidQueryError, StateError
from .locks import serving_lock
from .manifest import load_manifest
from .ownership import describe_ownership, require_owned_storage
from .retrieve import Retriever
from .store import VectorStore

STAGING_MANIFEST_SUFFIX = ".rebuild-tmp"

SERVICE_NAME_PREFIX = "haai-rag"

TOOL_DESCRIPTION = (
    "Semantic search over this cluster's curated HPC knowledge base. Returns "
    "the original stored document chunks (verbatim text with source file, "
    "chunk id, distance and page when available) — no summaries are "
    "generated. The number of results and any distance cutoff are fixed by "
    "the administrator; refine or reissue the query instead of requesting "
    "different limits."
)


class RetrievedChunk(TypedDict):
    """One retrieved chunk exactly as returned by the retrieval pipeline."""

    text: str
    source: str
    chunk_id: str
    distance: float
    page: int | None


class RetrieveDocsResult(TypedDict):
    """Structured tool result: the query plus zero or more retrieved chunks."""

    query: str
    results: list[RetrievedChunk]


def _sanitize(message: str, bundle_dir: Path) -> str:
    """Keep error messages understandable without leaking the administrator's
    host paths (usernames, home directories) to remote query clients."""

    for prefix in (str(bundle_dir) + "/", str(bundle_dir)):
        message = message.replace(prefix, "<bundle>")
    return message


def validate_serving_state(config: Config) -> dict[str, Any]:
    """Fail-closed readiness validation before serving (task O3).

    Reuses the existing backend mechanisms: manifest loading, the ownership
    gate, the compatibility comparison and a manifest↔index consistency check.
    Never mutates, never instantiates the embedding function (no model
    downloads at startup) and never repairs state — every failure explains the
    corrective administrator action instead.
    """

    try:
        manifest = load_manifest(config.manifest_path)
    except HaaiRagError as exc:
        raise StateError(
            f"cannot serve {config.bundle_dir}: {exc}"
        ) from exc

    instance_id = manifest.get("instance_id")
    if not isinstance(instance_id, str) or not instance_id:
        raise StateError(
            f"cannot serve {config.bundle_dir}: its manifest predates ownership "
            f"tracking (no instance id) — run 'haai-rag adopt --bundle "
            f"{config.bundle_dir}' to take verified ownership first"
        )

    # Ownership gate: same check sync/rebuild use, before any database open.
    require_owned_storage(
        config.storage_directory, instance_id, purpose="serve"
    )
    if not (config.storage_directory / "chroma.sqlite3").exists():
        raise StateError(
            f"cannot serve {config.bundle_dir}: storage directory "
            f"{config.storage_directory} does not contain a readable database "
            f"(no chroma.sqlite3) — inspect the bundle manually"
        )

    # Interrupted-rebuild detection: a staged manifest is the commit marker of
    # the rebuild swap sequence; its presence means an uncommitted rebuild and
    # an ambiguous storage directory. Never reconciled implicitly here.
    staging_manifest = config.manifest_path.with_name(
        config.manifest_path.name + STAGING_MANIFEST_SUFFIX
    )
    if staging_manifest.exists():
        raise StateError(
            f"cannot serve {config.bundle_dir}: an interrupted rebuild was "
            f"detected (leftover {staging_manifest.name}) — run 'haai-rag "
            f"rebuild --bundle {config.bundle_dir}' to reconcile the state, "
            f"then start the service again"
        )

    from .maintenance import _compare_compatibility

    compatibility, detail = _compare_compatibility(config, manifest)
    if compatibility == "rebuild_required":
        raise StateError(f"cannot serve {config.bundle_dir}: {detail}")
    if compatibility == "reindex_required":
        raise StateError(
            f"cannot serve {config.bundle_dir}: chunking settings changed "
            f"since the index was built — run 'haai-rag sync --bundle "
            f"{config.bundle_dir}' (it reindexes all documents) or revert the "
            f"configuration, then start the service again"
        )

    store = VectorStore(config.storage_directory)
    stored_ids = set(store.fetch_all()["ids"])
    manifest_ids = {
        chunk_id
        for entry in manifest["documents"].values()
        for chunk_id in entry["chunk_ids"]
    }
    if stored_ids != manifest_ids:
        raise StateError(
            f"cannot serve {config.bundle_dir}: index and manifest disagree "
            f"({len(stored_ids)} chunks stored, {len(manifest_ids)} recorded) "
            f"— run 'haai-rag rebuild --bundle {config.bundle_dir}' to "
            f"regenerate a consistent state"
        )

    ownership = describe_ownership(config.storage_directory, instance_id)
    return {
        "instance_id": instance_id,
        "documents": len(manifest["documents"]),
        "chunks": len(stored_ids),
        "ownership": ownership,
    }


def build_mcp_server(config: Config, retriever: Retriever) -> Any:
    """Construct the FastMCP server bound to one instance.

    Exactly one tool is registered (``retrieve_docs``); argument validation is
    strict (unknown arguments are rejected, not ignored), all backend errors
    surface as clean tool errors with sanitized messages, and successful
    searches return the retrieval pipeline's structured result contract.
    """

    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP(
        name=f"{SERVICE_NAME_PREFIX}:{config.name}",
        instructions=(
            f"Read-only knowledge retrieval for cluster '{config.name}'. "
            f"Call retrieve_docs with a natural-language query; the service "
            f"returns original document chunks from the administrator-curated "
            f"knowledge base. There are no other tools."
        ),
        host=config.service_host,
        port=config.service_port,
        streamable_http_path=config.service_endpoint,
    )

    @mcp.tool(description=TOOL_DESCRIPTION)
    def retrieve_docs(query: str) -> RetrieveDocsResult:
        try:
            response = retriever.search(query)
        except InvalidQueryError as exc:
            raise ValueError(str(exc)) from None
        except HaaiRagError as exc:
            raise ValueError(_sanitize(str(exc), config.bundle_dir)) from None
        result: RetrieveDocsResult = {
            "query": response.query,
            "results": [
                {
                    "text": r.text,
                    "source": r.source,
                    "chunk_id": r.chunk_id,
                    "distance": r.distance,
                    "page": r.page,
                }
                for r in response.results
            ],
        }
        return result

    _make_tool_arguments_strict(mcp, "retrieve_docs")
    return mcp


def _make_tool_arguments_strict(mcp: Any, tool_name: str) -> None:
    """Reject unsupported tool arguments instead of ignoring them.

    FastMCP validates call arguments against a model generated from the tool
    signature; pydantic ignores unknown keys by default. Rebuilding that model
    with ``extra='forbid'`` makes e.g. ``retrieve_docs(query=..., top_k=...)``
    a hard error, so query clients cannot smuggle unsupported parameters past
    the schema. Uses the SDK's internal tool registry (stable within the
    pinned ``mcp>=1,<2`` line, verified against 1.30.0).
    """

    from pydantic import ConfigDict

    tool = mcp._tool_manager._tools[tool_name]
    model = tool.fn_metadata.arg_model
    strict_model = type(model.__name__, (model,), {"model_config": ConfigDict(extra="forbid")})
    tool.fn_metadata.arg_model = strict_model


def _effective_endpoint(host: str, port: int, endpoint: str) -> str:
    scheme_host = host if ":" not in host else f"[{host}]"
    return f"http://{scheme_host}:{port}{endpoint}"


def serve(
    bundle_dir: str | Path,
    *,
    host: str | None = None,
    port: int | None = None,
) -> None:
    """Run the query-only MCP service for one bundle until shutdown.

    ``host``/``port`` are optional administrator-controlled overrides of the
    bundle's ``service`` settings for this invocation (the configuration file
    remains the persistent source of truth). Raises HaaiRagError subclasses on
    invalid configuration, lock conflicts, unreadiness or bind failures; the
    serving lock is released on every exit path short of a hard crash.
    """

    config = load_config(bundle_dir)
    service_host = host if host is not None else config.service_host
    service_port = port if port is not None else config.service_port
    if not service_host or not service_host.strip():
        raise HaaiRagError(f"invalid service host {service_host!r}")
    if not 1 <= int(service_port) <= 65535:
        raise HaaiRagError(f"invalid service port {service_port!r}")

    with serving_lock(config.bundle_dir, command="serve"):
        readiness = validate_serving_state(config)
        retriever = Retriever(config.bundle_dir)
        server = build_mcp_server(
            dataclasses.replace(
                config,
                service_host=service_host,
                service_port=service_port,
            ),
            retriever,
        )
        _print_startup(config, service_host, service_port, readiness)
        _run_streamable_http(server, service_host, service_port)


def _print_startup(
    config: Config, host: str, port: int, readiness: dict[str, Any]
) -> None:
    endpoint = _effective_endpoint(host, port, config.service_endpoint)
    loopback = host in ("127.0.0.1", "::1", "localhost")
    lines = [
        f"haai-rag serve: MCP knowledge service for {config.name}",
        f"  bundle    : {config.bundle_dir}",
        f"  endpoint  : {endpoint}  (Streamable HTTP)",
        (
            f"  retrieval : top_k={config.top_k}, "
            f"distance_threshold={config.distance_threshold}"
        ),
        (
            f"  state     : ownership {readiness.get('ownership')}, "
            f"{readiness.get('documents')} document(s), "
            f"{readiness.get('chunks')} chunk(s)"
        ),
        "  lock      : acquired (exclusive serving lock, held for the service lifetime)",
    ]
    if not loopback:
        lines.append(
            "  WARNING   : binding to a non-loopback address — the PoC service "
            "has no authentication; expose it only on an approved, restricted "
            "network path"
        )
    lines.append(
        "  stop      : Ctrl-C or SIGTERM (graceful; releases the serving lock)"
    )
    for line in lines:
        print(line, flush=True)


def _run_streamable_http(server: Any, host: str, port: int) -> None:
    """Run FastMCP's Streamable HTTP app under uvicorn until shutdown.

    Mirrors FastMCP.run(transport='streamable-http') with two additions:
    uvicorn's startup failure (port conflict, denied bind — uvicorn exits the
    process via SystemExit after logging) becomes a clear HaaiRagError, and
    SIGTERM is translated into a KeyboardInterrupt-style unwind. uvicorn
    re-raises captured signals after its graceful shutdown with the original
    disposition restored; without this translation the default SIGTERM action
    would kill the process and skip the serving-lock release.
    """

    import signal

    import anyio
    import uvicorn

    async def _serve() -> None:
        config = uvicorn.Config(
            server.streamable_http_app(),
            host=host,
            port=port,
            log_level="info",
        )
        uv_server = uvicorn.Server(config)
        await uv_server.serve()
        if not uv_server.started:
            raise HaaiRagError(
                f"the MCP service could not bind {host}:{port} — the port is "
                f"already in use or binding was denied; choose another port "
                f"(service.port or --port) and try again"
            )

    def _term_to_interrupt(signum: int, frame: Any) -> None:
        raise KeyboardInterrupt

    previous_term_handler = None
    try:
        previous_term_handler = signal.signal(signal.SIGTERM, _term_to_interrupt)
        anyio.run(_serve)
    except SystemExit:
        raise HaaiRagError(
            f"the MCP service could not bind {host}:{port} — the port is "
            f"already in use or binding was denied; choose another port "
            f"(service.port or --port) and try again"
        ) from None
    finally:
        if previous_term_handler is not None:
            signal.signal(signal.SIGTERM, previous_term_handler)
