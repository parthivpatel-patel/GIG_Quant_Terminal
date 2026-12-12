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
