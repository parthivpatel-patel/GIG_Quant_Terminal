"""Yield-curve factors, policy-rate expectations and event-probability research.

Inputs are supplied quotes. Market-implied probabilities mix expectations with
risk premia, so none of these outputs is a forecast of what will happen.
"""
from __future__ import annotations

import calendar
import math
import re
from datetime import date

import numpy as np
from scipy.optimize import minimize

from gig import checks


def _loadings(tenor: np.ndarray, decays: tuple[float, ...]) -> np.ndarray:
    columns = [np.ones(len(tenor))]
    for i, decay in enumerate(decays):
        x = tenor*decay
        slope = -np.expm1(-x)/x
        if not i:
            columns.append(slope)
        columns.append(slope-np.exp(-x))
    return np.column_stack(columns)


def fit_yield_curve(tenors, yields, *, model="NELSON_SIEGEL") -> dict:
    """Nelson-Siegel or Svensson factors by least squares, with forwards and discount factors.

    Yields are continuously compounded zero rates in decimals. Par yields are not
    zero rates; fitting them describes the par curve only.
    """
    t = checks.array(tenors, "tenors", dimensions=1, maximum=64, minimum=4)
    y = checks.array(yields, "yields", dimensions=1, maximum=64, minimum=4)
    if model not in ("NELSON_SIEGEL", "SVENSSON"):
        raise ValueError("model must be NELSON_SIEGEL or SVENSSON")
    needed = 5 if model == "NELSON_SIEGEL" else 7
    if t.shape != y.shape or t.min() <= 0 or t.max() > 100 or len(np.unique(t)) != len(t) or np.abs(y).max() > 1 or len(t) < needed:
        raise ValueError(f"{model} needs at least {needed} distinct tenors up to 100 years with decimal yields within one")

    def solve(decays: tuple[float, ...]) -> tuple[np.ndarray, float]:
        x = _loadings(t, decays)
        beta = np.linalg.lstsq(x, y, rcond=None)[0]
        return beta, float(((y-x @ beta)**2).sum())

    grid = np.geomspace(.05, 4., 40)
    candidates: list[tuple[float, ...]] = [(float(a),) for a in grid] if model == "NELSON_SIEGEL" else [
        (float(a), float(b)) for a in grid[::2] for b in grid[::2] if b < .8*a]
    start = min(candidates, key=lambda decays: solve(decays)[1])

    def objective(logs: np.ndarray) -> float:
        decays = tuple(float(math.exp(v)) for v in np.clip(logs, math.log(.01), math.log(20.)))
        if len(decays) == 2 and abs(math.log(decays[0]/decays[1])) < .1:
            return 1e6
        return solve(decays)[1]*1e8

    found = minimize(objective, np.log(start), method="Nelder-Mead", options={"xatol": 1e-9, "fatol": 1e-14, "maxiter": 2000})
    decays = tuple(float(math.exp(v)) for v in np.clip(found.x, math.log(.01), math.log(20.)))
    beta, error = solve(decays)
    if solve(start)[1] < error:
        decays = start
        beta, error = solve(decays)
    fitted = _loadings(t, decays) @ beta
    points = np.array(sorted({.25, .5, 1., 2., 3., 5., 7., 10., 20., 30.} & {p for p in (.25, .5, 1., 2., 3., 5., 7., 10., 20., 30.)
                                                                       if t.min() <= p <= t.max()}))
    curve = []
    for point in points:
        x = np.array([point*d for d in decays])
        forward = beta[0]+beta[1]*math.exp(-x[0])+sum(beta[2+i]*v*math.exp(-v) for i, v in enumerate(x))
        zero = float((_loadings(np.array([point]), decays) @ beta)[0])
        curve.append({"tenor": float(point), "zero_rate": zero, "instantaneous_forward": float(forward),
                      "discount_factor": math.exp(-zero*point)})
    worst = int(np.abs(fitted-y).argmax())
    condition = float(np.linalg.cond(_loadings(t, decays)))
    return {"method": f"{model}_LEAST_SQUARES", "quotes": len(t), "level": float(beta[0]), "slope": float(beta[1]),
            "curvature": float(beta[2]), "second_curvature": float(beta[3]) if len(beta) > 3 else None,
            "decays": list(decays), "short_rate": float(beta[0]+beta[1]), "rmse_bps": 1e4*math.sqrt(error/len(t)),
            "fitted": fitted.tolist(), "residual_bps": (1e4*(y-fitted)).tolist(), "largest_residual_tenor": float(t[worst]),
            "curve": curve, "loading_condition_number": condition,
            "factor_state": "STABLE" if condition < 1e3 else "WEAKLY_IDENTIFIED",
            "negative_forward_present": bool(any(row["instantaneous_forward"] < 0 for row in curve)),
            "assumption_limits": "INPUTS_TREATED_AS_CONTINUOUS_ZERO_RATES_NOT_ARBITRAGE_FREE_OVER_TIME",
            "classification": "MODEL_ESTIMATE"}


