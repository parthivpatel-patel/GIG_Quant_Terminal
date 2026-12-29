"""Independent references for derivatives books, fund accounting and rates intelligence."""
from __future__ import annotations

import itertools
import math
import unittest
from datetime import date, timedelta
from fractions import Fraction

import numpy as np

from gig.options import books
from gig.options.analytics import black_scholes
from gig.portfolio import fund_accounting as fund
from gig.research import macro


class DerivativesBookTests(unittest.TestCase):
    def test_surface_recovers_known_parameters_and_has_no_static_arbitrage(self):
        k, rho, eta, gamma = np.linspace(-.6, .5, 9), -.45, .9, .35
        slices = [{"ttm": t, "log_moneyness": k.tolist(), "total_variance": books._ssvi(k, theta, rho, eta, gamma).tolist()}
                  for t, theta in ((.1, .005), (.5, .022), (1., .041), (2., .085))]
        result = books.fit_ssvi(slices)
        for name, value in (("rho", rho), ("eta", eta), ("gamma", gamma)):
            self.assertAlmostEqual(result["parameters"][name], value, places=4)
        self.assertLess(result["volatility_rmse"], 1e-6)
        noisy = [{**row, "total_variance": (np.array(row["total_variance"])*(1+.2*np.sin(17*k+i*2.4))).tolist()}
                 for i, row in enumerate(slices)]
        fitted = books.fit_ssvi(noisy)
        p, grid = fitted["parameters"], np.linspace(-3, 3, 2401)
        step, previous = grid[1]-grid[0], np.zeros(len(grid))
        for row in fitted["slices"]:
            w = books._ssvi(grid, row["atm_total_variance"], p["rho"], p["eta"], p["gamma"])
            self.assertGreaterEqual((w-previous).min(), -1e-12)
            previous = w
            first, second = np.gradient(w, step), np.gradient(np.gradient(w, step), step)
            density = (1-grid*first/(2*w))**2-first**2/4*(1/w+.25)+second/2
            self.assertGreater(density[3:-3].min(), -1e-6)

    def test_greek_hedge_matches_exhaustive_search(self):
        book, tolerance = {"delta": 37., "vega": -21.}, {"delta": 3., "vega": 2.}
        table, cost = np.array([[5., -3., 2.], [1., 4., 2.5]]), np.array([1., 1.4, .8])
        result = books.greek_hedge(book, [{"name": f"I{j}", "greeks": {"delta": table[0, j], "vega": table[1, j]},
                                           "cost": cost[j], "max_contracts": 12} for j in range(3)], tolerance)
        best = min(float(np.abs(n) @ cost) for n in itertools.product(range(-12, 13), repeat=3)
                   if abs(37+table[0] @ n) <= 3 and abs(-21+table[1] @ n) <= 2)
        self.assertAlmostEqual(result["hedge_cost"], best, places=9)
        with self.assertRaisesRegex(ValueError, "no whole-contract hedge"):
            books.greek_hedge({"delta": 100}, [{"name": "X", "greeks": {"delta": 1}, "cost": 1, "max_contracts": 5}], {"delta": 1})

    def test_structure_matches_exhaustive_search_and_respects_loss_at_every_price(self):
        quotes = [("PUT", 95., 2.0, 2.2), ("CALL", 100., 3.8, 4.), ("CALL", 105., 1.9, 2.1), ("CALL", 110., .9, 1.)]
        prices, fee, limit = np.array([85., 96., 103., 107., 112., 121.]), .5, 600.

        def profit(at, n):
            total = np.zeros(len(at))
            for (kind, strike, bid, ask), c in zip(quotes, n, strict=True):
                value = np.maximum(at-strike, 0) if kind == "CALL" else np.maximum(strike-at, 0)
                total += 100*c*(value-(ask if c > 0 else bid))-fee*abs(c)
            return total

        knots, best = np.array([0., 95, 100, 105, 110, 1e5]), 0.
        for n in itertools.product(range(-3, 4), repeat=4):
            if sum(c != 0 for c in n) <= 3 and sum(n[1:]) >= 0 and profit(knots, n).min() >= -limit-1e-9:
                best = max(best, float(profit(prices, n).mean()))
        result = books.option_structure([dict(zip(("kind", "strike", "bid", "ask"), q, strict=True)) for q in quotes],
                                        prices.tolist(), max_loss=limit, max_contracts=3, max_legs=3, fee=fee)
        self.assertGreater(best, 0)
        self.assertAlmostEqual(result["expected_profit"], best, places=6)
        held = [next((leg["quantity"] for leg in result["legs"] if (leg["kind"], leg["strike"]) == q[:2]), 0) for q in quotes]
        self.assertAlmostEqual(result["max_loss"], -float(profit(knots, held).min()), places=6)
        self.assertLessEqual(result["max_loss"], limit+1e-6)
        fair = books.option_structure([{"kind": "CALL", "strike": 100, "bid": 1, "ask": 5}], [98, 103], max_loss=500)
        self.assertEqual((fair["state"], fair["legs"]), ("NO_POSITIVE_EXPECTED_STRUCTURE", []))

    def test_volatility_premium_uses_no_later_returns_and_separates_rich_from_fair(self):
        returns = np.random.default_rng(3).normal(0, .2/math.sqrt(252), 1500)
        result = books.volatility_premium(returns.tolist(), [{"days": 10, "volatility": .2}, {"days": 21, "volatility": .4}])
        fair, rich = result["terms"]
        self.assertEqual((fair["state"], rich["state"]), ("WITHIN_FORECAST_ERROR", "RICH"))
        self.assertAlmostEqual(fair["forecast_volatility"], .2, delta=.03)
        self.assertEqual(result["largest_premium_days"], 21)
        with self.assertRaisesRegex(ValueError, "too little history"):
            books.volatility_premium(returns[:300].tolist(), [{"days": 63, "volatility": .2}])

    def test_hedge_simulation_agrees_with_theory(self):
        fair = books.hedge_simulation(100, 105, .5, implied_volatility=.25, realized_volatility=.25, rate=.03, drift=.1,
                                      quantity=-1, rebalances=63, paths=20000, seed=5)
        self.assertAlmostEqual(fair["premium"], black_scholes(100, 105, .03, 0, .25, .5, True)["price"], places=9)
        self.assertLess(abs(fair["mean_profit"]), 5*fair["standard_error"]+.02)
        finer = books.hedge_simulation(100, 105, .5, implied_volatility=.25, realized_volatility=.25, rate=.03, drift=.1,
                                       quantity=-1, rebalances=252, paths=20000, seed=5)
        self.assertAlmostEqual(finer["profit_deviation"]/fair["profit_deviation"], .5, delta=.05)
        edge = books.hedge_simulation(100, 100, .5, implied_volatility=.3, realized_volatility=.2, call=False, quantity=-1,
                                      rebalances=126, hedge_volatility=.2, paths=20000, seed=9)
        self.assertAlmostEqual(edge["mean_profit"], edge["volatility_edge_at_expiry"], delta=5*edge["standard_error"]+.01)
        costly = books.hedge_simulation(100, 100, .5, implied_volatility=.2, realized_volatility=.2, cost_bps=10, rebalances=126,
                                        paths=5000, seed=9)
        banded = books.hedge_simulation(100, 100, .5, implied_volatility=.2, realized_volatility=.2, cost_bps=10, rebalances=126,
                                        delta_band=.1, paths=5000, seed=9)
        self.assertLess(banded["mean_cost"], costly["mean_cost"])

    def test_expiry_plan_matches_simulated_delivery(self):
        legs = [("PUT", 95., -10), ("PUT", 90., 10), ("CALL", 105., -8)]
        result = books.expiry_plan([dict(zip(("kind", "strike", "quantity"), leg, strict=True)) for leg in legs], 99, .05, .4,
                                   shares=500, cash=50000, rate=.02)
        z = np.random.default_rng(1).standard_normal(400000)
        price = 99*np.exp((.02-.08)*.05+.4*math.sqrt(.05)*z)
        shares, cash = np.full(len(z), 500.), np.full(len(z), 50000.)
        for kind, strike, n in legs:
            used = price > strike if kind == "CALL" else price < strike
            change = 100*n*(1 if kind == "CALL" else -1)*used
            shares, cash = shares+change, cash-change*strike
        self.assertAlmostEqual(result["expected_shares_after"], shares.mean(), delta=4)
        self.assertAlmostEqual(result["probability_of_cash_shortfall"], np.mean(cash < 0), delta=.004)
        self.assertEqual(result["largest_cash_shortfall"], -cash.min())
        self.assertAlmostEqual(sum(row["probability"] for row in result["regions"]), 1, places=12)
        self.assertEqual({p["strike"]: p["short_contracts"] for p in result["pins"]}, {90.: 0, 95.: 10, 105.: 8})


