from copy import deepcopy

import pytest

from gig.service.signal_workspace import SignalWorkspace, score_runs
from test_signal_workspace import scoring_fixture


def example():
    runs, data, request = scoring_fixture(32)
    challenger = deepcopy(runs[0])
    challenger.update(model="second", run_id="second-run")
    for row in challenger["rows"]:
        row["prediction"] = {"A": 1., "B": 0., "C": 2.}[row["instrument_id"]]
    runs.append(challenger)
    request.update(run_ids=[r["run_id"] for r in runs],
                   model_budget={"min_active_models": 2, "max_model_weight_bps": 6000, "validation_dates": 8})
    return runs, data, request


def test_frozen_weights_beat_equal_tied_ranks_on_fixed_authored_window():
    runs, data, request = example()
    outcome = score_runs(runs, data, request)
    result = outcome["model_budget"]["heldout"]
    assert result["state"] == "PASS" and len(result["rows"]) == 8
    assert result["mean_ic"] == pytest.approx(1.)
    assert result["equal_mean_ic"] == pytest.approx(3**.5 / 2)
    assert result["nw_tstat"] is None
    assert [v["adaptive_weight"] for v in result["frozen_votes"]] == pytest.approx([.6, .4])
    assert outcome["usable_for_portfolio"] and not outcome["trading_approved"]
    for row in data["rows"]:
        v = row["label_vintages"][0]
        if row["timestamp"] < result["weight_cutoff"]:
            row["label_vintages"].append({**v, "target": -v["target"], "knowledge_at": result["weight_cutoff"]})
        else:
            row["label_vintages"].append({**v, "target": -v["target"], "knowledge_at": request["now"]})
    revised = score_runs(runs, data, request)
    assert revised["model_budget"]["heldout"] == result
    assert not revised["usable_for_portfolio"]


def test_negative_evidence_preserved_and_no_search_for_better_dates():
    runs, data, request = example()
    start = data["rows"][-30]["timestamp"]
    for row in data["rows"]:
        if row["timestamp"] >= start:
            row["label_vintages"][0]["target"] *= -1
    result = score_runs(runs, data, request)
    held = result["model_budget"]["heldout"]
    assert held["state"] == "ABSTAIN" and held["mean_difference"] < 0 and held["mean_ic"] < 0
    assert result["rows"] == [] and not result["usable_for_portfolio"]
    data["rows"][-7]["label_vintages"][0]["knowledge_at"] = request["now"]
    missing = score_runs(runs, data, request)["model_budget"]["heldout"]
    assert missing["reason"] == "MISSING_MATURE_TARGET" and missing["mean_difference"] is None
    assert missing["unavailable_at"] == data["rows"][-7]["timestamp"]


def test_partial_or_duplicated_predictions_do_not_improve_coverage():
    runs, data, request = example()
    row = runs[1]["rows"].pop(-7)
    result = score_runs(runs, data, request)
    assert result["model_budget"]["heldout"]["reason"] == "INSUFFICIENT_MATCHED_BREADTH"
    runs[1]["rows"].extend([row, row])
    with pytest.raises(ValueError, match="duplicate"):
        score_runs(runs, data, request)


@pytest.mark.parametrize("invalid", [True, 1.5, 7, 33, "10"])
def test_unbounded_or_coerced_validation_window_rejected(tmp_path, invalid):
    _, _, request = example()
    request["run_ids"] = ["1"*64, "2"*64]
    request["model_budget"]["validation_dates"] = invalid
    with pytest.raises(ValueError, match="validation_dates"):
        SignalWorkspace(tmp_path).run(request)


def test_round_trips_charge_both_legs_resolve_ties_and_preserve_abstentions():
    runs, data, request = example()
    request["model_budget"]["one_way_cost_bps"] = [0, 5, 100]
    result = score_runs(runs, data, request)
    held = result["model_budget"]["heldout"]
    net = held["round_trips"]
    assert net["state"] == held["state"] == "ABSTAIN"
    assert held["mean_ic"] == pytest.approx(1)
    assert not result["usable_for_portfolio"] and not result["rows"]
    case = net["positions"][0]
    assert case["equal"]["short"] == ["A", "B"]
    assert case["frozen"]["long"] == ["C"] and case["frozen"]["short"] == ["A"]
    assert net["scenarios"][1]["frozen_net"] == pytest.approx(.01 - .0005 * 2.01)
    assert net["scenarios"][1]["equal_net"] == pytest.approx(.0075 - .0005 * 2.0125)
    assert net["scenarios"][-1]["frozen_net"] < 0
    request["model_budget"]["one_way_cost_bps"] = [0, 5]
    passed = score_runs(runs, data, request)
    assert passed["model_budget"]["heldout"]["state"] == "PASS"
    assert not passed["trading_approved"]