def policy_expectations(current_rate, meetings, *, move_size=.0025) -> dict:
    """Policy-rate change implied at each meeting by monthly average-rate futures.

    Each entry gives a meeting date and the contract price for that month, or
    the following month when the meeting falls in the last week. A contract
    settles to 100 minus the month's average rate in percent. The new rate
    applies from the day after the meeting.
    """
    rate = checks.number(current_rate, "current_rate", low=-.05, high=.5)
    size = checks.number(move_size, "move_size", positive=True, high=.02)
    if not isinstance(meetings, list) or not 1 <= len(meetings) <= 12:
        raise ValueError("meetings must list 1 to 12 entries")
    rows, before, previous = [], rate, None
    for row in meetings:
        if not isinstance(row, dict) or not {"date", "price"} <= set(row) <= {"date", "price", "contract"}:
            raise ValueError("each meeting needs date and price; contract is optional")
        if not isinstance(row["date"], str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["date"]):
            raise ValueError("meeting date must be an ISO date")
        when = date.fromisoformat(row["date"])
        if previous is not None and (when.year, when.month) <= (previous.year, previous.month):
            raise ValueError("meetings must be in order with at most one per month")
        contract = row.get("contract", "MEETING_MONTH")
        if contract not in ("MEETING_MONTH", "NEXT_MONTH"):
            raise ValueError("contract must be MEETING_MONTH or NEXT_MONTH")
        average = (100-checks.number(row["price"], "price", low=50., high=105.))/100
        length = calendar.monthrange(when.year, when.month)[1]
        after_days = length-when.day
        if contract == "NEXT_MONTH":
            after = average
        elif after_days < 7:
            raise ValueError("fewer than seven days follow this meeting; supply the NEXT_MONTH contract")
        else:
            after = (average*length-before*when.day)/after_days
        change = after-before
        steps = change/size
        low = math.floor(steps+1e-9)
        upper = min(max(steps-low, 0.), 1.)
        rows.append({"date": row["date"], "contract": contract, "implied_rate_after": after, "implied_change_bps": 1e4*change,
                     "outcomes": [{"change_bps": 1e4*size*low, "probability": 1-upper},
                                  {"change_bps": 1e4*size*(low+1), "probability": upper}],
                     "cumulative_change_bps": 1e4*(after-rate),
                     "price_sensitivity_bps": 1. if contract == "NEXT_MONTH" else length/after_days})
        before, previous = after, when
    return {"method": "AVERAGE_RATE_FUTURES_MEETING_DECOMPOSITION", "current_rate": rate, "meetings": rows,
            "first_change_bps": rows[0]["implied_change_bps"], "total_change_bps": rows[-1]["cumulative_change_bps"],
            "final_implied_rate": rows[-1]["implied_rate_after"], "moves_priced": rows[-1]["cumulative_change_bps"]/(1e4*size),
            "assumption_limits": "TWO_ADJACENT_OUTCOMES_PER_MEETING_RISK_PREMIA_AND_CONVEXITY_INCLUDED_NO_INTERMEETING_MOVES",
            "classification": "MODEL_ESTIMATE"}


