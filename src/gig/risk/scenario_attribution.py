"""Signed modeled contribution bridge from current holdings to the asynchronous loss bound."""
from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from math import fsum, isclose, isfinite

from gig.execution.oms import TERMINAL


def order_reserves(snapshot, orders, units):
    """Price disadvantage to mark and unused fee budget under the funded report convention."""
    paid = {}
    for fill in snapshot["executions"]:
        client = fill["client_id"]
        paid[client] = paid.get(client, Decimal(0)) + Decimal(fill["fee"])
    for order in orders:
        symbol = order["symbol"]
        remaining = float(Decimal(order["quantity"]) - Decimal(order["filled"]))
        if order["side"] not in ("buy", "sell") or remaining < 0:
            raise ValueError("invalid pending exposure")
        direction = 1 if order["side"] == "buy" else -1
        difference = float(order["funded_limit_price"]) * units[symbol]["multiplier"] - units[symbol]["mark_value"]
        concession = max(0., direction * difference) * remaining
        fees = max(0., float(Decimal(order["fee_budget"]) - paid.get(order["client_id"], Decimal(0))))
        yield symbol, direction * remaining, concession, fees


def exact_scenarios(snapshot, orders, units, request, required):
    """Price fixed equity shocks and working costs as fractions. BSM stays modeled."""
    zero = Fraction()
    paid = {}
    for fill in snapshot["executions"]:
        client = fill["client_id"]
        paid[client] = paid.get(client, zero) + Fraction(fill["fee"])
    positions = snapshot["account"]["effective_positions"]
    names = sorted(required)
    marks = {s: Fraction(request["marks"][s]["price"]) for s in names}
    legs = {s: {"instrument_id": s, "underlying_id": units[s]["underlying_id"],
                "limit_cost": zero, "fee_reserve": zero, "working_orders": 0} for s in names}
    changes = {s: [] for s in names}
    for order in orders:
        symbol = order["symbol"]
        amount = Fraction(order["quantity"]) - Fraction(order["filled"])
        if order["side"] not in ("buy", "sell") or amount < 0:
            raise ValueError("invalid pending exposure")
        change = amount if order["side"] == "buy" else -amount
        changes[symbol].append(change)
        difference = (Fraction(order["funded_limit_price"]) - marks[symbol]) * units[symbol]["multiplier"]
        leg = legs[symbol]
        leg["limit_cost"] += max(zero, change * difference)
        leg["fee_reserve"] += max(zero, Fraction(order["fee_budget"]) - paid.get(order["client_id"], zero))
        leg["working_orders"] += 1
    for scenario in request["scenarios"]:
        name = scenario["name"]
        rows = []
        for s in names:
            if snapshot["instruments"][s]["kind"] == "EQUITY":
                effect = marks[s] * Fraction(str(scenario["spot_shocks"][s]))
            else:
                effect = Fraction(str(units[s]["scenario_pnl"][name]))
            held = effect * Fraction(positions.get(s, "0"))
            pending = sum((min(zero, q * effect) for q in changes[s]), zero)
            bound = held + pending - legs[s]["limit_cost"] - legs[s]["fee_reserve"]
            rows.append({**legs[s], "held_pnl": held, "adverse_working_pnl": pending, "bound_pnl": bound})
        current = sum((row["held_pnl"] for row in rows), zero)
        worst = sum((row["bound_pnl"] for row in rows), zero)
        yield {"name": name, "current_model_pnl": float(current), "worst_async_model_pnl": float(worst),
               "held_fraction": str(current), "working_fraction": str(worst)}, rows


def _exact_bridge(report, scenario, orders):
    snapshot = report["account_snapshot"]
    names = [r["instrument_id"] for r in report["rows"]]
    request = report["request"]
    source = next(s for s in request["scenarios"] if s["name"] == scenario["name"])
    rebuilt, rows = next(exact_scenarios(snapshot, orders, report["units"], {**request, "scenarios": [source]}, names))
    if rebuilt != scenario or len(names) != len(set(names)):
        raise ValueError("contribution totals differ from saved risk evidence")
    rows.sort(key=lambda r: (r["bound_pnl"], r["instrument_id"]))
    columns = ("held_pnl", "adverse_working_pnl", "limit_cost", "fee_reserve", "bound_pnl")

    def summarize(subset):
        return {k: float(sum((row[k] for row in subset), Fraction())) for k in columns}

    grouped = []
    for name in sorted({r["underlying_id"] for r in rows}):
        subset = [r for r in rows if r["underlying_id"] == name]
        grouped.append({"underlying_id": name, "instruments": len(subset), **summarize(subset)})
    return {"scenario": scenario["name"], "currency": "USD", "underlyings": grouped, "totals": summarize(rows),
            "instruments": [{**row, **summarize([row])} for row in rows],
            "scope": "Signed P&L before loss flooring. Exact equity and reserve arithmetic with modeled option changes."}


def attribute_scenario(report, name):
    """Group signed contributions before clipping the portfolio loss at zero."""
    snapshot = report["account_snapshot"]
    units = report["units"]
    orders = [o for o in snapshot["orders"] if o["state"] not in TERMINAL]
    scenario = next((s for s in report["scenarios"] if s["name"] == name), None)
    if scenario is None:
        raise ValueError("unknown saved stress scenario")
    if "working_fraction" in scenario:
        return _exact_bridge(report, scenario, orders)
    by_symbol = {}
    for row in report["rows"]:
        key = row["instrument_id"]
        if key in by_symbol or key not in units or name not in units[key]["scenario_pnl"]:
            raise ValueError("scenario requires one exposure per instrument")
        signed = units[key]["scenario_pnl"][name] * row["actual_quantity"]
        by_symbol[key] = {"instrument_id": key, "underlying_id": units[key]["underlying_id"],
                          "held_pnl": signed, "adverse_working_pnl": 0., "limit_cost": 0.,
                          "fee_reserve": 0., "working_orders": 0}
    for symbol, change, limit_cost, fee in order_reserves(snapshot, orders, units):
        leg = by_symbol[symbol]
        leg["adverse_working_pnl"] += min(0., units[symbol]["scenario_pnl"][name] * change)
        leg["limit_cost"] += limit_cost
        leg["fee_reserve"] += fee
        leg["working_orders"] += 1
    for leg in by_symbol.values():
        leg["bound_pnl"] = fsum((leg["held_pnl"], leg["adverse_working_pnl"], -leg["limit_cost"], -leg["fee_reserve"]))
    columns = ("held_pnl", "adverse_working_pnl", "limit_cost", "fee_reserve", "bound_pnl")
    rows = sorted(by_symbol.values(), key=lambda x: (x["bound_pnl"], x["instrument_id"]))
    totals = {key: fsum(r[key] for r in rows) for key in columns}
    for key, saved in (("held_pnl", "current_model_pnl"), ("bound_pnl", "worst_async_model_pnl")):
        if not isfinite(totals[key]) or not isclose(totals[key], scenario[saved], abs_tol=1e-8, rel_tol=1e-12):
            raise ValueError("contribution totals differ from saved risk evidence")
    grouped = []
    for underlying in sorted({leg["underlying_id"] for leg in rows}):
        subset = [leg for leg in rows if leg["underlying_id"] == underlying]
        grouped.append({"underlying_id": underlying, "instruments": len(subset),
                        **{key: fsum(leg[key] for leg in subset) for key in columns}})
    return {"scenario": name, "currency": "USD", "instruments": rows, "underlyings": grouped, "totals": totals,
            "scope": "Signed modeled P&L before portfolio loss flooring. Working costs are conservative reserves, not realized charges."}
