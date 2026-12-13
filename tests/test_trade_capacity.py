"""Executable liquidity remains unknown. Budget only modeled bar participation."""
from unittest.mock import patch

import pytest

from gig.risk.trade_capacity import assess_changes, capacity_limits
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.research_strategy import ResearchStrategyWorkspace
from test_partial_fills import scheduled_book

TERMS = {"bars": 10, "participation_bps": 1000, "volume_retained_bps": 8000}


def test_charge_reversal_and_exit_under_terminal_halt_or_changed_source(tmp_path):
    plan = scheduled_book(tmp_path)
    data = PersistedDatasetWorkspace(tmp_path).load(plan["request"]["dataset_id"])
    bar = data["panel_rows"][-1]
    symbol = bar["instrument_id"]
    marks = {symbol: dict(source_sha256=bar["source_sha256"], price=str(bar["raw_close"]),
                          as_of=bar["event_timestamp"])}
    order = dict(instrument_id=symbol, prior_quantity="70", target_quantity="-70", quantity="140")

    def report():
        return assess_changes(data, plan["now"], marks, [order], TERMS)

    assert not report()["within_limit"]
    limit = report()["rows"][0]["max_units"]
    assert 70 < limit < 140
    order.update(target_quantity="0", quantity="70")
    assert report()["within_limit"]
    bar["volume"] = 0
    assert report()["rows"][0]["max_units"] == 0
    bar["source_sha256"] = "f" * 64
    assert report() is None


@pytest.mark.parametrize(("change", "reason"), [
    ({"volume_retained_bps": 100}, "TRADE_CAPACITY_BREACH"),
    ({"bars": 252}, "TRADE_CAPACITY_UNKNOWN")])
def test_schedule_stops_before_oms_and_preserves_capacity_reason(tmp_path, change, reason):
    plan = scheduled_book(tmp_path)
    del plan["max_ex_ante_vol"]
    plan["request"]["trade_capacity"] = {**TERMS, **change}
    ws = ResearchStrategyWorkspace(tmp_path)
    identity = ws.schedule(plan).to_dict()["data"]["schedule_id"]
    tick = {"schedule_id": identity, "now": plan["now"]}
    with patch.object(ws.allocations, "prepare", side_effect=AssertionError("no preparation")):
        result = ws.tick_schedule(tick).to_dict()
    assert result["provenance"]["evidence_state"] == reason
    recovery = ResearchStrategyWorkspace(tmp_path).schedule_recovery({"schedule_id": identity}).to_dict()["data"]
    assert recovery["schedule_state"] == "STOPPED_BY_RISK_POLICY"
    assert recovery["preparation_stop"]["prepared_orders"] == 0
    assert recovery["preparation_stop"]["reason"] == reason
    assert not (tmp_path / "execution-engine/oms.sqlite").exists()


def test_cycle_replays_same_capacity_report_after_simulated_fills(tmp_path):
    plan = scheduled_book(tmp_path)
    ws = ResearchStrategyWorkspace(tmp_path)
    result = ws.cycle(dict(plan["request"], now=plan["now"], trade_capacity=TERMS)).to_dict()
    assert result["state"] == "AVAILABLE", result
    cycle = result["data"]
    saved = ResearchStrategyWorkspace(tmp_path)
    report = saved.load_cycle(cycle["cycle_id"])["trade_capacity"]
    assert report == saved.allocations.load(cycle["allocation_id"])["risk"]["trade_capacity"]
    assert len(cycle["fills"]) == len(report["rows"]) == 2
    assert report["within_limit"] and not report["trading_approved"]
    assert not report["executable_liquidity_observed"]


@pytest.mark.parametrize("bad", [{"bars": True}, {"participation_bps": 1001},
                                  {"volume_retained_bps": 0}, {"broker": True}])
def test_reject_invalid_controls(bad):
    with pytest.raises(ValueError):
        capacity_limits({**TERMS, **bad})
