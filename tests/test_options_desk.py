"""Option structures priced on a stored chain, searched for, saved, and marked on later chains."""
from __future__ import annotations

import contextlib
import io
import json
import math
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from gig.options import black_scholes
from gig.options.builder import PRICE_MOVES, VOLATILITY_MOVES, evaluate, read_chain, search
from gig.service.calculator_figures import WORKFLOW_FIGURES
from gig.service.options_desk_workspace import OptionsDeskWorkspace, main
from gig.service.options_workspace import OptionsWorkspace

BEGIN = datetime(2026, 3, 2, 20, tzinfo=UTC)
EXPIRIES = (30, 90)
RATE, YIELD = .03, .01


def fixture(day=0., spot=100., level=.25, *, strikes=(80, 90, 95, 100, 105, 110, 120), half_spread=.02, expiries=EXPIRIES):
    now, quotes = BEGIN+timedelta(days=day), []
    for days in expiries:
        if days <= day:
            continue
        for strike in strikes:
            for right in ("CALL", "PUT"):
                middle = float(black_scholes(spot, strike, RATE, YIELD, level, (days-day)/365, right == "CALL")["price"])
                quotes.append({"contract_id": f"SYN-{days}-{strike}-{right}", "expiry": (BEGIN+timedelta(days=days)).isoformat(), "strike": strike, "right": right,
                               "multiplier": 100, "style": "EUROPEAN", "bid": max(middle-half_spread, 0.), "ask": middle+half_spread, "volume": 10, "open_interest": 10})
    stamp = now.isoformat()
    return {"source": "authored-desk-chain", "classification": "SYNTHETIC", "feed": "AUTHORED_FIXTURE", "underlying_id": "SYN", "currency": "USD", "event_at": stamp,
            "acquired_at": stamp, "knowledge_at": stamp, "spot": spot, "spot_source_identity": "authored", "spot_event_at": stamp, "spot_knowledge_at": stamp, "quotes": quotes}


def leg(days, strike, right, contracts):
    return {"contract_id": f"SYN-{days}-{strike}-{right}", "contracts": contracts}


