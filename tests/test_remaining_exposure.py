"""Check remaining allocation headroom against exhaustive independent fill vertices."""
from fractions import Fraction
from itertools import product
from random import Random

import pytest

from gig.risk.remaining_exposure import remaining_exposure


def _book(prior, changes, loadings, nav=1000):
    names = list("ABCDE"[:len(prior)])
    policy = {"max_gross": 1., "max_name_weight": .5, "max_sector_gross": .8, "max_abs_net": .3,
              "max_factor_exposure": {"beta": .5}, "min_cash": "100"}
    meta = {s: {"sector": s if i > 1 else "pair", "factors": {"beta": loadings[i]}}
            for i, s in enumerate(names)}
    plan = {"request": {"metadata": meta, "limits": policy}, "metrics": {"nav": str(nav), "modeled_transaction_cost": "1.25"},
            "marks": {s: {"price": "1"} for s in names}, "prior_positions": dict(zip(names, map(str, prior), strict=True))}
    orders = [{"symbol": s, "quantity": str(abs(q)), "filled": "0", "state": "ACKNOWLEDGED",
               "side": "buy" if q > 0 else "sell", "risk": {"reference_price": "1"}, "attempts": 1}
              for s, q in zip(names, changes, strict=True) if q]
    return plan, orders, str(nav-sum(prior))


def test_voluntary_execution_permutations_cover_signed_reversals():
    rng = Random(13233)
    for _ in range(80):
        start = [rng.randint(-180, 180) for _ in range(5)]
        moves = [rng.randint(-170, 170) for _ in start]
        weights = [rng.randint(-6, 6)/4 for _ in start]
        plan, orders, cash = _book(start, moves, weights)
        view = remaining_exposure(plan, orders, cash)
        vertices = [[x+y*b for x, y, b in zip(start, moves, bits, strict=True)] for bits in product((0, 1), repeat=5)]
        expected = {"Gross": max(sum(map(abs, v)) for v in vertices),
                    "Largest name": max(max(map(abs, v)) for v in vertices),
                    "Net": max(abs(sum(v)) for v in vertices),
                    "beta": max(abs(sum(x*y for x, y in zip(v, weights, strict=True))) for v in vertices),
                    "pair": max(abs(v[0])+abs(v[1]) for v in vertices)}
        for row in view["rows"]:
            if row["label"] in expected:
                assert row["peak_abs_nav"] == expected[row["label"]]/1000
            assert row["within_limit"] == (Fraction(row["headroom_nav_fraction"]) >= 0)
        assert view["cash_floor_usd"] == min(1000-sum(v)-1.25 for v in vertices)


def test_partial_cancelled_and_ambiguous_fills_keep_cash_at_risk():
    plan, orders, _ = _book([0, 0, 0], [60, -90, 80], [1, 1, -1])
    orders[0].update(state="CANCELLED", filled="10")
    orders[1].update(state="UNKNOWN")
    orders[2].update(state="CANCELLED", attempts=0)
    view = remaining_exposure(plan, orders, "990")
    net = next(row for row in view["rows"] if row["metric"] == "NET")
    assert net["current_nav"] == .01 and net["min_nav"] == -.08 and net["max_nav"] == .06
    assert view["late_fill_allowance_usd"] == view["remaining_buys_usd"] == 50
    assert view["cash_floor_usd"] == 938.75
    with pytest.raises(ValueError, match="conservation"):
        remaining_exposure(plan, orders, "989.999999999999")
    plan["request"]["limits"]["min_cash"] = "938.750000000001"
    assert not remaining_exposure(plan, orders, "990")["within_limits"]


def test_precision_and_missing_exposure_never_pass_by_rounding():
    plan, orders, cash = _book([0], [300], [-1])
    assert remaining_exposure(plan, orders, cash)["within_limits"]
    orders[0]["quantity"] = "300.000000000001"
    result = remaining_exposure(plan, orders, cash)
    assert not result["within_limits"]
    assert next(row for row in result["rows"] if not row["within_limit"])["metric"] == "NET"
    del plan["request"]["metadata"]["A"]["factors"]["beta"]
    with pytest.raises(KeyError):
        remaining_exposure(plan, orders, cash)
