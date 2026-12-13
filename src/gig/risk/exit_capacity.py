"""Retrospective whole-lot exit pressure on bars strictly after the observed trigger."""
from __future__ import annotations

from fractions import Fraction

from gig.checks import integer
from gig.research.entry_capacity import _turnover
from gig.timestamps import aware_timestamp


def exit_limits(raw):
    bounds = {"bars": 20, "participation_bps": 1000, "volume_retained_bps": 10000}
    if not isinstance(raw, dict) or set(raw) != set(bounds):
        raise ValueError("exit capacity requires bars, participation_bps and volume_retained_bps")
    return {key: integer(raw[key], key, 1, maximum) for key, maximum in bounds.items()}


def _delay_path(window, terms, lot, units, trigger, mark, side):
    """A retrospective close proxy constrained by each later bar, never a fill."""
    remaining = units
    adverse = Fraction()
    prior = trigger
    slices = []
    for stamp, bar in window:
        if aware_timestamp(bar["event_timestamp"]) <= prior:
            return {"state": "UNKNOWN", "reason": "OVERLAPPING_DECISION_CLOCKS", "shortfall_usd": None}
        prior = aware_timestamp(stamp)
        capacity = _lots(bar, terms, lot)
        applied = min(remaining, capacity)
        remaining -= applied
        # Liquidating a long loses on lower closes. Covering a short loses on higher ones.
        gap = (mark - Fraction(str(bar["raw_close"]))) * (1 if side == "buy" else -1)
        shortfall = gap * applied
        adverse += shortfall
        slices.append({"decision": stamp, "event_at": bar["event_timestamp"], "known_at": bar["available_at"],
                       "bar_sha256": bar["source_sha256"], "close": str(bar["raw_close"]),
                       "capacity_units": str(capacity), "applied_units": str(applied),
                       "remaining_units": str(remaining), "shortfall_usd_fraction": str(shortfall)})
        if not remaining:
            break
    return {"state": "PARTIAL" if remaining else "COMPLETE", "slices": slices,
            "covered_units": str(units - remaining), "remaining_units": str(remaining),
            "covered_shortfall_usd_fraction": str(adverse) if units != remaining else None,
            "shortfall_usd": float(adverse) if not remaining else None}


def _lots(bar, terms, lot):
    numerator = int(bar["volume"]) * terms["participation_bps"] * terms["volume_retained_bps"]
    return numerator // (10**8 * lot) * lot


def assess_exits(dataset, outcome, book, policy, *, delay_review=False):
    """Challenge each exit independently. Volume after a trigger cannot justify its price."""
    terms = exit_limits(policy)
    if delay_review and (dataset["request"]["currency"] != "USD" or dataset["request"]["adjustment"] != "RAW"):
        raise ValueError("exit delay requires a raw USD panel")
    lot = integer(book["request"]["lot_size"], "lot_size", 1, 2**63 - 1)
    if (dataset["dataset_id"] != outcome["outcome_dataset_id"] or outcome["size_id"] != book["size_id"]
            or outcome["mark_method"] != "FROZEN_RAW_ENTRY_V2"):
        raise ValueError("fixed raw marks and matching decision evidence required")
    cutoff = aware_timestamp(outcome["as_of"])
    panel = {}
    for row in dataset["panel_rows"]:
        at = aware_timestamp(row["timestamp"])
        if at > cutoff:
            raise ValueError("outcome panel exceeds scoring cutoff")
        bucket = panel.setdefault(at, {})
        name = row["instrument_id"]
        if name in bucket:
            raise ValueError("duplicate exit window observation")
        bucket[name] = row
    diagnostics = dataset["diagnostics"]
    complete = len(panel) == diagnostics["event_grid_observations"] - diagnostics["decision_after_research_cutoff"]
    dates = sorted(panel)
    positions = {r["instrument_id"]: r for r in book["rows"]}
    if not positions or len(positions) != len(book["rows"]):
        raise ValueError("distinct sized positions required")
    results = []
    for path in outcome["rows"]:
        name = path["instrument_id"]
        position = positions.pop(name, None)
        if not position or path["side"] != position["side"]:
            raise ValueError("exit capacity differs from sized position")
        quantity = Fraction(str(position["quantity"]))
        if quantity <= 0 or quantity % lot:
            raise ValueError("whole sized lots required")
        result = {"instrument_id": name, "units": str(quantity), "state": "UNKNOWN",
                  "reason": "INCOMPLETE_PATH", "trigger": None, "tested_bars": 0,
                  "supported_units": None, "bars_sha256": None, "last_decision": None}
        if delay_review:
            result["delay"] = {"state": "UNKNOWN", "reason": "INCOMPLETE_PATH_OR_VOLUME", "shortfall_usd": None}
        results.append(result)
        if path["outcome"] not in ("STOP_LOSS", "TAKE_PROFIT", "HORIZON"):
            continue
        trigger = aware_timestamp(path["last_observed_at"])
        result.update(trigger=trigger.isoformat(), reason="INCOMPLETE_VOLUME_WINDOW")
        observed = panel.get(trigger, {}).get(name)
        if not complete or not observed:
            continue
        if Fraction(str(observed["raw_close"])) != Fraction(str(path["exit_mark"])):
            raise ValueError("exit trigger mark mismatch")
        later = [at for at in dates if at > trigger][:terms["bars"]]
        window = [(at.isoformat(), panel[at].get(name)) for at in later]
        if len(window) != terms["bars"] or any(not bar for _, bar in window):
            continue
        evidence = _turnover(window)
        if evidence is None:
            continue
        previous = trigger
        capacity = 0
        first = None
        for i, (_, bar) in enumerate(window, 1):
            event = aware_timestamp(bar["event_timestamp"])
            if event <= previous:
                break
            previous = event
            capacity += _lots(bar, terms, lot)
            if first is None and capacity >= quantity:
                first = i
        else:
            if delay_review:
                if path["side"] not in ("buy", "sell"):
                    raise ValueError("unknown exit direction")
                result["delay"] = _delay_path(window, terms, lot, quantity, trigger,
                                              Fraction(str(path["exit_mark"])), path["side"])
            result.update(state="WITHIN_LIMIT" if first else "BREACH",
                          reason=None if first else "INSUFFICIENT_STRESSED_VOLUME",
                          supported_units=str(capacity), tested_bars=len(window), first_sufficient_bar=first,
                          bars_sha256=evidence[1], last_decision=window[-1][0])
    if positions:
        raise ValueError("missing position in exit evaluation")
    states = {r["state"] for r in results}
    extra = {}
    if delay_review:
        complete_delay = all(r["delay"]["state"] == "COMPLETE" for r in results)
        total = (sum((Fraction(r["delay"]["covered_shortfall_usd_fraction"]) for r in results), Fraction())
                 if complete_delay else None)
        extra["delay_review"] = {"method": "LATER_BAR_CLOSE_SHORTFALL_V1",
                                 "shortfall_usd": float(total) if total is not None else None,
                                 "shortfall_usd_fraction": str(total) if total is not None else None,
                                 "scope": "Raw close proxy versus trigger. Excludes spread, impact, carry and corporate actions.",
                                 "execution_observed": False, "trading_approved": False}
    return {**extra, "method": "POST_TRIGGER_WHOLE_LOTS_V1", "policy": terms, "lot_size": str(lot),
            "state": "BREACH" if "BREACH" in states else "UNKNOWN" if "UNKNOWN" in states else "WITHIN_LIMIT",
            "rows": results, "outcome_id": outcome["outcome_id"], "executable_liquidity_observed": False,
            "exit_price_verified": False, "trading_approved": False}
