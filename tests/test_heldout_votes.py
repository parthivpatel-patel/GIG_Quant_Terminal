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
