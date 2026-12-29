"""Execution programs: schedules, fills on later bars, the shortfall and its causes, and posting to a simulated fund."""
from __future__ import annotations

import contextlib
import io
import json
import random
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

import numpy as np

from gig.execution.program import orders_from, plan, terms_from, work
from gig.service.book_risk_workspace import BookRiskWorkspace
from gig.service.event_ledger import EventLedger
from gig.service.execution_desk_workspace import ExecutionDeskWorkspace, main
from gig.service.fund_workspace import FundWorkspace
from gig.service.workspace import TerminalWorkspace

DAY0 = date(2026, 1, 5)
MARKET = {"source": "desk", "classification": "SYNTHETIC", "currency": "USD"}


def day(offset):
    return (DAY0+timedelta(days=offset)).isoformat()


def clock(offset):
    return datetime(DAY0.year, DAY0.month, DAY0.day, 23, tzinfo=UTC)+timedelta(days=offset)


def history(names, seed=1, count=60, volume=1_000_000):
    rng = np.random.default_rng(seed)
    return {name: {"closes": (50*np.exp(np.cumsum(rng.normal(0, .02, count)))).tolist(), "volumes": [float(volume)]*count} for name in names}


def flat(at, **prices):
    return {"date": day(at), "bars": {name: {"open": price, "high": price, "low": price, "close": price, "volume": volume} for name, (price, volume) in prices.items()}}


class PlanTests(unittest.TestCase):
    def test_schedules_place_every_share_inside_the_volume_limit(self):
        for seed in range(12):
            rng = random.Random(seed)
            names = [f"N{k}" for k in range(rng.randint(1, 8))]
            orders = orders_from([{"instrument_id": name, "shares": rng.choice([-1, 1])*rng.randint(1, 400_000)} for name in names])
            found = plan(orders, history(names, seed), terms_from({"days": rng.randint(1, 12), "risk_weight": rng.choice([0, .3, 3])}))
            for rows in found["schedules"].values():
                for order, shares in zip(found["orders"], rows, strict=True):
                    self.assertEqual(sum(shares), abs(order["shares"])-order["not_placed"])
                    self.assertTrue(all(0 <= count <= 100_001 for count in shares))
            self.assertLess(found["optimality_gap"], 1e-3)

    def test_risk_weight_moves_between_an_even_and_a_fast_schedule(self):
        orders = orders_from([{"instrument_id": "A", "shares": 200_000}])
        slow, fast = (plan(orders, history(["A"]), terms_from({"days": 10, "risk_weight": weight})) for weight in (0, 10))
        self.assertLess(max(abs(count-20_000) for count in slow["schedules"]["CHOSEN"][0]), 200)
        self.assertGreater(fast["schedules"]["CHOSEN"][0][0], 60_000)
        cost = {row["style"]: row for row in fast["styles"]}
        self.assertLess(cost["EVEN"]["expected_cost"], cost["FASTEST"]["expected_cost"])
        self.assertGreater(cost["EVEN"]["risk"], cost["FASTEST"]["risk"])

    def test_the_chosen_schedule_beats_random_feasible_ones(self):
        orders = orders_from([{"instrument_id": "A", "shares": 300_000}, {"instrument_id": "B", "shares": -250_000}])
        found = plan(orders, history(["A", "B"]), terms_from({"days": 6, "risk_weight": 1}))
        score = {row["style"]: row["impact"]+row["risk"] for row in found["styles"]}
        self.assertLessEqual(score["CHOSEN"], min(score["FASTEST"], score["EVEN"])*(1+1e-6))

    def test_an_order_too_large_for_the_market_says_what_is_left_out(self):
        found = plan(orders_from([{"instrument_id": "A", "shares": 900_000}]), history(["A"]), terms_from({"days": 5}))
        self.assertEqual(found["orders"][0]["not_placed"], 400_000)
        with self.assertRaisesRegex(ValueError, "too little volume"):
            plan(orders_from([{"instrument_id": "A", "shares": 5}]), history(["A"], volume=3), terms_from(None))

    def test_bad_orders_and_terms_are_refused(self):
        for bad in ([], [{"instrument_id": "A", "shares": 0}], [{"instrument_id": "A", "shares": 1.5}], [{"instrument_id": "A", "shares": 1}]*2, [{"instrument_id": "A", "shares": 1, "limit": 0}]):
            with self.assertRaises(ValueError):
                orders_from(bad)
        for bad in ({"days": 0}, {"max_participation": .9}, {"speed": 1}, {"risk_weight": float("nan")}):
            with self.assertRaises(ValueError):
                terms_from(bad)


