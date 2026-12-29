"""Fund books: exact accounting of long, short, futures and foreign positions, official NAVs, and statement checks."""
from __future__ import annotations

import contextlib
import io
import json
import random
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from gig.portfolio.fund_accounting import fund_nav, lot_accounting
from gig.portfolio.fund_book import (
    LINES,
    NotValued,
    admit_entry,
    admit_terms,
    rebuild,
    reconcile,
    report,
)
from gig.research.persisted_data import digest
from gig.service.fund_workspace import FundWorkspace, main
from gig.service.workspace import TerminalWorkspace

DAY0 = date(2026, 1, 5)


def day(offset):
    return (DAY0+timedelta(days=offset)).isoformat()


def entry(kind, at, **fields):
    return admit_entry({"kind": kind, "date": day(at), **fields})


def trade(at, name, quantity, price, **fields):
    return entry("TRADE", at, **{"strategy": "Core", "instrument_id": name, "currency": "USD", "quantity": str(quantity), "price": str(price), **fields})


def cash_in(at=0, amount="1000000", investor="A"):
    return entry("CONTRIBUTE", at, investor=investor, amount=amount)


def run(entries, closes, strikes, through, **terms):
    result = rebuild(admit_terms({"base_currency": "USD", **terms}), entries, {name: {day(k): str(v) for k, v in rows.items()} for name, rows in closes.items()}, [day(k) for k in strikes], day(through))
    return result, report(result)


def position(found, name, strategy="Core"):
    return next(row for row in found["positions"] if (row["instrument_id"], row["strategy"]) == (name, strategy))


