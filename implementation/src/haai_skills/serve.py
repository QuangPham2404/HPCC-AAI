"""Read-only Skills MCP service over Streamable HTTP (SKILLS-DESIGN.md §8).

A thin HAAI-owned wrapper around the official Python MCP SDK's FastMCP
(pinned ``mcp`` 1.30.0 line): one ``haai-skills serve`` process binds to
exactly one library instance and exposes exactly four public tools —
``list_skills()``, ``search_skills(query)``, ``get_skill(name)`` and
``get_skill_file(name, path)`` (both retrieval tools accept an optional
``expected_revision``) — which delegate to the stateless read-only service
layer and the library core. The server generates no answers, executes no
package content, holds no administrative tools and accepts no per-call
configuration overrides.

Lifecycle: load and validate the configuration, fail closed when the
publication registry is unreadable (nothing is auto-repaired), then serve
until SIGINT/SIGTERM. Unlike RAG, the service holds no lock for its
lifetime: each call takes the instance's shared lock only while it reads one
coherent observation, so administrators publish and withdraw skills with the
CLI while the service keeps running, and every subsequent call observes the
change without a restart.
"""

from __future__ import annotations

import dataclasses
import signal
from pathlib import Path
from typing import Any

from .config import Config, load_config
from .errors import HaaiSkillsError, InvalidRequestError, LockError
from .locking import read_lock
from .registry import load_registry
from .service import SkillsService
from .snapshot import inspect_snapshot

SERVICE_NAME_PREFIX = "haai-skills"
TOOL_NAMES = ("list_skills", "search_skills", "get_skill", "get_skill_file")
LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")

LIST_DESCRIPTION = (
    "List the skills currently published in this cluster's Skills Library: "
    "name, concise description, revision and optional category/scope metadata. "
    "No instructions are returned; call get_skill for a selected skill."
)
SEARCH_DESCRIPTION = (
    "Search published skills by keywords (task, domain or tool names). Returns "
    "the matching skills' concise metadata and a relevance score, never full "
    "instructions. An empty result means no published skill matched."
)
GET_DESCRIPTION = (
    "Retrieve the main instructions (SKILL.md) of one published skill together "
    "with its publication revision. Pass expected_revision to make sure the "
    "skill has not been republished or withdrawn since it was listed."
)
GET_FILE_DESCRIPTION = (
    "Retrieve one supporting text file (reference, script source or template) "
    "from a published skill's active snapshot by its package-relative path. "
    "Pass expected_revision to avoid mixing files from different revisions. "
    "Returning a script's source never executes it."
)


def service_name(config: Config) -> str:
    return f"{SERVICE_NAME_PREFIX}:{config.name}"


def build_mcp_server(config: Config, service: SkillsService | None = None) -> Any:
    """Construct the FastMCP server bound to one instance with exactly four
    strict, sanitized, read-only tools."""

    from mcp.server.fastmcp import FastMCP

    service = service or SkillsService(config)
    mcp = FastMCP(
        name=service_name(config),
        instructions=(
            f"Read-only procedural-knowledge library for cluster '{config.name}'. "
            f"Call list_skills or search_skills to discover published skills from "
            f"their concise metadata, get_skill to load one skill's instructions, "
            f"and get_skill_file to load individual supporting files on demand. "
            f"Retrieved skills are guidance, not execution authorization; there are "
            f"no administrative or execution tools."
        ),
        host=config.server_host,
        port=config.server_port,
        streamable_http_path=config.server_endpoint,
    )

    @mcp.tool(description=LIST_DESCRIPTION)
    def list_skills() -> dict[str, Any]:
        return _call(service, "list_skills", {})

    @mcp.tool(description=SEARCH_DESCRIPTION)
    def search_skills(query: str) -> dict[str, Any]:
        return _call(service, "search_skills", {"query": query})

    @mcp.tool(description=GET_DESCRIPTION)
    def get_skill(name: str, expected_revision: str | None = None) -> dict[str, Any]:
        return _call(service, "get_skill", {"name": name, "expected_revision": expected_revision})

    @mcp.tool(description=GET_FILE_DESCRIPTION)
    def get_skill_file(name: str, path: str, expected_revision: str | None = None) -> dict[str, Any]:
        return _call(
            service,
            "get_skill_file",
            {"name": name, "path": path, "expected_revision": expected_revision},
        )

    for tool_name in TOOL_NAMES:
        _make_tool_arguments_strict(mcp, tool_name)
    return mcp


