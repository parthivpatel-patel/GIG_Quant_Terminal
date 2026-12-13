"""Persisted CPU model schedules bind model membership and the underlying data vintage."""
from unittest.mock import patch

import pandas as pd
import pytest

from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.persisted_research import PersistedResearchWorkspace
from gig.service.research_strategy import ResearchStrategyWorkspace
from test_persisted_flow_http import allocation_request, seed_flow


@pytest.fixture
def ensemble(tmp_path):
    data = seed_flow(tmp_path)
    dataset = PersistedDatasetWorkspace(tmp_path).build(data).to_dict()["data"]
    now = data["as_of"]
    models = PersistedResearchWorkspace(tmp_path)
    ids = [models.run({"dataset_id": dataset["dataset_id"], "model": name, "min_train": 30,
                       "test_size": 12, "embargo": 1, "seed": 17}).to_dict()["data"]["run_id"]
           for name in ("ridge", "lightgbm")]
    request = allocation_request("", now)
    del request["run_id"], request["now"]
    request.update(run_ids=ids, buy_threshold=0., sell_threshold=-.01, portfolio_notional="100000",
                   max_name_notional="8000", fill=False)
    return dataset["dataset_id"], {"now": now, "action": "cycle", "request": request,
                                   "max_ticks": 1, "cadence_seconds": 60}


def test_bound_ensemble_survives_restart_without_duplicate_cycle(tmp_path, ensemble):
    dataset_id, payload = ensemble
    ws = ResearchStrategyWorkspace(tmp_path)
    plan = ws.schedule(payload).to_dict()["data"]
    assert plan["dataset_id"] == dataset_id
    ids = payload["request"]["run_ids"]
    reverse = {**payload, "request": {**payload["request"], "run_ids": ids[::-1]}}
    assert ws.schedule(reverse).to_dict()["data"] == plan
    tick = {"schedule_id": plan["schedule_id"], "now": payload["now"]}
    result = ResearchStrategyWorkspace(tmp_path).tick_schedule(tick).to_dict()
    assert result["state"] == "AVAILABLE", result
    cycle = ws.load_cycle(result["data"]["cycle_id"])
    assert cycle["dataset_id"] == dataset_id and cycle["discovery"]["run_ids"] == sorted(ids)
    assert cycle["fills"] == [] and not cycle["trading_approved"] and not cycle["broker_connected"]
    with patch.object(ws, "cycle", side_effect=AssertionError("duplicate dispatch")):
        assert ws.tick_schedule(tick).to_dict()["state"] != "AVAILABLE"


def test_ensemble_rejects_invalid_inputs_before_persistence(tmp_path, ensemble):
    _, payload = ensemble
    ws = ResearchStrategyWorkspace(tmp_path)
    ids = payload["request"]["run_ids"]
    for change in ({"run_ids": [ids[0]]*2}, {"run_ids": [{}]}, {"dataset_id": "0"*64},
                   {"run_ids": ids*5}, {"model_budget": {}}, {"run_ids": ["0"*64]}):
        with pytest.raises((ValueError, FileNotFoundError)):
            ws.schedule({**payload, "request": {**payload["request"], **change}})
    with pytest.raises(ValueError):
        ws.schedule({**payload, "now": (pd.Timestamp(payload["now"]) - pd.Timedelta(seconds=1)).isoformat()})
    original = PersistedResearchWorkspace.load
    for change in ({"dataset_id": "0"*64}, {"usable_for_portfolio": False}):
        def changed(self, identity, change=change):
            item = original(self, identity)
            return {**item, **change} if identity == ids[0] else item

        with patch.object(PersistedResearchWorkspace, "load", changed), pytest.raises(ValueError):
            ws.schedule(payload)
    for key in ("max_ic_drift_psi", "min_ic_ir", "min_ic_tstat"):
        with pytest.raises(ValueError):
            ws.screens.signals.run({"run_ids": ids, "now": payload["now"], key: True})
    assert not ws._path("schedules").exists()


