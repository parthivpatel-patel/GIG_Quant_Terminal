"""Markets desk: store closes, list the archive, and read one name's path."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gig.service.markets_desk_workspace import MarketsDeskWorkspace

LINES = "\n".join(f"AAA, 2026-01-{day:02d}, {100+day}" for day in range(2, 8))+"\n"+"\n".join(
    f"BBB, 2026-01-{day:02d}, {80+day}" for day in range(2, 8))


class MarketsDeskTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.desk = MarketsDeskWorkspace(Path(scratch.name))

    def call(self, operation, **fields):
        found = self.desk.run({"operation": operation, **fields}).to_dict()
        self.assertEqual(found["state"], "AVAILABLE", operation)
        self.assertFalse(found["data"]["trading_approved"])
        return found["data"]

    def test_an_empty_archive_lists_nothing(self):
        listed = self.call("list")
        self.assertEqual(listed["bars"], [])
        self.assertEqual(listed["universes"], [])

    def test_saved_closes_are_listed_and_one_name_has_a_path(self):
        saved = self.call("admit", source="desk-bars", classification="SYNTHETIC", currency="USD", lines=LINES)
        self.assertIsNone(saved["refused"])
        self.assertEqual(saved["saved"], 12)
        listed = self.call("list")
        self.assertEqual(listed["bars"][0]["source"], "desk-bars")
        self.assertEqual(listed["bars"][0]["names"], 2)
        shown = self.call("show", source="desk-bars", classification="SYNTHETIC", currency="USD", instrument="BBB")
        self.assertIsNone(shown["refused"])
        self.assertEqual(shown["instrument"], "BBB")
        self.assertEqual(len(shown["path"]), 6)
        self.assertEqual(shown["path"][-1]["close"], 87)
        self.assertEqual({row["instrument"] for row in shown["quotes"]}, {"AAA", "BBB"})
        self.assertEqual(shown["quotes"][0]["volume"], 1)

    def test_a_bad_line_and_a_missing_source_are_returned_as_data(self):
        refused = self.call("admit", source="desk-bars", classification="SYNTHETIC", currency="USD", lines="AAA 2026-01-02 100")
        self.assertIsNone(refused["saved"])
        self.assertTrue(refused["refused"])
        missing = self.call("show", source="missing", classification="SYNTHETIC", currency="USD")
        self.assertTrue(missing["refused"])
        self.assertEqual(missing["quotes"], [])
