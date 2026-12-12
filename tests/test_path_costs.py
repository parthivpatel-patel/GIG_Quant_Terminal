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
