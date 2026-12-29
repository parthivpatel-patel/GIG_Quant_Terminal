"""Operations desk: local dependencies, broker gate and archive counts."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gig.service.markets_desk_workspace import MarketsDeskWorkspace
from gig.service.operations_desk_workspace import OperationsDeskWorkspace


class OperationsDeskTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.desk = OperationsDeskWorkspace(self.root)

    def call(self):
        found = self.desk.run({"operation": "list"}).to_dict()
        self.assertEqual(found["state"], "AVAILABLE")
        self.assertFalse(found["data"]["trading_approved"])
        return found["data"]

    def test_the_report_keeps_the_broker_disabled(self):
        found = self.call()
        self.assertTrue(found["broker_connectivity_disabled"])
        self.assertFalse(found["trading_authorized"])
        self.assertEqual(found["data_readiness"], "UNKNOWN")
        self.assertTrue(found["dependencies"])
        self.assertTrue(all("available" in row for row in found["dependencies"]))
        self.assertEqual(found["sources"], 0)
        self.assertNotIn("path", found)

    def test_saved_bars_are_counted_in_the_archive(self):
        saved = MarketsDeskWorkspace(self.root).run({
            "operation": "admit", "source": "ops-bars", "classification": "SYNTHETIC", "currency": "USD",
            "lines": "AAA, 2026-01-02, 100\nBBB, 2026-01-02, 80",
        }).to_dict()["data"]
        self.assertIsNone(saved["refused"])
        self.assertEqual(self.call()["sources"], 1)

    def test_an_unknown_operation_is_rejected(self):
        with self.assertRaises(ValueError):
            self.desk.run({"operation": "halt"})
