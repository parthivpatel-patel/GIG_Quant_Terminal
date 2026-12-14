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

    def marked(self, limit="804", **updates):
        for run, right in zip(self.runs, ("CALL", "PUT"), strict=True):
            run.update(valuation_clock="2025-01-01T00:00:00Z", request={"rate": .02, "dividend_yield": .01})
            for leg in run["rows"]:
                leg.update(expiry="2025-02-01T00:00:00Z", implied_volatility=.2, multiplier=100, right=right)
        return self.evaluate(pre_expiry={"max_loss_usd": limit, "days": 10, "shocks": [
            {"spot_bps": -2000, "iv_bps": 300}, {"spot_bps": 2000, "iv_bps": -100}], **updates})

    def test_pre_expiry_reference_and_independent_shocks(self):
        from math import exp, log, sqrt
        from statistics import NormalDist

        def call(spot, strike, volatility):
            t = 21 / 365
            z = (log(spot / strike) + (.01 + volatility**2 / 2) * t) / (volatility * sqrt(t))
            cdf = NormalDist().cdf
            return spot * exp(-.01 * t) * cdf(z) - strike * exp(-.02 * t) * cdf(z - volatility * sqrt(t))

        report = self.marked()["pre_expiry"]
        expected = 100 * (call(80, 100, .23) - call(80, 110, .23)) - 201
        self.assertAlmostEqual(float(report["per_unit"][0]["scenarios"][0]["pnl_usd"]), expected, places=8)
        self.assertEqual([r["spot_bps"] for r in report["witness"]], [-2000, 2000])
        self.assertLess(float(report["minimum_sampled_pnl_usd"]), -800)
        limited = self.marked("403")
        self.assertEqual([row["units"] for row in limited["allocation"]], [1, 1])
        self.assertEqual(limited["pre_expiry"]["additional_rejections"], 1)
        flat = self.marked("399")
        self.assertEqual(flat["selection"], "ABSTAIN")
        self.assertEqual(flat["pre_expiry"]["witness"], [])
        self.assertEqual(flat["pre_expiry"]["additional_rejections"], 2)

    def test_stress_invalid_clocks_volatility_and_limits(self):
        for terms in [dict(days=31), dict(days=True), dict(limit="-1"),
                      dict(shocks=[dict(spot_bps=0, iv_bps=20)] * 2),
                      dict(shocks=[dict(spot_bps=0, iv_bps=-2000), dict(spot_bps=0, iv_bps=0)])]:
            with self.subTest(terms), self.assertRaises(ValueError):
                self.marked(**terms)

    def test_same_name_reprices_jointly(self):
        from gig.options.vertical_stress import adverse_marks

        total, witness = adverse_marks({"A": [(0, [Decimal(5), Decimal(-3)]),
                                              (1, [Decimal(-4), Decimal(2)])]},
                                       (1, 1), [(-500, 0), (500, 0)])
        self.assertEqual(total, -1)
        self.assertEqual(witness[0]["spot_bps"], 500)

    def test_shocked_dollar_delta_matches_price_derivative_and_prevents_cross_name_netting(self):
        from math import exp, log, sqrt
        from statistics import NormalDist

        def price(spot):
            vol = .19
            t = 21/365
            std = vol*sqrt(t)
            def call(k):
                z = (log(spot/k) + (.01+vol*vol/2)*t)/std
                return (spot*exp(-.01*t)*NormalDist().cdf(z)
                        - k*exp(-.02*t)*NormalDist().cdf(z-std))
            return 100*(call(100)-call(110))

        cash_delta = (price(120.0001)-price(119.9999))/.0002*120
        result = self.marked(max_gross_delta_usd="1000")["shocked_delta"]
        self.assertAlmostEqual(float(result["per_unit"][0]["scenarios"][1]["signed_delta_usd"]), cash_delta, places=5)
        a, b = result["witness"]
        self.assertEqual((a["spot_bps"], b["spot_bps"]), (2000, -2000))
        self.assertLess(Decimal(b["signed_delta_usd"]), 0)
        gross = Decimal(a["signed_delta_usd"]) - Decimal(b["signed_delta_usd"])
        self.assertEqual(gross, Decimal(result["gross_delta_usd"]))
        smaller = self.marked(max_gross_delta_usd="500")
        self.assertEqual([r["units"] for r in smaller["allocation"]], [1, 1])
        self.assertEqual(smaller["shocked_delta"]["additional_rejections"], 1)
        flat = self.marked(max_gross_delta_usd="0")
        self.assertEqual(flat["selection"], "ABSTAIN")
        self.assertEqual(flat["shocked_delta"]["witness"], [])
        self.assertNotIn("shocked_delta", self.marked())
        for bad in (-1, 500, "-1", "NaN", None, True):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.marked(max_gross_delta_usd=bad)

    def test_same_underlying_delta_netting_precedes_absolute_value(self):
        from gig.options.vertical_stress import gross_delta

        risk, witness = gross_delta({"A": [(0, [Decimal(-7), Decimal(4)]),
                                           (1, [Decimal(6), Decimal(-1)])]}, (1, 1), [(-100, 0), (100, 0)])
        self.assertEqual(risk, 3)
        self.assertEqual(witness[0]["spot_bps"], 100)

    def test_offset_is_not_credit_towards_budgets_or_expiry_selection(self):
        terms = {"lot_size": 1, "max_shares_per_name": 10}
        original = self.marked(max_gross_delta_usd="1000")
        diagnostic = self.marked(max_gross_delta_usd="1000", offset_review=terms)
        review = diagnostic.pop("offset_review")
        self.assertEqual(diagnostic, original)
        self.assertEqual(len(review["selected"]), 2)
        self.assertFalse(review["funding_assessed"] or review["trading_approved"] or review["orders_submitted"])
        for row in review["per_unit"] + review["selected"]:
            self.assertLessEqual(row["after_usd"], row["before_usd"])
            self.assertLessEqual(abs(row["signed_shares"]), 10)
            self.assertTrue(row["witnesses"])
        refused = self.marked(max_gross_delta_usd="0", offset_review=terms)
        self.assertEqual(refused["selection"], "ABSTAIN")
        self.assertEqual(refused["offset_review"]["selected"], [])
        self.assertEqual(len(refused["offset_review"]["per_unit"]), 2)
        for value in (None, {}, {"lot_size": 1, "max_shares_per_name": -1}, {**terms, "lot_size": True}):
            with self.assertRaises(ValueError):
                self.marked(offset_review=value)

    def test_static_minimax_matches_exhaustive_whole_lot_reference(self):
        from fractions import Fraction
        from random import Random

        from gig.options.vertical_stress import minimize_delta

        rng = Random(48)
        pairs = [(-2500, 0), (0, 100), (5000, -200)]
        for _ in range(120):
            values = [rng.randint(-5000, 5000) for _ in pairs]
            lot, cap = rng.randint(1, 9), rng.randint(0, 50)
            selected = minimize_delta(100, pairs, values, (lot, cap))
            best = min((max(abs(value + q*lot*spot) for value, spot in zip(values, (75, 100, 150), strict=True)),
                        abs(q*lot), q*lot) for q in range(-(cap//lot), cap//lot+1))
            self.assertEqual(selected["signed_shares"], best[2])
            self.assertEqual(Fraction(selected["after_usd_fraction"]), best[0])
        tied = minimize_delta(100, [(0, 100), (0, 0)], [50, 50], (1, 100000000))
        self.assertEqual(tied["signed_shares"], 0)
        self.assertEqual(len(tied["witnesses"]), 2)
