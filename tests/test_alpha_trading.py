import sys
import unittest
from pathlib import Path

import numpy as np

from gig.research_org import alpha_team, alpha_trading

sys.path.insert(0, str(Path(__file__).parent))
from test_alpha_team import SETTINGS, market, panel_of  # noqa: E402

LAST = 459


def priced(closes, volumes, last=LAST):
    """The study panel with prices. Fills sit halfway between two closes."""
    held, traded = closes[1:last+1], volumes[1:last+1].astype(float)
    return {**panel_of(closes, volumes, 0, last), "dropped_timestamps": [], "closes": held.tolist(),
            "fills": ((held+closes[:last])/2).tolist(), "dollar_volumes": (held*traded).tolist()}


class AlphaTradingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.closes, cls.volumes = market(.15, LAST+1)
        cls.proposal = alpha_team.study(panel_of(cls.closes, cls.volumes, 0, 400), alpha_team.settings_from(SETTINGS), earlier_studies=0, refuted=[])
        cls.panel = priced(cls.closes, cls.volumes)

    def trade(self, panel=None, proposal=None, **terms):
        return alpha_trading.trade(proposal or self.proposal, panel or self.panel, alpha_trading.terms_from(terms))

    def test_blotter_rebuilds_the_account_and_every_lost_dollar_has_a_cause(self):
        for terms in ({}, {"capital": 1e8}, {"capital": 20_000., "borrow_bps": 2000}):
            found = self.trade(**terms)
            lost = sum(row["amount"] for row in found["shortfall"])
            self.assertAlmostEqual(found["profit_without_costs"]-found["profit"], lost, delta=1e-9*found["capital"])
            borrow = next(row["amount"] for row in found["shortfall"] if row["cause"] == "borrow")
            self.assertAlmostEqual(sum(row["profit"] for row in found["holdings"])-borrow, found["profit"], delta=1e-9*found["capital"])
            last = found["path"][-1]
            self.assertAlmostEqual(last["cash"]+sum(row["value"] for row in found["holdings"]), found["ending_value"], delta=1e-9*found["capital"])
        short = self.trade(priced(self.closes, self.volumes, 415))
        self.assertEqual(short["fills"], len(short["blotter"]))
        cash, shares = short["capital"], dict.fromkeys(self.panel["instruments"], 0)
        for row in short["blotter"]:
            cash -= row["shares"]*row["price"]+row["cost"]
            shares[row["instrument"]] += row["shares"]
        borrow = next(row["amount"] for row in short["shortfall"] if row["cause"] == "borrow")
        self.assertAlmostEqual(cash-borrow, short["path"][-1]["cash"], delta=1e-6)
        self.assertEqual(shares, {row["instrument"]: row["shares"] for row in short["holdings"]})

    def test_targets_and_fills_never_use_later_bars(self):
        early, full = self.trade(priced(self.closes, self.volumes, 430)), self.trade()
        self.assertEqual(early["path"], full["path"][:len(early["path"])])
        self.assertEqual(full["path"][0]["value"], full["capital"])
        changed = {**self.panel, "fills": [row if t != 400 else [2*x for x in row] for t, row in enumerate(self.panel["fills"])]}
        self.assertEqual(self.trade(changed)["path"][0], full["path"][0])
        self.assertNotEqual(self.trade(changed)["path"][1]["value"], full["path"][1]["value"])

    def test_volume_limit_binds_and_leftover_is_priced(self):
        found = self.trade(capital=1e8, max_participation=.01)
        self.assertGreater(found["days_volume_limit_met"], 0)
        self.assertLessEqual(max(row["share_of_volume"] for row in found["blotter"]), .01+1e-9)
        self.assertNotEqual(next(row["amount"] for row in found["shortfall"] if row["cause"] == "unfilled"), 0.)
        quiet = {**self.panel, "dollar_volumes": [row if t <= 399 else [0.]*12 for t, row in enumerate(self.panel["dollar_volumes"])]}
        still = self.trade(quiet)
        self.assertEqual((still["fills"], still["profit"], still["cost_per_dollar_bps"]), (0, 0., None))

    def test_free_trading_at_the_close_matches_the_free_book(self):
        ideal = {**self.panel, "fills": [self.panel["closes"][0], *self.panel["closes"][:-1]]}
        found = self.trade(ideal, spread_bps=0, impact=0, fee_bps=0, borrow_bps=0, max_participation=.5)
        self.assertAlmostEqual(found["profit"], found["profit_without_costs"], delta=1e-6)

    def test_loss_limit_closes_the_book_for_good(self):
        proposal = {**self.proposal, "settings": {**self.proposal["settings"], "drawdown_limit": .02}}
        found = self.trade(proposal=proposal, spread_bps=200)
        self.assertEqual(found["state"], "STOPPED_AT_LOSS_LIMIT")
        after = [row for row in found["path"] if row["date"] > found["stopped_on"]]
        self.assertTrue(after and all(row["gross"] == 0. for row in after))
        self.assertTrue(all(row["shares"] == 0 for row in found["holdings"]))
        self.assertTrue(found["costs_above_assumed"])

    def test_terms_names_and_dates_are_checked(self):
        for bad in ({"capital": True}, {"capital": 1.}, {"leverage": 2}, {"max_participation": 0.}, []):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                alpha_trading.terms_from(bad)
        with self.assertRaisesRegex(ValueError, "same names"):
            self.trade({**self.panel, "instruments": self.panel["instruments"][::-1]})
        with self.assertRaisesRegex(ValueError, "decision date"):
            self.trade({**self.panel, "timestamps": ["x"]*LAST})
        self.assertTrue(np.isfinite(self.trade()["daily_sharpe"]))


if __name__ == "__main__":
    unittest.main()
