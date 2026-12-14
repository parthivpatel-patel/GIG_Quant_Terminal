"""Latest local order evidence stays distinct from schedule commit and authorization."""
import sqlite3
from datetime import datetime
from decimal import Decimal, localcontext
from unittest.mock import patch

import pytest

from gig.execution.commitments import execution_gaps
from gig.execution.oms import TERMINAL, OfflineOMS
from gig.execution.outbox import ExecutionOutbox
from gig.service.research_strategy import ResearchStrategyWorkspace
from test_scheduled_ensemble import ensemble as panel_fixture

ensemble = panel_fixture


def test_gaps_under_low_precision_include_unknown_and_unfilled_buckets():
    def leg(state, done, side):
        return dict(client_id=state, symbol="TEST", side=side, quantity="3", filled=done, state=state,
                    submit_state="RESOLVED" if state in TERMINAL else "UNKNOWN" if state=="UNKNOWN" else "ACKNOWLEDGED",
                    updated_at="2026-01-01T00:00Z", risk={"reference_price": "100.100000000001"})

    orders = [leg("UNKNOWN", "0", "buy"), leg("CANCELLED", "1", "buy"),
              leg("PARTIALLY_FILLED", "2", "sell"), leg("FILLED", "3", "buy")]
    with localcontext() as ctx:
        ctx.prec = 3
        result = execution_gaps(orders, cash_before="4000", kill_switch=False)
    mark = Decimal("100.100000000001")
    for field, multiplier in dict(ordered=12, filled=6, pending=1, ambiguous=3, closed_unfilled=2).items():
        assert Decimal(result[field+"_usd"]) == multiplier*mark
    assert Decimal(result["cash_after_usd"]) == 4000-2*mark
    for state, done in [("ACKNOWLEDGED", "1"), ("FILLED", "0"), ("APPROVED", "3"),
                        ("PARTIALLY_FILLED", "0"), ("UNKNOWN_STATE", "0"), ("EXPIRED", "4")]:
        with pytest.raises(ValueError):
            execution_gaps([leg(state, done, "buy")], cash_before="1", kill_switch=True)


@pytest.mark.parametrize("fill", [False, True])
def test_recovery_tracks_commitments_without_writing_to_oms(tmp_path, ensemble, fill):
    _, payload = ensemble
    ws = ResearchStrategyWorkspace(tmp_path)
    identity = ws.schedule(dict(payload, request=dict(payload["request"], fill=fill))).to_dict()["data"]["schedule_id"]
    tick = ws.tick_schedule(dict(schedule_id=identity, now=payload["now"])).to_dict()["data"]
    cycle = ws.load_cycle(tick["cycle_id"])
    path = tmp_path / "execution-engine/oms.sqlite"

    def inspect():
        with patch.object(OfflineOMS, "__init__", side_effect=AssertionError("OMS writer created")):
            recovery = ResearchStrategyWorkspace(tmp_path).schedule_recovery(dict(schedule_id=identity)).to_dict()["data"]
        assert not recovery["oms_effects_reconciled"] and not recovery["trading_approved"]
        return recovery["last_cycle_commitments"]

    with OfflineOMS(path) as oms:
        snapshot = list(oms.connection.iterdump())
        view = inspect()
        assert view == inspect() and snapshot == list(oms.connection.iterdump())
        assert view["state"] == "AVAILABLE" and view["cycle_id"] == tick["cycle_id"]
        assert Decimal(view["ordered_usd"]) > 0
        assert Decimal(view["filled_usd" if fill else "pending_usd"]) == Decimal(view["ordered_usd"])
        assert not view["kill_switch"] and not view["broker_connected"]
        at = datetime.fromisoformat(payload["now"])
        oms.set_kill_switch(True, now=at)
        if not fill:
            for key in cycle["prepared_client_ids"]:
                ExecutionOutbox(oms).request_cancel(key, now=at)
            assert Decimal(inspect()["closed_unfilled_usd"]) == Decimal(view["ordered_usd"])
        assert inspect()["kill_switch"]
    with sqlite3.connect(path) as db:
        db.execute("UPDATE orders SET filled='999999'")
    denied = inspect()
    assert denied["state"] == "UNKNOWN" and "filled_usd" not in denied
    path.rename(path.with_suffix(".saved"))
    assert inspect()["state"] == "UNAVAILABLE" and not path.exists()


@pytest.mark.parametrize("side,prior,target", [("sell", "1", "-90"), ("buy", "-90", "1")])
def test_reversal_conserves_quantity_and_bound_for_both_orders(side, prior, target):
    from gig.service.allocation_workspace import _execution_legs

    row = dict(instrument_id="X", side=side, prior_quantity=prior, target_quantity=target, quantity="91",
               reference_price="99.33", max_position_quantity="90", weight=.05)
    doc = {"prior_positions": {"X": prior}, "rows": [row]}
    legs = _execution_legs(doc)
    assert sum(Decimal(leg["quantity"]) for leg in legs) == 91
    assert doc["rows"] == [row] and row["quantity"] == "91"
    assert all(leg["max_position_quantity"] == "90" and leg["side"] == side for leg in legs)
    for order in (legs, legs[::-1]):
        position = Decimal(prior)
        for leg in order:
            position += Decimal(leg["quantity"]) * (1 if side == "buy" else -1)
            assert abs(position) <= 90
        assert position == Decimal(target)
    for bad in [dict(max_position_quantity="89"), dict(target_quantity="0"),
                dict(quantity="92"), dict(side="buy" if side=="sell" else "sell")]:
        with pytest.raises(ValueError):
            _execution_legs({**doc, "rows": [{**row, **bad}]})


def test_reversal_atomic_rollback_and_restarted_fill_reconciliation(tmp_path, ensemble):
    _, payload = ensemble
    ws = ResearchStrategyWorkspace(tmp_path)
    at = payload["now"]
    # A long lot on each name ensures one target crosses zero.
    request = dict(payload["request"], now=at, fill=True)
    for symbol in ("US:AAA", "US:BBB"):
        key = "seed-" + symbol
        for op in (dict(operation="prepare", client_id=key, symbol=symbol, side="buy", quantity="1",
                        reference_price="100", price_asof=at, max_notional="100", max_position_quantity="1"),
                   dict(operation="dispatch"),
                   dict(operation="fill", client_id=key, price="100", quantity="1", fee="0")):
            response = ws.execution.run(dict(op, now=at)).to_dict()
            assert response["state"] == "AVAILABLE", response
    original = ExecutionOutbox.admit_order
    calls = []

    def interruption(outbox, *args, **kwargs):
        calls.append(args[0])
        if len(calls) == 3:
            raise RuntimeError("simulated interruption")
        return original(outbox, *args, **kwargs)

    path = tmp_path / "execution-engine/oms.sqlite"
    with patch.object(ExecutionOutbox, "admit_order", interruption), pytest.raises(RuntimeError, match="interruption"):
        ws.cycle(request)
    with sqlite3.connect(path) as db:
        for table in ("orders", "transport_outbox"):
            assert db.execute("SELECT COUNT(*) FROM "+table).fetchone() == (2,)
        assert db.execute("SELECT COUNT(*) FROM allocation_preparations").fetchone() == (0,)
    cycle = ResearchStrategyWorkspace(tmp_path).cycle(request).to_dict()["data"]
    assert cycle["prepared_client_ids"] == calls and len(cycle["fills"]) == 3
    inspected = ws.allocations.inspect_commitments(cycle)
    assert inspected["state"] == "AVAILABLE" and inspected["ordered_usd"] == inspected["filled_usd"]
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM executions").fetchone() == (5,)
