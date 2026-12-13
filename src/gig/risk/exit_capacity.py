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


def assess_exits(dataset, outcome, book, policy):
    """Challenge each exit independently. Volume after a trigger cannot justify its price."""
    terms = exit_limits(policy)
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
            numerator = int(bar["volume"]) * terms["participation_bps"] * terms["volume_retained_bps"]
            capacity += numerator // (10**8 * lot) * lot
            if first is None and capacity >= quantity:
                first = i
        else:
            result.update(state="WITHIN_LIMIT" if first else "BREACH",
                          reason=None if first else "INSUFFICIENT_STRESSED_VOLUME",
                          supported_units=str(capacity), tested_bars=len(window), first_sufficient_bar=first,
                          bars_sha256=evidence[1], last_decision=window[-1][0])
    if positions:
        raise ValueError("missing position in exit evaluation")
    states = {r["state"] for r in results}
    return {"method": "POST_TRIGGER_WHOLE_LOTS_V1", "policy": terms, "lot_size": str(lot),
            "state": "BREACH" if "BREACH" in states else "UNKNOWN" if "UNKNOWN" in states else "WITHIN_LIMIT",
            "rows": results, "outcome_id": outcome["outcome_id"], "executable_liquidity_observed": False,
            "exit_price_verified": False, "trading_approved": False}