def test_resume_refuses_substituted_evidence_and_recovers_exact_cycle(tmp_path, ensemble):
    from gig.artifacts import write_immutable

    _, payload = ensemble
    ws = ResearchStrategyWorkspace(tmp_path)
    identity = ws.schedule(payload).to_dict()["data"]["schedule_id"]
    tick = {"schedule_id": identity, "now": payload["now"]}

    def stop_at_receipt(path, content):
        if path.parent.name == "schedule-ticks":
            raise OSError("after receipt")
        write_immutable(path, content)

    with patch("gig.service.research_strategy.write_immutable", stop_at_receipt), pytest.raises(OSError):
        ws.tick_schedule(tick)
    restarted = ResearchStrategyWorkspace(tmp_path)
    original = restarted.load_cycle
    with patch.object(restarted, "cycle", side_effect=AssertionError("repeated cycle")):
        for change in ({"dataset_id": "0"*64}, {"discovery": {"operation": "from-runs", "run_ids": ["0"*64]}}):
            def substituted(cycle_id, change=change):
                return {**original(cycle_id), **change}

            with patch.object(restarted, "load_cycle", substituted):
                with pytest.raises(ValueError, match="pinned model runs or dataset"):
                    restarted.schedule_recovery({"schedule_id": identity})
                with pytest.raises(ValueError, match="pinned model runs or dataset"):
                    restarted.tick_schedule(tick)
                assert restarted.load_schedule_state(identity)["ticks_completed"] == 0
        assert restarted.tick_schedule(tick).to_dict()["state"] == "AVAILABLE"


@pytest.mark.parametrize(("policy", "reason"), [
    ({"min_ic_ir": 100000., "alpha_decay_action": "invalidate"}, "MIN_IC_IR_BREACH"),
    ({"factor_exposure": True, "n_factors": 1, "min_obs": 30, "max_ex_ante_vol": "0.0000001"},
     "MAX_EX_ANTE_VOL"),
    ({"factor_exposure": True, "min_obs": 240, "max_ex_ante_vol": 1.0}, "FACTOR_RISK_UNKNOWN"),
])
def test_no_preparation_before_schedule_risk_decision(tmp_path, ensemble, policy, reason):
    import sqlite3

    _, payload = ensemble
    ws = ResearchStrategyWorkspace(tmp_path)
    plan = ws.schedule({**payload, **policy}).to_dict()["data"]
    identity = plan["schedule_id"]
    tick = {"schedule_id": identity, "now": payload["now"]}
    with patch.object(ws, "run", side_effect=AssertionError("offline preparation attempted")):
        result = ws.tick_schedule(tick).to_dict()
    assert result["state"] == "UNKNOWN" and result["provenance"]["evidence_state"] == reason
    restarted = ResearchStrategyWorkspace(tmp_path)
    with patch.object(restarted, "cycle", side_effect=AssertionError("dispatch repeated")):
        assert restarted.tick_schedule(tick).to_dict() == result
    recovery = restarted.schedule_recovery({"schedule_id": identity}).to_dict()["data"]
    assert recovery["schedule_state"] == "STOPPED_BY_RISK_POLICY" and recovery["committed_ticks"] == 0
    stopped = recovery["preparation_stop"]
    assert stopped["prepared_orders"] == 0 and stopped["reason"] == reason and not stopped["trading_approved"]
    if policy.get("alpha_decay_action") == "invalidate":
        assert restarted.load_invalidation(stopped["invalidation_id"])["reason"] == "ALPHA_DECAY"
    assert not restarted.due_schedules({"now": payload["now"]}).to_dict()["data"]["rows"]
    assert not (tmp_path / "execution-engine/oms.sqlite").exists()
    with sqlite3.connect(ws._path("schedules/" + identity + ".sqlite")) as db:
        db.execute("DELETE FROM preparation_stop")
    with pytest.raises(ValueError, match="missing preparation stop"):
        restarted.tick_schedule(tick)


