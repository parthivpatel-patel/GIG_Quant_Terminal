"""Signed delta intervals on the actual simulated USD book and its working quantities."""
from __future__ import annotations

import math
import tempfile
import unittest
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
