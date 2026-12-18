"""Deterministic counterfactuals under explicitly modeled two-sided costs."""
from copy import deepcopy
from unittest.mock import patch

import pandas as pd
import pytest

from gig.research.matched_costs import compare_paths
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.research_strategy import ResearchStrategyWorkspace, _hash
from gig.service.serialization import dumps, loads
from test_persisted_flow_http import seed_flow


def _book(label, gross, turnover):
    return {"decision_as_of": "decision", "as_of": "score", "dataset_id": "original",
            "outcome_dataset_id": "later", "input_classification": "SYNTHETIC",
            "return_basis": "fixed", "mark_method": "FROZEN_RAW_ENTRY_V2",
            "tick_id": label, "schedule_id": label, "outcome_id": label, "size_id": label,
            "barriers": {"horizon_bars": 5},
            "cost_sensitivity": {"scenarios": [{"one_way_bps": v} for v in (0, 50, 100, 150)],
                                 "gross_change": gross, "turnover": turnover, "state": "AVAILABLE",
                                 "total_entry": "100", "covered_entry": "100"}}


def test_normalized_cost_crossing_ties_and_flat():
    a, b = _book("a", "2.02", "202"), _book("b", "1.98", "198")
    result = compare_paths(a, b)
    assert result["break_even_difference_bps"] == 100
    assert [row["best_after_cost"] for row in result["scenarios"]] == ["LEFT", "LEFT", "FLAT", "FLAT"]
    assert result["scenarios"][2]["left_minus_right"] == 0
    b["cost_sensitivity"].update(total_entry="200", covered_entry="200", turnover="404", gross_change="4.04")
    tied = compare_paths(a, b)
    assert tied["scenarios"][0]["best_after_cost"] == "TIE"
    assert tied["break_even_difference_bps"] is None


def test_missing_outcomes_have_no_winner_and_mismatches_reject():
    a, b = _book("a", "5", "205"), _book("b", "4", "196")
    for key in ("dataset_id", "outcome_dataset_id", "decision_as_of", "as_of", "mark_method", "input_classification"):
        with pytest.raises(ValueError):
            compare_paths(a, {**b, key: "different"})
    with pytest.raises(ValueError):
        compare_paths(a, a)
    incomplete = deepcopy(b)
    incomplete["cost_sensitivity"].update(state="PARTIAL", covered_entry="90")
    result = compare_paths(a, incomplete)
    assert result["state"] == "UNAVAILABLE" and result["scenarios"] == []
    incomplete["cost_sensitivity"]["scenarios"].pop()
    with pytest.raises(ValueError):
        compare_paths(a, incomplete)


@pytest.mark.parametrize("params", [{}, {"carry": {"annual_long_funding_bps": 500, "annual_short_borrow_bps": 1500}}])
def test_rebuild_from_two_committed_schedules_without_reissuing_or_rewriting(tmp_path, params):
    data = seed_flow(tmp_path)
    runner = ResearchStrategyWorkspace(tmp_path)
    datasets = PersistedDatasetWorkspace(tmp_path)
    end = data["as_of"]
    decision = (pd.Timestamp(end) - pd.Timedelta(days=10)).isoformat()
    early = datasets.build({**data, "as_of": decision, "end": decision}).to_dict()["data"]
    later = datasets.build(data).to_dict()["data"]
    signals = []
    for i, name in enumerate(("momentum", "mean_reversion")):
        signals.append(runner.screens.signals.run_from_dataset({"mode": name, "dataset_id": early["dataset_id"],
            "now": (pd.Timestamp(decision) + pd.Timedelta(seconds=i)).isoformat()}).to_dict()["data"]["signal_id"])
    watch = {"portfolio_notional": "100000", "max_name_notional": "8000", "buy_threshold": 0.,
             "sell_threshold": -.000001, "lot_size": 1}
    outcomes = []
    for threshold in ("0.10", "0.000001"):
        plan = runner.schedule({"action": "watch", "now": decision, "request": {**watch, "signal_ids": signals},
                                "cadence_seconds": 60, "exit_eval": True, "horizon_bars": 3,
                                "stop_loss_pct": threshold, "take_profit_pct": threshold}).to_dict()["data"]
        tick = runner.tick_schedule({"schedule_id": plan["schedule_id"], "now": decision}).to_dict()["data"]
        outcome = runner.schedule_outcome({"schedule_id": plan["schedule_id"], "tick_id": tick["tick_id"],
                  "now": end, "outcome_dataset_id": later["dataset_id"], "one_way_cost_bps": [0, 25], **params}).to_dict()["data"]
        outcomes.append(outcome["outcome_id"])
    report = runner.compare_outcomes({"left_outcome_id": outcomes[0], "right_outcome_id": outcomes[1]}).to_dict()
    assert report["data"]["comparison"]["state"] == "AVAILABLE" and not report["data"]["trading_approved"]
    if params:
        summary = report["data"]["comparison"]
        assert summary["carry_assumptions"] == params["carry"]
        assert summary["funding_and_borrow_modeled"]
        left, right = [runner.replay_schedule_outcome({"outcome_id": item}).to_dict()["data"] for item in outcomes]
        assert summary["scenarios"][1]["left_net"] == float(left["cost_sensitivity"]["scenarios"][1]["net_return_on_covered_entry"])
        right["cost_sensitivity"]["carry"]["assumptions"]["annual_long_funding_bps"] += 1
        with pytest.raises(ValueError, match="matching funding"):
            compare_paths(left, right)
        del right["cost_sensitivity"]["carry"]
        with pytest.raises(ValueError, match="matching funding"):
            compare_paths(left, right)
    comparison_input = dict(left_outcome_id=outcomes[0], right_outcome_id=outcomes[1], delayed_economics=True, timing_review=True)
    with pytest.raises(ValueError, match="delay review"):
        runner.compare_outcomes(comparison_input)
    stress = runner.compare_outcomes({**comparison_input, "delay_review": True,
        "exit_capacity": {"bars": 3, "participation_bps": 1000, "volume_retained_bps": 10000}}).to_dict()
    assert "delayed_economics" not in report["data"]["comparison"]
    saved = stress["data"]["comparison"]["delayed_economics"]
    assert saved["state"] == "AVAILABLE" and saved["carry_modeled"] == bool(params)
    assert len(saved["timing_review"]["scenarios"]) == 8
    replay = {"comparison_id": report["data"]["comparison_id"]}
    reopened = ResearchStrategyWorkspace(tmp_path)
    with (patch("gig.service.research_strategy.write_immutable", side_effect=AssertionError("unexpected write")),
          patch.object(reopened, "tick_schedule", side_effect=AssertionError("repeat dispatch"))):
        assert reopened.replay_comparison(replay).to_dict() == report
        assert reopened.replay_comparison({"comparison_id": stress["data"]["comparison_id"]}).to_dict() == stress
    path = runner._path("schedule-outcomes/" + outcomes[0] + ".json")
    forged = loads(path.read_bytes())
    del forged["outcome_id"]
    forged["metrics"]["observed_paths"] = 999
    identity = _hash(forged)
    path.with_name(identity + ".json").write_text(dumps({**forged, "outcome_id": identity}))
    with pytest.raises(ValueError, match="rebuilt decision evidence"):
        reopened.replay_schedule_outcome({"outcome_id": identity})
    feedback = runner._path("feedback/" + forged["feedback_id"] + ".json")
    feedback.rename(feedback.with_suffix(".missing"))
    assert reopened.replay_comparison(replay).to_dict()["state"] == "UNAVAILABLE"
    assert not feedback.exists()
