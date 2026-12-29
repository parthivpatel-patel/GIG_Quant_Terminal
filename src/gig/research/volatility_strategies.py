"""Correlation, volatility-target, term-structure and variance-selling research, and smile outliers.

Every threshold is chosen on earlier dates and scored on later ones after costs.
Short-volatility results are sized by a stated stress loss, because history
that lacks a crash says little about one.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import least_squares

from gig import checks
from gig.options.models import fit_svi, svi_total_variance
from gig.research.model_search import _block_means, _long_run_error


def _path_stats(book: np.ndarray, year: int) -> dict[str, float | None]:
    wealth = np.cumprod(1+book)
    spread = float(book.std(ddof=1))
    return {"annual_return": float(book.mean()*year), "annual_volatility": spread*math.sqrt(year),
            "annual_sharpe": float(book.mean()/spread*math.sqrt(year)) if spread > 0 else None,
            "largest_fall": float((1-wealth/np.maximum.accumulate(np.maximum(wealth, 1.))).max()), "worst_period": float(book.min())}


def _chance_of_mean(values: np.ndarray, block: int, draws: int, rng: np.random.Generator) -> float:
    """One-sided chance of a mean this high when the true mean is zero, from a studentized block bootstrap.

    Rare large losses make a lucky sample look both better and steadier, so the
    mean is compared in units of its own error in every resample.
    """
    n = len(values)
    blocks = max(2, n//block)
    used = values[n-blocks*block:].reshape(blocks, block).mean(axis=1)
    error = float(used.std(ddof=1))/math.sqrt(blocks)
    if error <= 0:
        return 1.
    sample = used[rng.integers(0, blocks, (draws, blocks))]
    spread = sample.std(axis=1, ddof=1)/math.sqrt(blocks)
    usable = spread > 1e-12*error
    shifted = (sample.mean(axis=1)[usable]-used.mean())/spread[usable]
    # Resamples with no spread cannot be ranked and count against the result.
    return (1+int((shifted >= used.mean()/error).sum())+int((~usable).sum()))/(1+draws)


def _rolling_mean(values: np.ndarray, width: int) -> np.ndarray:
    """Trailing means, NaN until the window is full."""
    total = np.concatenate([np.zeros((1, *values.shape[1:])), np.cumsum(values, axis=0)])
    output = np.full(values.shape, np.nan)
    output[width-1:] = (total[width:]-total[:-width])/width
    return output


def _common_correlation(index_variance: np.ndarray, variances: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """The single correlation that reconciles an index variance with its members' variances."""
    own = variances @ weights**2
    return (index_variance-own)/((np.sqrt(np.maximum(variances, 0.)) @ weights)**2-own)


