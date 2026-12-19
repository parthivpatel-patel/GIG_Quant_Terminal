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


def execution_regret(trigger, delayed, grid):
    """Exact two-book hindsight benchmark across timing and fee uncertainty.

    Each alternative independently uses its trigger or later-close cost line.
    A common fee varies continuously. Regret against each pure choice is
    affine in cost for fixed weights, so endpoints bound the interval.
    """
    from itertools import product

    if len(grid) < 2 or len(trigger) != 2 or len(delayed) != 2:
        raise ValueError("two books and a fee interval are required")
    states = []
    for i, j, bps in product((0, 1), (0, 1), (grid[0], grid[-1])):
        rates = [(trigger, delayed)[i][0], (trigger, delayed)[j][1]]
        a, b = (g - t*bps/10000 for g, t in rates)
        states.append((i, j, bps, a, b, max(a, b, Fraction())))
    # Pure flat has zero return. In coordinates (left, right) each
    # scenario has regret best - left*a - right*b. A minimum is at a
    # simplex corner, a pairwise tie on an edge or a three-way tie.
    zero, one = Fraction(), Fraction(1)
    points = {(zero, zero), (one, zero), (zero, one)}
    planes = sorted({row[3:] for row in states})

    def intersect(line, other):
        a, b, c = line
        d, e, f = other
        det = a*e-b*d
        if det:
            x, y = (c*e-b*f)/det, (a*f-c*d)/det
            if x >= 0 and y >= 0 and x+y <= 1:
                points.add((x, y))

    def tie(u, v):
        return tuple(x-y for x, y in zip(u, v, strict=True))

    for p, q in combinations(planes, 2):
        for edge in ((one, zero, zero), (zero, one, zero), (one, one, one)):
            intersect(tie(p, q), edge)
    for p, q, r in combinations(planes, 3):
        intersect(tie(p, q), tie(p, r))

    def objective(weights):
        x, y = weights
        return max(best-x*a-y*b for a, b, best in planes), x+y, -x

    x, y = min(points, key=objective)
    worst = objective((x, y))[0]
    pure = min(objective(p)[0] for p in ((zero, zero), (one, zero), (zero, one)))
    names = ("LEFT", "RIGHT", "FLAT")
    timing = ("TRIGGER", "DELAYED")
    weights = (x, y, one-x-y)
    return {"state": "AVAILABLE", "method": "INDEPENDENT_EXIT_TIMING_MINIMAX_V1",
            "weights": dict(zip(names, map(float, weights), strict=True)),
            "weight_fractions": dict(zip(names, map(str, weights), strict=True)),
            "worst_regret": float(worst), "worst_fraction": str(worst), "best_pure_worst_regret": float(pure),
            "tie_break": "MORE_FLAT_THEN_LEFT", "joint_capacity": "UNKNOWN",
            "executable": False, "trading_approved": False,
            "scope": "Hindsight sensitivity per entry dollar. Independent trigger or later-close assumptions "
                     "per book, common fees and zero-return flat. Joint capacity and fill prices unverified.",
            "scenarios": [{"left_timing": timing[i], "right_timing": timing[j], "one_way_bps": bps,
                           "mix_net": float(x*a+y*b), "best_net": float(best),
                           "regret": float(best-x*a-y*b), "binding": best-x*a-y*b == worst}
                          for i, j, bps, a, b, best in states]}
