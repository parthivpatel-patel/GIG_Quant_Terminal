import math
import unittest

import numpy as np

from gig.options.models import svi_total_variance
from gig.research.volatility_strategies import (
    _chance_of_mean,
    dispersion_trade,
    smile_outliers,
    term_structure_carry,
    variance_carry,
    volatility_target,
)


def members(seed, implied, *, correlation=.3, periods=1000, names=8):
    rng = np.random.default_rng(seed)
    weights, vols = np.full(names, 1/names), rng.uniform(.2, .4, names)
    moves = math.sqrt(correlation)*rng.standard_normal((periods, 1))+math.sqrt(1-correlation)*rng.standard_normal((periods, names))
    own = float(weights**2 @ vols**2)
    index = math.sqrt(own+implied*(float(weights @ vols)**2-own))
    return moves*vols/math.sqrt(252), weights, vols, index


def curve(seed, carry, periods=1200):
    rng = np.random.default_rng(seed)
    log, spot = math.log(18), np.empty(periods)
    for t in range(periods):
        log += .03*(math.log(18)-log)+.05*rng.standard_normal()
        spot[t] = math.exp(log)
    days = np.array([21-t % 21 for t in range(periods)])

    def future(left):
        kept = np.exp(-.03*left)
        fair = np.exp(math.log(18)*(1-kept)+np.log(spot)*kept+.05**2*(1-kept**2)/.12)
        return fair*(1+carry*left)

    return spot, future(days), future(days+21), days


def quoted(seed, premium, periods=3000):
    rng = np.random.default_rng(seed)
    log, level = 0., np.empty(periods)
    for t in range(periods):
        log = .98*log+.12*rng.standard_normal()
        level[t] = log
    kept = .98**np.arange(1, 22)
    fair = np.array([np.mean(1e-4*np.exp(2*kept*x+2*.12**2*(1-kept**2)/(1-.98**2))) for x in level])
    return .01*np.exp(level)*rng.standard_normal(periods), np.sqrt(fair*252)*(1+premium)


def smile(seed, bump, count=15):
    rng = np.random.default_rng(seed)
    k = np.linspace(-.3, .3, count)
    middle = np.sqrt(svi_total_variance(k, .01, .1, -.4, .02, .15)/.25)+rng.normal(0, .0008, count)
    middle[5] += bump
    return {"ttm": .25, "log_moneyness": k.tolist(), "bid_volatilities": (middle-.002).tolist(), "ask_volatilities": (middle+.002).tolist()}


class DispersionTests(unittest.TestCase):
    def test_side_follows_the_gap_and_fair_quotes_give_no_edge(self):
        for implied, state in ((.6, "SELL_INDEX_BUY_MEMBERS"), (.3, "NO_EDGE"), (.02, "BUY_INDEX_SELL_MEMBERS")):
            for seed in range(8):
                found = dispersion_trade(*members(seed, implied))
                self.assertEqual(found["state"], state)
                self.assertAlmostEqual(found["implied_correlation"], implied, places=10)

    def test_common_proportional_move_in_volatility_nets_to_zero(self):
        for implied in (.6, .02):
            legs = dispersion_trade(*members(1, implied), vega=5000.)["legs"]
            self.assertAlmostEqual(sum(leg["vega"]*leg["implied_volatility"] for leg in legs), 0., places=6)

    def test_history_matches_direct_correlation_and_payoff(self):
        returns, weights, vols, index = members(2, .5)
        found = dispersion_trade(returns, weights, vols, index, horizon=20, cost_points=0.)
        window = returns[-20:]
        own, joint = np.mean(window**2, axis=0), np.mean((window @ weights)**2)
        spread = weights**2 @ own
        self.assertAlmostEqual(found["latest_correlation"], (joint-spread)/((np.sqrt(own) @ weights)**2-spread), places=9)
        size = {leg["leg"]: leg["vega"] for leg in found["legs"]}
        total = 0.
        for s in range(50):
            part = returns[1000-20*(s+1):1000-20*s]
            total += size["INDEX"]*(math.sqrt(np.mean((part @ weights)**2)*252)-index)
            total += sum(size[k]*(math.sqrt(np.mean(part[:, k]**2)*252)-vols[k]) for k in range(8))
        self.assertAlmostEqual(found["repeated_mean"], total/50, places=9)

    def test_impossible_quotes_are_named_and_bad_weights_rejected(self):
        returns, weights, vols, _ = members(3, .5)
        self.assertEqual(dispersion_trade(returns, weights, vols, .6)["state"], "QUOTES_INCONSISTENT")
        with self.assertRaises(ValueError):
            dispersion_trade(returns, weights*.9, vols, .2)


