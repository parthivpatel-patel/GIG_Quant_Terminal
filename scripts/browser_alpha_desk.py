"""Actual local Chromium flow: a study is started, decided, reviewed, traded in simulation and withdrawn from the alpha research desk."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from datetime import datetime, timedelta
from pathlib import Path

from browser_stage_a_regressions import isolated_server
from playwright.sync_api import sync_playwright

NAMES = [f"SYN{i}" for i in range(301, 313)]
SOURCE = "authored-desk"
START = datetime.fromisoformat("2024-01-02T21:00:00+00:00")


def authored_bars(days: int) -> list[dict]:
    """Twelve names, each giving back a share of its last five returns."""
    rng, moves, closes, bars = random.Random(3), [], [50.]*len(NAMES), []
    for day in range(days):
        moves.append([rng.gauss(0, .01)-(.15*sum(row[k] for row in moves[-5:]) if day > 5 else 0) for k in range(len(NAMES))])
        stamp = (START+timedelta(days=day)).isoformat()
        for k, name in enumerate(NAMES):
            closes[k] *= math.exp(moves[-1][k])
            bars.append({"instrument_id": name, "timestamp": stamp, "available_at": stamp, "open": closes[k], "high": closes[k],
                         "low": closes[k], "close": closes[k], "volume": rng.randrange(1_000_000, 2_000_000)})
    return bars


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
        context = browser.new_context(viewport={"width": 1600, "height": 1100}, reduced_motion="reduce")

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
        desk = page.locator("#alpha-desk")

        def settled():
            page.wait_for_function("document.getElementById('alpha-desk').getAttribute('aria-busy')==='false'", timeout=120_000)
            return desk.inner_text()

        def press(selector):
            with page.expect_response(lambda response: response.url.endswith("/api/v1/workspace/alpha-team"), timeout=120_000):
                page.locator(selector).click()
            return settled()

        def offered():
            return desk.locator("button[data-operation]").evaluate_all("nodes=>nodes.map(node=>node.dataset.operation)")

        def admit(action, body):
            response = context.request.post(f"{url}/api/v1/workspace/{action}", data=body)
            check(f"{action} admitted", response.status == 200)

        page.goto(url + "/#signals", wait_until="networkidle")
        check("an empty ledger says so and offers nothing to review", "No studies are saved yet" in settled() and page.locator("#desk-review-all").is_disabled())
        desk.locator(".desk-new summary").click()
        check("an empty archive is explained instead of asking for names", "No bars are stored yet" in desk.locator(".desk-new").inner_text() and page.locator("#desk-run").count() == 0)
        bars = authored_bars(520)
        for first in range(0, len(bars), 1500):
            admit("bars", {"source": SOURCE, "classification": "SYNTHETIC", "corporate_action_policy": "RAW", "currency": "USD", "rows": bars[first:first+1500]})
        known = (START-timedelta(days=1)).isoformat()
        admit("universe", {"universe_id": SOURCE, "source": SOURCE, "effective_at": known, "available_at": known,
                           "members": [{"instrument_id": n, "symbol": n, "calendar": "XNYS", "currency": "USD"} for n in NAMES]})

        with page.expect_response(lambda response: response.url.endswith("/api/v1/workspace/stored-data")):
            page.locator("#desk-refresh").click()
        settled()
        first, last = START.date().isoformat(), (START+timedelta(days=519)).date().isoformat()
        check("stored bars, universe and dates are offered", SOURCE in page.locator("#desk-stored option").inner_text() and page.locator("#desk-universe_id").input_value() == SOURCE
              and page.locator("#desk-start").input_value() == first and page.locator("#desk-end").input_value() == last)
        early, until = (START+timedelta(days=20)).date().isoformat(), (START+timedelta(days=400)).date().isoformat()
        page.locator("#desk-end").fill(early)
        shown = press("#desk-run")
        check("a refused study is explained and the form keeps its values", desk.locator(".desk-problem").count() == 1
              and page.locator("#desk-start").input_value() == first and page.locator("#desk-end").input_value() == early)
        page.locator("#desk-end").fill(until)
        shown = press("#desk-run")
        check("the study opens with every role's finding and waits for a person", desk.locator(".desk-findings li").count() == 7
              and "Waiting for approval" in desk.locator(".desk-scroll tbody").inner_text() and offered() == ["approve", "reject", "replay"])
        check("the proposed book is drawn", desk.locator(".desk-figures svg").count() == 1)
        check("the desk says what promotion does not do", "No order is prepared or sent" in shown)
        desk.screenshot(path=str(args.evidence_dir/"alpha-desk-study.png"))

        before = len(posts)
        page.locator("button[data-operation=approve]").click()
        check("a decision asks first, takes focus and sends nothing", len(posts) == before and page.evaluate("document.activeElement.id") == "desk-confirm")
        page.locator("#desk-note").fill("Browser check")
        shown = press("#desk-confirm")
        check("approval starts tracking and does not offer promotion", "now tracking" in shown and offered() == ["review", "simulate", "book", "replay", "rollback"])
        shown = press("button[data-operation=review]")
        check("later dates confirm the planted effect and promotion becomes available", "Confirmed" in desk.locator(".desk-scroll tbody").inner_text() and "promote" in offered()
              and "Later dates scored" in shown)
        shown = press("button[data-operation=simulate]")
        check("the simulated account is stated and drawn", "Account value" in shown and "Profit with free, instant trading" in shown
              and desk.locator(".desk-figures svg").count() == 1)
        desk.screenshot(path=str(args.evidence_dir/"alpha-desk-simulate.png"))
        page.locator("button[data-operation=promote]").click()
        press("#desk-confirm")
        check("the promoted study is the current signal", "Promoted" in desk.locator(".desk-scroll tbody").inner_text() and desk.locator(".desk-counts dd").last.inner_text() == "1")
        press("button[data-operation=book]")
        check("the current book is drawn", desk.locator(".desk-figures svg").count() == 1)
        shown = press("button[data-operation=replay]")
        check("the study replays from its pinned bars", "Reproduced from pinned inputs" in shown)
        shown = press("#desk-review-all")
        check("every tracked study is reviewed in one request", "1 reviewed, 0 not reviewed" in shown)

        for theme in ("dark", "light"):
            press(".desk-open")
            page.evaluate("theme=>document.documentElement.dataset.theme=theme", arg=theme)
            if args.axe:
                manifest = json.loads((args.axe.parent / "manifest.json").read_text())
                assert hashlib.sha256(args.axe.read_bytes()).hexdigest() == manifest["script_sha256"]
                page.add_script_tag(path=str(args.axe))
                result = page.evaluate("async()=>await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})")
                check(theme + " automated accessibility", not result["violations"])
            desk.screenshot(path=str(args.evidence_dir/f"alpha-desk-{theme}.png"))
        for width in (320, 375, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            check(f"{width}px no document overflow", page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
            if width == 375:
                desk.screenshot(path=str(args.evidence_dir/"alpha-desk-phone.png"))

        page.locator("button[data-operation=rollback]").click()
        press("#desk-confirm")
        check("a person can roll the signal back", "Rolled back" in desk.locator(".desk-scroll tbody").inner_text() and offered() == ["replay"])
        page.reload(wait_until="networkidle")
        check("the ledger survives a reload", "Rolled back" in settled())
        page.goto(url + "/#research")
        page.wait_for_function("document.getElementById('alpha-desk').classList.contains('hidden')")
        check("the desk stays out of the other sections", not desk.is_visible())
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
