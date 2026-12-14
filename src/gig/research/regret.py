"""Retrospective comparison only, independent of research weights and order sizing."""
from __future__ import annotations

from fractions import Fraction
from itertools import combinations


def regret_mix(rates, grid):
    """Minimize worst hindsight shortfall over a common linear cost interval.

    Regret against each pure alternative is affine in cost, hence its supremum
    is at an endpoint. Each mix projects to a point in a triangle of two
    endpoint shortfalls. The lower frontier is attained on an edge. Test
    its vertices and intersections with the equal-shortfall diagonal.
    """
    if len(grid) < 2:
        raise ValueError("regret comparison requires two distinct cost endpoints")
    names = ("LEFT", "RIGHT", "FLAT")
    costs = (grid[0], grid[-1])
    ends = [[gross - turnover * cost / 10000 for gross, turnover in rates] + [Fraction()]
            for cost in costs]
    gaps = [[max(values) - value for value in values] for values in ends]
    candidates = [tuple(Fraction(i == j) for j in range(3)) for i in range(3)]
    balance = [a-b for a, b in zip(*gaps, strict=True)]
    for i, j in combinations(range(3), 2):
        if balance[i]*balance[j] < 0:
            mix = [Fraction()]*3
            mix[i] = balance[j]/(balance[j]-balance[i])
            mix[j] = 1-mix[i]
            candidates.append(tuple(mix))

    def weighted(values, mix):
        return sum((x*w for x, w in zip(values, mix, strict=True)), Fraction())

    def objective(mix):
        return (max(weighted(row, mix) for row in gaps), -mix[2],
                weighted([rate[1] for rate in rates]+[Fraction()], mix), -mix[0])

    chosen = min(candidates, key=objective)
    worst = objective(chosen)[0]
    pure = min(objective(mix)[0] for mix in candidates[:3])
    return {"state": "AVAILABLE", "method": "TWO_ENDPOINT_MINIMAX_REGRET_V1",
            "weights": dict(zip(names, map(float, chosen), strict=True)),
            "weight_fractions": dict(zip(names, map(str, chosen), strict=True)),
            "worst_regret": float(worst), "best_pure_worst_regret": float(pure),
            "improvement_fraction": str(pure-worst),
            "endpoints": [{"one_way_bps": cost, "mix_net": float(weighted(values, chosen)),
                           "best_net": float(max(values)), "regret": float(weighted(gap, chosen))}
                          for cost, values, gap in zip(costs, ends, gaps, strict=True)],
            "basis": "HINDSIGHT_PER_ENTRY_DOLLAR_COMMON_LINEAR_COST_FLAT_EARNS_ZERO",
            "tie_break": "MORE_FLAT_THEN_LOWER_TURNOVER_THEN_LEFT",
            "joint_capacity": "UNKNOWN", "executable": False, "trading_approved": False}