def event_probability(markets, *, history=None, extremize=1.) -> dict:
    """Pool several markets' prices for one set of mutually exclusive outcomes.

    Each market quotes a bid and ask in [0, 1] for every outcome. Midpoints are
    normalized within a market, then pooled as weighted log odds. Supplied
    history of past forecasts scores the pool's calibration.
    """
    if not isinstance(markets, list) or not 1 <= len(markets) <= 32:
        raise ValueError("markets must list 1 to 32 entries")
    power = checks.number(extremize, "extremize", positive=True, high=5.)
    outcomes: list[str] | None = None
    names, weights, tables, books = set(), [], [], []
    for market in markets:
        if not isinstance(market, dict) or set(market) != {"name", "weight", "quotes"} or not isinstance(market["quotes"], dict):
            raise ValueError("each market needs exactly name, weight and quotes")
        if not isinstance(market["name"], str) or not 1 <= len(market["name"]) <= 64 or market["name"] in names:
            raise ValueError("market names must be distinct short strings")
        names.add(market["name"])
        keys = sorted(market["quotes"])
        if outcomes is None:
            outcomes = keys
        if keys != outcomes or not 2 <= len(keys) <= 32:
            raise ValueError("every market must quote the same 2 to 32 outcomes")
        quotes = np.empty((len(keys), 2))
        for i, key in enumerate(keys):
            quote = market["quotes"][key]
            if not isinstance(quote, dict) or set(quote) != {"bid", "ask"}:
                raise ValueError("each quote needs exactly bid and ask")
            quotes[i] = [checks.number(quote[side], side, low=0., high=1.) for side in ("bid", "ask")]
        if (quotes[:, 0] > quotes[:, 1]).any() or quotes[:, 1].min() <= 0:
            raise ValueError("bids must not exceed asks and every ask must be positive")
        weights.append(checks.number(market["weight"], "weight", positive=True, high=1e12))
        tables.append(quotes)
        middle = np.clip(quotes.mean(axis=1), 1e-4, 1-1e-4)
        books.append({"name": market["name"], "ask_total": float(quotes[:, 1].sum()), "bid_total": float(quotes[:, 0].sum()),
                      "overround": float(quotes[:, 1].sum()-1), "probabilities": (middle/middle.sum()).tolist(),
                      "internal_arbitrage": bool(quotes[:, 1].sum() < 1 or quotes[:, 0].sum() > 1)})
    assert outcomes is not None
    share = np.array(weights)/sum(weights)
    logs = np.log(np.array([book["probabilities"] for book in books]))
    pooled = np.exp(power*(share @ logs))
    pooled /= pooled.sum()
    best_ask, best_bid = np.min([t[:, 1] for t in tables], axis=0), np.max([t[:, 0] for t in tables], axis=0)
    spread = np.array([book["probabilities"] for book in books])
    result = {"method": "WEIGHTED_LOG_POOL_OF_NORMALIZED_MARKET_PRICES", "outcomes": outcomes, "markets": books,
              "probabilities": dict(zip(outcomes, pooled.tolist(), strict=True)), "most_likely": outcomes[int(pooled.argmax())],
              "most_likely_probability": float(pooled.max()), "largest_disagreement": float(np.ptp(spread, axis=0).max()),
              "effective_markets": float(1/np.sum(share**2)), "best_ask_total": float(best_ask.sum()), "best_bid_total": float(best_bid.sum()),
              "cross_market_price_gap": max(1-float(best_ask.sum()), float(best_bid.sum())-1, 0.),
              "entropy_bits": float(-(pooled*np.log2(pooled)).sum()), "calibration": None,
              "assumption_limits": "SAME_RESOLUTION_RULES_ASSUMED_FEES_AND_RISK_PREMIA_NOT_REMOVED", "classification": "MODEL_ESTIMATE"}
    if history is not None:
        if not isinstance(history, list) or not 20 <= len(history) <= 20000 or any(
                not isinstance(row, dict) or set(row) != {"probability", "occurred"} or not isinstance(row["occurred"], bool) for row in history):
            raise ValueError("history needs 20 to 20000 entries of probability and a boolean occurred")
        p = np.array([checks.number(row["probability"], "probability", low=0., high=1.) for row in history])
        hit = np.array([float(row["occurred"]) for row in history])
        base = float(hit.mean())
        order = np.array_split(np.argsort(p, kind="stable"), min(10, len(p)//10))
        bins = [{"forecasts": len(i), "mean_probability": float(p[i].mean()), "observed_rate": float(hit[i].mean())} for i in order]
        brier, reference = float(((p-hit)**2).mean()), base*(1-base)
        safe = np.clip(p, 1e-6, 1-1e-6)
        result["calibration"] = {
            "forecasts": len(p), "brier_score": brier, "base_rate": base,
            "brier_skill": 1-brier/reference if reference > 0 else None,
            "log_loss": float(-(hit*np.log(safe)+(1-hit)*np.log(1-safe)).mean()),
            "calibration_error": float(sum(b["forecasts"]*abs(b["mean_probability"]-b["observed_rate"]) for b in bins)/len(p)), "bins": bins}
    return result
