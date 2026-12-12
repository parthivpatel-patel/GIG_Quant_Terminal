"""One underlying at a time. Read-only sensitivity on a pinned simulated USD book."""
from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

from gig.execution.oms import TERMINAL, _decimal, _exact


def minimax_lots(low: Fraction, high: Fraction, lot: int, buy_cap: int, sell_cap: int) -> int:
    """Closest feasible point to the interval's negative midpoint, ties favor less turnover."""
    if low > high or lot <= 0 or min(buy_cap, sell_cap) < 0:
        raise ValueError("invalid lot constraints")
    left, right = -(sell_cap // lot), buy_cap // lot
    below = -(low + high) // (2 * lot)
    candidates = [max(left, min(right, n)) * lot for n in (below, below + 1)]
    return min(candidates, key=lambda q: (max(abs(low + q), abs(high + q)), abs(q)))


@_exact
def assess_offset(report, spec, lower, upper):
    if not isinstance(spec, dict) or set(spec) != {"underlying_id", "lot_size", "max_shares", "fee_per_share_usd"}:
        raise ValueError("provide one underlying, lot size, share cap and explicit unit fee")
    name = spec["underlying_id"]
    lot, cap = spec["lot_size"], spec["max_shares"]
    if (not isinstance(name, str) or name not in lower or type(lot) is not int or type(cap) is not int
            or not 1 <= lot <= cap <= 1_000_000 or not isinstance(spec["fee_per_share_usd"], str)):
        raise ValueError("bounded whole lots and a covered underlying required")
    fee = _decimal(spec["fee_per_share_usd"], positive=False)
    snapshot = report["account_snapshot"]
    account = snapshot["account"]
    base = {"method": "SINGLE_NAME_MINIMAX_LOTS_V1", "request": spec, "orders_submitted": 0,
            "trading_approved": False, "post_trade_risk_state": "UNKNOWN", "fully_funded_certified": False,
            "scope": "Independent static sensitivity at saved marks. No sale proceeds reused. "
                     "Liquidity, execution and portfolio risk after a hedge are unverified."}
    if (report["state"] != "AVAILABLE" or account["funding_state"] != "AVAILABLE"
            or account["reconciliation_state"] != "AVAILABLE"
            or snapshot["instruments"].get(name, {}).get("kind") != "EQUITY"):
        return {**base, "state": "UNAVAILABLE", "reason": "UNRESOLVED_RISK_OR_EQUITY_INVENTORY"}
    available = Decimal(account["available_cash"])
    floor = Decimal(str(report["request"]["limits"]["min_available_cash"]))
    free = available - floor
    spot = _decimal(report["request"]["marks"][name]["price"])
    held = Decimal(account["effective_positions"].get(name, "0"))
    settled = Decimal(account["settled_trade_positions"].get(name, "0"))
    reserved = sum((Decimal(o["quantity"]) - Decimal(o["filled"]) for o in snapshot["orders"]
                    if o["symbol"] == name and o["state"] not in TERMINAL and o["side"] == "sell"), Decimal(0))
    inventory = min(held, settled) - reserved
    if free < 0 or inventory < 0:
        return {**base, "state": "UNAVAILABLE", "reason": "INSUFFICIENT_CASH_OR_SETTLED_INVENTORY"}
    buy = min(cap, Fraction(free) // Fraction(spot + fee))
    sell = min(cap, int(inventory), Fraction(free) // Fraction(fee) if fee else cap)
    low, high = lower[name], upper[name]
    change = minimax_lots(low, high, lot, buy, sell)
    fees = abs(change) * fee
    cash_use = max(0, change) * spot + fees
    return {**base, "state": "AVAILABLE", "signed_shares": change, "purchase_capacity_shares": buy // lot * lot,
            "sale_capacity_shares": sell // lot * lot, "unreserved_settled_shares": str(inventory),
            "cash_above_floor_usd": str(free), "modeled_fees_usd": str(fees), "cash_required_usd": str(cash_use),
            "cash_remaining_above_floor_usd": str(free - cash_use), "saved_spot_usd": str(spot),
            "before_worst_abs_delta_shares": float(max(abs(low), abs(high))),
            "after_worst_abs_delta_shares": float(max(abs(low + change), abs(high + change)))}


@_exact
def stress_offset(report, lots, low, high, evaluate):
    """Find the largest admissible prefix of the unconstrained delta offset.

    Under independent asynchronous fills, each larger quantity includes every
    smaller exposure. Loss and absolute budgets cannot fall as the fill box
    grows. Fees and cash reservations are also nondecreasing. A zero offset
    leaves the original, already verified report intact.
    """
    base = {"method": "PINNED_ASYNC_HEDGE_STRESS_V1", "trading_approved": False,
            "orders_submitted": 0, "fully_funded_certified": False,
            "scope": "Hypothetical working shares at the saved mark. Includes a zero-fill path. "
                     "No current risk approval, fill forecast or liquidity assurance."}
    if lots["state"] != "AVAILABLE":
        return {**base, "state": "UNAVAILABLE", "reason": lots["reason"]}
    spec = lots["request"]
    symbol = spec["underlying_id"]
    lot = spec["lot_size"]
    signed = lots["signed_shares"]
    sign = 1 if signed >= 0 else -1
    maximum = abs(signed) // lot
    fee = Decimal(spec["fee_per_share_usd"])
    spot = Decimal(lots["saved_spot_usd"])
    checked = {0: report}
    # No existing fee or fill may be attributed to the hypothetical leg.
    client = "stress:" + report["report_id"]
    if any(row["client_id"] == client for row in report["account_snapshot"]["orders"]):
        raise ValueError("stress identity collision")

    def probe(count):
        if count not in checked:
            qty = count * lot
            checked[count] = evaluate({"client_id": client, "instrument_id": symbol,
                "quantity": str(qty), "side": "buy" if sign > 0 else "sell",
                "limit_price": str(spot), "fee_budget": str(fee * qty)})
        return checked[count]

    feasible, upper = 0, maximum
    while feasible < upper:
        mid = (feasible + upper + 1) // 2
        result = probe(mid)
        if result["state"] == "AVAILABLE":
            feasible = mid
        elif result["state"] == "ERROR" and result["violations"]:
            upper = mid - 1
        else:
            raise ValueError("unsupported simulated risk decision")
    selected = probe(feasible)
    rejected = probe(feasible + 1) if feasible < maximum else None
    change = sign * feasible * lot
    held = {r["name"]: r for r in report["scenarios"]}
    rows = []
    for row in selected["scenarios"]:
        before = held[row["name"]]["worst_async_model_pnl"]
        shock = report["request"]["scenarios"][len(rows)]
        if shock["name"] != row["name"]:
            raise ValueError("scenario order differs from the pinned report")
        move = float(spot) * shock["spot_shocks"][symbol] * change
        rows.append({"name": row["name"], "before_usd": before,
                     "full_offset_usd": before + move - float(fee * abs(change)),
                     "worst_async_usd": row["worst_async_model_pnl"]})
    return {**base, "state": "AVAILABLE", "signed_shares": change, "cash_and_inventory_limited_shares": signed,
            "next_rejected_shares": sign*(feasible+1)*lot if rejected else None,
            "next_violations": rejected["violations"] if rejected else [], "checks": len(checked)-1,
            "after_worst_abs_delta_shares_if_filled": float(max(abs(low+change), abs(high+change))),
            "cash_required_usd": str(max(0, change)*spot + abs(change)*fee),
            "before_max_loss_usd": report["metrics"]["max_scenario_loss"],
            "bounded_max_loss_usd": selected["metrics"]["max_scenario_loss"],
            "limits": report["request"]["limits"], "scenarios": rows}
