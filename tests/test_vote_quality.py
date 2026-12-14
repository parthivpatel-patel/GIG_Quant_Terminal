"""Cross-model threshold cherry-picking cannot satisfy a joint vote requirement."""
import sqlite3
from unittest.mock import patch

import pytest

from gig.research.vote_quality import vote_quality
from gig.service.research_strategy import ResearchStrategyWorkspace, _hash
from gig.service.serialization import dumps, loads
from test_scheduled_ensemble import ensemble as pinned_fixture

ensemble = pinned_fixture


def diagnostic(run, weight, ir, half):
    return dict(run_id=run, model=run, adaptive_weight=weight, ic_ir=ir, ic_ir_state="AVAILABLE",
                ic_half_life={"state": "AVAILABLE", "half_life_steps": half})


def test_joint_qualification_exact_weight_and_unknowns():
    policy = dict(min_ic_ir=1, min_ic_half_life_steps=2, min_qualified_weight_bps=3000)
    signal = dict(signal_id="authored", diagnostics=[diagnostic("a", .3, 1., 1.), diagnostic("b", .7, .5, 2.),
                                                     diagnostic("ignored", 0., None, None)])
    assert vote_quality(signal, policy)["qualified_fraction"] == "0"
    signal["diagnostics"][0]["ic_half_life"]["half_life_steps"] = 2.
    result = vote_quality(signal, policy)
    assert result["state"] == "PASS" and result["qualified_fraction"] == "3/10"
    assert vote_quality(signal, dict(policy, min_qualified_weight_bps=3001))["state"] == "BREACH"
    signal["diagnostics"][1]["ic_ir_state"] = "UNKNOWN"
    unknown = vote_quality(signal, policy)
    assert unknown["state"] == "UNKNOWN" and unknown["qualified_share"] is None
    for value in (True, float("nan"), -1., 1.01):
        signal["diagnostics"][0]["adaptive_weight"] = value
        with pytest.raises(ValueError):
            vote_quality(signal, policy)


def test_qualified_tick_rederives_on_restart(tmp_path, ensemble):
    _, payload = ensemble
    ws = ResearchStrategyWorkspace(tmp_path)
    for bad in [None, False, 0, 1.1, 10001]:
        with pytest.raises(ValueError):
            ws.schedule(dict(payload, min_ic_ir=0., min_qualified_weight_bps=bad))
    with pytest.raises(ValueError, match="threshold"):
        ws.schedule(dict(payload, min_qualified_weight_bps=1))
    plan = ws.schedule(dict(payload, min_ic_ir=0., min_ic_half_life_steps=.1, min_qualified_weight_bps=10000)).to_dict()["data"]
    tick = dict(schedule_id=plan["schedule_id"], now=payload["now"])
    result = ws.tick_schedule(tick).to_dict()["data"]
    proof = result["vote_quality"]
    assert proof["state"] == "PASS" and proof["qualified_share"] == 1.
    assert proof["active"] and not proof["trading_approved"]
    restarted = ResearchStrategyWorkspace(tmp_path)
    assert restarted._schedule_tick_document(result["tick_id"])["vote_quality"] == proof
    assert restarted.load_schedule_state(plan["schedule_id"])["ticks_completed"] == 1
    with patch.object(restarted, "cycle", side_effect=AssertionError("duplicate dispatch")):
        assert restarted.tick_schedule(tick).to_dict()["state"] != "AVAILABLE"


