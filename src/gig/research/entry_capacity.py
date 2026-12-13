"""Retrospective matched gross entry budgets from earlier admitted bar observations."""
from __future__ import annotations

import hashlib
import json
import re
from decimal import ROUND_DOWN, Decimal, localcontext
from fractions import Fraction
from statistics import median

from gig.checks import integer
from gig.timestamps import aware_timestamp


def capacity_policy(policy):
    if not isinstance(policy, dict) or set(policy) != {"gross_usd", "prior_bars", "participation_bps"}:
        raise ValueError("complete gross entry capacity assumptions required")
    return {"gross_usd": integer(policy["gross_usd"], "gross_usd", 1, 10**10),
            "prior_bars": integer(policy["prior_bars"], "prior_bars", 5, 60),
            "participation_bps": integer(policy["participation_bps"], "participation_bps", 1, 1000)}


def _turnover(rows):
    evidence = []
    dollars = []
    for stamp, row in rows:
        if not row or "volume" not in row or "raw_close" not in row:
            return None
        if not all(isinstance(row.get(key), str) and re.fullmatch("[a-f0-9]{64}", row[key])
                   for key in ("source_sha256", "universe_sha256")):
            return None
        when = aware_timestamp(stamp)
        if not aware_timestamp(row["event_timestamp"]) <= aware_timestamp(row["available_at"]) <= when:
            return None
        volume = str(row["volume"])
        price = str(row["raw_close"])
        if (not re.fullmatch("[0-9]{1,20}", volume) or len(price) > 48
                or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?", price)
                or not 0 < Fraction(price) <= 10**12):
            return None
        dollars.append(Fraction(price)*int(volume))
        evidence.append([stamp, row["event_timestamp"], row["available_at"], row["source_sha256"],
                         row["universe_sha256"], price, volume])
    return dollars, hashlib.sha256(json.dumps(evidence, separators=(",", ":")).encode()).hexdigest()


def _capacity(rows, bps, count):
    seen = _turnover(rows)
    if seen is None:
        return None
    dollars, digest = seen
    # Half the gross dollars on each side, split equally among tied extremes.
    return median(dollars)*2*count*bps/10000, digest


def conservative_amount(value: Fraction) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 38
        ctx.rounding = ROUND_DOWN
        return Decimal(value.numerator) / Decimal(value.denominator)


class VolumeWindow:
    """Use the saved decision grid. A zero is an observation and a gap is unknown."""

    def __init__(self, dataset: dict, at, lookback: int):
        self.bars = integer(lookback, "adv_lookback_bars", 5, 252)
        self.panel: dict[str, dict[str, dict]] = {}
        cutoff = aware_timestamp(at)
        for row in dataset["panel_rows"]:
            stamp = row["timestamp"]
            if aware_timestamp(stamp) > cutoff:
                continue
            bucket = self.panel.setdefault(stamp, {})
            if row["instrument_id"] in bucket:
                raise ValueError("duplicate name in volume window")
            bucket[row["instrument_id"]] = row
        self.dates = sorted(self.panel, key=aware_timestamp)[-self.bars:]
        self.currency = dataset["request"].get("currency")
        # The panel alone cannot locate an entirely absent event. Never backfill it.
        diag = dataset["diagnostics"]
        expected = diag["event_grid_observations"] - diag["decision_after_research_cutoff"]
        self.complete = len(self.panel) == expected

    def measure(self, symbol: str) -> tuple[Decimal, list[int], dict] | None:
        if self.currency != "USD" or not self.complete or len(self.dates) != self.bars:
            return None
        rows = [(stamp, self.panel[stamp].get(symbol)) for stamp in self.dates]
        seen = _turnover(rows)
        if seen is None:
            return None
        dollars, digest = seen
        volumes = [int(row["volume"]) for _, row in rows if row is not None]
        amount = conservative_amount(sum(dollars, Fraction()) / self.bars)
        return amount, volumes, {"method": "MEAN_RAW_CLOSE_TIMES_VOLUME_PER_PANEL_BAR_V1",
                                 "instrument_id": symbol, "bars": self.bars, "bars_sha256": digest,
                                 "first_decision": self.dates[0], "last_decision": self.dates[-1],
                                 "zero_volume_bars": volumes.count(0), "execution_capacity_verified": False}


def entry_challenge(dataset, validation, policy):
    """Both counterfactuals must fit at the same scale, without dropping missing bars."""
    assumptions = capacity_policy(policy)
    report = {"method": "MATCHED_PRIOR_DOLLAR_VOLUME_V1", "state": "UNKNOWN", "policy": assumptions,
              "windows": [], "max_matched_gross_usd": None, "trading_approved": False,
              "scope": "Median raw close times volume on earlier panel bars only. Equal notional within each side. "
                       "Whole gross USD proxy. No actual fills, exit capacity, borrow, spread or depth evidence."}
    trips = validation["round_trips"].get("positions")
    if not trips:
        return {**report, "reason": "NO_MATCHED_POSITIONS"}
    if dataset.get("request", {}).get("currency") != "USD":
        return {**report, "reason": "USD_INPUT_REQUIRED"}
    panel = {}
    for row in dataset.get("panel_rows", []):
        stamp, symbol = row["timestamp"], row["instrument_id"]
        bucket = panel.setdefault(stamp, {})
        if symbol in bucket:
            raise ValueError("duplicate panel bar in capacity evidence")
        bucket[symbol] = row
    times = sorted(panel, key=aware_timestamp)
    index = {stamp: i for i, stamp in enumerate(times)}
    bars = assumptions["prior_bars"]
    windows = []
    for trip in trips:
        stamp = trip["timestamp"]
        end = index.get(stamp, -1)
        if end < bars or aware_timestamp(times[end-1]) >= aware_timestamp(stamp):
            return {**report, "reason": "INCOMPLETE_PRIOR_GRID", "unavailable_at": stamp}
        dates = times[end-bars:end]
        window = {"timestamp": stamp, "first_bar": dates[0], "last_bar": dates[-1]}
        for book in ("frozen", "equal"):
            bounds = []
            for side in ("long", "short"):
                names = trip[book][side]
                for name in names:
                    result = _capacity([(date, panel[date].get(name)) for date in dates],
                                       assumptions["participation_bps"], len(names))
                    if result is None:
                        return {**report, "reason": "INCOMPLETE_PRIOR_TURNOVER", "unavailable_at": stamp,
                                "instrument_id": name, "book": book}
                    bounds.append((result[0], name, side, result[1]))
            cap, name, side, digest = min(bounds)
            window[book] = {"max_gross_usd": cap.numerator // cap.denominator,
                            "binding_instrument": name, "side": side, "prior_bars_sha256": digest}
        windows.append(window)
    maximum, stamp, book = min((w[key]["max_gross_usd"], w["timestamp"], key)
                               for w in windows for key in ("frozen", "equal"))
    fits = maximum >= assumptions["gross_usd"]
    return {**report, "windows": windows, "state": "PASS" if fits else "ABSTAIN",
            "reason": None if fits else "INSUFFICIENT_MATCHED_ENTRY_CAPACITY",
            "binding_at": stamp, "binding_book": book, "max_matched_gross_usd": maximum}
