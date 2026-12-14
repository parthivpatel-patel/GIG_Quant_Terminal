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


def capacity_example():
    runs, data, request = example()
    data["request"] = {"currency": "USD"}
    data["panel_rows"] = [
        {"instrument_id": r["instrument_id"], "timestamp": r["timestamp"], "event_timestamp": r["timestamp"],
         "available_at": r["timestamp"], "volume": "100", "raw_close": 10,
         "source_sha256": "a"*64, "universe_sha256": "b"*64} for r in data["rows"]]
    request["model_budget"].update(one_way_cost_bps=[5], entry_capacity={
        "gross_usd": 20, "prior_bars": 5, "participation_bps": 100})
    return runs, data, request


def test_capacity_uses_only_earlier_known_raw_turnover_and_both_books():
    runs, data, request = capacity_example()
    result = score_runs(runs, data, request)
    held = result["model_budget"]["heldout"]
    cap = held["entry_capacity"]
    assert cap["state"] == "PASS" and result["usable_for_portfolio"]
    assert len(cap["windows"]) == 8
    assert all(row["last_bar"] < row["timestamp"] for row in cap["windows"])
    # Each side gets half the gross. The equal-vote short splits across A and B.
    # Reducing B to 40 shares at $10 binds the equal book at $4 x 4 = $16.
    for r in data["panel_rows"]:
        if r["instrument_id"] == "B":
            r["volume"] = "40"
    outcome = score_runs(runs, data, request)
    cap = outcome["model_budget"]["heldout"]["entry_capacity"]
    assert cap["max_matched_gross_usd"] == 16 and cap["binding_book"] == "equal"
    assert cap["windows"][0]["frozen"]["max_gross_usd"] == 20
    assert not outcome["usable_for_portfolio"] and not outcome["rows"]
    first = cap["windows"][0]
    for row in data["panel_rows"]:
        if row["timestamp"] >= first["timestamp"]:
            row["raw_close"] = 50000
    again = score_runs(runs, data, request)["model_budget"]["heldout"]["entry_capacity"]
    assert again["windows"][0] == first
    assert again["windows"][-1]["equal"]["max_gross_usd"] == 80000


@pytest.mark.parametrize("change", [{"volume": None}, {"volume": True}, {"raw_close": -1},
                                     {"source_sha256": None}, {"available_at": "2028-01-01T00:00:00Z"}])
def test_incomplete_prior_capacity_withholds_whole_decision(change):
    runs, data, request = capacity_example()
    data["panel_rows"][-33].update(change)
    result = score_runs(runs, data, request)
    cap = result["model_budget"]["heldout"]["entry_capacity"]
    assert cap["state"] == "UNKNOWN" and cap["max_matched_gross_usd"] is None
    assert cap["reason"] == "INCOMPLETE_PRIOR_TURNOVER" and not result["rows"]


def test_zero_volume_is_distinct_from_missing_and_foreign_currency():
    runs, data, request = capacity_example()
    for r in data["panel_rows"]:
        r["volume"] = 0
    cap = score_runs(runs, data, request)["model_budget"]["heldout"]["entry_capacity"]
    assert cap["max_matched_gross_usd"] == 0 and cap["state"] == "ABSTAIN"
    data["request"]["currency"] = "GBP"
    cap = score_runs(runs, data, request)["model_budget"]["heldout"]["entry_capacity"]
    assert cap["max_matched_gross_usd"] is None and cap["reason"] == "USD_INPUT_REQUIRED"


@pytest.mark.parametrize("change", [{"gross_usd": 0}, {"prior_bars": 61}, {"prior_bars": 2.1},
                                     {"participation_bps": True}, {"participation_bps": 1001}, {"fill": True}])
def test_capacity_policy_rejects_invalid_terms_before_loading_models(tmp_path, change):
    _, _, request = capacity_example()
    request["run_ids"] = ["1"*64, "2"*64]
    request["model_budget"]["entry_capacity"].update(change)
    with pytest.raises(ValueError):
        SignalWorkspace(tmp_path).run(request)


