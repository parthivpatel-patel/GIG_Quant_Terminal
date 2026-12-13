"""Partial fills can carry greater risk than either endpoint of a hedged book."""
from itertools import product

import numpy as np
import pandas as pd
import pytest

from gig.risk.factor_model import RiskModel
from gig.risk.partial_fills import envelope, fill_policy
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.research_strategy import ResearchStrategyWorkspace
from test_persisted_flow_http import allocation_request, seed_flow


def test_single_completed_leg_breaks_the_hedge():
    model = RiskModel(pd.DataFrame({"pc": [0.01, 0.01]}, index=["A", "B"]),
                      pd.Series({"A": 1e-8, "B": 1e-8}), 60, 1, 0.99)
    result = envelope(model, {"A": 0, "B": 0}, {"A": 0.5, "B": -0.5}, 252)
    assert result["vertices_tested"] == 4
    assert result["vol_upper_bound"] == pytest.approx(np.sqrt(252 * 0.25 * 0.00010001))
    assert result["target_vol"] < .01 < result["vol_upper_bound"]
    assert len(result["worst_filled_instruments"]) == 1


@pytest.mark.parametrize("n", [2, 5, 12, 13])
def test_against_covariance_reference_including_reversals(n):
    rng = np.random.default_rng(211)
    names = [f"authored{i}" for i in range(n)]
    model = RiskModel(pd.DataFrame(rng.normal(0, 0.03, (n, 2)), index=names),
                      pd.Series(rng.uniform(0, 0.01, n), index=names), 120, 2, 0.5)
    before, after = rng.uniform(-0.2, 0.2, (2, n))
    result = envelope(model, dict(zip(names, before, strict=True)), dict(zip(names, after, strict=True)), 63)
    corners = np.array(list(product(*zip(before, after, strict=True))))
    reference = np.sqrt(63 * np.einsum("ij,jk,ik->i", corners, model.covariance().values, corners)).max()
    if n <= 12:
        assert result["vol_upper_bound"] == pytest.approx(reference)
        assert result["vertices_tested"] == 2**n
    else:
        assert result["vol_upper_bound"] >= reference
        assert result["worst_filled_instruments"] is None and result["vertices_tested"] == 0


def test_invalid_policy_rejected():
    for value in (True, 0, "0.01", -1, float("nan"), 5.1):
        with pytest.raises(ValueError):
            fill_policy({"max_annual_vol": value})
    with pytest.raises(ValueError):
        fill_policy({"max_annual_vol": 1, "n_factors": 1.1})


def test_rounded_book_gate_precedes_oms_and_replays(tmp_path):
    seed = seed_flow(tmp_path)
    data = PersistedDatasetWorkspace(tmp_path).build(seed).to_dict()["data"]
    ws = ResearchStrategyWorkspace(tmp_path)
    request = allocation_request("", seed["as_of"])
    del request["run_id"]
    request.update(dataset_id=data["dataset_id"], mode="market_neutral_momentum", buy_threshold=0.,
                   sell_threshold=-0.01, portfolio_notional="100000", max_name_notional="8000", fill=True)
    for policy, state in (({"max_annual_vol": 1, "min_obs": 252}, "UNAVAILABLE"),
                          ({"max_annual_vol": 1e-10}, "ERROR")):
        assert ws.cycle({**request, "fill_risk": policy}).to_dict()["state"] == state
        assert not (tmp_path / "execution-engine/oms.sqlite").exists()
    saved = ws.cycle({**request, "fill_risk": {"max_annual_vol": 1}}).to_dict()["data"]
    risk = saved["partial_fills"]
    assert risk["within_limit"] and risk["vol_upper_bound"] > 0
    assert risk["changing_positions"] == len(saved["fills"])
    assert not saved["trading_approved"] and not saved["broker_connected"]
    reopened = ResearchStrategyWorkspace(tmp_path)
    assert reopened.load_cycle(saved["cycle_id"])["partial_fills"] == risk
    assert reopened.allocations.load(saved["allocation_id"])["risk"]["partial_fills"] == risk


