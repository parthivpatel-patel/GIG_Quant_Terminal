"""Queue position, spread composition, hidden liquidity and impact research.

Inputs are caller-supplied rates and trade evidence. Rates are assumptions, not
estimates of any venue, and nothing here observes an order or a fill.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.linalg import solve_banded
from scipy.optimize import minimize_scalar
from scipy.stats import f as f_distribution
from scipy.stats import norm

from gig import checks

MAX_TRADES = 20000
MAX_QUEUE = 500


def _fill_table(ahead: int, opposite: int, own_trades: float, own_cancels: float, arrivals: float, other_trades: float,
                other_cancels: float, impatience: float) -> list[tuple[float, float]]:
    """Fill and adverse-move probabilities for every queue position up to ``ahead``.

    Exact by recursion over the queue ahead. The opposite queue is a birth-death
    chain truncated well above its start; arrivals are blocked at the top state.
    """
    drain = other_trades+other_cancels
    top = opposite+60+int(8*math.sqrt(opposite+arrivals/max(drain, 1e-12)))+int(min(2*arrivals/max(other_cancels, 1e-3), 2000))
    top = min(top, 4000)
    states = np.arange(1, top+1, dtype=float)
    down = other_trades+other_cancels*states
    up = np.full(top, arrivals)
    up[-1] = 0.
    filled, moved, table = np.ones(top), np.zeros(top), []
    for queue in range(ahead+1):
        serve = own_trades+own_cancels*queue
        bands = np.zeros((3, top))
        bands[0, 1:], bands[2, :-1] = -up[:-1], -down[1:]
        bands[1] = serve+down+up+impatience
        away = serve*moved
        away[0] += down[0]
        filled, moved = solve_banded((1, 1), bands, np.column_stack([serve*filled, away])).T
        table.append((float(filled[opposite-1]), float(moved[opposite-1])))
    return table


def queue_fill_probability(queue_ahead, opposite_queue, *, market_order_rate, cancel_rate_per_order,
                           opposite_market_order_rate=None, opposite_cancel_rate_per_order=None, limit_order_rate=0.,
                           mean_patience=None, half_spread=None, fee_to_take=0., rebate_to_make=0.,
                           adverse_selection=0.) -> dict:
    """Probability that a resting unit order fills before the opposite best queue empties.

    Both queues hold unit orders. Those ahead leave through market orders or
    their own cancellation; the opposite queue also receives new orders. With
    ``mean_patience`` the order is withdrawn after an exponential time.
    """
    ahead = checks.integer(queue_ahead, "queue_ahead", 0, MAX_QUEUE)
    opposite = checks.integer(opposite_queue, "opposite_queue", 1, MAX_QUEUE)
    own_trades = checks.number(market_order_rate, "market_order_rate", positive=True, high=1e6)
    own_cancels = checks.number(cancel_rate_per_order, "cancel_rate_per_order", low=0., high=1e6)
    other_trades = own_trades if opposite_market_order_rate is None else checks.number(
        opposite_market_order_rate, "opposite_market_order_rate", positive=True, high=1e6)
    other_cancels = own_cancels if opposite_cancel_rate_per_order is None else checks.number(
        opposite_cancel_rate_per_order, "opposite_cancel_rate_per_order", low=0., high=1e6)
    arrivals = checks.number(limit_order_rate, "limit_order_rate", low=0., high=1e6)
    impatience = 0. if mean_patience is None else 1/checks.number(mean_patience, "mean_patience", positive=True, high=1e9)
    table = _fill_table(ahead, opposite, own_trades, own_cancels, arrivals, other_trades, other_cancels, impatience)
    fill, moved = table[ahead]
    profile = [{"queue_ahead": q, "fill_probability": table[q][0]}
               for q in sorted({0, ahead//4, ahead//2, 3*ahead//4, ahead})]
    result = {"method": "BIRTH_DEATH_QUEUE_RACE", "queue_ahead": ahead, "opposite_queue": opposite,
              "fill_probability": fill, "price_moves_first_probability": moved,
              "withdrawn_probability": max(1-fill-moved, 0.), "by_queue_position": profile,
              "expected_wait_if_never_moved": math.fsum(1/(own_trades+own_cancels*k) for k in range(ahead+1)),
              "assumption_limits": "UNIT_ORDERS_POISSON_FLOW_INDEPENDENT_QUEUES_CONSTANT_CALLER_RATES",
              "classification": "MODEL_ESTIMATE"}
    if half_spread is None:
        if fee_to_take or rebate_to_make or adverse_selection:
            raise ValueError("fees, rebates and adverse selection need half_spread")
        return result
    half = checks.number(half_spread, "half_spread", positive=True, high=1e9)
    take = checks.number(fee_to_take, "fee_to_take", low=-1e9, high=1e9)
    make = checks.number(rebate_to_make, "rebate_to_make", low=-1e9, high=1e9)
    adverse = checks.number(adverse_selection, "adverse_selection", low=0., high=1e9)
    # Unfilled quantity is bought one spread worse after a move, and at the current touch after withdrawal.
    passive = fill*(half+make-adverse)-moved*(3*half+take)-(1-fill-moved)*(half+take)
    return {**result, "passive_value": passive, "aggressive_value": -(half+take),
            "passive_advantage": passive+half+take,
            "breakeven_adverse_selection": (passive+half+take)/fill+adverse if fill > 0 else None}


def spread_components(prices, signs, sizes=None) -> dict:
    """Glosten-Harris split of the traded spread into adverse-selection and transitory parts.

    ``dP = z0*Q + z1*Q*V + c0*dQ + c1*d(Q*V)`` is estimated by least squares.
    Without sizes the size terms are omitted. Standard errors are Newey-West.
    """
    price = checks.array(prices, "prices", dimensions=1, maximum=MAX_TRADES, minimum=50)
    side = checks.array(signs, "signs", dimensions=1, maximum=MAX_TRADES, minimum=50)
    if side.shape != price.shape or not np.isin(side, (-1., 1.)).all() or price.min() <= 0:
        raise ValueError("signs must hold +1 or -1 for every positive price")
    columns, names, average = [side[1:], np.diff(side)], ["permanent", "transitory"], 1.
    if sizes is not None:
        size = checks.array(sizes, "sizes", dimensions=1, maximum=MAX_TRADES)
        if size.shape != price.shape or size.min() <= 0:
            raise ValueError("sizes must hold one positive value per price")
        average = float(size.mean())
        signed = side*size/average
        columns += [signed[1:], np.diff(signed)]
        names += ["permanent_size", "transitory_size"]
    x, y = np.column_stack(columns), np.diff(price)
    if np.linalg.matrix_rank(x) < x.shape[1]:
        raise ValueError("trade signs or sizes do not vary enough to separate the components")
    inverse = np.linalg.inv(x.T @ x)
    beta = inverse @ x.T @ y
    residual = y-x @ beta
    score = x*residual[:, None]
    lags = int(4*(len(y)/100)**(2/9))
    middle = score.T @ score
    for lag in range(1, lags+1):
        cross = score[lag:].T @ score[:-lag]
        middle += (1-lag/(lags+1))*(cross+cross.T)
    errors = np.sqrt(np.maximum(np.diag(inverse @ middle @ inverse), 0.))
    permanent = float(beta[0]+(beta[2] if sizes is not None else 0.))
    transitory = float(beta[1]+(beta[3] if sizes is not None else 0.))
    half = permanent+transitory
    total = float(((y-y.mean())**2).sum())
    return {"method": "GLOSTEN_HARRIS_SPREAD_DECOMPOSITION", "trades": len(price), "average_size": average if sizes is not None else None,
            "adverse_selection_component": permanent, "transitory_component": transitory, "implied_half_spread": half,
            "adverse_selection_share": permanent/half if half > 0 and permanent >= 0 and transitory >= 0 else None,
            "component_state": "AVAILABLE" if half > 0 and permanent >= 0 and transitory >= 0 else "NEGATIVE_COMPONENT",
            "coefficients": dict(zip(names, beta.tolist(), strict=True)),
            "standard_errors": dict(zip(names, errors.tolist(), strict=True)), "newey_west_lags": lags,
            "r_squared": 1-float(residual @ residual)/total if total > 0 else None,
            "assumption_limits": "LINEAR_PRICE_RESPONSE_SUPPLIED_TRADE_SIGNS_ARE_NOT_VERIFIED",
            "classification": "MODEL_ESTIMATE"}


def hidden_liquidity(displayed, executed, *, confidence=.95) -> dict:
    """Execution beyond the displayed size at an unchanged price.

    Each pair is the size displayed immediately before a sweep and the total
    executed at that one price before the level emptied or moved.
    """
    shown = checks.array(displayed, "displayed", dimensions=1, maximum=MAX_TRADES, minimum=10)
    traded = checks.array(executed, "executed", dimensions=1, maximum=MAX_TRADES, minimum=10)
    if traded.shape != shown.shape or shown.min() < 0 or traded.min() < 0 or not traded.any():
        raise ValueError("displayed and executed must be matching nonnegative sizes with some execution")
    level = checks.confidence(confidence)
    beyond = np.maximum(traded-shown, 0.)
    count, n = int((beyond > 0).sum()), len(shown)
    z = float(norm.ppf(.5+level/2))
    rate = count/n
    centre = (rate+z*z/(2*n))/(1+z*z/n)
    margin = z*math.sqrt(rate*(1-rate)/n+z*z/(4*n*n))/(1+z*z/n)
    # Ratio-estimator variance; sweeps are treated as independent.
    share = float(beyond.sum()/traded.sum())
    error = math.sqrt(float(((beyond-share*traded)**2).sum())/(n*(n-1)))/float(traded.mean())
    return {"method": "EXECUTION_BEYOND_DISPLAYED_SIZE", "sweeps": n, "sweeps_with_hidden_size": count,
            "hidden_sweep_rate": rate, "hidden_sweep_rate_interval": [max(centre-margin, 0.), min(centre+margin, 1.)],
            "hidden_volume_share": share, "hidden_volume_share_standard_error": error,
            "mean_hidden_size_when_present": float(beyond[beyond > 0].mean()) if count else None,
            "confidence": level, "lower_bound_only": True,
            "assumption_limits": "REPLENISHMENT_AND_HIDDEN_SIZE_ARE_INDISTINGUISHABLE_INDEPENDENT_SWEEPS",
            "classification": "MODEL_ESTIMATE"}


def impact_curve(participation, impact, volatility, *, confidence=.95) -> dict:
    """Fit ``impact = Y*volatility*participation**delta`` and test the square-root and linear laws.

    ``participation`` is order size over the period's volume. ``impact`` is
    signed so that a cost is positive; negative observations are kept.
    """
    size = checks.array(participation, "participation", dimensions=1, maximum=MAX_TRADES, minimum=20)
    cost = checks.array(impact, "impact", dimensions=1, maximum=MAX_TRADES, minimum=20)
    sigma = checks.array(volatility, "volatility", dimensions=1, maximum=MAX_TRADES, minimum=20)
    if not size.shape == cost.shape == sigma.shape or size.min() <= 0 or size.max() > 10 or sigma.min() <= 0:
        raise ValueError("participation in (0, 10], impact and positive volatility must match one to one")
    if size.max()/size.min() < 1.5:
        raise ValueError("participation varies too little to identify a curve")
    level = checks.confidence(confidence)
    scaled = cost/sigma

    def fit(delta: float) -> tuple[float, float]:
        x = size**delta
        y = float(x @ scaled/(x @ x))
        return y, float(((scaled-y*x)**2).sum())

    grid = np.linspace(.05, 1.5, 59)
    start = int(np.argmin([fit(float(d))[1] for d in grid]))
    low, high = float(grid[max(start-1, 0)]), float(grid[min(start+1, len(grid)-1)])
    delta = float(minimize_scalar(lambda d: fit(d)[1], bounds=(low, high), method="bounded", options={"xatol": 1e-10}).x)
    coefficient, residual = fit(delta)
    n = len(size)
    variance = residual/(n-2)
    x = size**delta
    jacobian = np.column_stack([x, coefficient*x*np.log(size)])
    normal = jacobian.T @ jacobian
    identified = coefficient > 0 and np.linalg.cond(normal) < 1e12 and .051 < delta < 1.499
    errors = np.sqrt(variance*np.diag(np.linalg.inv(normal))) if identified else np.zeros(2)

    def law(fixed: float) -> dict:
        scale, error = fit(fixed)
        statistic = max(error-residual, 0.)/variance if variance > 0 else None
        return {"exponent": fixed, "coefficient": scale,
                "p_value": float(f_distribution.sf(statistic, 1, n-2)) if statistic is not None and identified else None}

    z = float(norm.ppf(.5+level/2))
    centred = float(((scaled-scaled.mean())**2).sum())
    return {"method": "POWER_LAW_IMPACT_LEAST_SQUARES", "orders": n, "coefficient": coefficient, "exponent": delta,
            "state": "AVAILABLE" if identified else "NOT_IDENTIFIED", "confidence": level,
            "coefficient_standard_error": None if not identified else float(errors[0]),
            "exponent_standard_error": None if not identified else float(errors[1]),
            "exponent_interval": [delta-z*float(errors[1]), delta+z*float(errors[1])] if identified else None,
            "square_root_law": law(.5), "linear_law": law(1.),
            "r_squared": 1-residual/centred if centred > 0 else None,
            "impact_at_one_percent": coefficient*.01**delta, "impact_at_ten_percent": coefficient*.1**delta,
            "impact_unit": "MULTIPLES_OF_VOLATILITY",
            "assumption_limits": "HOMOSCEDASTIC_INDEPENDENT_ORDERS_COMPLETED_ORDERS_MAY_BE_SELECTED",
            "classification": "MODEL_ESTIMATE"}
