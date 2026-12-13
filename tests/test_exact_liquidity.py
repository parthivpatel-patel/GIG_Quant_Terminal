"""The rendered participation estimate must never decide a funded risk breach."""
from decimal import localcontext

import pytest

from gig.execution.oms import OfflineOMS
from gig.service.funded_risk_workspace import FundedRiskWorkspace
from test_funded_accounting import NOW, funded_fill, reserve_request, seed_funded
from test_funded_risk import risk_request


def policy(volume, limit):
    return risk_request([], max_participation_rate=limit, liquidity={"A": {
        "as_of": NOW.isoformat(), "executed_volume": volume,
        "source_identity": "authored boundary", "kind": "EXECUTED_PRINTS"}})


def setup_book(root, *, held=True):
    book = seed_funded(root, "10000")
    if held:
        book.run(reserve_request("stock", "A", quantity="1", limit_price="100", fee_budget="0"))
        book.run({"operation": "dispatch", "now": NOW.isoformat()})
        funded_fill(book, "stock", "trade", quantity="1", price="100", fee="0")
    book.run({"operation": "mark", "now": NOW.isoformat(), "marks": risk_request([])["marks"], "max_age_seconds": 60})
    return book


def test_declared_decimal_limit_below_one_third_rejects_candidate_atomically(tmp_path):
    book = setup_book(tmp_path, held=False)
    saved = FundedRiskWorkspace(tmp_path).run(policy(3, .3333333333333333)).to_dict()
    assert saved["state"] == "AVAILABLE"
    with pytest.raises(ValueError, match="model-risk budgets"):
        book.run(reserve_request("edge", "A", quantity="1", limit_price="100", fee_budget="0"))
    with OfflineOMS(tmp_path/"funded-account/oms.sqlite") as oms:
        assert not oms.kill_switch
        assert oms.connection.execute("SELECT count(*) FROM orders").fetchone()[0] == 0


@pytest.mark.parametrize("volume,limit,breach", [
    (3, .3333333333333333, True), (3, .33333333333333337, False), (10, .1, False), (0, .1, True),
])
def test_breach_and_exact_equality_replay_after_restart(tmp_path, volume, limit, breach):
    setup_book(tmp_path)
    with localcontext() as ctx:
        ctx.prec = 7
        envelope = FundedRiskWorkspace(tmp_path).run(policy(volume, limit)).to_dict()
    assert envelope["state"] == ("ERROR" if breach else "AVAILABLE")
    risk = FundedRiskWorkspace(tmp_path)
    identity = envelope["provenance"]["model_identity"]
    document = risk.load(identity)
    assert ("liquidity:A" in document["violations"]) == breach
    assert risk.replay({"report_id": identity}).to_dict() == envelope
    with OfflineOMS(tmp_path/"funded-account/oms.sqlite") as oms:
        assert bool(oms.kill_switch) == breach


def test_partial_buys_sells_and_extreme_denominators_in_exact_evidence(tmp_path):
    from fractions import Fraction

    from gig.service.funded_risk_workspace import _exposure_bounds

    endpoints = _exposure_bounds({"effective_positions": {"A": "0.1"}}, [
        {"symbol": "A", "quantity": "1.2", "filled": "1", "side": "buy"},
        {"symbol": "A", "quantity": "0.1", "filled": "0", "side": "sell"},
    ])
    assert endpoints == {"A": Fraction(3, 10)}
    setup_book(tmp_path)
    ws = FundedRiskWorkspace(tmp_path)
    report = ws.run(policy(5e-324, .5)).to_dict()
    assert report["state"] == "ERROR"
    row = ws.load(report["provenance"]["model_identity"])["liquidity"][0]
    assert row["participation"] is None and row["limit_exceeded_or_unknown"]
    assert Fraction(row["participation_exact"]) == 1 / Fraction("5e-324")


def test_injected_failure_after_exact_breach_does_not_publish_or_set_kill(tmp_path):
    setup_book(tmp_path)

    def crash(at):
        if at == "risk_controls_applied":
            raise OSError("injected")

    with pytest.raises(OSError, match="injected"):
        FundedRiskWorkspace(tmp_path, fault_hook=crash).run(policy(3, .3333333333333333))
    with OfflineOMS(tmp_path/"funded-account/oms.sqlite") as oms:
        assert not oms.kill_switch
        if oms.connection.execute("SELECT 1 FROM sqlite_master WHERE name='funded_risk_reports'").fetchone():
            assert oms.connection.execute("SELECT COUNT(*) FROM funded_risk_reports").fetchone()[0] == 0
    saved = FundedRiskWorkspace(tmp_path).run(policy(3, .3333333333333333)).to_dict()
    assert saved["state"] == "ERROR"


def test_no_limit_with_unrepresentable_display_ratio_retains_unknown(tmp_path):
    setup_book(tmp_path)
    query = policy(5e-324, .1)
    del query["max_participation_rate"]
    result = FundedRiskWorkspace(tmp_path).run(query).to_dict()
    assert result["state"] == "AVAILABLE" and result["data"]["liquidity"][0]["state"] == "UNKNOWN"
    assert result["data"]["liquidity"][0]["participation"] is None
