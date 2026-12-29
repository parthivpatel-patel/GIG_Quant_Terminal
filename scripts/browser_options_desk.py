"""Actual local Chromium flow: a structure is searched for, built by hand, priced, saved, marked on later chains and closed."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from browser_stage_a_regressions import isolated_server
from playwright.sync_api import sync_playwright

from gig.options import black_scholes

BEGIN, EXPIRIES, STRIKES = datetime(2026, 3, 2, 20, tzinfo=UTC), (30, 90), tuple(range(80, 125, 5))


def authored_chain(day, spot, level):
    now, quotes = (BEGIN+timedelta(days=day)).isoformat(), []
    for days in EXPIRIES:
        for strike in STRIKES if days > day else ():
            for right in ("CALL", "PUT"):
                middle = float(black_scholes(spot, strike, .04, .01, level, (days-day)/365, right == "CALL")["price"])
                quotes.append({"contract_id": f"SYN-{days}-{strike}-{right}", "expiry": (BEGIN+timedelta(days=days)).isoformat(), "strike": strike, "right": right, "multiplier": 100,
                               "style": "EUROPEAN", "bid": round(max(middle-.03, 0.), 2), "ask": round(middle+.03, 2)+.01, "volume": 10, "open_interest": 10})
    return {"source": "authored-browser-chain", "classification": "SYNTHETIC", "feed": "AUTHORED_FIXTURE", "underlying_id": "SYN", "currency": "USD", "event_at": now, "acquired_at": now,
            "knowledge_at": now, "spot": spot, "spot_source_identity": "authored", "spot_event_at": now, "spot_knowledge_at": now, "quotes": quotes}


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
        desk = page.locator("#options-desk")

        def settled():
            page.wait_for_function("document.getElementById('options-desk').getAttribute('aria-busy')==='false'", timeout=120_000)
            return desk.inner_text()

        def press(selector):
            with page.expect_response(lambda response: response.url.endswith("/api/v1/workspace/options-desk"), timeout=120_000):
                page.locator(selector).first.click()
            return settled()

        def admit(*chain):
            response = context.request.post(f"{url}/api/v1/workspace/options-admit", data=authored_chain(*chain), timeout=120_000)
            check(f"chain for day {chain[0]} accepted", response.status == 200)

        def table(name):
            return desk.get_by_role("region", name=name, exact=True)

        page.goto(url + "/#options", wait_until="networkidle")
        check("an empty desk says so", "No option chains are stored yet" in settled() and page.locator("#options-mark-all").is_disabled())
        admit(0, 100., .25)
        press("#options-refresh")
        check("the newest chain is opened with both expiries", table("Option chain").locator("tbody tr").count() == len(STRIKES) and page.locator("#options-expiry option").count() == 2)
        check("nothing can be priced before a contract is chosen", page.locator("#options-price").is_disabled())

        press("#options-find")
        shown = desk.inner_text()
        check("a search fills the structure and prices it", "Found " in shown and page.locator(".desk-holding").count() >= 1 and page.locator("#options-save").is_visible())
        page.locator("#options-max_loss").fill("")
        before = len(posts)
        page.locator("#options-find").click()
        check("a search without a loss limit is refused before anything is sent", len(posts) == before)
        page.locator("#options-max_loss").fill("1000")
        desk.get_by_role("button", name="Clear", exact=True).click()

        desk.get_by_role("button", name="Buy one 100 call, 2026-04-01", exact=True).click()
        check("adding a contract keeps the keyboard place", page.evaluate("document.activeElement.id").startswith("options-buy-call-"))
        desk.get_by_role("button", name="Buy one 100 call, 2026-04-01", exact=True).click()
        desk.get_by_role("button", name="Sell one 110 call, 2026-04-01", exact=True).click()
        check("buying the same contract twice makes two", page.locator("#options-leg-0").input_value() == "2")
        page.locator("#options-leg-1").fill("0")
        before = len(posts)
        page.locator("#options-price").click()
        check("a leg of zero contracts is refused before anything is sent", len(posts) == before and page.evaluate("document.getElementById('options-leg-1').validity.customError"))
        page.locator("#options-leg-1").fill("-3")
        shown = press("#options-price")
        check("selling more calls than are bought is called unlimited", "Unlimited" in shown)
        page.locator("#options-leg-1").fill("-2")
        check("changing a leg hides the old result", page.locator("#options-save").count() == 0)
        shown = press("#options-price")
        check("the spread has limited loss, a chart and a table of moves", "Unlimited" not in shown and desk.locator(".desk-priced svg").count() == 1 and table("Profit after a move today").locator("tbody tr").count() == 7)
        desk.screenshot(path=str(args.evidence_dir/"options-desk-priced.png"))
        page.locator("#options-name").fill("Call spread")
        page.locator("#options-loss_limit").fill("150")
        press("#options-save")
        page.wait_for_function("document.querySelector('#options-desk .desk-status').textContent.startsWith('Saved Call spread')")
        check("a saved structure is listed and not marked yet", "Not marked" in table("Saved structures").inner_text() and "not marked yet" in settled())
        check("marking without a later chain says why", "No later chain is stored" in press("#options-mark"))

        admit(4, 103., .27)
        press("#options-mark")
        page.wait_for_function("document.querySelector('#options-desk .desk-status').textContent.startsWith('Marked')")
        shown = settled()
        check("a later chain gives a result and its sources", "a profit of" in shown and "Nothing you set asks for a review" in shown and table("Profit explained").locator("tbody tr").count() == 6)
        check("the same chain is not counted twice", "No newer chain is stored" in press("#options-mark"))
        admit(24, 95., .3)
        shown = press("#options-mark-all")
        check("every structure is marked in one request and the loser needs review", "1 marked, 1 to review" in shown and "Review" in table("Saved structures").inner_text())
        press(".desk-open")
        shown = settled()
        check("both reasons are stated and both marks are drawn", "past your limit" in shown and "days away" in shown and desk.locator(".desk-detail svg").count() == 2)

        press("#options-refresh")
        page.locator("#options-chain").select_option(index=2)
        press("#options-load")
        for theme in ("dark", "light"):
            press("#options-find")
            page.evaluate("theme=>document.documentElement.dataset.theme=theme", arg=theme)
            if args.axe:
                manifest = json.loads((args.axe.parent / "manifest.json").read_text())
                assert hashlib.sha256(args.axe.read_bytes()).hexdigest() == manifest["script_sha256"]
                page.add_script_tag(path=str(args.axe))
                result = page.evaluate("async()=>await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})")
                check(theme + " automated accessibility", not result["violations"])
                for item in result["violations"]:
                    print(theme, item["id"], [node["target"] for node in item["nodes"]][:5])
            desk.screenshot(path=str(args.evidence_dir/f"options-desk-{theme}.png"))
        for width in (320, 375, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            check(f"{width}px no document overflow", page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            if width == 375:
                desk.screenshot(path=str(args.evidence_dir/"options-desk-phone.png"))

        before = len(posts)
        page.locator("#options-close").click()
        check("closing asks first", len(posts) == before and page.evaluate("document.activeElement.id") == "options-confirm")
        page.get_by_role("button", name="Cancel", exact=True).click()
        page.reload(wait_until="networkidle")
        settled()
        check("saved structures survive a reload", table("Saved structures").locator("tbody tr").count() == 1)
        press(".desk-open")
        page.locator("#options-close").click()
        press("#options-confirm")
        check("a closed structure leaves the list", table("Saved structures").count() == 0 and "is closed" in settled())
        page.goto(url + "/#risk")
        page.wait_for_function("document.getElementById('options-desk').classList.contains('hidden')")
        check("each desk stays in its own section", not desk.is_visible() and page.locator("#risk-desk").is_visible())
        check("no JavaScript exceptions", not errors)
        check("no external browser requests", not external)
        browser.close()
    report = {"checks": checks, "passed": sum(c["passed"] for c in checks), "failed": sum(not c["passed"] for c in checks),
              "chromium_version": version, "javascript_errors": errors, "external_requests": external,
              "classification": "SYNTHETIC_AUTHORED_CHAINS_RESEARCH_ONLY", "orders_submitted": 0, "formal_accessibility_certified": False}
    (args.evidence_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
