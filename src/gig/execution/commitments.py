"""Current simulated allocation gaps at the original fixed reference marks."""
from decimal import Decimal

from gig.execution.oms import TERMINAL, WORKING, _decimal, _exact


@_exact
def execution_gaps(orders: list[dict], *, cash_before: str, kill_switch: bool) -> dict:
    """Summarize already verified zero-fee fixed-mark legs, without netting across names."""
    amounts = dict.fromkeys(("ordered", "filled", "pending", "ambiguous", "closed_unfilled"), Decimal(0))
    change = Decimal(0)
    rows = []
    for order in orders:
        state = order["state"]
        submit = order["submit_state"]
        if state in TERMINAL and submit == "RESOLVED":
            bucket = "closed_unfilled"
        elif (state in WORKING and submit == "ACKNOWLEDGED") or (state == "SUBMITTING" and submit == "READY"):
            bucket = "pending"
        elif state in {"SUBMITTING", "UNKNOWN"} and submit in {"SENDING", "UNKNOWN", "ABSENT_PROVEN"}:
            bucket = "ambiguous"
        else:
            raise ValueError("unsupported prepared order state")
        units = _decimal(order["quantity"])
        done = _decimal(order["filled"], positive=False)
        price = _decimal(order["risk"]["reference_price"])
        if (done > units or (state == "FILLED") != (done == units)
                or (state == "PARTIALLY_FILLED" and done == 0)
                or (state in {"APPROVED", "ACKNOWLEDGED", "SUBMITTING", "REJECTED"} and done != 0)):
            raise ValueError("order state inconsistent with cumulative fills")
        if order["side"] not in ("buy", "sell"):
            raise ValueError("invalid simulated side")
        gap = (units - done) * price
        change += done * price * (-1 if order["side"] == "buy" else 1)
        amounts["ordered"] += units * price
        amounts["filled"] += done * price
        amounts[bucket] += gap
        rows.append({"client_id": order["client_id"], "instrument_id": order["symbol"],
                     "state": state, "submit_state": submit, "side": order["side"], "quantity": str(units),
                     "filled": str(done), "gap_usd": str(gap), "updated_at": order["updated_at"]})
    return {"state": "AVAILABLE", "classification": "SIMULATED_FIXED_MARK",
            "kill_switch": kill_switch, "trading_approved": False, "broker_connected": False,
            "rows": rows, "cash_change_usd": str(change), "cash_after_usd": str(Decimal(cash_before) + change),
            **{key+"_usd": str(value) for key, value in amounts.items()}}
