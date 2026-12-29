"""Independent references for dynamic allocation and institutional risk calculators."""
from __future__ import annotations

import math
import unittest

import numpy as np
from scipy.optimize import linprog, minimize
from scipy.stats import genpareto, norm

from gig.portfolio import dynamic, qp
from gig.risk import institutional


def covariance(n: int, seed: int, scale: float = 1.) -> np.ndarray:
    factor = np.random.default_rng(seed).normal(size=(n, n))
    return scale*(factor @ factor.T/n+.1*np.eye(n))


class QuadraticProgramTests(unittest.TestCase):
    def test_random_programs_match_an_independent_solver(self):
        for seed in range(12):
            rng = np.random.default_rng(seed)
            n = int(rng.integers(3, 9))
            p, q = covariance(n, seed), rng.normal(size=n)
            a, b = np.ones((1, n)), np.array([1.])
            g, h = np.vstack([-np.eye(n), np.eye(n)]), np.r_[np.zeros(n), np.full(n, .6)]
            found = qp.solve(p, q, a, b, g, h)
            other = minimize(lambda x, p=p, q=q: .5*x @ p @ x+q @ x, np.full(n, 1/n), jac=lambda x, p=p, q=q: p @ x+q,
                             bounds=[(0, .6)]*n, constraints={"type": "eq", "fun": lambda x: x.sum()-1},
                             method="SLSQP", options={"ftol": 1e-15, "maxiter": 500})
            self.assertAlmostEqual(found.objective, other.fun, places=8)
            np.testing.assert_allclose(found.x, other.x, atol=2e-5)
            self.assertGreaterEqual(found.inequality_multipliers.min(), 0)

    def test_linear_programs_and_infeasible_constraints(self):
        g, h = np.vstack([-np.eye(3), np.eye(3)]), np.r_[np.zeros(3), np.ones(3)]
        found = qp.solve(np.zeros((3, 3)), np.array([1., -2., .5]), np.ones((1, 3)), np.array([1.5]), g, h)
        np.testing.assert_allclose(found.x, [0, 1, .5], atol=1e-6)
        with self.assertRaisesRegex(ValueError, "infeasible"):
            qp.solve(np.eye(3), np.zeros(3), np.ones((1, 3)), np.array([4.]), g, h)


