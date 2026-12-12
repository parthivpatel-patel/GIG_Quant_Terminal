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


def test_inspection_keeps_unacknowledged_effects_fenced_after_death(tmp_path):
    ws, request = _plan(tmp_path)
    query = {"schedule_id": request["schedule_id"]}
    before = ws.schedule_recovery(query).to_dict()["data"]
    assert before["recovery_status"] == "NO_PENDING_MARKER"
    assert not list(tmp_path.glob("research-strategies/schedules/*.sqlite"))
    child = get_context("spawn").Process(target=_die_after_execution, args=(tmp_path, request))
    child.start()
    child.join(60)
    try:
        assert child.exitcode == 27
    finally:
        if child.is_alive():
            child.terminate()
            child.join()
    restarted = ResearchStrategyWorkspace(tmp_path)
    with patch.object(restarted, "cycle", side_effect=AssertionError("inspection would execute a cycle")):
        result = restarted.schedule_recovery(query).to_dict()["data"]
        assert result["recovery_status"] == "CYCLE_EFFECTS_UNCONFIRMED" and result["committed_ticks"] == 0
        assert result["writer_liveness"] == "UNKNOWN" and result["oms_effects_reconciled"] is False
        assert result["receipt_present"] is False and result["trading_approved"] is False
        candidate = result["local_candidate"]
        assert candidate["status"] == "LOCAL_RESULT_ONLY"
        cycle = restarted.load_cycle(candidate["cycle_id"])
        assert candidate["recorded_fills"] == len(cycle["fills"]) > 0
        assert candidate["prepared_client_ids"] == cycle["prepared_client_ids"]
        assert cycle["schedule_dispatch"]["attempt"]["schedule_id"] == request["schedule_id"]
        assert restarted.tick_schedule(request).to_dict()["provenance"]["evidence_state"] == "OFFLINE_CYCLE_RECONCILIATION_REQUIRED"


@pytest.mark.parametrize("legacy", [False, True])
def test_inspection_bound_or_legacy_receipt_replays_without_replacing_evidence(tmp_path, legacy):
    from gig.service.serialization import dumps, loads

    ws, request = _plan(tmp_path)
    query = {"schedule_id": request["schedule_id"]}
    def stop(path, payload):
        if path.parent.name == "schedule-ticks":
            raise OSError("pending")
        return write_immutable(path, payload)
    with patch("gig.service.research_strategy.write_immutable", side_effect=stop), pytest.raises(OSError):
        ws.tick_schedule(request)
    folder = ws._path("schedule-attempts/" + request["schedule_id"])
    receipt, intent = folder / "1.result.json", folder / "1.intent.json"
    if legacy:
        old = loads(receipt.read_bytes())
        del old["binding_sha256"], old["attempt"]["version"]
        receipt.write_bytes(dumps(old).encode())
        intent.write_bytes(dumps(old["attempt"]).encode())
    saved = receipt.read_bytes()
    if not legacy:
        broken = loads(saved)
        broken["result_id"] = "0" * 64
        receipt.write_bytes(dumps(broken).encode())
        with pytest.raises(ValueError, match="binding"):
            ws.schedule_recovery(query)
        with pytest.raises(ValueError, match="binding"):
            ws.tick_schedule(request)
        receipt.write_bytes(saved)
    status = ws.schedule_recovery(query).to_dict()["data"]
    assert status["recovery_status"] == "RESULT_VERIFIED_PROGRESS_PENDING" and status["committed_ticks"] == 0
    assert status["receipt_integrity"] == ("LEGACY_RECEIPT" if legacy else "ATTEMPT_RESULT_DIGEST_VERIFIED")
    with patch.object(ws, "cycle", side_effect=AssertionError("duplicate action")):
        tick = ws.tick_schedule(request).to_dict()["data"]
    assert receipt.read_bytes() == saved and tick["cycle_id"] == status["result_id"]
    settled = ws.schedule_recovery(query).to_dict()["data"]
    assert settled["committed_ticks"] == 1 and settled["last_committed_tick_id"] == tick["tick_id"]


def test_orphan_receipt_rejected_before_writing_intent_or_running_action(tmp_path):
    ws, request = _plan(tmp_path)
    folder = ws._path("schedule-attempts/" + request["schedule_id"])
    folder.mkdir(parents=True)
    (folder / "1.result.json").write_bytes(b"{}")
    with patch.object(ws, "cycle", side_effect=AssertionError("must not run")):
        with pytest.raises(ValueError, match="lacks its start marker"):
            ws.tick_schedule(request)
        with pytest.raises(ValueError, match="lacks its start marker"):
            ws.schedule_recovery({"schedule_id": request["schedule_id"]})
    assert not (folder / "1.intent.json").exists()


