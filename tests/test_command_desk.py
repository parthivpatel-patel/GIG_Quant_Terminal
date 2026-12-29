"""Command desk: saved research counts from the existing desks."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gig.service.command_desk_workspace import CommandDeskWorkspace
from gig.service.markets_desk_workspace import MarketsDeskWorkspace


class CommandDeskTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.desk = CommandDeskWorkspace(self.root)

    def call(self):
        found = self.desk.run({"operation": "list"}).to_dict()
        self.assertEqual(found["state"], "AVAILABLE")
        self.assertFalse(found["data"]["trading_approved"])
        return found["data"]

    def test_an_empty_workspace_lists_every_desk(self):
        found = self.call()
        self.assertEqual(found["saved"], 0)
        self.assertEqual(found["sources"], 0)
        self.assertTrue(found["broker_connectivity_disabled"])
        self.assertEqual([row["desk"] for row in found["desks"]],
                         ["Markets", "Statistical arbitrage", "Models", "Scores", "Research", "News", "Alpha team",
                          "Book risk", "Options", "Fund", "Execution"])
        self.assertTrue(all(row["latest"] == "None saved" for row in found["desks"]))

    def test_saved_bars_appear_on_the_markets_row(self):
        saved = MarketsDeskWorkspace(self.root).run({
            "operation": "admit", "source": "command-bars", "classification": "SYNTHETIC", "currency": "USD",
            "lines": "AAA, 2026-01-02, 100\nBBB, 2026-01-02, 80",
        }).to_dict()["data"]
        self.assertIsNone(saved["refused"])
        found = self.call()
        self.assertEqual(found["sources"], 1)
        self.assertEqual(found["desks"][0]["saved"], 1)
        self.assertEqual(found["desks"][0]["latest"], "command-bars")

    def test_an_unknown_operation_is_rejected(self):
        with self.assertRaises(ValueError):
            self.desk.run({"operation": "train"})