class BuilderTests(unittest.TestCase):
    def setUp(self):
        self.chain = read_chain(fixture(), RATE)

    def test_the_chain_recovers_volatility_and_dividend_yield_from_prices(self):
        for row in self.chain["expiries"]:
            self.assertEqual(row["dividend_source"], "CALL_AND_PUT_PRICES")
            self.assertAlmostEqual(row["dividend_yield"], YIELD, places=8)
            self.assertAlmostEqual(row["middle_volatility"], .25, delta=2e-3)
        middle = next(row for row in self.chain["contracts"] if row["contract_id"] == "SYN-90-100-CALL")
        self.assertAlmostEqual(middle["implied_volatility"], .25, places=6)
        single = read_chain({**fixture(), "quotes": [fixture()["quotes"][0]]}, RATE)
        self.assertEqual((single["expiries"][0]["dividend_source"], single["expiries"][0]["dividend_yield"]), ("ASSUMED_ZERO", 0.))

    def test_a_call_spread_has_the_textbook_cost_loss_profit_and_breakeven(self):
        found = evaluate(self.chain, [leg(30, 100, "CALL", 2), leg(30, 110, "CALL", -2)], fee=.5)
        quotes = {row["contract_id"]: row for row in self.chain["contracts"]}
        debit = quotes["SYN-30-100-CALL"]["ask"]-quotes["SYN-30-110-CALL"]["bid"]
        self.assertAlmostEqual(found["entry_cost"], 200*debit+2)
        self.assertAlmostEqual(found["max_loss"], found["entry_cost"])
        self.assertAlmostEqual(found["max_profit"], 2000-found["entry_cost"])
        self.assertEqual((found["max_loss_state"], found["max_profit_state"], found["extremes"]), ("LIMITED", "LIMITED", "EXACT_AT_EXPIRY"))
        self.assertEqual(len(found["breakevens"]), 1)
        self.assertAlmostEqual(found["breakevens"][0], 100+found["entry_cost"]/200)
        self.assertAlmostEqual(found["cost_of_crossing"], 4*100*.02)

    def test_profit_today_starts_at_the_cost_of_entry_and_greeks_match_small_moves(self):
        found = evaluate(self.chain, [leg(30, 95, "PUT", -3), leg(90, 105, "CALL", 4)], shares=-50, fee=1.)
        here = next(row for row in found["path"] if row["price"] == 100.)
        self.assertAlmostEqual(here["today"], -found["cost_of_crossing"]-found["fees"], places=6)
        self.assertAlmostEqual(found["moves"][PRICE_MOVES.index(0.)]["profit"][VOLATILITY_MOVES.index(0.)], here["today"], places=9)
        bumped = [evaluate({**self.chain, "contracts": [{**row, "implied_volatility": row["implied_volatility"]+change} for row in self.chain["contracts"]]},
                           [leg(30, 95, "PUT", -3), leg(90, 105, "CALL", 4)], shares=-50, fee=1.) for change in (.0001, -.0001)]
        at = [next(row["today"] for row in one["path"] if row["price"] == 100.) for one in bumped]
        self.assertAlmostEqual((at[0]-at[1])/.02, found["greeks"]["vega_per_point"], places=4)
        near = sorted(found["path"], key=lambda row: abs(row["price"]-100.))[1:3]
        slope = (max(near, key=lambda r: r["price"])["today"]-min(near, key=lambda r: r["price"])["today"])/abs(near[0]["price"]-near[1]["price"])
        self.assertAlmostEqual(slope, found["greeks"]["delta"], delta=.02*abs(found["greeks"]["delta"])+1)
        self.assertEqual(found["shares_to_hedge"], -round(found["greeks"]["delta"]))

    def test_open_ended_risk_is_never_given_a_number(self):
        short = evaluate(self.chain, [leg(30, 110, "CALL", -1)])
        self.assertEqual((short["max_loss"], short["max_loss_state"]), (None, "UNLIMITED"))
        covered = evaluate(self.chain, [leg(30, 110, "CALL", -1)], shares=100)
        self.assertEqual(covered["max_loss_state"], "LIMITED")
        self.assertAlmostEqual(covered["max_loss"], covered["entry_cost"])
        self.assertEqual(evaluate(self.chain, [leg(30, 100, "CALL", 1)])["max_profit"], None)

    def test_a_calendar_is_valued_at_the_first_expiry(self):
        found = evaluate(self.chain, [leg(30, 100, "CALL", -1), leg(90, 100, "CALL", 1)])
        self.assertEqual((found["extremes"], found["one_expiry"], round(found["days_to_first_expiry"])), ("SEARCHED_AT_THE_FIRST_EXPIRY_UP_TO_8_STANDARD_DEVIATIONS", False, 30))
        later = float(black_scholes(100., 100, RATE, YIELD, .25, 60/365, True)["price"])
        self.assertGreaterEqual(found["max_profit"], 100*later-found["entry_cost"]-1e-6)
        self.assertLess(found["max_profit"], 1.1*(100*later-found["entry_cost"]))
        self.assertEqual(len(found["breakevens"]), 2)
        self.assertLess(found["max_loss"], 1.05*found["entry_cost"])

    def test_the_implied_chance_matches_the_distribution(self):
        found = evaluate(self.chain, [leg(30, 100, "CALL", 1)])
        volatility, years = found["distribution_volatility"], 30/365
        forward = self.chain["expiries"][0]["forward"]
        d2 = (math.log(forward/found["breakevens"][0])-volatility**2*years/2)/(volatility*math.sqrt(years))
        self.assertAlmostEqual(found["chance_of_profit"], .5*(1+math.erf(d2/math.sqrt(2))), delta=1e-3)
        self.assertLess(found["expected_profit"], 0.)

    def test_the_search_follows_the_view_and_keeps_the_loss_limit(self):
        expiry = self.chain["expiries"][0]["expiry"]
        for move, sign in ((.08, 1), (-.08, -1)):
            found = search(self.chain, expiry, move=move, max_loss=600., max_contracts=5)
            self.assertEqual(found["state"], "FOUND")
            priced = evaluate(self.chain, found["legs"])
            self.assertLessEqual(priced["max_loss"], 600.+1e-6)
            self.assertGreater(sign*priced["greeks"]["delta"], 0)
        still = search(self.chain, expiry, volatility=.1, max_loss=600., max_contracts=5)
        self.assertLess(evaluate(self.chain, still["legs"])["greeks"]["vega_per_point"], 0)
        wide = read_chain(fixture(half_spread=1.), RATE)
        self.assertEqual(search(wide, expiry, max_loss=600.)["state"], "NOTHING_WORTH_ITS_COST")

    def test_it_refuses_unusable_legs(self):
        for legs in ([], [leg(30, 100, "CALL", 0)], [leg(30, 101, "CALL", 1)], [leg(30, 100, "CALL", 1)]*2, [leg(30, 100, "CALL", 1.5)], [{"contract_id": "SYN-30-100-CALL"}]):
            with self.subTest(legs=legs), self.assertRaises(ValueError):
                evaluate(self.chain, legs)
        with self.assertRaises(ValueError):
            search(self.chain, "2020-01-01", max_loss=100.)


class OptionsDeskTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.first = self.admit()
        self.desk = OptionsDeskWorkspace(self.root)
        self.spread = {"snapshot_id": self.first, "rate": RATE, "legs": [leg(30, 100, "CALL", 2), leg(30, 110, "CALL", -2)], "fee": .5}

    def admit(self, *args, **changes):
        return OptionsWorkspace(self.root).ingest(fixture(*args, **changes)).to_dict()["data"]["snapshot_id"]

    def call(self, operation, **fields):
        return self.desk.run({"operation": operation, **fields}).to_dict()

    def data(self, operation, **fields):
        found = self.call(operation, **fields)
        self.assertEqual(found["state"], "AVAILABLE")
        self.assertFalse(found["data"]["trading_approved"])
        return found["data"]

    def test_stored_chains_are_listed_newest_first_and_priced(self):
        second = self.admit(1.)
        self.assertEqual([row["snapshot_id"] for row in self.data("chains")["chains"]], [second, self.first])
        chain = self.data("chain", snapshot_id=self.first, rate=RATE)
        self.assertEqual((chain["underlying"], chain["spot"], len(chain["contracts"])), ("SYN", 100., 28))
        priced = self.data("price", **self.spread)
        figure = WORKFLOW_FIGURES[priced["operation"]]
        self.assertTrue({name for name, _ in figure["y"]} <= set(priced[figure["rows"]][0]))
        found = self.data("find", snapshot_id=self.first, rate=RATE, expiry=chain["expiries"][0]["expiry"], move=.08, max_loss=500.)
        self.assertLessEqual(found["max_loss"], 500.+1e-6)
        with self.assertRaises(ValueError):
            self.call("price", **{**self.spread, "snapshot_id": "../secret"})

    def test_a_mark_closes_at_the_quote_and_explains_the_profit(self):
        self.data("save", name="Spread", **self.spread)
        self.assertEqual(self.call("mark", name="Spread")["state"], "UNAVAILABLE")
        self.admit(3., 101.5, .27)
        found = self.data("mark", name="Spread")
        mark = found["mark"]
        values = [float(black_scholes(101.5, strike, RATE, YIELD, .27, 27/365, True)["price"]) for strike in (100, 110)]
        self.assertAlmostEqual(mark["exit_profit"], 200*(values[0]-.02-values[1]-.02)-found["entry"]["entry_cost"]-2, places=6)
        self.assertAlmostEqual(mark["exit_profit"], math.fsum(row["profit"] for row in mark["legs"])-2*found["entry"]["fees"], places=6)
        parts = {row["part"]: row["profit"] for row in mark["explained"]}
        self.assertAlmostEqual(math.fsum(parts.values()), mark["middle_profit"], places=6)
        self.assertGreater(parts["PRICE"], 0)
        self.assertLess(parts["TIME"], 0)
        self.assertLess(abs(parts["NOT_EXPLAINED"]), .15*abs(parts["PRICE"]))
        self.assertEqual((mark["state"], mark["reasons"]), ("HOLD", []))
        self.assertEqual(len(self.data("mark", name="Spread")["history"]), 1)
        self.assertEqual(self.data("replay", name="Spread")["replay_state"], "REPRODUCED_FROM_STORED_CHAINS")

    def test_reasons_to_review_are_the_loss_limit_and_a_near_expiry(self):
        self.data("save", name="Spread", loss_limit=100., exit_days=10, **self.spread)
        self.admit(22., 94.)
        mark = self.data("mark", name="Spread")["mark"]
        self.assertEqual((mark["state"], mark["reasons"]), ("REVIEW", ["LOSS_LIMIT", "EXPIRY_NEAR"]))
        self.assertEqual(self.data("list")["to_review"], 1)

    def test_expired_legs_settle_at_the_first_price_after_expiry(self):
        calendar = {**self.spread, "legs": [leg(30, 100, "CALL", -1), leg(90, 100, "CALL", 1)]}
        self.data("save", name="Spread", **self.spread)
        self.data("save", name="Calendar", **calendar)
        self.admit(30.5, 106.)
        self.admit(40., 90.)
        spread, late = self.data("mark", name="Spread")["mark"], self.data("mark", name="Calendar")["mark"]
        self.assertEqual((spread["state"], [row["price"] for row in spread["legs"]], [row["state"] for row in spread["legs"]]), ("EXPIRED", [6., 0.], ["SETTLED"]*2))
        self.assertEqual((late["state"], late["reasons"], late["legs"][0]["price"], late["explained"]), ("REVIEW", ["A_LEG_HAS_EXPIRED"], 6., None))
        self.assertEqual(self.data("replay", name="Calendar")["mark"], late)

    def test_a_gap_after_expiry_is_reported_and_not_guessed(self):
        self.data("save", name="Spread", **self.spread)
        self.admit(40., 106.)
        self.assertIn("expired", self.data("mark", name="Spread")["not_marked"])
        run = io.StringIO()
        with contextlib.redirect_stdout(run):
            self.assertEqual(main(["--state-dir", str(self.root)]), 1)
        self.assertEqual((json.loads(run.getvalue())["not_marked"], self.data("show", name="Spread")["history"]), (1, []))

    def test_a_contract_missing_from_the_later_chain_is_not_marked(self):
        self.data("save", name="Spread", **self.spread)
        self.admit(5., strikes=(90, 100))
        self.assertIn("usable quote", self.data("mark", name="Spread")["not_marked"])

    def test_the_scheduled_mark_covers_every_structure_and_a_cutoff_is_respected(self):
        self.data("save", name="Spread", **self.spread)
        self.admit(3.)
        self.admit(6., 103.)
        found = self.data("mark-all", as_of=(BEGIN+timedelta(days=4)).isoformat())
        self.assertEqual(found["structures"][0]["observed_at"], (BEGIN+timedelta(days=3)).isoformat())
        run = io.StringIO()
        with contextlib.redirect_stdout(run):
            self.assertEqual(main(["--state-dir", str(self.root)]), 0)
        self.assertEqual(json.loads(run.getvalue())["structures"][0]["state"], "HOLD")
        self.data("close", name="Spread")
        self.assertEqual(self.data("list")["structures"], [])

    def test_names_are_unique_and_terms_are_checked_before_saving(self):
        self.data("save", name="Spread", **self.spread)
        for name, change in (("Spread", {}), (" x", {}), ("New", {"legs": []}), ("New", {"loss_limit": -1}), ("New", {"rate": 5}), ("New", {"shares": 1.5}), ("New", {"extra": 1})):
            with self.subTest(name=name, change=change), self.assertRaises(ValueError):
                self.call("save", name=name, **{**self.spread, **change})
        self.assertEqual(len(self.data("list")["structures"]), 1)


class ManyStructuresTest(unittest.TestCase):
    def test_exact_extremes_bound_a_dense_scan(self):
        chain, rng = read_chain(fixture(), RATE), np.random.default_rng(4)
        usable = [row["contract_id"] for row in chain["contracts"] if row["days"] < 40 and row["bid"] > 0]
        for _ in range(60):
            picked = rng.choice(usable, int(rng.integers(1, 6)), replace=False)
            legs = [{"contract_id": str(name), "contracts": int(rng.choice([-3, -2, -1, 1, 2, 3]))} for name in picked]
            found = evaluate(chain, legs, shares=int(rng.integers(-3, 4))*100)
            ends = [row["first_expiry"] for row in found["path"]]
            if found["max_loss"] is not None:
                self.assertGreaterEqual(min(ends), -found["max_loss"]-1e-6)
            if found["max_profit"] is not None:
                self.assertLessEqual(max(ends), found["max_profit"]+1e-6)


if __name__ == "__main__":
    unittest.main()
