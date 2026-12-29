"""Research desk: screen a saved dataset, read the labels, and replay the screen."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.research_desk_workspace import ResearchDeskWorkspace
from test_persisted_data import dataset_request, seed_persisted_fixture


class ResearchDeskTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.request = seed_persisted_fixture(self.root)
        self.desk = ResearchDeskWorkspace(self.root)

    def call(self, operation, **fields):
        found = self.desk.run({"operation": operation, **fields}).to_dict()
        self.assertEqual(found["state"], "AVAILABLE", operation)
        self.assertFalse(found["data"]["trading_approved"])
        return found["data"]

    def test_an_empty_desk_lists_no_screens(self):
        listed = self.call("list")
        self.assertEqual(listed["screens"], [])
        self.assertIn("momentum", listed["modes"])

    def test_a_saved_dataset_can_be_screened_and_replayed(self):
        dataset = PersistedDatasetWorkspace(self.root).build(self.request).to_dict()["data"]
        found = self.call("screen", dataset_id=dataset["dataset_id"], mode="momentum", momentum_lookback=10, reversion_lookback=5,
                          buy_threshold=0.0, sell_threshold=-0.01)
        self.assertIsNone(found["refused"])
        self.assertTrue(found["labels"])
        self.assertGreater(found["metrics"]["instruments"], 0)
        listed = self.call("list")
        self.assertEqual(listed["screens"][0]["screen_id"], found["screen_id"])
        shown = self.call("show", screen_id=found["screen_id"])
        self.assertEqual(shown["screen_id"], found["screen_id"])
        again = self.call("replay", screen_id=found["screen_id"])
        self.assertEqual(again["replay_state"], "REPRODUCED_FROM_SAVED_SCREEN")

    def test_a_missing_dataset_and_an_unknown_mode_are_returned_as_data(self):
        missing = self.call("screen", dataset_id="0"*64, mode="momentum")
        self.assertTrue(missing["refused"])
        dataset = PersistedDatasetWorkspace(self.root).build(dataset_request()).to_dict()["data"]
        unknown = self.call("screen", dataset_id=dataset["dataset_id"], mode="not-a-mode")
        self.assertTrue(unknown["refused"])
