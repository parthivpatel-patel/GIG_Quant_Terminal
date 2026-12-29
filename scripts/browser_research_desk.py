"""Actual local Chromium flow: stored bars become a dataset, a screen is ranked, and the screen replays."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

from browser_stage_a_regressions import isolated_server
from playwright.sync_api import sync_playwright

BEGIN, SOURCE = datetime(2026, 1, 2, 20, tzinfo=UTC), "authored-research-bars"


def day(offset):
    return (BEGIN+timedelta(days=offset)).date().isoformat()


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
        desk = page.locator("#research-desk")

        def settled():
            page.wait_for_function("document.getElementById('research-desk').getAttribute('aria-busy')==='false'", timeout=180_000)
            return desk.inner_text()

        def press(selector):
            with page.expect_response(lambda response: response.url.endswith("/api/v1/workspace/research-desk"), timeout=180_000):
                page.locator(selector).first.click()
            return settled()

        def says(text):
            page.wait_for_function("text=>document.querySelector('#research-desk .desk-status').textContent.includes(text)", arg=text, timeout=180_000)
            return settled()

        rows = []
        for at in range(80):
            stamp = (BEGIN+timedelta(days=at)).isoformat()
            for place, name in enumerate(("AAA", "BBB")):
                price = (100+place*30)*math.exp(.001*at+.018*math.sin(at/(3.+place))+.007*math.cos(at*1.73+place))
                rows.append({"instrument_id": name, "timestamp": stamp, "available_at": stamp, "open": price, "high": price, "low": price, "close": price, "volume": 1000+7*at+place})
        response = context.request.post(f"{url}/api/v1/workspace/bars", data={"source": SOURCE, "classification": "SYNTHETIC", "corporate_action_policy": "RAW", "currency": "USD", "rows": rows})
        check("bars accepted", response.status == 200)
        page.goto(url + "/#research", wait_until="networkidle")
        check("an empty desk says so", "No screens are saved yet" in settled() and "could not be read" not in settled())
        page.locator("#research-source").select_option(index=1)
        page.locator("#research-names").fill("AAA, BBB")
        page.locator("#research-start").fill(day(0))
        page.locator("#research-end").fill(day(79))
        press("#research-prepare")
        check("stored bars become a dataset", "Dataset saved" in says("Dataset saved"))
        page.locator("#research-dataset").select_option(index=1)
        page.locator("#research-mode").select_option("momentum")
        press("#research-screen")
        shown = says("research buys")
        check("the screen is listed and labelled", desk.get_by_role("region", name="Screens", exact=True).locator("tbody tr").count() == 1 and "Labels" in shown)
        check("the ranked weights are drawn", desk.locator("section.desk-detail svg").count() >= 1)
        desk.screenshot(path=str(args.evidence_dir/"research-desk-screen.png"))
        press("#research-replay")
        check("the screen reproduces", "reproduces" in says("reproduces"))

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
            desk.screenshot(path=str(args.evidence_dir/f"research-desk-{theme}.png"))
        for width in (320, 375, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            check(f"{width}px no document overflow", page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            if width == 375:
                desk.screenshot(path=str(args.evidence_dir/"research-desk-phone.png"))
        page.goto(url + "/#markets")
        page.wait_for_function("document.getElementById('research-desk').classList.contains('hidden')")
        check("each desk stays in its own section", not desk.is_visible() and page.locator("#markets-desk").is_visible())
        check("no JavaScript exceptions", not errors)
        check("no external browser requests", not external)
        browser.close()
    report = {"checks": checks, "passed": sum(c["passed"] for c in checks), "failed": sum(not c["passed"] for c in checks),
              "chromium_version": version, "javascript_errors": errors, "external_requests": external,
              "classification": "SYNTHETIC_AUTHORED_RESEARCH_SCREEN_ONLY", "orders_submitted": 0, "formal_accessibility_certified": False}
    (args.evidence_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