def test_cost_gate_refuses_overlapping_or_unmatched_endpoints():
    import pandas as pd

    runs, data, request = example()
    request["model_budget"]["one_way_cost_bps"] = [5]
    target = data["rows"][-10]["label_vintages"][0]
    end = (pd.Timestamp(target["label_end"]) + pd.Timedelta(days=1)).isoformat()
    target.update(label_end=end, knowledge_at=end)
    result = score_runs(runs, data, request)
    held = result["model_budget"]["heldout"]
    assert held["reason"] == "UNMATCHED_OR_OVERLAPPING_TARGET_WINDOWS"
    assert not held["round_trips"]["scenarios"] and not result["usable_for_portfolio"]


@pytest.mark.parametrize("bad", [[0], [], [True], [2, 2], [10, 5], [1001], [1.2]])
def test_cost_gate_rejects_coerced_or_unstressed_costs(tmp_path, bad):
    _, _, request = example()
    request["run_ids"] = ["1"*64, "2"*64]
    request["model_budget"]["one_way_cost_bps"] = bad
    with pytest.raises(ValueError):
        SignalWorkspace(tmp_path).run(request)


def test_single_lucky_date_cannot_clear_window_stress():
    runs, data, request = example()
    request["model_budget"].update(one_way_cost_bps=[0, 5])
    # Of eight held-out cross sections, only one covers the five bps cost.
    # The full average still beats both flat and equal votes.
    for row in data["rows"][-30:-9]:
        row["label_vintages"][0]["target"] /= 20
    original = score_runs(runs, data, request)["model_budget"]["heldout"]
    assert original["state"] == "PASS"
    request["model_budget"]["omit_dates"] = 2
    result = score_runs(runs, data, request)
    held = result["model_budget"]["heldout"]
    assert held["reason"] == "SENSITIVE_TO_HELDOUT_WINDOW"
    assert held["frozen_votes"] == original["frozen_votes"]
    assert held["round_trips"] == original["round_trips"]
    assert not result["usable_for_portfolio"] and not result["rows"]
    report = held["stability"]
    assert report["failed_windows"] == 1 and len(report["windows"]) == 7
    last = report["windows"][-1]
    assert last["omit_through"] == held["rows"][-1]["timestamp"]
    assert last["weakest_cost"]["frozen_net"] == pytest.approx(.0005 - .0005 * 2.0005)
    assert last["mean_ic"] == pytest.approx(1) and not last["passes"]
    assert report["windows"][0]["passes"]


def test_all_contiguous_removals_are_matched_and_keep_missing_evidence_unknown():
    runs, data, request = example()
    request["model_budget"].update(one_way_cost_bps=[0, 5], omit_dates=1)
    result = score_runs(runs, data, request)
    held = result["model_budget"]["heldout"]
    assert held["state"] == "PASS" and held["stability"]["failed_windows"] == 0
    assert [r["omit_from"] for r in held["stability"]["windows"]] == [r["timestamp"] for r in held["rows"]]
    data["rows"][-7]["label_vintages"][0]["knowledge_at"] = request["now"]
    missing = score_runs(runs, data, request)["model_budget"]["heldout"]
    assert missing["stability"] == {"state": "UNKNOWN", "omit_dates": 1, "windows": []}


@pytest.mark.parametrize("bad", [0, 3, 2.0, True, "1"])
def test_omit_policy_bounded_before_loading_models(tmp_path, bad):
    _, _, request = example()
    request["run_ids"] = ["1"*64, "2"*64]
    request["model_budget"].update(omit_dates=bad, one_way_cost_bps=[5])
    with pytest.raises(ValueError, match="omit_dates"):
        SignalWorkspace(tmp_path).run(request)
    request["model_budget"].pop("one_way_cost_bps")
    request["model_budget"]["omit_dates"] = 1
    with pytest.raises(ValueError, match="omit_dates"):
        SignalWorkspace(tmp_path).run(request)