class FundAccountingTests(unittest.TestCase):
    EVENTS = [{"kind": "BUY", "date": "2026-01-02", "quantity": "10", "price": "100", "fee": "0", "fx": "1"},
              {"kind": "BUY", "date": "2026-02-02", "quantity": "10", "price": "130", "fee": "0", "fx": "1.2"},
              {"kind": "SELL", "date": "2026-03-02", "quantity": "10", "price": "120", "fee": "0", "fx": "1.1"}]

    def test_lot_methods_and_currency_split_by_hand(self):
        def gain(method):
            r = fund.lot_accounting(self.EVENTS, method=method, mark={"price": "120", "fx": "1.1"})
            return r["realized_gain"], r["realized_currency_gain"], r["total_gain"]

        # Oldest lot: 10*(120*1.1-100*1). Newest and dearest lot: 10*(120*1.1-130*1.2).
        self.assertEqual(gain("FIFO"), ("320", "100", "80"))
        self.assertEqual(gain("LIFO"), ("-240", "-130", "80"))
        self.assertEqual(gain("HIFO"), ("-240", "-130", "80"))
        # Pooled lot: 20 shares costing 2560 in base currency.
        self.assertEqual(gain("AVERAGE")[::2], ("40", "80"))
        with self.assertRaisesRegex(ValueError, "exceeds the position"):
            fund.lot_accounting([*self.EVENTS, {**self.EVENTS[2], "quantity": "11"}])
        with self.assertRaisesRegex(ValueError, "decimal string"):
            fund.lot_accounting([{**self.EVENTS[0], "price": 100.1}])

    def test_split_and_dividend_change_shares_and_income_only(self):
        r = fund.lot_accounting([self.EVENTS[0], {"kind": "SPLIT", "date": "2026-01-10", "ratio": "3"},
                                 {"kind": "DIVIDEND", "date": "2026-01-11", "amount_per_share": "0.1", "fx": "2"}],
                                mark={"price": "40", "fx": "1"})
        self.assertEqual((r["quantity"], r["cost_basis"], r["dividend_income"], r["unrealized_gain"]), ("30", "1000", "6", "200"))

    def test_nav_roll_by_hand(self):
        profit = {"realized": "30000", "unrealized": "80000", "income": "0", "financing": "-6000", "expenses": "-4000"}
        r = fund.fund_nav("1000000", "10000", 73, profit, high_water_mark="102", management_fee_rate="0.02",
                          performance_fee_rate="0.2", subscriptions="107680", redemptions="0")
        # Fee 1,000,000*2%*73/365 = 4,000; NAV 1,096,000; gain above 102 per unit is 7.6 on 10,000 units.
        self.assertEqual((r["management_fee"], r["performance_fee"], r["unit_price"]), ("4000", "15200", "108.08"))
        self.assertEqual((r["closing_nav"], r["new_high_water_mark"]), ("1188480", "108.08"))
        residual = Fraction(r["closing_nav"])-Fraction(r["closing_units"])*Fraction(r["unit_price"])
        self.assertEqual(Fraction(r["unit_rounding_residual"]), residual)
        below = fund.fund_nav("1000000", "10000", 73, profit, high_water_mark="120", performance_fee_rate="0.2")
        self.assertEqual((below["performance_fee"], below["new_high_water_mark"]), ("0", "120"))

    def test_returns_match_definitions(self):
        start = date(2025, 1, 1)
        day = [(start+timedelta(days=d)).isoformat() for d in (0, 180, 365)]
        values = [{"date": day[0], "value": "100"}, {"date": day[1], "value": "120"}, {"date": day[2], "value": "198"}]
        r = fund.fund_returns(values, flows=[{"date": day[1], "amount": "60"}])
        self.assertAlmostEqual(r["time_weighted_return"], 1.2*1.1-1, places=12)
        rate = r["annual_money_weighted_return"]
        self.assertAlmostEqual(100*(1+rate)**(365/365.25)+60*(1+rate)**(185/365.25), 198, places=9)
        self.assertAlmostEqual(r["modified_dietz_return"], 38/(100+60*185/365), places=12)
        gap = fund.fund_returns([values[0], values[2]], flows=[{"date": day[1], "amount": "60"}])
        self.assertIsNone(gap["time_weighted_return"])
        self.assertEqual(gap["flow_dates_without_valuation"], [day[1]])

    def test_attribution_adds_up_and_matches_one_period_formula(self):
        rng = np.random.default_rng(4)
        periods = []
        for _ in range(6):
            w, b = rng.dirichlet(np.ones(4)), rng.dirichlet(np.ones(4))
            w[-1], b[-1] = 1-w[:-1].sum(), 1-b[:-1].sum()
            periods.append({"segments": [dict(zip(("segment", "portfolio_weight", "benchmark_weight", "portfolio_return", "benchmark_return"),
                                                  (f"S{i}", *map(float, (w[i], b[i], *rng.normal(0, .05, 2)))), strict=True)) for i in range(4)]})
        r = fund.performance_attribution(periods)
        wealth = [math.prod(1+sum(s[f"{side}_weight"]*s[f"{side}_return"] for s in p["segments"]) for p in periods)-1
                  for side in ("portfolio", "benchmark")]
        self.assertAlmostEqual(r["active_return"], wealth[0]-wealth[1], places=12)
        self.assertAlmostEqual(r["allocation"]+r["selection"]+r["interaction"], r["active_return"], places=12)
        one = fund.performance_attribution(periods[:1])
        rows = periods[0]["segments"]
        index = sum(s["benchmark_weight"]*s["benchmark_return"] for s in rows)
        self.assertAlmostEqual(one["allocation"], sum((s["portfolio_weight"]-s["benchmark_weight"])*(s["benchmark_return"]-index)
                                                      for s in rows), places=12)


