"""Independent references for queue, impact, execution-policy and online-learning calculators."""
from __future__ import annotations

import itertools
import math
import unittest

import numpy as np

from gig.execution import adaptive
from gig.microstructure import liquidity
from gig.research import online


class LiquidityTests(unittest.TestCase):
    def test_fill_probability_matches_the_closed_form_race(self):
        # Without cancellations or arrivals each queue is a Poisson countdown: a negative-binomial race.
        a, o, mine, other = 3, 4, 1.5, 1.
        p = mine/(mine+other)
        expected = sum(math.comb(a+j, j)*p**(a+1)*(1-p)**j for j in range(o))
        result = liquidity.queue_fill_probability(a, o, market_order_rate=mine, cancel_rate_per_order=0,
                                                  opposite_market_order_rate=other)
        self.assertAlmostEqual(result["fill_probability"], expected, places=12)
        self.assertAlmostEqual(result["fill_probability"]+result["price_moves_first_probability"], 1., places=12)

    def test_fill_probability_matches_simulation_with_arrivals_and_patience(self):
        settings = {"market_order_rate": 1., "cancel_rate_per_order": .2, "limit_order_rate": 1.5, "mean_patience": 5.}
        result = liquidity.queue_fill_probability(4, 3, **settings)
        rng, runs, fills, moves = np.random.default_rng(3), 40000, 0, 0
        for _ in range(runs):
            ahead, other = 4, 3
            while True:
                rates = np.array([1+.2*ahead, 1+.2*other, 1.5, .2])
                event = rng.choice(4, p=rates/rates.sum())
                if event == 0:
                    ahead -= 1
                    if ahead < 0:
                        fills += 1
                        break
                elif event == 1:
                    other -= 1
                    if not other:
                        moves += 1
                        break
                elif event == 2:
                    other += 1
                else:
                    break
        self.assertAlmostEqual(result["fill_probability"], fills/runs, delta=.01)
        self.assertAlmostEqual(result["price_moves_first_probability"], moves/runs, delta=.01)

    def test_queue_value_breaks_even_where_stated(self):
        base = {"queue_ahead": 5, "opposite_queue": 8, "market_order_rate": 1., "cancel_rate_per_order": .1,
                "half_spread": .01, "fee_to_take": .003, "rebate_to_make": .002}
        edge = liquidity.queue_fill_probability(**base)["breakeven_adverse_selection"]
        self.assertAlmostEqual(liquidity.queue_fill_probability(**base, adverse_selection=edge)["passive_advantage"], 0., places=12)
        first = liquidity.queue_fill_probability(**base)["by_queue_position"]
        self.assertEqual([r["fill_probability"] for r in first], sorted((r["fill_probability"] for r in first), reverse=True))

    def test_spread_components_recover_known_costs(self):
        rng = np.random.default_rng(1)
        sign = rng.choice([-1., 1.], 8000)
        price = 100+np.cumsum(.004*sign+.002*rng.normal(size=8000))+.006*sign
        result = liquidity.spread_components(price.tolist(), sign.tolist())
        self.assertAlmostEqual(result["adverse_selection_component"], .004, delta=.0002)
        self.assertAlmostEqual(result["transitory_component"], .006, delta=.0002)
        self.assertAlmostEqual(result["adverse_selection_share"], .4, delta=.02)
        size = rng.integers(1, 9, 8000)*100.
        moved = 100+np.cumsum((.002+.003*size/size.mean())*sign)+.005*sign
        sized = liquidity.spread_components(moved.tolist(), sign.tolist(), size.tolist())
        self.assertAlmostEqual(sized["coefficients"]["permanent_size"], .003, places=9)
        with self.assertRaisesRegex(ValueError, "vary enough"):
            liquidity.spread_components([100.+i for i in range(60)], [1]*60)

    def test_hidden_volume_and_impact_exponent(self):
        result = liquidity.hidden_liquidity([100.]*20, [100.]*15+[200.]*5)
        self.assertAlmostEqual(result["hidden_volume_share"], 500/2500)
        self.assertEqual(result["sweeps_with_hidden_size"], 5)
        self.assertLess(result["hidden_sweep_rate_interval"][0], .25)
        rng = np.random.default_rng(2)
        size, sigma = 10**rng.uniform(-3, -.5, 3000), rng.uniform(.01, .03, 3000)
        cost = sigma*(.8*size**.5+.05*rng.normal(size=3000))
        fit = liquidity.impact_curve(size.tolist(), cost.tolist(), sigma.tolist())
        self.assertLess(fit["exponent_interval"][0], .5)
        self.assertGreater(fit["exponent_interval"][1], .5)
        self.assertGreater(fit["square_root_law"]["p_value"], .01)
        self.assertLess(fit["linear_law"]["p_value"], 1e-6)


