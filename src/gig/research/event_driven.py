"""Event studies across many names, post-event drift, and cointegrated baskets.

Each event is measured against a market model fitted before its own window.
Chance is judged by moving whole event dates to other dates, which keeps names
that share a date together. Holding periods and basket weights are chosen on
earlier dates and scored on later ones.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from gig import checks

MAX_EVENTS = 1000


def _panel(returns: Any, market: Any) -> tuple[np.ndarray, np.ndarray]:
    r = checks.array(returns, "returns", dimensions=2, maximum=400_000)
    if not 60 <= len(r) <= 5000 or not 1 <= r.shape[1] <= 300 or r.min() <= -1:
        raise ValueError("returns need 60 to 5000 periods and 1 to 300 names, each above -100 percent")
    if market is None:
        if r.shape[1] < 5:
            raise ValueError("supply market returns when there are fewer than five names")
        return r, r.mean(axis=1)
    m = checks.array(market, "market", dimensions=1, maximum=5000)
    if len(m) != len(r):
        raise ValueError("market must have one return per period")
    return r, m


def _admit_events(events: Any, shape: tuple[int, int], *, surprise: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if not isinstance(events, list) or not 1 <= len(events) <= MAX_EVENTS:
        raise ValueError(f"events must list 1 to {MAX_EVENTS} records")
    when, asset, size = [], [], []
    for event in events:
        if not isinstance(event, dict) or not {"period", "asset"} <= set(event) <= {"period", "asset", "surprise"} or (surprise and "surprise" not in event):
            raise ValueError("each event needs period and asset" + (" and surprise" if surprise else ", with surprise optional"))
        when.append(checks.integer(event["period"], "period", 0, shape[0]-1))
        asset.append(checks.integer(event["asset"], "asset", 0, shape[1]-1))
        size.append(checks.number(event["surprise"], "surprise") if "surprise" in event else 0.)
    if len(set(zip(when, asset, strict=True))) != len(when):
        raise ValueError("an asset can have one event per period")
    order = np.lexsort((asset, when))
    return np.array(when)[order], np.array(asset)[order], np.array(size)[order]


def _abnormal(r: np.ndarray, m: np.ndarray, first: int, last: int, estimation: int) -> np.ndarray:
    """Abnormal returns for an event at every date: ``[date, name, offset]``. The fit ends before the window opens.

    Dates without room for the fit and the window are NaN.
    """
    periods, names = r.shape
    output = np.full((periods, names, last-first+1), np.nan)
    ones = np.ones(periods+1)
    ones[0] = 0.
    totals = [np.vstack([np.zeros(x.shape[1]), np.cumsum(x, axis=0)]) for x in (m[:, None], (m*m)[:, None], r, r*m[:, None])]
    for t in range(estimation-first, periods-last):
        a, b = t+first-estimation, t+first
        sm, smm, sr, srm = (x[b]-x[a] for x in totals)
        spread = smm-sm*sm/estimation
        beta = np.divide(srm-sr*sm/estimation, spread, out=np.zeros(names), where=spread > 1e-18)
        alpha = (sr-beta*sm)/estimation
        window = slice(t+first, t+last+1)
        output[t] = (r[window]-alpha-np.outer(m[window], beta)).T
    return output


def _placebo(when: np.ndarray, eligible: np.ndarray, draws: int, rng: np.random.Generator) -> np.ndarray:
    """New dates for every event, one row per draw. Events that shared a date still do."""
    dates, group = np.unique(when, return_inverse=True)
    if len(eligible) < 2*len(dates):
        raise ValueError("too few other dates to judge these events; add history or shorten the window")
    return np.stack([rng.choice(eligible, len(dates), replace=False)[group] for _ in range(draws)])


def event_study_panel(returns, events, *, market=None, before=5, after=10, estimation=60, replications=1000, seed=0) -> dict:
    """Average abnormal return around many events, optionally signed by their surprise."""
    r, m = _panel(returns, market)
    lead, trail = checks.integer(before, "before", 0, 60), checks.integer(after, "after", 0, 120)
    fit, draws = checks.integer(estimation, "estimation", 20, 500), checks.integer(replications, "replications", 200, 5000)
    when, asset, surprise = _admit_events(events, r.shape, surprise=False)
    rng = np.random.default_rng(checks.integer(seed, "seed", 0, 2**32-1))
    abnormal = _abnormal(r, m, -lead, trail, fit)
    eligible = np.flatnonzero(np.isfinite(abnormal[:, 0, 0]))
    usable = np.isin(when, eligible)
    if usable.sum() < 5:
        raise ValueError("at least five events need a full fit and window inside the data")
    signed = bool(np.any(surprise))
    sign = np.sign(surprise) if signed else np.ones(len(when))
    usable &= sign != 0
    when, asset, sign = when[usable], asset[usable], sign[usable]
    if len(when) < 5:
        raise ValueError("at least five usable events need a nonzero surprise")
    windows = abnormal[when, asset]*sign[:, None]
    mean, moved = windows.mean(axis=0), _placebo(when, eligible, draws, rng)
    placebo = np.stack([(abnormal[row, asset]*sign[:, None]).mean(axis=0) for row in moved])

    def chance(columns: slice) -> tuple[float, float]:
        value, null = float(mean[columns].sum()), placebo[:, columns].sum(axis=1)
        null = null-null.mean()
        return value, (1+int((np.abs(null) >= abs(value)-1e-15).sum()))/(1+draws)

    parts = {"before_event": slice(0, lead), "on_event": slice(lead, lead+1), "after_event": slice(lead+1, None)}
    periods = [{"part": name, "abnormal_return": value, "chance": p} for name, columns in parts.items() if mean[columns].size
               for value, p in [chance(columns)]]
    running, band = np.cumsum(mean), np.quantile(np.cumsum(placebo-placebo.mean(axis=0), axis=1), [.025, .975], axis=0)
    totals = windows[:, lead:].sum(axis=1)
    return {"method": "MARKET_MODEL_EVENT_STUDY_WITH_DATE_CLUSTER_PLACEBO", "events": len(when), "event_dates": len(np.unique(when)),
            "events_left_out": len(events)-len(when), "signed_by_surprise": signed, "parts": periods,
            "event_return": periods[1 if lead else 0]["abnormal_return"], "event_chance": periods[1 if lead else 0]["chance"],
            "after_return": periods[-1]["abnormal_return"] if trail else None, "after_chance": periods[-1]["chance"] if trail else None,
            "share_positive": float((totals > 0).mean()), "median_total": float(np.median(totals)),
            "path": [{"offset": k-lead, "abnormal_return": float(mean[k]), "cumulative": float(running[k]), "chance_low": float(band[0, k]),
                      "chance_high": float(band[1, k])} for k in range(len(mean))],
            "assumption_limits": "STABLE_BETA_FROM_THE_FIT_WINDOW. OVERLAPPING_WINDOWS_ARE_NOT_SEPARATED. ASSOCIATION_NOT_CAUSE"}


def event_drift(returns, events, *, market=None, holds=None, delay=1, estimation=60, cost_bps=5., holdout=.4, replications=1000, seed=0) -> dict:
    """Trade in the direction of each surprise. The holding period is chosen on earlier events and scored on later ones."""
    r, m = _panel(returns, market)
    spans = [1, 5, 10, 20] if holds is None else holds
    if not isinstance(spans, list) or not 1 <= len(spans) <= 8:
        raise ValueError("holds must list 1 to 8 holding periods")
    spans = sorted({checks.integer(h, "holds", 1, 120) for h in spans})
    wait, fit = checks.integer(delay, "delay", 1, 20), checks.integer(estimation, "estimation", 20, 500)
    cost = checks.number(cost_bps, "cost_bps", low=0., high=500.)/1e4
    share, draws = checks.number(holdout, "holdout", low=.2, high=.6), checks.integer(replications, "replications", 200, 5000)
    rng = np.random.default_rng(checks.integer(seed, "seed", 0, 2**32-1))
    when, asset, surprise = _admit_events(events, r.shape, surprise=True)
    longest = wait+spans[-1]-1
    # The beta fit stops at the event date, so nothing after the event sizes the hedge.
    abnormal = _abnormal(r, m, 1, longest, fit)
    eligible = np.flatnonzero(np.isfinite(abnormal[:, 0, 0]))
    usable = np.isin(when, eligible) & (surprise != 0)
    when, asset, sign = when[usable], asset[usable], np.sign(surprise[usable])
    dates = np.unique(when)
    if len(dates) < 20:
        raise ValueError("at least twenty usable event dates are needed")
    split = dates[int(len(dates)*(1-share))]
    # Positions opened before the split must also close before it.
    early, late = when+longest < split, when >= split
    if early.sum() < 10 or late.sum() < 8:
        raise ValueError("both the earlier and later groups need more events")

    def trade(rows: np.ndarray, names: np.ndarray, hold: int, signs: np.ndarray) -> np.ndarray:
        return signs*abnormal[rows, names, wait-1:wait-1+hold].sum(axis=1)-2*cost

    choices: list[dict[str, Any]] = []
    for hold in spans:
        by_date = [trade(when[early], asset[early], hold, sign[early])[when[early] == date].mean() for date in np.unique(when[early])]
        spread = float(np.std(by_date, ddof=1)) if len(by_date) > 1 else 0.
        choices.append({"hold": hold, "earlier_mean": float(np.mean(by_date)), "earlier_t": float(np.mean(by_date)/spread*math.sqrt(len(by_date))) if spread else 0.,
                        "later_mean": float(trade(when[late], asset[late], hold, sign[late]).mean())})
    hold = int(max(choices, key=lambda row: (row["earlier_t"], -row["hold"]))["hold"])
    later = trade(when[late], asset[late], hold, sign[late])
    moved = _placebo(when[late], eligible[eligible >= split], draws, rng)
    null = np.array([trade(row, asset[late], hold, sign[late]).mean() for row in moved])
    # Under no drift a trade earns its cost, so the placebo is centred there.
    chance = (1+int((null-null.mean()-2*cost >= later.mean()-1e-15).sum()))/(1+draws)
    book = np.zeros(len(r)-split)
    active = np.zeros(len(r)-split)
    for t, k, s in zip(when[late], asset[late], sign[late], strict=True):
        days = slice(t+wait-split, t+wait+hold-split)
        book[days] += s*abnormal[t, k, wait-1:wait-1+hold]-2*cost/hold
        active[days] += 1
    daily = np.divide(book, active, out=np.zeros_like(book), where=active > 0)
    wealth = np.cumprod(1+daily)
    return {"method": "SURPRISE_DRIFT_WITH_HOLD_CHOSEN_ON_EARLIER_EVENTS", "events": int(early.sum()+late.sum()), "earlier_events": int(early.sum()),
            "later_events": int(late.sum()), "first_later_period": int(split), "chosen_hold": hold, "choices": choices,
            "later_mean": float(later.mean()), "later_chance": chance, "later_hit_rate": float((later > 0).mean()),
            "state": "HELD_UP" if chance <= .05 and later.mean() > 0 else "NOT_CONFIRMED", "days_invested": float((active > 0).mean()),
            "largest_fall": float((1-wealth/np.maximum.accumulate(np.maximum(wealth, 1.))).max()), "later_return": float(wealth[-1]-1),
            "book": [{"period": int(split+i), "value": float(v), "positions": int(n)} for i, (v, n) in enumerate(zip(wealth, active, strict=True))][-500:],
            "assumption_limits": "MARKET_HEDGE_WITHOUT_FINANCING. ABNORMAL_RETURN_NET_OF_THE_FITTED_INTERCEPT. EQUAL_CAPITAL_PER_ACTIVE_EVENT. "
                                 "EVENT_TIMES_AND_SURPRISES_AS_SUPPLIED"}


# Cointegrated baskets


def _trace(prices: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Johansen trace statistic for no cointegration, with one lag of changes. Batched over leading axes."""
    change = np.diff(prices, axis=-2)
    level, now, past = prices[..., 1:-1, :], change[..., 1:, :], change[..., :-1, :]
    ones = np.ones((*past.shape[:-1], 1))
    z = np.concatenate([past, ones], axis=-1)
    inverse = np.linalg.pinv(z)
    a, b = now-z @ (inverse @ now), level-z @ (inverse @ level)
    n = now.shape[-2]
    s00, s01, s11 = (np.swapaxes(x, -1, -2) @ y/n for x, y in ((a, a), (a, b), (b, b)))
    chol = np.linalg.cholesky(s11)
    half = np.linalg.solve(chol, np.swapaxes(s01, -1, -2))
    values, vectors = np.linalg.eigh(half @ np.linalg.solve(s00, np.swapaxes(half, -1, -2)))
    values = np.clip(values, 0., 1-1e-12)
    top = np.linalg.solve(np.swapaxes(chol, -1, -2), vectors[..., -1:])[..., 0]
    return -n*np.log1p(-values).sum(axis=-1), top


