"""Actual local Chromium flow: every registry calculator runs its example and shows a readable summary."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
from datetime import datetime, timedelta
from pathlib import Path

from browser_stage_a_regressions import isolated_server
from playwright.sync_api import sync_playwright

from gig.options.analytics import black_scholes
from gig.service.calculator_figures import figures
from gig.service.quant_analytics import ANALYSES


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
        page.goto(url + "/#research", wait_until="networkidle")
        page.wait_for_function("!document.getElementById('refresh').disabled")

        def run(kind, change=None, *, replace=False):
            page.locator("#analytics-kind").select_option(kind)
            payload = {} if replace else json.loads(page.locator("#analytics-input").input_value())
            if change:
                payload.update(change)
                if "instruments" in change:
                    payload.pop("instrument_id", None)
                page.locator("#analytics-input").fill(json.dumps(payload))
            with page.expect_response(lambda response: "/api/v1/analytics/" in response.url or ("/api/v1/workspace/" in response.url and response.request.method == "POST")) as exchange:
                page.locator("#run-analysis").click()
            page.wait_for_function("!document.getElementById('run-analysis').disabled")
            summary = page.locator("#analysis-summary")
            return exchange.value, exchange.value.json(), summary.inner_text() if summary.is_visible() else ""

        offered = page.locator("#analytics-kind option").evaluate_all("options=>options.map(option=>option.value)")
        check("every registered calculator is offered", all(key in offered for key in ANALYSES))
        count = len(posts)
        page.locator("#analytics-kind").select_option("hierarchical-risk-parity")
        check("selection sends no request", len(posts) == count)
        for key, analysis in ANALYSES.items():
            response, body, summary = run(key)
            data = body.get("data") or {}
            check(key + " computes its example as a research-only model estimate",
                  response.status == 200 and response.url.endswith("/api/v1/analytics/" + key) and body["state"] == "AVAILABLE"
                  and body["provenance"]["classification"] == "MODEL_ESTIMATE" and body["provenance"]["readiness"] == "RESEARCH_ONLY")
            check(key + " shows its headline and that nothing was saved",
                  all(label in summary for label, _ in analysis.headline) and "Nothing was saved or sent" in summary
                  and len(data.get("headline", [])) == len(analysis.headline))
            drawn = page.locator("#analysis-figures svg, #analysis-figures .figure-matrix")
            check(key + (" is drawn" if key in figures() else " shows no empty figure"), drawn.count() == (key in figures()))
        response, body, summary = run("minimum-cvar", {"minimum_return": 5})
        check("an unreachable return floor is refused with no summary", response.status == 422 and body["state"] == "ERROR" and not summary)
        response, body, summary = run("american-option", {"broker": "live"})
        check("an unknown field is refused", response.status == 422 and body["state"] == "ERROR" and not summary)
        response, body, summary = run("american-option")
        check("American put shows a positive early-exercise premium beside the European value",
              body["data"]["early_exercise_premium"] > 0 and "Early-exercise premium" in summary)
        check("only stateless analytics endpoints were called", all("/api/v1/analytics/" in post for post in posts))
        _, frontier, _ = run("efficient-frontier")
        plot = page.locator("#analysis-figures svg")
        plot.focus()
        plot.press("ArrowRight")
        points = frontier["data"]["points"]
        lowest = min(points, key=lambda row: row["volatility"])
        readout = page.locator(".figure-readout").inner_text()
        check("arrow keys read exact values from the figure", 
              abs(float(re.search(r"Expected return (-?[\d.]+)%", readout)[1])/100-lowest["expected_return"]) < 1e-6)
        check("every plotted point is also in a table", page.locator("#analysis-figures details tbody tr").count() == len(points))
        run("track-record-length")
        check("a result without a figure clears the previous one", page.locator("#analysis-figures svg").count() == 0)
        response, saved, summary = run("workspace-calculator-save")
        record = (saved.get("data") or {}).get("record_id")
        check("a calculation is saved only by the explicit journal action", response.status == 200 and saved["state"] == "AVAILABLE"
              and isinstance(record, str) and len(record) == 64 and saved["data"]["operation"] == "calculator"
              and "Saved calculation" in summary and "Nothing was saved" not in summary)
        page.locator("#analytics-kind").select_option("workspace-calculator-replay")
        handed = json.loads(page.locator("#analytics-input").input_value())
        check("the saved record is handed to replay", handed.get("record_id") == record)
        response, replayed, summary = run("workspace-calculator-replay")
        check("the saved calculation replays from its pinned inputs", response.status == 200
              and replayed["data"]["replay_state"] == "REPRODUCED_FROM_PINNED_INPUTS" and replayed["data"]["record_id"] == record
              and "REPRODUCED_FROM_PINNED_INPUTS" in summary)
        for workflow in ("pipeline-bars", "pipeline-universe", "research-dataset"):
            response, seeded, _ = run("workspace-" + workflow)
            check(workflow + " admitted by an explicit browser action", response.status == 200 and seeded["state"] == "AVAILABLE")
        dataset_id = seeded["data"]["dataset_id"]
        for kind, analysis, inputs, label in (
                ("tuning", "model-tuning", {"trials": 4, "outer_folds": 2, "inner_folds": 2}, "Effect of tuning"),
                ("contribution", "feature-contribution", {"folds": 2}, "Top feature"),
                ("retraining", "retraining-policy", {"intervals": [5], "windows": [None], "replications": 200}, "Does refitting help"),
                ("drift", "feature-drift", {"recent_periods": 5}, "Features that drifted")):
            response, studied, summary = run("workspace-calculator-" + kind, {"inputs": inputs})
            check(kind + " runs on the saved dataset and its instruments without retyping them", response.status == 200
                  and studied["data"]["kind"] == analysis and studied["data"]["source"]["dataset_id"] == dataset_id
                  and studied["data"]["source"]["instruments"] == ["SYN101", "SYN102"] and label in summary
                  and not studied["data"]["trading_approved"])
        page.locator("#analytics-kind").select_option("workspace-calculator-factors")
        request = json.loads(page.locator("#analytics-input").input_value())["request"]
        check("factor discovery starts from the window of the dataset just built", request["source"] == "authored-pipeline-workbench-v1"
              and request["universe_id"] == "authored-pipeline-universe-v1" and "horizon" not in request)
        begin, names, bars = datetime.fromisoformat("2025-01-02T21:00:00+00:00"), [f"SYN{i}" for i in range(201, 209)], []
        for day in range(220):
            stamp = (begin+timedelta(days=day)).isoformat()
            for k, name in enumerate(names):
                close = (40+k)*math.exp(.03*math.sin(day*(.9+.05*k))+.01*math.cos(day*(1.7+.11*k)))
                bars.append({"instrument_id": name, "timestamp": stamp, "available_at": stamp, "open": close, "high": close,
                             "low": close, "close": close, "volume": 1000+day+k})
        known = (begin-timedelta(days=1)).isoformat()
        run("workspace-pipeline-bars", {"source": "authored-browser-factors", "classification": "SYNTHETIC",
                                        "corporate_action_policy": "RAW", "currency": "USD", "rows": bars}, replace=True)
        run("workspace-pipeline-universe", {"universe_id": "authored-browser-factors", "source": "authored-browser-factors", "effective_at": known,
            "available_at": known, "members": [{"instrument_id": n, "symbol": n, "calendar": "XNYS", "currency": "USD"} for n in names]}, replace=True)
        last = bars[-1]["timestamp"]
        response, studied, summary = run("workspace-calculator-factors", {"request": {
            "source": "authored-browser-factors", "classification": "SYNTHETIC", "currency": "USD", "universe_id": "authored-browser-factors",
            "start": begin.isoformat(), "end": last, "as_of": last, "adjustment": "RAW"}, "inputs": {"windows": [5, 10], "replications": 200}})
        check("factor discovery searches the stored bars of the universe known at the start", response.status == 200
              and studied["data"]["source"]["instruments"] == names and studied["data"]["source"]["observations"] == 219
              and "Factors that held up" in summary)
        page.screenshot(path=args.evidence_dir/"factor-discovery.png", full_page=True)
        rng, names = random.Random(3), [f"SYN{i}" for i in range(301, 313)]
        start, moves, closes, bars = datetime.fromisoformat("2024-01-02T21:00:00+00:00"), [], [50.]*12, []
        for day in range(520):
            moves.append([rng.gauss(0, .01)-(.15*sum(row[k] for row in moves[-5:]) if day > 5 else 0) for k in range(12)])
            stamp = (start+timedelta(days=day)).isoformat()
            for k, name in enumerate(names):
                closes[k] *= math.exp(moves[-1][k])
                bars.append({"instrument_id": name, "timestamp": stamp, "available_at": stamp, "open": closes[k], "high": closes[k],
                             "low": closes[k], "close": closes[k], "volume": rng.randrange(1_000_000, 2_000_000)})
        source, known = "authored-browser-team", (start-timedelta(days=1)).isoformat()
        for first in range(0, len(bars), 1500):
            response, _, _ = run("workspace-pipeline-bars", {"source": source, "classification": "SYNTHETIC", "corporate_action_policy": "RAW", "currency": "USD",
                                            "rows": bars[first:first+1500]}, replace=True)
            check(f"team bars from row {first} admitted", response.status == 200)
        run("workspace-pipeline-universe", {"universe_id": source, "source": source, "effective_at": known, "available_at": known,
            "members": [{"instrument_id": n, "symbol": n, "calendar": "XNYS", "currency": "USD"} for n in names]}, replace=True)
        until, latest = (start+timedelta(days=400)).isoformat(), bars[-1]["timestamp"]
        response, team, summary = run("workspace-alpha-team-study", {"request": {"source": source, "classification": "SYNTHETIC", "currency": "USD",
            "universe_id": source, "start": start.isoformat(), "end": until, "as_of": until, "adjustment": "RAW"}, "settings": {"windows": [5, 10]}})
        study_id = (team.get("data") or {}).get("study_id")
        check("the alpha team proposes the planted effect and waits for a person", response.status == 200
              and team["data"]["state"] == "WAITING_FOR_APPROVAL" and team["data"]["trading_approved"] is False
              and all(role in summary for role in ("Skeptic", "Risk officer", "Execution researcher")) and "Nothing is traded" in summary)
        check("the proposed book is drawn", page.locator("#analysis-figures svg").count() == 1)
        page.locator("#workbench").screenshot(path=str(args.evidence_dir/"alpha-team-study.png"))
        response, refused, _ = run("workspace-alpha-team-promote")
        check("a proposal cannot be promoted before later dates confirm it", response.status == 422)
        response, approved, _ = run("workspace-alpha-team-approve")
        check("approval carries the study across without retyping it", response.status == 200
              and approved["data"]["study_id"] == study_id and approved["data"]["state"] == "TRACKING")
        response, reviewed, summary = run("workspace-alpha-team-review", {"as_of": latest})
        check("later dates confirm the planted effect", response.status == 200 and reviewed["data"]["state"] == "CONFIRMED"
              and reviewed["data"]["new_dates"] == 119 and "Evidence it works" in summary)
        check("the tracked book is drawn", page.locator("#analysis-figures svg").count() == 1)
        page.locator("#workbench").screenshot(path=str(args.evidence_dir/"alpha-team-review.png"))
        _, promoted, _ = run("workspace-alpha-team-promote")
        _, listed, summary = run("workspace-alpha-team-list")
        check("the promoted study is the current signal", promoted["data"]["state"] == "PROMOTED" and listed["data"]["current"] == [study_id]
              and study_id in summary)
        _, book, _ = run("workspace-alpha-team-book", {"as_of": latest})
        check("the current book uses the latest stored bar", book["data"]["as_of_bar"] == latest and len(book["data"]["positions"]) == 12)
        response, traded, summary = run("workspace-alpha-team-simulate", {"as_of": latest})
        account = traded.get("data") or {}
        lost = sum(row["amount"] for row in account.get("shortfall", []))
        check("a tracked study is traded in simulation and every lost dollar has a cause", response.status == 200 and account["days"] > 0
              and abs(account["profit_without_costs"]-account["profit"]-lost) < .01 and "Account Value" in summary.title()
              and page.locator("#analysis-figures svg").count() == 1)
        page.locator("#workbench").screenshot(path=str(args.evidence_dir/"alpha-team-simulate.png"))
        _, everything, summary = run("workspace-alpha-team-review-all", {"as_of": latest})
        check("every tracked study is reviewed in one request", everything["data"]["reviewed"] == 1 and "Not Reviewed" not in summary)
        _, replayed, _ = run("workspace-alpha-team-replay")
        check("the study replays from its pinned bars", replayed["data"]["replay_state"] == "REPRODUCED_FROM_PINNED_INPUTS")
        _, withdrawn, _ = run("workspace-alpha-team-rollback")
        check("a person can roll the signal back", withdrawn["data"]["state"] == "ROLLED_BACK")
        window = {"source": source, "classification": "SYNTHETIC", "currency": "USD", "universe_id": source, "start": start.isoformat(),
                  "end": latest, "as_of": latest, "adjustment": "RAW"}
        events = [{"instrument_id": names[i*5 % 12], "timestamp": (start+timedelta(days=80+13*i, hours=1)).isoformat(), "surprise": (-1)**i*.1}
                  for i in range(32)]
        for kind, analysis, more, label in (
                ("events", "event-study-panel", {"inputs": {"events": [*events, {**events[0], "instrument_id": "SYN999"}], "replications": 200}},
                 "Chance after the event"),
                ("event-drift", "event-drift", {"inputs": {"events": events, "holds": [1, 5], "replications": 200}}, "Chosen holding period"),
                ("basket", "cointegrated-basket", {"inputs": {"simulations": 200}, "instruments": names[:3]}, "Is the basket established"),
                ("dispersion", "dispersion-trade", {"inputs": {"weights": [.4, .35, .25], "implied_volatilities": [.3, .3, .3], "index_volatility": .25,
                                                               "horizon": 5}, "instruments": names[:3]}, "Which side is dear")):
            response, studied, summary = run("workspace-calculator-"+kind, {"request": window, **more})
            data = studied.get("data") or {}
            check(kind+" reads the stored bars and is drawn", response.status == 200 and data.get("kind") == analysis and label in summary
                  and data["source"]["dataset_classification"] == "SYNTHETIC" and page.locator("#analysis-figures svg").count() == 1)
            if kind == "events":
                check("an event after the close is placed on the next bar and an unknown name is counted",
                      data["inputs"]["events"][0]["period"] == 80 and data["source"]["events_left_out"]["other_instrument"] == 1)
        response, cov, _ = run("workspace-calculator-dataset", {
            "dataset_id": dataset_id, "kind": "ledoit-wolf", "instruments": ["SYN101", "SYN102"],
            "field": "return_1", "inputs": {},
        })
        check("aligned covariance persisted from admitted data", response.status == 200 and cov["state"] == "AVAILABLE")
        covariance_id = cov["data"]["record_id"]
        check("a saved covariance is drawn with its instrument names",
              page.locator(".figure-matrix tbody th").all_inner_texts() == ["SYN101", "SYN102"])
        response, proposal, _ = run("workspace-calculator-factor-neutral")
        data = proposal.get("data") or {}
        check("factor proposal preserves covariance instrument identities", response.status == 200
              and data["source"]["parent_record_id"] == covariance_id
              and data["source"]["instruments"] == ["SYN101", "SYN102"]
              and data["source"]["factor_knowledge_at"] == "UNKNOWN"
              and data["source"]["dataset_classification"] == "SYNTHETIC"
              and not data["trading_approved"])
        check("factor proposal reconciles weights and constraints", all(abs(w-.5) < 1e-7 for w in data["result"]["weights"])
              and data["result"]["max_absolute_factor_residual"] < 1e-7)
        proposal_id = data["record_id"]
        response, replay, _ = run("workspace-calculator-replay")
        check("named factor proposal replays without rebuilding inputs", response.status == 200
              and replay["data"]["record_id"] == proposal_id
              and replay["data"]["replay_state"] == "REPRODUCED_FROM_PINNED_INPUTS")
        page.locator("#analytics-kind").select_option("workspace-calculator-factor-neutral")
        check("proposal/replay does not overwrite the covariance handoff", json.loads(page.locator("#analytics-input").input_value())["record_id"] == covariance_id)
        response, modeled, summary = run("workspace-calculator-panel-beta", {"decision_at": seeded["data"]["as_of"]})
        check("beta-target study uses the saved panel and shows its provenance", response.status == 200
              and modeled["data"]["source"]["parent_record_id"] == covariance_id
              and "Equal-weight selected instruments" in summary and "Historical publication" in summary
              and "Beta target / achieved" in summary and "SYNTHETIC" in summary)
        response, replay, _ = run("workspace-calculator-replay")
        check("beta-target proposal replays with the same exposures", response.status == 200
              and replay["data"]["source"]["factor_model_identity"] == modeled["data"]["source"]["factor_model_identity"]
              and replay["data"]["result"] == modeled["data"]["result"])
        event = "2026-11-02T15:00:00+00:00"
        quotes = []
        for days in (90, 180, 360):
            expiry = (datetime.fromisoformat(event)+timedelta(days=days)).isoformat()
            for strike in (80, 90, 100, 110, 120):
                price = black_scholes(100, strike, 0, 0, .2, days/365, True)["price"]
                quotes.append({"contract_id": f"AUTHORED:GRID:{days}:{strike}", "expiry": expiry,
                    "strike": strike, "right": "CALL", "style": "EUROPEAN", "multiplier": 100,
                    "bid": max(0., price-.00001), "ask": price+.00001, "volume": 0, "open_interest": 0})
        fixture = {"source": "authored-browser-local-vol", "classification": "SYNTHETIC",
            "feed": "MODELED_FIXTURE_NOT_OPRA", "underlying_id": "SYN100", "currency": "USD",
            "event_at": event, "acquired_at": event, "knowledge_at": event, "spot": 100,
            "spot_source_identity": "authored-grid-spot", "spot_event_at": event,
            "spot_knowledge_at": event, "quotes": quotes}
        response, admitted, _ = run("workspace-options-admit", fixture, replace=True)
        check("authored grid explicitly admitted with synthetic provenance", response.status == 200 and admitted["state"] == "AVAILABLE")
        response, option_run, _ = run("workspace-options-research", {
            "source": fixture["source"], "classification": "SYNTHETIC", "underlying_id": "SYN100",
            "observation_at": event, "as_of": event, "max_age_seconds": 60,
            "rate": 0., "dividend_yield": 0., "positions": [],
        }, replace=True)
        check("whole options grid is persisted without positions", response.status == 200 and option_run["state"] == "AVAILABLE")
        response, local, _ = run("workspace-calculator-local-vol")
        record = local.get("data") or {}
        check("saved exact grid derives modeled local volatility", response.status == 200
              and record["source"]["options_run_id"] == option_run["data"]["run_id"]
              and record["source"]["options_input_classification"] == "SYNTHETIC"
              and record["source"]["local_volatility_observed"] is False and not record["trading_approved"]
              and record["result"]["interior_points"] == 3
              and all(abs(row["local_volatility"]-.2) < 1e-5 for row in record["result"]["points"]))
        response, replay, _ = run("workspace-calculator-replay")
        check("local volatility record replays from its pinned grid", response.status == 200
              and replay["data"]["record_id"] == record["record_id"]
              and replay["data"]["replay_state"] == "REPRODUCED_FROM_PINNED_INPUTS")
        for kind in ("event-study-panel", "cointegrated-basket", "volume-profile", "lead-lag", "order-replay", "dispersion-trade", "volatility-target",
                     "term-structure-carry", "variance-carry", "smile-outliers"):
            run(kind)
            page.locator("#analysis-summary").screenshot(path=str(args.evidence_dir/(kind+".png")))
        form = page.locator("#calculator-form")
        changed = []
        for kind in page.locator("#analytics-kind option").evaluate_all("options=>options.map(option=>option.value)"):
            page.locator("#analytics-kind").select_option(kind)
            before = page.locator("#analytics-input").input_value()
            again = page.evaluate("()=>window.GigCalculatorForm.reread()")
            if not again["same"] or page.locator("#analytics-input").input_value() != before or not form.locator("input,textarea,select").count():
                changed.append(kind)
        check("every menu entry has a form that reads back exactly the same request " + ",".join(changed), not changed)

        def sent():
            return json.loads(page.locator("#analytics-input").input_value())

        page.locator("#analytics-kind").select_option("option-strategy")
        form.get_by_label("Strike, row 2").fill("115")
        form.get_by_label("Kind, row 1").select_option("PUT")
        form.get_by_role("button", name="Add a row").click()
        check("rows are edited, chosen from fixed options and added", [leg["strike"] for leg in sent()["legs"]] == [100, 115, 115] and sent()["legs"][0]["kind"] == "PUT")
        form.get_by_label("Premium, row 1").fill("five")
        before = len(posts)
        page.locator("#run-analysis").click()
        check("an unreadable number is explained and stops the run", len(posts) == before and "not a number" in form.inner_text()
              and page.evaluate("document.activeElement.getAttribute('aria-label')") == "Premium, row 1" and sent()["legs"][0]["premium"] == 5)
        page.locator("#workbench").screenshot(path=str(args.evidence_dir/"form-problem.png"))
        form.get_by_label("Premium, row 1").fill("5.5")
        with page.expect_response(lambda response: "/api/v1/analytics/option-strategy" in response.url) as exchange:
            page.locator("#run-analysis").click()
        check("the form's request is the one that is sent", exchange.value.status == 200 and json.loads(exchange.value.request.post_data)["legs"][0]["premium"] == 5.5)
        page.locator("#analytics-kind").select_option("minimum-cvar")
        table = "date,SYN1,SYN2\n" + "\n".join(f"2026-01-{day:02},{day % 5/100-.02:.3f},{day % 3/100-.01:.3f}" for day in range(1, 29))
        form.locator("input[type=file]").first.set_input_files({"name": "returns.csv", "mimeType": "text/csv", "buffer": table.encode()})
        page.wait_for_function("document.getElementById('calculator-form').innerText.includes('28 rows')")
        loaded = sent()
        check("a spreadsheet of returns loads without its dates and headings", len(loaded["scenarios"]) == 28 and loaded["scenarios"][0] == [-.01, 0]
              and "Left out the heading row and the first column" in form.inner_text())
        page.locator("#analytics-kind").select_option("order-replay")
        form.get_by_label("Add an optional setting").select_option("levels")
        check("an optional setting is added with its usual value", sent()["levels"] == 5)
        form.get_by_role("button", name="Remove levels").click()
        check("and can be removed again", "levels" not in sent())
        page.locator("#analytics-input").fill('{"timestamp_ns": 1700000000000000001}')
        check("numbers too long for the browser are left to the text", "too long" in form.inner_text() and "0000001" in page.locator("#analytics-input").input_value())
        page.locator("#analytics-kind").select_option("greek-hedge")
        page.locator("#workbench").screenshot(path=str(args.evidence_dir/"form-greek-hedge.png"))
        run("performance-attribution")
        page.locator("#analysis-figures summary").first.click()
        for theme in ("dark", "light"):
            page.evaluate("theme=>document.documentElement.dataset.theme=theme", arg=theme)
            if args.axe:
                manifest = json.loads((args.axe.parent / "manifest.json").read_text())
                assert hashlib.sha256(args.axe.read_bytes()).hexdigest() == manifest["script_sha256"]
                page.add_script_tag(path=str(args.axe))
                result = page.evaluate("async()=>await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}})")
                check(theme + " automated accessibility", not result["violations"])
            page.locator("#workbench").screenshot(path=str(args.evidence_dir / ("quant-analytics-" + theme + ".png")))
        for width in (320, 375, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            check(str(width) + "px no document overflow", page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
        check("all sixteen existing sections retained", page.locator("#section-nav a").count() == 16)
        check("no JavaScript exceptions", not errors)
        check("no external browser requests", not external)
        browser.close()
    report = {"checks": checks, "passed": sum(c["passed"] for c in checks), "failed": sum(not c["passed"] for c in checks),
              "chromium_version": version, "javascript_errors": errors, "external_requests": external,
              "classification": "CALLER_SUPPLIED_EXAMPLES_RESEARCH_ONLY", "orders_submitted": 0,
              "formal_accessibility_certified": False}
    (args.evidence_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
