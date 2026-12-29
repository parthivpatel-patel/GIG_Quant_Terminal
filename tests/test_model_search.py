"""Factor discovery, nested tuning, contribution, retraining and drift against separate calculations."""
import unittest
from itertools import permutations

import numpy as np
from scipy.stats import spearmanr
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from gig.research.model_search import (
    discover_factors,
    feature_contribution,
    feature_drift,
    retraining_policy,
    tune_model,
)


def panel(seed, periods=500, names=20, reversal=0.):
    rng = np.random.default_rng(seed)
    returns = np.zeros((periods, names))
    for t in range(periods):
        returns[t] = .01*rng.standard_normal(names)-reversal*returns[max(0, t-5):t].sum(axis=0)
    return returns


def examples(seed, dates=400, names=1, width=3, beta=(.5, -.3, 0.), noise=1.):
    rng = np.random.default_rng(seed)
    x = rng.standard_normal((dates*names, width))
    y = x[:, :len(beta)] @ np.array(beta)+noise*rng.standard_normal(dates*names)
    return x, y, np.repeat(np.arange(dates), names)


def scaled_ridge(x, y, new, alpha=1.):
    scale = StandardScaler().fit(x)
    return Ridge(alpha=alpha).fit(scale.transform(x), y).predict(scale.transform(new))


class FactorTests(unittest.TestCase):
    def test_a_planted_reversal_is_found_and_its_later_correlation_is_the_plain_rank_correlation(self):
        returns = panel(1, reversal=.12)
        found = discover_factors(returns.tolist(), windows=[5, 10], max_selected=8, correlation_limit=1., replications=400)
        self.assertGreaterEqual(found["held_up"], 1)
        self.assertEqual(found["factors"][0]["state"], "HELD_UP")
        row = next((r for r in found["factors"] if r["factor"] == "momentum 5"), None)
        self.assertIsNotNone(row)
        self.assertEqual(row["direction"], "LOW_IS_GOOD")
        logs = np.log1p(returns)
        dates = range(len(returns)-1-found["holdout_periods"], len(returns)-1)
        reference = np.mean([spearmanr(logs[t-4:t+1].sum(axis=0), returns[t+1]).statistic for t in dates])
        self.assertAlmostEqual(row["holdout_ic"], -reference, places=10)

    def test_noise_is_rarely_confirmed_although_the_search_always_finds_a_winner(self):
        runs = [discover_factors(panel(seed, 300, 12).tolist(), windows=[5, 10, 20], replications=300) for seed in range(30)]
        self.assertGreater(np.mean([run["factors"][0]["search_t"] for run in runs]), 2.)
        self.assertLessEqual(sum(run["held_up"] > 0 for run in runs), 5)
        self.assertLessEqual(sum(run["leaders"][0]["adjusted_p"] <= .05 for run in runs), 6)

    def test_the_search_never_sees_a_return_from_the_holdout(self):
        returns = panel(3)
        first = discover_factors(returns.tolist(), windows=[5, 10], horizon=5, replications=200)
        changed = returns.copy()
        begin = len(returns)-5-first["holdout_periods"]
        changed[begin:] = panel(99)[begin:]
        second = discover_factors(changed.tolist(), windows=[5, 10], horizon=5, replications=200)
        self.assertEqual(first["leaders"], second["leaders"])
        self.assertEqual([r["search_ic"] for r in first["factors"]], [r["search_ic"] for r in second["factors"]])
        self.assertNotEqual(first["best_holdout_ic"], second["best_holdout_ic"])

    def test_short_or_impossible_panels_are_refused(self):
        for values, change in ((panel(0, 100), {}), (panel(0, 300, 4), {}), (panel(0, 150), {"windows": [60]}),
                               (panel(0), {"volumes": [[1.]]}), (panel(0), {"holdout": .9}), (np.zeros((300, 6)), {})):
            with self.assertRaises(ValueError):
                discover_factors(values.tolist(), **{"windows": [5], **change})


class TuningTests(unittest.TestCase):
    def test_default_and_average_losses_match_a_separate_walk_forward_fit(self):
        x, y, when = examples(1, 200, names=2)
        found = tune_model(x.tolist(), y.tolist(), periods=when.tolist(), horizon=3, trials=4, outer_folds=2, inner_folds=2)
        for row, (low, high) in zip(found["folds"], ((100, 150), (150, 200)), strict=True):
            train, test = when <= low-3, (when >= low) & (when < high)
            self.assertEqual((row["train_rows"], row["test_rows"]), (int(train.sum()), int(test.sum())))
            self.assertAlmostEqual(row["default_loss"], float(np.mean((scaled_ridge(x[train], y[train], x[test])-y[test])**2)), places=10)
            self.assertAlmostEqual(row["average_loss"], float(np.mean((y[train].mean()-y[test])**2)), places=10)

    def test_tuning_helps_when_the_default_overfits_and_noise_is_not_called_predictive(self):
        rng = np.random.default_rng(5)
        x = rng.standard_normal((160, 40))
        y = .15*x[:, :10].sum(axis=1)+rng.standard_normal(160)
        found = tune_model(x.tolist(), y.tolist(), trials=24, seed=1)
        self.assertGreater(found["suggested_parameters"]["alpha"], 5.)
        self.assertGreater(found["later_r_squared"], found["default_r_squared"])
        claimed = 0
        for seed in range(12):
            x, y, _ = examples(seed, 200, beta=(0., 0., 0.))
            claimed += tune_model(x.tolist(), y.tolist(), trials=8, seed=seed)["predictive_state"] == "BEATS_AVERAGE"
        self.assertLessEqual(claimed, 2)

    def test_every_model_is_reproducible(self):
        x, y, _ = examples(2, 160)
        for model in ("ELASTIC_NET", "RANDOM_FOREST", "GRADIENT_BOOSTING"):
            with self.subTest(model):
                first, second = (tune_model(x.tolist(), y.tolist(), model=model, trials=3, outer_folds=2, inner_folds=2) for _ in range(2))
                self.assertEqual(first, second)
        with self.assertRaises(ValueError):
            tune_model(x.tolist(), y.tolist(), model="SVM")
        with self.assertRaises(ValueError):
            tune_model(x.tolist(), y.tolist(), periods=list(range(160))[::-1])


