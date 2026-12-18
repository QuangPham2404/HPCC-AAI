#!/usr/bin/env python3
import importlib.metadata as md
import json
import platform
import shutil
import sys
import tempfile

DIRECT_DEPENDENCIES = (
    "chromadb",
    "langchain-community",
    "langchain-text-splitters",
    "mcp",
)


def check_runtime():
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "system": platform.system(),
        "machine": platform.machine(),
        "in_virtual_env": sys.prefix != sys.base_prefix,
    }


def check_dependency_versions():
    return {name: md.version(name) for name in DIRECT_DEPENDENCIES}


def check_text_splitter():
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(chunk_size=40, chunk_overlap=0)
    chunks = splitter.split_text("alpha beta gamma delta epsilon zeta " * 8)
    return {
        "splitter": "RecursiveCharacterTextSplitter",
        "chunks": len(chunks),
        "max_chunk_chars": max(len(chunk) for chunk in chunks),
    }


def check_document_loaders():
    from langchain_community.document_loaders import TextLoader

    return {"module": "langchain_community.document_loaders", "loader": TextLoader.__name__}


def check_chromadb():
    import chromadb
    from chromadb.config import Settings

    temp_dir = tempfile.mkdtemp(prefix="haai-rag01-smoke-")
    try:
        client = chromadb.PersistentClient(
            path=temp_dir, settings=Settings(anonymized_telemetry=False)
        )
        heartbeat_ns = client.heartbeat()
        return {"version": chromadb.__version__, "heartbeat_ns": heartbeat_ns}
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def check_mcp_sdk():
    from mcp.server.fastmcp import FastMCP
    from mcp.types import LATEST_PROTOCOL_VERSION

    return {
        "server_class": FastMCP.__name__,
        "protocol_version": LATEST_PROTOCOL_VERSION,
    }


CHECKS = {
    "runtime": check_runtime,
    "dependency_versions": check_dependency_versions,
    "langchain_text_splitters": check_text_splitter,
    "langchain_community_document_loaders": check_document_loaders,
    "chromadb": check_chromadb,
    "mcp_sdk": check_mcp_sdk,
}


def main():
    results = {}
    failures = []
    for name, check in CHECKS.items():
        try:
            results[name] = {"status": "ok", "detail": check()}
        except Exception as exc:
            results[name] = {"status": "fail", "error": f"{type(exc).__name__}: {exc}"}
            failures.append(name)
    print(json.dumps(results, indent=2, sort_keys=True))
    if failures:
        print(f"SMOKE FAILED: {', '.join(failures)}", file=sys.stderr)
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
