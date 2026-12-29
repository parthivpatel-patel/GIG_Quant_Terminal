"""Multi-period, long-short, robust, hedging and capacity-aware allocation.

Every problem is convex. The quadratic programs are solved by the verified
interior-point core and the ellipsoidal robust problem by the KKT-checked
solver. Expected returns, costs and capacities are caller assumptions; outputs
are research estimates, never orders.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.stats import chi2

from gig import checks
from gig.portfolio import qp
from gig.portfolio.rebalance import _cap, _solve, _vector
from gig.risk.var_models import _covariance, _exposures

MAX_CELLS = 192
MAX_FACTORS = 16
FREE_UNITS = 1e3  # hedge size, in multiples of the largest book exposure, treated as unbounded


def _costs(value, n: int, name: str = "linear_costs") -> np.ndarray:
    result = _vector(value, n, name)
    if result.min() < 0 or result.max() > 1:
        raise ValueError(f"{name} must be decimals from 0 to 1 per unit traded")
    return result


def _bounds(lower, upper, n: int, low: float, high: float) -> tuple[np.ndarray, np.ndarray]:
    below = np.full(n, low) if lower is None else _vector(lower, n, "lower_bounds")
    above = np.full(n, high) if upper is None else _vector(upper, n, "upper_bounds")
    if (below > above).any() or below.min() < -10 or above.max() > 10:
        raise ValueError("bounds must satisfy -10 <= lower <= upper <= 10")
    return below, above


def _clean(weights: np.ndarray, lower: np.ndarray, upper: np.ndarray) -> np.ndarray:
    """Remove interior-point dust without moving a weight by more than its tolerance."""
    result = np.clip(weights, lower, upper)
    result[np.abs(result) < 1e-7] = 0.
    return result+0.


def _path_program(alpha: np.ndarray, cov: np.ndarray, start: np.ndarray, costs: np.ndarray, aversion: float,
                  lower: np.ndarray, upper: np.ndarray, gross: float, net: float) -> np.ndarray:
    """Optimal weight path with variables [longs, shorts, buys, sells] per period."""
    periods, n = alpha.shape
    block = 4*n
    size = periods*block
    p, q = np.zeros((size, size)), np.zeros(size)
    a, b = np.zeros((periods*n, size)), np.zeros(periods*n)
    rows, limits = [-np.eye(size)], [np.zeros(size)]
    reach = 1+2*gross+float(np.abs(start).max())
    identity = np.eye(n)
    for t in range(periods):
        at = t*block
        position = np.hstack([identity, -identity])
        p[at:at+2*n, at:at+2*n] = aversion*position.T @ cov @ position
        q[at:at+block] = np.r_[-alpha[t], alpha[t], costs, costs]
        row = slice(t*n, (t+1)*n)
        a[row, at:at+2*n] = position
        a[row, at+2*n:at+4*n] = np.hstack([-identity, identity])
        if t:
            a[row, at-block:at-block+2*n] = -position
        else:
            b[row] = start
        step = np.zeros((2*n+2, size))
        step[:n, at:at+2*n], step[n:2*n, at:at+2*n] = position, -position
        step[2*n, at:at+2*n] = 1.
        step[2*n+1, at:at+n], step[2*n+1, at+n:at+2*n] = 1., -1.
        # Free trading leaves buys and sells undetermined together, so each leg is bounded.
        legs = np.zeros((2*n, size))
        legs[:, at+2*n:at+4*n] = np.eye(2*n)
        rows += [step, legs]
        limits += [np.r_[upper, -lower, gross, net], np.full(2*n, reach)]
    solved = qp.solve(p, q, a, b, np.vstack(rows), np.concatenate(limits))
    return np.array([_clean(leg[0]-leg[1], lower, upper) for leg in solved.x.reshape(periods, 4, n)])


def _path_value(path: np.ndarray, alpha: np.ndarray, cov: np.ndarray, start: np.ndarray, costs: np.ndarray,
                aversion: float) -> tuple[float, list[dict]]:
    previous, rows, total = start, [], 0.
    for t, weights in enumerate(path):
        trade = np.abs(weights-previous)
        expected, variance, cost = float(alpha[t] @ weights), float(weights @ cov @ weights), float(costs @ trade)
        total += expected-.5*aversion*variance-cost
        rows.append({"period": t+1, "weights": weights.tolist(), "expected_return": expected,
                     "volatility": math.sqrt(max(variance, 0.)), "turnover": float(trade.sum()), "cost": cost,
                     "gross": float(np.abs(weights).sum()), "net": float(weights.sum())})
        previous = weights
    return total, rows


def multi_period_allocation(expected_returns, covariance, *, linear_costs, horizon, current_weights=None,
                            half_life=None, risk_aversion=5., lower_bounds=None, upper_bounds=None,
                            max_gross=1., max_net=1.) -> dict:
    """Plan a weight path that trades decaying expected returns against risk and cost.

    Expected returns halve every ``half_life`` periods. Uninvested capital is
    cash at zero return. The single-period policy re-solved each period on the
    same assumptions is reported as the benchmark it must not underperform.
    """
    cov = _covariance(covariance)
    n = cov.shape[0]
    mu = _vector(expected_returns, n, "expected_returns")
    periods = checks.integer(horizon, "horizon", 1, 24)
    if periods*n > MAX_CELLS:
        raise ValueError(f"horizon times assets must not exceed {MAX_CELLS}")
    costs = _costs(linear_costs, n)
    start = np.zeros(n) if current_weights is None else _vector(current_weights, n, "current_weights")
    aversion = checks.number(risk_aversion, "risk_aversion", positive=True, high=1e6)
    gross = checks.number(max_gross, "max_gross", positive=True, high=10.)
    net = checks.number(max_net, "max_net", low=0., high=10.)
    lower, upper = _bounds(lower_bounds, upper_bounds, n, 0., gross)
    decay = 1. if half_life is None else .5**(1/checks.number(half_life, "half_life", positive=True, high=1e6))
    alpha = np.array([mu*decay**t for t in range(periods)])
    path = _path_program(alpha, cov, start, costs, aversion, lower, upper, gross, net)
    utility, rows = _path_value(path, alpha, cov, start, costs, aversion)
    held, myopic = start, []
    for t in range(periods):
        held = _path_program(alpha[t:t+1], cov, held, costs, aversion, lower, upper, gross, net)[0]
        myopic.append(held)
    myopic_utility, myopic_rows = _path_value(np.array(myopic), alpha, cov, start, costs, aversion)
    return {"method": "CONVEX_MULTI_PERIOD_MEAN_VARIANCE_LINEAR_COST", "assets": n, "horizon": periods,
            "weights": path[0].tolist(), "path": rows, "utility": utility, "myopic_utility": myopic_utility,
            "planning_gain": utility-myopic_utility, "total_cost": math.fsum(r["cost"] for r in rows),
            "myopic_total_cost": math.fsum(r["cost"] for r in myopic_rows),
            "first_period_turnover": rows[0]["turnover"], "decay_per_period": decay,
            "assumption_limits": "CALLER_EXPECTED_RETURNS_CONSTANT_COVARIANCE_LINEAR_COSTS_NO_RETURN_DRIFT_IN_WEIGHTS",
            "classification": "MODEL_ESTIMATE"}


def market_neutral(expected_returns, covariance, *, factor_exposures=None, linear_costs=None, current_weights=None,
                   lower_bounds=None, upper_bounds=None, max_gross=1., max_name=.25, net_exposure=0.,
                   risk_aversion=5.) -> dict:
    """Long-short allocation with exact net and factor exposure under gross and name limits."""
    cov = _covariance(covariance)
    n = cov.shape[0]
    mu = _vector(expected_returns, n, "expected_returns")
    costs = np.zeros(n) if linear_costs is None else _costs(linear_costs, n)
    start = np.zeros(n) if current_weights is None else _vector(current_weights, n, "current_weights")
    gross = checks.number(max_gross, "max_gross", positive=True, high=10.)
    name = checks.number(max_name, "max_name", positive=True, high=10.)
    net = checks.number(net_exposure, "net_exposure", low=-10., high=10.)
    aversion = checks.number(risk_aversion, "risk_aversion", positive=True, high=1e6)
    lower, upper = _bounds(lower_bounds, upper_bounds, n, -name, name)
    lower, upper = np.maximum(lower, -name), np.minimum(upper, name)
    if (lower > upper).any():
        raise ValueError("bounds conflict with max_name")
    factors = np.zeros((n, 0))
    if factor_exposures is not None:
        factors = checks.array(factor_exposures, "factor_exposures", dimensions=2, maximum=64*MAX_FACTORS)
        if factors.shape[0] != n or factors.shape[1] > MAX_FACTORS:
            raise ValueError("factor_exposures needs one row per asset and at most 16 factors")
    identity, zero = np.eye(n), np.zeros((n, n))
    position = np.hstack([identity, -identity, zero, zero])
    neutral = np.column_stack([np.ones(n), factors]).T
    a = np.vstack([neutral @ position, position+np.hstack([zero, zero, -identity, identity])])
    b = np.r_[net, np.zeros(factors.shape[1]), start]
    g = np.vstack([-np.eye(4*n), position, -position, np.r_[np.ones(2*n), np.zeros(2*n)],
                   np.hstack([np.zeros((2*n, 2*n)), np.eye(2*n)])])
    h = np.r_[np.zeros(4*n), upper, -lower, gross, np.full(2*n, 1+2*gross+float(np.abs(start).max()))]
    solved = qp.solve(aversion*position.T @ cov @ position, np.r_[-mu, mu, costs, costs], a, b, g, h)
    weights = np.clip(position @ solved.x, lower, upper)
    weights[np.abs(weights) < 1e-9] = 0.
    residual = factors.T @ weights
    variance, trade = float(weights @ cov @ weights), np.abs(weights-start)
    marginal = cov @ weights
    return {"method": "CONVEX_LONG_SHORT_EXACT_NEUTRALITY", "assets": n, "factors": factors.shape[1],
            "weights": weights.tolist(), "gross": float(np.abs(weights).sum()), "net": float(weights.sum()),
            "longs": int((weights > 0).sum()), "shorts": int((weights < 0).sum()),
            "expected_return": float(mu @ weights), "volatility": math.sqrt(max(variance, 0.)),
            "expected_cost": float(costs @ trade), "turnover": float(trade.sum()),
            "factor_exposure": residual.tolist(),
            "max_absolute_neutrality_error": float(max(abs(weights.sum()-net), np.abs(residual).max(initial=0.))),
            "risk_contributions": (weights*marginal/variance).tolist() if variance > 0 else None,
            "gross_limit_binding": bool(np.abs(weights).sum() >= gross-1e-7), "duality_gap": solved.duality_gap,
            "assumption_limits": "CALLER_ALPHAS_AND_EXPOSURES_BORROW_AVAILABILITY_AND_FEES_NOT_MODELLED",
            "classification": "MODEL_ESTIMATE"}


def robust_allocation(expected_returns, covariance, observations, *, confidence=.9, risk_aversion=5.,
                      max_weight=1.) -> dict:
    """Long-only allocation maximizing utility at the worst mean inside its sampling ellipsoid.

    The ellipsoid is ``(m-mean)' inv(cov/observations) (m-mean) <= chi2(n)``,
    the joint confidence region of a sample mean with known covariance.
    """
    cov = _covariance(covariance)
    n = cov.shape[0]
    mu = _vector(expected_returns, n, "expected_returns")
    count = checks.integer(observations, "observations", 2, 10**7)
    level = checks.confidence(confidence)
    aversion = checks.number(risk_aversion, "risk_aversion", positive=True, high=1e6)
    cap = _cap(max_weight, n)
    radius = math.sqrt(float(chi2.ppf(level, n))/count)

    def optimum(kappa: float) -> np.ndarray:
        def value(w):
            return float(-mu @ w+kappa*math.sqrt(w @ cov @ w)+.5*aversion*w @ cov @ w)

        def gradient(w):
            return -mu+cov @ w*(kappa/math.sqrt(w @ cov @ w)+aversion)
        return _solve(value, gradient, np.full(n, 1/n), np.zeros(n), np.full(n, cap), np.ones((1, n)), np.ones(1))

    def worst(w: np.ndarray) -> float:
        return float(mu @ w-radius*math.sqrt(w @ cov @ w))

    def utility(w: np.ndarray) -> float:
        return worst(w)-.5*aversion*float(w @ cov @ w)

    robust, nominal = optimum(radius), optimum(0.)
    volatility = math.sqrt(robust @ cov @ robust)
    return {"method": "ELLIPSOIDAL_WORST_CASE_MEAN_VARIANCE", "assets": n, "confidence": level,
            "weights": robust.tolist(), "nominal_weights": nominal.tolist(), "radius": radius,
            "expected_return": float(mu @ robust), "worst_case_return": worst(robust),
            "nominal_worst_case_return": worst(nominal), "worst_case_utility": utility(robust),
            "nominal_worst_case_utility": utility(nominal), "volatility": volatility,
            "worst_case_means": (mu-radius*(cov @ robust)/volatility).tolist(),
            "active_share_from_nominal": float(.5*np.abs(robust-nominal).sum()),
            "assumption_limits": "KNOWN_COVARIANCE_IID_SAMPLE_MEAN_REGION_MODEL_ERROR_NOT_COVERED",
            "classification": "MODEL_ESTIMATE"}


def hedge_overlay(exposures, covariance, hedge_exposures, *, hedge_costs=None, max_units=None,
                  risk_aversion=None) -> dict:
    """Hedge units minimizing residual variance, optionally charged for their cost.

    ``hedge_exposures[k]`` is the exposure one unit of hedge ``k`` adds to each
    asset. Without ``risk_aversion`` the hedge is pure minimum variance.
    """
    cov = _covariance(covariance)
    n = cov.shape[0]
    book = _exposures(exposures, n, "exposures")
    units = checks.array(hedge_exposures, "hedge_exposures", dimensions=2, maximum=32*64)
    k = units.shape[0]
    if units.shape[1] != n or k > 32 or not np.abs(units).max(axis=1).all():
        raise ValueError("hedge_exposures needs 1 to 32 nonzero rows with one value per asset")
    costs = np.zeros(k)
    if (hedge_costs is None) != (risk_aversion is None):
        raise ValueError("hedge_costs and risk_aversion must be supplied together")
    aversion = 1.
    if hedge_costs is not None:
        costs = _vector(hedge_costs, k, "hedge_costs")
        if costs.min() < 0:
            raise ValueError("hedge_costs must be nonnegative")
        aversion = checks.number(risk_aversion, "risk_aversion", positive=True, high=1e6)
    limit = np.full(k, np.inf) if max_units is None else _vector(max_units, k, "max_units")
    if limit.min() < 0:
        raise ValueError("max_units must be nonnegative")
    # Solve in units of the book and of each hedge's own size, so currency scale cannot set the tolerance.
    money = float(np.abs(book).max())
    size = np.abs(units).max(axis=1)/money
    scaled = units/money/size[:, None]
    quadratic = aversion*scaled @ cov @ scaled.T
    slope = aversion*scaled @ cov @ (book/money)
    charge = costs/size/money**2
    split = np.hstack([np.eye(k), -np.eye(k)])
    caps = np.minimum(limit*size, FREE_UNITS)
    solved = qp.solve(split.T @ quadratic @ split, split.T @ slope+np.r_[charge, charge], np.zeros((0, 2*k)), np.zeros(0),
                      np.vstack([-np.eye(2*k), np.eye(2*k)]), np.r_[np.zeros(2*k), caps, caps])
    scaled_units = split @ solved.x
    if (np.isinf(limit) & (np.abs(scaled_units) > .99*FREE_UNITS)).any():
        raise ValueError("the hedges are nearly collinear; supply max_units")
    chosen = scaled_units/size
    residual = book+units.T @ chosen
    before, after = math.sqrt(book @ cov @ book), math.sqrt(max(float(residual @ cov @ residual), 0.))
    return {"method": "MINIMUM_VARIANCE_HEDGE_WITH_LINEAR_COST", "assets": n, "hedges": k,
            "hedge_units": chosen.tolist(), "residual_exposures": residual.tolist(), "unhedged_volatility": before,
            "hedged_volatility": after, "variance_removed": 1-(after/before)**2, "hedge_cost": float(costs @ np.abs(chosen)),
            "limits_binding": [bool(abs(value) >= top*(1-1e-7)) for value, top in zip(chosen, limit, strict=True)],
            "assumption_limits": "LINEAR_EXPOSURES_CALLER_COVARIANCE_NO_BASIS_OR_GAMMA_RISK",
            "classification": "MODEL_ESTIMATE"}


def capital_allocation(expected_returns, covariance, capital, breakeven_capital, *, max_capital=None,
                       risk_aversion=2.) -> dict:
    """Split capital across strategies whose return falls linearly to zero at ``breakeven_capital``.

    Strategy ``i`` running ``x`` earns ``mean_i*x*(1-x/breakeven_i)``. A
    nonpositive mean receives no capital. Capital may stay idle.
    """
    cov = _covariance(covariance)
    n = cov.shape[0]
    mu = _vector(expected_returns, n, "expected_returns")
    total = checks.number(capital, "capital", positive=True, high=1e15)
    breakeven = _vector(breakeven_capital, n, "breakeven_capital")
    if breakeven.min() <= 0:
        raise ValueError("breakeven_capital must be positive")
    limits = np.full(n, total) if max_capital is None else _vector(max_capital, n, "max_capital")
    if limits.min() < 0:
        raise ValueError("max_capital must be nonnegative")
    aversion = checks.number(risk_aversion, "risk_aversion", positive=True, high=1e6)
    upper = np.where(mu > 0, np.minimum(limits/total, 1.), 0.)
    decay = np.maximum(mu, 0.)*total/breakeven
    solved = qp.solve(aversion*cov+2*np.diag(decay), -mu, np.zeros((0, n)), np.zeros(0),
                      np.vstack([-np.eye(n), np.eye(n), np.ones((1, n))]), np.r_[np.zeros(n), upper, 1.])
    share = _clean(solved.x, np.zeros(n), upper)
    amount = share*total
    earned = mu*amount*(1-amount/breakeven)
    volatility = total*math.sqrt(max(float(share @ cov @ share), 0.))
    return {"method": "CAPACITY_DECAY_MEAN_VARIANCE_CAPITAL_SPLIT", "strategies": n, "capital": total,
            "allocations": amount.tolist(), "capital_shares": share.tolist(), "idle_capital": float(total-amount.sum()),
            "expected_profit": float(earned.sum()), "expected_profit_by_strategy": earned.tolist(),
            "profit_without_capacity_decay": float((mu*amount).sum()), "volatility": volatility,
            "capacity_used": (amount/breakeven).tolist(), "peak_profit_capital": (breakeven/2).tolist(),
            "marginal_value_of_capital": float(solved.inequality_multipliers[-1]),
            "assumption_limits": "CALLER_RETURNS_LINEAR_CAPACITY_DECAY_CONSTANT_COVARIANCE",
            "classification": "MODEL_ESTIMATE"}
