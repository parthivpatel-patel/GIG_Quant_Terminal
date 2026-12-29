"""Scores desk: factor ranks, model scores, and a replay of the saved record."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.persisted_research import PersistedResearchWorkspace
from gig.service.scores_desk_workspace import ScoresDeskWorkspace
from test_persisted_data import dataset_request, seed_persisted_fixture


class ScoresDeskTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.request = seed_persisted_fixture(self.root)
        self.desk = ScoresDeskWorkspace(self.root)

    def call(self, operation, **fields):
        found = self.desk.run({"operation": operation, **fields}).to_dict()
        self.assertEqual(found["state"], "AVAILABLE", operation)
        self.assertFalse(found["data"]["trading_approved"])
        return found["data"]

    def test_an_empty_desk_lists_no_scores(self):
        listed = self.call("list")
        self.assertEqual(listed["scores"], [])
        self.assertIn("momentum", listed["modes"])

    def test_a_saved_dataset_can_be_ranked_and_replayed(self):
        dataset = PersistedDatasetWorkspace(self.root).build(self.request).to_dict()["data"]
        found = self.call("factor", dataset_id=dataset["dataset_id"], mode="momentum", momentum_lookback=10,
                          reversion_lookback=5)
        self.assertIsNone(found["refused"])
        self.assertEqual(len(found["scores"]), 2)
        self.assertEqual(found["kind"], "factor")
        listed = self.call("list")
        self.assertEqual(listed["scores"][0]["signal_id"], found["signal_id"])
        shown = self.call("show", signal_id=found["signal_id"])
        self.assertEqual(shown["signal_id"], found["signal_id"])
        again = self.call("replay", signal_id=found["signal_id"])
        self.assertEqual(again["replay_state"], "REPRODUCED_FROM_SAVED_SCORE")

    def test_a_model_run_is_scored_and_a_missing_dataset_is_returned_as_data(self):
        missing = self.call("factor", dataset_id="0"*64, mode="momentum")
        self.assertTrue(missing["refused"])
        dataset = PersistedDatasetWorkspace(self.root).build(dataset_request()).to_dict()["data"]
        unknown = self.call("factor", dataset_id=dataset["dataset_id"], mode="not-a-mode")
        self.assertTrue(unknown["refused"])
        run = PersistedResearchWorkspace(self.root).run({
            "dataset_id": dataset["dataset_id"], "model": "ridge", "min_train": 30, "test_size": 12, "embargo": 1,
            "seed": 17,
        }).to_dict()["data"]
        found = self.call("ensemble", run_ids=[run["run_id"]], lookback=20, min_ic_observations=5)
        self.assertIsNone(found["refused"])
        self.assertEqual(found["kind"], "ensemble")
        self.assertEqual(found["models"][0]["model"], "ridge")
        self.assertEqual(found["models"][0]["observations"], 20)
        empty = self.call("ensemble", run_ids=[])
        self.assertTrue(empty["refused"])