def test_progress_index_prevents_restarting_exhausted_schedule_without_pointer(tmp_path):
    ws, request = _plan(tmp_path)
    ws.tick_schedule(request)
    path = ws._path("schedules/" + request["schedule_id"] + ".sqlite")
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM progress")
    with patch.object(ws, "cycle", side_effect=AssertionError("would replay completed cycle")):
        with pytest.raises(ValueError, match="committed tick index"):
            ws.tick_schedule(request)
        with pytest.raises(ValueError, match="committed tick index"):
            ws.schedule_recovery({"schedule_id": request["schedule_id"]})


def test_rotating_limit_one_preserves_uncertainty_and_cannot_starve_other_plans(tmp_path):
    ws, ready = _plan(tmp_path)
    query = {"now": ready["now"], "limit": 1}
    bad = [ws.schedule({"action": "cycle", "cadence_seconds": cadence, "max_ticks": 1,
                        "now": ready["now"], "request": {}}).to_dict()["data"]["schedule_id"]
           for cadence in (65, 70, 75)]
    expected = sorted([*bad, ready["schedule_id"]])
    ledger = ws._path("batch-rotation.sqlite")
    assert not ledger.exists()
    for identity in expected:
        ws = ResearchStrategyWorkspace(tmp_path)
        preview = ws.due_schedules(query).to_dict()["data"]
        assert preview["rows"][0]["schedule_id"] == identity
        assert not preview["selection"]["advanced"]
        assert preview == ws.due_schedules(query).to_dict()["data"]
        batch = ws.tick_due_schedules(query).to_dict()["data"]
        assert batch["selection"]["advanced"]
        assert batch["ticks"][0]["schedule_id"] == identity
        assert batch["ticks"][0]["state"] == ("AVAILABLE" if identity == ready["schedule_id"] else "UNKNOWN")
    with patch.object(ws, "cycle", side_effect=AssertionError("attempt would repeat an uncertain cycle")):
        for identity in sorted(bad):
            row = ws.tick_due_schedules(query).to_dict()["data"]["ticks"][0]
            assert row["schedule_id"] == identity
            assert row["evidence_state"] == "OFFLINE_CYCLE_RECONCILIATION_REQUIRED"
    with sqlite3.connect(ledger) as db:
        db.execute("UPDATE batch_cursor SET checksum='invalid'")
    with pytest.raises(ValueError, match="checksum"):
        ws.tick_due_schedules(query)


def test_concurrent_batch_selection_and_crash_before_action(tmp_path):
    ws, ready = _plan(tmp_path)
    query = {"now": ready["now"], "limit": 1}
    other = ws.schedule({"action": "cycle", "cadence_seconds": 65, "max_ticks": 1,
                         "now": ready["now"], "request": {}}).to_dict()["data"]["schedule_id"]
    assert not ws.due_schedules(query).to_dict()["data"]["selection"]["advanced"]
    assert not ws._path("batch-rotation.sqlite").exists()
    with ThreadPoolExecutor(max_workers=2) as pool:
        batches = list(pool.map(lambda _: ResearchStrategyWorkspace(tmp_path)._select_batch(
            pd.Timestamp(ready["now"]), 1, advance=True), range(2)))
    ids = sorted([ready["schedule_id"], other])
    assert sorted(batch[0][0]["schedule_id"] for batch in batches) == ids
    assert all(ws.load_schedule_state(identity)["ticks_completed"] == 0 for identity in ids)
    assert ws.due_schedules(query).to_dict()["data"]["rows"][0]["schedule_id"] == ids[0]


def test_rehashed_receipt_cannot_substitute_another_request_at_same_clock(tmp_path):
    from gig.service.research_strategy import _hash
    from gig.service.serialization import dumps, loads

    ws, request = _plan(tmp_path)

    def stop(path, payload):
        if path.parent.name == "schedule-ticks":
            raise OSError("after receipt")
        return write_immutable(path, payload)

    with (patch("gig.service.research_strategy.write_immutable", side_effect=stop),
          pytest.raises(OSError, match="after receipt")):
        ws.tick_schedule(request)
    folder = ws._path("schedule-attempts/" + request["schedule_id"])
    receipt = folder / "1.result.json"
    original = loads(receipt.read_bytes())
    cycle = ws.load_cycle(original["result_id"])
    del cycle["cycle_id"]
    cycle["schedule_dispatch"]["request_sha256"] = "a" * 64
    substitute = _hash(cycle)
    write_immutable(ws._path("cycles/" + substitute + ".json"),
                    dumps({**cycle, "cycle_id": substitute}).encode())
    replacement = {"attempt": original["attempt"], "result_id": substitute}
    receipt.write_bytes(dumps({**replacement, "binding_sha256": _hash(replacement)}).encode())
    (folder / "1.candidate.json").write_bytes(dumps({"cycle_id": substitute}).encode())
    with patch.object(ws, "cycle", side_effect=AssertionError("repeat")):
        with pytest.raises(ValueError, match="original dispatch"):
            ws.schedule_recovery({"schedule_id": request["schedule_id"]})
        with pytest.raises(ValueError, match="original dispatch"):
            ws.tick_schedule(request)
    assert ws.load_schedule_state(request["schedule_id"])["ticks_completed"] == 0
