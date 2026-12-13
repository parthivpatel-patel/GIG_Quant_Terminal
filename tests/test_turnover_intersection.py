"""Turnover is a joint limit, never permission to reintroduce blocked holdings."""
from decimal import Decimal
from fractions import Fraction

import pytest

import test_screen_expiry_fence as fixtures
from gig.portfolio.turnover import allocation_eligible, constrain_targets
from gig.service.research_strategy import ResearchStrategyWorkspace

setup = fixtures.setup


def _row(symbol, target, side="buy", price="1"):
    return dict(instrument_id=symbol, target_notional=target, side=side, reference_price=price)


def test_exits_and_sign_reversals_consume_budget_before_increases():
    old = [_row("exit", "10"), _row("reduce", "25"), _row("flip", "5"), _row("grow", "5")]
    wanted = [_row("reduce", "15"), _row("flip", "8", "sell"), _row("grow", "17")]
    # First $25 is mandatory. Half of the $20 in increases fits in the remaining $10.
    result = constrain_targets(wanted, old, Decimal(100), 1, Decimal(".175"))
    assert result is not None
    rows, used, applied = result
    assert applied and used == Decimal(".175")
    assert [(r["instrument_id"], r["target_notional"], r["side"]) for r in rows] == [
        ("reduce", "15", "buy"), ("flip", "4", "sell"), ("grow", "11", "buy")]
    assert constrain_targets(wanted, old, Decimal(100), 1, Decimal(".1249999999999999999999999999")) is None
    assert not allocation_eligible({"request": {"size_turnover_cap_applied": True}})


def test_sub_lot_removal_cannot_push_realized_target_turnover_above_budget():
    old = [_row("A", "2"), _row("B", "10")]
    wanted = [_row("A", "10", price="8"), _row("B", "11")]
    assert constrain_targets(wanted, old, Decimal(100), 1, Decimal(".005")) is None


@pytest.mark.parametrize("limit", [
    {"max_name_notional": "1000"}, {"max_gross_exposure": ".05"},
    {"max_adv_participation": ".005", "adv_lookback_bars": 10}])
def test_infeasible_turnover_never_saves_a_cap_breach(setup, tmp_path, limit):
    ws, decision, screen, params = setup
    request = dict(screen_id=screen["screen_id"], now=decision.isoformat(), lot_size=1,
                   portfolio_notional="100000", max_name_notional="20000",
                   max_age_seconds=params["max_age_seconds"])
    old = ws.size(request).to_dict()["data"]
    assert len(old["rows"]) == 2
    assert all(Decimal(r["target_notional"]) == 20000 for r in old["rows"])
    before = set(ws._path("sizes").iterdir())
    for instance in (ws, ResearchStrategyWorkspace(tmp_path)):
        result = instance.size({**request, **limit, "previous_size_id": old["size_id"],
                                "max_size_turnover": ".001"}).to_dict()
        assert result["state"] == "UNAVAILABLE" and result["data"] is None
        assert result["provenance"]["evidence_state"] == "TURNOVER_CONSTRAINT_CONFLICT"
        assert set(ws._path("sizes").iterdir()) == before


def test_restarting_from_feasible_lower_targets_preserves_turnover_and_caps(setup, tmp_path):
    ws, decision, screen, params = setup
    request = dict(screen_id=screen["screen_id"], now=decision.isoformat(), lot_size="1",
                   portfolio_notional="100000", max_name_notional="1000",
                   max_age_seconds=params["max_age_seconds"])
    old = ws.size(request).to_dict()["data"]
    update = {**request, "previous_size_id": old["size_id"], "max_size_turnover": ".001",
              "max_name_notional": "20000", "max_gross_exposure": ".04"}
    current = ws.size(update).to_dict()["data"]
    assert current["request"]["size_turnover_cap_applied"] and allocation_eligible(current)
    assert [Fraction(r["target_notional"]) for r in current["rows"]] == [1100, 1100]
    restarted = ResearchStrategyWorkspace(tmp_path)
    assert restarted.load_size(current["size_id"]) == {k: v for k, v in current.items() if k != "title"}
    assert restarted.size(update).to_dict()["data"] == current


def test_legacy_unbounded_blend_can_be_read_but_cannot_prepare_orders(setup, monkeypatch):
    ws, decision, screen, params = setup
    request = dict(screen_id=screen["screen_id"], now=decision.isoformat(), lot_size=1,
                   portfolio_notional="100000", max_name_notional="10000",
                   max_age_seconds=params["max_age_seconds"])
    size = ws.size(request).to_dict()["data"]
    payload = {**params, "size_id": size["size_id"]}
    plan = ws.allocations.build(payload).to_dict()
    assert plan["state"] == "AVAILABLE"
    older = {**size, "request": {**size["request"], "size_turnover_cap_applied": True}}
    monkeypatch.setattr(ResearchStrategyWorkspace, "load_size", lambda *_: older)
    assert ws.allocations.build(payload).to_dict()["state"] == "UNAVAILABLE"
    prepared = ws.allocations.prepare({"now": decision.isoformat(),
                                       "allocation_id": plan["data"]["allocation_id"]})
    assert prepared.to_dict()["state"] == "UNAVAILABLE"


