"""Actual local Chromium flow: a book is entered, measured, cut to its limits, checked on later bars, filled from a signal and closed."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import timedelta
from pathlib import Path

from browser_alpha_desk import NAMES, SOURCE, START, authored_bars
from browser_stage_a_regressions import isolated_server
from playwright.sync_api import sync_playwright

HELD = ((NAMES[0], 9000), (NAMES[4], 4000), (NAMES[7], -2500))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--axe", type=Path)
    parser.add_argument("--executable")
    args = parser.parse_args()
    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    checks, errors, external, posts = [], [], [], []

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
                if route.request.method == "POST":
                    posts.append(route.request.url)
                route.continue_()
            else:
                external.append(route.request.url)
                route.abort()

        context.route("**/*", restrict)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        desk = page.locator("#risk-desk")

        def settled():
            page.wait_for_function("document.getElementById('risk-desk').getAttribute('aria-busy')==='false'", timeout=120_000)
            return desk.inner_text()

        def press(selector):
            with page.expect_response(lambda response: response.url.endswith("/api/v1/workspace/book-risk"), timeout=120_000):
                page.locator(selector).first.click()
            return settled()

        def post(action, body):
            response = context.request.post(f"{url}/api/v1/workspace/{action}", data=body, timeout=120_000)
            check(f"{action} accepted", response.status == 200)
            return response.json()["data"]

        def admit(bars):
            for first in range(0, len(bars), 1500):
                post("bars", {"source": SOURCE, "classification": "SYNTHETIC", "corporate_action_policy": "RAW", "currency": "USD", "rows": bars[first:first+1500]})

        def table(name):
            return desk.get_by_role("region", name=name, exact=True)

        page.goto(url + "/#risk", wait_until="networkidle")
        check("an empty desk says so", "No books are saved yet" in settled() and page.locator("#risk-check-all").is_disabled())
        bars = authored_bars(520)
        split = 460*len(NAMES)
        admit(bars[:split])
        known = (START-timedelta(days=1)).isoformat()
        post("universe", {"universe_id": SOURCE, "source": SOURCE, "effective_at": known, "available_at": known,
                          "members": [{"instrument_id": n, "symbol": n, "calendar": "XNYS", "currency": "USD"} for n in NAMES]})
        with page.expect_response(lambda response: response.url.endswith("/api/v1/workspace/stored-data")):
            page.locator("#risk-refresh").click()
        settled()

        desk.locator(".desk-new summary").click()
        page.locator("#risk-name").fill("Core")
        page.locator("#risk-cash").fill("400000")
        for place, (name, shares) in enumerate(HELD):
            if place:
                page.locator("#risk-add").click()
                check(f"holding {place+1} takes focus", page.evaluate("document.activeElement.id") == f"risk-holding-{place}")
            page.locator(f"#risk-holding-{place}").fill(name)
            page.locator(f"#risk-shares-{place}").fill(str(shares))
        check("stored names are suggested", page.locator("#risk-names option").count() == len(NAMES))
        before = len(posts)
        page.locator("#risk-holding-2").fill("NOT-STORED")
        page.locator("#risk-save").click()
        check("a name without bars is refused before anything is sent", len(posts) == before and page.evaluate("document.getElementById('risk-holding-2').validity.customError"))
        page.locator("#risk-holding-2").fill(HELD[2][0])
        shown = press("#risk-save")
        page.wait_for_function("document.querySelector('#risk-desk .desk-verdict-line')")
        shown = settled()
        check("the book is saved, measured and has no limits yet", "Saved Core as revision 1" in shown and "No limits are set" in shown)
        check("every holding is explained", table("Positions").locator("tbody tr").count() == 3 and table("Track record").locator("tbody tr").count() == 2
              and table("Worst past windows").locator("tbody tr").count() == 3)
        check("the loss by position is drawn", desk.locator(".desk-figures svg").count() == 1)
        loss = float(table("Limits").locator("tbody tr").first.locator("td").first.inner_text().replace(",", ""))

        page.locator("#risk-edit").click()
        check("editing restores the book", page.locator("#risk-name").input_value() == "Core" and page.locator("#risk-cash").input_value() == "400000"
              and page.locator(".desk-holding").count() == 3)
        page.locator("#risk-loss_limit").fill(str(round(.6*loss)))
        page.locator("#risk-max_name").fill("60")
        press("#risk-save")
        page.wait_for_function("document.querySelector('#risk-use-cut')")
        shown = settled()
        check("the breach is stated in the table and the sentence", "It is over" in shown and "Over limits" in table("Saved books").inner_text())
        check("the smallest cut is listed", table("Smallest cut").locator("tbody tr").count() >= 1)
        desk.screenshot(path=str(args.evidence_dir/"risk-desk-over.png"))
        before = len(posts)
        page.locator("#risk-use-cut").click()
        check("loading the smaller book sends nothing and takes focus", len(posts) == before and page.evaluate("document.activeElement.id") == "risk-save")
        press("#risk-save")
        page.wait_for_function("document.querySelector('#risk-desk .desk-verdict-line')?.textContent.includes('inside every limit')")
        check("the smaller book is inside every limit", "Saved Core as revision 3" in settled() and "Inside limits" in table("Saved books").inner_text())
        shown = press("#risk-check")
        check("unchanged bars are not counted as another check", "have not changed since the last check" in shown)
        admit(bars[split:])
        press("#risk-check")
        page.wait_for_function("document.querySelector('#risk-desk .desk-status').textContent.startsWith('Checked with bars')")
        check("later bars add a check and the loss is drawn over time", desk.locator(".desk-figures svg").count() == 2)
        desk.screenshot(path=str(args.evidence_dir/"risk-desk-inside.png"))

        end = (START+timedelta(days=400)).isoformat()
        study = post("alpha-team", {"operation": "study", "settings": {"cost_bps": 5}, "request": {
            "source": SOURCE, "classification": "SYNTHETIC", "currency": "USD", "universe_id": SOURCE, "start": START.isoformat(), "end": end, "as_of": end, "adjustment": "RAW"}})
        post("alpha-team", {"operation": "approve", "study_id": study["study_id"]})
        with page.expect_response(lambda response: response.url.endswith("/api/v1/workspace/alpha-team")):
            page.locator("#risk-refresh").click()
        settled()
        if desk.locator("#risk-fill").count() == 0 or not page.locator("#risk-fill").is_visible():
            desk.locator(".desk-new summary").click()
        press("#risk-fill")
        filled = page.locator(".desk-holding").count()
        check("a tracked signal fills whole-share holdings", filled > 3 and "Filled" in desk.locator(".desk-status").inner_text())
        page.locator("#risk-name").fill("Signal")
        press("#risk-save")
        page.wait_for_function("document.querySelector('#risk-desk .desk-status').textContent.startsWith('Saved Signal')")
        check("the signal book is measured", table("Positions").locator("tbody tr").count() == filled)
        shown = press("#risk-check-all")
        check("every book is checked in one request and the later bars put the trimmed one back over", "2 measured, 1 over a limit" in shown)

        for theme in ("dark", "light"):
            press(".desk-open")
            desk.locator(".desk-new").evaluate("node=>{node.open=true}")
            page.evaluate("theme=>document.documentElement.dataset.theme=theme", arg=theme)
            if args.axe:
                manifest = json.loads((args.axe.parent / "manifest.json").read_text())
                assert hashlib.sha256(args.axe.read_bytes()).hexdigest() == manifest["script_sha256"]
                page.add_script_tag(path=str(args.axe))
                result = page.evaluate("async()=>await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})")
                check(theme + " automated accessibility", not result["violations"])
            desk.screenshot(path=str(args.evidence_dir/f"risk-desk-{theme}.png"))
        for width in (320, 375, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            check(f"{width}px no document overflow", page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            if width == 375:
                desk.screenshot(path=str(args.evidence_dir/"risk-desk-phone.png"))

        before = len(posts)
        page.locator("#risk-close").click()
        check("closing asks first", len(posts) == before and page.evaluate("document.activeElement.id") == "risk-confirm")
        press("#risk-confirm")
        check("a closed book leaves the list", table("Saved books").locator("tbody tr").count() == 1)
        page.reload(wait_until="networkidle")
        settled()
        check("saved books survive a reload", table("Saved books").locator("tbody tr").count() == 1)
        page.goto(url + "/#signals")
        page.wait_for_function("document.getElementById('risk-desk').classList.contains('hidden')")
        check("each desk stays in its own section", not desk.is_visible() and page.locator("#alpha-desk").is_visible())
        check("no JavaScript exceptions", not errors)
        check("no external browser requests", not external)
        browser.close()
    report = {"checks": checks, "passed": sum(c["passed"] for c in checks), "failed": sum(not c["passed"] for c in checks),
              "chromium_version": version, "javascript_errors": errors, "external_requests": external,
              "classification": "SYNTHETIC_AUTHORED_BARS_RESEARCH_ONLY", "orders_submitted": 0, "formal_accessibility_certified": False}
    (args.evidence_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
