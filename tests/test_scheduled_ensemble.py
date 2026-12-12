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
