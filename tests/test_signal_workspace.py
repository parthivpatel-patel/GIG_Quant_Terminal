"""OOS label-vintage scoring through actual allocation and offline accounting."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pandas as pd

from gig.execution.oms import OfflineOMS
from gig.service.allocation_workspace import ResearchAllocationWorkspace
from gig.service.contracts import EnvelopeSchema
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.execution_workspace import ExecutionWorkspace
from gig.service.persisted_research import PersistedResearchWorkspace
from gig.service.portfolio_workspace import PortfolioWorkspace
from gig.service.signal_workspace import SignalWorkspace, score_runs
from test_persisted_flow_http import allocation_request, seed_flow


def scoring_fixture(periods=10):
    """Reference values for the scoring formula, not fitted-model evidence."""
    times = pd.date_range("2026-01-01T00:00:00Z", periods=periods)
    rows, labels = [], []
    for stamp in times:
        for i, symbol in enumerate(("A", "B", "C")):
            rows.append({"instrument_id": symbol, "timestamp": stamp.isoformat(), "prediction": float(i), "model_id": "fixture-model"})
            labels.append({"instrument_id": symbol, "timestamp": stamp.isoformat(), "target": float(i)/100,
                "label_end": (stamp+pd.Timedelta(hours=1)).isoformat(),
                "label_vintages": [{"target": float(i)/100,
                    "label_end": (stamp+pd.Timedelta(hours=1)).isoformat(),
                    "knowledge_at": (stamp+pd.Timedelta(hours=1)).isoformat()}]})
    dataset = {"dataset_id": "fixture-dataset", "source": "authored-scoring-reference", "classification": "SYNTHETIC", "rows": labels}
    runs = [{"run_id": "fixture-run", "rows": rows, "model_ids": ["fixture-model"], "model": "reference",
             "prediction_kind": "AUTHORED_NUMERICAL_REFERENCE"}]
    request = {"now": times[-1].isoformat(), "run_ids": ["fixture-run"], "lookback": 20, "min_ic_observations": 5}
    return runs, dataset, request


class SignalScoringReferenceTests(unittest.TestCase):
    def test_model_budget_caps_positive_votes_and_measures_rank_disagreement(self):
        from copy import deepcopy

        from gig.service.signal_workspace import _budgeted_weights

        weights, summary = _budgeted_weights([{"model": m, "raw_adaptive_weight": w}
            for m, w in (("A", .81), ("B", .17), ("C", .02), ("D", 0))],
            {"max_model_weight_bps": 5000, "min_active_models": 2})
        self.assertAlmostEqual(weights[0], .5)
        self.assertAlmostEqual(weights[1], .5 * 17 / 19)
        self.assertAlmostEqual(weights[2], .5 * 2 / 19)
        self.assertEqual(weights[3], 0)
        self.assertAlmostEqual(summary["effective_model_count"], 1 / sum(w*w for w in weights))
        runs, dataset, request = scoring_fixture()
        other = deepcopy(runs[0])
        other.update(model="challenger", run_id="fixture-run-b")
        for row in other["rows"][-3:]:
            row["prediction"] = -row["prediction"]
        policy = {"model_budget": {"max_model_weight_bps": 5000, "min_active_models": 2}}
        result = score_runs([*runs, other], dataset, {**request, **policy})
        self.assertEqual(result["model_budget"]["effective_model_count"], 2)
        self.assertEqual([r["weighted_rank_dispersion"] for r in result["rows"]], [.5, 0, .5])
        self.assertFalse(result["usable_for_portfolio"])
        self.assertFalse(result["trading_approved"])
        self.assertEqual(result["diagnostics"][0]["confidence"]["state"], "UNKNOWN")
        unscored = score_runs([*runs, other], dataset, {**request, **policy, "min_ic_tstat": 0})
        self.assertEqual(unscored["model_budget"]["state"], "UNKNOWN")
        self.assertTrue(all(r["unavailable_budget_gates"] == ["min_ic_tstat"] for r in unscored["diagnostics"]))
        with self.assertRaisesRegex(ValueError, "one nominated run"):
            score_runs([*runs, {**other, "model": runs[0]["model"]}], dataset, {**request, **policy})

    def test_declared_family_is_not_reduced_after_model_selection(self):
        runs, dataset, request = scoring_fixture(21)
        # Twenty known ICs (+1 for 17 dates, -1 for three), HAC lag 2, t(19).
        for row in runs[0]["rows"][51:60]:
            row["prediction"] *= -1
        other = deepcopy(runs[0])
        other.update(model="other", run_id="other")
        runs.append(other)
        request["run_ids"].append("other")
        control = {"declared_trials": 2, "family_alpha_bps": 500}
        request["model_budget"] = {"max_model_weight_bps": 6000, "min_active_models": 2, "multiple_testing": control}
        result = score_runs(runs, dataset, request)
        self.assertTrue(result["usable_for_portfolio"])
        for model in result["diagnostics"]:
            self.assertAlmostEqual(model["trial_control"]["adjusted_pvalue"], .01365650607932167, places=12)
            self.assertEqual(model["adaptive_weight"], .5)
        control["declared_trials"] = 8
        result = score_runs(runs, dataset, request)
        self.assertEqual(result["rows"], [])
        for model in result["diagnostics"]:
            self.assertAlmostEqual(model["trial_control"]["adjusted_pvalue"], .05462602431728669, places=12)
            self.assertGreater(model["trial_control"]["pre_screen_weight"], 0)
            self.assertEqual(model["trial_control"]["state"], "REJECT")
        for row in runs[1]["rows"][51:60]:
            row["prediction"] *= -1
        result = score_runs(runs, dataset, request)
        self.assertEqual(result["diagnostics"][1]["trial_control"]["reason"], "UNIDENTIFIED_STANDARD_ERROR")
        self.assertEqual(result["diagnostics"][0]["trial_control"]["state"], "REJECT")
        request["lookback"] = 19
        self.assertEqual(score_runs(runs, dataset, request)["diagnostics"][0]["trial_control"]["reason"],
                         "INSUFFICIENT_DATES")

    def test_positive_ic_reference_and_unknown_calibration(self):
        runs, dataset, request = scoring_fixture()
        result = score_runs(runs, dataset, request)
        self.assertEqual(result["scoring_state"], "AVAILABLE")
        self.assertEqual(result["diagnostics"][0]["mean_oos_rank_ic"], 1.)
        self.assertAlmostEqual(result["diagnostics"][0]["raw_adaptive_weight"], 9/29)
        self.assertEqual([r["prediction"] for r in result["rows"]], [-.5, 0., .5])
        self.assertEqual(result["diagnostics"][0]["confidence"]["state"], "UNKNOWN")
        self.assertEqual(result["diagnostics"][0]["ic_drift"]["state"], "UNKNOWN")
        self.assertFalse(result["diagnostics"][0]["ic_drift"]["weight_zeroed"])
        self.assertEqual(result["diagnostics"][0]["ic_half_life"]["state"], "UNKNOWN")
        self.assertEqual(result["diagnostics"][0]["ic_half_life"]["method"], "AR1_ABS_PHI_HALF_LIFE")
        # Constant IC path has zero std => IR/NW stay UNKNOWN; hit rate is still descriptive.
        self.assertEqual(result["diagnostics"][0]["ic_ir_state"], "UNKNOWN")
        self.assertIsNone(result["diagnostics"][0]["ic_ir"])
        self.assertEqual(result["diagnostics"][0]["ic_hit_rate"], 1.0)
        self.assertFalse(result["trading_approved"])

    def test_ic_half_life_ar1_reference(self):
        from gig.service.signal_workspace import ic_half_life
        # Zero-mean AR(1) with phi=0.5 => half-life = 1 step.
        series = [1.0]
        for _ in range(31):
            series.append(0.5 * series[-1])
        # Mirror so the sample mean is approximately zero without changing AR structure.
        series = series + [-value for value in series]
        report = ic_half_life(series)
        self.assertEqual(report["state"], "AVAILABLE")
        self.assertAlmostEqual(report["phi"], 0.5, places=6)
        self.assertAlmostEqual(report["half_life_steps"], 1.0, places=6)
        short = ic_half_life([0.1, -0.2, 0.3])
        self.assertEqual(short["state"], "UNKNOWN")

    def test_ic_ir_and_newey_west_gate_zero_weights(self):
        from gig.research.ic import information_ratio, newey_west_tstat

        times = pd.date_range("2026-01-01T00:00:00Z", periods=24)
        rows, labels = [], []
        fixed_targets = {"A": 0.0, "B": 0.01, "C": 0.02}
        for index, stamp in enumerate(times):
            # Rotate prediction ranks vs fixed symbol targets so OOS IC varies.
            order = (("A", "B", "C"), ("A", "C", "B"), ("B", "A", "C"))[index % 3]
            for i, symbol in enumerate(order):
                rows.append({
                    "instrument_id": symbol, "timestamp": stamp.isoformat(),
                    "prediction": float(i), "model_id": "fixture-model",
                })
            for symbol, target in fixed_targets.items():
                labels.append({
                    "instrument_id": symbol, "timestamp": stamp.isoformat(),
                    "target": target,
                    "label_end": (stamp + pd.Timedelta(hours=1)).isoformat(),
                    "label_vintages": [{
                        "target": target,
                        "label_end": (stamp + pd.Timedelta(hours=1)).isoformat(),
                        "knowledge_at": (stamp + pd.Timedelta(hours=1)).isoformat(),
                    }],
                })
        dataset = {
            "dataset_id": "fixture-dataset-ir", "source": "authored-scoring-reference",
            "classification": "SYNTHETIC", "rows": labels,
        }
        runs = [{
            "run_id": "fixture-run-ir", "rows": rows, "model_ids": ["fixture-model"],
            "model": "reference", "prediction_kind": "AUTHORED_NUMERICAL_REFERENCE",
        }]
        request = {
            "now": times[-1].isoformat(), "run_ids": ["fixture-run-ir"],
            "lookback": 20, "min_ic_observations": 5,
        }
        result = score_runs(runs, dataset, request)
        diagnostic = result["diagnostics"][0]
        ics = [row["ic"] for row in diagnostic["dates"]]
        self.assertGreaterEqual(len(ics), 8)
        expected_ir = information_ratio(pd.Series(ics, dtype=float))
        _, expected_t, expected_p = newey_west_tstat(pd.Series(ics, dtype=float))
        self.assertEqual(diagnostic["ic_ir_state"], "AVAILABLE")
        self.assertAlmostEqual(diagnostic["ic_ir"], expected_ir, places=8)
        self.assertEqual(diagnostic["ic_nw_state"], "AVAILABLE")
        self.assertAlmostEqual(diagnostic["ic_tstat_nw"], expected_t, places=8)
        self.assertAlmostEqual(diagnostic["ic_pvalue_nw"], expected_p, places=8)
        self.assertGreater(diagnostic["raw_adaptive_weight"], 0.0)
        gated = score_runs(runs, dataset, {**request, "min_ic_ir": expected_ir + 1.0})
        self.assertEqual(gated["diagnostics"][0]["raw_adaptive_weight"], 0.0)
        self.assertTrue(gated["diagnostics"][0]["ic_ir_weight_zeroed"])
        self.assertEqual(gated["scoring_state"], "UNKNOWN")
        gated_t = score_runs(runs, dataset, {**request, "min_ic_tstat": expected_t + 10.0})
        self.assertEqual(gated_t["diagnostics"][0]["raw_adaptive_weight"], 0.0)
        self.assertTrue(gated_t["diagnostics"][0]["ic_tstat_weight_zeroed"])

    def test_later_revisions_and_current_outcome_do_not_change_earlier_signal(self):
        runs, dataset, request = scoring_fixture()
        expected = score_runs(runs, dataset, request)
        changed = deepcopy(dataset)
        cutoff = request["now"]
        for row in changed["rows"]:
            # Both equality and future availability are excluded by strict '<'.
            row["label_vintages"].append({"target": -999., "label_end": cutoff, "knowledge_at": cutoff})
            row["label_vintages"].append({"target": 999., "label_end": cutoff,
                "knowledge_at": (pd.Timestamp(cutoff)+pd.Timedelta(nanoseconds=1)).isoformat()})
            row["target"] = 1234.
        self.assertEqual(score_runs(runs, changed, request), expected)

    def test_negative_ic_never_flips_sign_and_insufficient_is_unknown(self):
        runs, dataset, request = scoring_fixture()
        for row in runs[0]["rows"]:
            row["prediction"] *= -1
        result = score_runs(runs, dataset, request)
        self.assertFalse(result["usable_for_portfolio"])
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["diagnostics"][0]["raw_adaptive_weight"], 0)
        request["min_ic_observations"] = 20
        self.assertEqual(score_runs(runs, dataset, request)["diagnostics"][0]["ic_state"], "UNKNOWN")


class SignalWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.request = seed_flow(self.base)
        self.now = self.request["as_of"]
        self.dataset = PersistedDatasetWorkspace(self.base).build(self.request).to_dict()["data"]
        self.research = PersistedResearchWorkspace(self.base)
        self.run = self.research.run({"dataset_id": self.dataset["dataset_id"], "model": "lightgbm",
            "min_train": 30, "test_size": 12, "embargo": 1, "seed": 17}).to_dict()["data"]
        self.signals = SignalWorkspace(self.base)
        self.payload = {"run_ids": [self.run["run_id"]], "now": self.now, "lookback": 20, "min_ic_observations": 5}

    def tearDown(self):
        self.temporary.cleanup()

    def signal(self):
        result = self.signals.run(self.payload).to_dict()
        EnvelopeSchema.model_validate(result)
        self.assertEqual(result["state"], "AVAILABLE")
        self.assertTrue(result["data"]["usable_for_portfolio"])
        return result

    def test_actual_lightgbm_signal_restart_and_deterministic_replay(self):
        result = self.signal()
        self.assertEqual(self.signals.run(self.payload).to_dict(), result)
        reopened = SignalWorkspace(self.base)
        self.assertEqual(reopened.replay({"signal_id": result["data"]["signal_id"]}).to_dict(), result)
        self.assertEqual(reopened.section("signals", self.now, 60).to_dict(), result)
        self.assertEqual(reopened.section("signals", self.now, None).to_dict()["state"], "UNKNOWN")
        self.assertEqual(reopened.section("signals", pd.Timestamp(self.now)+pd.Timedelta(seconds=61), 60).to_dict()["state"], "STALE")
        self.assertIsNone(reopened.section("signals", pd.Timestamp(self.now)-pd.Timedelta(nanoseconds=1), 60))

    def test_fitted_rank_ensemble_on_authored_opposing_trends(self):
        import math

        from gig.service.research_screen import ResearchScreenWorkspace
        from test_persisted_data import fixture_bars, seed_persisted_fixture

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bars = fixture_bars()
            for index, row in enumerate(bars):
                t = index // 2
                direction = 1 if index % 2 == 0 else -1
                price = 100 * math.exp(direction * (.003*t + .001*math.sin(t/5)))
                row.update(open=price, high=price, low=price, close=price)
            params = seed_persisted_fixture(root, rows=bars)
            dataset = PersistedDatasetWorkspace(root).build(params).to_dict()["data"]
            research = PersistedResearchWorkspace(root)
            runs = [research.run({"dataset_id": dataset["dataset_id"], "model": model, "min_train": 30,
                                  "test_size": 12, "embargo": 1, "seed": 17}).to_dict()["data"]["run_id"]
                    for model in ("ridge", "kalman")]
            request = {"run_ids": runs, "now": params["as_of"], "model_budget": {"min_active_models": 2, "max_model_weight_bps": 6000}}
            signal = SignalWorkspace(root).run(request).to_dict()["data"]
            self.assertEqual(signal["model_budget"]["effective_model_count"], 2)
            self.assertEqual([d["adaptive_weight"] for d in signal["diagnostics"]], [.5, .5])
            self.assertEqual([r["prediction"] for r in signal["rows"]], [.5, -.5])
            self.assertEqual([r["weighted_rank_dispersion"] for r in signal["rows"]], [0, 0])
            screen = ResearchScreenWorkspace(root).discover(request).to_dict()["data"]
            self.assertEqual(screen["signal_id"], signal["signal_id"])
            self.assertEqual(ResearchScreenWorkspace(root).replay({"screen_id": screen["screen_id"]}).to_dict()["data"], screen)
            self.assertFalse(screen["trading_approved"])
            self.assertFalse((root / "execution-engine" / "oms.sqlite").exists())

    def test_saved_cpu_estimators_respect_budget_before_screen_and_replay(self):
        from gig.research.model_pipeline import RESEARCH_ONLY
        from gig.service.research_screen import ResearchScreenWorkspace
        self.assertTrue({"gaussian_process", "random_forest", "extra_trees"} <= RESEARCH_ONLY)
        other = self.research.run({"dataset_id": self.dataset["dataset_id"], "model": "ridge",
            "min_train": 30, "test_size": 12, "embargo": 1, "seed": 17}).to_dict()["data"]
        request = {**self.payload, "run_ids": [*self.payload["run_ids"], other["run_id"]],
                   "model_budget": {"max_model_weight_bps": 5000, "min_active_models": 2}}
        result = self.signals.run(request).to_dict()
        saved = result["data"]
        self.assertFalse(saved["trading_approved"])
        self.assertEqual(len(saved["diagnostics"]), 2)
        self.assertEqual(SignalWorkspace(self.base).replay({"signal_id": saved["signal_id"]}).to_dict(), result)
        if saved["model_budget"]["state"] == "AVAILABLE":
            self.assertTrue(all(abs(r["adaptive_weight"] - .5) < 1e-12 for r in saved["diagnostics"]))
        else:
            self.assertEqual(saved["rows"], [])
        control = {"declared_trials": 8, "family_alpha_bps": 500}
        trials = {**request, "model_budget": {**request["model_budget"], "multiple_testing": control}}
        adjusted = self.signals.run(trials).to_dict()["data"]
        self.assertNotEqual(adjusted["signal_id"], saved["signal_id"])
        self.assertEqual(SignalWorkspace(self.base).replay({"signal_id": adjusted["signal_id"]}).to_dict()["data"], adjusted)
        self.assertFalse(adjusted["usable_for_portfolio"])
        self.assertEqual(ResearchScreenWorkspace(self.base).discover(trials).to_dict()["state"], "UNKNOWN")
        for key, invalid in (("declared_trials", 1), ("declared_trials", True), ("declared_trials", 10001),
                             ("family_alpha_bps", 1001), ("family_alpha_bps", 0), ("other", 1)):
            with self.subTest(key=key, invalid=invalid), self.assertRaises(ValueError):
                self.signals.run({**trials, "model_budget": {
                    **trials["model_budget"], "multiple_testing": {**control, key: invalid}}})
        infeasible = {**request, "model_budget": {"max_model_weight_bps": 4000, "min_active_models": 2}}
        blocked = ResearchScreenWorkspace(self.base).discover(infeasible).to_dict()
        self.assertEqual(blocked["state"], "UNKNOWN")
        self.assertEqual(blocked["provenance"]["evidence_state"], "MODEL_BUDGET_NO_ELIGIBLE_SCREEN")
        self.assertFalse((self.base / "execution-engine" / "oms.sqlite").exists())
        for value in (True, 5000.5, "5000", 0):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.signals.run({**request, "model_budget": {**request["model_budget"], "max_model_weight_bps": value}})

    def test_actual_signal_to_allocation_partial_fills_cash_and_restart(self):
        signal = self.signal()["data"]
        request = allocation_request("", self.now)
        del request["run_id"]
        request.update(signal_id=signal["signal_id"], max_turnover=.3, max_transaction_cost="100")
        allocations = ResearchAllocationWorkspace(self.base)
        allocation = allocations.build(request).to_dict()
        self.assertEqual(allocation["state"], "AVAILABLE")
        data = allocation["data"]
        self.assertEqual(data["source_kind"], "signal_id")
        self.assertIsNone(data["run_id"])
        self.assertGreater(data["metrics"]["turnover_nav"], 0)
        self.assertFalse((self.base/"execution-engine/oms.sqlite").exists())
        prepared_request = {"allocation_id": data["allocation_id"], "now": self.now}
        prepared = allocations.prepare(prepared_request).to_dict()
        self.assertEqual(ResearchAllocationWorkspace(self.base).prepare(prepared_request).to_dict(), prepared)
        execution = ExecutionWorkspace(self.base/"execution-engine")
        execution.run({"operation": "dispatch", "now": self.now})
        for client, row in zip(prepared["data"]["prepared_client_ids"], prepared["data"]["rows"], strict=True):
            execution.run({"operation": "fill", "client_id": client, "quantity": "1", "price": row["reference_price"], "fee": "0.1", "now": self.now})
        execution.run({"operation": "reconcile", "now": self.now})
        account_request = {"operation": "reconcile", "initial_cash": "100000", "now": self.now,
            "marks": {r["instrument_id"]: {"price": r["reference_price"], "as_of": self.now} for r in data["rows"]},
            "max_age_seconds": 60, "metadata": request["metadata"], "limits": request["limits"]}
        account = PortfolioWorkspace(self.base).run(account_request).to_dict()
        self.assertEqual(account["state"], "AVAILABLE")
        self.assertEqual(Decimal(account["data"]["metrics"]["nav"]), Decimal("99999.8"))
        self.assertEqual(PortfolioWorkspace(self.base).run(account_request).to_dict(), account)

    def test_admitted_late_label_correction_cannot_rewrite_prior_ensemble_score(self):
        from gig.data.validated import PointInTimeStore, admit_bars
        from test_persisted_data import fixture_bars
        # Build both experiments with the same final acquisition cutoff. The
        # correction arrives after every decision in the observation window.
        request = {**self.request, "as_of": (pd.Timestamp(self.now)+pd.Timedelta(days=3)).isoformat()}
        dataset_workspace = PersistedDatasetWorkspace(self.base)
        before_dataset = dataset_workspace.build(request).to_dict()["data"]
        config = {"model": "lightgbm", "min_train": 30, "test_size": 12, "embargo": 1, "seed": 17}
        before_run = self.research.run({**config, "dataset_id": before_dataset["dataset_id"]}).to_dict()["data"]
        payload = {"run_ids": [before_run["run_id"]], "now": request["as_of"]}
        before = self.signals.run(payload).to_dict()["data"]
        row = deepcopy(fixture_bars()[40])
        row["timestamp"] = pd.Timestamp(row["timestamp"]).floor("us").isoformat()
        row["available_at"] = (pd.Timestamp(self.now)+pd.Timedelta(days=1)).isoformat()
        for key in ("open", "high", "low", "close"):
            row[key] *= 1.5
        PointInTimeStore(self.base/"bars.sqlite").ingest(admit_bars([row], source=self.request["source"],
            classification="SYNTHETIC", corporate_action_policy="RAW", currency="USD"))
        after_dataset = dataset_workspace.build(request).to_dict()["data"]
        self.assertNotEqual(before_dataset["dataset_id"], after_dataset["dataset_id"])
        after_run = self.research.run({**config, "dataset_id": after_dataset["dataset_id"]}).to_dict()["data"]
        after = self.signals.run({**payload, "run_ids": [after_run["run_id"]]}).to_dict()["data"]
        self.assertEqual(before["rows"], after["rows"])
        for a, b in zip(before["diagnostics"], after["diagnostics"], strict=True):
            self.assertEqual(a["selected_label_evidence_hash"], b["selected_label_evidence_hash"])
            self.assertEqual(a["mean_oos_rank_ic"], b["mean_oos_rank_ic"])
            self.assertEqual(a["adaptive_weight"], b["adaptive_weight"])
        # Reopening the original evidence remains exact after the correction.
        self.assertEqual(SignalWorkspace(self.base).load(before["signal_id"])["rows"], before["rows"])

    def test_turnover_and_cost_limits_reject_before_offline_intent(self):
        signal = self.signal()["data"]
        request = allocation_request("", self.now)
        del request["run_id"]
        request["signal_id"] = signal["signal_id"]
        for cap in [{"max_turnover": 0}, {"max_transaction_cost": "0"}]:
            self.assertEqual(ResearchAllocationWorkspace(self.base).build({**request, **cap}).to_dict()["state"], "ERROR")
            self.assertFalse((self.base/"execution-engine").exists())
        with self.assertRaises(ValueError):
            ResearchAllocationWorkspace(self.base).build({**request, "run_id": self.run["run_id"]})

    def test_unknown_ic_not_eligible_for_allocation_and_bad_models_reject(self):
        request = {**self.payload, "min_ic_observations": 100, "lookback": 100}
        result = self.signals.run(request).to_dict()
        self.assertEqual(result["data"]["scoring_state"], "UNKNOWN")
        allocation = allocation_request("", self.now)
        del allocation["run_id"]
        allocation["signal_id"] = result["data"]["signal_id"]
        self.assertEqual(ResearchAllocationWorkspace(self.base).build(allocation).to_dict()["state"], "UNAVAILABLE")
        for extra in [{"run_ids": ["../x"]}, {"run_ids": [self.run["run_id"]]*2},
                      {"now": (pd.Timestamp(self.now)-pd.Timedelta(nanoseconds=1)).isoformat()},
                      {"lookback": True}]:
            with self.assertRaises(ValueError):
                self.signals.run({**self.payload, **extra})

    def test_tamper_defensive_copy_and_readonly_missing(self):
        result = self.signal()
        identity = result["data"]["signal_id"]
        loaded = self.signals.load(identity)
        loaded["rows"][0]["prediction"] = 999
        self.assertNotEqual(self.signals.load(identity)["rows"], loaded["rows"])
        with sqlite3.connect(self.base/"research-signals/signals.sqlite") as connection:
            connection.execute("UPDATE signals SET as_of='2025-01-01T00:00:00+00:00'")
        with self.assertRaises(ValueError):
            self.signals.load(identity)
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory)/"not-created"
            workspace = SignalWorkspace(missing)
            self.assertIsNone(workspace.section("signals", self.now, 60))
            self.assertEqual(workspace.run({"run_ids": ["0"*64], "now": self.now}).to_dict()["state"], "UNAVAILABLE")
            self.assertFalse(missing.exists())


    def test_actual_pair_hedge_proposal_preserves_common_scaling_and_prepares(self):
        from gig.service.pairs_workspace import PairsResearchWorkspace
        from test_persisted_data import seed_persisted_fixture
        from test_persisted_pairs import pair_bars
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            bars = pair_bars()
            for row in bars:
                row["timestamp"] = pd.Timestamp(row["timestamp"]).floor("us").isoformat()
                row["available_at"] = row["timestamp"]
            dataset_request = seed_persisted_fixture(base, periods=120, rows=bars)
            dataset_request.update(start=bars[0]["timestamp"], end=bars[-1]["timestamp"], as_of=bars[-1]["timestamp"])
            dataset = PersistedDatasetWorkspace(base).build(dataset_request).to_dict()["data"]
            run = PairsResearchWorkspace(base).run({"dataset_id": dataset["dataset_id"],
                "training_window": 60, "test_size": 15, "entry_z": 0.}).to_dict()["data"]
            self.assertTrue(run["usable_for_portfolio"])
            request = allocation_request("", dataset_request["as_of"])
            del request["run_id"]
            request["pair_run_id"] = run["run_id"]
            allocations = ResearchAllocationWorkspace(base)
            allocation = allocations.build(request).to_dict()
            self.assertEqual(allocation["state"], "AVAILABLE")
            data = allocation["data"]
            self.assertEqual(data["source_kind"], "pair_run_id")
            proposal = run["proposals"][0]["weights"]
            scale = min(1., request["gross_leverage"]/sum(abs(v) for v in proposal.values()),
                        request["max_name_weight"]/max(abs(v) for v in proposal.values()))
            for row in data["rows"]:
                reference = proposal[row["instrument_id"]]*scale*100000/float(row["reference_price"])
                self.assertLess(abs(float(row["target_quantity"])-reference), 1.)
                self.assertEqual(float(row["target_quantity"]) > 0, proposal[row["instrument_id"]] > 0)
            prepared = allocations.prepare({"allocation_id": data["allocation_id"], "now": dataset_request["as_of"]}).to_dict()
            self.assertEqual(prepared["state"], "AVAILABLE")
            with OfflineOMS(base/"execution-engine/oms.sqlite") as oms:
                self.assertEqual(oms.positions(), {})

    def test_nanosecond_execution_clock_is_preflighted_before_accounting(self):
        signal = self.signal()["data"]
        with OfflineOMS(self.base/"execution-engine/oms.sqlite"):
            pass
        request = allocation_request("", (pd.Timestamp(self.now)+pd.Timedelta(nanoseconds=1)).isoformat())
        del request["run_id"]
        request["signal_id"] = signal["signal_id"]
        with self.assertRaises(ValueError):
            ResearchAllocationWorkspace(self.base).build(request)
        self.assertFalse((self.base/"portfolio-ledger").exists())
