"""Actual local Chromium flow: a fund is opened, funded, traded, valued, made official, reconciled and closed."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from browser_stage_a_regressions import isolated_server
from playwright.sync_api import sync_playwright

BEGIN, SOURCE = datetime(2026, 3, 2, 20, tzinfo=UTC), "authored-fund-bars"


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
        desk = page.locator("#fund-desk")

        def settled():
            page.wait_for_function("document.getElementById('fund-desk').getAttribute('aria-busy')==='false'", timeout=120_000)
            return desk.inner_text()

        def press(selector):
            with page.expect_response(lambda response: response.url.endswith("/api/v1/workspace/fund"), timeout=120_000):
                page.locator(selector).first.click()
            return settled()

        def bars(rows):
            lines = [{"instrument_id": name, "timestamp": (stamp := (BEGIN+timedelta(days=at)).isoformat()), "available_at": stamp, "open": close, "high": close, "low": close, "close": close, "volume": 1000} for name, at, close in rows]
            response = context.request.post(f"{url}/api/v1/workspace/bars", data={"source": SOURCE, "classification": "SYNTHETIC", "corporate_action_policy": "RAW", "currency": "USD", "rows": lines})
            check("bars accepted", response.status == 200)

        def table(name):
            return desk.get_by_role("region", name=name, exact=True)

        def says(text):
            page.wait_for_function("text=>document.querySelector('#fund-desk .desk-status').textContent.includes(text)", arg=text, timeout=60_000)
            return settled()

        def fill(**fields):
            for key, value in fields.items():
                page.locator(f"#fund-{key.replace('__', '-')}").fill(value)

        def record(kind, at, **fields):
            page.locator("#fund-kind").select_option(kind)
            fill(date=day(at), **{f"entry__{key}": value for key, value in fields.items()})
            press("#fund-record")

        bars([(name, at, price+step*at) for at in range(1, 13) for name, price, step in (("ABC", 50, .5), ("XYZ", 80, -.25))])
        page.goto(url + "/#portfolio", wait_until="networkidle")
        check("an empty desk says so", "No funds are open yet" in settled())
        desk.locator(".desk-new summary").click()
        fill(name="Alpha", management_fee="2", performance_fee="20", debit_rate="6", borrow_rate="3", max_gross="150", max_name="100", margin_long="50", margin_short="150")
        page.locator("#fund-stored").select_option(index=1)
        press("#fund-create")
        check("a new fund asks for its first contribution", "Alpha is open" in says("is open") and page.locator("#fund-strike").is_disabled() and page.locator("#fund-kind").input_value() == "CONTRIBUTE")
        record("CONTRIBUTE", 0, investor="Founder", amount="1,000,000")
        check("the waiting contribution is explained", "one waiting order" in says("Recorded one entry"))
        before = len(posts)
        page.locator("#fund-strike").click()
        check("making a NAV official asks first", len(posts) == before and page.evaluate("document.activeElement.id") == "fund-confirm")
        press("#fund-confirm")
        check("the first NAV issues units", "is official: 1,000,000" in says("is official") and "10,000" in table("Investors").inner_text())

        page.locator("#fund-kind").select_option("TRADE")
        check("each kind of entry has its own fields", page.locator("#fund-entry-quantity").is_visible() and page.locator("#fund-entry-investor").count() == 0)
        record("TRADE", 1, strategy="Core", instrument_id="ABC", quantity="12000", price="50.5", fee="12")
        says("Recorded one entry")
        desk.get_by_text("Paste several", exact=True).click()
        fill(paste=f"kind,date,strategy,instrument_id,currency,quantity,price,fee\nTRADE,{day(2)},Hedge,XYZ,USD,-4000,79.5,8\nTRADE,{day(3)},Core,ABC,USD,oops,1,0")
        press("#fund-paste-send")
        check("one bad line keeps the whole paste out and names the line", "Nothing was changed: entry 2" in says("Nothing was changed") and table("Entries").locator("tbody tr").count() == 2 and "oops" in page.locator("#fund-paste").input_value())
        fill(paste=f"kind,date,strategy,instrument_id,currency,quantity,price,fee\nTRADE,{day(2)},Hedge,XYZ,USD,-4000,79.5,8")
        press("#fund-paste-send")
        shown = says("Recorded one entry")
        profit = 12000*(56-50.5)-12+4000*(79.5-77)-8
        check("both strategies are valued at the newest close", f"On {day(12)} the fund is worth" in shown and f"{12000*5.5-12:,.0f}" in table("Strategies").inner_text() and f"{4000*2.5-8:,.0f}" in table("Strategies").inner_text())
        check("the unit price and profit by source are drawn", desk.locator(".desk-detail svg").count() == 2)
        check("limits and margin are measured", "Inside" in table("Limits").inner_text() and "Margin needed" in shown)
        record("RATE", 5, currency="EUR", rate="1.1")
        says("Recorded one entry")
        desk.get_by_role("button", name=f"Remove exchange rate of {day(5)}: EUR 1.1", exact=True).click()
        check("an open entry can be removed", "The entry is removed" in says("is removed") and table("Entries").locator("tbody tr").count() == 3)
        fill(value__date=day(10))
        press("#fund-value")
        page.locator("#fund-strike").click()
        press("#fund-confirm")
        shown = says("is official")
        check("fees are charged at the official NAV", table("Official NAVs").locator("tbody tr").count() == 2 and table("Entries").get_by_role("button").count() == 0 and "Management fees" not in table("Official NAVs").inner_text())
        record("TRADE", 9, strategy="Core", instrument_id="ABC", quantity="1", price="1", fee="0")
        check("a date before the official NAV is refused with the reason", "is closed by the official NAV" in says("Nothing was changed"))
        press("#fund-replay")
        check("official NAVs reproduce", "2 official NAVs reproduce exactly, and no price" in says("reproduce exactly"))
        desk.screenshot(path=str(args.evidence_dir/"fund-desk-valued.png"))

        desk.get_by_text("Compare with a broker or custodian statement", exact=True).click()
        fill(statement__positions="ABC, 12,000", statement__cash="USD, 1")
        press("#fund-compare")
        check("a line that cannot be read is explained", "lines differ" in says("differ"))
        fill(statement__positions="ABC, 11900\nXYZ, -4000")
        press("#fund-compare")
        says("2 of 3 lines differ")
        check("each difference is listed with its worth", table("Statement differences").locator("tbody tr").count() == 2 and "Breaks" in table("Funds").inner_text())
        record("TRADE", 12, strategy="Core", instrument_id="ABC", quantity="20000", price="56", fee="0")
        check("a breach and a margin call are stated", "over its limit on total exposure and largest name" in says("Recorded one entry") and "short of margin by" in settled())
        assert profit > 0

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
            desk.screenshot(path=str(args.evidence_dir/f"fund-desk-{theme}.png"))
        for width in (320, 375, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            check(f"{width}px no document overflow", page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            if width == 375:
                desk.screenshot(path=str(args.evidence_dir/"fund-desk-phone.png"))

        before = len(posts)
        page.locator("#fund-close").click()
        check("closing asks first", len(posts) == before and page.evaluate("document.activeElement.id") == "fund-confirm")
        page.get_by_role("button", name="Cancel", exact=True).click()
        page.reload(wait_until="networkidle")
        settled()
        press(".desk-open")
        page.wait_for_function("document.querySelector('#fund-desk .desk-verdict-line')")
        check("funds survive a reload", table("Official NAVs").locator("tbody tr").count() == 2)
        page.locator("#fund-close").click()
        press("#fund-confirm")
        check("a closed fund leaves the list", "is closed" in says("is closed") and table("Funds").count() == 0)
        page.goto(url + "/#risk")
        page.wait_for_function("document.getElementById('fund-desk').classList.contains('hidden')")
        check("each desk stays in its own section", not desk.is_visible() and page.locator("#risk-desk").is_visible())
        check("no JavaScript exceptions", not errors)
        check("no external browser requests", not external)
        browser.close()
    report = {"checks": checks, "passed": sum(c["passed"] for c in checks), "failed": sum(not c["passed"] for c in checks),
              "chromium_version": version, "javascript_errors": errors, "external_requests": external,
              "classification": "SYNTHETIC_AUTHORED_FUND_RESEARCH_ONLY", "orders_submitted": 0, "formal_accessibility_certified": False}
    (args.evidence_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
