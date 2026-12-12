"""Synthetic price-time queue sensitivity on pinned quote and print vintages."""
from __future__ import annotations

from gig.timestamps import aware_timestamp


def passive_queue(request, arrival, updates):
    """Walk a fixed-price queue until the first break in comparable top-of-book evidence.

    Updates are original event versions after arrival, ordered by venue time and
    sequence. Subsequent depth changes never imply trades or cancellations.
    """
    entry = aware_timestamp(request["start"]).value
    end = aware_timestamp(request["end"]).value
    limit = request["max_quote_age_ns"]
    side = "bid" if request["passive_side"] == "BUY" else "ask"
    qty = int(request["proposed_quantity"])
    result = {"method": "SYNTHETIC_FIXED_PRICE_FIFO_V1", "side": request["passive_side"],
              "quantity": qty, "decision_at": request["start"], "arrival_quote_hash": None,
              "state": "UNKNOWN", "stop": "NO_ARRIVAL_QUOTE", "scenarios": [], "print_evidence": [],
              "execution_probability": None, "orders_submitted": 0, "trading_approved": False,
              "limitations": "Single synthetic book. Only prints exactly on the resting side consume priority. "
                             "Depth changes do not establish cancellations. Actual priority and fills are unknown."}
    if arrival is None:
        return result
    result["arrival_quote_hash"] = arrival["event_hash"]
    last = aware_timestamp(arrival["event_at"]).value
    if entry - last > limit:
        return {**result, "stop": "STALE_ARRIVAL"}
    depth = arrival[side + "_size"]
    if arrival["bid"] >= arrival["ask"] or not depth or not depth.is_integer():
        return {**result, "stop": "UNSUPPORTED_ARRIVAL_BOOK"}
    price = arrival[side]
    consumed = 0
    mark = arrival
    reason, stopped_by = "END_OF_WINDOW", None
    # Censor before a delayed print could be treated as completed against a book
    # whose later updates were delivered first.
    earliest_later = [None] * len(updates)
    earliest = None
    for index in reversed(range(len(updates))):
        earliest_later[index] = earliest
        clock = aware_timestamp(updates[index]["knowledge_at"]).value
        earliest = clock if earliest is None else min(earliest, clock)
    for index, row in enumerate(updates):
        clock = aware_timestamp(row["event_at"]).value
        known = aware_timestamp(row["knowledge_at"]).value
        if earliest_later[index] is not None and known > earliest_later[index]:
            reason = "OUT_OF_ORDER_DELIVERY"
        elif clock - last > limit:
            reason = "STALE_BOOK"
        elif row["kind"] == "QUOTE":
            if row[side] != price or not row[side + "_size"]:
                reason = "LEVEL_EXIT"
            elif row["bid"] >= row["ask"]:
                reason = "LOCKED_BOOK"
            else:
                mark, last = row, clock
        elif not mark["bid"] <= row["price"] <= mark["ask"]:
            reason = "PRINT_OUTSIDE_BOOK"
        elif row["price"] == price:
            if not row["size"].is_integer():
                reason = "FRACTIONAL_PRINT"
            else:
                consumed += int(row["size"])
                result["print_evidence"].append({"event_hash": row["event_hash"], "event_at": row["event_at"],
                    "knowledge_at": row["knowledge_at"], "quote_hash": mark["event_hash"], "cumulative_units": consumed})
        if reason != "END_OF_WINDOW":
            stopped_by = row["event_hash"]
            break
    if reason == "END_OF_WINDOW" and end - last > limit:
        reason = "STALE_BOOK"
    for assumption, ahead in (("FRONT", 0), ("DISPLAYED", int(depth)), ("DOUBLE_DISPLAYED", 2 * int(depth))):
        modeled = min(qty, max(0, consumed - ahead))
        complete = next((r for r in result["print_evidence"] if r["cumulative_units"] >= ahead + qty), None)
        result["scenarios"].append({"priority_assumption": assumption, "initial_ahead": ahead,
            "remaining_ahead": max(0, ahead - consumed), "modeled_units": modeled, "residual_units": qty - modeled,
            "completion_at": complete["event_at"] if complete else None,
            "completion_known_at": complete["knowledge_at"] if complete else None})
    return {**result, "state": "AVAILABLE" if reason in {"END_OF_WINDOW", "LEVEL_EXIT"} else "PARTIAL",
            "stop": reason, "stop_event_hash": stopped_by, "price": price, "matched_print_units": consumed}
