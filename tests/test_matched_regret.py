"""Independent LP reference for hindsight scenario comparisons."""
from fractions import Fraction
from random import Random

import pytest
from scipy.optimize import linprog

from gig.research.matched_costs import compare_paths
from gig.research.regret import regret_mix
from gig.service.research_strategy import ResearchStrategyWorkspace
from test_matched_costs import _book


def test_flat_mixes_with_profitable_low_cost_book_and_limits_hindsight_regret():
    left, right = _book("left", "1", "200"), _book("right", "-1", "200")
    assert "regret_review" not in compare_paths(left, right)
    review = compare_paths(left, right, review=True)["regret_review"]
    assert review["weight_fractions"] == {"LEFT": "1/3", "RIGHT": "0", "FLAT": "2/3"}
    assert review["improvement_fraction"] == "1/300"
    assert [r["regret"] for r in review["endpoints"]] == [float(Fraction(1, 150))]*2
    assert not review["executable"] and not review["trading_approved"]
    other = compare_paths(right, left, review=True)["regret_review"]
    assert other["weight_fractions"]["RIGHT"] == "1/3"


def test_full_interval_against_independent_linear_program():
    rng = Random(483)
    grid = list(range(0, 101))
    for _ in range(30):
        rates = [(Fraction(rng.randint(-20, 35), 1000), Fraction(rng.randint(1, 35), 10)) for _ in range(2)]
        report = regret_mix(rates, grid)
        returns = [[float(g-t*c/10000) for g, t in rates]+[0.] for c in grid]
        lp = linprog([0, 0, 0, 1], A_ub=[[-v for v in row]+[-1] for row in returns],
                     b_ub=[-max(row) for row in returns], A_eq=[[1, 1, 1, 0]], b_eq=[1])
        assert lp.success and report["worst_regret"] == pytest.approx(lp.fun, abs=1e-10)
        mix = [Fraction(report["weight_fractions"][key]) for key in ("LEFT", "RIGHT", "FLAT")]
        assert min(mix) >= 0 and sum(mix) == 1
        actual = max(max(r)-sum(w*v for w, v in zip(mix, r, strict=True)) for r in returns)
        assert actual == pytest.approx(lp.fun, abs=1e-10)


def test_ties_prefer_flat_incomplete_paths_and_bad_requests_have_no_mix(tmp_path):
    a, b = _book("a", "0", "100"), _book("b", "-1", "100")
    assert compare_paths(a, b, review=True)["regret_review"]["weights"]["FLAT"] == 1
    with pytest.raises(ValueError, match="boolean"):
        ResearchStrategyWorkspace(tmp_path).compare_outcomes({"left_outcome_id": "a", "right_outcome_id": "b",
                                                              "regret_review": 1})
    for report in (a, b):
        report["cost_sensitivity"]["scenarios"] = [{"one_way_bps": 0}]
    with pytest.raises(ValueError, match="two distinct"):
        compare_paths(a, b, review=True)
    b["cost_sensitivity"]["state"] = "PARTIAL"
    assert "regret_review" not in compare_paths(a, b, review=True)
