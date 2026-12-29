"""Real Chromium persisted pairs/options/IC analyst workflow, using authored data.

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
from pathlib import Path

from browser_terminal_check import CONTRAST_JS, ROOT, wait_ready
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--axe", type=Path)
    parser.add_argument("--executable")
    args = parser.parse_args()
    output = args.evidence_dir.absolute()
    output.mkdir(parents=True, exist_ok=True)
    checks, errors, accessibility, responses = [], [], [], {}
    report = {"runner": "real-playwright-chromium", "checks": checks, "javascript_errors": errors,
              "accessibility": accessibility, "broker_connections": 0, "public_deployment": False,
              "input_classification": "AUTHORED_SYNTHETIC_AND_MODELED_FIXTURES",
              "formal_accessibility_certification": False}
    if args.axe:
        manifest = json.loads((args.axe.parent / "manifest.json").read_text())
        assert hashlib.sha256(args.axe.read_bytes()).hexdigest() == manifest["script_sha256"]
        report["axe_asset"] = manifest

    def check(name, condition, detail=None):
        checks.append({"name": name, "passed": bool(condition), "detail": detail})

    with tempfile.TemporaryDirectory(prefix="gig-sprint5-browser-") as temporary:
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

                    def action(kind, endpoint=None, *, expect="AVAILABLE", change=None, explicit=False):
                        endpoint = endpoint or kind
                        page.locator("#analytics-kind").select_option("workspace-" + kind)
                        if change:
                            payload = {} if explicit else json.loads(page.locator("#analytics-input").input_value())
                            payload.update(change)
                            page.locator("#analytics-input").fill(json.dumps(payload))
                        with page.expect_response(lambda r: r.url.endswith("/api/v1/workspace/" + endpoint)) as exchange:
                            page.locator("#run-analysis").click()
                        page.wait_for_function("!document.getElementById('run-analysis').disabled")
                        response = exchange.value.json()
                        responses[kind] = response
                        check(kind + " explicit Chromium submission", exchange.value.status == 200 and response["state"] == expect,
                              {"status": exchange.value.status, "state": response["state"]})
                        if exchange.value.status != 200 or response["state"] != expect:
                            raise AssertionError("Unexpected analyst action state: " + kind)
                        return response

                    action("pipeline-bars", "bars")
                    action("pipeline-universe", "universe")
                    dataset = action("research-dataset")
                    model = action("research-model")
                    pair = action("pairs-research")
                    pair_replay = action("pairs-replay")
                    check("pair replay retains exact immutable experiment", pair == pair_replay)
                    check("pair diagnostics retain fit evidence without trading approval",
                          bool(pair["data"]["folds"]) and pair["data"]["trading_approved"] is False)
                    signal = action("research-signals")
                    signal_replay = action("signals-replay")
                    check("signal replay retains exact IC evidence", signal == signal_replay)
                    check("IC state does not invent a calibrated confidence",
                          signal["data"]["scoring_state"] in {"AVAILABLE", "UNKNOWN"}
                          and all(row["confidence"]["state"] == "UNKNOWN" for row in signal["data"]["diagnostics"]))
                    admitted = action("options-admit")
                    option = action("options-research")
                    option_replay = action("options-replay")
                    check("options replay retains exact original quote and model identity", option == option_replay)
                    check("options inversion uses all authored fixture quotes",
                          option["data"]["metrics"]["valid_models"] == 12 and option["data"]["input_classification"] == "SYNTHETIC")
                    check("Greek exposure uses explicit simulated positions", option["data"]["portfolio_exposure"]["state"] == "AVAILABLE")
                    check("CSM remains unavailable without authoritative definition", option["data"]["csm"]["state"] == "UNAVAILABLE")
                    # Evaluate first on an empty account, before the independent overlay fixture.
                    page.locator("#analytics-kind").select_option("workspace-research-schedule")
                    schedule_template = json.loads(page.locator("#analytics-input").input_value())
                    rounded = action("research-schedule", "research-strategy", change={
                        "now": dataset["data"]["as_of"], "min_ic_ir": None, "min_ic_half_life_steps": None, "max_ticks": 1,
                        "min_obs": 20, "max_ex_ante_vol": .0001, "cost_rebalance": False,
                        "factor_rebalance": False, "materialize_rebalance": False,
                        "request": {**schedule_template["request"], "portfolio_notional": "1000000000",
                                    "max_name_notional": "8000", "buy_threshold": 0., "sell_threshold": -.000001,
                                    "price_tick": "0.01", "estimate_cost": False}})["data"]
                    denied = action("research-schedule-tick", "research-strategy", expect="UNKNOWN", change={
                        "now": dataset["data"]["as_of"], "schedule_id": rounded["schedule_id"]})
                    halt = action("schedule-recovery", "research-strategy", change={"schedule_id": rounded["schedule_id"]})["data"]
                    check("schedule applies the saved volatility budget to rounded lots at simulated NAV",
                          denied["provenance"]["evidence_state"] == "FILL_VOL_BREACH"
                          and halt["preparation_stop"]["exposure_id"]
                          and halt["preparation_stop"]["prepared_orders"] == halt["committed_ticks"] == 0
                          and "FILL VOL BREACH" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "rounded-stop.png"))
                    assessed = action("allocate-screen", "research-allocate", change={
                        "now": dataset["data"]["as_of"], "screen_id": halt["preparation_stop"]["screen_id"],
                        "size_id": halt["preparation_stop"]["size_id"], "annualization": 252,
                        "gross_leverage": .01, "max_name_weight": .005})["data"]
                    volume = assessed["risk"]["trade_capacity"]
                    check("preparation-free allocation measures changes against stressed bar volume",
                          volume["within_limit"] and len(volume["rows"]) == 2
                          and "Executable liquidity unknown" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "stressed-capacity.png"))
                    capacity_plan = action("research-schedule", "research-strategy", change={
                        "now": dataset["data"]["as_of"], "min_ic_ir": None, "min_ic_half_life_steps": None,
                        "max_ticks": 1, "min_obs": 20, "max_ex_ante_vol": 1, "cost_rebalance": False,
                        "factor_rebalance": False, "materialize_rebalance": False,
                        "request": {**rounded["request"], "trade_capacity": {
                            "bars": 10, "participation_bps": 1, "volume_retained_bps": 100}}})["data"]
                    denied = action("research-schedule-tick", "research-strategy", expect="UNKNOWN", change={
                        "now": dataset["data"]["as_of"], "schedule_id": capacity_plan["schedule_id"]})
                    stopped = action("schedule-recovery", "research-strategy", change={
                        "schedule_id": capacity_plan["schedule_id"]})["data"]
                    check("failed capacity budget halts the schedule before intent creation",
                          denied["provenance"]["evidence_state"] == "TRADE_CAPACITY_BREACH"
                          and stopped["preparation_stop"]["prepared_orders"] == 0
                          and "TRADE CAPACITY BREACH" in page.locator("#analysis-summary").inner_text())
                    # A separate explicit single-stock simulated account matches the
                    # authored options spot and observation clock exactly. The
                    # hypothetical options positions remain unfinanced.
                    client_id = "authored-overlay-underlying-1"
                    action("execution-engine", change={"client_id": client_id, "symbol": "SYN101",
                        "quantity": "1", "reference_price": "110", "price_asof": "2026-11-02T15:49:00Z",
                        "now": "2026-11-02T15:49:00Z", "max_notional": "1000", "max_position_quantity": "10"})
                    ack = action("offline-dispatch", "execution-engine")
                    check("overlay fixture acknowledgement remains unfilled", ack["data"]["positions"] == {})
                    action("offline-fill", "execution-engine", change={"client_id": client_id,
                        "price": "110", "quantity": "1", "fee": "0.10"})
                    account = action("portfolio-accounting", change={"marks": {"SYN101": {
                        "price": "110", "as_of": "2026-11-02T15:49:00Z"}},
                        "source_identity": "authored-overlay-mark-110", "input_classification": "SYNTHETIC"})
                    check("reconciled checkpoint retains exact simulated equity position",
                          account["data"]["checkpoint_id"] in page.locator("#workflow-identities").inner_text())
                    oms_url = url + "/api/v1/terminal/execution?mode=local&engine=execution-engine&as_of=2026-11-02T15%3A49%3A00Z&max_age_seconds=3600"
                    before_overlay = context.request.get(oms_url).json()
                    overlay = action("options-overlay")
                    overlay_replay = action("options-overlay-replay")
                    check("hypothetical overlay replays exact saved evidence", overlay == overlay_replay)
                    check("options financing remains explicitly unknown",
                          overlay["data"]["overlay_financing"]["state"] == "UNKNOWN"
                          and overlay["data"]["overlay_financing"]["financed_nav"] is None)
                    check("overlay evaluation leaves offline OMS evidence unchanged",
                          before_overlay == context.request.get(oms_url).json())
                    check("overlay identity uses its own replay field",
                          overlay["data"]["overlay_id"] in page.locator("#workflow-identities").inner_text())
                    ids = page.locator("#workflow-identities").inner_text()
                    check("CPU, pairs, options and signal identities remain distinct and visible",
                          all(value in ids for value in [dataset["data"]["dataset_id"], model["data"]["run_id"],
                              pair["data"]["run_id"], admitted["data"]["snapshot_id"], option["data"]["run_id"], signal["data"]["signal_id"]]))
                    check("session comparison retains submitted identities", page.locator("#experiment-comparison").is_visible()
                          and "Session-only comparison" in page.locator("#comparison-policy").inner_text())
                    action("research-factor", "research-screen", change={"buy_threshold": 0.0, "sell_threshold": -0.0000001})
                    for name in ("options", "options-scan"):
                        linked = action("research-" + name, "research-screen")
                        replay_kind = "options-link-replay" if name == "options" else "options-scan-replay"
                        check(name + " replay uses the latest explicit selection", linked == action(replay_kind, "research-screen"))
                    spreads = action("research-options-structures", "research-screen")
                    check("paired contract risk is presented with modeled spread costs",
                          bool(spreads["data"]["rows"]) and "buy ask / sell bid USD" in page.locator("#analysis-summary").inner_text()
                          and "underlying units" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "vertical-spread-evidence.png"))
                    basket = action("research-options-basket", "research-screen")["data"]
                    check("two-sided spot shocks retain the flat alternative",
                          basket["basis_structures_id"] == spreads["data"]["structures_id"] and
                          basket["basket"]["selection"] == "ABSTAIN" and basket["basket"]["grid_size"] == 5 and
                          "Worst sampled P&L" in page.locator("#analysis-summary").inner_text())
                    marks = basket["basket"]["pre_expiry"]
                    check("elapsed time and independent IV marks remain visible when flat",
                          marks["days"] == 5 and float(marks["minimum_sampled_pnl_usd"]) == 0
                          and len(marks["per_unit"][0]["scenarios"]) == 3
                          and "Pre-expiry loss limit" in page.locator("#analysis-summary").inner_text())
                    delta = basket["basket"]["shocked_delta"]
                    check("delta challenge shows rejected units alongside the flat selection",
                          float(delta["gross_delta_usd"]) == 0 and delta["witness"] == [] and
                          any(float(x["signed_delta_usd"]) for x in delta["per_unit"][0]["scenarios"])
                          and "Stressed gross dollar delta" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "shocked-delta.png"))
                    offsets = basket["basket"]["offset_review"]
                    check("hypothetical offsets do not override a flat selection",
                          offsets["selected"] == [] and offsets["orders_submitted"] == 0
                          and offsets["per_unit"][0]["after_usd"] <= offsets["per_unit"][0]["before_usd"]
                          and "Flat · no offset" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "vertical-offsets.png"))
                    stress = basket["basket"]["expiry_stress"]
                    check("all-price expiry floor remains zero for a flat allocation",
                          float(stress["minimum_pnl_usd"]) == 0 and stress["loss_limit_usd"] == "250"
                          and "All-price expiry floor" in page.locator("#analysis-summary").inner_text())
                    check("comparison retains the rejected one-unit loss", "Worst sampled P&L per unit" in
                          page.locator("#analysis-summary").inner_text() and
                          float(basket["basket"]["allocation"][0]["one_unit_worst_sampled_pnl_usd"]) < 0)
                    page.locator("#analysis-summary").screenshot(path=str(output / "expiry-comparison.png"))
                    check("saved expiry allocation replays with its source spreads", basket ==
                          action("options-structures-replay", "research-screen")["data"])
                    page.locator("#replay-asof").fill("2026-11-02T15:49:00Z")
                    page.locator("#replay-asof").press("Tab")
                    page.wait_for_function(ready)
                    for engine, section in [("pairs", "stat-arb"), ("pairs", "models"),
                                            ("signals-research", "signals"), ("options-research", "options"),
                                            ("options-research", "portfolio"), ("options-research", "risk"),
                                            ("options-overlay", "portfolio"), ("options-overlay", "risk")]:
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
                        check(engine + " " + section + " serves persisted backend evidence", current_state == "AVAILABLE", current_state)
                        if engine == "options-overlay":
                            check("overlay view retains financing warning in " + section,
                                  "financing UNKNOWN" in page.locator("#truth-notice").inner_text())
                        if section == "options":
                            check("options surface plots admitted coordinates with model labels",
                                  "modeled midpoint IV" in page.locator("#chart-title").inner_text()
                                  and "ACT/365F" in page.locator("#chart-legend").inner_text())
                            page.locator("#evidence-table-view").select_option("term_structure")
                            check("analyst can inspect actual saved term structure", page.locator("#observations-table tbody tr").count() == 2)
                            page.locator("#evidence-table-view").select_option("modeled_scenarios")
                            check("analyst can inspect explicit modeled scenarios", page.locator("#observations-table tbody tr").count() == 9)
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
                        page.screenshot(path=str(output / f"sprint5-{theme}.png"), full_page=True)
                    for width in (320, 375, 768, 1024, 1920):
                        page.set_viewport_size({"width": width, "height": 1000})
                        check(f"{width}px research workflow without document overflow", page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                        if width == 320:
                            page.evaluate("window.scrollTo(0,0)")
                            page.screenshot(path=str(output / "sprint5-mobile-320.png"), full_page=True)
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
                    # The shared admitted panel now has two independently fitted CPU estimators.
                    challenger = action("research-model", change={"model": "lightgbm"})
                    budget = action("model-budget", "research-signals")["data"]
                    check("workbench nominates both saved model runs on the same dataset",
                          set(budget["run_ids"]) == {model["data"]["run_id"], challenger["data"]["run_id"]})
                    check("weights respect estimator cap or abstain", all(row["adaptive_weight"] <= .6 + 1e-12
                          for row in budget["diagnostics"]) and (budget["model_budget"]["state"] == "AVAILABLE"
                          or (budget["rows"] == [] and not budget["usable_for_portfolio"])))
                    check("model risk summary identifies eligible estimators",
                          "Eligible estimators" in page.locator("#analysis-summary").inner_text() and not budget["trading_approved"])
                    page.locator("#analysis-summary").screenshot(path=str(output / "model-weight-budget.png"))
                    exact = action("signals-replay")
                    check("capped rank evidence replays identically", exact["data"] == budget)
                    deletion = action("model-deletion", "research-signals")["data"]
                    probe = deletion["model_budget"]["deletion_review"]
                    check("vote removal challenge is explicit and never approves trading",
                          deletion["request"]["model_budget"]["require_stable_leaders"]
                          and not probe["trading_approved"] and not deletion["trading_approved"]
                          and (len(probe["cases"]) == 2 if probe["state"] == "PASS" else not deletion["rows"])
                          and "Single-model removal" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "model-removal.png"))
                    check("vote removal evidence replays", action("signals-replay")["data"] == deletion)
                    trials = action("model-trials", "research-signals", change={"model_budget": {
                        **budget["request"]["model_budget"], "multiple_testing": {
                            "declared_trials": 8, "family_alpha_bps": 500}}})["data"]
                    check("two-name IC withholds model votes under trial control", not trials["rows"] and
                          all(row["trial_control"]["state"] == "UNKNOWN" for row in trials["diagnostics"]))
                    check("declared trial count is labelled", "8 declared trials (unverified)" in
                          page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "model-trial-control.png"))
                    check("trial-adjusted evidence replays", action("signals-replay")["data"] == trials)
                    dissimilar = action("model-overlap", "research-signals")["data"]
                    check("two instruments cannot establish estimator diversity",
                          dissimilar["model_budget"]["overlap"]["state"] == "ABSTAIN" and not dissimilar["rows"]
                          and not dissimilar["usable_for_portfolio"] and "Rank overlap" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "rank-overlap.png"))
                    check("overlap abstention replays from the same pinned models",
                          action("signals-replay")["data"] == dissimilar)
                    challenge = action("model-holdout", "research-signals")["data"]
                    comparison = challenge["model_budget"]["heldout"]
                    check("two-name panel withholds held-out validation and allocations",
                          comparison["state"] == "UNKNOWN" and not challenge["rows"] and not challenge["usable_for_portfolio"]
                          and "Held-out vote test" in page.locator("#analysis-summary").inner_text())
                    check("round-trip stress has no fabricated returns when held-out breadth is missing",
                          comparison["round_trips"]["state"] == "UNKNOWN" and not comparison["round_trips"]["scenarios"]
                          and "Round-trip stress" in page.locator("#analysis-summary").inner_text())
                    check("no inferred funding charge or borrow availability on missing returns",
                          comparison["round_trips"]["carry"]["mean_charge_per_gross"] is None
                          and "Mean carry per gross" in page.locator("#analysis-summary").inner_text()
                          and "no locate evidence" in page.locator("#analysis-summary").inner_text())
                    check("missing breadth cannot fabricate passing resampled pairs",
                          comparison["paired_blocks"]["state"] == "UNKNOWN"
                          and comparison["paired_blocks"]["pairs"] is None
                          and "Paired block stress" in page.locator("#analysis-summary").inner_text())
                    check("missing matched entries cannot support a capacity claim",
                          comparison["entry_capacity"]["state"] == "UNKNOWN"
                          and comparison["entry_capacity"]["max_matched_gross_usd"] is None
                          and "Matched entry capacity" in page.locator("#analysis-summary").inner_text())
                    check("missing breadth leaves omission sensitivity unknown",
                          comparison["stability"]["state"] == "UNKNOWN" and not comparison["stability"]["windows"]
                          and "Window sensitivity" in page.locator("#analysis-summary").inner_text())
                    check("proposed vote change cannot erase missing held-out evidence",
                          comparison["vote_rotation"]["max_rotation_bps"] == 1000
                          and "Model weight rotation" in page.locator("#analysis-summary").inner_text()
                          and not challenge["usable_for_portfolio"])
                    page.locator("#analysis-summary").screenshot(path=str(output / "vote-rotation.png"))
                    page.locator("#analysis-summary").screenshot(path=str(output / "heldout-votes.png"))
                    check("saved challenge replays exactly", action("signals-replay")["data"] == challenge)
                    pinned = action("ensemble-schedule", "research-strategy")["data"]
                    check("ensemble schedule pins saved estimators and panel without requesting fills",
                          pinned["request"]["run_ids"] == sorted(budget["run_ids"]) and
                          pinned["dataset_id"] == dataset["data"]["dataset_id"] and not pinned["request"]["fill"]
                          and pinned["ticks_completed"] == 0 and not pinned["trading_approved"]
                          and pinned["ensemble_sha256"] in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "ensemble-binding.png"))
                    check("bound ensemble displays the required joint vote",
                          "75% of active weight" in page.locator("#analysis-summary").inner_text())
                    quality_request = {**pinned["request"], "buy_threshold": 0., "sell_threshold": -.000001}
                    del quality_request["model_budget"]
                    strict = action("ensemble-schedule", "research-strategy", change={
                        "min_ic_ir": 1000000, "request": quality_request})["data"]
                    denial = action("research-schedule-tick", "research-strategy", expect="UNKNOWN", change={
                        "now": strict["as_of"], "schedule_id": strict["schedule_id"]})
                    stopped = action("schedule-recovery", "research-strategy", change={"schedule_id": strict["schedule_id"]})["data"]
                    halt = stopped["preparation_stop"]
                    check("joint vote shortfall survives recovery before any intents",
                          denial["provenance"]["evidence_state"] == "JOINT_VOTE_BREACH"
                          and halt["vote_quality"]["qualified_fraction"] == "0"
                          and halt["prepared_orders"] == stopped["committed_ticks"] == 0
                          and "Below threshold" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "joint-votes.png"))
                    # A later dataset is reserved for scoring the previously saved decision.
                    decision = "2026-11-02T15:35:00Z"
                    early = action("research-dataset", change={"end": decision, "as_of": decision})
                    signal_ids = [action("research-factor", "research-screen", change={
                        "now": clock, "momentum_lookback": 10, "reversion_lookback": 4, "buy_threshold": 0.0,
                        "sell_threshold": -0.000001})["data"]["signal_id"] for clock in (decision, "2026-11-02T15:36:00Z")]
                    expired = action("research-screen", change={"signal_id": signal_ids[0], "now": "2026-11-02T15:36:00Z",
                                     "ttl_seconds": 30, "buy_threshold": 0., "sell_threshold": -.000001})["data"]
                    check("expired screen retains frozen research labels while blocking allocation",
                          expired["metrics"]["signal_expired"] and not expired["usable_for_portfolio"] and
                          "EXPIRED" in page.locator("#analysis-summary").inner_text() and
                          "Blocked" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "screen-expiry.png"))
                    plan = action("research-schedule", "research-strategy", change={
                        "action": "watch", "now": decision, "request": {
                            "signal_ids": signal_ids, "buy_threshold": 0.0, "sell_threshold": -0.000001,
                            "portfolio_notional": "100000", "max_name_notional": "8000", "lot_size": 1, "vol_scale": "1"},
                        "exit_eval": True, "horizon_bars": 3, "cost_rebalance": False, "factor_rebalance": False,
                        "factor_exposure": False, "materialize_rebalance": False, "factor_attribution": False})
                    preview = action("research-due-schedules", "research-strategy", change={"now": decision, "limit": 1})["data"]
                    check("round-robin preview selects the pending watch without advancing",
                          preview["rows"][0]["schedule_id"] == plan["data"]["schedule_id"]
                          and not preview["selection"]["advanced"] and "Read-only preview" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "schedule-selection.png"))
                    tick = action("research-schedule-tick", "research-strategy", change={"now": decision})
                    inspection = action("schedule-recovery", "research-strategy")["data"]
                    check("inspect committed watch tick without starting another cycle",
                          inspection["last_committed_tick_id"] == tick["data"]["tick_id"]
                          and inspection["recovery_status"] == "NO_PENDING_MARKER" and inspection["committed_ticks"] == 1
                          and inspection["oms_effects_reconciled"] is False and inspection["writer_liveness"] == "UNKNOWN")
                    check("watch receipt displays the latest committed signal without implying a running process",
                          inspection["last_watch"]["watch_id"] == tick["data"]["watch_id"]
                          and inspection["last_watch"]["signal_id"] == signal_ids[0]
                          and "Signal consumed" in page.locator("#analysis-summary").inner_text())
                    check("execution recovery summary labels uncertainty", "Worker liveness" in page.locator("#analysis-summary").inner_text())
                    check("recovery does not equate local results with reconciled effects",
                          inspection["local_candidate"] is None and "cannot release the execution fence" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "schedule-recovery.png"))
                    outcome = action("schedule-outcome", "research-strategy", change={
                        "outcome_dataset_id": dataset["data"]["dataset_id"], "now": dataset["data"]["as_of"]})["data"]
                    check("saved watch decision scored on a later panel", outcome["schedule_id"] == plan["data"]["schedule_id"]
                          and outcome["tick_id"] == tick["data"]["tick_id"] and outcome["dataset_id"] == early["data"]["dataset_id"]
                          and outcome["metrics"]["observed_paths"] > 0 and outcome["trading_approved"] is False)
                    check("the path view distinguishes frozen marks from intrabar evidence",
                          outcome["mark_method"] == "FROZEN_RAW_ENTRY_V2"
                          and "Original entry mark to raw close" in page.locator("#analysis-summary").inner_text()
                          and "intrabar path unknown" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "exit-marks.png"))
                    replay = action("schedule-outcome-replay", "research-strategy")["data"]
                    check("immutable schedule outcome replays by identity", replay == outcome)
                    check("review shows completed and incomplete paths", "Completed paths" in page.locator("#analysis-summary").inner_text()
                          and "Incomplete paths" in page.locator("#analysis-summary").inner_text())
                    costs = replay["cost_sensitivity"]
                    check("scheduled book replays fee sensitivity on completed exposures",
                          costs["state"] in {"PARTIAL", "AVAILABLE"} and not costs["executed_costs_observed"]
                          and float(costs["scenarios"][-1]["net_change"]) < float(costs["gross_change"])
                          and f'{costs["covered_entry"]} of {costs["total_entry"]}' in page.locator("#analysis-summary").inner_text()
                          and "25 bps per side" in page.locator("#analysis-summary").inner_text())
                    check("modeled holding costs survive replay", costs["funding_and_borrow_modeled"]
                          and float(costs["carry"]["total"]) > 0 and costs["carry"]["borrow_availability"] == "UNKNOWN"
                          and "Holding costs · ACT/365F" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "scheduled-outcomes.png"))
                    factors = action("research-factor-attribution", "research-strategy", change={
                        "size_id": outcome["size_id"], "horizon_bars": 3, "n_factors": 1,
                        "outcome_dataset_id": dataset["data"]["dataset_id"], "now": dataset["data"]["as_of"]})["data"]
                    check("fixed-unit path attribution identifies the saved lots and the unchanged decision panel",
                          factors["dataset_id"] == early["data"]["dataset_id"] and len(factors["path"]) == 3
                          and "no daily rebalance" in page.locator("#analysis-summary").inner_text()
                          and "Frozen raw entry" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "sized-attribution.png"))
                    check("attribution replays the same systematic and specific contributions",
                          action("factor-attribution-replay", "research-strategy")["data"] == factors)
                    exposure = action("research-factor-exposure", "research-strategy", change={
                        "size_id": outcome["size_id"], "now": decision, "n_factors": 1, "min_obs": 30,
                        "annualization": 63, "max_systematic_share": 1})["data"]
                    check("saved PCA estimate identifies the requested volatility clock",
                          exposure["report"]["annualization"] == 63 and
                          "Periods per year" in page.locator("#analysis-summary").inner_text())
                    proposed = action("research-factor-rebalance", "research-strategy", change={
                        "now": decision, "max_ex_ante_vol": "0.000001"})["data"]
                    check("proposal inherits the saved exposure clock and retains research-only status",
                          proposed["request"]["annualization"] == 63 and not proposed["trading_approved"]
                          and proposed["exposure_id"] == exposure["exposure_id"]
                          and "Proposed volatility" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "factor-clock.png"))
                    other = action("research-schedule", "research-strategy", change={
                        "action": "watch", "now": decision, "request": plan["data"]["request"],
                        "stop_loss_pct": "0.0001", "take_profit_pct": "0.0001", "exit_eval": True,
                        "horizon_bars": 3, "cost_rebalance": False, "factor_rebalance": False,
                        "factor_exposure": False, "materialize_rebalance": False, "factor_attribution": False})
                    action("research-schedule-tick", "research-strategy", change={"now": decision})
                    second = action("schedule-outcome", "research-strategy", change={
                        "outcome_dataset_id": dataset["data"]["dataset_id"], "now": dataset["data"]["as_of"]})["data"]
                    matched = action("compare-outcomes", "research-strategy")["data"]
                    check("same clocks, different registered barriers and four cost levels",
                          other["data"]["schedule_id"] == second["schedule_id"] and
                          matched["request"] == {"left_outcome_id": outcome["outcome_id"], "right_outcome_id": second["outcome_id"]}
                          and len(matched["comparison"]["scenarios"]) == 4 and not matched["trading_approved"]
                          and "Modeled net per entry dollar" in page.locator("#analysis-summary").inner_text())
                    check("comparison shares annual assumptions with both decisions",
                          matched["comparison"]["carry_assumptions"] == costs["carry"]["assumptions"]
                          and "Holding costs · left / right" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "matched-decisions.png"))
                    check("matched decisions rebuild identically", action("compare-outcomes-replay", "research-strategy")["data"] == matched)
                    evaluated = action("compare-outcomes", "research-strategy", change={"regret_review": True})["data"]
                    mix = evaluated["comparison"]["regret_review"]
                    check("retrospective blend cannot change orders or imply execution capacity",
                          mix["worst_regret"] <= mix["best_pure_worst_regret"]
                          and abs(sum(mix["weights"].values())-1) < 1e-12
                          and not mix["executable"] and not mix["trading_approved"]
                          and "Joint capacity unknown" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "matched-regret.png"))
                    check("hindsight mix replays", action("compare-outcomes-replay", "research-strategy")["data"] == evaluated)
                    stress = action("exit-capacity", "research-strategy", change={"regret_review": True})["data"]
                    check("failed exit capacity withholds all mix weights",
                          stress["comparison"]["regret_review"]["weights"] is None
                          and "Withheld" in page.locator("#analysis-summary").inner_text())
                    check("post-trigger volume can withhold a cost-only ranking",
                          stress["comparison"]["scenarios"] == [] and
                          stress["comparison"]["reason"] == "EXIT_CAPACITY_NOT_ESTABLISHED" and
                          "Post-trigger volume stress" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "exit-capacity.png"))
                    first_book = stress["comparison"]["exit_capacity"][0]
                    check("later bar pressure leaves residual units unpriced",
                          first_book["delay_review"]["shortfall_usd"] is None
                          and first_book["rows"][0]["delay"]["remaining_units"] == "53"
                          and "21 covered · 53 unpriced" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "delay-shortfall.png"))
                    check("volume review replays", action("compare-outcomes-replay", "research-strategy")["data"] == stress)
                    check("unpriced residuals cannot generate delayed net scores",
                          stress["comparison"]["delayed_economics"]["scenarios"] == [])
                    later = action("exit-capacity", "research-strategy", change={
                        "exit_capacity": {"bars": 3, "volume_retained_bps": 10000, "participation_bps": 500}})["data"]
                    repriced = later["comparison"]["delayed_economics"]
                    check("covered books pay delayed carry and turnover without claiming executions",
                          repriced["state"] == "AVAILABLE" and repriced["carry_modeled"]
                          and all(book["extra_carry_usd"] > 0 for book in repriced["books"])
                          and not repriced["execution_observed"] and "After delayed exits" in
                          page.locator("#analysis-summary").inner_text())
                    check("independent exit timing stresses include both fee endpoints and preserve flat",
                          stress["comparison"]["delayed_economics"]["timing_review"]["weights"] is None
                          and len(repriced["timing_review"]["scenarios"]) == 8
                          and repriced["timing_review"]["weights"]["FLAT"] > 0
                          and repriced["timing_review"]["joint_capacity"] == "UNKNOWN"
                          and not repriced["timing_review"]["executable"]
                          and "Timing sensitivity" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "timing-sensitivity.png"))
                    page.locator("#analysis-summary").screenshot(path=str(output / "delayed-economics.png"))
                    check("delayed economics replays after inspection",
                          action("compare-outcomes-replay", "research-strategy")["data"] == later)
                    # A factor-only screen cannot meet a fitted-model IC requirement.
                    gated = action("research-schedule", "research-strategy", change={
                        "now": decision, "min_ic_ir": 0., "max_ticks": 1})["data"]
                    blocked = action("research-schedule-tick", "research-strategy", expect="UNKNOWN", change={
                        "now": decision, "schedule_id": gated["schedule_id"]})
                    stopped = action("schedule-recovery", "research-strategy", change={"schedule_id": gated["schedule_id"]})["data"]
                    check("missing signal quality stops a cycle before intent preparation",
                          blocked["provenance"]["evidence_state"] == "MIN_IC_IR_UNKNOWN"
                          and stopped["schedule_state"] == "STOPPED_BY_RISK_POLICY"
                          and stopped["preparation_stop"]["prepared_orders"] == stopped["committed_ticks"] == 0
                          and "Stopped before preparation" in page.locator("#analysis-summary").inner_text())
                    page.locator("#analysis-summary").screenshot(path=str(output / "preparation-stop.png"))
                    prior = action("size-replay", "research-strategy", change={"size_id": outcome["size_id"]})["data"]
                    sizing = dict(operation="size", now=decision, screen_id=prior["screen_id"],
                                  portfolio_notional="100000", max_name_notional="1000", lot_size=1,
                                  previous_size_id=prior["size_id"])
                    conflict = action("research-size", "research-strategy", expect="UNAVAILABLE", explicit=True,
                                      change={**sizing, "max_size_turnover": ".0001"})
                    summary = page.locator("#analysis-summary")
                    check("blocked turnover clears prior targets", conflict["provenance"]["evidence_state"] ==
                          "TURNOVER_CONSTRAINT_CONFLICT" and "Target book blocked" in summary.inner_text()
                          and "Gross target" not in summary.inner_text())
                    lower = action("research-size", "research-strategy", explicit=True, change=sizing)["data"]
                    proposal = action("research-cost-rebalance", "research-strategy", explicit=True, change={
                        "operation": "cost-rebalance", "size_id": lower["size_id"], "now": decision,
                        "previous_size_id": prior["size_id"], "adv_lookback_bars": 10,
                        "mode": "SKIP_BELOW_COST", "min_trade_notional": "1000000"})["data"]
                    rejected = action("size-from-rebalance", "research-strategy", expect="UNAVAILABLE", explicit=True,
                                      change={"operation": "size-from-rebalance", "now": decision,
                                              "rebalance_id": proposal["rebalance_id"]})
                    check("cost skip cannot reinstate a larger prior book",
                          rejected["provenance"]["evidence_state"] == "REBALANCE_SOURCE_CONFLICT"
                          and "No new size was saved" in summary.inner_text())
                    raised = action("research-size", "research-strategy", explicit=True, change={
                        **sizing, "max_name_notional": "8000", "max_size_turnover": ".001",
                        "previous_size_id": lower["size_id"]})["data"]
                    check("budgeted increase replays with screened lot counts",
                          action("size-replay", "research-strategy")["data"]["size_id"] == raised["size_id"]
                          and "Additions limited" in summary.inner_text() and "units at" in summary.inner_text())
                    summary.screenshot(path=str(output / "turnover-priority.png"))
                    costs = action("research-estimate-cost", "research-strategy", explicit=True, change={
                        "operation": "estimate-cost", "size_id": raised["size_id"], "now": decision,
                        "previous_size_id": lower["size_id"], "adv_lookback_bars": 10})["data"]
                    check("modeled costs identify a fixed volume window without promising capacity",
                          costs["rows"][0]["volume_window"]["bars_sha256"][:12] in summary.inner_text()
                          and "Execution capacity unknown" in summary.inner_text())
                    summary.screenshot(path=str(output / "volume-window.png"))
                    committed = action("ensemble-schedule", "research-strategy", change={
                        "request": quality_request, "now": strict["as_of"],
                        "min_ic_ir": 0, "min_qualified_weight_bps": 7500})["data"]
                    booked = action("research-schedule-tick", "research-strategy", change={
                        "now": committed["as_of"], "schedule_id": committed["schedule_id"]})["data"]
                    recovery = action("schedule-recovery", "research-strategy", change={
                        "schedule_id": committed["schedule_id"]})["data"]
                    gap = recovery["last_cycle_commitments"]
                    check("simulated orders distinguish queued value from fills on reload",
                          gap["state"] == "AVAILABLE" and gap["cycle_id"] == booked["cycle_id"]
                          and float(gap["pending_usd"]) > 0 and float(gap["filled_usd"]) == 0
                          and not recovery["oms_effects_reconciled"] and not gap["trading_approved"]
                          and "Queued or working" in summary.inner_text() and "READY" in summary.inner_text())
                    reversal = [leg for leg in gap["rows"] if leg["instrument_id"] == "SYN101"]
                    check("reversal conserves sizing without exceeding the position cap on either leg",
                          [leg["quantity"] for leg in reversal] == ["1", "90"]
                          and all(leg["side"] == "sell" and leg["submit_state"] == "READY" for leg in reversal)
                          and len(gap["rows"]) == 3)
                    bounds = gap["remaining_exposure"]
                    check("independent legs expose net and factor ranges with buy-only cash reservation",
                          bounds["within_limits"] and bounds["remaining_buys_usd"] == 9903.57
                          and bounds["cash_floor_usd"] < float(gap["cash_after_usd"]) - 9903.57
                          and {row["metric"] for row in bounds["rows"]} == {"GROSS", "NAME", "NET", "FACTOR", "SECTOR"}
                          and "FACTOR · market" in summary.inner_text() and "Inside saved limits" in summary.inner_text())
                    summary.screenshot(path=str(output / "cycle-commitments.png"))
                    summary.screenshot(path=str(output / "remaining-risk.png"))
                    stress = bounds["sector_stress"]
                    check("replay shows bounded sector reverse stress without trading approval",
                          "Reverse stress · 5% NAV loss" in summary.inner_text() and "maximum loss" in summary.inner_text()
                          and not stress["trading_approved"] and stress["cases"][-1]["move"] is not None
                          and [case["max_sectors"] for case in stress["cases"]] == [1]
                          and "Up to 2 sectors" not in summary.inner_text())
                    summary.screenshot(path=str(output / "sector-stress.png"))
                    check("no JavaScript exceptions", not errors, errors)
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
