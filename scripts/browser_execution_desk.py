"""Actual local Chromium flow: orders are drafted from a saved book, planned, filled on later bars, compared and booked to a simulated fund."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

from browser_stage_a_regressions import isolated_server
from playwright.sync_api import sync_playwright

BEGIN, SOURCE = datetime(2026, 1, 5, 20, tzinfo=UTC), "authored-execution-bars"
DECISION, NAMES = 129, {"ABC": 50, "LMN": 30, "XYZ": 80}


def day(offset):
    return (BEGIN+timedelta(days=offset)).date().isoformat()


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
        desk = page.locator("#execution-desk")

        def settled():
            page.wait_for_function("document.getElementById('execution-desk').getAttribute('aria-busy')==='false'", timeout=120_000)
            return desk.inner_text()

        def press(selector):
            with page.expect_response(lambda response: response.url.endswith("/api/v1/workspace/execution-desk"), timeout=120_000):
                page.locator(selector).first.click()
            return settled()

        def send(action, **body):
            response = context.request.post(f"{url}/api/v1/workspace/{action}", data=body)
            check(f"{action} accepted", response.status == 200 and response.json()["state"] == "AVAILABLE")

        def bars(days):
            rows = []
            for at in days:
                stamp = (BEGIN+timedelta(days=at)).isoformat()
                for place, (name, base) in enumerate(NAMES.items()):
                    close = round(base*math.exp(.02*math.sin(1.7*at+place)+.012*math.sin(.31*at*(place+1))), 4)
                    rows.append({"instrument_id": name, "timestamp": stamp, "available_at": stamp, "open": round(close*.998, 4), "high": round(close*1.01, 4), "low": round(close*.99, 4), "close": close, "volume": 200_000})
            response = context.request.post(f"{url}/api/v1/workspace/bars", data={"source": SOURCE, "classification": "SYNTHETIC", "corporate_action_policy": "RAW", "currency": "USD", "rows": rows})
            check("bars accepted", response.status == 200)

        def table(name):
            return desk.get_by_role("region", name=name, exact=True)

        def says(text):
            page.wait_for_function("text=>document.querySelector('#execution-desk .desk-status').textContent.includes(text)", arg=text, timeout=60_000)
            return settled()

        def fill(**fields):
            for key, value in fields.items():
                page.locator(f"#execution-{key.replace('__', '-')}").fill(value)

        bars(range(DECISION+1))
        page.goto(url + "/#execution", wait_until="networkidle")
        check("an empty desk says so", "No programs are saved yet" in settled() and "could not be read" not in settled())
        send("book-risk", operation="save", name="Target", book={"source": SOURCE, "classification": "SYNTHETIC", "currency": "USD", "adjustment": "RAW", "history_days": 365, "cash": 1000,
                                                                   "holdings": [{"instrument_id": "ABC", "shares": 60_000}, {"instrument_id": "XYZ", "shares": -25_000}]})
        send("fund", operation="open", name="Alpha", source=SOURCE, classification="SYNTHETIC", terms={"base_currency": "USD"})
        send("fund", operation="record", name="Alpha", entries=[{"kind": "CONTRIBUTE", "date": day(100), "investor": "Founder", "amount": "10000000"}])
        send("fund", operation="strike", name="Alpha", date=day(100))
        send("fund", operation="record", name="Alpha", entries=[{"kind": "TRADE", "date": day(110), "strategy": "Core", "instrument_id": "LMN", "currency": "USD", "quantity": "3000", "price": "30"}])
        press("#execution-refresh")
        page.wait_for_load_state("networkidle")
        settled()

        desk.locator(".desk-new summary").click()
        check("own orders need no target fields", page.locator("#execution-book").count() == 0)
        page.locator("#execution-from").select_option("BOOK")
        page.locator("#execution-book").wait_for(state="visible")
        page.locator("#execution-book").select_option("Target")
        page.locator("#execution-draft-fund").select_option("Alpha")
        fill(cutoff=day(DECISION), draft__strategy="Core")
        press("#execution-draft")
        says("3 orders drafted")
        check("the draft is the book less what the fund holds", page.locator("#execution-orders").input_value().split("\n") == ["ABC, 60000", "LMN, -3000", "XYZ, -25000"] and page.locator("#execution-source").input_value() != "")
        fill(orders="ABC, 60,000", name="Rebalance")
        page.locator("#execution-preview").click()
        check("a line that cannot be read is explained and kept", "needs a name, whole shares without thousands separators" in says("needs a name") and page.locator("#execution-orders").input_value() == "ABC, 60,000")
        fill(orders="ABC, 60000\nQQQ, 10")
        press("#execution-preview")
        check("a plan that cannot be made says why", "no stored bars for QQQ" in says("No plan was made"))
        fill(orders="ABC, 60000\nLMN, -3000\nXYZ, -25000", days="6")
        press("#execution-preview")
        shown = says("This is a preview")
        check("the preview compares three schedules", table("Expected cost of each schedule").locator("tbody tr").count() == 3 and "The chosen schedule expects to cost" in shown and desk.locator(".desk-preview svg").count() == 1)
        check("a preview saves nothing", table("Programs").count() == 0)
        desk.screenshot(path=str(args.evidence_dir/"execution-desk-preview.png"))
        fill(days="5")
        check("changed terms remove the old preview", desk.locator(".desk-preview").count() == 0)
        press("#execution-start")
        check("a started program waits for the next day", "Its first fills are on the next stored day" in says("is planned from") and "Waiting" in table("Programs").inner_text() and page.locator("#execution-book-fills").count() == 0)
        press("#execution-advance")
        check("no new day is stated", "No complete new day is stored yet" in says("No complete new day"))
        bars(range(DECISION+1, DECISION+3))
        press("#execution-advance")
        says("2 new days worked")
        check("fills follow the decision", {row.split("\t")[0] for row in table("Fills").locator("tbody").inner_text().split("\n") if row.startswith("20")} <= {day(DECISION+1), day(DECISION+2)} and "Working" in table("Programs").inner_text())
        check("a fund holding the draft is suggested", page.locator("#execution-fund").input_value() == "Alpha" and page.locator("#execution-strategy").input_value() == "Core")
        press("#execution-book-fills")
        check("fills are booked once", "booked to Alpha" in says("booked to Alpha") and page.locator("#execution-book-fills").count() == 0 and table("Booked to funds").locator("tbody tr").count() == 1)
        bars(range(DECISION+3, DECISION+10))
        press("#execution-all")
        shown = says("3 days worked across 1 open programs")
        check("the finished program is measured", "Filled" in table("Programs").inner_text() and "standard deviations" in shown and page.locator("#execution-advance").is_disabled())
        check("the shortfall is drawn by cause", desk.locator("section.desk-detail svg").count() == 2 and "Market move" in desk.locator("section.desk-detail").inner_html())
        check("all three schedules are compared", table("Schedules compared").inner_text().count("100.00%") == 3)
        press("#execution-replay")
        check("the record reproduces", "Every fill and cost reproduces" in says("reproduces"))
        press("#execution-book-fills")
        says("booked to Alpha")
        value = context.request.post(f"{url}/api/v1/workspace/fund", data={"operation": "value", "name": "Alpha"}).json()["data"]["valuation"]
        check("the fund now holds the target", {row["instrument_id"]: int(row["quantity"]) for row in value["positions"] if row["quantity"] != "0"} == {"ABC": 60_000, "XYZ": -25_000})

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
            desk.screenshot(path=str(args.evidence_dir/f"execution-desk-{theme}.png"))
        for width in (320, 375, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            check(f"{width}px no document overflow", page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            if width == 375:
                desk.screenshot(path=str(args.evidence_dir/"execution-desk-phone.png"))

        page.reload(wait_until="networkidle")
        settled()
        press(".desk-open")
        page.wait_for_function("document.querySelector('#execution-desk .desk-verdict-line')")
        check("programs survive a reload", table("Booked to funds").locator("tbody tr").count() == 2)
        before = len(posts)
        page.locator("#execution-end").click()
        check("removing asks first", len(posts) == before and page.evaluate("document.activeElement.id") == "execution-confirm")
        press("#execution-confirm")
        check("a removed program leaves the list", "is off the list" in says("is off the list") and table("Programs").count() == 0)
        page.goto(url + "/#risk")
        page.wait_for_function("document.getElementById('execution-desk').classList.contains('hidden')")
        check("each desk stays in its own section", not desk.is_visible() and page.locator("#risk-desk").is_visible())
        check("no JavaScript exceptions", not errors)
        check("no external browser requests", not external)
        browser.close()
    report = {"checks": checks, "passed": sum(c["passed"] for c in checks), "failed": sum(not c["passed"] for c in checks),
              "chromium_version": version, "javascript_errors": errors, "external_requests": external,
              "classification": "SYNTHETIC_AUTHORED_EXECUTION_RESEARCH_ONLY", "orders_submitted": 0, "formal_accessibility_certified": False}
    (args.evidence_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
