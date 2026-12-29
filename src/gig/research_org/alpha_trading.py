"""Simulated trading of an approved alpha team study, in whole shares with cash, volume limits and costs.

Each target is sized from data known at one close and filled from the next bar
on. The gap to a book that trades every target at once and for free is split
exactly into waiting, spread, impact, fees, borrow and shares left unfilled.
Nothing here reaches a broker.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from gig import checks
from gig.research_org import alpha_team
from gig.timestamps import aware_timestamp

DEFAULTS: dict[str, float] = {"capital": 1_000_000., "max_participation": .05, "spread_bps": 4., "impact": .5, "fee_bps": .5, "borrow_bps": 50.}
CAUSES = ("waiting", "spread", "impact", "fees", "borrow", "unfilled")
LIMITS = ("FILLS_AT_THE_AVERAGE_OF_OPEN_HIGH_LOW_AND_CLOSE_PLUS_STATED_COSTS. VOLUME_LIMIT_USES_EACH_BARS_FULL_VOLUME. ONE_BORROW_RATE_AND_NO_LOCATES. "
          "NO_INTEREST_ON_CASH. ADJUSTED_PRICES_KEEP_SHARE_COUNTS_IN_ADJUSTED_UNITS")


def terms_from(payload: Any) -> dict[str, float]:
    if payload is None:
        payload = {}
    if not isinstance(payload, dict) or set(payload)-set(DEFAULTS):
        raise ValueError(f"trading terms may only set {', '.join(DEFAULTS)}")
    value, number = {**DEFAULTS, **payload}, checks.number
    return {"capital": number(value["capital"], "capital", low=1000., high=1e12),
            "max_participation": number(value["max_participation"], "max_participation", positive=True, high=.5),
            **{key: number(value[key], key, low=0., high=high) for key, high in (("spread_bps", 1000.), ("impact", 10.), ("fee_bps", 500.), ("borrow_bps", 10_000.))}}


def _known(panel: dict[str, Any], stop: int) -> dict[str, Any]:
    """The panel as it stood at the close of date ``stop``."""
    traded = np.array(panel["dollar_volumes"][max(0, stop-19):stop+1])
    return {"instruments": panel["instruments"], "returns": panel["returns"][:stop+1], "volumes": panel["volumes"][:stop+1],
            "average_dollar_volume": traded.mean(axis=0).tolist()}


def trade(proposal: dict[str, Any], panel: dict[str, Any], terms: dict[str, float]) -> dict[str, Any]:
    """Trade the study's factors from its decision date to the last bar."""
    names, stamps, settings = panel["instruments"], panel["timestamps"], proposal["settings"]
    if names != [row["instrument"] for row in proposal["positions"]]:
        raise ValueError("trading needs the same names as the proposal")
    if proposal["decision_at"] not in stamps:
        raise ValueError("trading window must include the decision date")
    begin = stamps.index(proposal["decision_at"])
    gaps = sum(stamp > proposal["decision_at"] for stamp in panel["dropped_timestamps"])
    if begin == len(stamps)-1:
        return {"state": "WAITING", "days": 0, "dropped_dates": gaps, "reason": "No bar has arrived since the decision."}
    close, fill, dollars = (np.array(panel[key], dtype=float) for key in ("closes", "fills", "dollar_volumes"))
    clock = [aware_timestamp(stamp) for stamp in stamps]
    returns, width = np.array(panel["returns"]), len(names)
    half, fee = terms["spread_bps"]/2e4, terms["fee_bps"]/1e4
    cash, shares, target, frictionless = terms["capital"], np.zeros(width), np.zeros(width), terms["capital"]
    lost = dict.fromkeys(CAUSES, 0.)
    peak, stopped_on, wanted, bought, by_name = cash, None, 0., 0., np.zeros(width)
    days: list[dict[str, Any]] = []
    fills: list[dict[str, Any]] = []
    capped = 0
    for t in range(begin, len(stamps)):
        if t > begin:
            move, gap = close[t]-close[t-1], target-shares
            allowed = np.floor(terms["max_participation"]*dollars[t]/fill[t])
            traded = np.sign(gap)*np.minimum(np.abs(gap), allowed)
            value = np.abs(traded)*fill[t]
            daily = returns[max(0, t-20):t].std(axis=0)
            share = np.divide(value, dollars[t], out=np.zeros(width), where=dollars[t] > 0)
            pushed = value*terms["impact"]*daily*np.sqrt(share)
            shorts = -float(np.minimum(shares, 0.) @ close[t-1])
            rent = shorts*terms["borrow_bps"]/1e4*(clock[t]-clock[t-1]).total_seconds()/(365*86_400)
            costs = {"waiting": float(traded @ (fill[t]-close[t-1])), "spread": float(value.sum()*half), "impact": float(pushed.sum()),
                     "fees": float(value.sum()*fee), "borrow": rent, "unfilled": float((gap-traded) @ move)}
            for cause in CAUSES:
                lost[cause] += costs[cause]
            by_name += shares*move+traded*(close[t]-fill[t])-value*(half+fee)-pushed
            frictionless += float(target @ move)
            cash -= float(traded @ fill[t])+costs["spread"]+costs["impact"]+costs["fees"]+rent
            shares = shares+traded
            bought += float(value.sum())
            capped += int(np.any(np.abs(gap) > allowed))
            for k in np.flatnonzero(traded):
                fills.append({"date": stamps[t], "instrument": names[k], "shares": int(traded[k]), "price": float(fill[t, k]),
                              "cost": float(value[k]*(half+fee)+pushed[k]), "share_of_volume": float(share[k]), "left": int((gap-traded)[k])})
        worth = cash+float(shares @ close[t])
        peak = max(peak, worth)
        fall = 1-worth/peak
        if stopped_on is None and (fall >= settings["drawdown_limit"] or worth <= 0):
            stopped_on = stamps[t]
        if stopped_on is not None:
            target = np.zeros(width)
        elif (t-begin) % settings["horizon"] == 0:
            # Sized at this close; the first share trades on the next bar.
            positions, _, _ = alpha_team.size_book(proposal["survivors"], proposal["expected_ic"], _known(panel, t),
                                                   {**settings, "notional": worth, "max_participation": terms["max_participation"]}, [],
                                                   current=(shares*close[t]/worth).tolist())
            goal = np.array([row["notional"] for row in positions]) if positions else np.zeros(width)
            fresh = np.trunc(goal/close[t])
            wanted += float(np.abs(fresh-shares) @ close[t])
            target = fresh
        held = shares*close[t]
        days.append({"date": stamps[t], "value": worth, "without_costs": frictionless, "cash": cash, "gross": float(np.abs(held).sum()/worth) if worth > 0 else None,
                     "net": float(held.sum()/worth) if worth > 0 else None, "fall": fall})
    ending = days[-1]["value"]
    earned = np.diff([row["value"] for row in days])/np.array([row["value"] for row in days[:-1]])
    paid = sum(lost[cause] for cause in ("waiting", "spread", "impact", "fees"))
    explicit = sum(lost[cause] for cause in ("spread", "impact", "fees"))
    per_dollar = 1e4*explicit/bought if bought else None
    if stopped_on is not None:
        state, reason = "STOPPED_AT_LOSS_LIMIT", f"The book reached its {settings['drawdown_limit']:.0%} loss limit and was closed."
    elif frictionless > terms["capital"] and ending <= terms["capital"]:
        state, reason = "COSTS_TOOK_THE_PROFIT", "The signal made money before costs and none after them."
    else:
        state, reason = "RUNNING", "The simulated book is open."
    spread = float(earned.std(ddof=1)) if len(earned) > 1 else 0.
    return {"state": state, "reason": reason, "days": len(days)-1, "last_date": stamps[-1], "dropped_dates": gaps, "stopped_on": stopped_on,
            "capital": terms["capital"], "ending_value": ending, "profit": ending-terms["capital"], "profit_without_costs": frictionless-terms["capital"],
            "return": ending/terms["capital"]-1, "largest_fall": max(row["fall"] for row in days), "worst_day": float(earned.min()),
            "daily_sharpe": float(earned.mean()/spread) if spread > 0 else None, "largest_gross": max(row["gross"] or 0. for row in days),
            "traded": bought, "fills": len(fills), "days_volume_limit_met": capped, "cost_per_dollar_bps": per_dollar,
            "assumed_cost_bps": settings["cost_bps"], "waiting_bps": 1e4*lost["waiting"]/bought if bought else None,
            "costs_above_assumed": bool(per_dollar is not None and per_dollar > settings["cost_bps"]), "paid": paid,
            "shortfall": [{"cause": cause, "amount": lost[cause]} for cause in CAUSES],
            "holdings": [{"instrument": name, "shares": int(s), "value": float(s*p), "profit": float(gain)}
                         for name, s, p, gain in zip(names, shares, close[-1], by_name, strict=True)],
            "blotter": fills[-200:], "path": days[-500:], "terms": terms, "assumption_limits": LIMITS}