class ContributionTests(unittest.TestCase):
    def test_shares_equal_the_average_over_every_arrival_order(self):
        x, y, _ = examples(4, 240)
        x[:, 2] = .8*x[:, 0]+.6*x[:, 2]
        found = feature_contribution(x.tolist(), y.tolist(), names=["a", "b", "c"], folds=2, alpha=2.)

        def fit(chosen):
            gained = base = 0.
            for low, high in ((120, 180), (180, 240)):
                flat = ((y[low:high]-y[:low].mean())**2).sum()
                base += flat
                if chosen:
                    cols = list(chosen)
                    gained += flat-((y[low:high]-scaled_ridge(x[:low, cols], y[:low], x[low:high, cols], 2.))**2).sum()
            return gained/base

        orders = list(permutations(range(3)))
        for k, name in enumerate("abc"):
            reference = np.mean([fit(sorted(order[:order.index(k)+1]))-fit(sorted(order[:order.index(k)])) for order in orders])
            row = next(r for r in found["features"] if r["feature"] == name)
            self.assertAlmostEqual(row["contribution"], reference, places=10)
        self.assertAlmostEqual(sum(r["contribution"] for r in found["features"]), found["later_r_squared"], places=10)
        self.assertAlmostEqual(found["average_prediction"]+sum(r["latest_push"] for r in found["features"]), found["latest_prediction"], places=10)

    def test_too_many_features_are_refused(self):
        x, y, _ = examples(4, 100, width=13)
        with self.assertRaises(ValueError):
            feature_contribution(x.tolist(), y.tolist())


class RetrainingTests(unittest.TestCase):
    def test_refitting_is_advised_after_a_break_and_not_for_a_stable_relation(self):
        x, y, _ = examples(6, 400)
        self.assertEqual(retraining_policy(x.tolist(), y.tolist(), replications=300)["suggested_refit_every"], None)
        broken = y.copy()
        broken[200:] -= 1.5*x[200:, 0]
        found = retraining_policy(x.tolist(), broken.tolist(), windows=[None, 60], intervals=[5, 40], replications=300)
        self.assertEqual((found["retraining_state"], found["suggested_history"]), ("RETRAINING_HELPS", 60))
        dear = retraining_policy(x.tolist(), broken.tolist(), windows=[None, 60], intervals=[5, 40], refit_cost=1000., replications=300)
        self.assertIsNone(dear["suggested_refit_every"])

    def test_a_policy_loss_matches_a_plain_rolling_refit(self):
        x, y, _ = examples(7, 200)
        found = retraining_policy(x.tolist(), y.tolist(), horizon=2, windows=[50], intervals=[10], replications=200)
        errors = []
        for start in range(100, 200, 10):
            errors.extend((scaled_ridge(x[start-51:start-1], y[start-51:start-1], x[start:start+10])-y[start:start+10])**2)
        row = next(r for r in found["policies"] if r["history"] == 50)
        self.assertAlmostEqual(row["loss"], float(np.mean(errors)), places=10)


class DriftTests(unittest.TestCase):
    def test_a_shift_is_found_and_steady_or_slow_features_are_seldom_flagged(self):
        rng = np.random.default_rng(8)
        x = rng.standard_normal((600, 3))
        x[-20:, 1] += 2.
        found = feature_drift(x.tolist(), recent_periods=20, names=["a", "b", "c"])
        self.assertEqual((found["drift_state"], found["most_changed"], found["drifted"]), ("DRIFT_FOUND", "b", 1))
        flagged = 0
        for seed in range(20):
            rng = np.random.default_rng(seed)
            slow = np.zeros((600, 2))
            for t in range(1, 600):
                slow[t] = .95*slow[t-1]+rng.standard_normal(2)
            flagged += feature_drift(slow.tolist(), recent_periods=20)["drift_state"] == "DRIFT_FOUND"
        self.assertLessEqual(flagged, 5)
        with self.assertRaises(ValueError):
            feature_drift(x[:200].tolist(), recent_periods=20)


if __name__ == "__main__":
    unittest.main()
