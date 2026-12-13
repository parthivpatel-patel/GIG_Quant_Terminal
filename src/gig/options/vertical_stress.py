"""Full European spread revaluation at an analyst-selected pre-expiry horizon."""
import math
from decimal import Decimal

from gig.checks import integer
from gig.options.analytics import black_scholes
from gig.timestamps import aware_timestamp


def stress_terms(policy):
    if not isinstance(policy, dict) or set(policy) - {"max_gross_delta_usd"} != {"days", "shocks", "max_loss_usd"}:
        raise ValueError("pre_expiry requires days, shocks and max_loss_usd")
    days = integer(policy["days"], "days", 1, 365)
    shocks = policy["shocks"]
    if not isinstance(shocks, list) or not 2 <= len(shocks) <= 12:
        raise ValueError("two to twelve pre-expiry shocks required")
    pairs = []
    for shock in shocks:
        if not isinstance(shock, dict) or set(shock) != {"spot_bps", "iv_bps"}:
            raise ValueError("each shock requires spot_bps and iv_bps")
        pairs.append((integer(shock["spot_bps"], "relative spot shock", -9500, 50000),
                      integer(shock["iv_bps"], "absolute IV shock", -5000, 5000)))
    if len(set(pairs)) != len(pairs):
        raise ValueError("duplicate pre-expiry shock")
    return days, sorted(pairs)


def reprice(run, long, short, cost, days, pairs):
    """One-unit P&L from crossed entry debit, including fees. No early exit assumption."""
    request = run["request"]
    rate, div = request["rate"], request["dividend_yield"]
    event = aware_timestamp(run["valuation_clock"])
    seconds = (aware_timestamp(long["expiry"]).value - event.value) / 1e9
    remaining = (seconds - days * 86400) / (365 * 86400)
    if remaining <= 0 or long["expiry"] != short["expiry"]:
        raise ValueError("stress horizon must precede the common expiry")
    pnl = []
    delta_usd = []
    for move, shift in pairs:
        spot = run["spot"] * (1 + move / 10000)
        values = []
        deltas = []
        for leg in long, short:
            iv = leg.get("implied_volatility")
            if iv is None or not 0 < iv + shift / 10000 <= 10:
                raise ValueError("unsupported shocked volatility")
            quote = black_scholes(spot, leg["strike"], rate, div, iv + shift / 10000,
                                  remaining, leg["right"] == "CALL")
            values.append(Decimal(str(quote["price"])))
            if not math.isfinite(quote["delta"]):
                raise ValueError("nonfinite modeled delta")
            deltas.append(Decimal(str(quote["delta"])))
        value = values[0] - values[1]
        width = abs(Decimal(str(long["strike"])) - Decimal(str(short["strike"])))
        upper = width * Decimal(str(math.exp(-rate * remaining)))
        if not 0 <= value <= upper:
            raise ValueError("shocked marks violate discounted vertical payoff bounds")
        pnl.append(value * long["multiplier"] - cost)
        delta_usd.append((deltas[0] - deltas[1]) * long["multiplier"] * Decimal(str(spot)))
    return pnl, delta_usd


def gross_delta(groups, counts, pairs):
    """Net only within each underlying at a common shock, then sum independent magnitudes."""
    witness = []
    total = Decimal(0)
    for name in sorted(groups):
        legs = groups[name]
        if not any(counts[i] for i, _ in legs):
            continue
        exposure = [sum((counts[i] * path[j] for i, path in legs), Decimal(0)) for j in range(len(pairs))]
        index = max(range(len(pairs)), key=lambda j: abs(exposure[j]))
        move, shift = pairs[index]
        total += abs(exposure[index])
        witness.append({"underlying_id": name, "spot_bps": move, "iv_bps": shift,
                        "signed_delta_usd": str(exposure[index])})
    return total, witness


def adverse_marks(groups, counts, pairs):
    """Same underlying shares one scenario. Different names can move in opposite directions."""
    witness = []
    total = Decimal(0)
    for name in sorted(groups):
        legs = groups[name]
        if not any(counts[i] for i, _ in legs):
            continue
        outcomes = [sum((counts[i] * row[j] for i, row in legs), Decimal(0)) for j in range(len(pairs))]
        floor = min(outcomes)
        move, shift = pairs[outcomes.index(floor)]
        total += floor
        witness.append({"underlying_id": name, "spot_bps": move, "iv_bps": shift, "pnl_usd": str(floor)})
    return total, witness
