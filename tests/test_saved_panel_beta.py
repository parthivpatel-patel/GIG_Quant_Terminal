"""Asset-level equal-weight panel beta targets on pinned admitted returns."""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

import httpx
import numpy as np
from scipy.stats import linregress

from gig.service.app import create_app
from gig.service.calculator_journal import CalculatorJournalWorkspace, _saved_panel_betas
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.timestamps import aware_timestamp
from test_persisted_data import dataset_request, seed_persisted_fixture


class SavedBetaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        seed_persisted_fixture(self.root)
        self.dataset = PersistedDatasetWorkspace(self.root).build(dataset_request()).to_dict()["data"]
        self.workspace = CalculatorJournalWorkspace(self.root)
        self.covariance = self.workspace.run({
            "operation": "from-dataset", "dataset_id": self.dataset["dataset_id"], "kind": "ledoit-wolf",
            "instruments": ["US:BBB", "US:AAA"], "field": "return_1", "inputs": {},
        }).to_dict()["data"]
        self.request = {"operation": "from-record", "record_id": self.covariance["record_id"],
                        "kind": "factor-neutral", "factor_source": "SAVED_PANEL_EQUAL_WEIGHT_BETA",
                        "decision_at": self.dataset["as_of"], "inputs": {"factor_targets": [1.0]}}

    def test_source_aligned_beta_matches_independent_simple_regressions(self):
        result = self.workspace.run(self.request).to_dict()["data"]
        src = result["source"]
        model = src["factor_model"]
        matrix = np.asarray(self.covariance["inputs"]["returns"])
        proxy = matrix.mean(axis=1)
        expected = [linregress(proxy, values).slope for values in matrix.T]
        np.testing.assert_allclose(model["instrument_betas"], expected, rtol=1e-11)
        np.testing.assert_allclose(result["inputs"]["factor_exposures"], np.array(expected)[:, None])
        self.assertEqual(model["instruments"], ["US:BBB", "US:AAA"])
        self.assertEqual(model["observations"], len(matrix))
        self.assertAlmostEqual(expected[0] + expected[1], 2.0)
        self.assertAlmostEqual(np.dot(expected, result["result"]["weights"]), 1.0)
        self.assertEqual(src["factor_knowledge_at"], self.dataset["as_of"])
        self.assertEqual(src["historical_publication_time"], "UNKNOWN")
        self.assertEqual(src["dataset_classification"], "SYNTHETIC")
        self.assertFalse(result["trading_approved"])
        self.assertFalse(src["economically_validated"])

    def test_invalid_or_unavailable_inputs_never_save_a_child(self):
        before = aware_timestamp(self.dataset["as_of"]) - timedelta(microseconds=1)
        for changes in ({"decision_at": before.isoformat()}, {"decision_at": None},
                        {"factor_source": "market-beta"}, {"decision_at": "2026-01-01"},
                        {"factor_exposures_by_instrument": {}}, {"inputs": {"factor_exposures": [[1], [-1]]}},
                        {"inputs": {"factor_targets": [1e10]}}, {"kind": "maximum-diversification"},
                        {"inputs": {"covariance": [[0, 1], [1, 0]]}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.workspace.run({**self.request, **changes})
        with self.assertRaises(ValueError):
            self.workspace.run({k: v for k, v in self.request.items() if k != "decision_at"})
        for changed in ({"instruments": ["US:AAA", "US:BBB"]}, {"dataset_classification": "HISTORICAL"},
                        {"instruments": ["US:AAA", "US:MISSING"]}):
            forged = self.workspace.journal.save("ledoit-wolf", self.covariance["inputs"],
                                                source={**self.covariance["source"], **changed})
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.workspace.run({**self.request, "record_id": forged["record_id"]})
        with sqlite3.connect(self.workspace.journal.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM records WHERE kind='factor-neutral'").fetchone()[0], 0)

    def test_constant_reference_and_future_knowledge_are_refused(self):
        symbols = self.covariance["source"]["instruments"]
        parent = self.covariance
        rows = self.dataset["panel_rows"]
        index = next(i for i, row in enumerate(rows) if row["return_1"] is not None)
        late = list(rows)
        late[index] = {**rows[index], "available_at": self.dataset["as_of"]}
        with self.assertRaisesRegex(ValueError, "knowledge"):
            _saved_panel_betas(parent, {**self.dataset, "panel_rows": late}, symbols, self.dataset["as_of"])

        neutral = []
        matrix = []
        for i in range(20):
            row = [i * 0.001, -i * 0.001]
            matrix.append(row)
            stamp = (aware_timestamp(self.dataset["as_of"]) - timedelta(days=20-i)).isoformat()
            for symbol, value in zip(symbols, row, strict=True):
                neutral.append({"instrument_id": symbol, "timestamp": stamp, "available_at": stamp, "return_1": value})
        flat = {**parent, "source": {**parent["source"], "skipped_all_missing_timestamps": 0, "observations": 20},
                "inputs": {"returns": matrix}}
        with self.assertRaisesRegex(ValueError, "variation"):
            _saved_panel_betas(flat, {**self.dataset, "panel_rows": neutral}, symbols, self.dataset["as_of"])

    def test_http_restart_and_detached_replay(self):
        async def http_check():
            endpoint = "/api/v1/workspace/calculator-journal"

            async def post(payload):
                transport = httpx.ASGITransport(app=create_app(state_dir=self.root))
                async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                    return await client.post(endpoint, json=payload)

            saved = await post(self.request)
            self.assertEqual(saved.status_code, 200, saved.text)
            body = saved.json()["data"]
            source_path = self.root / "research-datasets" / "datasets" / (self.dataset["dataset_id"] + ".json")
            source_path.unlink()
            replay = await post({"operation": "replay", "record_id": body["record_id"]})
            self.assertEqual(replay.json()["data"]["source"], body["source"])
            self.assertEqual(replay.json()["data"]["result"], body["result"])
            self.assertEqual((await post(self.request)).json()["state"], "UNAVAILABLE")
            self.assertFalse((self.root / "execution-engine").exists())

        asyncio.run(http_check())
