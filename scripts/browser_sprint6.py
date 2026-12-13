"""Real Chromium persisted funded accounting/economics/microstructure analyst workflow, using authored data.

All HTTP writes are explicit browser actions against an isolated loopback service.
No external page requests, accounts, credentials, or brokerage operations are used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from browser_stage_a_regressions import isolated_server
from browser_terminal_check import CONTRAST_JS, ROOT, wait_ready
from playwright.sync_api import sync_playwright


def check_daily_tail(browser, output, check, errors):
    with isolated_server(output / "daily-tail") as url:
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
        start = datetime(2026, 1, 1, 16, tzinfo=UTC)

        def submit(operation, stamp, **values):
            response = context.request.post(url+"/api/v1/workspace/funded-account", data={
                "operation": operation, "now": stamp.isoformat(), **values})
            if not response.ok or response.json()["state"] != "AVAILABLE":
                raise AssertionError(f"Funded daily history fixture failed at {operation}")

        submit("initialize", start, initial_cash="1000")
        submit("register", start, instruments=[{"instrument_id": "SYN101", "kind": "EQUITY", "currency": "USD", "multiplier": 1}])
        submit("reserve", start, client_id="daily-equity", instrument_id="SYN101", side="buy", quantity="1",
               limit_price="100", price_asof=start.isoformat(), fee_budget="0")
        submit("dispatch", start)
        submit("event", start, event={"event_id": "daily-fill", "client_id": "daily-equity", "kind": "FILL",
                                    "occurred_at": start.isoformat(), "quantity": "1", "price": "100", "fee": "0"})
        for day in range(21):
            stamp = start + timedelta(days=day)
            marks = {"SYN101": {"price": "80" if day == 20 else "100", "as_of": stamp.isoformat()}}
            submit("mark", stamp, marks=marks, max_age_seconds=60)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url+"/#risk", wait_until="networkidle")
        page.wait_for_function("!document.getElementById('refresh').disabled")
        page.locator("#analytics-kind").select_option("workspace-funded-risk")
        payload = json.loads(page.locator("#analytics-input").input_value())
        payload.update(now=stamp.isoformat(), marks=marks, options_run_ids=[], scenarios=[
            {"name": "authored-equity", "spot_shocks": {"SYN101": -.1}, "vol_shocks": {}, "elapsed_days": 0}])
        page.locator("#analytics-input").fill(json.dumps(payload))
        with page.expect_response(lambda r: r.url.endswith("/api/v1/workspace/funded-risk")) as reply:
            page.locator("#run-analysis").click()
        data = reply.value.json()["data"]
        risk = data["historical_var_es"]
        check("20 simulated daily returns with one two-percent loss", risk["observations"] == 20
              and risk["var"] == .02 and abs(risk["es"]-.02) < 1e-14 and not data["trading_approved"])
        summary = page.locator("#analysis-summary")
        summary.get_by_text("Historical 99% VaR", exact=True).wait_for()
        check("worst simulated period and evidence limitation visible", "2026-01-20 → 2026-01-21" in summary.inner_text()
              and "worst observed daily return" in summary.inner_text())
        summary.screenshot(path=str(output / "funded-historical-tail.png"))
        page.locator("#analytics-kind").select_option("workspace-funded-loss-screen")
        request = json.loads(page.locator("#analytics-input").input_value())
        check("daily loss screen bound to selected report", request["report_id"] == data["report_id"])
        request["loss_target_usd"] = 20
        page.locator("#analytics-input").fill(json.dumps(request))
        with page.expect_response(lambda r: r.url.endswith("/api/v1/workspace/funded-loss-screen")) as reply:
            page.locator("#run-analysis").click()
        windows = reply.value.json()["data"]["nav_history"]
        summary.get_by_text("Worst endpoint loss", exact=True).wait_for()
        check("five day loss windows remain distinct from scenario matches",
              windows["target_hits"] == 1 and windows["window_count"] == 16
              and windows["worst_loss_usd"] == 20 and windows["breach_probability"] is None
              and "1 of 16 windows" in summary.inner_text() and "Windows overlap" in summary.inner_text()
              and "Recovery unobserved by cutoff" in summary.inner_text())
        summary.screenshot(path=str(output / "horizon-loss.png"))
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--axe", type=Path)
    parser.add_argument("--executable")
    parser.add_argument("--skip-funded-risk", action="store_true", help="Verify other workstreams while the funded-risk backend is unavailable; reports this exclusion explicitly.")
    args = parser.parse_args()
    output = args.evidence_dir.absolute()
    output.mkdir(parents=True, exist_ok=True)
    checks, errors, accessibility, responses = [], [], [], {}
    report = {"runner": "real-playwright-chromium", "checks": checks, "javascript_errors": errors,
              "accessibility": accessibility, "broker_connections": 0, "public_deployment": False,
              "input_classification": "AUTHORED_SYNTHETIC_AND_MODELED_FIXTURES",
              "formal_accessibility_certification": False}
    report["funded_risk_workflow"] = "SKIPPED_BY_ARGUMENT" if args.skip_funded_risk else "INCLUDED"
    if args.axe:
        manifest = json.loads((args.axe.parent / "manifest.json").read_text())
        assert hashlib.sha256(args.axe.read_bytes()).hexdigest() == manifest["script_sha256"]
        report["axe_asset"] = manifest

    def check(name, condition, detail=None):
        checks.append({"name": name, "passed": bool(condition), "detail": detail})

    with tempfile.TemporaryDirectory(prefix="gig-sprint6-browser-") as temporary:
        directory = Path(temporary)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        env = {key: value for key, value in os.environ.items()
               if not any(word in key for word in ("ALPACA", "FINNHUB", "FRED_API", "FINBERT_MODEL_DIR"))}
        env.update(PYTHONPATH=str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", ""),
                   GIG_BROKER_CONNECTIVITY_ENABLED="false", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
        code = ("import uvicorn;from pathlib import Path;from gig.service.app import create_app;"
                f"uvicorn.run(create_app(state_dir=Path({str(directory / 'state')!r})),host='127.0.0.1',port={port},log_level='warning')")
        with (output / "server.txt").open("w") as log:
            server = subprocess.Popen([sys.executable, "-c", code], env=env, cwd=directory,
                                      stdout=log, stderr=subprocess.STDOUT)
            try:
                wait_ready(url, server)
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(headless=True, args=["--no-sandbox"], env=env, executable_path=args.executable)
                    report["chromium_version"] = browser.version
                    context = browser.new_context(viewport={"width": 1440, "height": 1100}, reduced_motion="reduce")
                    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
                    page = context.new_page()
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(url + "/#research", wait_until="networkidle")
                    ready = "!document.getElementById('refresh').disabled"
                    page.wait_for_function(ready)

                    def action(kind, endpoint=None, *, expect="AVAILABLE", change=None, status=200):
                        endpoint = endpoint or kind
                        page.locator("#analytics-kind").select_option("workspace-" + kind)
                        if change:
                            payload = json.loads(page.locator("#analytics-input").input_value())
                            payload.update(change)
                            page.locator("#analytics-input").fill(json.dumps(payload))
                        with page.expect_response(lambda r: r.url.endswith("/api/v1/workspace/" + endpoint)) as exchange:
                            page.locator("#run-analysis").click()
                        page.wait_for_function("!document.getElementById('run-analysis').disabled")
                        response = exchange.value.json()
                        responses[kind] = response
                        check(kind + " explicit Chromium submission", exchange.value.status == status and response["state"] == expect,
                              {"status": exchange.value.status, "state": response["state"]})
                        if exchange.value.status != status or response["state"] != expect:
                            raise AssertionError("Unexpected analyst action state: " + kind)
                        return response

                    legacy_url = url + "/api/v1/terminal/execution?mode=local&engine=execution-engine&as_of=2026-12-02T15%3A49%3A00Z&max_age_seconds=3600"
                    legacy_before = context.request.get(legacy_url).json()
                    check("new funded view starts unavailable", context.request.get(url + "/api/v1/terminal/portfolio?engine=funded-account&mode=local").json()["state"] == "UNAVAILABLE")
                    action("pipeline-bars", "bars")
                    action("pipeline-universe", "universe")
                    action("research-dataset")
                    action("research-model")
                    economics = action("economic-research")
                    check("economic report replays exact saved research", economics == action("economic-replay"))
                    check("economic diagnostics never claim validated profit", economics["data"]["economically_validated"] is False and economics["data"]["production_suitable"] is False)
                    check("economic cost family retains all explicit combinations", len(economics["data"]["rows"]) == 4 and economics["data"]["family"]["declared_trials"] == 4)
                    action("microstructure-admit")
                    passive = action("passive-queue", "microstructure-research")
                    queue = passive["data"]["passive_queue"]
                    check("queue scenarios compare print pressure without claiming execution",
                          [r["modeled_units"] for r in queue["scenarios"]] == [1, 0, 0]
                          and queue["stop"] == "LEVEL_EXIT" and queue["execution_probability"] is None
                          and "Passive queue sensitivity" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "passive-queue.png"))
                    check("passive queue evidence replays", passive == action("microstructure-replay"))
                    micro = action("microstructure-research")
                    check("microstructure replay retains immutable event and research identity", micro == action("microstructure-replay"))
                    check("actual admitted prints retain SYNTHETIC provenance", micro["data"]["input_classification"] == "SYNTHETIC" and micro["data"]["metrics"]["prints"] == 12)
                    check("print capacity is not represented as executable liquidity", micro["data"]["capacity"]["executable_capacity"]["state"] == "UNKNOWN")
                    action("route-second-book", "microstructure-admit")
                    routed = action("route-simulate", "microstructure-research")
                    route = routed["data"]
                    check("fees reverse synthetic top-of-book priority and allocate only displayed units",
                          [r["proposed_units"] for r in route["venues"]] == [27, 5]
                          and route["orders_submitted"] == 0 and not route["trading_approved"]
                          and "Offline venue comparison" in page.locator("#analysis-summary").inner_text()
                          and "-3210.317 USD" in page.locator("#analysis-summary").inner_text())
                    check("venue stress reuses the fee-ranked books under whole-unit caps",
                          route["stress"]["venue_cap_units"] == 19 and len(route["stress"]["outages"]) == 2
                          and route["stress"]["all_venues"]["legs"][0]["units"] == 19
                          and "Worst single exclusion" in page.locator("#analysis-summary").inner_text()
                          and "disadvantage on matched units" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "synthetic-route.png"))
                    check("saved route replays with pinned source quotes", routed == action("route-replay", "microstructure-replay"))
                    action("options-admit")
                    action("options-research")
                    initialized = action("funded-initialize", "funded-account")
                    check("initial simulated cash is exact", Decimal(initialized["data"]["account"]["cash"]) == Decimal("100000"))
                    action("funded-register", "funded-account")
                    terms = {"instrument_id": "AUTHORED-WTI-OPTION", "kind": "OPTION", "currency": "USD", "multiplier": 100,
                             "underlying_id": "CFTC:067651:DISAGG:FUTURES_ONLY", "expiry": "2026-12-02T15:49:00Z",
                             "strike": "100", "right": "CALL", "style": "EUROPEAN", "settlement": "CASH"}
                    rejected = action("funded-register", "funded-account", change={"instruments": [terms]}, expect="ERROR", status=422)
                    check("CFTC positioning series rejected as a simulated option underlying", rejected["data"] is None)

                    reserved = action("funded-reserve", "funded-account")
                    check("premium multiplier and fee budget are reserved before execution", Decimal(reserved["data"]["account"]["reserved_cash"]) == Decimal("602"))
                    ack = action("funded-dispatch", "funded-account")
                    check("funded acknowledgement is not a fill", ack["data"]["account"]["effective_positions"] == {} and Decimal(ack["data"]["account"]["cash"]) == Decimal("100000"))
                    first = action("funded-fill", "funded-account")
                    check("partial option fill debits multiplier premium plus fee", Decimal(first["data"]["account"]["cash"]) == Decimal("99707.4503"))
                    check("remaining intention keeps exact cash reservation", Decimal(first["data"]["account"]["reserved_cash"]) == Decimal("301.9"))
                    check("duplicate fill request returns its original snapshot", first == action("funded-fill", "funded-account"))
                    second_event = {"event_id": "authored-funded-fill-2", "client_id": "authored-funded-put-1", "kind": "FILL", "occurred_at": "2026-11-02T15:49:00Z", "quantity": "1", "price": "2.924497", "fee": "0.10"}
                    second = action("funded-fill", "funded-account", change={"event": second_event})
                    check("full fill releases remaining reservation", Decimal(second["data"]["account"]["reserved_cash"]) == 0)
                    marked = action("funded-mark", "funded-account")
                    check("funded positions reconcile cash NAV and fee expense", Decimal(marked["data"]["account"]["nav"]) == Decimal("99999.80") and Decimal(marked["data"]["account"]["cash"]) == Decimal("99414.9006"))
                    check("funding scope does not imply certification", marked["data"]["account"]["fully_funded_certified"] is False)
                    risk = None
                    if not args.skip_funded_risk:
                        risk = action("funded-risk")
                        check("funded risk replays exact saved actual-position evidence", risk == action("funded-risk-replay"))
                        summary = page.locator("#analysis-summary")
                        check("two option premiums reconcile exactly through multiplier and saved replay",
                              risk["data"]["notional_fractions_usd"]["max_gross_notional"] == "2924497/5000"
                              and "2924497/5000 USD" in summary.inner_text()
                              and "584.8994 / 100,000 limit" in summary.inner_text()
                              and "584.8994 / 50,000 limit" in summary.inner_text()
                              and "10,480.042903 / 100,000 limit" in summary.inner_text()
                              and "Option delta uses the declared model estimate" in summary.inner_text())
                        summary.screenshot(path=str(output / "notional-budgets.png"))
                        check("missing daily NAV evidence is visible with its reason",
                              "Historical VaR / ES" in page.locator("#analysis-summary").inner_text()
                              and risk["data"]["historical_var_es"]["reason"].replace("_", " ") in page.locator("#analysis-summary").inner_text())
                        screen = action("funded-loss-screen")["data"]
                        check("loss screen binds saved report and evaluates both authored shocks",
                              screen["report_id"] == risk["data"]["report_id"] and screen["evaluated_scenarios"] == 2
                              and screen["breach_probability"] is None and screen["trading_approved"] is False)
                        summary = page.locator("#analysis-summary")
                        check("rendered loss screen includes both scenarios and the held-position loss target",
                              summary.is_visible() and "Loss target" in summary.inner_text()
                              and all(row["name"] in summary.inner_text() for row in screen["scenarios"]))
                        check("scenario analysis stays available without a simulated NAV series",
                              screen["nav_history"]["state"] == "UNAVAILABLE"
                              and screen["nav_history"]["target_hits"] is None
                              and "NEED 21 CURRENT" in summary.inner_text())
                        check("loss screen separates rounded USD amounts and target decisions",
                              "Target reached · held / working" in summary.inner_text()
                              and ("(hit)" in summary.inner_text() or "(below)" in summary.inner_text()))
                        summary.screenshot(path=str(output / "loss-targets.png"))
                        bridge = screen["attribution"]
                        check("option book scenario contributions reconcile to the saved working loss",
                              len(bridge["instruments"]) == len(bridge["underlyings"]) == 1
                              and bridge["instruments"][0]["bound_pnl"] == bridge["totals"]["bound_pnl"]
                              and any(row["name"] == bridge["scenario"] and
                                      row["worst_working_loss_usd"] == max(0., -bridge["totals"]["bound_pnl"])
                                      for row in screen["scenarios"]) and "Loss attribution" in summary.inner_text())
                        path = screen["reverse_stress"]
                        original = next(row for row in screen["scenarios"] if row["name"] == path["scenario"])
                        check("reverse stress reprices the saved option book through the authored shock",
                              len(path["points"]) == 11 and path["points"][-1]["current_loss_usd"] == original["current_loss_usd"]
                              and "11 repricings" in summary.inner_text() and path["between_grid_points"] == "UNKNOWN")
                        summary.screenshot(path=str(output / "funded-loss-screen.png"))
                        bands = action("funded-delta-bands")["data"]
                        delta = bands["rows"][0]
                        check("signed put exposure and theoretical offset use the saved simulated position",
                              bands["report_id"] == risk["data"]["report_id"] and delta["held_delta_shares"] < 0
                              and delta["theoretical_offset_shares"] == -delta["held_delta_shares"]
                              and delta["worst_residual_after_offset_shares"] == 0 and not bands["trading_approved"])
                        check("rendered delta ranges identify the modeled underlying",
                              summary.is_visible() and "Funded delta exposure" in summary.inner_text()
                              and delta["underlying_id"] in summary.inner_text())
                        summary.screenshot(path=str(output / "funded-delta-bands.png"))
                        reviewed = action("funded-delta-lots", "funded-delta-bands")["data"]
                        comparison = reviewed["lot_comparison"]
                        check("whole-lot comparison includes fees and respects the saved put delta and share limit",
                              comparison["signed_shares"] == 20 and Decimal(comparison["cash_required_usd"]) == Decimal("2200.20")
                              and comparison["after_worst_abs_delta_shares"] < comparison["before_worst_abs_delta_shares"]
                              and "Whole-lot comparison" in summary.inner_text() and comparison["orders_submitted"] == 0)
                        stress = reviewed["offset_stress"]
                        check("whole lots reprice the saved portfolio with adverse and absent fills",
                              stress["signed_shares"] == 20 and stress["orders_submitted"] == 0
                              and stress["state"] == "AVAILABLE" and len(stress["scenarios"]) == 2
                              and all(row["worst_async_usd"] <= row["before_usd"] for row in stress["scenarios"])
                              and "After saved risk limits" in summary.inner_text()
                              and "Worst fill" in summary.inner_text())
                        summary.screenshot(path=str(output / "funded-offset.png"))
                        check("risk remains an unapproved simulation result", risk["data"]["trading_approved"] is False)
                    check("submicrosecond execution timestamp is rejected explicitly", action("funded-initialize", "funded-account", change={"now": "2026-11-02T15:49:00.000000001Z"}, expect="ERROR", status=422)["data"] is None)
                    settled = action("funded-settle", "funded-account")
                    account = settled["data"]["account"]
                    check("European cash settlement conserves premium fee and intrinsic flows", Decimal(account["cash"]) == Decimal("101414.9006") and Decimal(account["nav"]) == Decimal("101414.9006"))
                    check("expiry closes effective quantity without inventing an OMS fill", Decimal(account["effective_positions"]["AUTHORED:SYN101:0:110:PUT"]) == 0 and len(settled["data"]["executions"]) == 2)
                    period = action("funded-period", "funded-account")
                    check("period contribution reconciles both saved account snapshots",
                          period["data"]["opening_snapshot_id"] == marked["data"]["snapshot_id"]
                          and period["data"]["closing_snapshot_id"] == settled["data"]["snapshot_id"]
                          and Decimal(period["data"]["nav_change"]) == Decimal("1415.1006")
                          and "Period P&L (USD)" in page.locator("#analysis-summary").inner_text())
                    group, = period["data"]["underlying_contributions"]
                    check("cash-settled option P&L belongs to its simulated underlying",
                          group["underlying_id"] == "SYN101" and Decimal(group["net_pnl_change"]) == Decimal(period["data"]["nav_change"])
                          and "SYN101 net P&L (USD)" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "funded-period.png"))
                    rates = action("funded-fx-rates", "observed-reference")
                    translated = action("funded-translation", "funded-account")["data"]
                    check("translation binds both saved NAVs and an explicit simulated reference vintage",
                          translated["reference_id"] == rates["data"]["snapshot_id"]
                          and translated["opening_snapshot_id"] == marked["data"]["snapshot_id"]
                          and translated["closing_snapshot_id"] == settled["data"]["snapshot_id"]
                          and translated["reference_classification"] == "SYNTHETIC" and not translated["cash_converted"])
                    check("period attribution separates currency effect and USD profit",
                          Decimal(translated["usd_change_at_closing_rate"]["display"]) == Decimal("1132.08048")
                          and "Currency effect (GBP)" in page.locator("#analysis-summary").inner_text())
                    bridge = translated["closing_rate_bridge"]
                    net, = bridge["earnings_by_underlying"]
                    check("option settlement ties to both translated balance and earnings movements",
                          net["net_pnl_change"] == translated["usd_change_at_closing_rate"]
                          and net["underlying_id"] == "SYN101" and net["instruments"] == group["instruments"]
                          and "SYN101 net P&L (GBP)" in page.locator("#analysis-summary").inner_text()
                          and "Receivable movement (GBP)" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "fx-period.png"))
                    replay = action("funded-replay", "funded-account", change={"now": "2026-12-02T15:49:00Z"})
                    check("funded immutable replay preserves complete lifecycle snapshot", settled == replay)
                    check("funded simulation leaves legacy account untouched", legacy_before == context.request.get(legacy_url).json())
                    page.locator("#replay-asof").fill("2026-11-02T15:49:00Z")
                    page.locator("#replay-asof").press("Tab")
                    page.wait_for_function(ready)
                    for engine, section in [("economic-research", "research"), ("economic-research", "models"),
                                            ("microstructure-research", "stat-arb"), ("microstructure-research", "execution"),
                                            ("funded-risk", "risk"), ("funded-risk", "portfolio"),
                                            ("funded-account", "portfolio"), ("funded-account", "options"), ("funded-account", "execution")]:
                        if engine == "funded-risk" and args.skip_funded_risk:
                            continue
                        page.locator("#analysis-engine").select_option(engine)
                        page.wait_for_function(ready)
                        with page.expect_response(lambda r, engine=engine, section=section:
                                "/api/v1/terminal/" + section + "?" in r.url and "engine=" + engine in r.url):
                            if page.url.endswith("#" + section):
                                page.locator("#refresh").click()
                            else:
                                page.locator(f'a[href="#{section}"]').click()
                        page.wait_for_function(ready)
                        current_state = page.locator("#state-badge").inner_text()
                        check(engine + " " + section + " serves saved backend evidence", current_state == "AVAILABLE", current_state)
                        if engine == "funded-account":
                            check("funded scope remains explicit in " + section, "no global funding certification" in page.locator("#truth-notice").inner_text())
                    ids = page.locator("#workflow-identities").inner_text()
                    identities = [routed["data"]["report_id"], settled["data"]["snapshot_id"], economics["data"]["report_id"], micro["data"]["report_id"]]
                    if risk:
                        identities.append(risk["data"]["report_id"])
                    check("saved workflow identities remain separate", all(value in ids for value in identities))
                    # Restart the actual local service on the same durable state.
                    server.terminate()
                    server.wait(timeout=10)
                    server = subprocess.Popen([sys.executable, "-c", code], env=env, cwd=directory, stdout=log, stderr=subprocess.STDOUT)
                    wait_ready(url, server)
                    check("service restart independently replays venue and print research",
                          routed == action("route-replay", "microstructure-replay") and micro == action("microstructure-replay"))
                    recovered = action("funded-replay", "funded-account", change={"now": "2026-12-02T15:49:00Z", "snapshot_id": settled["data"]["snapshot_id"]})
                    check("actual service restart replays identical cash option and settlement state", recovered == settled)
                    if not args.skip_funded_risk:
                        page.locator("#analysis-engine").select_option("funded-risk")
                        page.wait_for_function(ready)
                        with page.expect_response(lambda r: "/api/v1/terminal/risk?" in r.url and "engine=funded-risk" in r.url):
                            page.locator('a[href="#risk"]').click()
                        page.wait_for_function(ready)
                        check("funded stress comparison uses actual saved current and asynchronous P&L", "asynchronous stress" in page.locator("#chart-title").inner_text())
                    for theme in ("dark", "light"):
                        page.evaluate("theme=>document.documentElement.dataset.theme=theme", arg=theme)
                        contrast = page.evaluate(CONTRAST_JS)
                        check(theme + " visible text contrast", all(row["passed"] for row in contrast), [r for r in contrast if not r["passed"]])
                        if args.axe:
                            if page.locator("#context-expand").get_attribute("aria-expanded") != "true":
                                page.locator("#context-expand").click()
                            page.add_script_tag(path=str(args.axe))
                            result = page.evaluate("async()=>await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})")
                            accessibility.append({"theme": theme, "version": result["testEngine"]["version"],
                                                  "violations": result["violations"], "incomplete": result["incomplete"]})
                            check(theme + " automated accessibility", not result["violations"], [r["id"] for r in result["violations"]])
                        if page.locator("#context-expand").get_attribute("aria-expanded") == "true":
                            page.locator("#context-expand").click()
                        page.evaluate("window.scrollTo(0,0)")
                        page.screenshot(path=str(output / f"sprint6-{theme}.png"), full_page=True)
                    for width in (320, 375, 768, 1024, 1920):
                        page.set_viewport_size({"width": width, "height": 1000})
                        check(f"{width}px research workflow without document overflow", page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                        if width == 320:
                            check("mobile financial scalars remain unbroken and readable", page.evaluate("[...document.querySelectorAll('.metric-value')].filter(e=>e.textContent.length<=15).every(e=>{const r=document.createRange();r.selectNodeContents(e);return r.getClientRects().length===1})"))
                        if width == 320:
                            page.evaluate("window.scrollTo(0,0)")
                            page.screenshot(path=str(output / "sprint6-mobile-320.png"), full_page=True)
                    page.set_viewport_size({"width": 1440, "height": 1100})
                    page.locator("#replay-asof").fill("2026-11-02T17:50:00Z")
                    page.locator("#replay-asof").press("Tab")
                    page.locator("#freshness-policy").select_option("3600")
                    page.wait_for_function(ready)
                    check("historical research remains explicitly stale", page.locator("#state-badge").inner_text() == "STALE")
                    page.route("**/api/v1/terminal/*", lambda route: route.abort())
                    page.locator("#refresh").click()
                    page.wait_for_function(ready)
                    check("transport failure clears previous saved research rows",
                          page.locator("#state-badge").inner_text() == "ERROR" and page.locator("#observations-table tbody tr").count() == 0)
                    page.unroute("**/api/v1/terminal/*")
                    check("all twelve sections retained plus Global Intelligence, Observatory, Market Charts and Market Flow", page.locator("#section-nav a").count() == 16 and page.locator('#section-nav a[href="#market-flow"]').count() == 1 and page.locator('#section-nav a[href="#global-intelligence"]').count() == 1 and page.locator('#section-nav a[href="#observatory"]').count() == 1 and page.locator('#section-nav a[href="#charts"]').count() == 1)
                    check("reduced-motion camera remains paused", page.locator("#orbit-toggle").get_attribute("aria-pressed") == "false")
                    check("no JavaScript exceptions", not errors, errors)
                    if not args.skip_funded_risk:
                        check_daily_tail(browser, output, check, errors)
                    browser.close()
            except Exception as exc:
                check("workflow completed without interruption", False, type(exc).__name__ + ": " + str(exc))
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=5)
    report["passed"] = sum(row["passed"] for row in checks)
    report["failed"] = sum(not row["passed"] for row in checks)
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (output / "workflow-responses.json").write_text(json.dumps(responses, indent=2) + "\n")
    print(json.dumps({key: value for key, value in report.items() if key not in {"checks", "accessibility"}}, indent=2))
    for row in checks:
        if not row["passed"]:
            print("FAIL", row["name"], row["detail"])
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