def test_budget_policy_consumed_by_discovery_and_never_forwarded_as_oms_input(tmp_path, ensemble):
    _, payload = ensemble
    ws = ResearchStrategyWorkspace(tmp_path)
    params = {**payload["request"], "model_budget": {"min_active_models": 2, "max_model_weight_bps": 6000}}
    # In this authored panel the first window gives all the eligible weight to one model.
    abstain = ws.cycle({**params, "now": payload["now"]}).to_dict()
    assert abstain["state"] == "UNKNOWN"
    assert abstain["provenance"]["evidence_state"] == "MODEL_BUDGET_NO_ELIGIBLE_SCREEN"
    assert not (tmp_path / "execution-engine/oms.sqlite").exists()
    # Both estimators have positive IC over the second window.
    result = ws.cycle({**params, "now": payload["now"], "lookback": 25}).to_dict()
    assert result["state"] == "AVAILABLE", result
    signal = ws.screens.signals.load(result["data"]["signal_id"])
    assert signal["model_budget"]["state"] == "AVAILABLE"
    assert not result["data"]["trading_approved"] and not result["data"]["fills"]


def test_cycle_rejects_ignored_or_conflicting_risk_policy_before_discovery(tmp_path, ensemble):
    _, payload = ensemble
    workspace = ResearchStrategyWorkspace(tmp_path)
    with patch.object(workspace.screens, "discover", side_effect=AssertionError("too late")):
        for policy in ({"max_systematic_share": 0.5}, {"max_ex_ante_vol": "0.1"}, {"exposure_id": "f"*64},
                       {"factor_rebalance": True, "max_ex_ante_vol": "NaN"}, {"annualization": True}):
            request = {**payload["request"], **policy}
            with pytest.raises(ValueError):
                workspace.cycle({**request, "now": payload["now"]})
            with pytest.raises(ValueError):
                workspace.schedule({**payload, "request": request})
    scheduled = {**payload, "factor_exposure": True, "max_ex_ante_vol": "1",
                 "request": {**payload["request"], "annualization": 63}}
    with pytest.raises(ValueError, match="annualization"):
        workspace.schedule({**scheduled, "annualization": 252})
    plan = workspace.schedule(scheduled).to_dict()["data"]
    assert plan["factor_exposure_request"]["annualization"] == 63
    tick = workspace.tick_schedule({"schedule_id": plan["schedule_id"], "now": payload["now"]}).to_dict()["data"]
    saved = ResearchStrategyWorkspace(tmp_path).load_factor_exposure(tick["exposure_id"])
    assert saved["report"]["annualization"] == 63
    rebalance = {"size_id": saved["size_id"], "now": payload["now"], "exposure_id": saved["exposure_id"],
                 "max_ex_ante_vol": "1", "mode": "SHRINK_TO_VOL"}
    for key, value in (("annualization", 252), ("min_obs", 20), ("n_factors", True)):
        with pytest.raises(ValueError, match=key):
            workspace.factor_rebalance({**rebalance, key: value})
    assert saved["report"]["systematic_share"] > 0.000001
    denied = workspace.factor_rebalance({**rebalance, "max_systematic_share": "0.000001"}).to_dict()
    assert denied["state"] == "UNAVAILABLE"
    allowed = workspace.factor_rebalance({**rebalance, "max_systematic_share": "1"}).to_dict()
    assert allowed["data"]["request"]["annualization"] == 63


def test_disabled_cost_estimate_retains_validated_template_window(tmp_path, ensemble):
    _, payload = ensemble
    ws = ResearchStrategyWorkspace(tmp_path)
    request = dict(payload["request"], estimate_cost=False, adv_lookback_bars=20)
    plan = ws.schedule({**payload, "request": request}).to_dict()["data"]
    assert plan["request"]["adv_lookback_bars"] == 20
    tick = ws.tick_schedule({"schedule_id": plan["schedule_id"], "now": payload["now"]}).to_dict()
    assert tick["state"] == "AVAILABLE"
    with pytest.raises(ValueError, match="adv_lookback_bars"):
        ws.schedule({**payload, "request": {**request, "adv_lookback_bars": 20.5}})