class FundBookTests(unittest.TestCase):
    def test_a_long_and_a_short_give_the_expected_nav_and_profit(self):
        entries = [cash_in(), trade(1, "X", 1000, 50, fee="10"), trade(1, "Y", -500, 80, fee="5", strategy="Hedge"), trade(3, "X", -400, 55), trade(3, "Y", 700, 70, strategy="Hedge")]
        _, found = run(entries, {"X": {4: 60}, "Y": {4: 75}}, [0], 4)
        self.assertEqual(position(found, "X")["realized"], "2000")
        self.assertEqual(position(found, "X")["unrealized"], "6000")
        self.assertEqual((position(found, "Y", "Hedge")["quantity"], position(found, "Y", "Hedge")["realized"], position(found, "Y", "Hedge")["unrealized"]), ("200", "5000", "1000"))
        self.assertEqual(Decimal(found["nav"]), 1_000_000+2000+6000+5000+1000-15)
        self.assertEqual({row["strategy"]: row["profit"] for row in found["strategies"]}, {"Core": "7990", "Hedge": "5995"})
        self.assertEqual(found["unit_price"], "101.3985")

    def test_foreign_positions_split_price_from_currency_and_match_lot_accounting(self):
        entries = [cash_in(), entry("RATE", 1, currency="EUR", rate="1.10"), trade(1, "E", 100, 20, currency="EUR", fee="0"), entry("RATE", 3, currency="EUR", rate="1.20"),
                   trade(3, "E", -40, 25, currency="EUR"), entry("INCOME", 4, instrument_id="E", per_share="0.5"), entry("RATE", 5, currency="EUR", rate="1.05")]
        _, found = run(entries, {"E": {5: 30}}, [0], 5)
        lots = lot_accounting([{"kind": "BUY", "date": day(1), "quantity": "100", "price": "20", "fee": "0", "fx": "1.10"}, {"kind": "SELL", "date": day(3), "quantity": "40", "price": "25", "fee": "0", "fx": "1.20"},
                               {"kind": "DIVIDEND", "date": day(4), "amount_per_share": "0.5", "fx": "1.20"}], mark={"price": "30", "fx": "1.05"})
        row = position(found, "E")
        self.assertEqual((row["realized"], row["unrealized"], row["income"], row["profit"]), (lots["realized_gain"], lots["unrealized_gain"], lots["dividend_income"], lots["total_gain"]))
        self.assertEqual(Fraction(row["currency_part"]), Fraction(lots["realized_currency_gain"])+Fraction(lots["unrealized_currency_gain"]))
        # Cash is -2000 EUR at 1.10, +1000 at 1.20 and +30 at 1.20, all revalued at 1.05.
        self.assertEqual(Fraction(found["profit"]["currency_gains"])-Fraction(row["currency_part"]), Fraction("-2000")*Fraction("-0.05")+1030*Fraction("-0.15"))

    def test_conversions_and_other_cash_reconcile(self):
        entries = [cash_in(), entry("RATE", 1, currency="EUR", rate="1.10"), entry("CONVERT", 1, sell_currency="USD", sold="111000", buy_currency="EUR", bought="100000"),
                   entry("CASH", 2, strategy="Core", currency="EUR", amount="-50", reason="EXPENSE")]
        _, found = run(entries, {}, [0], 3)
        self.assertEqual(found["nav"], str(1_000_000-1000-55))
        self.assertEqual((found["profit"]["currency_gains"], found["profit"]["other_cash"]), ("-1000", "-55"))
        self.assertEqual(found["cash"][0], {"currency": "EUR", "amount": "99950", "value": "109945"})

    def test_a_future_moves_cash_only_by_its_gains(self):
        entries = [cash_in(), trade(1, "F", 2, 4000, style="FUTURE", multiplier="50", fee="4")]
        result, found = run(entries, {"F": {2: 4010}}, [0], 2)
        self.assertEqual(result["book"].cash["USD"], 1_000_000-4)
        self.assertEqual((found["nav"], found["long"], position(found, "F")["value"]), (str(1_000_000-4+1000), "401000", "1000"))
        _, closed = run([*entries, trade(3, "F", -3, 3990, style="FUTURE", multiplier="50")], {"F": {2: 4010, 4: 3980}}, [0], 4)
        self.assertEqual((position(closed, "F")["realized"], position(closed, "F")["unrealized"], closed["nav"]), ("-1000", "500", str(1_000_000-4-1000+500)))

    def test_a_split_changes_shares_and_not_value(self):
        entries = [cash_in(), trade(1, "X", 300, 90), entry("SPLIT", 3, instrument_id="X", ratio="3")]
        _, before = run(entries[:2], {"X": {2: 93}}, [0], 2)
        _, stale = run(entries, {"X": {2: 93}}, [0], 3)
        _, after = run(entries, {"X": {2: 93, 3: 31}}, [0], 3)
        self.assertEqual(before["nav"], stale["nav"])
        self.assertEqual((after["nav"], position(after, "X")["quantity"]), (before["nav"], "900"))

    def test_lot_orders_pick_the_lots_they_name(self):
        entries = [cash_in(), trade(1, "X", 10, 100), trade(2, "X", 10, 130), trade(3, "X", 10, 120), trade(4, "X", -10, 125)]
        self.assertEqual({order: position(run(entries, {"X": {4: 125}}, [0], 4, lot_order=order)[1], "X")["realized"] for order in ("FIFO", "LIFO", "HIFO")}, {"FIFO": "250", "LIFO": "50", "HIFO": "-50"})
        shorts = [cash_in(), trade(1, "X", -10, 100), trade(2, "X", -10, 130), trade(4, "X", 10, 125)]
        self.assertEqual(position(run(shorts, {"X": {4: 125}}, [0], 4, lot_order="HIFO")[1], "X")["realized"], "-250")

    def test_fees_and_units_match_the_single_period_calculator(self):
        entries = [cash_in(), trade(1, "X", 10000, 50), cash_in(31, "250000", "B"), entry("REDEEM", 31, investor="A", units="1000")]
        rates = {"management_fee": "0.02", "performance_fee": "0.2", "hurdle": "0.03"}
        result, found = run(entries, {"X": {1: 50, 31: 56, 60: 54}}, [0, 31, 60], 60, **rates)
        first, second = result["book"].struck[1:]
        for row, opening, units, mark, flows in ((first, "1000000", "10000", "100", ("250000", first["redeemed"])), (second, first["nav"], first["units"], first["high_water_mark"], ("0", "0"))):
            profit = Fraction(row["nav_before_fees"])-Fraction(opening)
            check = fund_nav(opening, units, row["days"], {"realized": "0", "unrealized": str(int(profit)) if profit.denominator == 1 else str(float(profit)), "income": "0", "financing": "0", "expenses": "0"},
                             high_water_mark=mark, management_fee_rate="0.02", performance_fee_rate="0.2", hurdle_rate="0.03", subscriptions=flows[0], redemptions=flows[1])
            self.assertEqual((row["management_fee"], row["performance_fee"], row["unit_price"], row["nav"], row["high_water_mark"]),
                             (check["management_fee"], check["performance_fee"], check["unit_price"], check["closing_nav"], check["new_high_water_mark"]))
        self.assertGreater(Decimal(first["performance_fee"]), 0)
        self.assertEqual(second["performance_fee"], "0")
        self.assertAlmostEqual(sum(row["share"] for row in found["investors"]), 1.)
        self.assertEqual({row["investor"]: row["units"] for row in found["investors"]}["A"], "9000")

    def test_financing_follows_the_balances(self):
        entries = [cash_in(), trade(1, "X", 30000, 50), trade(1, "Y", -2000, 100)]
        _, found = run(entries, {"X": {1: 50, 11: 50}, "Y": {1: 100, 11: 100}}, [0], 11, debit_rate="0.06", borrow_rate="0.036")
        # 300,000 borrowed (1.5m of X bought with 1m of capital and 200,000 of short proceeds), and 200,000 of Y borrowed.
        self.assertEqual(Decimal(found["profit"]["financing"]), Decimal(-300000)*Decimal("0.06")*10/360-Decimal(200000)*Decimal("0.036")*10/360)
        _, credit = run([cash_in()], {}, [0], 36, credit_rate="0.05")
        self.assertEqual(credit["profit"]["financing"], "5000")

    def test_limits_and_margin(self):
        entries = [cash_in(), trade(1, "X", 12000, 100), trade(1, "Y", -4000, 100, strategy="Hedge")]
        _, found = run(entries, {"X": {1: 100}, "Y": {1: 100}}, [0], 1, max_gross="1.5", max_net="0.9", margin_long="0.5", margin_short="1.5")
        self.assertEqual({row["limit"]: row["state"] for row in found["limits"]}, {"max_gross": "OVER", "max_net": "INSIDE", "max_name": "NOT_SET"})
        self.assertEqual(found["margin"], {"required": "1200000", "excess": "-200000", "state": "CALL"})

    def test_what_cannot_be_valued_or_does_not_fit_is_refused(self):
        with self.assertRaisesRegex(NotValued, "no price within 5 days"):
            run([cash_in(), trade(1, "X", 1, 1)], {"X": {1: 1}}, [0], 9)
        with self.assertRaisesRegex(NotValued, "no EUR exchange rate"):
            run([cash_in(), trade(1, "X", 1, 1, currency="EUR")], {"X": {1: 1}}, [0], 1)
        for entries, strikes, message in (([trade(1, "X", 1, 1)], [], "strike a first NAV"), ([entry("RATE", 0, currency="EUR", rate="1")], [0], "needs a contribution"),
                                          ([cash_in(), trade(1, "X", 1, 1), trade(1, "X", 1, 1, currency="EUR")], [0], "first traded with another"),
                                          ([cash_in(), entry("REDEEM", 1, investor="B", units="ALL")], [0, 1], "does not hold"), ([cash_in(), entry("INCOME", 1, instrument_id="X", per_share="1")], [0], "is not held")):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                run(entries, {"X": {1: 1}}, strikes, 1)
        for bad in ({"kind": "TRADE"}, {"kind": "CONTRIBUTE", "date": day(0), "investor": "A", "amount": "-1"}, {"kind": "CONTRIBUTE", "date": day(0), "investor": "A", "amount": 5},
                    {"kind": "RATE", "date": day(0), "currency": "eur", "rate": "1"}, {"kind": "CONVERT", "date": day(0), "sell_currency": "USD", "sold": "1", "buy_currency": "USD", "bought": "1"},
                    {"kind": "CASH", "date": day(0), "strategy": "S", "currency": "USD", "amount": "1", "reason": "GIFT"}, {"kind": "NOTE", "date": day(0)}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                admit_entry(bad)
        for bad in ({}, {"base_currency": "USD", "management_fee": "1.5"}, {"base_currency": "USD", "lot_order": "BEST"}, {"base_currency": "USD", "max_gross": "0"}, {"base_currency": "USD", "x": 1}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                admit_terms(bad)

    def test_a_statement_is_compared_line_by_line(self):
        result, _ = run([cash_in(), trade(1, "X", 100, 50), trade(1, "X", 50, 50, strategy="Other"), trade(1, "Y", -10, 20)], {"X": {1: 52}, "Y": {1: 20}}, [0], 1)
        good = {"positions": [{"instrument_id": "X", "quantity": "150"}, {"instrument_id": "Y", "quantity": "-10"}], "cash": [{"currency": "USD", "amount": "992700.01"}]}
        self.assertEqual((reconcile(result, good)["state"], reconcile(result, good)["matched"]), ("MATCHED", 3))
        found = reconcile(result, {"positions": [{"instrument_id": "X", "quantity": "140"}, {"instrument_id": "Z", "quantity": "5"}], "cash": [{"currency": "EUR", "amount": "3"}]})
        self.assertEqual({(row["kind"], row["name"]): (row["difference"], row["value"], row["state"]) for row in found["breaks"]},
                         {("POSITION", "X"): ("10", "520", "DIFFERENT"), ("POSITION", "Y"): ("-10", "-200", "NOT_ON_STATEMENT"), ("POSITION", "Z"): ("-5", None, "NOT_IN_BOOKS"),
                          ("CASH", "EUR"): ("-3", None, "NOT_IN_BOOKS"), ("CASH", "USD"): ("992700", "992700", "NOT_ON_STATEMENT")})

    def test_random_books_always_reconcile(self):
        rng, valued = random.Random(8), 0
        for _ in range(40):
            names = {"A": ("USD", "CASH", "1"), "B": ("EUR", "CASH", "1"), "C": ("EUR", "FUTURE", "10"), "D": ("USD", "CASH", "100")}
            entries, closes = [cash_in(), entry("RATE", 0, currency="EUR", rate="1.1")], {name: {} for name in names}
            for at in range(1, 25):
                entries.append(entry("RATE", at, currency="EUR", rate=str(round(rng.uniform(.9, 1.3), 4))))
                for name, (code, style, multiplier) in names.items():
                    closes[name][at] = round(rng.uniform(5, 20), 2)
                    if rng.random() < .5:
                        entries.append(trade(at, name, rng.choice([-300, -100, 50, 200]), round(rng.uniform(5, 20), 2), currency=code, style=style, multiplier=multiplier,
                                             strategy=rng.choice(["S", "T"]), fee=str(round(rng.random(), 2))))
                if rng.random() < .3:
                    entries.append(entry("SPLIT", at, instrument_id="A", ratio=rng.choice(["2", "0.5", "1.5"])) if any(e.get("instrument_id") == "A" and e["date"] < day(at) for e in entries) and at == 24 else
                                   entry("CASH", at, strategy="S", currency="EUR", amount="-12.34", reason="OTHER"))
            try:
                result, found = run(entries, closes, [0, 10, 20], 24, management_fee="0.01", performance_fee="0.1", debit_rate="0.05", borrow_rate="0.01", lot_order=rng.choice(["FIFO", "LIFO", "HIFO"]))
            except ValueError as problem:
                self.assertRegex(str(problem), "is not held|no positive")
                continue
            valued += 1
            self.assertEqual(result["valued"]["nav"], result["book"].flows+sum(result["valued"]["lines"].values()))
            by_strategy = sum(Fraction(row["profit"]) for row in found["strategies"])
            self.assertAlmostEqual(float(by_strategy+sum(Fraction(found["profit"][key]) for key in ("financing", "management_fees", "performance_fees"))
                                         + Fraction(found["profit"]["currency_gains"])-sum(Fraction(row["currency_part"]) for row in found["positions"])), float(sum(Fraction(found["profit"][key]) for key in LINES)), places=6)
        self.assertGreater(valued, 25)


class FundWorkspaceTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.fund = FundWorkspace(self.root)
        self.data("open", name="Alpha", source="desk", classification="SYNTHETIC", terms={"base_currency": "USD", "management_fee": "0.02", "performance_fee": "0.2", "max_gross": "2"})

    def bars(self, rows, known=None):
        lines = []
        for name, at, close in rows:
            stamp = datetime(DAY0.year, DAY0.month, DAY0.day, 21, tzinfo=UTC)+timedelta(days=at)
            lines.append({"instrument_id": name, "timestamp": stamp.isoformat(), "available_at": (known or stamp).isoformat(), "open": close, "high": close, "low": close, "close": close, "volume": 1000})
        TerminalWorkspace(self.root).ingest_bars({"source": "desk", "classification": "SYNTHETIC", "corporate_action_policy": "RAW", "currency": "USD", "rows": lines})

    def data(self, operation, **fields):
        found = self.fund.run({"operation": operation, **fields}).to_dict()
        self.assertEqual(found["state"], "AVAILABLE", operation)
        self.assertFalse(found["data"]["trading_approved"])
        return found["data"]

    def record(self, *entries):
        return self.data("record", name="Alpha", entries=list(entries))

    def started(self):
        self.assertEqual(self.record(cash_in())["recorded"], 1)
        self.assertEqual(self.data("strike", name="Alpha", date=day(0))["struck"]["units"], "10000")
        self.bars([("X", at, 50+at) for at in range(12)])
        self.assertIsNone(self.record(trade(1, "X", 10000, 51))["refused"])

    def test_a_fund_is_valued_at_the_newest_stored_close(self):
        self.started()
        found = self.data("value", name="Alpha")
        self.assertEqual((found["valuation"]["date"], found["valuation"]["nav"], found["valuation"]["official"][0]["nav"]), (day(11), "1100000", "1000000"))
        self.assertEqual([row["closed"] for row in found["entries"]], [False, True])
        self.assertEqual(self.data("value", name="Alpha", date=day(5))["valuation"]["nav"], "1040000")
        self.assertIn("no price within", self.data("value", name="Alpha", date=day(30))["not_valued"])

    def test_an_official_nav_is_frozen_against_revised_prices_and_late_entries(self):
        self.started()
        struck = self.data("strike", name="Alpha", date=day(10))["struck"]
        self.assertGreater(Decimal(struck["performance_fee"]), 0)
        self.bars([("X", 10, 40.)], known=datetime(2026, 2, 1, tzinfo=UTC))
        self.assertEqual(self.data("value", name="Alpha")["valuation"]["official"][-1], struck)
        replay = self.data("replay", name="Alpha")
        self.assertEqual((replay["reproduced"], replay["revised_prices"][0]["now"], replay["effect"]), (2, "40", "-200000"))
        self.assertIn("closed by the official NAV", self.record(trade(9, "X", 1, 1))["refused"])
        old = next(row["entry_id"] for row in self.data("value", name="Alpha")["entries"] if row["kind"] == "TRADE")
        self.assertIn("closed by", self.data("void", name="Alpha", entry_ids=[old])["refused"])
        self.assertIn("already official", self.data("strike", name="Alpha", date=day(10))["refused"])

    def test_bars_that_arrive_for_a_closed_period_do_not_change_it(self):
        self.record(cash_in())
        self.data("strike", name="Alpha", date=day(0))
        self.record(trade(1, "H", 100, 10), entry("PRICE", 3, instrument_id="H", price="11"))
        struck = self.data("strike", name="Alpha", date=day(4))["struck"]
        self.bars([("H", at, 12.) for at in range(1, 7)])
        found = self.data("value", name="Alpha")["valuation"]
        self.assertEqual((found["official"][-1], found["date"], found["positions"][0]["price"]), (struck, day(6), "12"))
        self.assertEqual(self.data("replay", name="Alpha")["revised_prices"], [])

    def test_a_batch_is_recorded_whole_or_not_at_all(self):
        self.started()
        for entries, message in (([trade(2, "X", 1, 1), {"kind": "TRADE"}], "entry 2"), ([trade(2, "X", 1, 1), trade(2, "Y", 1, 1, currency="EUR")], "no EUR exchange rate"),
                                 ([entry("CONTRIBUTE", 9000, investor="A", amount="1")], "in the future")):
            found = self.record(*entries)
            self.assertEqual(found["recorded"], 0)
            self.assertIn(message, found["refused"])
        self.assertEqual(self.data("value", name="Alpha")["entry_count"], 2)

    def test_an_entry_can_be_removed_unless_others_need_it(self):
        self.started()
        self.record(entry("INCOME", 3, instrument_id="X", per_share="1"))
        ids = {row["kind"]: row["entry_id"] for row in self.data("value", name="Alpha")["entries"]}
        self.assertIn("is not held", self.data("void", name="Alpha", entry_ids=[ids["TRADE"]])["refused"])
        self.assertEqual(self.data("void", name="Alpha", entry_ids=[ids["INCOME"]])["removed"], 1)
        self.assertEqual(self.data("value", name="Alpha")["valuation"]["profit"]["income"], "0")

    def test_returns_link_across_flows(self):
        self.started()
        self.record(cash_in(5, "500000", "B"))
        middle = self.data("strike", name="Alpha", date=day(5))["struck"]
        last = self.data("strike", name="Alpha", date=day(11))["struck"]
        found = self.data("value", name="Alpha")["performance"]
        self.assertAlmostEqual(found["time_weighted_return"], float(last["unit_price"])/100-1, places=6)
        self.assertEqual((middle["contributed"], found["net_flow"], found["time_weighted_state"]), ("500000", "500000", "AVAILABLE"))

    def test_a_statement_check_and_the_scheduled_run_flag_what_needs_attention(self):
        self.started()
        run_once = io.StringIO()
        with contextlib.redirect_stdout(run_once):
            self.assertEqual(main(["--state-dir", str(self.root)]), 0)
        found = self.data("reconcile", name="Alpha", statement={"positions": [{"instrument_id": "X", "quantity": "9900"}], "cash": [{"currency": "USD", "amount": "490000"}]})
        self.assertEqual((found["statement"]["state"], found["statement"]["breaks"][0]["value"]), ("BREAKS", "6100"))
        self.record(trade(11, "X", 40000, 61))
        run_twice = io.StringIO()
        with contextlib.redirect_stdout(run_twice):
            self.assertEqual(main(["--state-dir", str(self.root)]), 1)
        self.assertEqual(json.loads(run_twice.getvalue())["funds"][0]["attention"], ["max_gross", "STATEMENT_BREAKS"])
        self.assertEqual(self.data("list")["funds"][0]["statement"], "BREAKS")
        self.data("close", name="Alpha")
        self.assertEqual(self.data("list")["funds"], [])

    def test_changed_frozen_prices_are_detected(self):
        self.started()
        self.data("strike", name="Alpha", date=day(10))
        event = next(item for item in self.fund.ledger.events() if item["event"] == "strike" and item["date"] == day(10))
        self.assertEqual(digest(self.fund.ledger.panel(event["panel_sha256"])), event["panel_sha256"])
        original = self.fund.ledger.panel
        self.fund.ledger.panel = lambda identity: {"closes": {name: {at: "60.5" for at in rows} for name, rows in original(identity)["closes"].items()}}
        with self.assertRaises(ArithmeticError):
            self.fund.run({"operation": "replay", "name": "Alpha"})

    def test_names_and_unknown_funds(self):
        with self.assertRaises(ValueError):
            self.data("open", name="Alpha", terms={"base_currency": "USD"})
        with self.assertRaises(ValueError):
            self.data("open", name="Beta", terms={"base_currency": "USD"}, source="desk")
        self.assertEqual(self.fund.run({"operation": "value", "name": "Gone"}).to_dict()["state"], "UNAVAILABLE")
        self.assertEqual(self.data("value", name="Alpha")["not_valued"], "nothing has been recorded yet")


if __name__ == "__main__":
    unittest.main()
