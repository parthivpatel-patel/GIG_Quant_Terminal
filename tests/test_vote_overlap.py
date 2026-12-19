"""Prior rank overlap, independent numerical reference, unavailable and infeasible cases."""

import math
from copy import deepcopy

import pytest
from scipy.stats import spearmanr

from gig.research.vote_overlap import _measure, overlap_policy, select_votes
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.persisted_research import PersistedResearchWorkspace
from gig.service.research_screen import ResearchScreenWorkspace
from gig.service.signal_workspace import SignalWorkspace, score_runs
from test_persisted_data import fixture_times, seed_persisted_fixture
from test_signal_workspace import scoring_fixture

POLICY = {"min_dates": 5, "max_mean_absolute_rank_bps": 6000}
BUDGET = {"min_active_models": 2, "max_model_weight_bps": 6000, "overlap": POLICY}


def _hist(numbers):
    return {str(day): dict(zip("ABCDE", numbers, strict=True)) for day in range(6)}


def test_independent_spearman_with_ties_and_opposite_ranks():
    x, y = [2, 3, 3, 4, 5], [6, 2, 8, 3, 7]
    measured = _measure(_hist(x), _hist(y), POLICY)
    assert measured["mean_absolute_rank_correlation"] == pytest.approx(
        abs(spearmanr(x, y).statistic)
    )
    assert _measure(_hist(x), _hist([-i for i in x]), POLICY)["state"] == "REJECT"
    assert _measure(_hist(x), _hist([1] * 5), POLICY)["state"] == "UNKNOWN"


def test_clones_cannot_dominate_and_current_rank_does_not_leak():
    runs, data, request = scoring_fixture()
    a = runs[0]
    a.update(model="a", run_id="a")
    b, c = deepcopy(a), deepcopy(a)
    b.update(model="b", run_id="b")
    c.update(model="c", run_id="c")
    for row in c["rows"]:
        row["prediction"] = [0.0, 2.0, 1.0][int(row["prediction"])]
    request.update(run_ids=["a", "b", "c"], model_budget=BUDGET)
    scored = score_runs([a, b, c], data, request)
    panel = scored["model_budget"]["overlap"]
    assert panel["selected_models"] == ["a", "c"]
    assert [p["mean_absolute_rank_correlation"] for p in panel["pairs"]] == [1.0, 0.5, 0.5]
    assert [d["adaptive_weight"] for d in scored["diagnostics"]] == pytest.approx([0.6, 0.0, 0.4])
    assert scored["rows"] and not scored["trading_approved"]
    for row in a["rows"][-3:]:
        row["prediction"] *= -1
    assert score_runs([c, b, a], data, request)["model_budget"]["overlap"] == panel
    for row in data["rows"]:
        row["label_vintages"][0]["knowledge_at"] = request["now"]
    withheld = score_runs([a, b, c], data, request)
    assert not withheld["rows"] and withheld["model_budget"]["overlap"]["state"] == "ABSTAIN"


def test_infeasible_cap_and_insufficient_shared_names_abstain():
    diagnostics = [{"model": k, "raw_adaptive_weight": 0.25} for k in "ab"]
    x = _hist([1, 2, 3, 4, 5])
    y = {day: {"A": 2, "B": 1} for day in x}
    withheld = select_votes(deepcopy(diagnostics), [x, y], BUDGET)
    assert withheld["pairs"][0]["state"] == "UNKNOWN" and not withheld["selected_models"]
    rejected = select_votes(
        diagnostics, [x, _hist([2, 5, 1, 3, 4])], {**BUDGET, "max_model_weight_bps": 4000}
    )
    assert rejected["pairs"][0]["state"] == "PASS" and not rejected["selected_models"]
    assert all(d["raw_adaptive_weight"] == 0 for d in diagnostics)


@pytest.mark.parametrize(
    "change",
    [
        {"min_dates": True},
        {"min_dates": 4},
        {"max_mean_absolute_rank_bps": 0.8},
        {"max_mean_absolute_rank_bps": 10000},
        {"unknown": 1},
    ],
)
def test_reject_invalid_policy(change):
    with pytest.raises(ValueError):
        overlap_policy({**POLICY, **change})


