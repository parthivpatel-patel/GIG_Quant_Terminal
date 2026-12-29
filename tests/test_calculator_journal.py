"""Saved calculator runs replay from the pinned inputs and reject a changed record."""
from __future__ import annotations

import asyncio
import sqlite3
import tempfile
import unittest
from pathlib import Path

import httpx
import pandas as pd

from gig.service.app import create_app
from gig.service.calculator_journal import (
    MAX_RECORDS,
    CalculatorJournal,
    CalculatorJournalWorkspace,
    aligned_returns,
    dated_examples,
    panel_series,
)
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.quant_analytics import ANALYSES
from test_persisted_data import INSTRUMENTS, dataset_request, seed_persisted_fixture


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)/"state"
        self.journal = CalculatorJournal(self.root)

    def test_every_registered_calculator_replays_its_example(self):
        self.assertGreaterEqual(len(ANALYSES), 32)
        for kind, analysis in ANALYSES.items():
            with self.subTest(kind):
                saved = self.journal.save(kind, analysis.example)
                again = self.journal.save(kind, analysis.example)
                self.assertEqual(again["record_id"], saved["record_id"])
                replayed = CalculatorJournal(self.root).replay(saved["record_id"])
                self.assertEqual(replayed["replay_state"], "REPRODUCED_FROM_PINNED_INPUTS")
                self.assertEqual(replayed["result"], saved["result"])
                self.assertFalse(replayed["trading_approved"])

    def test_a_changed_record_or_a_missing_one_is_refused(self):
        saved = self.journal.save("track-record-length", {"sharpe": .1, "benchmark": 0, "skew": -.5, "kurtosis": 5, "confidence": .95})
        with sqlite3.connect(self.journal.path) as db:
            db.execute("UPDATE records SET body=replace(body,'0.1','0.2') WHERE id=?", (saved["record_id"],))
        with self.assertRaisesRegex(ValueError, "integrity"):
            self.journal.replay(saved["record_id"])
        fresh = CalculatorJournal(self.root/"empty")
        with self.assertRaises(FileNotFoundError):
            fresh.replay(saved["record_id"])
        self.assertFalse(fresh.path.exists())
        with self.assertRaises(ValueError):
            self.journal.save("not-a-calculator", {})
        with self.assertRaises(ValueError):
            self.journal.replay("not-a-hash")

    def test_the_journal_stops_at_its_stated_capacity(self):
        for index in range(MAX_RECORDS):
            self.journal.save("track-record-length", {"sharpe": .05+index/10000})
        with self.assertRaisesRegex(ValueError, "capacity"):
            self.journal.save("track-record-length", {"sharpe": .9})
        self.assertEqual(sqlite3.connect(self.journal.path).execute("SELECT COUNT(*) FROM records").fetchone()[0], MAX_RECORDS)


class HTTPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def heartbeat():
            while True:
                await asyncio.sleep(.01)
        self.heartbeat = asyncio.create_task(heartbeat())

    async def asyncTearDown(self):
        self.heartbeat.cancel()
        await asyncio.gather(self.heartbeat, return_exceptions=True)

    async def test_save_and_replay_over_the_local_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            transport = httpx.ASGITransport(app=create_app(state_dir=Path(directory)))
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                endpoint = "/api/v1/workspace/calculator-journal"
                saved = await client.post(endpoint, json={"operation": "save", "kind": "roll-spread",
                                                          "inputs": ANALYSES["roll-spread"].example})
                self.assertEqual(saved.status_code, 200, saved.text)
                body = saved.json()
                self.assertEqual(body["provenance"]["classification"], "MODEL_ESTIMATE")
                self.assertEqual(body["provenance"]["readiness"], "RESEARCH_ONLY")
                self.assertEqual(body["data"]["result"]["spread_state"], "IDENTIFIED")
                replay = await client.post(endpoint, json={"operation": "replay", "record_id": body["data"]["record_id"]})
                self.assertEqual(replay.json()["data"]["replay_state"], "REPRODUCED_FROM_PINNED_INPUTS")
                missing = await client.post(endpoint, json={"operation": "replay", "record_id": "0"*64})
                self.assertEqual(missing.json()["state"], "UNAVAILABLE")
                for bad in ({"operation": "save", "kind": "roll-spread"},
                            {"operation": "save", "kind": "roll-spread", "inputs": {"prices": [1, 2]}, "broker": "live"},
                            {"operation": "replay"},
                            {"operation": "trade", "kind": "roll-spread", "inputs": {}}):
                    self.assertEqual((await client.post(endpoint, json=bad)).status_code, 422)
                hostile = await client.post(endpoint, json={"operation": "replay", "record_id": body["data"]["record_id"]},
                                            headers={"Origin": "https://hostile.invalid"})
                self.assertEqual(hostile.status_code, 403)

    async def test_a_saved_dataset_series_is_calculated_and_replayed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed_persisted_fixture(root)
            dataset = PersistedDatasetWorkspace(root).build(dataset_request()).to_dict()["data"]
            transport = httpx.ASGITransport(app=create_app(state_dir=root))
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                endpoint = "/api/v1/workspace/calculator-journal"
                saved = await client.post(endpoint, json={
                    "operation": "from-dataset", "dataset_id": dataset["dataset_id"],
                    "kind": "cornish-fisher-var", "instrument_id": "US:AAA", "field": "return_1",
                    "inputs": {"confidence": 0.95}})
                self.assertEqual(saved.status_code, 200, saved.text)
                body = saved.json()
                self.assertEqual(body["data"]["source"]["dataset_classification"], "SYNTHETIC")
                self.assertFalse(body["data"]["trading_approved"])
                self.assertGreater(body["data"]["source"]["observations"], 30)
                replay = await client.post(endpoint, json={"operation": "replay", "record_id": body["data"]["record_id"]})
                self.assertEqual(replay.json()["data"]["result"], body["data"]["result"])
                refused = await client.post(endpoint, json={
                    "operation": "from-dataset", "dataset_id": dataset["dataset_id"],
                    "kind": "roll-spread", "instrument_id": "US:AAA", "field": "return_1", "inputs": {}})
                self.assertEqual(refused.status_code, 422)

    async def test_named_factor_binding_http_restart_and_rejected_ambiguous_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed_persisted_fixture(root)
            dataset = PersistedDatasetWorkspace(root).build(dataset_request()).to_dict()["data"]
            covariance = CalculatorJournalWorkspace(root).run({
                "operation": "from-dataset", "dataset_id": dataset["dataset_id"], "kind": "ledoit-wolf",
                "instruments": ["US:AAA", "US:BBB"], "field": "return_1", "inputs": {},
            }).to_dict()["data"]
            endpoint = "/api/v1/workspace/calculator-journal"
            request = {"operation": "from-record", "record_id": covariance["record_id"], "kind": "factor-neutral",
                       "factor_exposures_by_instrument": {"US:AAA": [1.], "US:BBB": [-1.]}, "inputs": {}}
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(state_dir=root)), base_url="http://test") as client:
                result = await client.post(endpoint, json=request)
                self.assertEqual(result.status_code, 200, result.text)
                saved = result.json()["data"]
                refused = await client.post(endpoint, json={**request, "inputs": {"factor_exposures": [[1.], [-1.]]}})
                self.assertEqual(refused.status_code, 422)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(state_dir=root)), base_url="http://test") as client:
                replay = await client.post(endpoint, json={"operation": "replay", "record_id": saved["record_id"]})
                self.assertEqual(replay.status_code, 200, replay.text)
                self.assertEqual(replay.json()["data"]["result"], saved["result"])
                self.assertFalse(replay.json()["data"]["trading_approved"])


class DatasetBindingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "state"
        seed_persisted_fixture(self.root)
        built = PersistedDatasetWorkspace(self.root).build(dataset_request()).to_dict()
        self.dataset = built["data"]
        self.workspace = CalculatorJournalWorkspace(self.root)

    def test_only_a_leading_return_warmup_may_be_absent(self):
        rows = [{"instrument_id": "US:AAA", "return_1": None},
                {"instrument_id": "US:AAA", "return_1": 0.01},
                {"instrument_id": "US:AAA", "return_1": None}]
        with self.assertRaisesRegex(ValueError, "leading warmup"):
            panel_series(rows, "US:AAA", "return_1")
        rows[2]["return_1"] = True
        with self.assertRaisesRegex(ValueError, "finite"):
            panel_series(rows, "US:AAA", "return_1")
        with self.assertRaisesRegex(ValueError, "missing observation"):
            panel_series([{"instrument_id": "US:AAA", "close": 1.0}, {"instrument_id": "US:AAA", "close": None}],
                         "US:AAA", "close")
        partial = [{"instrument_id": "US:AAA", "timestamp": "t1", "return_1": 0.01},
                   {"instrument_id": "US:BBB", "timestamp": "t1", "return_1": None},
                   {"instrument_id": "US:AAA", "timestamp": "t2", "return_1": 0.02},
                   {"instrument_id": "US:BBB", "timestamp": "t2", "return_1": -0.01}]
        with self.assertRaisesRegex(ValueError, "partial"):
            aligned_returns(partial, ["US:AAA", "US:BBB"], "return_1")

    def test_the_extracted_series_is_pinned_after_the_dataset_is_removed(self):
        saved = self.workspace.run({
            "operation": "from-dataset", "dataset_id": self.dataset["dataset_id"],
            "kind": "stationary-bootstrap", "instrument_id": "US:AAA", "field": "return_1",
            "inputs": {"mean_block": 5, "replications": 100, "seed": 1, "confidence": 0.95},
        }).to_dict()
        data = saved["data"]
        series = [row["return_1"] for row in self.dataset["panel_rows"]
                  if row["instrument_id"] == "US:AAA" and row["return_1"] is not None]
        self.assertEqual(data["inputs"]["series"], series)
        self.assertEqual(data["source"]["extraction"], "PANEL_ROWS_IN_STORED_ORDER_NO_IMPUTATION")
        self.assertEqual(data["source"]["leading_missing_observations"], 1)
        self.assertFalse(data["trading_approved"])
        manual = CalculatorJournal(self.root).save("stationary-bootstrap", data["inputs"])
        self.assertNotEqual(manual["record_id"], data["record_id"])
        self.assertEqual(manual["result"], data["result"])
        spread = self.workspace.run({
            "operation": "from-dataset", "dataset_id": self.dataset["dataset_id"],
            "kind": "roll-spread", "instrument_id": "US:BBB", "field": "close", "inputs": {},
        }).to_dict()["data"]
        closes = [row["close"] for row in self.dataset["panel_rows"] if row["instrument_id"] == "US:BBB"]
        self.assertEqual(spread["inputs"]["prices"], closes)
        self.assertEqual(spread["source"]["leading_missing_observations"], 0)
        panel = self.workspace.run({
            "operation": "from-dataset", "dataset_id": self.dataset["dataset_id"],
            "kind": "ledoit-wolf", "instruments": ["US:BBB", "US:AAA"], "field": "return_1", "inputs": {},
        }).to_dict()["data"]
        self.assertEqual(panel["source"]["assets"], 2)
        self.assertEqual(panel["source"]["skipped_all_missing_timestamps"], 1)
        self.assertEqual(panel["source"]["extraction"], "ALIGNED_RETURN_PANEL_NO_IMPUTATION")
        columns = list(zip(*panel["inputs"]["returns"], strict=True))
        other = [row["return_1"] for row in self.dataset["panel_rows"]
                 if row["instrument_id"] == "US:BBB" and row["return_1"] is not None]
        self.assertEqual(list(columns[0]), other)
        self.assertEqual(list(columns[1]), series)
        allocation = self.workspace.run({
            "operation": "from-dataset", "dataset_id": self.dataset["dataset_id"],
            "kind": "minimum-cvar", "instruments": ["US:AAA", "US:BBB"], "field": "return_1",
            "inputs": {"confidence": 0.95, "max_weight": 1},
        }).to_dict()["data"]
        self.assertEqual(len(allocation["result"]["weights"]), 2)
        self.assertFalse(allocation["trading_approved"])
        self.assertAlmostEqual(sum(allocation["result"]["weights"]), 1)
        (self.root / "research-datasets" / "datasets" / f"{self.dataset['dataset_id']}.json").unlink()
        replayed = self.workspace.run({"operation": "replay", "record_id": data["record_id"]}).to_dict()
        self.assertEqual(replayed["data"]["replay_state"], "REPRODUCED_FROM_PINNED_INPUTS")
        self.assertEqual(replayed["data"]["result"], data["result"])
        covariance = self.workspace.run({"operation": "replay", "record_id": panel["record_id"]}).to_dict()
        self.assertEqual(covariance["data"]["result"], panel["result"])
        missing = self.workspace.run({
            "operation": "from-dataset", "dataset_id": self.dataset["dataset_id"],
            "kind": "roll-spread", "instrument_id": "US:BBB", "field": "close", "inputs": {},
        }).to_dict()
        self.assertEqual(missing["state"], "UNAVAILABLE")

    def test_unbound_or_mismatched_fields_are_refused(self):
        base = {"operation": "from-dataset", "dataset_id": self.dataset["dataset_id"], "instrument_id": "US:AAA"}
        for payload in (
            {**base, "kind": "cornish-fisher-var", "field": "close", "inputs": {}},
            {**base, "kind": "stationary-bootstrap", "field": "return_1",
             "inputs": {"series": [0.01, -0.02], "mean_block": 2}},
            {**base, "kind": "ledoit-wolf", "field": "return_1", "inputs": {}},
            {**base, "kind": "roll-spread", "field": "close", "inputs": {}, "broker": "live"},
            {**base, "kind": "roll-spread", "field": "close"},
        ):
            with self.assertRaises(ValueError):
                self.workspace.run(payload)

    def test_a_saved_covariance_allocates_without_rereading_the_dataset(self):
        covariance = self.workspace.run({
            "operation": "from-dataset", "dataset_id": self.dataset["dataset_id"],
            "kind": "ledoit-wolf", "instruments": ["US:AAA", "US:BBB"], "field": "return_1", "inputs": {},
        }).to_dict()["data"]
        allocated = self.workspace.run({
            "operation": "from-record", "record_id": covariance["record_id"],
            "kind": "hierarchical-risk-parity", "inputs": {},
        }).to_dict()["data"]
        self.assertEqual(allocated["source"]["parent_record_id"], covariance["record_id"])
        self.assertEqual(allocated["source"]["dataset_classification"], "SYNTHETIC")
        self.assertEqual(len(allocated["result"]["weights"]), 2)
        self.assertFalse(allocated["trading_approved"])
        diversified = self.workspace.run({
            "operation": "from-record", "record_id": covariance["record_id"],
            "kind": "maximum-diversification", "inputs": {"max_weight": 1},
        }).to_dict()["data"]
        self.assertAlmostEqual(sum(diversified["result"]["weights"]), 1)
        (self.root / "research-datasets" / "datasets" / f"{self.dataset['dataset_id']}.json").unlink()
        replayed = self.workspace.run({"operation": "replay", "record_id": allocated["record_id"]}).to_dict()
        self.assertEqual(replayed["data"]["result"]["weights"], allocated["result"]["weights"])
        manual = self.workspace.run({
            "operation": "save", "kind": "roll-spread", "inputs": ANALYSES["roll-spread"].example,
        }).to_dict()["data"]
        with self.assertRaisesRegex(ValueError, "Ledoit-Wolf"):
            self.workspace.run({"operation": "from-record", "record_id": manual["record_id"],
                                "kind": "hierarchical-risk-parity", "inputs": {}})
        with self.assertRaisesRegex(ValueError, "unbound"):
            self.workspace.run({"operation": "from-record", "record_id": covariance["record_id"],
                                "kind": "hierarchical-risk-parity", "inputs": {"covariance": [[1, 0], [0, 1]]}})

    def test_factor_neutral_binds_instrument_names_and_replays_without_dataset(self):
        covariance = self.workspace.run({
            "operation": "from-dataset", "dataset_id": self.dataset["dataset_id"],
            "kind": "ledoit-wolf", "instruments": ["US:BBB", "US:AAA"], "field": "return_1", "inputs": {},
        }).to_dict()["data"]
        request = {"operation": "from-record", "record_id": covariance["record_id"],
                   "kind": "factor-neutral", "inputs": {"max_weight": .75},
                   "factor_exposures_by_instrument": {"US:AAA": [1.], "US:BBB": [-1.]}}
        result = self.workspace.run(request).to_dict()["data"]
        self.assertEqual(result["inputs"]["factor_exposures"], [[-1.], [1.]])
        self.assertAlmostEqual(result["result"]["weights"][0], .5, places=7)
        self.assertEqual(result["source"]["factor_knowledge_at"], "UNKNOWN")
        self.assertEqual(result["source"]["dataset_classification"], "SYNTHETIC")
        self.assertFalse(result["trading_approved"])
        ordered = {**request, "factor_exposures_by_instrument": {"US:BBB": [-1.], "US:AAA": [1.]}}
        self.assertEqual(self.workspace.run(ordered).to_dict()["data"]["record_id"], result["record_id"])
        for changed in ({}, {"US:AAA": [1.]}, {"US:AAA": [1.], "US:BBB": [-1.], "US:CCC": [0.]}):
            with self.assertRaises(ValueError):
                self.workspace.run({**request, "factor_exposures_by_instrument": changed})
        for inputs in ({"factor_exposures": [[1.], [-1.]]}, {"covariance": [[1., 0.], [0., 1.]]}):
            with self.assertRaises(ValueError):
                self.workspace.run({**request, "inputs": inputs})
        (self.root / "research-datasets" / "datasets" / f"{self.dataset['dataset_id']}.json").unlink()
        again = CalculatorJournalWorkspace(self.root).run({"operation": "replay", "record_id": result["record_id"]})
        self.assertEqual(again.to_dict()["data"]["result"], result["result"])
        self.assertFalse((self.root / "execution-engine").exists())

    def test_from_screen_binds_black_litterman_and_risk_parity(self):
        from gig.service.persisted_research import PersistedResearchWorkspace
        from gig.service.research_screen import ResearchScreenWorkspace
        from gig.service.signal_workspace import SignalWorkspace
        from test_persisted_flow_http import seed_flow

        request = seed_flow(self.root)
        dataset = PersistedDatasetWorkspace(self.root).build(request).to_dict()["data"]
        run = PersistedResearchWorkspace(self.root).run({
            "dataset_id": dataset["dataset_id"], "model": "lightgbm",
            "min_train": 30, "test_size": 12, "embargo": 1, "seed": 17,
        }).to_dict()["data"]
        signal = SignalWorkspace(self.root).run({
            "run_ids": [run["run_id"]], "now": request["as_of"],
            "lookback": 20, "min_ic_observations": 5,
        }).to_dict()["data"]
        screen = ResearchScreenWorkspace(self.root).run({
            "signal_id": signal["signal_id"], "buy_threshold": 0.0, "sell_threshold": -0.01,
        }).to_dict()["data"]
        instruments = [row["instrument_id"] for row in screen["rows"][:2]]
        self.assertEqual(len(instruments), 2)
        covariance = self.workspace.run({
            "operation": "from-dataset", "dataset_id": dataset["dataset_id"],
            "kind": "ledoit-wolf", "instruments": instruments, "field": "return_1", "inputs": {},
        }).to_dict()["data"]
        litterman = self.workspace.run({
            "operation": "from-screen", "screen_id": screen["screen_id"],
            "record_id": covariance["record_id"], "kind": "black-litterman",
            "inputs": {"risk_aversion": 2.5, "tau": 0.05},
        }).to_dict()
        self.assertEqual(litterman["state"], "AVAILABLE", litterman)
        self.assertFalse(litterman["data"]["trading_approved"])
        self.assertEqual(len(litterman["data"]["result"]["expected_excess_returns"]), 2)
        self.assertGreaterEqual(litterman["data"]["source"]["view_count"], 1)
        parity = self.workspace.run({
            "operation": "from-screen", "screen_id": screen["screen_id"],
            "record_id": covariance["record_id"], "kind": "risk-parity", "inputs": {},
        }).to_dict()
        self.assertEqual(parity["state"], "AVAILABLE", parity)
        self.assertAlmostEqual(sum(parity["data"]["result"]["weights"]), 1.0, places=6)
        self.assertFalse(parity["data"]["trading_approved"])
        regime = self.workspace.run({
            "operation": "from-screen", "screen_id": screen["screen_id"],
            "record_id": covariance["record_id"], "kind": "risk-parity", "inputs": {},
            "regime_short_bars": 20, "regime_long_bars": 60,
        }).to_dict()
        self.assertEqual(regime["state"], "AVAILABLE", regime)
        self.assertIn("regime", regime["data"]["source"])
        self.assertEqual(regime["data"]["source"]["extraction"],
                         "RESEARCH_SCREEN_REGIME_TILTED_LEDOIT_WOLF_COVARIANCE")
        self.assertAlmostEqual(sum(regime["data"]["result"]["weights"]), 1.0, places=6)
        self.assertEqual(len(regime["data"]["source"]["regime"]["name_scales"]), 2)
        self.assertGreaterEqual(regime["data"]["source"]["regime"]["regime_scale"], 0.1)
        self.assertLessEqual(regime["data"]["source"]["regime"]["regime_scale"], 10.0)
        hrp = self.workspace.run({
            "operation": "from-screen", "screen_id": screen["screen_id"],
            "record_id": covariance["record_id"], "kind": "hierarchical-risk-parity",
            "inputs": {}, "regime_short_bars": 20, "regime_long_bars": 60,
        }).to_dict()
        self.assertEqual(hrp["state"], "AVAILABLE", hrp)
        self.assertAlmostEqual(sum(hrp["data"]["result"]["weights"]), 1.0, places=6)
        self.assertIn("regime", hrp["data"]["source"])
        with self.assertRaisesRegex(ValueError, "together"):
            self.workspace.run({
                "operation": "from-screen", "screen_id": screen["screen_id"],
                "record_id": covariance["record_id"], "kind": "risk-parity", "inputs": {},
                "regime_short_bars": 20,
            })

    def test_saved_signal_history_weights_models_without_future_dates(self):
        from gig.service.persisted_research import PersistedResearchWorkspace
        from gig.service.signal_workspace import SignalWorkspace
        from test_persisted_flow_http import seed_flow

        request = seed_flow(self.root)
        dataset = PersistedDatasetWorkspace(self.root).build(request).to_dict()["data"]
        runs = [PersistedResearchWorkspace(self.root).run({
            "dataset_id": dataset["dataset_id"], "model": model, "min_train": 30, "test_size": 12,
            "embargo": 1, "seed": 17}).to_dict()["data"]["run_id"] for model in ("lightgbm", "ridge")]
        signal = SignalWorkspace(self.root).run({
            "run_ids": runs, "now": request["as_of"], "lookback": 30, "min_ic_observations": 5}).to_dict()["data"]
        payload = {"operation": "from-signal", "signal_id": signal["signal_id"], "kind": "online-weights",
                   "inputs": {"switch_rate": .02}}
        saved = self.workspace.run(payload).to_dict()["data"]
        dates = {row["model"]: {p["timestamp"]: p["ic"] for p in row["dates"]} for row in signal["diagnostics"]}
        first = saved["source"]["first_date"]
        self.assertEqual(saved["inputs"]["losses"][0],
                         [(1-dates[model][first])/2 for model in saved["source"]["models"]])
        self.assertEqual(saved["source"]["run_ids"], signal["run_ids"])
        self.assertAlmostEqual(sum(saved["result"]["weights"]), 1.)
        self.assertEqual(self.workspace.journal.replay(saved["record_id"])["result"], saved["result"])
        with self.assertRaisesRegex(ValueError, "unbound"):
            self.workspace.run({**payload, "inputs": {"losses": [[0., 1.]]}})
        single = SignalWorkspace(self.root).run({
            "run_ids": runs[:1], "now": request["as_of"], "lookback": 30, "min_ic_observations": 5}).to_dict()["data"]
        with self.assertRaisesRegex(ValueError, "two scored model runs"):
            self.workspace.run({**payload, "signal_id": single["signal_id"]})

    def seeded_screen(self):
        from gig.service.persisted_research import PersistedResearchWorkspace
        from gig.service.research_screen import ResearchScreenWorkspace
        from gig.service.signal_workspace import SignalWorkspace
        from test_persisted_flow_http import seed_flow

        request = seed_flow(self.root)
        dataset = PersistedDatasetWorkspace(self.root).build(request).to_dict()["data"]
        run = PersistedResearchWorkspace(self.root).run({
            "dataset_id": dataset["dataset_id"], "model": "lightgbm",
            "min_train": 30, "test_size": 12, "embargo": 1, "seed": 17}).to_dict()["data"]
        signal = SignalWorkspace(self.root).run({
            "run_ids": [run["run_id"]], "now": request["as_of"],
            "lookback": 20, "min_ic_observations": 5}).to_dict()["data"]
        scores = sorted(row["prediction"] for row in signal["rows"])
        middle = (scores[0]+scores[-1])/2
        thresholds = {"buy_threshold": max(middle, 0.0), "sell_threshold": min(middle, -1e-9)}
        screen = ResearchScreenWorkspace(self.root).run(
            {"signal_id": signal["signal_id"], **thresholds}).to_dict()["data"]
        covariance = self.workspace.run({
            "operation": "from-dataset", "dataset_id": dataset["dataset_id"], "kind": "ledoit-wolf",
            "instruments": [row["instrument_id"] for row in screen["rows"]],
            "field": "return_1", "inputs": {}}).to_dict()["data"]
        return request, screen, covariance

    def test_screen_alphas_become_neutral_weights_that_sizing_keeps(self):
        from gig.service.research_strategy import ResearchStrategyWorkspace
        request, screen, covariance = self.seeded_screen()
        stances = {row["instrument_id"]: row["stance"] for row in screen["rows"]}
        self.assertLessEqual({"RESEARCH_BUY", "RESEARCH_SELL"}, set(stances.values()))
        payload = {"operation": "from-screen", "screen_id": screen["screen_id"], "record_id": covariance["record_id"],
                   "kind": "market-neutral", "alpha_scale": .05, "inputs": {"max_name": .3, "risk_aversion": 5}}
        saved = self.workspace.run(payload).to_dict()["data"]
        weights = dict(zip(saved["source"]["instruments"], saved["result"]["weights"], strict=True))
        self.assertAlmostEqual(sum(weights.values()), 0., places=9)
        self.assertGreater(saved["result"]["gross"], .1)
        for name, weight in weights.items():
            sign = {"RESEARCH_BUY": 1, "RESEARCH_SELL": -1}.get(stances[name], 0)
            self.assertGreaterEqual(weight*sign, 0.)
            self.assertTrue(sign or weight == 0)
        self.assertEqual(saved["source"]["alpha_calibration"], "UNCALIBRATED_RESEARCH_WEIGHTS")
        self.assertEqual(self.workspace.journal.replay(saved["record_id"])["result"], saved["result"])

        sized = ResearchStrategyWorkspace(self.root).size({
            "screen_id": screen["screen_id"], "now": request["as_of"], "portfolio_notional": "10000000",
            "max_name_notional": "10000000", "lot_size": 1, "calculator_record_id": saved["record_id"]}).to_dict()["data"]
        signed = {row["instrument_id"]: float(row["target_notional"])*(1 if row["side"] == "buy" else -1)/1e7
                  for row in sized["rows"]}
        for name, weight in weights.items():
            self.assertAlmostEqual(signed.get(name, 0.), weight, places=6)

        for change, message in (({"inputs": {"expected_returns": [1.]}}, "unbound"), ({"alpha_scale": 0}, "positive"),
                                ({"kind": "risk-parity", "inputs": {}}, "alpha_scale applies"),
                                ({"regime_short_bars": 20, "regime_long_bars": 60}, "regime windows")):
            with self.assertRaisesRegex(ValueError, message):
                self.workspace.run({**payload, **change})

    def test_screen_plans_and_size_risk_bind_pinned_evidence(self):
        from gig.service.research_strategy import ResearchStrategyWorkspace
        request, screen, covariance = self.seeded_screen()
        names = covariance["source"]["instruments"]
        link = {"screen_id": screen["screen_id"], "record_id": covariance["record_id"], "operation": "from-screen"}
        plan = self.workspace.run({**link, "kind": "multi-period-allocation", "alpha_scale": .05, "inputs": {
            "linear_costs": [.0001]*len(names), "horizon": 3, "half_life": 2, "max_name": .2}}).to_dict()["data"]
        self.assertGreaterEqual(plan["result"]["planning_gain"], -1e-9)
        self.assertLessEqual(max(abs(w) for row in plan["result"]["path"] for w in row["weights"]), .2+1e-9)
        buys = [row["instrument_id"] for row in screen["rows"] if row["research_weight"] > 0]
        robust = {**link, "kind": "robust-allocation", "inputs": {}}
        if len(buys) < 2:
            with self.assertRaisesRegex(ValueError, "two research buys"):
                self.workspace.run(robust)
        else:
            result = self.workspace.run(robust).to_dict()["data"]
            self.assertEqual(set(result["source"]["instruments"]), set(buys))
            self.assertEqual(result["inputs"]["observations"], covariance["source"]["observations"])

        sized = ResearchStrategyWorkspace(self.root).size({
            "screen_id": screen["screen_id"], "now": request["as_of"], "portfolio_notional": "1000000",
            "max_name_notional": "200000", "lot_size": 1}).to_dict()["data"]
        chosen = [row["instrument_id"] for row in sized["rows"]]
        narrow = self.workspace.run({
            "operation": "from-dataset", "dataset_id": screen["dataset_id"], "kind": "ledoit-wolf",
            "instruments": chosen, "field": "return_1", "inputs": {}}).to_dict()["data"]
        bind = {"operation": "from-size-record", "size_id": sized["size_id"], "record_id": narrow["record_id"]}
        stress = self.workspace.run({**bind, "kind": "reverse-stress", "inputs": {"target_loss": .03}}).to_dict()["data"]
        self.assertAlmostEqual(stress["result"]["achieved_loss"], .03, places=9)
        hedge = self.workspace.run({**bind, "kind": "hedge-overlay", "inputs": {
            "hedge_exposures": [[1.]+[0.]*(len(chosen)-1)]}}).to_dict()["data"]
        self.assertLessEqual(hedge["result"]["hedged_volatility"], hedge["result"]["unhedged_volatility"])
        self.assertEqual(hedge["source"]["argument"], "exposures/covariance")
        with self.assertRaisesRegex(ValueError, "requires target_loss"):
            self.workspace.run({**bind, "kind": "reverse-stress", "inputs": {}})

    def test_long_return_history_binds_volatility_and_tail_models(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dataset = PersistedDatasetWorkspace(root).build(seed_persisted_fixture(root, periods=300)).to_dict()["data"]
            workspace = CalculatorJournalWorkspace(root)
            bind = {"operation": "from-dataset", "dataset_id": dataset["dataset_id"], "instrument_id": "US:AAA", "field": "return_1"}
            for kind, inputs in (("volatility-premium", {"implied": [{"days": 5, "volatility": .3}]}),
                                 ("pareto-tail", {"confidence": .97})):
                saved = workspace.run({**bind, "kind": kind, "inputs": inputs}).to_dict()["data"]
                self.assertEqual((saved["source"]["observations"], len(saved["inputs"]["returns"])), (299, 299))
                self.assertFalse(saved["trading_approved"])
                replayed = workspace.run({"operation": "replay", "record_id": saved["record_id"]}).to_dict()["data"]
                self.assertEqual(replayed["result"], saved["result"])

    def test_dated_examples_bind_model_studies_and_leave_out_open_outcomes(self):
        from gig.timestamps import aware_timestamp

        bind = {"operation": "from-dataset", "dataset_id": self.dataset["dataset_id"], "instruments": ["US:BBB", "US:AAA"], "field": "features"}
        for kind, inputs in (("model-tuning", {"trials": 4, "outer_folds": 2, "inner_folds": 2}), ("feature-contribution", {"folds": 2}),
                             ("retraining-policy", {"intervals": [5], "windows": [None], "replications": 200}),
                             ("feature-drift", {"recent_periods": 5})):
            with self.subTest(kind):
                saved = self.workspace.run({**bind, "kind": kind, "inputs": inputs}).to_dict()["data"]
                pinned = saved["inputs"]
                rows = sorted(self.dataset["rows"], key=lambda row: (aware_timestamp(row["timestamp"]), row["instrument_id"]))
                self.assertEqual(pinned["names"], sorted(rows[0]["features"]))
                self.assertEqual(pinned["features"], [[row["features"][name] for name in pinned["names"]] for row in rows])
                self.assertEqual(len(set(pinned["periods"])), len({row["timestamp"] for row in rows}))
                if kind != "feature-drift":
                    self.assertEqual(pinned["target"], [row["target"] for row in rows])
                    self.assertEqual(pinned["horizon"], self.dataset["request"]["horizon"])
                self.assertFalse(saved["trading_approved"])
                self.assertEqual(saved["source"]["dataset_classification"], "SYNTHETIC")
                replayed = self.workspace.run({"operation": "replay", "record_id": saved["record_id"]}).to_dict()["data"]
                self.assertEqual(replayed["result"], saved["result"])
        with self.assertRaisesRegex(ValueError, "unbound"):
            self.workspace.run({**bind, "kind": "model-tuning", "inputs": {"target": [0.]}})
        with self.assertRaisesRegex(ValueError, "no finished examples"):
            self.workspace.run({**bind, "instruments": ["US:ZZZ"], "kind": "feature-contribution", "inputs": {}})
        with self.assertRaises(ValueError):
            self.workspace.run({**bind, "instruments": ["US:AAA", "US:AAA"], "kind": "feature-contribution", "inputs": {}})
        last = max(aware_timestamp(row["label_end"]) for row in self.dataset["rows"])
        early = {**self.dataset, "as_of": (last-pd.Timedelta(hours=1)).isoformat()}
        kept = dated_examples(early, ["US:AAA", "US:BBB"])
        dropped = sum(aware_timestamp(row["label_end"]) == last for row in self.dataset["rows"])
        self.assertGreater(dropped, 0)
        self.assertEqual(len(kept["target"]), len(self.dataset["rows"])-dropped)

    def test_factor_discovery_reads_the_bar_archive_without_hindsight_membership(self):
        import math

        from gig.data.ingestion import UniverseStore
        from test_persisted_data import UNIVERSE, fixture_times

        names, periods, rows = [f"US:N{i}" for i in range(8)], 300, []
        stamps = [stamp.isoformat() for stamp in fixture_times(periods)]
        for index, stamp in enumerate(stamps):
            for k, name in enumerate(names):
                if (name == "US:N6" and index > 100) or (name == "US:N0" and index == 50):
                    continue
                close = (50+k)*math.exp(.02*math.sin(index*(.31+.07*k))+.01*math.cos(index*(1.3+.11*k)))
                rows.append({"instrument_id": name, "timestamp": stamp, "available_at": stamp, "open": close,
                             "high": close, "low": close, "close": close, "volume": 1000+10*index+k})
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            members = [{**INSTRUMENTS[0], "instrument_id": name, "symbol": name[3:]} for name in names]
            window = seed_persisted_fixture(root, periods=periods, rows=rows, members=members[:7])
            UniverseStore(root/"universe.sqlite").ingest({"universe_id": UNIVERSE, "source": "authored-universe-fixture",
                                                          "effective_at": stamps[200], "available_at": stamps[200], "members": members})
            for key in ("decision_delay_seconds", "horizon", "lookback"):
                window.pop(key)
            workspace = CalculatorJournalWorkspace(root)
            request = {"operation": "from-bars", "kind": "factor-discovery", "request": window,
                       "inputs": {"windows": [5, 10], "replications": 200}}
            saved = workspace.run(request).to_dict()["data"]
            source, pinned = saved["source"], saved["inputs"]
            self.assertEqual(source["instruments"], names[:6])
            self.assertEqual((source["excluded_members"], source["dropped_dates"]), (["US:N6"], 2))
            self.assertEqual((len(pinned["returns"]), source["observations"]), (297, 297))
            closes = {(row["instrument_id"], row["timestamp"]): row["close"] for row in rows}
            days = [t for t in range(1, periods) if t not in (50, 51)]
            for i in (0, 60, 296):
                t = days[i]
                self.assertEqual(pinned["volumes"][i], [1000+10*t+k for k in range(6)])
                for k in range(6):
                    self.assertAlmostEqual(pinned["returns"][i][k], closes[names[k], stamps[t]]/closes[names[k], stamps[t-1]]-1, places=12)
            self.assertEqual(source["dataset_classification"], "SYNTHETIC")
            self.assertFalse(saved["trading_approved"])
            covariance = workspace.run({**request, "kind": "ledoit-wolf", "inputs": {}}).to_dict()["data"]
            allocated = workspace.run({"operation": "from-record", "record_id": covariance["record_id"],
                                       "kind": "hierarchical-risk-parity", "inputs": {}}).to_dict()["data"]
            self.assertEqual(len(allocated["result"]["weights"]), 6)
            (root/"bars.sqlite").unlink()
            replayed = workspace.run({"operation": "replay", "record_id": saved["record_id"]}).to_dict()["data"]
            self.assertEqual(replayed["result"], saved["result"])
            self.assertEqual(workspace.run(request).to_dict()["state"], "UNAVAILABLE")
            for change in ({"inputs": {"volumes": [[1.]]}}, {"kind": "model-tuning"}, {"request": {**window, "horizon": 1}},
                           {"request": {"source": "x"}}):
                with self.assertRaises(ValueError):
                    workspace.run({**request, **change})
        with self.assertRaisesRegex(ValueError, "too short"):
            self.workspace.run({"operation": "from-dataset", "dataset_id": self.dataset["dataset_id"], "kind": "factor-discovery",
                                "instruments": ["US:AAA", "US:BBB"], "field": "return_1", "inputs": {}})

    def test_from_options_fits_svi_on_admitted_call_slice(self):
        from gig.options.analytics import black_scholes
        from gig.service.options_workspace import OptionsWorkspace
        from test_options_workspace import option_fixture, option_request

        options = OptionsWorkspace(self.root)
        fixture = option_fixture(underlying_id="US:OPT", source="authored-svi-bind")
        expiry = next(quote["expiry"] for quote in fixture["quotes"] if quote["right"] == "CALL")
        event = fixture["event_at"]
        from gig.timestamps import aware_timestamp
        ttm = (aware_timestamp(expiry).value - aware_timestamp(event).value) / (365 * 86400 * 1_000_000_000)
        for strike in (80, 95, 105, 120):
            mid = float(black_scholes(100, strike, .02, .01, .2, ttm, True)["price"])
            fixture["quotes"].append({
                "contract_id": f"SYN100-extra-{strike}-CALL", "expiry": expiry,
                "strike": strike, "right": "CALL", "multiplier": 100, "style": "EUROPEAN",
                "bid": mid - .01, "ask": mid + .01, "volume": 10, "open_interest": 100,
            })
        calls = [quote for quote in fixture["quotes"]
                 if quote["right"] == "CALL" and quote["expiry"] == expiry]
        self.assertGreaterEqual(len(calls), 5)
        request = option_request(
            underlying_id="US:OPT", source=fixture["source"],
            positions=[{"contract_id": calls[0]["contract_id"], "quantity": 1}],
        )
        options.ingest(fixture)
        run = options.run(request).to_dict()
        self.assertEqual(run["state"], "AVAILABLE", run)
        fitted = self.workspace.run({
            "operation": "from-options", "options_run_id": run["data"]["run_id"],
            "kind": "svi-smile", "expiry": expiry, "inputs": {},
        }).to_dict()
        self.assertEqual(fitted["state"], "AVAILABLE", fitted)
        self.assertFalse(fitted["data"]["trading_approved"])
        self.assertIn("parameters", fitted["data"]["result"])
        self.assertEqual(fitted["data"]["source"]["extraction"],
                         "ADMITTED_CALL_IV_TOTAL_VARIANCE_ONE_EXPIRY")
        self.assertGreaterEqual(fitted["data"]["source"]["quotes"], 5)
        sabr = self.workspace.run({
            "operation": "from-options", "options_run_id": run["data"]["run_id"],
            "kind": "sabr-smile", "expiry": expiry, "inputs": {"beta": .5},
        }).to_dict()
        self.assertEqual(sabr["state"], "AVAILABLE", sabr)
        self.assertFalse(sabr["data"]["trading_approved"])
        self.assertIn("parameters", sabr["data"]["result"])
        self.assertEqual(sabr["data"]["source"]["extraction"],
                         "ADMITTED_CALL_IV_SABR_ONE_EXPIRY")
        self.assertGreaterEqual(sabr["data"]["source"]["quotes"], 3)
        greeks = self.workspace.run({
            "operation": "from-options", "options_run_id": run["data"]["run_id"],
            "kind": "option-greeks-advanced", "contract_id": calls[0]["contract_id"],
            "inputs": {},
        }).to_dict()
        self.assertEqual(greeks["state"], "AVAILABLE", greeks)
        self.assertFalse(greeks["data"]["trading_approved"])
        self.assertIn("vanna", greeks["data"]["result"])
        self.assertEqual(greeks["data"]["source"]["extraction"],
                         "ADMITTED_OPTION_IV_HIGHER_ORDER_GREEKS")

    def test_from_options_calibrates_heston_only_on_selected_admitted_contracts(self):
        from datetime import timedelta

        from gig.options import exotics
        from gig.service.options_workspace import OptionsWorkspace
        from gig.timestamps import aware_timestamp
        from test_options_workspace import option_fixture, option_request

        options = OptionsWorkspace(self.root)
        fixture = option_fixture(underlying_id="US:HESTON", source="authored-heston-bind")
        event = aware_timestamp(fixture["event_at"])
        parameters = {"initial_variance": .04, "mean_reversion": 1.8, "long_run_variance": .06,
                      "vol_of_variance": .45, "correlation": -.55}
        fixture["quotes"] = []
        for days in (91, 273, 547):
            expiry = (event+timedelta(days=days)).isoformat()
            ttm = days/365
            for strike in (80., 90., 100., 110., 120.):
                if (strike, days) in {(80., 547), (120., 91)}:
                    continue
                price = exotics.heston(100, strike, .02, .01, ttm, True, **parameters)["price"]
                fixture["quotes"].append({
                    "contract_id": f"HESTON-{days}-{strike}", "expiry": expiry, "strike": strike,
                    "right": "CALL", "multiplier": 100, "style": "EUROPEAN",
                    "bid": price-.005, "ask": price+.005, "volume": 10, "open_interest": 100,
                })
        options.ingest(fixture)
        run = options.run(option_request(
            underlying_id="US:HESTON", source=fixture["source"], classification="SYNTHETIC", positions=[],
        )).to_dict()
        self.assertEqual(run["state"], "AVAILABLE", run)
        contract_ids = [quote["contract_id"] for quote in fixture["quotes"]]
        fitted = self.workspace.run({
            "operation": "from-options", "options_run_id": run["data"]["run_id"],
            "kind": "heston-calibration", "contract_ids": contract_ids, "inputs": {},
        }).to_dict()
        self.assertEqual(fitted["state"], "AVAILABLE", fitted)
        self.assertFalse(fitted["data"]["trading_approved"])
        self.assertEqual(fitted["data"]["source"]["options_input_classification"], "SYNTHETIC")
        self.assertEqual(fitted["data"]["source"]["extraction"],
                         "ADMITTED_EUROPEAN_OPTION_MIDPOINTS_HESTON")
        self.assertLess(fitted["data"]["result"]["rms_price_error"], .006)
        replayed = self.workspace.run({
            "operation": "replay", "record_id": fitted["data"]["record_id"],
        }).to_dict()
        self.assertEqual(replayed["data"]["result"], fitted["data"]["result"])
        with self.assertRaisesRegex(ValueError, "distinct contract_ids"):
            self.workspace.run({
                "operation": "from-options", "options_run_id": run["data"]["run_id"],
                "kind": "heston-calibration", "contract_ids": [*contract_ids[:-1], contract_ids[0]], "inputs": {},
            })
        surface = self.workspace.run({
            "operation": "from-options", "options_run_id": run["data"]["run_id"], "kind": "ssvi-surface", "inputs": {},
        }).to_dict()["data"]
        self.assertEqual((surface["source"]["calls_used"], surface["source"]["calls_left_out"]), (13, 0))
        self.assertEqual([len(row) for row in surface["source"]["contract_ids"]], [4, 5, 4])
        self.assertEqual(surface["result"]["expiries"], 3)
        self.assertLess(surface["result"]["volatility_rmse"], .01)
        self.assertFalse(surface["trading_approved"])
        self.assertEqual(self.workspace.run({"operation": "replay", "record_id": surface["record_id"]}).to_dict()["data"]["result"],
                         surface["result"])
        with self.assertRaisesRegex(ValueError, "overrides and subsets are refused"):
            self.workspace.run({"operation": "from-options", "options_run_id": run["data"]["run_id"], "kind": "ssvi-surface",
                                "inputs": {"slices": []}})

    def test_from_size_record_runs_conditional_stress(self):
        from gig.service.persisted_research import PersistedResearchWorkspace
        from gig.service.research_screen import ResearchScreenWorkspace
        from gig.service.research_strategy import ResearchStrategyWorkspace
        from gig.service.signal_workspace import SignalWorkspace
        from test_persisted_flow_http import seed_flow

        request = seed_flow(self.root)
        dataset = PersistedDatasetWorkspace(self.root).build(request).to_dict()["data"]
        run = PersistedResearchWorkspace(self.root).run({
            "dataset_id": dataset["dataset_id"], "model": "lightgbm",
            "min_train": 30, "test_size": 12, "embargo": 1, "seed": 17,
        }).to_dict()["data"]
        signal = SignalWorkspace(self.root).run({
            "run_ids": [run["run_id"]], "now": request["as_of"],
            "lookback": 20, "min_ic_observations": 5,
        }).to_dict()["data"]
        screen = ResearchScreenWorkspace(self.root).run({
            "signal_id": signal["signal_id"], "buy_threshold": 0.0, "sell_threshold": -0.01,
        }).to_dict()["data"]
        sized = ResearchStrategyWorkspace(self.root).size({
            "screen_id": screen["screen_id"], "now": request["as_of"],
            "portfolio_notional": "100000", "max_name_notional": "8000",
            "lot_size": 1, "vol_scale": "1",
        }).to_dict()
        self.assertEqual(sized["state"], "AVAILABLE", sized)
        instruments = [row["instrument_id"] for row in sized["data"]["rows"][:2]]
        self.assertEqual(len(instruments), 2)
        covariance = self.workspace.run({
            "operation": "from-dataset", "dataset_id": dataset["dataset_id"],
            "kind": "ledoit-wolf", "instruments": instruments, "field": "return_1", "inputs": {},
        }).to_dict()["data"]
        stressed = self.workspace.run({
            "operation": "from-size-record", "size_id": sized["data"]["size_id"],
            "record_id": covariance["record_id"], "kind": "conditional-stress",
            "inputs": {"shocked_assets": [0], "shocks": [-0.05]},
        }).to_dict()
        self.assertEqual(stressed["state"], "AVAILABLE", stressed)
        self.assertFalse(stressed["data"]["trading_approved"])
        self.assertIn("portfolio_return", stressed["data"]["result"])
        self.assertEqual(stressed["data"]["source"]["extraction"],
                         "RESEARCH_SIZE_WEIGHTS_PINNED_LEDOIT_WOLF_COVARIANCE")


if __name__ == "__main__":
    unittest.main()