def dispersion_trade(returns, weights, implied_volatilities, index_volatility, *, horizon=21, vega=1., cost_points=.005, annualization=252) -> dict:
    """Compare implied correlation with a tested forecast and size index volatility against its members."""
    r = checks.array(returns, "returns", dimensions=2, maximum=400_000)
    periods, names = r.shape
    if not 2 <= names <= 100 or periods > 5000 or r.min() <= -1:
        raise ValueError("returns need 2 to 100 names and at most 5000 periods, each above -100 percent")
    w = checks.array(weights, "weights", dimensions=1, maximum=100)
    vols = checks.array(implied_volatilities, "implied_volatilities", dimensions=1, maximum=100)
    if len(w) != names or len(vols) != names or w.min() <= 0 or abs(w.sum()-1) > 1e-6 or vols.min() <= 0 or vols.max() > 5:
        raise ValueError("each name needs a positive weight and implied volatility, and weights must sum to one")
    index = checks.number(index_volatility, "index_volatility", positive=True, high=5.)
    days, year = checks.integer(horizon, "horizon", 5, 126), checks.integer(annualization, "annualization", 1, 366)
    size, cost = checks.number(vega, "vega", positive=True, high=1e12), checks.number(cost_points, "cost_points", low=0., high=.5)
    long = 3*days
    ends = np.arange(long-1, periods-days)
    if len(ends) < 6*days+60:
        raise ValueError("too little history to forecast and test correlation over this horizon")
    square, joint = r**2, (r @ w)**2
    if square.sum(axis=0).min() <= 0:
        raise ValueError("a name has no price moves")

    def realized(width: int) -> np.ndarray:
        with np.errstate(invalid="ignore", divide="ignore"):
            return _common_correlation(_rolling_mean(joint, width), _rolling_mean(square, width), w)

    short, slow = realized(days), realized(long)
    if not np.isfinite(short[days-1:]).all() or not np.isfinite(slow[long-1:]).all():
        raise ValueError("correlation is undefined where the names stop moving")
    design = np.column_stack([np.ones(periods), short, slow])
    future = short[ends+days]
    split = len(ends)*2//3
    # Outcomes that overlap the test dates are left out of the fit.
    train = np.arange(split-days)
    slope = np.linalg.lstsq(design[ends[train]], future[train], rcond=None)[0]
    errors = design[ends[split:]] @ slope-future[split:]
    bias, error = float(errors.mean()), float(np.sqrt(np.mean(errors**2)))
    final = np.linalg.lstsq(design[ends], future, rcond=None)[0]
    forecast = float(np.clip(design[-1] @ final-bias, -1/(names-1), 1.))
    implied = float(_common_correlation(np.array(index**2), vols**2, w))
    # Member vega falls with volatility so that a proportional move in every volatility nets to zero.
    average = float(w @ vols)
    member = size*w*index/average
    charge = cost*(size+float(member.sum()))
    per_point = size*(average**2-float(w**2 @ vols**2))/(2*index)*.01
    gap = implied-forecast
    needed = error+charge/(per_point*100)
    consistent = -1/(names-1) <= implied <= 1
    state = "QUOTES_INCONSISTENT" if not consistent else "SELL_INDEX_BUY_MEMBERS" if gap > needed else "BUY_INDEX_SELL_MEMBERS" if gap < -needed else "NO_EDGE"
    side = -1. if state == "BUY_INDEX_SELL_MEMBERS" else 1.
    stops = np.arange(periods, days-1, -days)[::-1]
    index_later = np.sqrt(np.array([joint[s-days:s].mean() for s in stops])*year)
    members_later = np.sqrt(np.stack([square[s-days:s].mean(axis=0) for s in stops])*year)
    payoffs = side*(size*(index-index_later)+(members_later-vols) @ member)-charge
    return {"method": "IMPLIED_CORRELATION_AGAINST_A_TESTED_FORECAST", "names": names, "state": state, "implied_correlation": implied,
            "forecast_correlation": forecast, "forecast_error": error, "latest_correlation": float(short[-1]), "gap": gap, "gap_needed": needed,
            "share_of_past_below_implied": float((short[days-1:] < implied).mean()), "test_windows": len(errors)//days,
            "value_per_correlation_point": per_point, "round_cost": charge,
            "legs": [{"leg": "INDEX", "implied_volatility": index, "vega": -side*size}]
            + [{"leg": k, "implied_volatility": float(vols[k]), "vega": float(side*member[k])} for k in range(names)],
            "repeated_windows": len(payoffs), "repeated_mean": float(payoffs.mean()), "repeated_worst": float(payoffs.min()),
            "repeated_share_positive": float((payoffs > 0).mean()),
            "history": [{"period": int(t), "correlation": float(short[t]), "implied": implied} for t in range(days-1, periods)][-500:],
            "assumption_limits": "ONE_COMMON_CORRELATION. FIXED_WEIGHTS. VOLATILITY_SWAP_PAYOFFS_AT_TODAYS_QUOTES_REPEATED_OVER_PAST_WINDOWS. "
                                 "SINGLE_NAME_JUMPS_AND_SKEW_NOT_MODELED"}