class ExecutionTests(unittest.TestCase):
    def test_exponential_resilience_matches_obizhaeva_wang(self):
        steps, decay = 9, .7
        result = adaptive.transient_impact_schedule(1000., list(range(steps)), impact=1e-3, decay=decay)
        a = math.exp(-decay)
        middle = 1000*(1-a)/((steps-2)*(1-a)+2)
        np.testing.assert_allclose(result["trades"], [middle/(1-a)]+[middle]*(steps-2)+[middle/(1-a)], rtol=1e-9)
        self.assertLess(result["expected_cost"], result["even_schedule_cost"])
        self.assertAlmostEqual(result["remaining"][-1], 0., places=8)
        with self.assertRaisesRegex(ValueError, "barely decays"):
            adaptive.transient_impact_schedule(1., [0., 1e-9, 2e-9, 3e-9], impact=1., decay=1e-6)

    def test_power_kernel_is_a_minimum(self):
        times, decay = np.arange(6.), .5
        result = adaptive.transient_impact_schedule(1., times.tolist(), impact=1., decay=decay, kernel="POWER")
        shape = (1+np.abs(times[:, None]-times))**-decay
        rng = np.random.default_rng(0)
        for _ in range(200):
            change = rng.normal(size=6)*.05
            other = np.array(result["trades"])+change-change.mean()
            self.assertGreaterEqual(.5*other @ shape @ other, result["expected_cost"]-1e-12)

    def test_venue_split_matches_enumeration(self):
        venues = [{"name": "A", "queue_ahead": 3, "rebate": .2}, {"name": "B", "queue_ahead": 1, "rebate": .1}]
        outflow = [[8, 2], [4, 6], [5, 3], [3, 9]]
        result = adaptive.venue_order_split(10, venues, outflow, half_spread=.5, take_fee=.3, shortfall_penalty=2.)
        best = math.inf
        for now, first in itertools.product(range(11), repeat=2):
            for second in range(11-now-first):
                cost = 0.
                for a, b in outflow:
                    fill = min(first, max(a-3, 0)), min(second, max(b-1, 0))
                    cost += .8*now-.7*fill[0]-.6*fill[1]+2*(10-now-sum(fill))
                best = min(best, cost/4)
        self.assertAlmostEqual(result["expected_cost"], best, places=9)
        self.assertLessEqual(result["expected_cost"], min(result["all_immediate_cost"], result["best_single_venue_cost"])+1e-12)
        placed = result["immediate_shares"]+sum(v["resting_shares"] for v in result["venues"])
        self.assertLessEqual(placed, 10+1e-9)

    def test_dynamic_program_matches_enumeration_and_learning_approaches_it(self):
        impact, move, held = [1., 3.], [[.7, .3], [.4, .6]], .2
        result = adaptive.learn_execution_policy(4, 3, impact, move, volatility=1., risk_aversion=held, episodes=20000, seed=1)

        def best(step, regime, stock):
            if step == 2:
                return impact[regime]*stock**2
            return min(impact[regime]*n**2+held*(stock-n)**2
                       + sum(p*best(step+1, r, stock-n) for r, p in enumerate(move[regime])) for n in range(stock+1))
        self.assertAlmostEqual(result["optimal_cost"], best(0, 0, 4), places=12)
        self.assertGreaterEqual(result["learned_regret"], -1e-12)
        self.assertLess(result["learned_regret"], .02)
        self.assertGreaterEqual(result["even_schedule_regret"], -1e-12)
        self.assertEqual(result["promotion_state"], "NOT_ELIGIBLE_SIMULATED_ENVIRONMENT_ONLY")
        again = adaptive.learn_execution_policy(4, 3, impact, move, volatility=1., risk_aversion=held, episodes=20000, seed=1)
        self.assertEqual(result, again)


