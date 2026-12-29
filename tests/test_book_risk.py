"""The book risk view: loss, drivers, exit time and the smallest cut that meets the limits."""
from __future__ import annotations

import math

import numpy as np
import pytest

from gig.risk.book import book_risk


def _book(seed: int = 1, count: int = 6, periods: int = 400) -> tuple:
    rng = np.random.default_rng(seed)
    common = rng.normal(0, .01, (periods, 1))
    returns = common*rng.uniform(.5, 1.5, (1, count))+rng.normal(0, .012, (periods, count))
    shares = [int(x) for x in rng.integers(500, 6000, count)*rng.choice([-1, 1], count, p=[.3, .7])]
    return returns, shares, rng.uniform(20, 200, count).round(2).tolist(), rng.uniform(1e6, 5e7, count).tolist()


def test_history_loss_is_the_average_of_the_worst_dates_and_contributions_add_up():
    returns, shares, prices, traded = _book()
    result = book_risk(returns.tolist(), shares, prices, traded, cash=1e6, confidence=.95)
    profit = returns @ (np.array(shares)*np.array(prices))
    history = next(row for row in result["measures"] if row["measure"] == "HISTORY")
    assert history["expected_shortfall"] == pytest.approx(-np.sort(profit)[:20].mean())
    assert math.fsum(row["loss_contribution"] for row in result["by_position"]) == pytest.approx(result["expected_shortfall"])
    assert result["expected_shortfall"] == max(row["expected_shortfall"] for row in result["measures"])
    assert result["loss_if_all_fall_together"] >= result["expected_shortfall"]
    assert result["verdict"] == "NO_LIMITS_GIVEN" and result["cut"] == [] and result["after_cut"] is None
    assert result["trading_approved"] is False


def test_loss_change_if_sold_matches_a_book_without_the_position():
    returns, shares, prices, traded = _book(2)
    result = book_risk(returns.tolist(), shares, prices, traded, cash=2e6)
    if result["measure"] != "HISTORY":
        returns = returns[::-1]
        result = book_risk(returns.tolist(), shares, prices, traded, cash=2e6)
    assert result["measure"] == "HISTORY"
    keep = [0, 1, 2, 3, 4]
    smaller = book_risk(returns[:, keep].tolist(), shares[:5], prices[:5], traded[:5], cash=2e6)
    row = next(row for row in result["by_position"] if row["name"] == "POSITION 6")
    left = next(m for m in smaller["measures"] if m["measure"] == "HISTORY")["expected_shortfall"]
    assert result["expected_shortfall"]+row["loss_change_if_sold"] == pytest.approx(left)


@pytest.mark.parametrize("seed", range(8))
def test_the_cut_book_passes_every_limit_when_measured_again(seed):
    returns, shares, prices, traded = _book(seed)
    start = book_risk(returns.tolist(), shares, prices, traded, cash=2e6)
    limits = {"loss_limit": .55*start["expected_shortfall"], "max_name": .3, "max_gross": 1., "max_exit_days": 2.}
    result = book_risk(returns.tolist(), shares, prices, traded, cash=2e6, **limits)
    assert "LOSS" in result["over"] and result["cut"]
    trades = {row["name"]: row["trade_shares"] for row in result["cut"]}
    after = [held+trades.get(f"POSITION {k+1}", 0) for k, held in enumerate(shares)]
    assert all(abs(new) <= abs(old) and new*old >= 0 for new, old in zip(after, shares, strict=True))
    left = [k for k, held in enumerate(after) if held]
    freed = sum((old-new)*price for old, new, price in zip(shares, after, prices, strict=True))
    again = book_risk(returns[:, left].tolist(), [after[k] for k in left], [prices[k] for k in left], [traded[k] for k in left], cash=2e6+freed, **limits)
    assert again["verdict"] == "INSIDE_LIMITS"
    assert again["book_value"] == pytest.approx(result["book_value"])
    assert again["expected_shortfall"] == pytest.approx(result["after_cut"]["expected_shortfall"])


def test_the_cut_is_no_larger_than_shrinking_every_position_equally():
    returns, shares, prices, traded = _book(3)
    start = book_risk(returns.tolist(), shares, prices, traded, cash=2e6)
    result = book_risk(returns.tolist(), shares, prices, traded, cash=2e6, loss_limit=.7*start["expected_shortfall"])
    gross = sum(abs(s)*p for s, p in zip(shares, prices, strict=True))
    assert 0 < result["after_cut"]["value_traded"] < .3*gross


def test_one_limit_at_a_time_trims_only_what_breaks_it():
    returns, shares, prices, traded = _book(4)
    values = np.abs(np.array(shares)*np.array(prices))
    base = book_risk(returns.tolist(), shares, prices, traded, cash=3e6)
    cap = float(np.sort(values)[-2]*1.05/base["book_value"])
    result = book_risk(returns.tolist(), shares, prices, traded, cash=3e6, max_name=cap)
    assert result["over"] == ["LARGEST_POSITION"]
    assert [row["name"] for row in result["cut"]] == [f"POSITION {int(values.argmax())+1}"]
    assert result["after_cut"]["largest_position"] <= cap


def test_exit_time_uses_the_share_of_volume_and_an_untraded_name_cannot_be_sold():
    returns, _, _, _ = _book(5, count=2)
    result = book_risk(returns.tolist(), [1000, 1000], [100., 50.], [1e5, 1e6], participation=.1, max_exit_days=5)
    days = {row["name"]: row["days_to_sell"] for row in result["by_position"]}
    assert days == {"POSITION 1": pytest.approx(10.), "POSITION 2": pytest.approx(.5)}
    assert result["over"] == ["TIME_TO_SELL"] and result["cut"][0]["shares_after"] == 500
    assert result["sold_by_day"][0]["share"] == pytest.approx(60_000/150_000)
    stuck = book_risk(returns.tolist(), [1000, 1000], [100., 50.], [0., 1e6], max_exit_days=5)
    assert stuck["days_to_sell"] is None and stuck["over"] == ["TIME_TO_SELL"]


def test_recent_turbulence_raises_the_rescaled_loss_above_plain_history():
    returns, shares, prices, traded = _book(6)
    returns[-30:] *= 3
    result = book_risk(returns.tolist(), shares, prices, traded, cash=2e6)
    assert result["measure"] == "CURRENT_VOLATILITY"


def test_a_method_that_missed_too_often_is_marked():
    returns, shares, prices, traded = _book(7)
    returns[200:] *= 4
    result = book_risk(returns.tolist(), shares, prices, traded, cash=5e6)
    records = {row["measure"]: row for row in result["measures"]}
    assert records["HISTORY"]["state"] == "TOO_MANY"
    assert records["CURRENT_VOLATILITY"]["losses_beyond"] < records["HISTORY"]["losses_beyond"]


@pytest.mark.parametrize("change", [
    {"shares": [0, 1]}, {"shares": [1.5, 1]}, {"shares": [1]}, {"prices": [0., 1.]}, {"names": ["A", "A"]}, {"cash": -1e9},
    {"dates": ["2026-01-01"]}, {"confidence": .999}, {"loss_limit": 0.}, {"max_name": -1.}, {"participation": 0.}, {"dollar_volumes": [-1., 1.]}])
def test_it_refuses_a_book_it_cannot_measure(change):
    returns, _, _, _ = _book(8, count=2)
    inputs = {"returns": returns.tolist(), "shares": [100, 100], "prices": [10., 10.], "dollar_volumes": [1e6, 1e6]} | change
    with pytest.raises(ValueError):
        book_risk(**inputs)
