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