def test_both_comparators_pay_actual_elapsed_entry_carry_and_recompute_omissions():
    runs, data, request = example()
    request["model_budget"].update(one_way_cost_bps=[0, 5], omit_dates=2)
    baseline = score_runs(runs, data, request)["model_budget"]["heldout"]
    policy = {"annual_long_funding_bps": 500, "annual_short_borrow_bps": 1500}
    request["model_budget"]["carry"] = policy
    held = score_runs(runs, data, request)["model_budget"]["heldout"]
    net = held["round_trips"]
    assert held["frozen_votes"] == baseline["frozen_votes"]
    assert net["carry"]["mean_charge_per_gross"] == pytest.approx(.1 / (365 * 24))
    assert len(net["carry"]["charge_by_window"]) == 8
    assert net["carry"]["observed_borrow_available"] is None
    for row, base in zip(net["scenarios"], baseline["round_trips"]["scenarios"], strict=True):
        for name in ("frozen_net", "equal_net"):
            assert row[name] == pytest.approx(base[name] - .1 / (365 * 24))
        assert row["difference"] == base["difference"]
    # Equal votes turn over slightly more, so the smallest excess over the
    # stronger comparator occurs at zero fees on every identical return path.
    for window in held["stability"]["windows"]:
        assert window["weakest_cost"] == net["scenarios"][0]
        assert window["weakest_cost"]["frozen_net"] == pytest.approx(.01 - .1 / (365 * 24))


def test_positive_rank_gain_cannot_override_negative_net_after_carry():
    import pandas as pd

    runs, data, request = example()
    request["model_budget"].update(one_way_cost_bps=[5], omit_dates=2)
    for row in data["rows"]:
        end = (pd.Timestamp(row["timestamp"]) + pd.Timedelta(hours=23)).isoformat()
        row["label_vintages"][0].update(label_end=end, knowledge_at=end)
    assert score_runs(runs, data, request)["model_budget"]["heldout"]["state"] == "PASS"
    request["model_budget"]["carry"] = {"annual_long_funding_bps": 2000, "annual_short_borrow_bps": 80000}
    result = score_runs(runs, data, request)
    held = result["model_budget"]["heldout"]
    assert held["mean_difference"] > 0
    assert held["state"] == "ABSTAIN" and held["stability"]["failed_windows"] == 7
    assert not result["usable_for_portfolio"] and not result["rows"]


@pytest.mark.parametrize("change", [{"annual_short_borrow_bps": True}, {"annual_long_funding_bps": -1},
                                    {"annual_short_borrow_bps": 100001}, {"locate": True}])
def test_carry_rejects_unbound_or_coerced_terms(tmp_path, change):
    _, _, request = example()
    request["run_ids"] = ["1"*64, "2"*64]
    request["model_budget"].update(one_way_cost_bps=[5], carry={
        "annual_long_funding_bps": 500, "annual_short_borrow_bps": 1500, **change})
    with pytest.raises(ValueError):
        SignalWorkspace(tmp_path).run(request)


def test_paired_blocks_fence_fragile_averages_at_exact_policy_boundary():
    runs, data, request = example()
    for row in data["rows"][-30:-9]:
        row["label_vintages"][0]["target"] /= 20
    request["model_budget"].update(one_way_cost_bps=[0, 5], paired_blocks_bps=7500)
    outcome = score_runs(runs, data, request)
    held = outcome["model_budget"]["heldout"]
    pairs = held["paired_blocks"]
    # Exactly four of eight circular starts miss the single strong day.
    # Two such starts give sixteen nonpositive pairs, all other pairs pass.
    assert pairs["pairs"] == 64 and pairs["failed_pairs"] == 16
    assert pairs["state"] == held["state"] == "PASS"
    assert pairs["worst"]["comparator"] == "FLAT" and pairs["worst"]["one_way_bps"] == 5
    assert pairs["lower_decile_margin"] == pytest.approx(.0005 - .0005 * 2.0005)
    request["model_budget"]["paired_blocks_bps"] = 7501
    blocked = score_runs(runs, data, request)
    assert blocked["model_budget"]["heldout"]["reason"] == "FRAGILE_PAIRED_NET_MARGINS"
    assert blocked["model_budget"]["heldout"]["frozen_votes"] == held["frozen_votes"]
    assert not blocked["rows"] and not blocked["usable_for_portfolio"]