class MacroTests(unittest.TestCase):
    def test_curve_recovers_known_factors_and_consistent_forwards(self):
        t, decay = np.array([.25, .5, 1, 2, 3, 5, 7, 10, 20, 30]), .6
        load = (1-np.exp(-decay*t))/(decay*t)
        r = macro.fit_yield_curve(t.tolist(), (.045-.012*load+.02*(load-np.exp(-decay*t))).tolist())
        for key, value in (("level", .045), ("slope", -.012), ("curvature", .02)):
            self.assertAlmostEqual(r[key], value, places=6)
        self.assertAlmostEqual(r["decays"][0], decay, places=4)

        def zero(x):
            y = (1-math.exp(-decay*x))/(decay*x)
            return .045-.012*y+.02*(y-math.exp(-decay*x))

        for row in r["curve"]:
            x, h = row["tenor"], 1e-5
            self.assertAlmostEqual(row["instantaneous_forward"], ((x+h)*zero(x+h)-(x-h)*zero(x-h))/(2*h), places=5)

    def test_policy_path_recovers_the_rates_that_built_the_prices(self):
        # April has 30 days: a cut effective on the 16th leaves 15 days at each rate.
        april = 100-100*(15*.04+15*.0375)/30
        june = 100-100*(10*.0375+20*.03625)/30
        r = macro.policy_expectations(.04, [{"date": "2026-04-15", "price": april}, {"date": "2026-06-10", "price": june}])
        self.assertAlmostEqual(r["first_change_bps"], -25, places=6)
        self.assertAlmostEqual(r["final_implied_rate"], .03625, places=9)
        halves = {round(o["change_bps"]): o["probability"] for o in r["meetings"][1]["outcomes"]}
        self.assertAlmostEqual(halves[-25], .5, places=6)
        self.assertAlmostEqual(halves[0], .5, places=6)
        with self.assertRaisesRegex(ValueError, "NEXT_MONTH"):
            macro.policy_expectations(.04, [{"date": "2026-04-28", "price": 96}])

    def test_event_pool_and_calibration(self):
        def market(name, yes, weight=1., half=.01):
            return {"name": name, "weight": weight, "quotes": {"YES": {"bid": yes-half, "ask": yes+half},
                                                               "NO": {"bid": 1-yes-half, "ask": 1-yes+half}}}

        r = macro.event_probability([market("A", .8, 3.), market("B", .5)])
        self.assertAlmostEqual(r["probabilities"]["YES"], 1/(1+math.exp(-.75*math.log(4))), places=9)
        self.assertAlmostEqual(r["cross_market_price_gap"], 1-(.51+.21), places=9)
        self.assertEqual(macro.event_probability([market("A", .8)])["cross_market_price_gap"], 0)
        history = [{"probability": p, "occurred": i < 10*p} for p in (.2, .8) for i in range(10)]
        score = macro.event_probability([market("A", .8)], history=history)["calibration"]
        self.assertAlmostEqual(score["brier_score"], .16, places=12)
        self.assertAlmostEqual(score["calibration_error"], 0, places=12)
        self.assertAlmostEqual(score["brier_skill"], 1-.16/.25, places=12)


if __name__ == "__main__":
    unittest.main()
