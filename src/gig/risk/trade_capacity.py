"""Bound a complete simulated position change by stressed historical bar volume."""
from fractions import Fraction

from gig.checks import integer
from gig.research.entry_capacity import VolumeWindow
from gig.timestamps import aware_timestamp


def capacity_limits(raw: dict) -> dict:
    if not isinstance(raw, dict) or set(raw) != {"bars", "participation_bps", "volume_retained_bps"}:
        raise ValueError("trade_capacity requires bars, participation_bps and volume_retained_bps")
    return {key: integer(raw[key], key, lo, hi) for key, lo, hi in (
        ("bars", 5, 252), ("participation_bps", 1, 1000), ("volume_retained_bps", 1, 10000))}


def assess_changes(dataset: dict, at, marks: dict, planned: list[dict], policy: dict) -> dict | None:
    """Charge the absolute change, including all closing shares in a reversal."""
    terms = capacity_limits(policy)
    window = VolumeWindow(dataset, at, terms["bars"])
    scale = Fraction(terms["volume_retained_bps"] * terms["participation_bps"], 10000**2)
    rows = []
    for order in planned:
        symbol = order["instrument_id"]
        measured = window.measure(symbol)
        if measured is None:
            return None
        _, volumes, evidence = measured
        mark = marks[symbol]
        last = window.panel[window.dates[-1]][symbol]
        if (last["source_sha256"] != mark["source_sha256"]
                or aware_timestamp(last["event_timestamp"]) != aware_timestamp(mark["as_of"])
                or Fraction(str(last["raw_close"])) != Fraction(mark.get("source_price", mark["price"]))):
            return None
        quantity = abs(Fraction(order["target_quantity"]) - Fraction(order["prior_quantity"]))
        if quantity != Fraction(order["quantity"]) or not quantity:
            raise ValueError("inconsistent simulated order delta")
        # Stress both the recent mean and latest bar. A halt cannot be averaged away.
        volume = min(Fraction(sum(volumes), len(volumes)), Fraction(volumes[-1]))
        ceiling = int(volume * scale)
        rows.append({"instrument_id": symbol, "change_units": order["quantity"],
                     "max_units": ceiling, "latest_volume": str(volumes[-1]),
                     "volume_window": evidence, "within_limit": quantity <= ceiling})
    return {"method": "STRESSED_MIN_MEAN_LAST_BAR_V1", "policy": terms, "rows": rows,
            "within_limit": all(r["within_limit"] for r in rows),
            "classification": "MODEL_ESTIMATE", "input_classification": dataset["classification"],
            "executable_liquidity_observed": False, "trading_approved": False}