def test_skip_cannot_reinstate_an_outsize_prior_book_after_restart(setup, tmp_path):
    ws, decision, screen, params = setup
    now = decision.isoformat()
    request = dict(screen_id=screen["screen_id"], now=now, lot_size=1, portfolio_notional="100000",
                   max_name_notional="20000", max_age_seconds=params["max_age_seconds"])
    old = ws.size(request).to_dict()["data"]
    smaller = ws.size({**request, "max_name_notional": "1000",
                       "previous_size_id": old["size_id"]}).to_dict()["data"]
    skip = ws.cost_rebalance(dict(size_id=smaller["size_id"], previous_size_id=old["size_id"],
                                  now=now, mode="SKIP_BELOW_COST", min_trade_notional="1000000")).to_dict()["data"]
    assert all(row["action"] == "SKIP" and Decimal(row["target_notional"]) == 20000 for row in skip["rows"])
    before = set(ws._path("sizes").iterdir())
    for instance in (ws, ResearchStrategyWorkspace(tmp_path)):
        result = instance.size_from_rebalance(dict(now=now, rebalance_id=skip["rebalance_id"])).to_dict()
        assert result["state"] == "UNAVAILABLE" and result["data"] is None
        assert result["provenance"]["evidence_state"] == "REBALANCE_SOURCE_CONFLICT"
        assert set(ws._path("sizes").iterdir()) == before


def test_rebalanced_lots_preserve_parent_price_side_and_quantity(setup, monkeypatch):
    ws, decision, screen, params = setup
    now = decision.isoformat()
    size = ws.size(dict(screen_id=screen["screen_id"], now=now, lot_size=1, portfolio_notional="100000",
                        max_name_notional="20000", max_age_seconds=params["max_age_seconds"])).to_dict()["data"]
    book = ws.cost_rebalance(dict(size_id=size["size_id"], now=now, mode="SKIP_BELOW_COST",
                                  min_trade_notional="1")).to_dict()["data"]
    payload = dict(now=now, rebalance_id=book["rebalance_id"])
    good = ws.size_from_rebalance(payload).to_dict()["data"]
    assert allocation_eligible(good) and good["request"]["source_guard"] == "SUBSET_OF_SCREENED_LOTS_V1"
    first, *others = book["rows"]
    for change in (dict(instrument_id="absent"), dict(side="sell" if first["side"] == "buy" else "buy"),
                   dict(reference_price="1"), dict(target_notional="20001"), dict(instrument_id=others[0]["instrument_id"])):
        proposal = {**book, "rows": [{**first, **change}, *others]}
        monkeypatch.setattr(ws, "load_rebalance", lambda _, proposal=proposal: proposal)
        assert ws.size_from_rebalance(payload).to_dict()["state"] == "UNAVAILABLE"


def test_exact_aggregate_ceiling_and_replay_ignore_external_decimal_context(setup, tmp_path):
    from decimal import ROUND_UP, Inexact, localcontext

    ws, decision, screen, params = setup
    req = dict(screen_id=screen["screen_id"], now=decision.isoformat(), portfolio_notional="123456.789",
               max_name_notional="10000.03", lot_size=1, max_age_seconds=params["max_age_seconds"],
               max_gross_exposure=".01234567")
    first = ws.size(req).to_dict()["data"]
    gross = sum(Fraction(r["target_notional"]) for r in first["rows"])
    assert gross == Fraction("123456.789") * Fraction("0.01234567")
    cost = dict(size_id=first["size_id"], now=decision.isoformat(), adv_lookback_bars=5)
    original = ws.estimate_cost(cost).to_dict()
    assert original["state"] == "AVAILABLE"
    with localcontext() as context:
        context.prec = 6
        context.rounding = ROUND_UP
        context.traps[Inexact] = True
        restarted = ResearchStrategyWorkspace(tmp_path)
        assert restarted.size(req).to_dict()["data"] == first
        assert restarted.estimate_cost(cost).to_dict() == original
        assert context.prec == 6 and context.traps[Inexact]


@pytest.mark.parametrize("value", ["NaN", "sNaN", "Infinity", "1e-999999", "1e999999", "2"*65, True])
def test_unrepresentable_policy_fails_before_loading_evidence(tmp_path, value):
    ws = ResearchStrategyWorkspace(tmp_path)
    with pytest.raises(ValueError, match="portfolio_notional"):
        ws.size(dict(screen_id="0"*64, now="2026-03-22T00:00:00Z", portfolio_notional=value,
                     lot_size=1, max_name_notional="2000"))
    assert not ws._path("sizes").exists()
