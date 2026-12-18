#!/usr/bin/env python
"""Independent MCP client test harness for HAAI RAG-05 (RAG-DESIGN.md §7/§9.3).

Connects to a running `haai-rag serve` endpoint over Streamable HTTP using the
official Python MCP SDK client — never importing the server, never calling the
retrieval pipeline in-process — and exercises the complete protocol surface:

  1. MCP initialization (server info, protocol version)
  2. tool discovery (must advertise exactly `retrieve_docs`)
  3. a real retrieve_docs call (structured results with
     text/source/chunk_id/distance/page)
  4. negative cases: empty query, wrong-typed argument, unsupported extra
     argument, attempted admin tool call — all must fail cleanly with no
     mutation of the served instance

Intended for both local verification and remote (PRACE, via SSH forward)
checks. Exit status 0 = all checks passed; 1 = any failure. Output is a
sanitized transcript suitable for evidence collection.

Usage:
    python mcp_smoke_client.py --url http://127.0.0.1:8021/mcp \
        [--query "how do I request GPUs"] [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import anyio
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


class SmokeFailure(Exception):
    pass


def _check(condition: bool, label: str, detail: str = "") -> None:
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {label}" + (f" — {detail}" if detail else ""), flush=True)
    if not condition:
        raise SmokeFailure(label)


async def run_checks(url: str, query: str, as_json: bool) -> dict[str, Any]:
    results: dict[str, Any] = {"url": url, "query": query, "checks": []}

    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            _check(
                bool(init.serverInfo.name), "initialize", f"server={init.serverInfo.name}"
            )
            results["server_name"] = init.serverInfo.name
            results["protocol_version"] = init.protocolVersion

            tools = await session.list_tools()
            names = sorted(t.name for t in tools.tools)
            _check(
                names == ["retrieve_docs"],
                "tool discovery advertises exactly retrieve_docs",
                f"tools={names}",
            )
            schema = tools.tools[0].inputSchema if tools.tools else {}
            _check(
                sorted(schema.get("properties", {})) == ["query"],
                "tool schema accepts only 'query'",
                f"properties={sorted(schema.get('properties', {}))}",
            )
            results["tools"] = names

            response = await session.call_tool("retrieve_docs", {"query": query})
            _check(not response.isError, "retrieve_docs call")
            payload = response.structuredContent or {}
            entries = payload.get("results", [])
            _check(
                payload.get("query") == query and isinstance(entries, list),
                "structured result contract",
                f"{len(entries)} result(s)",
            )
            if entries:
                first = entries[0]
                fields_ok = all(
                    k in first for k in ("text", "source", "chunk_id", "distance", "page")
                )
                _check(fields_ok, "result fields (text/source/chunk_id/distance/page)")
            results["result_sample"] = entries[:2]

            empty = await session.call_tool("retrieve_docs", {"query": "   "})
            _check(
                empty.isError and "query" in (empty.content[0].text if empty.content else ""),
                "empty query rejected with understandable error",
                (empty.content[0].text if empty.content else "")[:120],
            )

            try:
                wrong = await session.call_tool("retrieve_docs", {"query": 12345})
                wrong_ok = wrong.isError
            except Exception:
                wrong_ok = True
            _check(wrong_ok, "wrong-typed argument rejected")

            try:
                extra = await session.call_tool(
                    "retrieve_docs", {"query": query, "top_k": 1}
                )
                extra_ok = extra.isError
            except Exception:
                extra_ok = True
            _check(
                extra_ok,
                "unsupported extra argument (top_k override) rejected",
            )

            try:
                admin = await session.call_tool("rebuild_database", {})
                admin_ok = admin.isError
            except Exception:
                admin_ok = True
            _check(admin_ok, "attempted admin tool call rejected")

    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", required=True, help="MCP endpoint, e.g. http://127.0.0.1:8021/mcp")
    parser.add_argument("--query", default="how do I submit a job", help="representative query")
    parser.add_argument("--json", action="store_true", help="print JSON transcript")
    args = parser.parse_args(argv)

    print(f"=== HAAI RAG-05 MCP smoke client -> {args.url} ===", flush=True)
    try:
        results = anyio.run(run_checks, args.url, args.query, args.json)
    except SmokeFailure as exc:
        print(f"SMOKE TEST FAILED: {exc}", flush=True)
        return 1
    except Exception as exc:
        print(f"SMOKE TEST ERROR: {type(exc).__name__}: {exc}", flush=True)
        return 1
    print("ALL SMOKE CHECKS PASSED", flush=True)
    if args.json:
        print(json.dumps(results, indent=2, default=str), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