class TargetTests(unittest.TestCase):
    def test_holds_volatility_near_target_and_ignores_later_dates_when_choosing(self):
        rng = np.random.default_rng(4)
        level, log = np.empty(2000), 0.
        for t in range(2000):
            log = .97*log+.2*rng.standard_normal()
            level[t] = .01*math.exp(log)
        returns = level*rng.standard_normal(2000)
        found = volatility_target(returns, replications=300)
        self.assertAlmostEqual(found["later_volatility"], .1, delta=.02)
        self.assertLess(found["volatility_wander"], .5*found["constant_volatility_wander"])
        changed = returns.copy()
        changed[1200:] = changed[1200:][::-1]*3
        other = volatility_target(changed, replications=300)
        self.assertEqual(found["choices"], other["choices"])
        # Only the last return differs, so every exposure held up to it must match.
        cut = volatility_target(returns[:1300], holdout=.4, replications=300)
        again = volatility_target(np.r_[returns[:1299], .2], holdout=.4, replications=300)
        self.assertEqual([row["exposure"] for row in cut["path"]], [row["exposure"] for row in again["path"]])
        self.assertLess(again["latest_exposure"], cut["latest_exposure"])

    def test_limit_and_costs_apply(self):
        returns = np.random.default_rng(5).normal(0, .001, 600)
        found = volatility_target(returns, target=.5, max_exposure=2., replications=200)
        self.assertEqual((found["share_at_limit"], found["latest_exposure"]), (1., 2.))
        free = volatility_target(returns, target=.01, band=0., cost_bps=0., replications=200)
        paid = volatility_target(returns, target=.01, band=0., cost_bps=50., replications=200)
        self.assertLess(paid["managed"]["annual_return"], free["managed"]["annual_return"])


class TermStructureTests(unittest.TestCase):
    def test_roll_return_uses_the_contract_that_was_held(self):
        spot, front, second, days = (x.copy() for x in curve(6, .003))
        found = term_structure_carry(spot, front, second, days, thresholds=[0.], cost_points=.1, spike=1., loss_limit=.2, replications=200)
        split, value, seen = 720, 1., 0
        for t in range(split, 1199):
            leaving = days[t+1] > days[t]
            price, left = (second[t], days[t+1]+1) if leaving else (front[t], days[t])
            slope = (price-spot[t])/left
            position = -.2 if slope > 0 else .2
            before = 0.
            if t:
                old_leaving = days[t] > days[t-1]
                old = (second[t-1]-spot[t-1])/(days[t]+1) if old_leaving else (front[t-1]-spot[t-1])/days[t-1]
                before = -.2 if old > 0 else .2
            traded = max(abs(position-before), .4 if leaving else 0.)
            value *= 1+position*(front[t+1]/price-1)-traded*.1/price
            self.assertAlmostEqual(found["path"][t-split]["value"], value, places=10)
            seen += leaving
        self.assertGreater(seen, 20)

    def test_fair_curve_rarely_passes_and_planted_carry_does(self):
        def passes(carry, seeds):
            return sum(term_structure_carry(*curve(s, carry), replications=200, cost_points=.02)["state"] == "HELD_UP" for s in range(seeds))
        self.assertLessEqual(passes(0., 60), 5)
        self.assertGreaterEqual(passes(.01, 20), 15)

    def test_no_signal_is_shown_without_later_support(self):
        states = set()
        for seed in range(12):
            for found in (term_structure_carry(*curve(seed, .005), replications=200), variance_carry(*quoted(seed, .2), replications=200)):
                states.add(found["state"])
                self.assertEqual(found["latest_signal"] == "NONE", found["state"] == "NOT_CONFIRMED")
        self.assertEqual(states, {"HELD_UP", "NOT_CONFIRMED"})

    def test_later_dates_do_not_change_the_threshold(self):
        spot, front, second, days = curve(7, .003)
        found = term_structure_carry(spot, front, second, days, replications=200)
        front[720:] *= 1.2
        self.assertEqual(found["choices"], term_structure_carry(spot, front, second, days, replications=200)["choices"])


