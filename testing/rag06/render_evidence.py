#!/usr/bin/env python
"""Browser-rendering evidence for the RAG-06 dashboard (DB-AC1/DB-AC7).

Loads the dashboard in a real headless Chromium via Playwright, renders both
approved tabs, captures screenshots plus a sanitized report (page markers,
overall health, active alerts, knowledge counts, console errors). Point it
at any reachable dashboard URL — locally, or at an SSH-forwarded PRACE
login-pod dashboard through http://127.0.0.1:<port>.

This harness is deliberately NOT a dependency of the haai-rag package or its
test suite: run it with any interpreter that has Playwright installed, e.g.

    python render_evidence.py --url http://127.0.0.1:8500 \
        --out ../../testing/rag06/evidence --label local

Exit status: 0 = both tabs rendered with the expected content and no console
errors; 1 = rendering or content failure (details in the report).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="dashboard base URL")
    parser.add_argument("--out", required=True, help="output directory")
    parser.add_argument("--label", default="dashboard", help="evidence label")
    args = parser.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright is not installed in this interpreter", file=sys.stderr)
        return 1

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict = {
        "label": args.label,
        "url": args.url,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "console_errors": [],
        "steps": [],
    }

    def step(name: str, ok: bool, detail: str = "") -> bool:
        report["steps"].append({"step": name, "ok": ok, "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
        return ok

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on(
            "console",
            lambda message: report["console_errors"].append(message.text)
            if message.type == "error"
            else None,
        )
        page.on("pageerror", lambda error: report["console_errors"].append(str(error)))

        page.goto(args.url, wait_until="networkidle", timeout=30000)
        step("page loaded", True, page.title())

        page.wait_for_selector("#overall-badge", timeout=15000)
        page.wait_for_function(
            "() => document.getElementById('overall-badge').textContent !== 'unknown'",
            timeout=15000,
        )
        overall = page.locator("#overall-badge").inner_text()
        summary = page.locator("#overall-summary").inner_text()
        step("health summary rendered", True, f"overall={overall}")
        report["overall"] = overall
        report["overall_summary"] = summary

        instance = page.locator("#instance-name").inner_text()
        report["instance"] = instance
        step("instance identity rendered", True, instance)

        categories = page.locator("#alert-list .alert").count()
        report["alert_categories_rendered"] = categories
        step("seven-category panel rendered", categories == 7, f"{categories} categories")

        checks = page.locator("#checks-table tbody tr").count()
        report["check_rows"] = checks
        step("detailed checks rendered", checks >= 8, f"{checks} rows")

        generated = page.locator("#generated-at").inner_text()
        report["health_rendered_at"] = generated
        step("observation timestamp rendered", bool(generated), generated)

        health_shot = out_dir / f"{args.label}-health.png"
        page.screenshot(path=str(health_shot), full_page=True)
        step("System Health screenshot", health_shot.exists(), health_shot.name)

        page.click('button[data-tab="knowledge"]')
        page.wait_for_selector("#doc-table tbody tr", timeout=15000)
        page.wait_for_function(
            "() => document.getElementById('stat-docs').textContent !== '…'",
            timeout=15000,
        )
        docs = page.locator("#stat-docs").inner_text()
        chunks = page.locator("#stat-chunks").inner_text()
        report["manifest_documents"] = docs
        report["manifest_chunks"] = chunks
        step("Knowledge Base overview rendered", True, f"{docs} docs / {chunks} chunks")

        rows = page.locator("#doc-table tbody tr").count()
        report["document_rows"] = rows
        step("document inventory rendered", rows >= 1, f"{rows} rows")

        page.fill("#doc-search", "zzz-no-such-document")
        page.wait_for_timeout(300)
        filtered = page.locator("#doc-table tbody tr").inner_text()
        step("search filter works", "No matching documents" in filtered)
        page.fill("#doc-search", "")
        page.wait_for_timeout(300)

        page.select_option("#doc-status", "indexed")
        page.wait_for_timeout(300)
        page.select_option("#doc-status", "")
        page.wait_for_timeout(300)

        comp_rows = page.locator("#composition-body .comp-row").count()
        report["composition_rows"] = comp_rows
        step("composition rendered", comp_rows >= 1, f"{comp_rows} formats")

        config_rows = page.locator("#config-table tbody tr").count()
        report["config_rows"] = config_rows
        step("configuration overview rendered", config_rows >= 17, f"{config_rows} settings")

        first_doc = page.locator("#doc-table tbody tr").first
        first_doc.click()
        page.wait_for_timeout(300)
        chunk_ids = page.locator("#doc-details .chunk-ids span").count()
        report["chunk_ids_visible"] = chunk_ids
        step("document details show chunk identifiers", chunk_ids >= 1, f"{chunk_ids} ids")

        knowledge_shot = out_dir / f"{args.label}-knowledge.png"
        page.screenshot(path=str(knowledge_shot), full_page=True)
        step("Knowledge Base screenshot", knowledge_shot.exists(), knowledge_shot.name)

        browser.close()

    failures = [entry for entry in report["steps"] if not entry["ok"]]
    report["console_error_count"] = len(report["console_errors"])
    report["outcome"] = "pass" if not failures and not report["console_errors"] else "fail"
    report_path = out_dir / f"{args.label}-render-report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"report: {report_path}")
    if report["console_errors"]:
        print(f"console errors: {report['console_errors'][:5]}", file=sys.stderr)
    return 0 if report["outcome"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
