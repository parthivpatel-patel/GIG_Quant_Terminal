"""Competing and interrupted workers must not execute the same offline cycle twice."""
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import get_context
from threading import Event
from unittest.mock import patch

import pandas as pd
import pytest

from gig.artifacts import write_immutable
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.research_strategy import ResearchStrategyWorkspace
from test_persisted_flow_http import allocation_request, seed_flow


def _plan(root):
    request = seed_flow(root)
    now = request["as_of"]
    dataset = PersistedDatasetWorkspace(root).build(request).to_dict()["data"]
    params = allocation_request("", now)
    del params["run_id"], params["now"]
    params.update(dataset_id=dataset["dataset_id"], mode="market_neutral_momentum",
                  momentum_lookback=15, buy_threshold=0.0, sell_threshold=-0.01,
                  portfolio_notional="100000", max_name_notional="8000", fill=True)
    ws = ResearchStrategyWorkspace(root)
    plan = ws.schedule({"action": "cycle", "now": now, "request": params,
                        "max_ticks": 1, "cadence_seconds": 60}).to_dict()["data"]
    return ws, {"schedule_id": plan["schedule_id"], "now": now}


def _die_after_execution(root, request):
    ws = ResearchStrategyWorkspace(root)
    run_cycle = ws.cycle

    def interrupted(payload):
        result = run_cycle(payload).to_dict()
        assert result["state"] == "AVAILABLE" and result["data"]["fills"]
        os._exit(27)

    with patch.object(ws, "cycle", side_effect=interrupted):
        ws.tick_schedule(request)


def test_process_death_with_unacknowledged_offline_effects_blocks_reexecution(tmp_path):
    ws, request = _plan(tmp_path)
    child = get_context("spawn").Process(target=_die_after_execution, args=(tmp_path, request))
    child.start()
    child.join(60)
    try:
        assert child.exitcode == 27
    finally:
        if child.is_alive():
            child.terminate()
            child.join()
    with patch.object(ws, "cycle", side_effect=AssertionError("would duplicate an offline action")):
        outcome = ws.tick_schedule(request).to_dict()
    assert outcome["state"] == "UNKNOWN"
    assert outcome["provenance"]["evidence_state"] == "OFFLINE_CYCLE_RECONCILIATION_REQUIRED"
    assert ws.load_schedule_state(request["schedule_id"])["ticks_completed"] == 0


def test_receipt_recovery_preserves_original_clock_orders_and_budget(tmp_path):
    ws, request = _plan(tmp_path)

    def interrupt_after_result(path, payload):
        if path.parent.name == "schedule-ticks":
            raise OSError("interrupted after action receipt")
        return write_immutable(path, payload)

    with (patch("gig.service.research_strategy.write_immutable", side_effect=interrupt_after_result),
          pytest.raises(OSError, match="after action receipt")):
        ws.tick_schedule(request)
    restarted = ResearchStrategyWorkspace(tmp_path)
    with patch.object(restarted, "cycle", side_effect=AssertionError("must reuse the saved cycle")):
        later = (pd.Timestamp(request["now"]) + pd.Timedelta(hours=1)).isoformat()
        result = restarted.tick_schedule({**request, "now": later}).to_dict()
    assert result["state"] == "AVAILABLE"
    tick = result["data"]
    assert pd.Timestamp(tick["as_of"]) == pd.Timestamp(request["now"])
    assert tick["tick_index"] == 1
    cycle = restarted.load_cycle(tick["cycle_id"])
    assert cycle["fills"]
    with sqlite3.connect(tmp_path / "execution-engine/oms.sqlite") as db:
        assert db.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == len(cycle["fills"])
    assert restarted.tick_schedule(request).to_dict()["state"] == "UNAVAILABLE"


def test_simultaneous_tick_reports_busy_and_executes_once(tmp_path):
    ws, request = _plan(tmp_path)
    running, release = Event(), Event()
    cycle = ws.cycle

    def pause(payload):
        running.set()
        assert release.wait(20)
        return cycle(payload)

    with ThreadPoolExecutor(max_workers=1) as pool, patch.object(ws, "cycle", side_effect=pause) as action:
        owner = pool.submit(ws.tick_schedule, request)
        try:
            assert running.wait(15)
            response = ResearchStrategyWorkspace(tmp_path).tick_schedule(request).to_dict()
            assert response["state"] == "UNKNOWN"
            assert response["provenance"]["evidence_state"] == "SCHEDULE_TICK_IN_PROGRESS"
        finally:
            release.set()
        assert owner.result().to_dict()["state"] == "AVAILABLE"
        assert action.call_count == 1
    assert ws.load_schedule_state(request["schedule_id"])["ticks_completed"] == 1


def test_legacy_pointer_reopens_and_corrupt_progress_is_rejected(tmp_path):
    from gig.service.serialization import dumps, loads

    ws, request = _plan(tmp_path)
    assert ws.tick_schedule(request).to_dict()["state"] == "AVAILABLE"
    identity = request["schedule_id"]
    journal = ws._path("schedules/" + identity + ".sqlite")
    with sqlite3.connect(journal) as db:
        row = db.execute("SELECT pointer FROM progress WHERE id=1").fetchone()
        saved = loads(bytes(row[0]))
        ws._path("schedules/" + identity + ".pointer.json").write_bytes(dumps(saved["pointer"]).encode())
        db.execute("DELETE FROM progress WHERE id=1")
    assert ResearchStrategyWorkspace(tmp_path).load_schedule_state(identity)["ticks_completed"] == 1
    with sqlite3.connect(journal) as db:
        saved["pointer"]["ticks_completed"] = 0
        db.execute("INSERT INTO progress VALUES (1, ?)", (dumps(saved).encode(),))
    with pytest.raises(ValueError, match="checksum"):
        ws.tick_schedule(request)


def test_batch_isolates_one_rejected_plan_and_retains_its_execution_fence(tmp_path):
    ws, ready = _plan(tmp_path)
    invalid = ws.schedule({"action": "cycle", "cadence_seconds": 60, "max_ticks": 1,
                           "now": ready["now"], "request": {}}).to_dict()["data"]
    for method in (ws.tick_due_schedules, ws.due_schedules):
        for invalid_limit in (True, 1.5, "1"):
            with pytest.raises(ValueError, match="limit"):
                method({"now": ready["now"], "limit": invalid_limit})
    batch = ws.tick_due_schedules({"now": ready["now"], "limit": 2}).to_dict()["data"]
    rows = {r["schedule_id"]: r for r in batch["ticks"]}
    assert rows[ready["schedule_id"]]["state"] == "AVAILABLE"
    assert rows[invalid["schedule_id"]]["evidence_state"] == "SCHEDULE_ACTION_UNCONFIRMED"
    assert ws.load_schedule_state(invalid["schedule_id"])["ticks_completed"] == 0
    restarted = ResearchStrategyWorkspace(tmp_path)
    batch = restarted.tick_due_schedules({"now": ready["now"]}).to_dict()["data"]
    assert batch["ticks"][0]["evidence_state"] == "OFFLINE_CYCLE_RECONCILIATION_REQUIRED"
