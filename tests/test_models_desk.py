"""Models desk: train a saved dataset, score without training, and replay the run."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.models_desk_workspace import ModelsDeskWorkspace
from test_persisted_data import INSTRUMENTS, dataset_request, seed_persisted_fixture


class ModelsDeskTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.request = seed_persisted_fixture(self.root)
        self.desk = ModelsDeskWorkspace(self.root)

    def call(self, operation, **fields):
        found = self.desk.run({"operation": operation, **fields}).to_dict()
        self.assertEqual(found["state"], "AVAILABLE", operation)
        self.assertFalse(found["data"]["trading_approved"])
        return found["data"]

    def test_a_saved_dataset_can_be_trained_scored_and_replayed(self):
        dataset = PersistedDatasetWorkspace(self.root).build(self.request).to_dict()["data"]
        listed = self.call("list")
        self.assertEqual(listed["datasets"][0]["dataset_id"], dataset["dataset_id"])
        self.assertTrue(any(row["model"] == "ridge" and row["available"] for row in listed["models"]))
        found = self.call("train", dataset_id=dataset["dataset_id"], model="ridge", min_train=30, test_size=12, embargo=1, seed=17)
        self.assertIsNone(found["refused"])
        self.assertGreater(found["metrics"]["oos_count"], 0)
        self.assertTrue(found["path"])
        scored = self.call("score", run_id=found["run_id"])
        self.assertIsNone(scored["refused"])
        self.assertGreater(scored["scored"]["predictions"], 0)
        again = self.call("replay", run_id=found["run_id"])
        self.assertEqual(again["replay_state"], "REPRODUCED_FROM_SAVED_DATASET")
        self.assertEqual(self.call("show", run_id=found["run_id"])["metrics"], found["metrics"])

    def test_stored_bars_become_a_dataset_the_desk_can_train(self):
        request = dataset_request()
        found = self.call("prepare", source=request["source"], classification="SYNTHETIC", currency="USD",
                          names=[row["instrument_id"] for row in INSTRUMENTS], start=request["start"], end=request["end"], as_of=request["as_of"])
        self.assertIsNone(found["refused"])
        trained = self.call("train", dataset_id=found["dataset"]["dataset_id"], model="ridge", min_train=30, test_size=12, embargo=1, seed=17)
        self.assertIsNone(trained["refused"])
        self.assertEqual(self.call("list")["runs"][0]["run_id"], trained["run_id"])

    def test_a_model_that_cannot_fit_says_why(self):
        dataset = PersistedDatasetWorkspace(self.root).build(self.request).to_dict()["data"]
        found = self.call("train", dataset_id=dataset["dataset_id"], model="not-a-model", min_train=30, test_size=12, embargo=1, seed=17)
        self.assertIsNone(found["run"])
        self.assertTrue(found["refused"])
        missing = self.call("train", dataset_id="0"*64, model="ridge", min_train=30, test_size=12, embargo=1, seed=17)
        self.assertIsNone(missing["run"])
        self.assertTrue(missing["refused"])


if __name__ == "__main__":
    unittest.main()
