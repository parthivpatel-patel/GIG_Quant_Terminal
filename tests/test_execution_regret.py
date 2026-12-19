"""Independent linear-program reference across all four timing combinations."""
from fractions import Fraction
from itertools import product
from random import Random

import pytest
from scipy.optimize import linprog

from gig.research.regret import execution_regret


def test_against_joint_timing_linear_program_and_interior_fees():
    rng = Random(569)
    for _ in range(48):
        original, later = [[(Fraction(rng.randint(-30, 40), 1000), Fraction(rng.randint(5, 35), 10))
                            for _ in range(2)] for _ in range(2)]
        result = execution_regret(original, later, [0, 37, 125])
        assert result["joint_capacity"] == "UNKNOWN" and not result["executable"] and not result["trading_approved"]
        weights = [Fraction(result["weight_fractions"][k]) for k in ("LEFT", "RIGHT", "FLAT")]
        assert sum(weights) == 1 and min(weights) >= 0
        values = [[g-t*cost/10000 for g, t in (left, right)]+[Fraction()]
                  for left, right, cost in product([original[0], later[0]], [original[1], later[1]], range(0, 126, 5))]
        lp = linprog([0, 0, 0, 1], A_ub=[[-float(v) for v in row]+[-1] for row in values],
                     b_ub=[-float(max(row)) for row in values], A_eq=[[1, 1, 1, 0]], b_eq=[1])
        assert lp.success and result["worst_regret"] == pytest.approx(lp.fun, abs=1e-10)
        actual = max(max(row)-sum(w*v for w, v in zip(weights, row, strict=True)) for row in values)
        assert actual == Fraction(result["worst_fraction"])
        assert any(row["binding"] for row in result["scenarios"])


def test_independent_timing_and_deterministic_flat_ties():
    good = (Fraction(1, 10), Fraction(0))
    bad = (-good[0], Fraction(0))
    report = execution_regret([good, good], [bad, bad], [0, 25])
    # Both aligned states alone would miss the extra regret of a single adverse delay.
    assert report["weight_fractions"] == {"LEFT": "0", "RIGHT": "0", "FLAT": "1"}
    assert report["worst_fraction"] == "1/10"
    assert len(report["scenarios"]) == 8
    with pytest.raises(ValueError):
        execution_regret([good, good], [bad, bad], [25])