class VarianceTests(unittest.TestCase):
    def test_no_premium_rarely_passes_and_a_large_one_does(self):
        def passes(premium, seeds):
            return sum(variance_carry(*quoted(s, premium), replications=200, cost_points=.002)["state"] == "HELD_UP" for s in range(seeds))
        self.assertLessEqual(passes(0., 40), 2)
        self.assertGreaterEqual(passes(.3, 20), 14)

    def test_stated_stress_costs_the_stated_loss(self):
        returns, implied = quoted(8, 0.)
        found = variance_carry(returns, implied, margins=[-1.], cost_points=0., stress_multiple=3., loss_limit=.1, replications=200)
        value = 1.
        for row in found["path"]:
            value *= 1+.1/(row["implied"]**2*8)*(row["implied"]**2-row["realized"]**2)
            self.assertAlmostEqual(row["value"], value, places=10)
        first = found["path"][0]
        window = returns[first["period"]+1:first["period"]+22]
        self.assertAlmostEqual(first["realized"], math.sqrt(np.mean(window**2)*252), places=10)

    def test_forecast_uses_only_finished_outcomes(self):
        returns, implied = quoted(9, .1)
        found = variance_carry(returns, implied, replications=200)
        row = found["path"][3]
        changed = returns.copy()
        changed[row["period"]+1:] *= 4
        again = variance_carry(changed, implied, replications=200)["path"][3]
        self.assertAlmostEqual(row["forecast"], again["forecast"], places=12)
        self.assertGreater(again["realized"], row["realized"])

    def test_chance_is_near_its_level_for_plain_noise(self):
        rng = np.random.default_rng(10)
        hits = sum(_chance_of_mean(rng.standard_normal(80), 1, 300, rng) <= .05 for _ in range(400))
        self.assertTrue(8 <= hits <= 36, hits)
        self.assertEqual(_chance_of_mean(np.zeros(50), 1, 200, rng), 1.)


class SmileTests(unittest.TestCase):
    def test_moved_quote_is_found_with_its_edge_and_clean_smiles_stay_quiet(self):
        for seed in range(6):
            self.assertEqual(smile_outliers([smile(seed, 0.)])["outliers"], 0)
            for bump, state in ((.015, "RICH"), (-.015, "CHEAP")):
                found = smile_outliers([smile(seed, bump)])
                self.assertEqual((found["outliers"], found["best"]), (1, state))
                self.assertAlmostEqual(found["best_log_moneyness"], -.3+.6*5/14, places=10)
                self.assertAlmostEqual(found["best_edge"], .013, delta=.004)

    def test_two_bad_quotes_do_not_implicate_their_neighbours(self):
        for seed in range(6):
            item = smile(seed, .03)
            for side in ("bid_volatilities", "ask_volatilities"):
                item[side][7] -= .03
            found = smile_outliers([item])["found"]
            self.assertEqual({round((row["log_moneyness"]+.3)*14/.6): row["state"] for row in found}, {5: "RICH", 7: "CHEAP"})

    def test_end_strikes_are_not_judged_and_crossed_quotes_are_rejected(self):
        item = smile(1, 0.)
        item["bid_volatilities"][0] += .05
        item["ask_volatilities"][0] += .05
        found = smile_outliers([item])
        self.assertEqual((found["outliers"], found["judged"], found["all_quotes"][0]["state"]), (0, 12, "NOT_JUDGED"))
        item["ask_volatilities"][3] = item["bid_volatilities"][3]-.01
        with self.assertRaises(ValueError):
            smile_outliers([item])


if __name__ == "__main__":
    unittest.main()
