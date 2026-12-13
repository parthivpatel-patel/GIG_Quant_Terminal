"""Independent cash-flow cases for the scheduled outcome cost grid."""
import unittest
from decimal import Decimal, localcontext

from gig.research.path_costs import cost_grid, path_costs


class PathCostTests(unittest.TestCase):
    def setUp(self):
        self.book = {"size_id": "size", "dataset_id": "decision", "rows": [
            {"instrument_id": "LONG", "side": "buy", "quantity": "2", "reference_price": "100"},
            {"instrument_id": "SHORT", "side": "sell", "quantity": "3", "reference_price": "50"}]}
        self.outcome = {"size_id": "size", "dataset_id": "decision",
                        "return_basis": "SIGNED_FIXED_UNITS_FROM_ENTRY_CLOSE_EXCLUDING_COSTS", "rows": [
                            {"instrument_id": "LONG", "side": "buy", "outcome": "TAKE_PROFIT", "path_return": .1},
                            {"instrument_id": "SHORT", "side": "sell", "outcome": "HORIZON", "path_return": .2}]}

    def test_both_legs_use_unsigned_traded_value_and_short_profit_reduces_cover_cost(self):
        with localcontext() as ctx:
            ctx.prec = 4
            result = path_costs(self.book, self.outcome, [0, 10, 100])
        # Long 200 -> 220. Short sale 150, buy to cover 120.
        self.assertEqual(Decimal(result["turnover"]), 690)
        self.assertEqual(Decimal(result["gross_change"]), 50)
        self.assertEqual(Decimal(result["scenarios"][1]["modeled_cost"]), Decimal("0.69"))
        self.assertEqual(Decimal(result["scenarios"][1]["net_change"]), Decimal("49.31"))
        self.assertAlmostEqual(float(result["break_even_one_way_bps"]), 50/690*10000)

    def test_partial_paths_do_not_generate_costs_or_zero_returns(self):
        self.outcome["rows"][1].update(outcome="PARTIAL_PATH", path_return=.99)
        self.outcome["rows"][0].update(outcome="STOP_LOSS", path_return=-.1)
        partial = path_costs(self.book, self.outcome, [10])
        self.assertEqual(partial["state"], "PARTIAL")
        self.assertEqual(Decimal(partial["covered_entry"]), 200)
        self.assertEqual(Decimal(partial["total_entry"]), 350)
        self.assertEqual(Decimal(partial["scenarios"][0]["net_change"]), Decimal("-20.38"))
        self.assertIsNone(partial["break_even_one_way_bps"])
        self.outcome["rows"][0].update(outcome="NO_FORWARD_PATH", path_return=None)
        unknown = path_costs(self.book, self.outcome, [10])
        self.assertEqual(unknown["state"], "UNAVAILABLE")
        self.assertIsNone(unknown["turnover"])
        self.assertIsNone(unknown["scenarios"][0]["net_change"])

    def test_reject_ambiguous_inputs_and_impossible_exit(self):
        for invalid in ([0, 0], [], [1.5], [False], [-1], [1001], [2, 1], list(range(13)), None):
            with self.subTest(grid=invalid), self.assertRaises(ValueError):
                cost_grid(invalid)
        self.outcome["rows"][1]["path_return"] = 1.01
        with self.assertRaisesRegex(ValueError, "terminal"):
            path_costs(self.book, self.outcome, [0])
        self.outcome["rows"][1]["instrument_id"] = "LONG"
        with self.assertRaisesRegex(ValueError, "position"):
            path_costs(self.book, self.outcome, [0])


class HoldingCostTests(unittest.TestCase):
    def setUp(self):
        self.policy = {"annual_long_funding_bps": 365, "annual_short_borrow_bps": 1095}
        self.book = {"size_id": "s", "dataset_id": "d", "rows": [
            {"instrument_id": x, "side": side, "quantity": "100", "reference_price": "100"}
            for x, side in [("a", "buy"), ("b", "sell")]]}
        self.report = {"size_id": "s", "dataset_id": "d", "mark_method": "FROZEN_RAW_ENTRY_V2",
                       "decision_as_of": "2024-02-28T12:00:00Z", "as_of": "2024-03-03T12:00:00Z",
                       "return_basis": "SIGNED_FIXED_UNITS_FROM_ENTRY_CLOSE_EXCLUDING_COSTS",
                       "rows": [{"instrument_id": x, "side": side, "entry_mark": "100", "outcome": "HORIZON",
                                 "exit_mark": mark, "path_return": .01, "last_observed_at": end}
                                for x, side, mark, end in [("a", "buy", "101", "2024-03-01T12:00:00Z"),
                                                           ("b", "sell", "99", "2024-03-02T00:00:00Z")]]}

    def costs(self):
        return path_costs(self.book, self.report, [0, 10], carry=self.policy)

    def test_asymmetric_holding_periods_leap_day_and_cost_break_even(self):
        with localcontext() as ctx:
            ctx.prec = 3
            result = self.costs()
        # $10k long costs $1/day over two days. $10k short costs $3/day over 2.5 days.
        self.assertEqual(Decimal(result["carry"]["long_funding"]), 2)
        self.assertEqual(Decimal(result["carry"]["short_borrow"]), Decimal("7.5"))
        self.assertEqual(Decimal(result["gross_change"]), 200)
        self.assertEqual(Decimal(result["scenarios"][1]["net_change"]), Decimal("150.5"))
        self.assertEqual(Decimal(result["break_even_one_way_bps"]), Decimal("47.625"))
        self.assertFalse(result["executed_costs_observed"])

    def test_partial_paths_and_invalid_clocks(self):
        for end in ("2024-02-28T12:00:00Z", "2024-03-03T12:00:00.000000001Z"):
            self.report["rows"][0]["last_observed_at"] = end
            with self.assertRaises(ValueError):
                self.costs()
        self.report["rows"][0]["outcome"] = "PARTIAL_PATH"
        self.assertEqual(self.costs()["state"], "PARTIAL")
        self.assertEqual(Decimal(self.costs()["carry"]["total"]), Decimal("7.5"))
        self.report["rows"][1]["outcome"] = "NO_FORWARD_PATH"
        self.assertIsNone(self.costs()["carry"]["total"])
        self.assertIsNone(self.costs()["scenarios"][0]["net_change"])

    def test_scenario_requires_explicit_bounded_assumptions_and_raw_marks(self):
        for bad in [{}, {**self.policy, "annual_short_borrow_bps": True}, {**self.policy, "annual_long_funding_bps": -1}]:
            with self.assertRaises(ValueError):
                path_costs(self.book, self.report, [0], carry=bad)
        self.report["mark_method"] = "CHAINED_ADJUSTED_RETURNS_V2"
        with self.assertRaises(ValueError):
            self.costs()
