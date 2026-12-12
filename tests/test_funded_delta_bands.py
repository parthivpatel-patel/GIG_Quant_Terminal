"""Signed delta intervals on the actual simulated USD book and its working quantities."""
from __future__ import annotations

import math
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from statistics import NormalDist

from gig.service.funded_risk_workspace import FundedRiskWorkspace
from test_funded_accounting import NOW, funded_fill, reserve_request, seed_funded
from test_funded_risk import model_run, risk_request


class FundedDeltaBandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.book = seed_funded(self.base, "10000")
        self.risk = FundedRiskWorkspace(self.base)

    def reserve(self, client, symbol, quantity, *, side="buy"):
        self.book.run(reserve_request(client, symbol, side=side, quantity=str(quantity),
                                      limit_price="100" if symbol == "A" else "1", fee_budget="0"))

    def fill(self, client, quantity, price):
        self.book.run({"operation": "dispatch", "now": NOW.isoformat()})
        funded_fill(self.book, client, client + "-fill", quantity=str(quantity), price=str(price), fee="0")

    def report(self, ids):
        request = risk_request(ids)
        self.book.run({"operation": "mark", "now": NOW.isoformat(), "marks": request["marks"], "max_age_seconds": 60})
        return self.risk.run(request).to_dict()["data"]["report_id"]

    def test_mixed_equity_call_put_order_signs_and_remaining_quantities(self):
        ids = [model_run(self.base), model_run(self.base, "B", "BP", "PUT")]
        self.reserve("stock", "A", 5)
        self.fill("stock", 5, 100)
        self.reserve("call", "AC", 3)
        self.fill("call", 2, 1)
        self.reserve("put", "BP", 2)
        self.fill("put", 2, 1)
        self.reserve("sell-stock", "A", 2, side="sell")
        self.reserve("sell-put", "BP", 1, side="sell")
        query = {"report_id": self.report(ids)}
        result = self.risk.delta_bands(query).to_dict()
        self.assertEqual(result, FundedRiskWorkspace(self.base).delta_bands(query).to_dict())
        self.assertEqual(result["provenance"]["source_identity"], query["report_id"])
        a, b = result["data"]["rows"]
        self.assertEqual((a["underlying_id"], b["underlying_id"]), ("A", "B"))
        t = 1 / 365
        discount = math.exp(-.01 * t)
        d1 = (.02 - .01 + .2 ** 2 / 2) * math.sqrt(t) / .2
        call = 100 * discount * NormalDist().cdf(d1)
        put = call - 100 * discount
        # Each endpoint can be reached by one of the remaining order fill combinations.
        for row, held, low, high in ((a, 5 + 2*call, 3 + 2*call, 5 + 3*call),
                                     (b, 2*put, 2*put, put)):
            offset = row["theoretical_offset_shares"]
            self.assertAlmostEqual(row["held_delta_shares"], held, places=7)
            self.assertAlmostEqual(row["min_delta_shares"], low, places=7)
            self.assertAlmostEqual(row["max_delta_shares"], high, places=7)
            self.assertAlmostEqual(low + offset, -(high + offset), places=7)
            self.assertAlmostEqual(row["worst_residual_after_offset_shares"], abs(high+offset), places=7)
        self.assertFalse(result["data"]["funding_assessed_for_offset"])
        self.assertFalse(result["data"]["trading_approved"])
        self.reserve("later", "A", 1)
        self.assertEqual(result, self.risk.delta_bands(query).to_dict())

    def test_empty_verified_book_differs_from_missing_evidence(self):
        missing = self.risk.delta_bands({"report_id": "f"*64}).to_dict()
        self.assertEqual(missing["state"], "UNAVAILABLE")
        self.assertIsNone(missing["data"])
        empty = self.risk.delta_bands({"report_id": self.report([])}).to_dict()
        self.assertEqual(empty["state"], "AVAILABLE")
        self.assertEqual(empty["data"]["rows"], [])

    def test_lot_minimax_matches_exhaustive_integer_reference(self):
        from fractions import Fraction

        from gig.risk.delta_offset import minimax_lots

        for lo in range(-18, 19):
            for hi in range(lo, 19, 3):
                low, high = Fraction(lo, 2), Fraction(hi, 2)
                for lot in (1, 2, 5):
                    for buy, sell in ((0, 0), (2, 8), (6, 3), (10, 10)):
                        feasible = [q for q in range(-sell, buy + 1) if q % lot == 0]
                        expected = min(feasible, key=lambda x: (max(abs(low + x), abs(high + x)), abs(x)))
                        self.assertEqual(minimax_lots(low, high, lot, buy, sell), expected)

    def test_sell_cap_rechecks_working_reservation_and_exact_fee(self):
        self.reserve("stock", "A", 10)
        self.fill("stock", 10, 100)
        self.reserve("working-sale", "A", 4, side="sell")
        query = {"report_id": self.report([]), "offset": dict(underlying_id="A", lot_size=4,
                 max_shares=100, fee_per_share_usd="0.025")}
        result = self.risk.delta_bands(query).to_dict()
        lots = result["data"]["lot_comparison"]
        self.assertEqual(lots["unreserved_settled_shares"], "6")
        self.assertEqual(lots["signed_shares"], -4)
        self.assertEqual(lots["cash_required_usd"], "0.100")
        self.assertEqual(lots["after_worst_abs_delta_shares"], 6)
        self.assertEqual(lots["orders_submitted"], 0)
        self.assertFalse(lots["trading_approved"])
        self.assertEqual(FundedRiskWorkspace(self.base).delta_bands(query).to_dict(), result)
        for bad in ({"lot_size": True}, {"max_shares": 1}, {"fee_per_share_usd": 0.1},
                    {"underlying_id": "BP"}, {"fee_per_share_usd": "-1"}, {"execute": True}):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.risk.delta_bands({**query, "offset": {**query["offset"], **bad}})

    def test_fee_floor_and_pending_buy_cash_cannot_fund_a_second_use(self):
        ids = [model_run(self.base, "B", "BP", "PUT")]
        self.reserve("put", "BP", 1)
        self.fill("put", 1, 1)
        self.reserve("stock", "A", 2)
        request = risk_request(ids)
        request["limits"]["min_available_cash"] = 9500
        self.book.run({"operation": "mark", "now": NOW.isoformat(), "marks": request["marks"], "max_age_seconds": 60})
        identity = self.risk.run(request).to_dict()["data"]["report_id"]
        query = {"report_id": identity, "offset": dict(underlying_id="B", lot_size=1, max_shares=50, fee_per_share_usd="0")}
        lots = self.risk.delta_bands(query).to_dict()["data"]["lot_comparison"]
        self.assertEqual(lots["signed_shares"], 2)
        self.assertEqual(Decimal(lots["cash_remaining_above_floor_usd"]), Decimal(0))
        query["offset"]["fee_per_share_usd"] = "0.000000000001"
        limited = self.risk.delta_bands(query).to_dict()["data"]["lot_comparison"]
        self.assertEqual(limited["signed_shares"], 1)
        self.assertEqual(limited["cash_remaining_above_floor_usd"], "99.999999999999")

    def test_breached_report_withholds_lot_comparison(self):
        self.reserve("stock", "A", 5)
        self.fill("stock", 5, 100)
        request = risk_request([])
        request["limits"]["max_name_notional"] = 10
        self.book.run({"operation": "mark", "now": NOW.isoformat(), "marks": request["marks"], "max_age_seconds": 60})
        breached = self.risk.run(request).to_dict()
        self.assertEqual(breached["state"], "ERROR")
        identity = breached["provenance"]["model_identity"]
        lots = self.risk.delta_bands({"report_id": identity, "offset": dict(
            underlying_id="A", lot_size=1, max_shares=5, fee_per_share_usd="0")}).to_dict()["data"]["lot_comparison"]
        self.assertEqual(lots["state"], "UNAVAILABLE")
        self.assertNotIn("signed_shares", lots)
