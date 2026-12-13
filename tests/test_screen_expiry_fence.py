"""Exact screen lifetime and freshness at sizing, allocation and first preparation."""
import sqlite3

import pandas as pd
import pytest

from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.research_strategy import ResearchStrategyWorkspace
from test_persisted_flow_http import allocation_request, seed_flow


@pytest.fixture
def setup(tmp_path):
    data = seed_flow(tmp_path)
    dataset = PersistedDatasetWorkspace(tmp_path).build(data).to_dict()["data"]
    ws = ResearchStrategyWorkspace(tmp_path)
    signal = ws.screens.signals.run_from_dataset({"dataset_id": dataset["dataset_id"],
        "mode": "market_neutral_momentum", "now": data["as_of"]}).to_dict()["data"]
    decision = pd.Timestamp(data["as_of"])
    age = int((decision - pd.Timestamp(signal["signal_as_of"])).total_seconds())
    screen = ws.screens.run({"signal_id": signal["signal_id"], "now": decision.isoformat(),
                             "buy_threshold": 0., "sell_threshold": -.01, "ttl_seconds": age + 60}).to_dict()["data"]
    params = allocation_request("", data["as_of"])
    del params["run_id"]
    params["screen_id"] = screen["screen_id"]
    return ws, decision, screen, params


def test_screen_expires_one_nanosecond_after_inclusive_limit(setup):
    ws, decision, screen, params = setup
    edge = decision + pd.Timedelta(seconds=60)
    late = edge + pd.Timedelta(1, unit="ns")
    size = {"screen_id": screen["screen_id"], "portfolio_notional": "100000", "max_name_notional": "5000",
            "lot_size": 1, "max_age_seconds": params["max_age_seconds"]}
    for method, args in ((ws.size, size), (ws.allocations.build, params)):
        assert method({**args, "now": edge.isoformat()}).to_dict()["state"] == "AVAILABLE"
        assert method({**args, "now": late.isoformat()}).to_dict()["state"] == "UNAVAILABLE"
    invalidate = {"screen_id": screen["screen_id"], "reason": "SIGNAL_EXPIRED"}
    with pytest.raises(ValueError):
        ws.invalidate({**invalidate, "now": edge.isoformat()})
    assert ws.invalidate({**invalidate, "now": late.isoformat()}).to_dict()["state"] == "AVAILABLE"
    assert ws.screens.load(screen["screen_id"])["usable_for_portfolio"]


@pytest.mark.parametrize("reason", ["expiry", "manual", "stale"])
def test_first_preparation_revalidates_evidence_even_without_size_id(setup, tmp_path, reason):
    ws, decision, screen, params = setup
    if reason == "stale":
        params["max_age_seconds"] = int((decision - pd.Timestamp(screen["signal_as_of"])).total_seconds())
    plan = ws.allocations.build(params).to_dict()["data"]
    if reason == "manual":
        ws.invalidate({"screen_id": screen["screen_id"], "reason": "MANUAL", "now": decision.isoformat()})
    delta = pd.Timedelta(seconds=60, microseconds=1) if reason == "expiry" else pd.Timedelta(microseconds=1)
    result = ws.allocations.prepare({"allocation_id": plan["allocation_id"], "now": (decision + delta).isoformat()})
    assert result.to_dict()["state"] == "UNAVAILABLE"
    path = tmp_path / "execution-engine/oms.sqlite"
    if path.exists():
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0


def test_committed_preparation_replays_after_expiry_without_new_orders(setup):
    ws, decision, _, params = setup
    plan = ws.allocations.build(params).to_dict()["data"]
    request = {"allocation_id": plan["allocation_id"], "now": decision.isoformat()}
    first = ws.allocations.prepare(request).to_dict()
    assert first["state"] == "AVAILABLE" and first["data"]["prepared_client_ids"]
    later = (decision + pd.Timedelta(minutes=10)).isoformat()
    assert ws.allocations.prepare({**request, "now": later}).to_dict() == first


def test_ttl_and_screen_availability_reject_coercion_and_lookahead(setup):
    ws, decision, screen, _ = setup
    for value in (True, 0, 1.1, "10", [], 2**63):
        with pytest.raises(ValueError):
            ws.screens.run({"signal_id": screen["signal_id"], "ttl_seconds": value})
    with pytest.raises(ValueError):
        ws.screens.run({"signal_id": screen["signal_id"], "ttl_seconds": 5,
                        "now": (decision - pd.Timedelta(1, unit="ns")).isoformat()})


def test_invalidated_preparation_cannot_dispatch_after_restart(setup, tmp_path):
    ws, decision, screen, params = setup
    now = decision.isoformat()
    plan = ws.allocations.build(params).to_dict()["data"]
    ws.allocations.prepare({"allocation_id": plan["allocation_id"], "now": now})
    ws.invalidate({"screen_id": screen["screen_id"], "reason": "MANUAL", "now": now})
    after = ResearchStrategyWorkspace(tmp_path)
    with pytest.raises(ValueError, match="no longer eligible"):
        after.execution.run({"operation": "dispatch", "now": now})
    status = after.execution.run({"operation": "status", "now": now}).to_dict()["data"]
    assert all(row["state"] == "READY" and row["attempts"] == 0 for row in status["outbox"])
    assert not status["positions"]