class OnlineLearningTests(unittest.TestCase):
    def test_weights_use_only_the_past_and_respect_the_regret_bound(self):
        rng = np.random.default_rng(4)
        loss = rng.random((400, 5))*np.array([1., .9, .7, 1., .8])
        result = online.online_weights(loss.tolist(), 1.)
        self.assertLessEqual(result["regret"], result["regret_bound"])
        rate, log_weight, total = result["learning_rate"], np.zeros(5), 0.
        for row in loss:
            weight = np.exp(log_weight-log_weight.max())
            total += weight/weight.sum() @ row
            log_weight -= rate*row
        self.assertAlmostEqual(result["cumulative_loss"], total, places=8)
        changed = loss.copy()
        changed[-1] = 1-changed[-1]
        other = online.online_weights(changed.tolist(), 1.)
        self.assertEqual(result["weight_path"][:-1], other["weight_path"][:-1])

    def test_switching_recovers_after_the_best_model_changes(self):
        loss = np.vstack([np.tile([.1, .9], (200, 1)), np.tile([.9, .1], (200, 1))])
        fixed = online.online_weights(loss.tolist(), 1., learning_rate=.5)
        shared = online.online_weights(loss.tolist(), 1., learning_rate=.5, switch_rate=.01)
        self.assertLess(shared["cumulative_loss"], fixed["cumulative_loss"])
        self.assertIsNone(shared["regret_bound"])
        capped = online.online_weights(loss.tolist(), 1., learning_rate=.5, switch_rate=.01, max_weight=.6)
        self.assertAlmostEqual(max(capped["weights"]), .6)
        self.assertAlmostEqual(sum(capped["weights"]), 1.)

    def test_adaptive_intervals_hold_coverage_when_volatility_jumps(self):
        rng = np.random.default_rng(6)
        outcome = rng.normal(size=3000)*np.linspace(1, 6, 3000)
        result = online.adaptive_intervals([0.]*3000, outcome.tolist(), coverage=.9, window=250, step_size=.05)
        self.assertAlmostEqual(result["coverage"], .9, delta=.01)
        self.assertLess(result["rolling_coverage"], result["coverage"])
        still = online.adaptive_intervals([0.]*3000, outcome.tolist(), coverage=.9, window=250, step_size=0.)
        self.assertEqual(still["coverage"], still["rolling_coverage"])

    def test_policy_estimates_are_unbiased_and_flag_weak_overlap(self):
        truth, logging, target = np.array([.2, .5, .9]), np.array([.5, .3, .2]), np.array([.1, .2, .7])
        values = {"importance": [], "doubly_robust": []}
        for seed in range(150):
            rng = np.random.default_rng(seed)
            action = rng.choice(3, 400, p=logging)
            reward = truth[action]+.1*rng.normal(size=400)
            model = truth+.2
            result = online.policy_evaluation(reward.tolist(), logging[action].tolist(), target[action].tolist(),
                                              action_values=[float(target @ model)]*400, logged_action_values=model[action].tolist())
            for name in values:
                values[name].append(result["estimates"][name]["value"])
        for name, found in values.items():
            self.assertAlmostEqual(np.mean(found), target @ truth, delta=4*np.std(found)/math.sqrt(150), msg=name)
        self.assertLess(np.std(values["doubly_robust"]), np.std(values["importance"]))
        weak = online.policy_evaluation([1.]*50, [1e-3]+[.9]*49, [1.]+[.01]*49)
        self.assertEqual(weak["overlap_state"], "WEAK")


if __name__ == "__main__":
    unittest.main()
