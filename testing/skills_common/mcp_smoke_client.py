#!/usr/bin/env python
"""Independent MCP client for the HAAI Skills Library (SKILLS-03).

Connects to a running ``haai-skills serve`` endpoint over Streamable HTTP
with the official Python MCP SDK client — never importing the server or the
library core — and exercises the complete consumer surface:

  1. MCP initialization (server identity, protocol version)
  2. tool discovery (exactly list_skills, search_skills, get_skill,
     get_skill_file; strict schemas)
  3. list_skills and search_skills (concise published metadata only)
  4. get_skill and get_skill_file for a selected skill (with an
     expected_revision check when the caller supplies one)
  5. negative cases: malformed requests, unknown skill, unsafe paths,
     maintainer tests, stale revision, extra arguments, administrative tool
     names — all rejected without exposing content or mutating anything

Exit status 0 = all checks passed; 1 = any failure. The transcript is
sanitized and suitable for evidence collection.

Usage:
    python mcp_smoke_client.py --url http://127.0.0.1:8011/mcp \
        [--name job-debugging] [--path references/checklist.md] [--query "failed job"] [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import anyio
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

EXPECTED_TOOLS = ["get_skill", "get_skill_file", "list_skills", "search_skills"]


class SmokeFailure(Exception):
    pass


def _check(condition: bool, label: str, detail: str = "") -> None:
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {label}" + (f" — {detail}" if detail else ""), flush=True)
    if not condition:
        raise SmokeFailure(label)


def _text(response) -> str:
    return response.content[0].text if response.content else ""


async def _expect_rejected(session: ClientSession, label: str, tool: str, arguments: dict[str, Any], fragment: str = "") -> None:
    try:
        response = await session.call_tool(tool, arguments)
        rejected = bool(response.isError)
        detail = _text(response)[:140]
    except Exception as exc:  # noqa: BLE001 - protocol-level rejections also count
        rejected = True
        detail = f"{type(exc).__name__}: {exc}"[:140]
    _check(rejected, label, detail)
    if fragment:
        _check(fragment in detail, f"{label} (message mentions {fragment!r})", detail)


async def run_checks(url: str, name: str | None, path: str | None, query: str) -> dict[str, Any]:
    results: dict[str, Any] = {"url": url, "checks": []}
    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            _check(bool(init.serverInfo.name), "initialize", f"server={init.serverInfo.name}")
            results["server_name"] = init.serverInfo.name
            results["protocol_version"] = init.protocolVersion

            tools = await session.list_tools()
            names = sorted(tool.name for tool in tools.tools)
            _check(names == EXPECTED_TOOLS, "tool discovery advertises exactly the four read-only tools", f"tools={names}")
            schemas = {tool.name: sorted(tool.inputSchema.get("properties", {})) for tool in tools.tools}
            _check(schemas.get("list_skills") == [], "list_skills schema takes no arguments")
            _check(schemas.get("search_skills") == ["query"], "search_skills schema accepts only 'query'")
            _check(schemas.get("get_skill") == ["expected_revision", "name"], "get_skill schema accepts name/expected_revision")
            _check(schemas.get("get_skill_file") == ["expected_revision", "name", "path"], "get_skill_file schema accepts name/path/expected_revision")
            results["tools"] = names

            listed = await session.call_tool("list_skills", {})
            _check(not listed.isError, "list_skills call", _text(listed)[:120])
            skills = (listed.structuredContent or {}).get("skills", [])
            _check(isinstance(skills, list), "list_skills structured result", f"{len(skills)} skill(s)")
            for skill in skills:
                _check("content" not in skill and "instructions" not in skill, f"list_skills metadata only ({skill.get('name')})")
                _check(bool(skill.get("revision")), f"list_skills includes revision ({skill.get('name')})")
            results["listed"] = skills

            searched = await session.call_tool("search_skills", {"query": query})
            _check(not searched.isError, "search_skills call", _text(searched)[:120])
            payload = searched.structuredContent or {}
            matches = payload.get("matches", [])
            _check(payload.get("query") == query and isinstance(matches, list), "search_skills structured result", f"{len(matches)} match(es)")
            for match in matches:
                _check(all(k in match for k in ("name", "description", "revision", "score")), f"search match fields ({match.get('name')})")
            results["search_matches"] = [m.get("name") for m in matches]
            no_match = await session.call_tool("search_skills", {"query": "zzzqxvnothere"})
            no_match_payload = no_match.structuredContent or {}
            _check(no_match_payload.get("matches") == [] and no_match_payload.get("truncated") is False, "no-match search returns an explicit empty result")

            target = name or (skills[0]["name"] if skills else None)
            if target is None:
                _check(False, "a published skill is required for retrieval checks")
            document = await session.call_tool("get_skill", {"name": target})
            _check(not document.isError, f"get_skill({target})", _text(document)[:120])
            doc_payload = document.structuredContent or {}
            _check(doc_payload.get("name") == target and "content" in doc_payload and "revision" in doc_payload, "get_skill returns name/revision/content")
            _check(doc_payload.get("content", "").startswith("---"), "get_skill content is the SKILL.md snapshot")
            revision = doc_payload.get("revision")
            results["retrieved"] = {"name": target, "revision": revision}

            file_path = path or "references/checklist.md"
            file_response = await session.call_tool("get_skill_file", {"name": target, "path": file_path, "expected_revision": revision})
            _check(not file_response.isError, f"get_skill_file({target}, {file_path})", _text(file_response)[:140])
            file_payload = file_response.structuredContent or {}
            _check(file_payload.get("path") == file_path and file_payload.get("revision") == revision and "content" in file_payload, "get_skill_file returns path/revision/content")
            results["retrieved_file"] = file_path

            await _expect_rejected(session, "stale expected_revision rejected", "get_skill", {"name": target, "expected_revision": "0" * 64}, "stale")
            await _expect_rejected(session, "unknown skill rejected", "get_skill", {"name": "does-not-exist"})
            await _expect_rejected(session, "empty search query rejected", "search_skills", {"query": "   "})
            await _expect_rejected(session, "path traversal rejected", "get_skill_file", {"name": target, "path": "../../etc/passwd"})
            await _expect_rejected(session, "absolute path rejected", "get_skill_file", {"name": target, "path": "/etc/passwd"})
            await _expect_rejected(session, "maintainer tests not served", "get_skill_file", {"name": target, "path": "tests/test_x.py"}, "tests")
            await _expect_rejected(session, "registry file not served", "get_skill_file", {"name": target, "path": "registry.json"})
            await _expect_rejected(session, "wrong-typed argument rejected", "get_skill", {"name": 12345})
            await _expect_rejected(session, "unsupported extra argument rejected", "list_skills", {"include_unpublished": True})
            await _expect_rejected(session, "administrative tool name rejected", "publish_skill", {"name": target})
            await _expect_rejected(session, "execution tool name rejected", "run_script", {"name": target})
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", required=True, help="MCP endpoint, e.g. http://127.0.0.1:8011/mcp")
    parser.add_argument("--name", default=None, help="published skill to retrieve (default: the first listed)")
    parser.add_argument("--path", default=None, help="supporting file to retrieve (default: references/checklist.md)")
    parser.add_argument("--query", default="failed job", help="representative search query")
    parser.add_argument("--json", action="store_true", help="print JSON transcript")
    args = parser.parse_args(argv)

    print(f"=== HAAI Skills MCP smoke client -> {args.url} ===", flush=True)
    try:
        results = anyio.run(run_checks, args.url, args.name, args.path, args.query)
    except SmokeFailure as exc:
        print(f"SMOKE TEST FAILED: {exc}", flush=True)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"SMOKE TEST ERROR: {type(exc).__name__}: {exc}", flush=True)
        return 1
    print("ALL SMOKE CHECKS PASSED", flush=True)
    if args.json:
        print(json.dumps(results, indent=2, default=str), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
