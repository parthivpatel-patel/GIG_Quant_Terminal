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
    if set(payload) - {"stress"} != {"operation", "instrument_id", "feed", "side", "quantity", "limit_usd",
                        "venues", "as_of", "max_quote_age_ns"} or payload["operation"] != "route":
        raise ValueError("explicit bounded routing assumptions required")
    if "stress" in payload:
        policy = payload["stress"]
        if (not isinstance(policy, dict) or set(policy) != {"retained_depth_bps", "parent_cap_per_venue_bps"}
                or any(type(v) is not int or not 0 <= v <= 10000 for v in policy.values())):
            raise ValueError("explicit depth and venue caps in whole basis points required")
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
        stress = _outages(request, candidates) if "stress" in request else None
        return {**({"stress": stress} if stress is not None else {}), "schema_version": VERSION, "request": request, "instrument_id": request["instrument_id"],
                "source": "authored-venue-simulation", "input_classification": "SYNTHETIC",
                "as_of": request["as_of"], "observed_at": min((q["event_at"] for q in quotes), key=aware_timestamp),
                "event_hashes": sorted(q["event_hash"] for q in quotes), "venues": candidates,
                "metrics": {"proposed_units": allocated, "unallocated_units": remaining,
                            "modeled_gross_usd": format(gross, "f"), "modeled_fees_usd": format(fees, "f"),
                            "modeled_cash_change_usd": format((-gross if buy else gross)-fees, "f")},
                "route_state": "COMPLETE" if not remaining else "PARTIAL" if allocated else "UNAVAILABLE",
                "fill_probability": None, "executable_liquidity": "UNKNOWN", "orders_submitted": 0,
                "trading_approved": False, "economically_validated": False}


def _outages(request, books):
    """Reallocate the original parent independently under each counterfactual."""
    policy = request["stress"]
    target = request["quantity"]
    buy = request["side"] == "BUY"
    cap = target * policy["parent_cap_per_venue_bps"] // 10000

    def scenario(outage):
        remaining = target
        legs = []
        for quote in books:
            if quote["source"] == outage or quote["status"] != "ELIGIBLE":
                continue
            retained = quote["displayed_units"] * policy["retained_depth_bps"] // 10000
            units = min(retained, cap, remaining)
            if units:
                legs.append({"source": quote["source"], "units": units, "all_in_usd": quote["all_in_usd"],
                             "event_hash": quote["event_hash"]})
                remaining -= units
        # Compare only the same first Q units from the unrestricted plan.
        # Unmatched remainder has unknown opportunity cost, never a saving.
        matched = target - remaining
        original = Decimal(0)
        needed = matched
        for quote in books:
            count = min(quote["proposed_units"], needed)
            original += count * Decimal(quote["all_in_usd"])
            needed -= count
        if needed:
            raise ValueError("counterfactual exceeds original displayed capacity")
        amount = sum((leg["units"] * Decimal(leg["all_in_usd"]) for leg in legs), Decimal(0))
        penalty = (amount - original) if buy else (original - amount)
        return {"unavailable_source": outage, "proposed_units": matched, "residual_units": remaining,
                "legs": legs, "modeled_cash_change_usd": format(-amount if buy else amount, "f"),
                "matched_disadvantage_usd": format(penalty, "f") if matched else None,
                "unmatched_opportunity_cost_usd": None}

    full = scenario(None)
    outages = [scenario(q["source"]) for q in books if q["status"] == "ELIGIBLE"]
    return {"version": "displayed-single-outage-v1", "venue_cap_units": cap,
            "retained_depth_bps": policy["retained_depth_bps"], "all_venues": full, "outages": outages,
            "worst_proposed_units": min((row["proposed_units"] for row in outages), default=None),
            "scope": "Independent pre-dispatch exclusions. No queue, replenishment, latency or observed fills.",
            "fill_probability": None, "orders_submitted": 0}