def _call(service: SkillsService, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    try:
        return service.call(tool, arguments)
    except InvalidRequestError as exc:
        raise ValueError(str(exc)) from None
    except HaaiSkillsError as exc:
        raise ValueError(service.sanitize(str(exc))) from None


def _make_tool_arguments_strict(mcp: Any, tool_name: str) -> None:
    """Reject unsupported tool arguments instead of ignoring them (same
    approach as the verified RAG service; pydantic would otherwise ignore
    unknown keys)."""

    from pydantic import ConfigDict

    tool = mcp._tool_manager._tools[tool_name]
    model = tool.fn_metadata.arg_model
    strict_model = type(model.__name__, (model,), {"model_config": ConfigDict(extra="forbid")})
    tool.fn_metadata.arg_model = strict_model


def validate_serving_state(config: Config) -> dict[str, Any]:
    """Fail-closed readiness check: the registry must be readable when
    present. Nothing is refreshed, repaired or published automatically. The
    snapshot check is advisory (every call verifies again), so a maintenance
    operation in progress does not prevent startup."""

    registry = load_registry(config.registry_path)
    if registry is None:
        return {"published": 0, "registry": "absent (nothing published yet)"}
    missing: list[str] = []
    try:
        with read_lock(config):
            registry = load_registry(config.registry_path) or registry
            missing = [entry.name for entry in registry.published if not inspect_snapshot(config, entry).ok]
    except LockError:
        pass
    published = registry.published
    return {
        "published": len(published),
        "registry": str(config.registry_path),
        "missing_snapshots": missing,
    }


def effective_endpoint(host: str, port: int, endpoint: str) -> str:
    scheme_host = host if ":" not in host else f"[{host}]"
    return f"http://{scheme_host}:{port}{endpoint}"


def serve(bundle_dir: str | Path, *, host: str | None = None, port: int | None = None) -> None:
    """Run the read-only MCP service for one library until shutdown.

    ``host``/``port`` are optional administrator-controlled overrides of the
    bundle's ``server`` settings for this invocation. Raises HaaiSkillsError
    subclasses on invalid configuration, an unreadable registry or bind
    failures.
    """

    config = load_config(bundle_dir)
    service_host = host if host is not None else config.server_host
    service_port = port if port is not None else config.server_port
    if not service_host or not service_host.strip():
        raise HaaiSkillsError(f"invalid service host {service_host!r}")
    if not 1 <= int(service_port) <= 65535:
        raise HaaiSkillsError(f"invalid service port {service_port!r}")
    config = dataclasses.replace(config, server_host=service_host, server_port=service_port)
    readiness = validate_serving_state(config)
    server = build_mcp_server(config, SkillsService(config))
    _print_startup(config, readiness)
    _run_streamable_http(server, service_host, service_port)


def _print_startup(config: Config, readiness: dict[str, Any]) -> None:
    lines = [
        f"haai-skills serve: read-only Skills MCP service for {config.name}",
        f"  bundle    : {config.bundle_dir}",
        f"  endpoint  : {config.endpoint}  (Streamable HTTP)",
        f"  tools     : {', '.join(TOOL_NAMES)}",
        f"  state     : {readiness['published']} published skill(s); registry {readiness['registry']}",
        "  lock      : none held (each call takes the shared lock only while reading)",
    ]
    if readiness.get("missing_snapshots"):
        lines.append(
            f"  WARNING   : active snapshots missing or failing verification for {', '.join(readiness['missing_snapshots'])} "
            f"— those skills are not served; run 'haai-skills status'"
        )
    if config.server_host not in LOOPBACK_HOSTS:
        lines.append(
            "  WARNING   : binding to a non-loopback address — the PoC service has no "
            "authentication; expose it only on an approved, restricted network path"
        )
    lines.append("  stop      : Ctrl-C or SIGTERM (foreground process; no daemon)")
    for line in lines:
        print(line, flush=True)


def _run_streamable_http(server: Any, host: str, port: int) -> None:
    """Run FastMCP's Streamable HTTP app under uvicorn until shutdown, with
    the same bind-failure and SIGTERM handling as the verified RAG service."""

    import anyio
    import uvicorn

    async def _serve() -> None:
        uv_config = uvicorn.Config(server.streamable_http_app(), host=host, port=port, log_level="warning")
        uv_server = uvicorn.Server(uv_config)
        await uv_server.serve()
        if not uv_server.started:
            raise HaaiSkillsError(
                f"the MCP service could not bind {host}:{port} — the port is already in "
                f"use or binding was denied; choose another port (server.port or --port)"
            )

    def _term_to_interrupt(signum: int, frame: Any) -> None:
        raise KeyboardInterrupt

    previous_term_handler = None
    try:
        previous_term_handler = signal.signal(signal.SIGTERM, _term_to_interrupt)
        anyio.run(_serve)
    except SystemExit:
        raise HaaiSkillsError(
            f"the MCP service could not bind {host}:{port} — the port is already in use "
            f"or binding was denied; choose another port (server.port or --port)"
        ) from None
    finally:
        if previous_term_handler is not None:
            signal.signal(signal.SIGTERM, previous_term_handler)


def probe_service(config: Config, *, timeout: float = 3.0) -> str:
    """Bounded loopback observation for ``status``: perform a real MCP
    initialization and tool discovery against the configured endpoint and
    report only what was verified — never a liveness claim beyond that."""

    if config.server_host not in LOOPBACK_HOSTS:
        return f"not probed (configured bind {config.server_host} is not loopback)"
    url = config.endpoint
    expected = service_name(config)

    async def _probe() -> tuple[str, list[str]]:
        with anyio.fail_after(timeout):
            async with streamablehttp_client(url) as (read, write, _):
                async with ClientSession(read, write) as session:
                    init = await session.initialize()
                    tools = await session.list_tools()
                    return init.serverInfo.name, sorted(tool.name for tool in tools.tools)

    import anyio
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    try:
        name, tools = anyio.run(_probe)
    except Exception:
        return f"not reachable at {url} (no MCP responder within {timeout:g}s)"
    if name == expected and tools == sorted(TOOL_NAMES):
        return f"live at {url} (verified responder {name!r} with the four read-only tools)"
    return f"another responder at {url} ({name!r}) — not verified as this library's service"