class WorkTests(unittest.TestCase):
    def planned(self, shares=1000, limit=None, days=2, **terms):
        past = {"A": {"closes": [100., 101.]*15+[100.], "volumes": [100_000.]*31}}
        return plan(orders_from([{"instrument_id": "A", "shares": shares, **({"limit": limit} if limit else {})}]), past, terms_from({"days": days, "risk_weight": 0, **terms}))

    def test_costs_and_causes_match_a_hand_calculation(self):
        planned = self.planned(spread_bps=10, impact=0, fee_bps=1)
        found = work(planned, "EVEN", [flat(1, A=(102, 100_000)), flat(2, A=(104, 100_000))])
        causes = {row["cause"]: row["amount"] for row in found["causes"]}
        self.assertAlmostEqual(causes["market_move"], 500*2+500*4)
        self.assertAlmostEqual(causes["spread"], (51_000+52_000)*5e-4)
        self.assertAlmostEqual(causes["fees"], (51_000+52_000)*1e-4)
        self.assertEqual((causes["impact"], causes["unfilled"], found["complete"]), (0, 0, True))
        self.assertAlmostEqual(found["shortfall"], sum(causes.values()))
        self.assertAlmostEqual(found["orders"][0]["average_price"], 103)

    def test_impact_follows_the_square_root_of_the_share_of_volume(self):
        planned = self.planned(shares=-400, days=1, spread_bps=0, fee_bps=0, impact=1)
        found = work(planned, "CHOSEN", [flat(1, A=(100, 10_000))])
        self.assertAlmostEqual(found["shortfall"], 40_000*planned["orders"][0]["volatility"]*.2)

    def test_shares_left_by_thin_volume_are_tried_again(self):
        found = work(self.planned(days=3), "EVEN", [flat(1, A=(100, 1000)), flat(2, A=(100, 100_000)), flat(3, A=(100, 100_000))])
        self.assertEqual([row["shares"] for row in found["fills"]], [100, 567, 333])
        self.assertTrue(found["complete"])

    def test_a_limit_keeps_the_order_out_and_the_missed_move_is_counted(self):
        found = work(self.planned(limit=100.5), "EVEN", [flat(1, A=(103, 100_000)), flat(2, A=(105, 100_000))])
        self.assertEqual((found["fills"], found["orders"][0]["left"]), ([], 1000))
        self.assertAlmostEqual({row["cause"]: row["amount"] for row in found["causes"]}["unfilled"], 5000)
        sold = work(self.planned(shares=-1000, limit=99), "EVEN", [flat(1, A=(98, 100_000)), flat(2, A=(99, 100_000))])
        self.assertEqual([row["date"] for row in sold["fills"]], [day(2)])

    def test_a_day_without_a_bar_or_volume_fills_nothing(self):
        found = work(self.planned(), "EVEN", [{"date": day(1), "bars": {}}, flat(2, A=(100, 0))])
        self.assertEqual((found["fills"], found["complete"], found["days"]), ([], False, 2))

    def test_later_days_never_change_earlier_fills(self):
        planned = self.planned(shares=30_000, days=5)
        days = [flat(at, A=(100+at, 60_000)) for at in range(1, 6)]
        whole = work(planned, "CHOSEN", days)["fills"]
        for count in range(1, 5):
            part = work(planned, "CHOSEN", days[:count])["fills"]
            self.assertEqual(part, whole[:len(part)])


class ExecutionDeskTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.desk = ExecutionDeskWorkspace(self.root)
        rng = np.random.default_rng(3)
        self.price = {name: 50*np.exp(np.cumsum(rng.normal(0, .015, 200))) for name in ("X", "Y")}
        self.bars(range(40))

    def bars(self, days, names=("X", "Y"), change=1., known=None):
        lines = []
        for at in days:
            for name in names:
                close = round(float(self.price[name][at+120]*change), 4)
                stamp = clock(at)-timedelta(hours=2)
                lines.append({"instrument_id": name, "timestamp": stamp.isoformat(), "available_at": (known or stamp).isoformat(), "open": close, "high": close, "low": close, "close": close, "volume": 100_000})
        TerminalWorkspace(self.root).ingest_bars({"source": "desk", "classification": "SYNTHETIC", "corporate_action_policy": "RAW", "currency": "USD", "rows": lines})

    def run_(self, operation, **fields):
        found = self.desk.run({"operation": operation, **fields}).to_dict()
        self.assertEqual(found["state"], "AVAILABLE", operation)
        self.assertFalse(found["data"]["trading_approved"])
        return found["data"]

    def start(self, name="P", orders=None, at=39, **terms):
        return self.run_("start", name=name, **MARKET, orders=orders or [{"instrument_id": "X", "shares": 12_000}, {"instrument_id": "Y", "shares": -9_000}], terms={"days": 4, **terms}, as_of=clock(at).isoformat())

    def advance(self, at, name="P"):
        return self.run_("advance", name=name, as_of=clock(at).isoformat())

    def test_a_program_fills_only_on_days_after_its_decision(self):
        self.bars(range(40, 43))
        found = self.start()
        self.assertEqual((found["decision"], found["state"], found["to_post"]), (day(39), "WAITING", 0))
        self.assertAlmostEqual(found["plan"]["orders"][0]["arrival"], round(float(self.price["X"][159]), 4))
        self.assertEqual(self.advance(39)["days_added"], 0)
        found = self.advance(41)
        self.assertEqual((found["days_added"], found["state"], {row["date"] for row in found["fills"]}), (2, "WORKING", {day(40), day(41)}))
        self.assertEqual(self.advance(41)["days_added"], 0)

    def test_advancing_daily_or_all_at_once_gives_the_same_result(self):
        self.bars(range(40, 50))
        self.start("Daily")
        self.start("Once")
        for at in range(40, 46):
            daily = self.advance(at, "Daily")
        once = self.advance(49, "Once")
        self.assertEqual((daily["result"], daily["fills"], daily["comparison"]), (once["result"], once["fills"], once["comparison"]))
        self.assertEqual((once["state"], once["result"]["days"], once["open"]), ("FILLED", 4, False))
        self.assertAlmostEqual(once["surprise"], (once["result"]["shortfall"]-once["comparison"][0]["expected_cost"])/once["comparison"][0]["risk"])

    def test_the_comparison_runs_on_after_the_chosen_schedule_is_filled(self):
        self.bars(range(40, 50))
        self.start(risk_weight=10, days=8)
        found = self.advance(49)
        self.assertEqual([row["filled_share"] for row in found["comparison"]], [1, 1, 1])
        self.assertEqual(found["state"], "FILLED")

    def test_revised_bars_change_nothing_already_filled(self):
        self.bars(range(40, 42))
        self.start()
        before = self.advance(41)
        self.bars(range(40, 42), change=1.1, known=clock(42))
        after = self.advance(42)
        self.assertEqual((after["fills"], after["result"]), (before["fills"], before["result"]))
        self.assertEqual(self.run_("replay", name="P")["replay_state"], "REPRODUCED_FROM_SAVED_BARS")
        with mock.patch.object(EventLedger, "panel", return_value={"days": [{"date": day(40), "bars": {}}]}), self.assertRaisesRegex(ValueError, "replay changed"):
            self.run_("replay", name="P")

    def test_a_day_waits_for_a_late_name_but_not_forever(self):
        self.bars(range(40, 43), names=("X",))
        self.start()
        self.assertEqual(self.advance(42)["days_added"], 0)
        self.bars([40], names=("Y",))
        self.assertEqual(self.advance(42)["days_added"], 1)
        found = self.advance(48)
        self.assertEqual((found["days_added"], found["result"]["days"]), (2, 3))
        self.assertEqual({row["instrument_id"] for row in found["fills"] if row["date"] > day(40)}, {"X"})

    def test_a_plan_that_cannot_be_made_says_why(self):
        self.bars([40], names=("X",))
        for orders, at, words in (([{"instrument_id": "Z", "shares": 5}], 39, "no bars"), ([{"instrument_id": "X", "shares": 5}, {"instrument_id": "Z", "shares": 5}], 39, "no stored bars for Z"),
                                  ([{"instrument_id": "X", "shares": 5}], 10, "a plan needs 21"), ([{"instrument_id": "X", "shares": 5}, {"instrument_id": "Y", "shares": 5}], 40, f"no bar on {day(40)}")):
            found = self.run_("plan", **MARKET, orders=orders, as_of=clock(at).isoformat())
            self.assertIsNone(found["plan"])
            self.assertIn(words, found["refused"])
        self.assertIsNone(self.start(orders=[{"instrument_id": "Z", "shares": 5}])["plan"])
        self.assertEqual(self.run_("list")["programs"], [])

    def fund(self):
        funds = FundWorkspace(self.root)
        funds.run({"operation": "open", "name": "F", "source": "desk", "classification": "SYNTHETIC", "terms": {"base_currency": "USD"}})
        funds.run({"operation": "record", "name": "F", "entries": [{"kind": "CONTRIBUTE", "date": day(38), "investor": "A", "amount": "5000000"}]})
        funds.run({"operation": "strike", "name": "F", "date": day(38), "as_of": clock(39).isoformat()})
        return funds

    def holdings(self, funds, at=49):
        found = funds.run({"operation": "value", "name": "F", "as_of": clock(at).isoformat()}).to_dict()["data"]
        return {row["instrument_id"]: int(row["quantity"]) for row in found["valuation"]["positions"]}, found

    def test_fills_reach_the_fund_once_with_their_costs(self):
        self.bars(range(40, 50))
        funds = self.fund()
        self.start()
        self.assertIn("nothing has been filled", self.run_("post", name="P", fund="F", strategy="Core")["refused"])
        self.advance(41)
        first = self.run_("post", name="P", fund="F", strategy="Core")
        self.assertEqual((first["refused"], first["to_post"]), (None, 0))
        self.assertIn("every fill", self.run_("post", name="P", fund="F", strategy="Core")["refused"])
        self.advance(49)
        done = self.run_("post", name="P", fund="F", strategy="Core")
        held, found = self.holdings(funds)
        self.assertEqual(held, {"X": 12_000, "Y": -9_000})
        fees = -Decimal(found["valuation"]["profit"]["trading_fees"])
        self.assertAlmostEqual(float(fees), done["result"]["costs"], delta=.2)
        self.assertEqual(sum(row["fills"] for row in done["posts"]), len(done["fills"]))

    def test_an_interrupted_post_is_not_booked_twice(self):
        self.bars(range(40, 50))
        funds = self.fund()
        self.start()
        self.advance(41)
        whole = EventLedger.append

        def broken(ledger, event, **rest):
            if event["event"] == "posted":
                raise OSError("disk full")
            return whole(ledger, event, **rest)

        with mock.patch.object(EventLedger, "append", broken), self.assertRaises(OSError):
            self.run_("post", name="P", fund="F", strategy="Core")
        self.advance(49)
        done = self.run_("post", name="P", fund="F", strategy="Core")
        self.assertEqual((self.holdings(funds)[0], done["to_post"], len(done["posts"])), ({"X": 12_000, "Y": -9_000}, 0, 2))

    def test_a_fund_that_refuses_keeps_the_fills_waiting(self):
        self.bars(range(40, 50))
        funds = self.fund()
        self.start()
        self.advance(49)
        funds.run({"operation": "strike", "name": "F", "date": day(45), "as_of": clock(49).isoformat()})
        found = self.run_("post", name="P", fund="F", strategy="Core")
        self.assertIn("closed by the official NAV", found["refused"])
        self.assertEqual(found["to_post"], len(found["fills"]))

    def test_a_draft_is_the_saved_book_less_what_the_fund_holds(self):
        self.bars([*range(-80, 0), *range(40, 50)])
        funds = self.fund()
        funds.run({"operation": "record", "name": "F", "entries": [{"kind": "TRADE", "date": day(40), "strategy": "Core", "instrument_id": "X", "currency": "USD", "quantity": "1500", "price": "50"},
                                                                    {"kind": "TRADE", "date": day(40), "strategy": "Old", "instrument_id": "Y", "currency": "USD", "quantity": "200", "price": "50"}]})
        book = {**MARKET, "adjustment": "RAW", "history_days": 365, "cash": 1000., "holdings": [{"instrument_id": "X", "shares": 2000}]}
        self.assertEqual(BookRiskWorkspace(self.root).run({"operation": "save", "name": "Target", "book": book}).to_dict()["state"], "AVAILABLE")
        self.assertEqual(self.run_("draft", book="Target")["orders"], [{"instrument_id": "X", "shares": 2000}])
        self.assertEqual(self.run_("draft", book="Target", fund="F", as_of=clock(49).isoformat())["orders"], [{"instrument_id": "X", "shares": 500}, {"instrument_id": "Y", "shares": -200}])
        self.assertEqual(self.run_("draft", book="Target", fund="F", strategy="Core", as_of=clock(49).isoformat())["orders"], [{"instrument_id": "X", "shares": 500}])
        with self.assertRaises(ValueError):
            self.run_("draft", book="Target", study_id="0"*64, capital=1e6)

    def test_canceling_keeps_fills_and_removal_waits_for_the_end(self):
        self.bars(range(40, 50))
        self.start()
        self.advance(41)
        with self.assertRaisesRegex(ValueError, "cancel"):
            self.run_("remove", name="P")
        found = self.run_("cancel", name="P")
        self.assertEqual((found["state"], found["open"], found["to_post"] > 0), ("CANCELED", False, True))
        self.assertEqual(self.advance(49)["days_added"], 0)
        self.run_("remove", name="P")
        self.assertEqual(self.desk.run({"operation": "show", "name": "P"}).to_dict()["state"], "UNAVAILABLE")

    def test_the_scheduled_run_advances_all_and_reports_what_was_left(self):
        self.bars(range(40, 50))
        self.start("Good")
        self.start("Big", orders=[{"instrument_id": "X", "shares": 90_000}])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["--state-dir", str(self.root), "--as-of", clock(49).isoformat()]), 1)
        self.assertEqual({row["name"]: row["state"] for row in json.loads(out.getvalue())["programs"]}, {"Good": "FILLED", "Big": "PARTLY_FILLED"})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["--state-dir", str(self.root)]), 0)

    def test_a_long_history_fed_daily_can_still_be_read(self):
        rng = np.random.default_rng(5)
        self.price["Q"] = 20*np.exp(np.cumsum(rng.normal(0, .01, 200)))
        for at in range(70):
            self.bars([at], names=("Q",))
        found = self.run_("plan", **MARKET, orders=[{"instrument_id": "Q", "shares": 100}], as_of=clock(70).isoformat())
        self.assertEqual((found["refused"], found["decision"]), (None, day(69)))


if __name__ == "__main__":
    unittest.main()