def test_three_fitted_cpu_models_replay_over_five_authored_names(tmp_path):
    root = tmp_path
    symbols = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    members = [
        dict(instrument_id="US:" + s, symbol=s, calendar="XNYS", currency="USD") for s in symbols
    ]
    rows = []
    for j, stamp in enumerate(fixture_times()):
        for i, m in enumerate(members):
            v = 100 * math.exp(
                0.0007 * j * (2 - i)
                + 0.013 * math.sin(i + j / (4 + i))
                + 0.002 * math.sin(i + j * 2)
            )
            rows.append(
                dict(
                    instrument_id=m["instrument_id"],
                    timestamp=stamp.isoformat(),
                    available_at=stamp.isoformat(),
                    open=v,
                    high=v,
                    low=v,
                    close=v,
                    volume=1000 + 5 * j,
                )
            )
    params = seed_persisted_fixture(root, rows=rows, members=members)
    panel = PersistedDatasetWorkspace(root).build(params).to_dict()["data"]
    runs = [
        PersistedResearchWorkspace(root)
        .run(
            {
                "dataset_id": panel["dataset_id"],
                "model": name,
                "min_train": 30,
                "test_size": 12,
                "embargo": 1,
                "seed": 17,
            }
        )
        .to_dict()["data"]["run_id"]
        for name in ("ridge", "kalman", "lightgbm")
    ]
    request = {
        "run_ids": runs,
        "now": params["as_of"],
        "lookback": 40,
        "model_budget": {
            "min_active_models": 2,
            "max_model_weight_bps": 6000,
            "overlap": {"min_dates": 10, "max_mean_absolute_rank_bps": 6500},
        },
    }
    saved = SignalWorkspace(root).run(request).to_dict()["data"]
    gate = saved["model_budget"]["overlap"]
    assert gate["state"] == "AVAILABLE" and saved["usable_for_portfolio"]
    assert len(gate["selected_models"]) == 2
    assert all(r["common_dates"] == 34 for r in gate["pairs"])
    retained = set(gate["selected_models"])
    for pair in gate["pairs"]:
        if {pair["left"], pair["right"]} <= retained:
            assert pair["state"] == "PASS" and pair["mean_absolute_rank_correlation"] <= 0.65
    screen = ResearchScreenWorkspace(root).discover(request).to_dict()["data"]
    assert screen["signal_id"] == saved["signal_id"] and not screen["trading_approved"]
    assert (
        SignalWorkspace(root).replay({"signal_id": saved["signal_id"]}).to_dict()["data"] == saved
    )
    removal = SignalWorkspace(root).run({**request, "model_budget": {
        **request["model_budget"], "require_stable_leaders": True}}).to_dict()["data"]
    omitted = removal["model_budget"]["deletion_review"]
    assert {case["model"] for case in omitted["cases"]} == retained
    assert SignalWorkspace(root).replay({"signal_id": removal["signal_id"]}).to_dict()["data"] == removal
    assert removal["usable_for_portfolio"] == (omitted["state"] == "PASS")
    challenged = SignalWorkspace(root).run({**request, "model_budget": {
        "min_active_models": 2, "max_model_weight_bps": 6000, "validation_dates": 8}}).to_dict()["data"]
    held = challenged["model_budget"]["heldout"]
    assert len(held["rows"]) == 8
    assert all(row["names"] == 5 for row in held["rows"])
    assert held["mean_difference"] == pytest.approx(held["mean_ic"] - held["equal_mean_ic"])
    assert not challenged["trading_approved"]
    assert SignalWorkspace(root).replay({"signal_id": challenged["signal_id"]}).to_dict()["data"] == challenged
    costed = SignalWorkspace(root).run({**request, "model_budget": {
        "min_active_models": 2, "max_model_weight_bps": 6000, "validation_dates": 8,
        "one_way_cost_bps": [0, 5, 25, 100]}}).to_dict()["data"]
    cases = costed["model_budget"]["heldout"]["round_trips"]
    assert len(cases["positions"]) == 8
    assert not costed["trading_approved"]
    assert cases["scenarios"][0]["frozen_net"] > cases["scenarios"][-1]["frozen_net"]
    if cases["state"] == "ABSTAIN":
        assert costed["rows"] == [] and not costed["usable_for_portfolio"]
    assert SignalWorkspace(root).replay({"signal_id": costed["signal_id"]}).to_dict()["data"] == costed
    stable = SignalWorkspace(root).run({**request, "model_budget": {
        **costed["request"]["model_budget"], "omit_dates": 2}}).to_dict()["data"]
    stress = stable["model_budget"]["heldout"]["stability"]
    assert len(stress["windows"]) == 7 and stress["retained_dates"] == 6
    assert all(row["mean_ic_gain"] > 0 for row in stress["windows"])
    assert stress["failed_windows"] == 7 and not stable["usable_for_portfolio"]
    assert SignalWorkspace(root).replay({"signal_id": stable["signal_id"]}).to_dict()["data"] == stable
    limited = SignalWorkspace(root).run({**request, "model_budget": {
        **stable["request"]["model_budget"], "entry_capacity": {
            "gross_usd": 10000, "prior_bars": 10, "participation_bps": 100}}}).to_dict()["data"]
    gate = limited["model_budget"]["heldout"]["entry_capacity"]
    assert gate["state"] == "ABSTAIN" and gate["max_matched_gross_usd"] == 2355
    assert not limited["trading_approved"] and not limited["rows"]
    assert SignalWorkspace(root).replay({"signal_id": limited["signal_id"]}).to_dict()["data"] == limited
    paired = SignalWorkspace(root).run({**request, "model_budget": {
        **stable["request"]["model_budget"], "paired_blocks_bps": 9000}}).to_dict()["data"]
    review = paired["model_budget"]["heldout"]["paired_blocks"]
    assert review["pairs"] == 64 and review["failed_pairs"] > 0
    assert paired["rows"] == [] and not paired["trading_approved"]
    assert SignalWorkspace(root).replay({"signal_id": paired["signal_id"]}).to_dict()["data"] == paired
    for ceiling in (True, 0.5, 10000):
        bad = {"min_dates": 10, "max_mean_absolute_rank_bps": ceiling}
        with pytest.raises(ValueError):
            SignalWorkspace(root).run(
                {**request, "model_budget": {**request["model_budget"], "overlap": bad}}
            )
    assert not (root / "execution-engine" / "oms.sqlite").exists()
