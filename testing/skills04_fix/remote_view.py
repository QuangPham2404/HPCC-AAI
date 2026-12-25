#!/usr/bin/env python
"""Print what one MCP client sees of one skill (list/search/get/get-file).

Official SDK client only; never imports the server or the library core:

    remote_view.py <url> <skill> <search query> [expected_revision]
"""

from __future__ import annotations

import sys

import anyio
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main(url: str, name: str, query: str, expected: str | None) -> None:
    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            response = await session.call_tool("list_skills", {})
            if response.isError:
                print(f"  list   : REFUSED — {response.content[0].text}")
            else:
                listed = response.structuredContent["skills"]
                for skill in listed:
                    print(f"  list   : {skill['name']} @ {skill['revision'][:12]} — {skill['description']}")
                if not listed:
                    print("  list   : (nothing published)")
            response = await session.call_tool("search_skills", {"query": query})
            if response.isError:
                print(f"  search : REFUSED — {response.content[0].text}")
            else:
                print(f"  search : {query!r} -> {[m['name'] for m in response.structuredContent['matches']]}")
            base = {"name": name, **({"expected_revision": expected} if expected else {})}
            for tool, extra in (("get_skill", {}), ("get_skill_file", {"path": "references/checklist.md"})):
                response = await session.call_tool(tool, base | extra)
                if response.isError:
                    print(f"  {tool}: REFUSED — {response.content[0].text}")
                else:
                    data = response.structuredContent
                    print(f"  {tool}: revision {data['revision'][:12]}, last line {data['content'].strip().splitlines()[-1]!r}")


if __name__ == "__main__":
    anyio.run(main, *sys.argv[1:4], sys.argv[4] if len(sys.argv) > 4 else None)