def scheduled_book(tmp_path):
    seed = seed_flow(tmp_path)
    data = PersistedDatasetWorkspace(tmp_path).build(seed).to_dict()["data"]
    request = allocation_request("", seed["as_of"])
    del request["run_id"], request["now"]
    request.update(dataset_id=data["dataset_id"], mode="market_neutral_momentum", buy_threshold=0.,
                   sell_threshold=-0.01, portfolio_notional="1000000", max_name_notional="8000", fill=True)
    return {"action": "cycle", "request": request, "now": seed["as_of"], "max_ticks": 1,
            "cadence_seconds": 60, "factor_exposure": True, "max_ex_ante_vol": .01}


@pytest.mark.parametrize(("outer", "inner"), [(.001, None), (.01, 1.), (1., .01)])
def test_schedule_limits_survive_different_nav_and_partial_fills(tmp_path, outer, inner):
    from unittest.mock import patch

    payload = scheduled_book(tmp_path)
    payload.update(max_ex_ante_vol=outer, factor_breach_action="invalidate")
    if inner:
        payload["request"]["fill_risk"] = {"max_annual_vol": inner}
    ws = ResearchStrategyWorkspace(tmp_path)
    identity = ws.schedule(payload).to_dict()["data"]["schedule_id"]
    tick = {"schedule_id": identity, "now": payload["now"]}
    with patch.object(ws.allocations, "prepare", side_effect=AssertionError("must not prepare")):
        first = ws.tick_schedule(tick).to_dict()
    assert first["state"] == "UNKNOWN" and first["provenance"]["evidence_state"] == "FILL_VOL_BREACH"
    restarted = ResearchStrategyWorkspace(tmp_path)
    stop = restarted.schedule_recovery({"schedule_id": identity}).to_dict()["data"]["preparation_stop"]
    assert stop["invalidation_id"] and not stop["prepared_orders"]
    assert restarted.load_factor_exposure(stop["exposure_id"])["report"]["ex_ante_vol"] < outer
    with patch.object(restarted, "cycle", side_effect=AssertionError("must not retry")):
        assert restarted.tick_schedule(tick).to_dict() == first
    assert not (tmp_path / "execution-engine/oms.sqlite").exists()


def test_schedule_keeps_stricter_cap_and_rejects_incompatible_models(tmp_path):
    payload = scheduled_book(tmp_path)
    payload["max_ex_ante_vol"] = .02
    ws = ResearchStrategyWorkspace(tmp_path)
    payload["request"]["fill_risk"] = {"max_annual_vol": .015, "shrinkage": 0}
    with pytest.raises(ValueError, match="conflicting partial-fill"):
        ws.schedule(payload)
    assert not ws._path("schedules").exists()
    del payload["request"]["fill_risk"]["shrinkage"]
    identity = ws.schedule(payload).to_dict()["data"]["schedule_id"]
    tick = ws.tick_schedule({"schedule_id": identity, "now": payload["now"]}).to_dict()["data"]
    result = ResearchStrategyWorkspace(tmp_path).load_cycle(tick["cycle_id"])
    assert len(result["fills"]) == 2
    risk = result["partial_fills"]
    assert risk["target_vol"] < .01 < risk["vol_upper_bound"] < risk["max_annual_vol"] == .015


def test_unestimable_fill_stop_is_distinct_from_reconciliation(tmp_path):
    payload = scheduled_book(tmp_path)
    del payload["max_ex_ante_vol"]
    payload["request"]["fill_risk"] = {"max_annual_vol": 1, "min_obs": 252}
    ws = ResearchStrategyWorkspace(tmp_path)
    identity = ws.schedule(payload).to_dict()["data"]["schedule_id"]
    result = ws.tick_schedule({"schedule_id": identity, "now": payload["now"]}).to_dict()
    assert result["provenance"]["evidence_state"] == "FILL_RISK_UNKNOWN"
    recovery = ResearchStrategyWorkspace(tmp_path).schedule_recovery({"schedule_id": identity}).to_dict()["data"]
    assert recovery["schedule_state"] == "STOPPED_BY_RISK_POLICY"
    assert not recovery["preparation_stop"]["invalidation_id"]
    assert not (tmp_path / "execution-engine/oms.sqlite").exists()
