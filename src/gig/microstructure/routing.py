"""Fee-aware, one-level allocation over explicitly synthetic venue books."""
from __future__ import annotations

import re
from decimal import Decimal, localcontext

from gig.timestamps import aware_timestamp

VERSION = "synthetic-displayed-routing-v1"


def _money(text):
    if not isinstance(text, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,9})?", text):
        raise ValueError("bounded canonical nonnegative decimal string required")
    return Decimal(text)


def request_for_route(payload):
    if set(payload) != {"operation", "instrument_id", "feed", "side", "quantity", "limit_usd",
                        "venues", "as_of", "max_quote_age_ns"} or payload["operation"] != "route":
        raise ValueError("explicit bounded routing assumptions required")
    venues = payload["venues"]
    if not isinstance(venues, list) or not 2 <= len(venues) <= 8:
        raise ValueError("two to eight independent synthetic sources required")
    sources = set()
    for venue in venues:
        if not isinstance(venue, dict) or set(venue) != {"source", "fee_usd_per_unit"}:
            raise ValueError("one source and fee per venue required")
        name = venue["source"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", name) or name.casefold() in sources:
            raise ValueError("distinct canonical source names required")
        sources.add(name.casefold())
        _money(venue["fee_usd_per_unit"])
    if (payload["side"] not in ("BUY", "SELL") or _money(payload["limit_usd"]) <= 0
            or type(payload["quantity"]) is not int or not 1 <= payload["quantity"] <= 10**9
            or type(payload["max_quote_age_ns"]) is not int or not 0 <= payload["max_quote_age_ns"] <= 60_000_000_000):
        raise ValueError("invalid side, price, quantity or freshness budget")
    return {**payload, "as_of": aware_timestamp(payload["as_of"]).isoformat(),
            "venues": sorted(venues, key=lambda venue: venue["source"])}


def displayed_route(request, quotes):
    """Minimize modeled cost or maximize proceeds, at fixed per-unit fees and integer sizes."""
    cutoff = aware_timestamp(request["as_of"])
    buy = request["side"] == "BUY"
    side = "ask" if buy else "bid"
    limit = _money(request["limit_usd"])
    books = {quote["source"]: quote for quote in quotes}
    if len(books) != len(quotes) or set(books) != {v["source"] for v in request["venues"]}:
        raise ValueError("each selected venue requires exactly one saved quote")
    candidates = []
    with localcontext() as ctx:
        ctx.prec = 60
        for venue in request["venues"]:
            quote = books[venue["source"]]
            age = cutoff.value - aware_timestamp(quote["event_at"]).value
            if (quote["kind"] != "QUOTE" or quote["classification"] != "SYNTHETIC" or quote["currency"] != "USD"
                    or any(quote[k] != request[k] for k in ("feed", "instrument_id"))
                    or aware_timestamp(quote["knowledge_at"]) > cutoff or age < 0):
                raise ValueError("incompatible venue evidence")
            price = _money(format(Decimal(str(quote[side])), "f"))
            size = quote[side + "_size"]
            if not size.is_integer():
                raise ValueError("whole displayed units required")
            fee = _money(venue["fee_usd_per_unit"])
            net = price + fee if buy else price - fee
            if age > request["max_quote_age_ns"]:
                state = "STALE"
            elif not size:
                state = "NO_DISPLAYED_SIZE"
            elif (net > limit if buy else net < limit):
                state = "OUTSIDE_ALL_IN_LIMIT"
            else:
                state = "ELIGIBLE"
            candidates.append({**venue, "event_hash": quote["event_hash"], "event_at": quote["event_at"],
                               "knowledge_at": quote["knowledge_at"], "age_ns": age, "status": state,
                               "displayed_units": int(size), "price_usd": str(price), "all_in_usd": str(net)})
        candidates.sort(key=lambda r: ((1 if buy else -1)*Decimal(r["all_in_usd"]), r["source"]))
        remaining = request["quantity"]
        gross = fees = Decimal(0)
        for row in candidates:
            units = min(remaining, row["displayed_units"]) if row["status"] == "ELIGIBLE" else 0
            row["proposed_units"] = units
            remaining -= units
            gross += units*Decimal(row["price_usd"])
            fees += units*Decimal(row["fee_usd_per_unit"])
        allocated = request["quantity"] - remaining
        return {"schema_version": VERSION, "request": request, "instrument_id": request["instrument_id"],
                "source": "authored-venue-simulation", "input_classification": "SYNTHETIC",
                "as_of": request["as_of"], "observed_at": min((q["event_at"] for q in quotes), key=aware_timestamp),
                "event_hashes": sorted(q["event_hash"] for q in quotes), "venues": candidates,
                "metrics": {"proposed_units": allocated, "unallocated_units": remaining,
                            "modeled_gross_usd": format(gross, "f"), "modeled_fees_usd": format(fees, "f"),
                            "modeled_cash_change_usd": format((-gross if buy else gross)-fees, "f")},
                "route_state": "COMPLETE" if not remaining else "PARTIAL" if allocated else "UNAVAILABLE",
                "fill_probability": None, "executable_liquidity": "UNKNOWN", "orders_submitted": 0,
                "trading_approved": False, "economically_validated": False}
