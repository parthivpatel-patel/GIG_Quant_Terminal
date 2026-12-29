import tempfile
import unittest
from pathlib import Path

import numpy as np

from gig.microstructure.profile import _overlap_products, lead_lag, volume_profile
from gig.research.event_driven import (
    _abnormal,
    _trace,
    cointegrated_basket,
    event_drift,
    event_study_panel,
)


def eventful(seed, drift, *, jump=.02, periods=600, names=12, dates=50):
    rng = np.random.default_rng(seed)
    market = rng.normal(0, .01, periods)
    returns = np.outer(market, rng.uniform(.5, 1.5, names))+rng.normal(0, .015, (periods, names))
    events = []
    for day in rng.choice(np.arange(80, periods-30), dates, replace=False):
        for k in rng.choice(names, 3, replace=False):
            surprise = float(rng.normal())
            events.append({"period": int(day), "asset": int(k), "surprise": surprise})
            returns[day, k] += jump*np.sign(surprise)
            returns[day+1:day+6, k] += drift*np.sign(surprise)
    return returns, events, market


class EventTests(unittest.TestCase):
    def test_abnormal_returns_match_a_direct_regression(self):
        returns, _, market = eventful(1, 0.)
        found = _abnormal(returns, market, -3, 5, 60)
        for day, name in ((63, 0), (200, 4), (594, 11)):
            fit = slice(day-63, day-3)
            design = np.column_stack([np.ones(60), market[fit]])
            alpha, beta = np.linalg.lstsq(design, returns[fit, name], rcond=None)[0]
            window = slice(day-3, day+6)
            np.testing.assert_allclose(found[day, name], returns[window, name]-alpha-beta*market[window], atol=1e-12)
        self.assertTrue(np.isnan(found[62]).all() and np.isnan(found[595]).all())

    def test_study_finds_planted_reaction_and_stays_quiet_without_one(self):
        returns, events, market = eventful(2, .004)
        found = event_study_panel(returns, events, market=market, replications=400)
        self.assertAlmostEqual(found["event_return"], .02, delta=.004)
        self.assertAlmostEqual(found["after_return"], .02, delta=.01)
        self.assertLess(found["event_chance"], .01)
        self.assertEqual(found["path"][5]["offset"], 0)
        alarms = 0
        for seed in range(40):
            returns, events, market = eventful(seed, 0., jump=0.)
            alarms += event_study_panel(returns, events, market=market, replications=200)["event_chance"] <= .05
        self.assertLessEqual(alarms, 6)

    def test_drift_choice_ignores_later_events_and_pays_costs(self):
        returns, events, market = eventful(3, .004)
        found = event_drift(returns, events, market=market, replications=400)
        self.assertEqual((found["state"], found["chosen_hold"]), ("HELD_UP", 5))
        changed = returns.copy()
        changed[found["first_later_period"]:] = np.random.default_rng(9).normal(0, .02, changed[found["first_later_period"]:].shape)
        again = event_drift(changed, events, market=market, replications=400)
        self.assertEqual([row["earlier_mean"] for row in again["choices"]], [row["earlier_mean"] for row in found["choices"]])
        self.assertEqual(again["state"], "NOT_CONFIRMED")
        free = event_drift(returns, events, market=market, replications=400, cost_bps=0)
        self.assertAlmostEqual(free["later_mean"]-found["later_mean"], .001, places=12)
        self.assertEqual(event_drift(returns, events, market=market, replications=400, cost_bps=400)["state"], "NOT_CONFIRMED")
        alarms = sum(event_drift(*eventful(seed, 0.)[:2], replications=200)["state"] == "HELD_UP" for seed in range(40))
        self.assertLessEqual(alarms, 6)

    def test_invalid_events_are_refused(self):
        returns, events, _ = eventful(4, 0.)
        for bad in ([], [{"period": 1}], [{"period": True, "asset": 0}], [{"period": 9999, "asset": 0}], [events[0], events[0]],
                    [{**events[0], "note": "x"}]):
            with self.subTest(bad=str(bad)[:60]), self.assertRaises(ValueError):
                event_study_panel(returns, bad)
        with self.assertRaisesRegex(ValueError, "surprise"):
            event_drift(returns, [{"period": e["period"], "asset": e["asset"]} for e in events])
        with self.assertRaisesRegex(ValueError, "market"):
            event_study_panel(returns[:, :3], events)


