"""Actual local Chromium flow: authored text is admitted, searched, answered, cited and briefed."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from browser_stage_a_regressions import isolated_server
from playwright.sync_api import sync_playwright

TEXT = "\n".join(["Northwind Synthetic Co", "Item | FY2024", "Revenue | 1,125", "Net income | 80", "In millions of USD"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--axe", type=Path)
    parser.add_argument("--executable")
    args = parser.parse_args()
    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    checks, errors, external = [], [], []

    def check(name, value):
        checks.append({"name": name, "passed": bool(value)})

    with isolated_server(args.evidence_dir) as url, sync_playwright() as pw:
        options = {"headless": True, "args": ["--no-sandbox"]}
        if args.executable:
            options["executable_path"] = args.executable
        browser = pw.chromium.launch(**options)
        version = browser.version
        context = browser.new_context(viewport={"width": 1600, "height": 1200}, reduced_motion="reduce")

        def restrict(route):
            if route.request.url.startswith(url + "/"):
                route.continue_()
            else:
                external.append(route.request.url)
                route.abort()

        context.route("**/*", restrict)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        desk = page.locator("#news-desk")

        def settled():
            page.wait_for_function("document.getElementById('news-desk').getAttribute('aria-busy')==='false'", timeout=60_000)
            return desk.inner_text()

        def press(selector):
            with page.expect_response(lambda response: response.url.endswith("/api/v1/workspace/news-desk"), timeout=60_000):
                page.locator(selector).first.click()
            return settled()

        def says(text):
            page.wait_for_function("text=>document.querySelector('#news-desk .desk-status').textContent.includes(text)", arg=text, timeout=60_000)
            return settled()

        page.goto(url + "/#news", wait_until="networkidle")
        check("an empty desk says so", "No documents are admitted yet" in settled() and "could not be read" not in settled())
        page.locator("#news-title").fill("Northwind note")
        page.locator("#news-text").fill(TEXT)
        press("#news-admit")
        check("the document is listed", "Saved Northwind note" in says("Saved") and desk.get_by_role("region", name="Documents", exact=True).locator("tbody tr").count() == 1)
        page.locator("#news-query").fill("Revenue")
        press("#news-search")
        check("the search returns a cited passage", "cited passages" in says("cited passages") and "Revenue" in desk.inner_text())
        press("#news-answer")
        check("the answer is an extracted passage", "Revenue" in says("cited passages"))
        press("#news-verify")
        check("the citation matches the saved bytes", "matches the saved source bytes" in says("matches the saved source bytes"))
        page.locator("#news-company").fill("Northwind Synthetic Co")
        press("#news-brief")
        shown = says("Brief for")
        check("the company brief shows the statement row", "Brief for Northwind" in shown and "revenue" in shown.lower())
        desk.screenshot(path=str(args.evidence_dir/"news-desk-brief.png"))
        press("#news-reference")
        check("the Treasury document is admitted", "Treasury document is admitted" in says("Treasury document is admitted"))

        for theme in ("dark", "light"):
            page.evaluate("theme=>document.documentElement.dataset.theme=theme", arg=theme)
            if args.axe:
                manifest = json.loads((args.axe.parent / "manifest.json").read_text())
                assert hashlib.sha256(args.axe.read_bytes()).hexdigest() == manifest["script_sha256"]
                page.add_script_tag(path=str(args.axe))
                result = page.evaluate("async()=>await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})")
                check(theme + " automated accessibility", not result["violations"])
                for item in result["violations"]:
                    print(theme, item["id"], [node["target"] for node in item["nodes"]][:5])
            desk.screenshot(path=str(args.evidence_dir/f"news-desk-{theme}.png"))
        for width in (320, 375, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            check(f"{width}px no document overflow", page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            if width == 375:
                desk.screenshot(path=str(args.evidence_dir/"news-desk-phone.png"))
        page.goto(url + "/#models")
        page.wait_for_function("document.getElementById('news-desk').classList.contains('hidden')")
        check("each desk stays in its own section", not desk.is_visible() and page.locator("#models-desk").is_visible())
        check("no JavaScript exceptions", not errors)
        check("no external browser requests", not external)
        browser.close()
    report = {"checks": checks, "passed": sum(c["passed"] for c in checks), "failed": sum(not c["passed"] for c in checks),
              "chromium_version": version, "javascript_errors": errors, "external_requests": external,
              "classification": "SYNTHETIC_AUTHORED_FINANCIAL_DOCUMENTS_ONLY", "orders_submitted": 0, "formal_accessibility_certified": False}
    (args.evidence_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