class DynamicAllocationTests(unittest.TestCase):
    def test_one_asset_plan_matches_grid_dynamic_programming(self):
        mu, variance, cost, aversion, horizon, decay = .01, .002, .004, 4., 5, .7
        result = dynamic.multi_period_allocation([mu, 0.], [[variance, 0.], [0., 1.]], linear_costs=[cost, cost],
                                                 horizon=horizon, half_life=-math.log(2)/math.log(decay),
                                                 risk_aversion=aversion)
        grid = np.linspace(0, 1, 401)
        value = np.zeros(len(grid))
        for t in reversed(range(horizon)):
            reward = mu*decay**t*grid-.5*aversion*variance*grid**2+value
            value = (reward[None, :]-cost*np.abs(grid[None, :]-grid[:, None])).max(axis=1)
        self.assertAlmostEqual(result["utility"], value[0], places=6)
        self.assertGreaterEqual(result["utility"], value[0]-1e-9)
        self.assertGreater(result["planning_gain"], 0)

    def test_planning_never_loses_to_the_repeated_single_period_policy(self):
        for seed in range(6):
            rng = np.random.default_rng(seed)
            n = 5
            result = dynamic.multi_period_allocation(
                (rng.normal(size=n)*.002).tolist(), covariance(n, seed, .0004).tolist(), linear_costs=[.001]*n, horizon=8,
                half_life=3, lower_bounds=[-.4]*n, upper_bounds=[.4]*n, current_weights=(rng.normal(size=n)*.1).tolist())
            self.assertGreaterEqual(result["planning_gain"], -1e-9)
            for row in result["path"]:
                self.assertLessEqual(row["gross"], 1+1e-6)
                self.assertLessEqual(max(abs(w) for w in row["weights"]), .4)

    def test_prohibitive_cost_means_no_trade(self):
        result = dynamic.multi_period_allocation([.01, .02], [[.04, 0.], [0., .09]], linear_costs=[1., 1.], horizon=3,
                                                 current_weights=[.2, .1], risk_aversion=1)
        for row in result["path"]:
            np.testing.assert_allclose(row["weights"], [.2, .1], atol=1e-6)

    def test_market_neutral_matches_the_closed_form_when_limits_are_slack(self):
        n = 6
        cov, mu = covariance(n, 3, .04), np.array([.01, -.02, .015, 0., -.01, .005])
        beta = np.array([1.1, .9, 1., 1.3, .7, .8])
        aversion = 50.
        a = np.vstack([np.ones(n), beta])
        system = np.block([[aversion*cov, a.T], [a, np.zeros((2, 2))]])
        expected = np.linalg.solve(system, np.r_[mu, 0., 0.])[:n]
        result = dynamic.market_neutral(mu.tolist(), cov.tolist(), factor_exposures=beta[:, None].tolist(), max_gross=10,
                                        max_name=5, risk_aversion=aversion)
        np.testing.assert_allclose(result["weights"], expected, atol=1e-7)
        self.assertAlmostEqual(sum(result["risk_contributions"]), 1.)
        self.assertLess(result["max_absolute_neutrality_error"], 1e-8)

    def test_market_neutral_respects_limits_and_refuses_impossible_neutrality(self):
        cov = covariance(4, 8, .04).tolist()
        result = dynamic.market_neutral([.5, .4, -.5, -.1], cov, max_gross=1., max_name=.3, risk_aversion=.1)
        self.assertLessEqual(result["gross"], 1+1e-7)
        self.assertTrue(result["gross_limit_binding"])
        self.assertLessEqual(max(map(abs, result["weights"])), .3)
        with self.assertRaisesRegex(ValueError, "infeasible"):
            dynamic.market_neutral([.1]*4, cov, net_exposure=.5, upper_bounds=[0.]*4)

    def test_robust_weights_beat_nominal_weights_at_the_worst_mean(self):
        cov, mu = covariance(5, 2, .04), np.array([.1, .08, .05, .02, .01])
        result = dynamic.robust_allocation(mu.tolist(), cov.tolist(), 40, max_weight=.8)
        self.assertGreater(result["worst_case_utility"], result["nominal_worst_case_utility"])
        w, worst = np.array(result["weights"]), np.array(result["worst_case_means"])
        self.assertAlmostEqual(worst @ w, result["worst_case_return"])
        self.assertAlmostEqual(math.sqrt((worst-mu) @ np.linalg.solve(cov, worst-mu)), result["radius"])
        certain = dynamic.robust_allocation(mu.tolist(), cov.tolist(), 10**7, max_weight=.8)
        self.assertLess(certain["active_share_from_nominal"], 2e-2)

    def test_hedge_matches_regression_and_honours_cost_and_limits(self):
        cov = covariance(5, 4, .04)
        book, hedges = np.array([3e6, -1e6, 2e6, 5e5, 0.]), np.random.default_rng(1).normal(size=(2, 5))*1e5
        expected = -np.linalg.solve(hedges @ cov @ hedges.T, hedges @ cov @ book)
        result = dynamic.hedge_overlay(book.tolist(), cov.tolist(), hedges.tolist())
        np.testing.assert_allclose(result["hedge_units"], expected, rtol=1e-5)
        residual = np.array(result["residual_exposures"])
        self.assertLess(np.abs(hedges @ cov @ residual).max(), 1e-5*np.abs(hedges @ cov @ book).max())
        tight = dynamic.hedge_overlay(book.tolist(), cov.tolist(), hedges.tolist(), max_units=[1., 0.])
        self.assertLessEqual(abs(tight["hedge_units"][0]), 1+1e-6)
        self.assertAlmostEqual(tight["hedge_units"][1], 0., places=6)
        costly = dynamic.hedge_overlay(book.tolist(), cov.tolist(), hedges.tolist(), hedge_costs=[1e14, 1e14], risk_aversion=1.)
        np.testing.assert_allclose(costly["hedge_units"], 0, atol=1e-4)
        with self.assertRaisesRegex(ValueError, "supplied together"):
            dynamic.hedge_overlay(book.tolist(), cov.tolist(), hedges.tolist(), hedge_costs=[1., 1.])

    def test_strategy_capital_matches_first_order_conditions(self):
        mu, breakeven, capital, aversion = np.array([.1, .06, -.02]), np.array([4e6, 9e6, 1e6]), 1e8, 2.
        cov = np.diag([.04, .02, .01])
        result = dynamic.capital_allocation(mu.tolist(), cov.tolist(), capital, breakeven.tolist(), risk_aversion=aversion)
        expected = mu[:2]/(aversion*np.diag(cov)[:2]/capital+2*mu[:2]/breakeven[:2])
        np.testing.assert_allclose(result["allocations"][:2], expected, rtol=1e-5)
        self.assertEqual(result["allocations"][2], 0.)
        self.assertGreater(result["idle_capital"], 0)
        self.assertAlmostEqual(result["marginal_value_of_capital"], 0., places=6)
        scarce = dynamic.capital_allocation(mu.tolist(), cov.tolist(), 1e6, breakeven.tolist(), risk_aversion=aversion)
        self.assertGreater(scarce["marginal_value_of_capital"], 0)
        self.assertAlmostEqual(scarce["idle_capital"], 0., delta=1.)


