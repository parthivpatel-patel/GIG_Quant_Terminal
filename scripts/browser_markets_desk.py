"""Actual local Chromium flow: closes are saved, a source is opened, and one name's path is drawn."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from browser_stage_a_regressions import isolated_server
from playwright.sync_api import sync_playwright

LINES = "\n".join([*(f"AAA, 2026-01-{day:02d}, {100+day}" for day in range(2, 12)),
                   *(f"BBB, 2026-01-{day:02d}, {80+day}" for day in range(2, 12))])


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
        desk = page.locator("#markets-desk")

        def settled():
            page.wait_for_function("document.getElementById('markets-desk').getAttribute('aria-busy')==='false'", timeout=60_000)
            return desk.inner_text()

        def press(selector):
            with page.expect_response(lambda response: response.url.endswith("/api/v1/workspace/markets-desk"), timeout=60_000):
                page.locator(selector).first.click()
            return settled()

        def says(text):
            page.wait_for_function("text=>document.querySelector('#markets-desk .desk-status').textContent.includes(text)", arg=text, timeout=60_000)
            return settled()

        page.goto(url + "/#markets", wait_until="networkidle")
        check("an empty desk says so", "No bars are stored yet" in settled() and "could not be read" not in settled())
        page.locator("#markets-source").fill("authored-market-bars")
        page.locator("#markets-lines").fill(LINES)
        press("#markets-admit")
        shown = says("bars saved")
        check("the saved source is listed", "20 bars saved" in shown and desk.get_by_role("region", name="Stored sources", exact=True).locator("tbody tr").count() == 1)
        check("the latest closes are shown", "Latest closes" in shown and "AAA" in shown and "BBB" in shown)
        check("one name's close path is drawn", desk.locator("section.desk-detail svg").count() >= 1)
        desk.screenshot(path=str(args.evidence_dir/"markets-desk-source.png"))
        page.locator("#markets-instrument").select_option("BBB")
        press("#markets-show")
        check("another name can be opened", "BBB" in says("names with a stored close"))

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
            desk.screenshot(path=str(args.evidence_dir/f"markets-desk-{theme}.png"))
        for width in (320, 375, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            check(f"{width}px no document overflow", page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            if width == 375:
                desk.screenshot(path=str(args.evidence_dir/"markets-desk-phone.png"))
        page.goto(url + "/#news")
        page.wait_for_function("document.getElementById('markets-desk').classList.contains('hidden')")
        check("each desk stays in its own section", not desk.is_visible() and page.locator("#news-desk").is_visible())
        check("no JavaScript exceptions", not errors)
        check("no external browser requests", not external)
        browser.close()
    report = {"checks": checks, "passed": sum(c["passed"] for c in checks), "failed": sum(not c["passed"] for c in checks),
              "chromium_version": version, "javascript_errors": errors, "external_requests": external,
              "classification": "SYNTHETIC_AUTHORED_BARS_ONLY", "orders_submitted": 0, "formal_accessibility_certified": False}
    (args.evidence_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
