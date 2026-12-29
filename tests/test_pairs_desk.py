"""Pairs desk: prepare a dataset from stored bars, run a study, and replay it."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gig.service.pairs_desk_workspace import PairsDeskWorkspace
from test_persisted_data import INSTRUMENTS, dataset_request, seed_persisted_fixture
from test_persisted_pairs import pair_bars


class PairsDeskTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.request = seed_persisted_fixture(self.root, periods=120, rows=pair_bars())
        self.desk = PairsDeskWorkspace(self.root)

    def call(self, operation, **fields):
        found = self.desk.run({"operation": operation, **fields}).to_dict()
        self.assertEqual(found["state"], "AVAILABLE", operation)
        self.assertFalse(found["data"]["trading_approved"])
        return found["data"]

    def test_a_saved_dataset_can_be_studied_and_replayed(self):
        from gig.service.dataset_workspace import PersistedDatasetWorkspace
        dataset = PersistedDatasetWorkspace(self.root).build(self.request).to_dict()["data"]
        listed = self.call("list")
        self.assertEqual(listed["datasets"][0]["dataset_id"], dataset["dataset_id"])
        found = self.call("study", dataset_id=dataset["dataset_id"], training_window=60, test_size=15, embargo=1, entry_z=0, cost_bps=12, borrow_bps=50)
        self.assertIsNone(found["refused"])
        self.assertGreater(found["metrics"]["evaluations"], 0)
        self.assertTrue(found["screening"])
        self.assertTrue(any(row["value"] is not None for row in found["path"]))
        again = self.call("replay", run_id=found["run_id"])
        self.assertEqual(again["replay_state"], "REPRODUCED_FROM_SAVED_DATASET")
        self.assertEqual(self.call("show", run_id=found["run_id"])["metrics"], found["metrics"])

    def test_stored_bars_become_a_dataset_without_a_prior_universe(self):
        request = dataset_request(periods=120)
        found = self.call("prepare", source=request["source"], classification="SYNTHETIC", currency="USD", names=[row["instrument_id"] for row in INSTRUMENTS],
                          start=request["start"], end=request["end"], as_of=request["as_of"])
        self.assertIsNone(found["refused"])
        self.assertEqual(found["dataset"]["names"], 2)
        study = self.call("study", dataset_id=found["dataset"]["dataset_id"], training_window=60, test_size=15, embargo=1)
        self.assertIsNone(study["refused"])
        self.assertEqual(self.call("list")["runs"][0]["run_id"], study["run_id"])

    def test_a_window_that_cannot_be_built_says_why(self):
        request = dataset_request(periods=120)
        with self.assertRaises(ValueError):
            self.desk.run({"operation": "prepare", "source": request["source"], "classification": "SYNTHETIC", "currency": "USD",
                           "names": ["US:AAA"], "start": request["start"], "end": request["end"], "as_of": request["as_of"]})
        missing = self.call("prepare", source="missing", classification="SYNTHETIC", currency="USD", names=["US:AAA", "US:BBB"],
                            start=request["start"], end=request["end"], as_of=request["as_of"])
        self.assertIsNone(missing["dataset"])
        self.assertTrue(missing["refused"])
        other = self.call("prepare", source=request["source"], classification="SYNTHETIC", currency="EUR", names=["US:AAA", "US:BBB"],
                          start=request["start"], end=request["end"], as_of=request["as_of"])
        self.assertIsNone(other["dataset"])
        self.assertIn("USD", other["refused"])


if __name__ == "__main__":
    unittest.main()
