"""Conditional exposure of a simulated book at its original marks, with independent fills."""
from fractions import Fraction

from gig.execution.oms import TERMINAL
from gig.portfolio.ledger import signed_decimal


def signed_bounds(initial, changes):
    values = tuple(changes)
    return (initial + sum((v for v in values if v < 0), Fraction()),
            initial + sum((v for v in values if v > 0), Fraction()))


def remaining_exposure(plan, orders, cash_after):
    """Exact extrema over the remaining monotone fill intervals of a single allocation."""
    policy = plan["request"]["limits"]
    metadata = plan["request"]["metadata"]
    nav = Fraction(plan["metrics"]["nav"])
    if nav <= 0:
        raise ValueError("positive marked NAV required")
    marks = {key: Fraction(str(row["price"])) for key, row in plan["marks"].items()}
    if not marks or min(marks.values()) <= 0 or not plan["prior_positions"].keys() <= marks.keys():
        raise ValueError("missing or invalid allocation marks")
    current = {key: Fraction(signed_decimal(plan["prior_positions"].get(key, "0"))) * price
               for key, price in marks.items()}
    changes = dict.fromkeys(marks, Fraction())
    contingent = Fraction()
    for leg in orders:
        key = leg["symbol"]
        price = marks[key]
        if Fraction(leg["risk"]["reference_price"]) != price:
            raise ValueError("order price differs from original mark")
        signed = price if leg["side"] == "buy" else -price
        done = Fraction(leg["filled"])
        current[key] += signed * done
        gap = signed * (Fraction(leg["quantity"]) - done)
        late = leg["state"] in {"EXPIRED", "CANCELLED"} and leg["attempts"] > 0
        if late:
            contingent += abs(gap)
        if late or leg["state"] not in TERMINAL:
            if changes[key]*gap < 0:
                raise ValueError("opposing changes in a single allocation")
            changes[key] += gap
    cash = Fraction(cash_after)
    if sum(current.values()) + cash != nav:
        raise ValueError("fixed-mark NAV conservation failed")
    worst = {key: max(abs(value), abs(value+changes[key])) for key, value in current.items()}
    rows = []

    def add(metric, label, value, bound, cap):
        limit = Fraction(str(cap)) * nav
        rows.append({"metric": metric, "label": label, "current_nav": float(value/nav),
                     "peak_abs_nav": float(bound/nav), "cap_nav": float(limit/nav),
                     "headroom_nav_fraction": str((limit-bound)/nav), "within_limit": bound <= limit})

    def signed_row(metric, label, loadings, cap):
        value = sum(current[k]*loadings[k] for k in marks)
        low, high = signed_bounds(value, (changes[k]*loadings[k] for k in marks))
        add(metric, label, value, max(abs(low), abs(high)), cap)
        rows[-1].update(min_nav=float(low/nav), max_nav=float(high/nav))

    add("GROSS", "Gross", sum(map(abs, current.values())), sum(worst.values()), policy["max_gross"])
    add("NAME", "Largest name", max(map(abs, current.values())), max(worst.values()), policy["max_name_weight"])
    signed_row("NET", "Net", dict.fromkeys(marks, 1), policy["max_abs_net"])
    for name in sorted({metadata[key]["sector"] for key in marks}):
        keys = [k for k in marks if metadata[k]["sector"] == name]
        add("SECTOR", name, sum(abs(current[k]) for k in keys), sum(worst[k] for k in keys),
            policy["max_sector_gross"])
    for name, cap in sorted(policy["max_factor_exposure"].items()):
        signed_row("FACTOR", name, {k: Fraction(str(metadata[k]["factors"][name])) for k in marks}, cap)
    reserve = sum((change for change in changes.values() if change > 0), Fraction())
    costs = Fraction(plan["metrics"]["modeled_transaction_cost"])
    floor = cash - reserve - costs
    minimum = Fraction(policy["min_cash"])
    return {"sector_stress": sector_stress(current, changes, metadata, nav, costs),
            "method": "FIXED_MARK_REMAINING_FILLS_V1", "rows": rows, "trading_approved": False,
            "within_limits": floor >= minimum and all(row["within_limit"] for row in rows),
            "remaining_buys_usd": float(reserve), "late_fill_allowance_usd": float(contingent),
            "full_cost_reserve_usd": float(costs), "cash_floor_usd": float(floor),
            "min_cash_usd": float(minimum), "cash_headroom_fraction_usd": str(floor-minimum)}


def sector_stress(current, changes, metadata, nav, costs):
    """Invert a fixed 5% loss under sector-wide moves bounded by +/-100%.

    Fill endpoints attain both signed extrema within each sector. Sectors
    partition the names, so these worst cases are jointly attainable.
    """
    if nav <= 0 or costs < 0 or current.keys() != changes.keys():
        raise ValueError("invalid reverse stress inputs")
    groups = {}
    for key in sorted(current):
        groups.setdefault(metadata[key]["sector"], []).append(key)
    rows = []
    for sector, names in sorted(groups.items()):
        initial = sum(current[key] for key in names)
        low, high = signed_bounds(initial, (changes[key] for key in names))
        extreme = low if abs(low) > abs(high) else high
        if extreme:
            rows.append({"sector": sector, "net_usd_fraction": str(extreme),
                         "shock": "DOWN" if extreme > 0 else "UP",
                         "fill_remaining": [key for key in names if changes[key]*extreme > 0]})
    rows.sort(key=lambda row: -abs(Fraction(row["net_usd_fraction"])))
    remaining = max(Fraction(), Fraction(nav)/20-costs)
    cases = []
    for count in sorted({min(n, len(groups)) for n in (1, 2, len(groups))}):
        chosen = rows[:count]
        exposure = sum((abs(Fraction(r["net_usd_fraction"])) for r in chosen), Fraction())
        required = remaining/exposure if exposure else None
        if not remaining:
            required = Fraction()
        reachable = required is not None and required <= 1
        cases.append({"max_sectors": count, "state": "REACHABLE" if reachable else "OUTSIDE_SHOCK_BOX",
                      "move": float(required) if reachable else None,
                      "move_fraction": str(required) if reachable else None,
                      "max_loss_nav": float((costs+exposure)/nav),
                      "witness": chosen if reachable and remaining else []})
    return {"method": "SECTOR_REVERSE_LOSS_V1", "target_nav": .05, "cases": cases,
            "costs_alone": remaining == 0, "trading_approved": False}
