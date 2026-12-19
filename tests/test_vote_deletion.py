"""A single influential estimator cannot silently determine both screen extremes."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gig.research.vote_deletion import deletion_review
from gig.service.signal_workspace import SignalWorkspace, score_runs
from test_signal_workspace import scoring_fixture


def test_deletion_has_exact_shifts_and_never_breaks_ties_by_identifier():
    models = [dict(run_id=s, model=s, adaptive_weight=w) for s, w in zip("ab", [.75, .25], strict=True)]
    ranks = [{"A": Fraction(-1,2), "B": Fraction(1,2)}, {"A": Fraction(1,2), "B": Fraction(-1,2)}]
    result = deletion_review(models, ranks, {"A": -.25, "B": .25})
    assert result["state"] == "ABSTAIN" and not result["trading_approved"]
    assert [row["shift_fraction"] for row in result["cases"]] == ["3/4", "1/4"]
    models[0]["adaptive_weight"] = .25
    assert deletion_review(models, ranks, {"A": -.000001, "B": .000001})["state"] == "UNKNOWN"
    with pytest.raises(ValueError):
        deletion_review(models, ranks, {"A": 1, "B": -1, "C": 0})


def test_omitted_vote_stops_score_and_future_label_cannot_rescue_it():
    runs, data, request = scoring_fixture()
    other = deepcopy(runs[0])
    other.update(model="challenger", run_id="second")
    request.update(model_budget=dict(min_active_models=2, max_model_weight_bps=6000,
                                     require_stable_leaders=True))
    good = score_runs([runs[0], other], data, request)
    assert good["model_budget"]["deletion_review"]["state"] == "PASS" and good["usable_for_portfolio"]
    for row in other["rows"][-3:]:
        row["prediction"] = [0., 1., 1.][int(row["prediction"])]
    denied = score_runs([runs[0], other], data, request)
    assert denied["model_budget"]["deletion_review"]["state"] == "ABSTAIN"
    assert not denied["rows"] and not denied["usable_for_portfolio"]
    assert all(d["adaptive_weight"] == 0 for d in denied["diagnostics"])
    for label in data["rows"]:
        label["label_vintages"].append(dict(label["label_vintages"][0],
                                             knowledge_at="2030-01-01T00:00Z",target=-1))
    assert score_runs([runs[0], other], data, request) == denied
    del request["model_budget"]["require_stable_leaders"]
    original = score_runs([runs[0], other], data, request)
    assert "deletion_review" not in original["model_budget"] and original["rows"]


def test_strict_policy_flag(tmp_path):
    for flag in (1, "true", None, []):
        with pytest.raises(ValueError, match="require_stable_leaders"):
            SignalWorkspace(tmp_path).run({"run_ids": ["a"*64, "b"*64], "now": "2026-12-01T00:00:00Z",
                 "model_budget": {"require_stable_leaders": flag, "min_active_models": 2, "max_model_weight_bps": 6000}})
