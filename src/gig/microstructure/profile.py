"""Volume at price, and which of two unevenly traded series moves first."""
from __future__ import annotations

import math

import numpy as np
from scipy.stats import t as student_t

from gig import checks

STRETCHES = 20


def volume_profile(prices, sizes, *, tick, value_share=.7) -> dict:
    """Volume traded at each price level, its peak, and the narrowest run around the peak holding ``value_share``."""
    p = checks.array(prices, "prices", dimensions=1, maximum=50_000)
    q = checks.array(sizes, "sizes", dimensions=1, maximum=50_000)
    if len(p) != len(q) or p.min() <= 0 or q.min() < 0 or q.sum() <= 0:
        raise ValueError("prices must be positive and sizes nonnegative with some volume, one size per price")
    step, share = checks.number(tick, "tick", positive=True), checks.number(value_share, "value_share", low=.1, high=.99)
    level = np.floor(p/step+.5+1e-9)
    low, count = level.min(), int(level.max()-level.min())+1
    if count > 2000:
        raise ValueError("the price range spans more than 2000 levels; use a larger tick")
    volume = np.bincount((level-low).astype(int), weights=q, minlength=count)
    total, mean = float(volume.sum()), float(p @ q/q.sum())
    # The level nearest the average price breaks a tie for the peak.
    peaks = np.flatnonzero(volume == volume.max())
    peak = int(peaks[np.argmin(np.abs((peaks+low)*step-mean))])
    first = last = peak
    held = float(volume[peak])
    while held < share*total*(1-1e-12):
        below = float(volume[first-1]) if first else -1.
        above = float(volume[last+1]) if last < count-1 else -1.
        if above >= below:
            last, held = last+1, held+above
        else:
            first, held = first-1, held+below
    price = [float((low+i)*step) for i in range(count)]
    close = float(p[-1])
    inside = "INSIDE_VALUE" if price[first]-step/2 <= close <= price[last]+step/2 else "ABOVE_VALUE" if close > price[last] else "BELOW_VALUE"
    concentration = float(((volume/total)**2).sum())
    return {"method": "VOLUME_AT_PRICE", "trades": len(p), "total_volume": total, "volume_weighted_price": mean,
            "price_deviation": math.sqrt(float(((p-mean)**2) @ q/q.sum())), "peak_price": price[peak], "value_low": price[first], "value_high": price[last],
            "value_share": held/total, "last_price": close, "last_price_state": inside, "effective_levels": 1/concentration,
            "levels": [{"price": x, "volume": float(v), "in_value": first <= i <= last} for i, (x, v) in enumerate(zip(price, volume, strict=True))],
            "assumption_limits": "DESCRIBES_PAST_TRADES_ONLY. A_VALUE_AREA_IS_NOT_A_FORECAST"}


def _changes(times, prices, name: str) -> tuple[np.ndarray, np.ndarray]:
    t = checks.array(times, f"{name}_times", dimensions=1, maximum=20_000, minimum=30)
    p = checks.array(prices, f"{name}_prices", dimensions=1, maximum=20_000, minimum=30)
    if len(t) != len(p) or p.min() <= 0 or np.any(np.diff(t) <= 0):
        raise ValueError(f"{name} needs one positive price per strictly increasing time")
    return t, np.diff(np.log(p))


def _overlap_products(ta: np.ndarray, a: np.ndarray, tb: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Hayashi-Yoshida terms: each change times all changes of the other series whose time intervals overlap it."""
    total = np.concatenate([[0.], np.cumsum(b)])
    first = np.searchsorted(tb[1:], ta[:-1], side="right")
    last = np.searchsorted(tb[:-1], ta[1:], side="left")
    return a*(total[np.maximum(last, first)]-total[first])


def lead_lag(first_times, first_prices, second_times, second_prices, *, lags, replications=500, seed=0) -> dict:
    """Correlation of two asynchronous price series at a range of time shifts.

    A positive lag means the first series moves before the second. Whether they
    are linked is judged by rotating the second series in time. Which one leads
    is judged separately, by whether the lead side beats the lag side
    consistently across twenty stretches of time, because series that simply
    move together also differ between the two sides by chance.
    """
    ta, a = _changes(first_times, first_prices, "first")
    tb, b = _changes(second_times, second_prices, "second")
    grid = np.unique(checks.array(lags, "lags", dimensions=1, maximum=101))
    if len(grid) < 3 or grid[0] >= 0 or grid[-1] <= 0 or not np.allclose(grid, -grid[::-1]):
        raise ValueError("lags must be symmetric around zero, such as -2, -1, 0, 1, 2")
    draws = checks.integer(replications, "replications", 200, 2000)
    rng = np.random.default_rng(checks.integer(seed, "seed", 0, 2**32-1))
    start, end = max(ta[0], tb[0]), min(ta[-1], tb[-1])
    reach = float(grid[-1])
    if end-start <= 10*reach:
        raise ValueError("the shared time span must be more than ten times the longest lag")
    size = math.sqrt(float(a @ a)*float(b @ b))
    if size <= 0:
        raise ValueError("a series never changes")

    def curve(changes: np.ndarray, times: np.ndarray) -> np.ndarray:
        return np.array([_overlap_products(ta, a, times-lag, changes).sum()/size for lag in grid])

    terms = np.stack([_overlap_products(ta, a, tb-lag, b)/size for lag in grid])
    observed = terms.sum(axis=1)
    gaps, null_peak = np.diff(tb), np.empty(draws)
    # Rotations shorter than the longest lag would leave part of the link in place.
    elapsed = np.cumsum(gaps)
    allowed = np.flatnonzero((elapsed > 2*reach) & (elapsed < elapsed[-1]-2*reach))+1
    if len(allowed) < 20:
        raise ValueError("the second series is too short to rotate")
    for k, turn in enumerate(rng.choice(allowed, draws)):
        times = tb[0]+np.concatenate([[0.], np.cumsum(np.roll(gaps, -turn))])
        null_peak[k] = np.abs(curve(np.roll(b, -turn), times)).max()
    peak = int(np.argmax(np.abs(observed)))
    linked = (1+int((null_peak >= abs(observed[peak])).sum()))/(1+draws)
    contrast = (terms[grid > 0].sum(axis=0)-terms[grid < 0].sum(axis=0))*np.sign(observed[peak])
    stretch = np.minimum(((ta[1:]-ta[0])/(ta[-1]-ta[0])*STRETCHES).astype(int), STRETCHES-1)
    sides = np.bincount(stretch, weights=contrast, minlength=STRETCHES)
    error = float(sides.std(ddof=1))/math.sqrt(STRETCHES)
    side = float(sides.mean())
    ordered = float(2*student_t.sf(abs(side)/error, STRETCHES-1)) if error > 0 else 1.
    leader = "NONE" if linked > .05 or ordered > .05 else "FIRST" if side > 0 else "SECOND"
    return {"method": "HAYASHI_YOSHIDA_LEAD_LAG_WITH_ROTATION_NULL", "leader": leader, "best_lag": float(grid[peak]), "best_correlation": float(observed[peak]),
            "same_time_correlation": float(np.interp(0., grid, observed)), "link_chance": linked, "direction_chance": ordered,
            "first_changes": len(a), "second_changes": len(b), "shared_time": float(end-start),
            "curve": [{"lag": float(lag), "correlation": float(value)} for lag, value in zip(grid, observed, strict=True)],
            "assumption_limits": "TIMES_AS_SUPPLIED_FROM_ONE_CLOCK. PRICE_NOISE_LOWERS_CORRELATION. A_LEAD_MAY_BE_TOO_SHORT_TO_TRADE"}