def volatility_target(returns, *, target=.1, half_lives=None, max_exposure=2., band=.1, cost_bps=2., holdout=.4, replications=1000,
                      seed=0, annualization=252) -> dict:
    """Scale exposure to hold volatility near a target, and test it against holding a constant share."""
    r = checks.array(returns, "returns", dimensions=1, maximum=10_000, minimum=250)
    if r.min() <= -1:
        raise ValueError("returns must be above -100 percent")
    goal = checks.number(target, "target", positive=True, high=2.)
    spans = [5, 10, 20, 40, 80] if half_lives is None else half_lives
    if not isinstance(spans, list) or not 1 <= len(spans) <= 10:
        raise ValueError("half_lives must list 1 to 10 values")
    spans = sorted({checks.number(h, "half_lives", low=1., high=250.) for h in spans})
    top, slack = checks.number(max_exposure, "max_exposure", positive=True, high=10.), checks.number(band, "band", low=0., high=1.)
    cost, share = checks.number(cost_bps, "cost_bps", low=0., high=500.)/1e4, checks.number(holdout, "holdout", low=.2, high=.6)
    draws, year = checks.integer(replications, "replications", 200, 5000), checks.integer(annualization, "annualization", 1, 366)
    rng = np.random.default_rng(checks.integer(seed, "seed", 0, 2**32-1))
    warm, split = 40, int(len(r)*(1-share))
    square = r**2
    if square[:warm].sum() <= 0:
        raise ValueError("the first 40 periods have no price moves")
    choices, forecasts = [], {}
    for span in spans:
        decay = .5**(1/span)
        level, variance = float(square[:warm].mean()), np.empty(len(r))
        for t in range(len(r)):
            # variance[t] uses returns before t only.
            variance[t] = level
            if t >= warm:
                level = decay*level+(1-decay)*square[t]
        forecasts[span] = np.maximum(variance, 1e-12)
        ratio = square[warm:split]/forecasts[span][warm:split]
        choices.append({"half_life": span, "earlier_loss": float(np.mean(ratio+np.log(forecasts[span][warm:split])))})
    chosen = min(choices, key=lambda row: row["earlier_loss"])["half_life"]
    wanted = np.minimum(goal/np.sqrt(forecasts[chosen]*year), top)
    held, current = np.zeros(len(r)), 0.
    for t in range(warm, len(r)):
        if current == 0 or abs(wanted[t]-current) > slack*current:
            current = float(wanted[t])
        held[t] = current
    later = slice(split, None)
    fixed = float(held[later].mean())
    trades = np.abs(np.diff(held[split-1:]))
    managed, plain = held[later]*r[later]-cost*trades, fixed*r[later]
    n = len(managed)
    moments = np.column_stack([managed, managed**2, plain, plain**2])

    def gap(m: np.ndarray) -> np.ndarray:
        spreads = np.sqrt(np.maximum(m[..., [1, 3]]-m[..., [0, 2]]**2, 1e-30))
        return (m[..., 0]/spreads[..., 0]-m[..., 2]/spreads[..., 1])*math.sqrt(year)

    block = max(5, round(n**(1/3))*2)
    difference = float(gap(moments.mean(axis=0)))
    low, high = np.quantile(gap(_block_means(moments, block, draws, rng)), [.025, .975])
    window = min(63, n//3)

    def wander(book: np.ndarray) -> float:
        rolling = np.sqrt(_rolling_mean(book**2, window)[window-1:]*year)
        return float(rolling.std()/rolling.mean()) if rolling.mean() > 0 else 0.

    values, base = np.cumprod(1+managed), np.cumprod(1+plain)
    result = _path_stats(managed, year)
    return {"method": "EXPONENTIAL_VARIANCE_TARGET_WITH_LATER_TEST", "later_periods": n, "chosen_half_life": chosen, "choices": choices, "target": goal,
            "later_volatility": result["annual_volatility"], "managed": result, "constant": _path_stats(plain, year), "constant_exposure": fixed,
            "volatility_wander": wander(managed), "constant_volatility_wander": wander(plain), "sharpe_gain": difference,
            "sharpe_gain_low": float(low), "sharpe_gain_high": float(high),
            "state": "HIGHER_SHARPE" if low > 0 else "LOWER_SHARPE" if high < 0 else "NO_PROVEN_DIFFERENCE",
            "turnover_per_year": float(trades.sum()/n*year), "share_at_limit": float((held[later] >= top-1e-12).mean()),
            "latest_exposure": float(min(goal/math.sqrt(max(.5**(1/chosen)*forecasts[chosen][-1]+(1-.5**(1/chosen))*square[-1], 1e-12)*year), top)),
            "path": [{"period": split+i, "exposure": float(held[split+i]), "value": float(values[i]), "constant_value": float(base[i])} for i in range(n)][-500:],
            "assumption_limits": "ZERO_CASH_RETURN_AND_NO_FINANCING_COST. CONSTANT_SHARE_USES_THE_LATER_AVERAGE_EXPOSURE_WITHOUT_COST. GAPS_CAN_EXCEED_THE_TARGET"}


def term_structure_carry(spot, front, second, days_to_expiry, *, thresholds=None, cost_points=.05, spike=1., loss_limit=.1, holdout=.4,
                         replications=1000, seed=0, annualization=252) -> dict:
    """Trade volatility-index futures against the slope of their curve. The threshold is chosen on earlier dates."""
    s, f, g = (checks.array(x, name, dimensions=1, maximum=5000, minimum=250) for x, name in ((spot, "spot"), (front, "front"), (second, "second")))
    raw = checks.array(days_to_expiry, "days_to_expiry", dimensions=1, maximum=5000, minimum=250)
    n = len(s)
    if not len(f) == len(g) == len(raw) == n or min(s.min(), f.min(), g.min()) <= 0:
        raise ValueError("spot, front, second and days_to_expiry must be positive and the same length")
    if raw.min() < 1 or raw.max() > 120 or np.any(raw != np.round(raw)):
        raise ValueError("days_to_expiry must be whole days from 1 to 120")
    levels = [0., .05, .1, .15] if thresholds is None else thresholds
    if not isinstance(levels, list) or not 1 <= len(levels) <= 8:
        raise ValueError("thresholds must list 1 to 8 values")
    levels = sorted({checks.number(x, "thresholds", low=0., high=10.) for x in levels})
    cost, jump = checks.number(cost_points, "cost_points", low=0., high=10.), checks.number(spike, "spike", positive=True, high=10.)
    limit, share = checks.number(loss_limit, "loss_limit", positive=True, high=1.), checks.number(holdout, "holdout", low=.2, high=.6)
    draws, year = checks.integer(replications, "replications", 200, 5000), checks.integer(annualization, "annualization", 1, 366)
    rng = np.random.default_rng(checks.integer(seed, "seed", 0, 2**32-1))
    rolled = np.r_[False, raw[1:] > raw[:-1]]
    # After a roll, today's front contract is the one quoted yesterday as second.
    before = np.where(rolled[1:], g[:-1], f[:-1])
    change = f[1:]/before-1
    # On its last quoted day the front is dropped, and the slope to the contract being held next is what matters.
    leaving = np.r_[rolled[1:], False]
    held_price = np.where(leaving, g, f)
    gap_days = np.where(leaving, np.r_[raw[1:], raw[-1]]+1, raw)
    slope = (held_price-s)/gap_days
    split = int(n*(1-share))
    size = limit/jump

    def book(level: float) -> tuple[np.ndarray, np.ndarray]:
        # A short is sized by the spike. A long loses at most its price, so both use the same notional.
        position = np.where(slope > level, -size, np.where(slope < -level, size, 0.))
        change_in = np.abs(np.diff(position, prepend=0.))
        exchanged = np.where(leaving, 2*np.abs(position), 0.)
        fees = np.maximum(change_in, exchanged)*cost/held_price
        return position, position[:-1]*change-fees[:-1]

    choices = []
    for level in levels:
        _, earned = book(level)
        early = earned[:split-1]
        error = _long_run_error(early, 10)
        choices.append({"threshold": level, "earlier_mean": float(early.mean()), "earlier_t": float(early.mean()/error) if error > 0 else 0.})
    chosen = max(choices, key=lambda row: (row["earlier_t"], -row["threshold"]))["threshold"]
    position, earned = book(chosen)
    late = earned[split:]
    held = position[split:-1]
    active = held != 0
    chance = _chance_of_mean(late, 5, draws, rng)
    held_up = chance <= .05 and late.mean() > 0
    x = slope[split:-1]-slope[split:-1].mean()
    y = change[split:]
    spread = float(x @ x)
    beta = float(x @ y/spread) if spread > 0 else 0.
    beta_error = _long_run_error(x*(y-y.mean()-beta*x), 10)*len(x)/spread if spread > 0 else 0.
    wealth = np.cumprod(1+late)
    stats = _path_stats(late, year)
    return {"method": "FUTURES_CURVE_SLOPE_WITH_LATER_TEST", "later_periods": len(late), "rolls": int(rolled.sum()), "chosen_threshold": chosen,
            "choices": choices, "state": "HELD_UP" if held_up else "NOT_CONFIRMED", "later_chance": chance, **stats,
            "days_short": float((held < 0).mean()), "days_long": float((held > 0).mean()),
            "hit_rate": float((late[active] > 0).mean()) if active.any() else None,
            "slope_effect": beta, "slope_effect_t": beta/beta_error if beta_error > 0 else None, "notional_share": size,
            "stress_loss": limit, "largest_later_rise": float(change[split:].max()), "stress_exceeds_history": bool(jump >= change.max()),
            "latest_slope": float(slope[-1]), "latest_signal": "NONE" if not held_up else "SHORT_FUTURE" if position[-1] < 0 else "LONG_FUTURE" if position[-1] > 0 else "FLAT",
            "path": [{"period": split+1+i, "slope": float(slope[split+i]), "position": float(held[i]), "value": float(wealth[i])} for i in range(len(late))][-500:],
            "assumption_limits": "CLOSE_TO_CLOSE_FILLS. FULLY_FUNDED_NOTIONAL_WITH_NO_INTEREST. A_ROLL_IS_SEEN_WHEN_DAYS_TO_EXPIRY_RISES. "
                                 "SPIKE_LOSS_IS_A_STATED_SCENARIO_NOT_A_LIMIT"}


def variance_carry(returns, implied, *, days=21, margins=None, cost_points=.005, stress_multiple=3., loss_limit=.1, holdout=.4,
                   replications=1000, seed=0, annualization=252) -> dict:
    """Sell variance only when it is dear against a forecast, in periods that do not overlap."""
    r = checks.array(returns, "returns", dimensions=1, maximum=10_000, minimum=500)
    quoted = checks.array(implied, "implied", dimensions=1, maximum=10_000, minimum=500)
    if len(quoted) != len(r) or quoted.min() <= 0 or quoted.max() > 5 or r.min() <= -1:
        raise ValueError("implied must give one positive annual volatility for each return")
    span, year = checks.integer(days, "days", 5, 63), checks.integer(annualization, "annualization", 1, 366)
    levels = [-1., 0., .1, .25, .5] if margins is None else margins
    if not isinstance(levels, list) or not 1 <= len(levels) <= 8:
        raise ValueError("margins must list 1 to 8 values")
    levels = sorted({checks.number(x, "margins", low=-1., high=5.) for x in levels})
    cost, shock = checks.number(cost_points, "cost_points", low=0., high=.5), checks.number(stress_multiple, "stress_multiple", low=1.1, high=20.)
    limit, share = checks.number(loss_limit, "loss_limit", positive=True, high=1.), checks.number(holdout, "holdout", low=.2, high=.6)
    draws = checks.integer(replications, "replications", 200, 5000)
    rng = np.random.default_rng(checks.integer(seed, "seed", 0, 2**32-1))
    square = r**2
    averages = [_rolling_mean(square, k) for k in (1, 5, 22)]
    design = np.column_stack([np.ones(len(r)), *averages])
    ahead = np.full(len(r), np.nan)
    ahead[:-span] = _rolling_mean(square, span)[span:]
    starts = np.arange(max(125, 22+3*span), len(r)-span, span)
    if len(starts) < 20:
        raise ValueError("at least twenty separate periods are needed after the first forecast window")
    forecast = np.empty(len(starts))
    for i, t in enumerate(starts):
        # Only outcomes that had finished by t enter the fit.
        past, outcome = design[21:t-span+1], ahead[21:t-span+1]
        slope = np.linalg.lstsq(past, outcome, rcond=None)[0]
        forecast[i] = max(float(design[t] @ slope), float(outcome.min()))*year
    strike, realized = quoted[starts]**2, ahead[starts]*year
    volatility = quoted[starts]
    # Profit per unit of capital when a realized volatility of shock times the quote costs loss_limit.
    scale = limit/(strike*(shock**2-1))
    every = scale*(strike-realized)-scale*2*volatility*cost
    edge = strike/forecast-1
    split = int(len(starts)*(1-share))
    choices = []
    for level in levels:
        early = np.where(edge[:split] > level, every[:split], 0.)
        spread = float(early.std(ddof=1))
        choices.append({"margin": level, "earlier_mean": float(early.mean()), "earlier_trades": int((edge[:split] > level).sum()),
                        "earlier_t": float(early.mean()/spread*math.sqrt(split)) if spread > 0 else 0.})
    chosen = max(choices, key=lambda row: (row["earlier_t"], -row["margin"]))["margin"]
    sold = edge[split:] > chosen
    late, always = np.where(sold, every[split:], 0.), every[split:]
    # A short sample often lacks a large loss, so the later record must also absorb the worst period in the whole history.
    burdened = np.r_[late, min(float(every.min()), 0.)]
    chance = _chance_of_mean(burdened, 1, draws, rng)
    held_up = chance <= .05 and late.mean() > 0
    wealth = np.cumprod(1+late)
    stats = _path_stats(late, max(1, round(year/span)))
    tail = np.sort(always)[:max(1, len(always)//10)]
    known = np.arange(21, len(r)-span)
    final = np.linalg.lstsq(design[known], ahead[known], rcond=None)[0]
    now = max(float(design[-1] @ final), float(ahead[known].min()))*year
    latest = float(quoted[-1]**2/now-1)
    return {"method": "VARIANCE_SALE_AGAINST_A_FORECAST_WITH_LATER_TEST", "periods": len(starts), "later_periods": len(late), "chosen_margin": chosen,
            "choices": choices, "state": "HELD_UP" if held_up else "NOT_CONFIRMED", "later_chance": chance, **stats,
            "later_trades": int(sold.sum()), "always_mean": float(always.mean()), "later_mean": float(late.mean()), "later_mean_with_worst": float(burdened.mean()), "worst_tenth_mean": float(tail.mean()),
            "average_premium": float((volatility-np.sqrt(realized)).mean()), "stress_loss": limit,
            "worst_multiple_seen": float(np.sqrt(realized/strike).max()), "stress_exceeds_history": bool(shock**2 >= (realized/strike).max()),
            "latest_margin": latest, "latest_forecast": math.sqrt(now), "latest_signal": "NONE" if not held_up else "SELL_VARIANCE" if latest > chosen else "STAND_ASIDE",
            "path": [{"period": int(starts[split+i]), "implied": float(volatility[split+i]), "realized": float(math.sqrt(realized[split+i])),
                      "forecast": float(math.sqrt(forecast[split+i])), "sold": bool(sold[i]), "value": float(wealth[i])} for i in range(len(late))][-500:],
            "assumption_limits": "VARIANCE_SWAP_PAYOFF_AT_THE_QUOTED_VOLATILITY. HELD_TO_EXPIRY_WITH_NO_MARKS_BETWEEN. LOSSES_BEYOND_THE_STATED_STRESS_ARE_POSSIBLE"}


def smile_outliers(slices, *, tolerance=2., minimum_edge=.0025) -> dict:
    """Find quotes that sit outside the smile fitted to the other strikes of their expiry."""
    if not isinstance(slices, list) or not 1 <= len(slices) <= 12:
        raise ValueError("slices must list 1 to 12 expiries")
    width, least = checks.number(tolerance, "tolerance", positive=True, high=20.), checks.number(minimum_edge, "minimum_edge", low=0., high=1.)
    rows: list[dict[str, Any]] = []
    fits: list[dict[str, Any]] = []
    seen: set[float] = set()
    for item in slices:
        if not isinstance(item, dict) or set(item) != {"ttm", "log_moneyness", "bid_volatilities", "ask_volatilities"}:
            raise ValueError("each expiry needs ttm, log_moneyness, bid_volatilities and ask_volatilities")
        ttm = checks.number(item["ttm"], "ttm", positive=True, high=30.)
        if ttm in seen:
            raise ValueError("list each expiry once")
        seen.add(ttm)
        k, bid, ask = (checks.array(item[name], name, dimensions=1, maximum=60, minimum=8) for name in ("log_moneyness", "bid_volatilities", "ask_volatilities"))
        if not len(k) == len(bid) == len(ask) or bid.min() <= 0 or ask.max() > 5 or np.any(ask < bid):
            raise ValueError("each strike needs a positive bid volatility no higher than its ask")
        if len(rows)+len(k) > 240:
            raise ValueError("supply at most 240 quotes in one request")
        order = np.argsort(k)
        k, bid, ask = k[order], bid[order], ask[order]
        middle = (bid+ask)/2
        total = middle**2*ttm
        whole = fit_svi(k, total)
        start = np.array([whole["parameters"][name] for name in ("a", "b", "rho", "m", "sigma")])
        span, peak = float(k[-1]-k[0]), float(total.max())
        low = np.array([-peak, 0., -.999, float(k[0])-span, 1e-4])
        high = np.array([peak, 4., .999, float(k[-1])+span, 10*max(span, 1.)])
        start = np.clip(start, low+1e-9*(high-low), high-1e-9*(high-low))
        noise = max(float(np.median((ask-bid)/2)), 1e-4)

        def misfit(x: np.ndarray, use: np.ndarray, k: np.ndarray = k, middle: np.ndarray = middle, ttm: float = ttm, noise: float = noise) -> np.ndarray:
            return (np.sqrt(np.maximum(svi_total_variance(k[use], *x), 1e-12)/ttm)-middle[use])/noise

        def judge(use: np.ndarray, start: np.ndarray = start, low: np.ndarray = low, high: np.ndarray = high, k: np.ndarray = k,
                  ttm: float = ttm, misfit: Any = misfit) -> np.ndarray:
            output = np.empty(len(k))
            for j in range(len(k)):
                # The robust loss keeps one bad quote from bending the curve that judges its neighbours.
                fit = least_squares(misfit, start, bounds=(low, high), loss="soft_l1", x_scale=np.maximum(np.abs(start), 1e-3),
                                    args=(use & (np.arange(len(k)) != j),), max_nfev=300)
                output[j] = math.sqrt(max(float(svi_total_variance(k[j], *fit.x)), 1e-12)/ttm)
            return output

        trusted = np.ones(len(k), dtype=bool)
        while True:
            predicted = judge(trusted)
            missed = np.abs(middle-predicted)
            between = trusted.copy()
            between[[np.flatnonzero(trusted)[0], np.flatnonzero(trusted)[-1]]] = False
            typical = float(1.4826*np.median(missed[between]))
            allowance = max(width*typical, least)
            worst = int(np.argmax(np.where(trusted, missed, 0.)))
            # A badly wrong quote can make its neighbours look wrong, so the worst is set aside and the rest are judged again.
            if missed[worst] <= allowance+noise or trusted.sum() <= max(7, math.ceil(.75*len(k))):
                break
            trusted[worst] = False
        inner = np.flatnonzero(trusted)
        fits.append({"ttm": ttm, "quotes": len(k), "set_aside": int((~trusted).sum()), "typical_error": typical, "allowance": allowance,
                     "butterfly_free": whole["diagnostics"]["butterfly_arbitrage_free_on_grid"]})
        for j in range(len(k)):
            open_ended = not inner[0] < j < inner[-1]
            rich, cheap = float(bid[j]-predicted[j]), float(predicted[j]-ask[j])
            d1 = -k[j]/(predicted[j]*math.sqrt(ttm))+.5*predicted[j]*math.sqrt(ttm)
            state = "NOT_JUDGED" if open_ended else "RICH" if rich > allowance else "CHEAP" if cheap > allowance else "IN_LINE"
            edge = max(rich, cheap, 0.)
            rows.append({"ttm": ttm, "log_moneyness": float(k[j]), "bid": float(bid[j]), "ask": float(ask[j]), "fitted": float(predicted[j]), "state": state,
                         "edge_volatility": edge, "edge_price_share": float(edge*math.sqrt(ttm)*math.exp(-.5*d1*d1)/math.sqrt(2*math.pi))})
    found = sorted((row for row in rows if row["state"] in ("RICH", "CHEAP")), key=lambda row: -row["edge_price_share"])
    first = fits[0]["ttm"] if not found else found[0]["ttm"]
    return {"method": "LEAVE_ONE_OUT_SMILE_CHECK", "quotes": len(rows), "judged": sum(row["state"] != "NOT_JUDGED" for row in rows), "outliers": len(found),
            "state": "OUTLIERS_FOUND" if found else "NONE_FOUND", "best": found[0]["state"] if found else None,
            "best_log_moneyness": found[0]["log_moneyness"] if found else None, "best_edge": found[0]["edge_volatility"] if found else None,
            "found": found, "expiries": fits, "shown_expiry": first, "smile": [row for row in rows if row["ttm"] == first], "all_quotes": rows,
            "assumption_limits": "EDGE_IS_MEASURED_FROM_THE_BID_OR_ASK. A_STRIKE_NEEDS_TRUSTED_QUOTES_ON_BOTH_SIDES. STALE_QUOTES_LOOK_LIKE_OUTLIERS. "
                                 "PRICE_EDGE_IS_A_SHARE_OF_THE_FORWARD"}