def test_joint_rejection_no_oms_and_rehashed_receipt_fails(tmp_path, ensemble):
    _, payload = ensemble
    ws = ResearchStrategyWorkspace(tmp_path)
    plan = ws.schedule(dict(payload, min_ic_ir=1e8, min_qualified_weight_bps=5000,
                            alpha_decay_action="invalidate")).to_dict()["data"]
    identity = plan["schedule_id"]
    tick = dict(schedule_id=identity, now=payload["now"])
    with patch.object(ws, "run", side_effect=AssertionError("prepared")):
        denied = ws.tick_schedule(tick).to_dict()
    assert denied["provenance"]["evidence_state"] == "JOINT_VOTE_BREACH"
    reopened = ResearchStrategyWorkspace(tmp_path)
    assert reopened.tick_schedule(tick).to_dict() == denied
    stop = reopened.schedule_recovery({"schedule_id": identity}).to_dict()["data"]["preparation_stop"]
    assert stop["vote_quality"]["qualified_fraction"] == "0" and stop["prepared_orders"] == 0
    assert ws.load_invalidation(stop["invalidation_id"])["reason"] == "ALPHA_DECAY"
    with sqlite3.connect(ws._path("schedules/"+identity+".sqlite")) as db:
        record = loads(db.execute("SELECT evidence FROM preparation_stop").fetchone()[0])
        record["stop"]["vote_quality"]["qualified_share"] = False
        record["sha256"] = _hash(record["stop"])
        db.execute("UPDATE preparation_stop SET evidence=?", (dumps(record).encode(),))
    with pytest.raises(ValueError, match="vote evidence"):
        reopened.load_schedule_state(identity)


def test_restart_will_not_accept_a_rehashed_tick_without_dispatch_and_vote_binding(tmp_path, ensemble):
    _, payload = ensemble
    ws = ResearchStrategyWorkspace(tmp_path)
    plan = ws.schedule(dict(payload, min_ic_ir=0., min_qualified_weight_bps=9000)).to_dict()["data"]
    identity = plan["schedule_id"]
    tick = ws.tick_schedule(dict(schedule_id=identity, now=payload["now"])).to_dict()["data"]
    restarted = ResearchStrategyWorkspace(tmp_path)
    for change in ({"cycle_id": "0"*64}, {"strategy_id": "0"*64}, {"next_due": tick["as_of"]},
                   {"trading_approved": True}, {"vote_quality": None}):
        body = {**tick, **change}
        del body["tick_id"]
        if body["vote_quality"] is None:
            del body["vote_quality"]
        forged = _hash(body)
        ws._path("schedule-ticks/"+forged+".json").write_text(dumps(dict(body, tick_id=forged)))
        with sqlite3.connect(ws._path("schedules/"+identity+".sqlite")) as db:
            pointer = loads(db.execute("SELECT pointer FROM progress").fetchone()[0])["pointer"]
            pointer.update(last_tick_id=forged, next_due=body["next_due"])
            db.execute("UPDATE progress SET pointer=?", (dumps(dict(pointer=pointer, sha256=_hash(pointer))).encode(),))
            db.execute("UPDATE completed_ticks SET tick_id=?", (forged,))
        with pytest.raises(ValueError, match="schedule receipt|tick vote"):
            restarted.load_schedule_state(identity)


def test_pinned_dispatch_chain_survives_two_restarts(tmp_path, ensemble):
    from datetime import datetime, timedelta

    _, payload = ensemble
    ws = ResearchStrategyWorkspace(tmp_path)
    plan = ws.schedule(dict(payload, request=dict(payload["request"], fill=True), max_ticks=2, min_ic_ir=0., min_qualified_weight_bps=1)).to_dict()["data"]
    at = datetime.fromisoformat(payload["now"])
    identity = plan["schedule_id"]
    first = ws.tick_schedule(dict(schedule_id=identity, now=at.isoformat())).to_dict()["data"]
    later = ResearchStrategyWorkspace(tmp_path)
    response = later.tick_schedule(dict(schedule_id=identity, now=(at+timedelta(seconds=60)).isoformat())).to_dict()
    assert response["state"] == "AVAILABLE", response
    assert response["data"]["previous_size_id"] == first["size_id"]
    assert ResearchStrategyWorkspace(tmp_path).load_schedule_state(identity)["ticks_completed"] == 2