class InstitutionalRiskTests(unittest.TestCase):
    def test_pareto_tail_recovers_a_known_tail(self):
        rng = np.random.default_rng(5)
        body, shape, scale = rng.uniform(0, .01, 4500), .25, .008
        tail = .01+genpareto.rvs(shape, scale=scale, size=500, random_state=rng)
        result = institutional.generalized_pareto_tail((-np.r_[body, tail]).tolist(), confidence=.995)
        self.assertAlmostEqual(result["shape"], shape, delta=3*result["shape_standard_error"])
        self.assertAlmostEqual(result["var"], .01+genpareto.ppf(.95, shape, scale=scale), delta=.004)
        self.assertGreater(result["expected_shortfall"], result["var"])
        fit = genpareto.fit(np.r_[body, tail][np.r_[body, tail] > result["threshold"]]-result["threshold"], floc=0)
        self.assertAlmostEqual(result["shape"], fit[0], places=3)
        with self.assertRaisesRegex(ValueError, "exceed threshold_quantile"):
            institutional.generalized_pareto_tail([.01]*200, confidence=.9)

    def test_linear_reverse_stress_is_the_closed_form(self):
        cov, w = covariance(5, 6, .04), np.array([.4, .3, -.2, .1, .4])
        result = institutional.reverse_stress(w.tolist(), cov.tolist(), .2)
        variance = w @ cov @ w
        np.testing.assert_allclose(result["asset_moves"], -.2*cov @ w/variance, rtol=1e-9)
        self.assertAlmostEqual(result["mahalanobis_distance"], .2/math.sqrt(variance))
        self.assertAlmostEqual(result["linear_loss_probability"], norm.sf(.2/math.sqrt(variance)))

    def test_quadratic_reverse_stress_is_the_global_minimum(self):
        for seed in range(8):
            rng = np.random.default_rng(seed)
            cov, w = covariance(3, seed, .04), rng.normal(size=3)
            gamma = rng.normal(size=(3, 3))*4
            gamma = gamma+gamma.T
            result = institutional.reverse_stress(w.tolist(), cov.tolist(), .3, gamma=gamma.tolist())
            move = np.array(result["asset_moves"])
            self.assertAlmostEqual(-(w @ move+.5*move @ gamma @ move), .3, places=8)
            # Along every direction the smallest move reaching the loss is a quadratic root.
            directions = rng.normal(size=(200000, 3)) @ np.linalg.cholesky(cov).T
            distance = np.sqrt(np.einsum("ij,ji->i", directions, np.linalg.solve(cov, directions.T)))
            a, b = .5*np.einsum("ij,jk,ik->i", directions, gamma, directions), directions @ w
            root = b*b-4*a*.3
            valid = root >= 0
            with np.errstate(divide="ignore", invalid="ignore"):
                roots = np.stack([(-b[valid]+sign*np.sqrt(root[valid]))/(2*a[valid]) for sign in (1, -1)])
            sampled = (np.abs(roots)*distance[valid]).min()
            self.assertLessEqual(result["mahalanobis_distance"], sampled+1e-9)
            self.assertAlmostEqual(result["mahalanobis_distance"], sampled, delta=.02*sampled)

    def test_reverse_stress_hard_case_and_unreachable_loss(self):
        # The slope has no component along the concave direction.
        result = institutional.reverse_stress([.01, 0.], [[1., 0.], [0., 1.]], 2., gamma=[[0., 0.], [0., -1.]])
        self.assertAlmostEqual(result["achieved_loss"], 2.)
        # Minimum of x^2+z^2 with -.01x+z^2/2 = 2: x = -.01 and z^2 = 2*(2-.0001).
        self.assertAlmostEqual(result["mahalanobis_distance"], math.sqrt(.0001+2*(2-.0001)), places=6)
        with self.assertRaisesRegex(ValueError, "largest loss"):
            institutional.reverse_stress([.1], [[1.]], 1., gamma=[[1.]])

    def test_counterparty_exposure_matches_simulation(self):
        row = {"counterparty": "A", "trade_values": [100., -40.], "annual_volatility": 50., "hazard_rate": .1,
               "collateral": 20., "haircut": .1}
        result = institutional.counterparty_exposure([row], 1., steps=4, recovery=.4, discount_rate=.03)
        rng, total = np.random.default_rng(9), 0.
        for k in range(1, 5):
            t = k/4
            exposure = np.maximum(42+50*math.sqrt(t)*rng.standard_normal(400000), 0).mean()
            self.assertAlmostEqual(result["counterparties"][0]["expected_exposure_profile"][k-1], exposure, delta=.3)
            total += .6*exposure*(math.exp(-.1*(t-.25))-math.exp(-.1*t))*math.exp(-.03*t)
        self.assertAlmostEqual(result["cva"], total, delta=.02)
        still = institutional.counterparty_exposure([{**row, "annual_volatility": 0.}], 1.)
        self.assertEqual(still["sum_of_peak_exposures"], 42.)
        with self.assertRaisesRegex(ValueError, "once"):
            institutional.counterparty_exposure([row, row], 1.)

    def test_scenario_margin_nets_within_but_not_across_underlyings(self):
        stock = {"underlying": "X", "kind": "UNDERLYING", "quantity": 100, "spot": 100.}
        put = {"underlying": "X", "kind": "PUT", "quantity": 1, "spot": 100., "strike": 100., "volatility": .3, "ttm": .5}
        alone = institutional.scenario_margin([stock])["margin"]
        self.assertAlmostEqual(alone, 1500.)
        self.assertLess(institutional.scenario_margin([stock, put])["margin"], alone)
        other = {**stock, "underlying": "Y", "quantity": -100}
        self.assertAlmostEqual(institutional.scenario_margin([stock, other])["margin"], 3000.)
        far = {**put, "kind": "CALL", "strike": 400., "ttm": .01, "quantity": -10}
        self.assertAlmostEqual(institutional.scenario_margin([far])["margin"], 1000.)
        with self.assertRaisesRegex(ValueError, "share its spot"):
            institutional.scenario_margin([stock, {**put, "spot": 101.}])

    def test_margin_cure_is_the_linear_programming_optimum(self):
        for seed in range(20):
            rng = np.random.default_rng(seed)
            n = 6
            value, haircut = rng.uniform(1, 100, n), rng.uniform(.05, .6, n)
            cost, daily = rng.uniform(0, .1, n), rng.uniform(1, 30, n)
            loan = float((value*(1-haircut)).sum()+rng.uniform(1, 30))
            result = institutional.margin_call(
                [{"name": str(i), "value": float(value[i]), "haircut": float(haircut[i]), "sale_cost": float(cost[i]),
                  "daily_sale_value": float(daily[i])} for i in range(n)], loan)
            program = linprog(cost, A_ub=[-(haircut-cost)], b_ub=[-result["deficit"]], bounds=list(zip(np.zeros(n), value, strict=True)))
            self.assertEqual(program.status == 0, result["cured"])
            if result["cured"]:
                self.assertAlmostEqual(result["liquidation_cost"], program.fun, places=8)
                days = result["fastest_cure_days"]
                cure = np.maximum(haircut-cost, 0)
                self.assertGreaterEqual(cure @ np.minimum(value, daily*days), result["deficit"]-1e-9)
                self.assertLess(cure @ np.minimum(value, daily*(days-1)), result["deficit"])
                self.assertLessEqual(days, result["cheapest_cure_days"])

    def test_margin_decline_boundary_is_exact(self):
        asset = {"name": "A", "value": 100., "haircut": .5, "daily_sale_value": 10.}
        edge = institutional.margin_call([asset], 30.)["uniform_decline_to_margin_call"]
        self.assertAlmostEqual(edge, .4)
        self.assertGreater(institutional.margin_call([asset], 30., shocks={"A": -edge-1e-6})["deficit"], 0)
        self.assertEqual(institutional.margin_call([asset], 30., shocks={"A": -edge+1e-6})["deficit"], 0)


if __name__ == "__main__":
    unittest.main()