def test_strategy_never_dispatches_unrelated_concurrent_order(setup, monkeypatch):
    ws, decision, _, params = setup
    prepare = ws.allocations.prepare
    def concurrent(payload):
        contract = prepare(payload)
        now = decision.isoformat()
        ws.execution.run({"operation": "prepare", "now": now, "client_id": "other-study",
                          "symbol": "US:OTHER", "side": "buy", "quantity": "1", "reference_price": "1",
                          "price_asof": now, "max_notional": "2", "max_position_quantity": "2"})
        return contract
    monkeypatch.setattr(ws.allocations, "prepare", concurrent)
    result = ws.run({**params, "fill": True}).to_dict()
    assert result["state"] == "AVAILABLE" and result["data"]["fills"]
    status = ws.execution.run({"operation": "status", "now": decision.isoformat()}).to_dict()["data"]
    other, = [row for row in status["outbox"] if row["client_id"] == "other-study"]
    assert other["state"] == "READY" and other["attempts"] == 0


def test_dispatch_rechecks_shorter_score_lifetime_and_protects_receipt(setup, tmp_path):
    ws, decision, screen, params = setup
    now = decision.isoformat()
    params["max_age_seconds"] = int((decision - pd.Timestamp(screen["signal_as_of"])).total_seconds())
    plan = ws.allocations.build(params).to_dict()["data"]
    request = {"allocation_id": plan["allocation_id"], "now": now}
    prepared = ws.allocations.prepare(request).to_dict()["data"]
    with pytest.raises(ValueError, match="no longer eligible"):
        ws.execution.run({**request, "operation": "dispatch", "now": (decision+pd.Timedelta(microseconds=1)).isoformat()})
    with sqlite3.connect(tmp_path / "execution-engine/oms.sqlite") as db:
        db.execute("DELETE FROM allocation_preparations")
    with pytest.raises(ValueError, match="receipt"):
        ws.execution.run({"operation": "dispatch", "now": now})
    client = prepared["prepared_client_ids"][0]
    # Claim rejection must leave cancellation of an unsent intent available.
    result = ws.execution.run({"operation": "cancel", "now": now, "client_id": client}).to_dict()
    assert result["data"]["operation_result"]["state"] == "CANCELLED"


def test_ready_wire_cannot_change_even_with_a_recomputed_hash(setup, tmp_path):
    import hashlib
    import json

    ws, decision, _, params = setup
    now = decision.isoformat()
    plan = ws.allocations.build(params).to_dict()["data"]
    ws.allocations.prepare({"allocation_id": plan["allocation_id"], "now": now})
    with sqlite3.connect(tmp_path / "execution-engine/oms.sqlite") as db:
        for identity, payload in db.execute("SELECT identity,payload FROM transport_outbox").fetchall():
            altered = json.dumps({**json.loads(payload), "quantity": "3.25"}, sort_keys=True, separators=(",", ":"))
            db.execute("UPDATE transport_outbox SET payload=?,intent_hash=? WHERE identity=?",
                       (altered, hashlib.sha256(altered.encode()).hexdigest(), identity))
    with pytest.raises(ValueError, match="differs from approved order"):
        ws.execution.run({"operation": "dispatch", "now": now})
    status = ws.execution.run({"operation": "status", "now": now}).to_dict()["data"]
    assert all(row["attempts"] == 0 for row in status["outbox"])


def test_every_prepared_row_checked_before_any_transport(setup, tmp_path):
    ws, decision, _, params = setup
    now = decision.isoformat()
    plan = ws.allocations.build(params).to_dict()["data"]
    request = {"allocation_id": plan["allocation_id"], "now": now}
    clients = ws.allocations.prepare(request).to_dict()["data"]["prepared_client_ids"]
    assert len(clients) == 2
    with sqlite3.connect(tmp_path / "execution-engine/oms.sqlite") as db:
        db.execute("UPDATE orders SET symbol='OTHER' WHERE client_id=?", (clients[1],))
    with pytest.raises(ValueError, match="differs from the saved allocation"):
        ws.execution.run({"operation": "dispatch", **request})
    status = ws.execution.run({"operation": "status", "now": now}).to_dict()["data"]
    assert all(row["attempts"] == 0 for row in status["outbox"])


def _round_trip(ws, now, tag):
    for side, px in (("buy", "100"), ("sell", "99")):
        client = side+tag
        ws.execution.run({"operation": "prepare", "now": now, "client_id": client, "symbol": "US:AAA",
                          "side": side, "quantity": "1", "reference_price": px, "price_asof": now,
                          "max_notional": "120", "max_position_quantity": "2"})
        ws.execution.run({"operation": "dispatch", "now": now})
        ws.execution.run({"operation": "fill", "client_id": client, "quantity": "1", "price": px,
                          "fee": "1", "now": now})