class BasketTests(unittest.TestCase):
    @staticmethod
    def prices(seed, pull, periods=600):
        rng = np.random.default_rng(seed)
        walks, gap = np.cumsum(rng.normal(0, .01, (periods, 2)), axis=0), np.zeros(periods)
        for t in range(1, periods):
            gap[t] = pull*gap[t-1]+rng.normal(0, .01)
        return np.column_stack([walks, .5*walks.sum(axis=1)+gap])

    def test_trace_statistic_matches_statsmodels(self):
        try:
            from statsmodels.tsa.vector_ar.vecm import coint_johansen
        except ImportError:
            self.skipTest("statsmodels is optional")
        for pull in (.8, 1.):
            prices = self.prices(5, pull)
            reference = coint_johansen(prices, 0, 1)
            statistic, vector = _trace(prices)
            self.assertAlmostEqual(float(statistic), float(reference.lr1[0]), places=5)
            expected = reference.evec[:, 0]
            np.testing.assert_allclose(vector/vector[2], expected/expected[2], rtol=1e-5)

    def test_real_link_is_found_and_unrelated_walks_are_not(self):
        returns = np.expm1(np.diff(self.prices(1, .8), axis=0))
        found = cointegrated_basket(returns, simulations=400)
        self.assertEqual(found["state"], "TRADABLE")
        weights = np.array(found["basket_weights"])
        self.assertAlmostEqual(np.abs(weights).sum(), 1.)
        np.testing.assert_allclose(weights/weights[2], [-.5, -.5, 1.], atol=.08)
        self.assertGreater(found["later_return"], 0)
        alarms = sum(cointegrated_basket(np.expm1(np.diff(self.prices(seed, 1.), axis=0)), simulations=200)["state"] == "TRADABLE" for seed in range(60))
        self.assertLessEqual(alarms, 8)

    def test_later_dates_do_not_change_the_basket_and_the_book_uses_yesterdays_position(self):
        returns = np.expm1(np.diff(self.prices(1, .8), axis=0))
        found = cointegrated_basket(returns, simulations=200, cost_bps=0)
        changed = returns.copy()
        changed[found["fit_periods"]:] *= -1
        self.assertEqual(cointegrated_basket(changed, simulations=200)["basket_weights"], found["basket_weights"])
        value, held = 1., 0
        for row in found["path"]:
            value *= 1+held*float(returns[row["period"]] @ np.array(found["basket_weights"]))
            held = row["position"]
            self.assertAlmostEqual(row["value"], value, places=12)
        costly = cointegrated_basket(returns, simulations=200, cost_bps=50)
        self.assertLess(costly["later_return"], found["later_return"])

    def test_a_breakout_closes_the_position_until_the_spread_returns(self):
        returns = np.expm1(np.diff(self.prices(1, .8), axis=0))
        returns[450] += [0., 0., .3]
        found = cointegrated_basket(returns, simulations=200)
        after = [row for row in found["path"] if row["period"] >= 450]
        self.assertGreater(abs(after[0]["z"]), 4)
        self.assertTrue(all(row["position"] == 0 for row in after[:5]))

    def test_unusable_panels_are_refused(self):
        returns = np.expm1(np.diff(self.prices(1, .8), axis=0))
        for bad, change in ((returns[:100], {}), (returns[:, :1], {}), (np.column_stack([returns, returns[:, 0]]), {}), (returns, {"leave": 3.}), (returns, {"stop": 1.5})):
            with self.subTest(change=change, shape=bad.shape), self.assertRaises(ValueError):
                cointegrated_basket(bad, simulations=200, **change)


class ProfileTests(unittest.TestCase):
    def test_value_area_is_the_peak_grown_toward_volume(self):
        found = volume_profile([10., 10.1, 10.1, 10.2, 10.3, 10.5], [5, 20, 20, 30, 5, 10], tick=.1)
        self.assertEqual([row["volume"] for row in found["levels"]], [5., 40., 30., 5., 0., 10.])
        self.assertAlmostEqual(found["peak_price"], 10.1)
        self.assertAlmostEqual(found["value_low"], 10.1)
        self.assertAlmostEqual(found["value_high"], 10.2)
        self.assertAlmostEqual(found["value_share"], 70/90)
        self.assertEqual(found["last_price_state"], "ABOVE_VALUE")
        self.assertAlmostEqual(found["volume_weighted_price"], (50+404+306+51.5+105)/90)
        for change in ({"tick": 1e-6}, {"tick": 0}, {"value_share": 1.}):
            with self.assertRaises(ValueError):
                volume_profile([10., 11.], [1, 1], **{"tick": .1, **change})
        with self.assertRaises(ValueError):
            volume_profile([10., 11.], [0, 0], tick=.1)

    @staticmethod
    def pair(seed, shift, share=.8):
        rng, steps = np.random.default_rng(seed), 6000
        common, one, two = (np.cumsum(rng.normal(0, 1e-3, steps)) for _ in range(3))
        x, y = np.sqrt(share)*common+np.sqrt(1-share)*one, np.sqrt(share)*common+np.sqrt(1-share)*two
        first, second = (np.sort(rng.choice(np.arange(20, steps), count, replace=False)) for count in (1500, 750))
        return first.astype(float), np.exp(x[first]), second.astype(float), np.exp(y[second-shift])

    def test_overlap_sum_matches_every_pair(self):
        first, a, second, b = self.pair(1, 0)
        first, second, a, b = first[:60], second[:40], np.diff(np.log(a[:60])), np.diff(np.log(b[:40]))
        direct = [sum(a[i]*b[j] for j in range(len(b)) if max(first[i], second[j]) < min(first[i+1], second[j+1])) for i in range(len(a))]
        np.testing.assert_allclose(_overlap_products(first, a, second, b), direct, atol=1e-18)

    def test_direction_is_reported_only_for_a_real_lead(self):
        lags = [-8, -4, -2, 0, 2, 4, 8]
        for shift, leader in ((4, "FIRST"), (-4, "SECOND")):
            if shift > 0:
                found = lead_lag(*self.pair(2, shift), lags=lags, replications=200)
            else:
                first, a, second, b = self.pair(2, 4)
                found = lead_lag(second, b, first, a, lags=lags, replications=200)
            self.assertEqual((found["leader"], found["best_lag"]), (leader, shift))
        together = [lead_lag(*self.pair(seed, 0), lags=lags, replications=200) for seed in range(30)]
        self.assertTrue(all(found["link_chance"] <= .05 for found in together))
        self.assertLessEqual(sum(found["leader"] != "NONE" for found in together), 4)
        with self.assertRaisesRegex(ValueError, "symmetric"):
            lead_lag(*self.pair(2, 0), lags=[0, 1, 2])


