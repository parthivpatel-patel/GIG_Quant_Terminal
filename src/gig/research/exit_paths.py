"""Close-only exits without retrospectively rebasing a raw fixed-unit position."""
from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from math import isfinite

import pandas as pd


def close_path(position: dict, returns: pd.Series, closes: pd.Series, *, raw: bool,
               horizon: int, stop: Decimal, take: Decimal) -> dict:
    """Keep entry and barriers exact over the stored decimal representations."""
    entry = Fraction(str(position["reference_price"]))
    if entry <= 0 or position["side"] not in ("buy", "sell") or not returns.index.equals(closes.index):
        raise ValueError("invalid close path inputs")
    direction = 1 if position["side"] == "buy" else -1
    lower, upper = -Fraction(stop), Fraction(take)
    wealth = Fraction(1)
    peak = trough = Fraction(0)
    result = {"instrument_id": position["instrument_id"], "side": position["side"],
              "entry_mark": position["reference_price"], "entry_mark_as_of": position["price_asof"],
              "exit_mark": None, "last_observed_at": None, "bars_observed": 0, "path_return": None,
              "best_close_return": None, "worst_close_return": None,
              "outcome": "NO_FORWARD_PATH" if returns.empty else "PARTIAL_PATH", "hit_bar": None,
              "stop_loss_pct": str(stop), "take_profit_pct": str(take), "trading_approved": False}
    for i, (stamp, step, mark) in enumerate(zip(returns.index, returns, closes, strict=True), 1):
        # An unavailable adjacent return still marks a broken observation chain.
        if i > horizon or pd.isna(step) or not isfinite(step) or pd.isna(mark) or not isfinite(mark):
            break
        if mark <= 0 or step < -1:
            raise ValueError("invalid forward market observation")
        if raw:
            # A subsequent vintage may revise the denominator of return_1.
            # It must never revise the mark at which the book was sized.
            wealth = Fraction(str(mark)) / entry
            result["exit_mark"] = str(mark)
        else:
            wealth *= 1 + Fraction(str(step))
        change = direction * (wealth - 1)
        peak, trough = max(peak, change), min(trough, change)
        result.update(bars_observed=i, path_return=float(change), last_observed_at=stamp.isoformat(),
                      best_close_return=float(peak), worst_close_return=float(trough))
        if change <= lower or change >= upper:
            result.update(outcome="STOP_LOSS" if change <= lower else "TAKE_PROFIT", hit_bar=i)
            break
        if i == horizon:
            result["outcome"] = "HORIZON"
    return result
