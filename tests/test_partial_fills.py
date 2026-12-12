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