class StoredEventTests(unittest.TestCase):
    def test_events_land_on_the_first_bar_at_or_after_them(self):
        from datetime import timedelta

        from gig.data.ingestion import PointInTimeStore, UniverseStore
        from gig.data.validated import admit_bars
        from gig.service.calculator_journal import CalculatorJournalWorkspace
        from test_alpha_team import BEGIN, NAMES, SOURCE, stamp

        rng = np.random.default_rng(1)
        closes = 50*np.exp(np.cumsum(rng.normal(0, .01, (160, 6)), axis=0))
        closes[100:, 2] *= 1.2
        rows = [{"instrument_id": NAMES[k], "timestamp": stamp(day), "available_at": stamp(day),
                 **dict.fromkeys(("open", "high", "low", "close"), float(closes[day, k])), "volume": 1000}
                for day in range(160) for k in range(6) if (day, k) != (120, 0)]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            PointInTimeStore(root/"bars.sqlite").ingest(admit_bars(rows, source=SOURCE, classification="SYNTHETIC", corporate_action_policy="RAW",
                                                                   currency="USD"))
            UniverseStore(root/"universe.sqlite").ingest({"universe_id": "u", "source": SOURCE, "effective_at": stamp(-1), "available_at": stamp(-1),
                "members": [{"instrument_id": n, "symbol": n[3:], "calendar": "XNYS", "currency": "USD"} for n in NAMES[:6]]})
            workspace = CalculatorJournalWorkspace(root)
            at = [("US:N02", 99, 1), ("US:N02", 100, 0), ("US:N03", 80, 0), ("US:N04", 90, 0), ("US:N05", 110, 0), ("US:N01", 70, 0),
                  ("US:ZZ", 90, 0), ("US:N01", 900, 0), ("US:N01", -5, 0), ("US:N01", 119, 1)]
            events = [{"instrument_id": name, "timestamp": (BEGIN+timedelta(days=day, hours=late)).isoformat()} for name, day, late in at]
            request = {"operation": "from-bars", "kind": "event-study-panel", "request": {
                "source": SOURCE, "classification": "SYNTHETIC", "currency": "USD", "universe_id": "u", "start": stamp(0), "end": stamp(159),
                "as_of": stamp(159), "adjustment": "RAW"}, "inputs": {"events": events[1:], "before": 2, "after": 3, "estimation": 30, "replications": 200}}
            saved = workspace.run(request).to_dict()["data"]
            self.assertEqual(saved["source"]["events_left_out"], {"other_instrument": 1, "outside_window": 2, "on_dropped_date": 1})
            jump = saved["inputs"]["events"][0]
            self.assertGreater(saved["inputs"]["returns"][jump["period"]][jump["asset"]], .15)
            with self.assertRaisesRegex(ValueError, "one event per period"):
                workspace.run({**request, "inputs": {**request["inputs"], "events": events}})
            for change in ({"events": [{"instrument_id": "US:N01"}]}, {"events": [{**events[0], "period": 3}]}, {}):
                with self.assertRaises(ValueError):
                    workspace.run({**request, "inputs": change})
            basket = {**request, "kind": "cointegrated-basket", "inputs": {"simulations": 200}, "instruments": ["US:N03", "US:N01"]}
            chosen = workspace.run(basket).to_dict()["data"]
            self.assertEqual((chosen["source"]["instruments"], chosen["result"]["names"]), (["US:N03", "US:N01"], 2))
            self.assertAlmostEqual(chosen["inputs"]["returns"][0][0], closes[1, 3]/closes[0, 3]-1, places=12)
            for names in (["US:N03"], ["US:N03", "US:N03"], ["US:N03", "US:ZZ"]):
                with self.assertRaises(ValueError):
                    workspace.run({**basket, "instruments": names})


if __name__ == "__main__":
    unittest.main()
