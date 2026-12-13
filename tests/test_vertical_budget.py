"""Hand-priced debit vertical scenarios, independent of any venue data."""
from copy import deepcopy
from decimal import Decimal
from unittest import TestCase

from gig.options.vertical_budget import allocate_verticals


class VerticalBudgetTests(TestCase):
    def setUp(self):
        self.runs, self.rows = [], []
        for name, right, strike, vega in (("A", "CALL", 110, 4), ("B", "PUT", 90, -4)):
            self.runs.append({"run_id": name, "spot": 100, "rows": [
                {"contract_id": name+"L", "strike": 100, "ask": 3},
                {"contract_id": name+"S", "strike": strike, "bid": 1}]})
            self.rows.append({"options_run_id": name, "underlying_id": name, "expiry": "same",
                              "long_contract_id": name+"L", "short_contract_id": name+"S",
                              "structure": "DEBIT_"+right+"_VERTICAL", "multiplier": 100,
                              "modeled_greeks": dict(delta=2, vega=vega, theta=1, rho=1, gamma=1)})
        self.policy = dict(ranks=[2, 1], max_units_each=3, max_debit_usd="804", entry_fee_per_contract_usd="0.50",
                           max_abs_vega_usd="0", spot_shocks_bps=[2000, -2000])

    def evaluate(self, **changes):
        return allocate_verticals(self.rows, self.runs, {**self.policy, **changes})

    def test_joint_budget_vega_neutral_fee_and_flat_benchmark(self):
        result = self.evaluate()
        # Equal quantities are necessary for vega neutrality. At either extreme
        # one pair pays 1000 and costs 402 including four half-dollar fees.
        self.assertEqual([row["units"] for row in result["allocation"]], [2, 2])
        self.assertEqual(result["grid_size"], 16)
        self.assertEqual(result["feasible_combinations"], 3)
        self.assertEqual(Decimal(result["worst_sampled_pnl_usd"]), 1196)
        self.assertEqual(Decimal(result["loss_bound_at_expiry_usd"]), 804)
        self.assertEqual(Decimal(result["entry_fees_usd"]), 4)
        self.assertEqual(result["modeled_greeks_by_underlying"]["A"]["vega"], 8)
        self.assertEqual(Decimal(result["parallel_vega_usd_per_point"]), 0)
        self.assertFalse(result["trading_approved"])
        lower = self.evaluate(max_debit_usd="803.999999999999")
        self.assertEqual(Decimal(lower["worst_sampled_pnl_usd"]), 598)
        flat = self.evaluate(spot_shocks_bps=[-2000, 0, 2000])
        self.assertEqual(flat["selection"], "ABSTAIN")
        self.assertEqual(Decimal(flat["debit_including_fees_usd"]), 0)

    def test_malformed_grids_overlap_and_mixed_expiry_rejected(self):
        for bad in ({"ranks": [1, 1]}, {"max_units_each": True}, {"spot_shocks_bps": [0, 0]},
                    {"entry_fee_per_contract_usd": "NaN"}, {"max_debit_usd": 12.5}, {"spot_shocks_bps": [-10001, 0]}):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.evaluate(**bad)
        self.rows.append(deepcopy(self.rows[1]))
        with self.assertRaisesRegex(ValueError, "overlapping"):
            self.evaluate(ranks=[2, 3])
        with self.assertRaisesRegex(ValueError, "4096"):
            self.evaluate(ranks=[1, 2, 3], max_units_each=20)
        self.rows[0]["expiry"] = "other"
        with self.assertRaisesRegex(ValueError, "expiry"):
            self.evaluate()

    def test_independent_terminal_prices_expose_parallel_overstatement(self):
        original = self.evaluate()
        self.assertNotIn("expiry_stress", original)
        stress = self.evaluate(max_expiry_loss_usd="804")["expiry_stress"]
        self.assertEqual(Decimal(stress["minimum_pnl_usd"]), -804)
        self.assertEqual(Decimal(stress["sample_optimism_usd"]), 2000)
        self.assertEqual([Decimal(row["pnl_usd"]) for row in stress["witness"]], [-402, -402])
        self.assertEqual([Decimal(row["spot_usd"]) for row in stress["witness"]], [0, 100])
        one = self.evaluate(max_expiry_loss_usd="402")
        self.assertEqual(one["expiry_stress"]["additional_rejections"], 1)
        self.assertEqual([row["units"] for row in one["allocation"]], [1, 1])
        flat = self.evaluate(max_expiry_loss_usd="401.999999999999")
        self.assertEqual(flat["selection"], "ABSTAIN")
        self.assertEqual(flat["expiry_stress"]["additional_rejections"], 2)
        self.assertEqual(Decimal(flat["expiry_stress"]["minimum_pnl_usd"]), 0)
        self.assertFalse(flat["trading_approved"])

    def test_same_underlying_shares_one_terminal_price_and_has_an_interior_minimum(self):
        self.rows[1].update(underlying_id="A", options_run_id="A")
        put = self.runs.pop()["rows"]
        put[0]["strike"], put[1]["strike"] = 102.5, 92.5
        self.runs[0]["rows"].extend(put)
        result = self.evaluate(max_expiry_loss_usd="304")
        stress = result["expiry_stress"]
        self.assertEqual([r["units"] for r in result["allocation"]], [2, 2])
        self.assertEqual(len(stress["witness"]), 1)
        self.assertEqual(stress["witness"][0]["knots_checked"], 5)
        # Separate half-dollar grid oracle. Both tails pay $1,000 per pair
        # and the region between the two inside strikes pays only $250.
        def payoff(s):
            return 200 * (min(10, max(0, s-100)) + min(10, max(0, 102.5-s))) - 804
        floor = min(payoff(i/2) for i in range(501))
        self.assertEqual(Decimal(stress["minimum_pnl_usd"]), floor)
        self.assertEqual(Decimal(stress["witness"][0]["spot_usd"]), 100)
        tighter = self.evaluate(max_expiry_loss_usd="303.999999999999")
        self.assertEqual([r["units"] for r in tighter["allocation"]], [1, 1])

    def test_expiry_limit_requires_exact_nonnegative_budget_and_debit_order(self):
        for bad in (-1, "NaN", True, 4., "-0.00001"):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.evaluate(max_expiry_loss_usd=bad)
        self.runs[0]["rows"][0]["strike"] = 111
        with self.assertRaisesRegex(ValueError, "ordering"):
            self.evaluate(max_expiry_loss_usd="1")