def test_all_cost_levels_match_independent_odd_length_exhaustion():
    from itertools import product

    runs, data, request = example()
    request["model_budget"].update(validation_dates=9, one_way_cost_bps=[0, 5, 40],
                                   paired_blocks_bps=9500, carry={"annual_long_funding_bps": 500,
                                                               "annual_short_borrow_bps": 1500})
    for i, row in enumerate(data["rows"]):
        row["label_vintages"][0]["target"] *= 1+(i//3)%3
    held = score_runs(runs, data, request)["model_budget"]["heldout"]
    book = held["round_trips"]
    margins = []
    for i, j in product(range(9), repeat=2):
        window = [(i+k)%9 for k in range(4)] + [(j+k)%9 for k in range(5)]
        scores = []
        for fee in (0, 5, 40):
            net = {}
            for side in ("frozen", "equal"):
                net[side] = sum(book["positions"][t][side]["gross"]
                                - book["positions"][t][side]["turnover"]*fee/10000
                                - book["carry"]["charge_by_window"][t]["per_gross"] for t in window)/9
            scores.append(net["frozen"] - max(net["equal"], 0))
        margins.append(min(scores))
    stress = held["paired_blocks"]
    assert stress["block_lengths"] == [4, 5] and stress["pairs"] == 81
    assert stress["worst"]["margin"] == pytest.approx(min(margins))
    assert stress["lower_decile_margin"] == pytest.approx(sorted(margins)[8])
    assert stress["failed_pairs"] == sum(v <= 0 for v in margins)


@pytest.mark.parametrize("bad", [True, 1, 10001, 9500., "9500", None])
def test_paired_policy_must_be_bounded_and_explicit(tmp_path, bad):
    _, _, request = example()
    request["run_ids"] = ["1"*64, "2"*64]
    request["model_budget"].update(paired_blocks_bps=bad, one_way_cost_bps=[5])
    with pytest.raises(ValueError):
        SignalWorkspace(tmp_path).run(request)


def test_late_revisions_move_current_vote_without_leaking_into_frozen_decision():
    runs, data, request = example()
    request["model_budget"]["max_vote_rotation_bps"] = 0
    base = score_runs(runs, data, request)
    held = base["model_budget"]["heldout"]
    assert held["state"] == "PASS" and held["vote_rotation"]["rotation"] == 0
    for row in data["rows"]:
        if row["timestamp"] < held["weight_cutoff"]:
            # New information about the warmup only, visible exactly at the
            # embargo boundary of the first prediction in the frozen holdout.
            row["label_vintages"].append({**row["label_vintages"][0],
                "knowledge_at": held["weight_cutoff"], "target": {"A": .01, "B": 0., "C": .02}[row["instrument_id"]]})
    signal = score_runs(runs, data, request)
    repeated = signal["model_budget"]["heldout"]
    assert repeated["frozen_votes"] == held["frozen_votes"] and repeated["rows"] == held["rows"]
    assert repeated["vote_rotation"]["rotation"] > 0 and repeated["reason"] == "VOTE_ROTATION_BREACH"
    assert not signal["usable_for_portfolio"] and not signal["rows"]
    request["model_budget"]["max_vote_rotation_bps"] = 10000
    assert score_runs(runs, data, request)["usable_for_portfolio"]


def test_vote_change_matches_identity_and_declared_boundary():
    from gig.research.vote_quality import vote_rotation

    votes = [{"run_id": "a", "adaptive_weight": .6}, {"run_id": "b", "adaptive_weight": .4}]
    result = vote_rotation(votes, votes[::-1], [.5, .5], 1000)
    assert result["state"] == "PASS" and result["rotation_fraction"] == "1/10"
    assert vote_rotation(votes, votes, [.5, .5], 999)["state"] == "ABSTAIN"
    assert vote_rotation(None, votes, [.5, .5], 1000)["rotation"] is None
    assert vote_rotation(votes, votes, [0., 0.], 1000)["state"] == "UNKNOWN"
    with pytest.raises(ValueError, match="matched"):
        vote_rotation(votes, votes[:1]*2, [.5, .5], 0)
    for weights in ([True, False], [.9, .5], [float("nan"), 1.]):
        with pytest.raises(ValueError):
            vote_rotation(votes, votes, weights, 0)


@pytest.mark.parametrize("invalid", [True, 10001, -1, "0", .5])
def test_vote_change_rejects_invalid_policy_before_loading_runs(tmp_path, invalid):
    _, _, request = example()
    request["run_ids"] = ["1"*64, "2"*64]
    request["model_budget"]["max_vote_rotation_bps"] = invalid
    with pytest.raises(ValueError, match="max_vote_rotation_bps"):
        SignalWorkspace(tmp_path).run(request)
    del request["model_budget"]["validation_dates"]
    with pytest.raises(ValueError, match="requires validation_dates"):
        SignalWorkspace(tmp_path).run(request)
