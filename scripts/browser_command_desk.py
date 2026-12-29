"""Actual local Chromium flow: the command desk lists saved research and opens a desk."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from browser_stage_a_regressions import isolated_server
from playwright.sync_api import sync_playwright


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
        desk = page.locator("#command-desk")

        def settled():
            page.wait_for_function("document.getElementById('command-desk').getAttribute('aria-busy')==='false'", timeout=60_000)
            return desk.inner_text()

        page.goto(url + "/#command-center", wait_until="networkidle")
        shown = settled()
        check("the saved research is read", "Saved research read" in shown and "could not be read" not in shown)
        check("every desk is listed", desk.get_by_role("region", name="Saved desks", exact=True).locator("tbody tr").count() == 11 and "Markets" in shown and "Scores" in shown and "Execution" in shown)
        check("the broker stays disabled", "Disabled" in shown and "broker connectivity stays disabled" in shown)
        page.locator("#skip-link").evaluate("node => { node.style.visibility = 'hidden'; }")
        desk.screenshot(path=str(args.evidence_dir/"command-desk-empty.png"))
        desk.get_by_role("button", name="Markets", exact=True).click()
        page.wait_for_function("location.hash==='#markets' && document.getElementById('command-desk').classList.contains('hidden')")
        check("a desk row opens that section", page.locator("#markets-desk").is_visible() and not desk.is_visible())
        page.goto(url + "/#command-center")
        settled()
        with page.expect_response(lambda response: response.url.endswith("/api/v1/workspace/command-desk"), timeout=60_000):
            page.locator("#command-refresh").click()
        check("a refresh reads the saved research again", "Saved research read" in settled())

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
            desk.screenshot(path=str(args.evidence_dir/f"command-desk-{theme}.png"))
        for width in (320, 375, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            check(f"{width}px no document overflow", page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            if width == 375:
                desk.screenshot(path=str(args.evidence_dir/"command-desk-phone.png"))
        check("no JavaScript exceptions", not errors)
        check("no external browser requests", not external)
        browser.close()
    report = {"checks": checks, "passed": sum(c["passed"] for c in checks), "failed": sum(not c["passed"] for c in checks),
              "chromium_version": version, "javascript_errors": errors, "external_requests": external,
              "classification": "LOCAL_SAVED_RESEARCH_COUNTS_ONLY", "orders_submitted": 0, "formal_accessibility_certified": False}
    (args.evidence_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