def test_flat_round_trip_expenses_fence_stale_plan_across_restart(setup, tmp_path):
    ws, decision, _, params = setup
    now = decision.isoformat()
    _round_trip(ws, now, "first")
    old = ws.allocations.build(params).to_dict()["data"]
    assert old["metrics"]["cash"] == "99997" and old["prior_positions"] == {"US:AAA": "0"}
    _round_trip(ws, now, "second")
    restarted = ResearchStrategyWorkspace(tmp_path)
    assert restarted.allocations._positions() == ({"US:AAA": 0}, False)
    with pytest.raises(ValueError, match="execution history changed"):
        restarted.allocations.prepare({"allocation_id": old["allocation_id"], "now": now})
    with sqlite3.connect(tmp_path / "execution-engine/oms.sqlite") as db:
        assert db.execute("SELECT COUNT(*) FROM allocation_preparations").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 4
    fresh = restarted.allocations.build(params).to_dict()["data"]
    assert fresh["metrics"]["cash"] == "99994"
    assert old["prior_executions_sha256"] != fresh["prior_executions_sha256"]
    assert restarted.allocations.prepare({"allocation_id": fresh["allocation_id"], "now": now}).to_dict()["state"] == "AVAILABLE"


@pytest.mark.parametrize("fee", ["0", "0.01"])
def test_only_fixed_mark_partial_fill_can_continue_split_dispatch(setup, tmp_path, fee):
    ws, decision, _, params = setup
    now = decision.isoformat()
    plan = ws.allocations.build(params).to_dict()["data"]
    request = {"allocation_id": plan["allocation_id"], "now": now}
    receipt = ws.allocations.prepare(request).to_dict()
    clients = receipt["data"]["prepared_client_ids"]
    # Simultaneous intents are dispatched by outbox identity, independent of
    # allocation row order. Identify the actual acknowledgement before filling.
    first = ws.execution.run({"operation": "dispatch", "limit": 1, **request}).to_dict()["data"]
    acknowledged, = [row["client_id"] for row in first["rows"] if row["state"] == "ACKNOWLEDGED"]
    waiting, = [row["client_id"] for row in first["outbox"] if row["state"] == "READY" and not row["attempts"]]
    assert {acknowledged, waiting} == set(clients)
    leg = plan["rows"][clients.index(acknowledged)]
    ws.execution.run({"operation": "fill", "client_id": acknowledged, "quantity": "1",
                      "price": leg["reference_price"], "fee": fee, "now": now})
    restarted = ResearchStrategyWorkspace(tmp_path)
    assert restarted.allocations.prepare(request).to_dict() == receipt
    if fee != "0":
        with pytest.raises(ValueError, match="fixed-mark cash"):
            restarted.execution.run({"operation": "dispatch", "now": now})
    else:
        restarted.execution.run({"operation": "dispatch", **request})
    after = restarted.execution.run({"operation": "status", "now": now}).to_dict()["data"]
    second, = [item for item in after["outbox"] if item["client_id"] == waiting]
    assert second["attempts"] == (1 if fee == "0" else 0)


def test_sizing_rejects_lossy_inputs_before_discovery_or_schedule_registration(setup, tmp_path, monkeypatch):
    ws, decision, screen, params = setup
    now = decision.isoformat()
    sizing = dict(now=now, portfolio_notional="100000", max_name_notional="5000",
                  lot_size="1", max_age_seconds=params["max_age_seconds"])
    request = {**sizing, "screen_id": screen["screen_id"]}
    size = ws.size(request).to_dict()["data"]
    assert size["request"]["lot_size"] == 1
    assert ws.size({**request, "lot_size": 1}).to_dict()["data"] == size
    cycle = {**params, **sizing, "dataset_id": screen["dataset_id"]}
    del cycle["screen_id"]
    watch = {**sizing, "signal_ids": [screen["signal_id"]]}
    for name in ("monitor", "discover"):
        monkeypatch.setattr(ws.screens, name, lambda *_: pytest.fail("unexpected discovery"))
    before = set(tmp_path.rglob("*"))
    for invalid in ({"lot_size": 1.9}, {"lot_size": True}, {"lot_size": "1e3"},
                    {"lot_size": 2**63}, {"max_age_seconds": False}, {"max_age_seconds": -0.1},
                    {"max_age_seconds": 366 * 86400 + 1}, {"max_adv_participation": ".02"},
                    {"regime_short_bars": 5.2, "regime_long_bars": 10},
                    {"regime_short_bars": 5, "regime_long_bars": 10.1},
                    {"max_adv_participation": ".02", "adv_lookback_bars": 5.2}):
        with pytest.raises(ValueError):
            ws.size({**request, **invalid})
        for action, payload in (("watch", watch), ("cycle", cycle)):
            with pytest.raises(ValueError):
                getattr(ws, action)({**payload, **invalid})
            scheduled = {**payload, **invalid}
            del scheduled["now"]
            with pytest.raises(ValueError):
                ws.schedule(dict(now=now, request=scheduled, action=action, cadence_seconds=60))
    with pytest.raises(ValueError, match="adv_lookback_bars"):
        ws.estimate_cost(dict(now=now, size_id=size["size_id"], adv_lookback_bars=5.5))
    assert set(tmp_path.rglob("*")) == before