def cointegrated_basket(returns, *, holdout=.4, entry=2., leave=.5, stop=4., cost_bps=5., max_half_life=60., simulations=1000, seed=0) -> dict:
    """Find the most mean-reverting basket on earlier dates and trade it unchanged on later ones."""
    r = checks.array(returns, "returns", dimensions=2, maximum=40_000)
    periods, names = r.shape
    if not 150 <= periods <= 5000 or not 2 <= names <= 8 or r.min() <= -1:
        raise ValueError("returns need 150 to 5000 periods and 2 to 8 names, each above -100 percent")
    share = checks.number(holdout, "holdout", low=.2, high=.6)
    enter = checks.number(entry, "entry", low=.5, high=6.)
    close = checks.number(leave, "leave", low=0., high=5.)
    limit = checks.number(stop, "stop", low=1., high=20.)
    if not close < enter < limit:
        raise ValueError("leave must be below entry and entry below stop")
    cost = checks.number(cost_bps, "cost_bps", low=0., high=500.)/1e4
    slowest = checks.number(max_half_life, "max_half_life", positive=True, high=1000.)
    draws = checks.integer(simulations, "simulations", 200, 2000)
    rng = np.random.default_rng(checks.integer(seed, "seed", 0, 2**32-1))
    logs = np.cumsum(np.log1p(r), axis=0)
    split = int(periods*(1-share))
    early = logs[:split]
    try:
        statistic, vector = _trace(early/np.diff(early, axis=0).std(axis=0))
    except np.linalg.LinAlgError as problem:
        raise ValueError("two names move together exactly; remove one") from problem
    # The trace statistic does not depend on scale or correlation, so independent random walks give its chance distribution.
    null = np.concatenate([_trace(np.cumsum(rng.standard_normal((min(100, draws-i), split, names)), axis=1))[0] for i in range(0, draws, 100)])
    chance = (1+int((null >= float(statistic)).sum()))/(1+draws)
    weights = vector/np.diff(early, axis=0).std(axis=0)
    weights = weights/np.abs(weights).sum()
    weights = weights*(1. if weights[np.argmax(np.abs(weights))] > 0 else -1.)
    spread = logs @ weights
    past = spread[:split]
    centre, scale = float(past.mean()), float(past.std(ddof=1))
    lagged = past[:-1]-past[:-1].mean()
    speed = float(lagged @ np.diff(past)/(lagged @ lagged))
    half_life = math.log(2)/-math.log1p(speed) if -1 < speed < 0 else None
    z = (spread-centre)/scale
    tradable = chance <= .05 and half_life is not None and half_life <= slowest
    position, stopped, trades, held = 0, False, 0, np.zeros(periods)
    for t in range(split, periods):
        if stopped:
            # A spread that broke out must come back inside the exit band before it is traded again.
            stopped = abs(z[t]) > close
        if position and (abs(z[t]) >= limit or position*z[t] >= -close):
            stopped, position = abs(z[t]) >= limit, 0
        elif not position and not stopped and enter <= abs(z[t]) < limit:
            position, trades = (-1 if z[t] > 0 else 1), trades+1
        held[t] = position
    # A position decided at one close earns the next return. Fixed weights, one unit of gross capital.
    book = np.zeros(periods)
    book[split+1:] = held[split:-1]*(r[split+1:] @ weights)
    traded = np.abs(np.diff(held[split-1:], prepend=0.))[1:]
    book[split:] -= traded*cost
    later = book[split:]
    wealth = np.cumprod(1+later)
    spread_error = float(later.std(ddof=1))
    return {"method": "JOHANSEN_BASKET_WITH_LATER_TRADING_TEST", "names": names, "fit_periods": split, "later_periods": periods-split,
            "trace_statistic": float(statistic), "chance": chance, "half_life": half_life, "state": "TRADABLE" if tradable else "NOT_ESTABLISHED",
            "basket_weights": weights.tolist(), "later_return": float(wealth[-1]-1), "later_trades": trades,
            "later_sharpe_per_period": float(later.mean()/spread_error) if spread_error else None,
            "later_largest_fall": float((1-wealth/np.maximum.accumulate(np.maximum(wealth, 1.))).max()), "days_invested": float((held[split:] != 0).mean()),
            "later_spread_drift": float(z[split:].mean()), "latest_z": float(z[-1]),
            "latest_signal": ("LONG_BASKET" if held[-1] > 0 else "SHORT_BASKET" if held[-1] < 0 else "FLAT") if tradable else "NONE",
            "path": [{"period": t, "z": float(z[t]), "position": int(held[t]), "value": float(wealth[t-split])} for t in range(split, periods)][-500:],
            "assumption_limits": "ONE_LAG_OF_CHANGES. FIXED_WEIGHTS_REBALANCED_AT_THE_CLOSE_WITHOUT_REBALANCING_COST. BORROW_AND_FINANCING_NOT_MODELED. "
                                 "SEARCHING_MANY_BASKETS_RAISES_THE_CHANCE_OF_A_FALSE_FIND"}
