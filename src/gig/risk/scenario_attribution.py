"""Signed modeled contribution bridge from current holdings to the asynchronous loss bound."""
from __future__ import annotations

from decimal import Decimal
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


def attribute_scenario(report, name):
    """Group signed contributions before clipping the portfolio loss at zero."""
    snapshot = report["account_snapshot"]
    units = report["units"]
    orders = [o for o in snapshot["orders"] if o["state"] not in TERMINAL]
    scenario = next((s for s in report["scenarios"] if s["name"] == name), None)
    if scenario is None:
        raise ValueError("unknown saved stress scenario")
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
