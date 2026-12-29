"""Surface fitting, structure search and book management for listed options.

Integer programs search caller-supplied quotes. Results are research structures
and hedge proposals; none is an order and no quote is assumed tradable.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, least_squares, milp
from scipy.stats import norm

from gig import checks
from gig.options.exotics import strategy


def _entries(value: Any, name: str, low: int, high: int, required: set[str], optional: frozenset[str] = frozenset()) -> list[dict]:
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise ValueError(f"{name} must list {low} to {high} entries")
    for row in value:
        if not isinstance(row, dict) or not required <= set(row) <= required | optional:
            raise ValueError(f"each {name} entry needs exactly: {', '.join(sorted(required))}"
                             + (f"; optional: {', '.join(sorted(optional))}" if optional else ""))
    return value


def _ssvi(k: np.ndarray, theta: float, rho: float, eta: float, gamma: float) -> np.ndarray:
    phi = eta/(theta**gamma*(1+theta)**(1-gamma))
    return .5*theta*(1+rho*phi*k+np.sqrt((phi*k+rho)**2+1-rho*rho))


def fit_ssvi(slices) -> dict:
    """Fit one arbitrage-free surface to several expiries.

    Gatheral and Jacquier's SSVI with ``phi = eta/(theta^gamma (1+theta)^(1-gamma))``.
    The search keeps at-the-money variance nondecreasing in expiry, ``gamma`` in
    ``(0, 1/2]`` and ``eta*(1+|rho|) <= 2``, which rule out calendar and
    butterfly arbitrage for every strike rather than on a grid.
    """
    rows = _entries(slices, "slices", 2, 24, {"ttm", "log_moneyness", "total_variance"})
    parsed = []
    for row in rows:
        ttm = checks.number(row["ttm"], "ttm", positive=True, high=30.)
        k = checks.array(row["log_moneyness"], "log_moneyness", dimensions=1, maximum=128, minimum=3)
        w = checks.array(row["total_variance"], "total_variance", dimensions=1, maximum=128, minimum=3)
        if k.shape != w.shape or w.min() <= 0 or len(np.unique(k)) != len(k) or np.abs(k).max() > 5:
            raise ValueError("each slice needs matching distinct log-moneyness within 5 and positive total variance")
        parsed.append((ttm, k, w))
    parsed.sort(key=lambda item: item[0])
    times = [item[0] for item in parsed]
    if len(set(times)) != len(times):
        raise ValueError("each expiry must appear once")
    centre = np.array([float(w[np.abs(k).argmin()]) for _, k, w in parsed])
    centre = np.maximum.accumulate(centre)
    count = len(parsed)

    def unpack(x: np.ndarray) -> tuple[np.ndarray, float, float, float]:
        rho = float(x[count])
        return np.cumsum(x[:count]), rho, 2*float(x[count+1])/(1+abs(rho)), float(x[count+2])

    def residuals(x: np.ndarray) -> np.ndarray:
        theta, rho, eta, gamma = unpack(x)
        return np.concatenate([(_ssvi(k, float(t), rho, eta, gamma)-w)/w.mean()/math.sqrt(len(k))
                               for (_, k, w), t in zip(parsed, theta, strict=True)])

    steps = np.maximum(np.diff(np.r_[0., centre]), 1e-6*centre[-1])
    lower = np.r_[1e-9, np.zeros(count-1), -.999, 1e-4, 1e-3]
    upper = np.r_[np.full(count, 20*centre[-1]), .999, 1., .5]
    fits = [least_squares(residuals, np.clip(np.r_[steps, rho, eta, gamma], lower, upper), bounds=(lower, upper),
                          xtol=1e-14, ftol=1e-14, gtol=1e-14, max_nfev=2000)
            for rho in (-.6, 0., .4) for eta in (.2, .7) for gamma in (.2, .45)]
    best = min(fits, key=lambda fit: fit.cost)
    theta, rho, eta, gamma = unpack(best.x)
    report = []
    for (ttm, k, w), t in zip(parsed, theta, strict=True):
        fitted = _ssvi(k, float(t), rho, eta, gamma)
        error = np.sqrt(fitted/ttm)-np.sqrt(w/ttm)
        phi = eta/(t**gamma*(1+t)**(1-gamma))
        report.append({"ttm": ttm, "quotes": len(k), "atm_total_variance": float(t), "atm_volatility": math.sqrt(t/ttm),
                       "atm_skew": float(rho*phi*math.sqrt(t)/(2*math.sqrt(ttm))), "fitted_total_variance": fitted.tolist(),
                       "volatility_rmse": float(np.sqrt(np.mean(error**2))), "largest_volatility_error": float(np.abs(error).max())})
    worst = max(report, key=lambda item: item["largest_volatility_error"])
    return {"method": "SSVI_ARBITRAGE_FREE_LEAST_SQUARES", "expiries": count, "quotes": sum(r["quotes"] for r in report),
            "parameters": {"rho": rho, "eta": eta, "gamma": gamma}, "slices": report,
            "volatility_rmse": math.sqrt(sum(r["volatility_rmse"]**2*r["quotes"] for r in report)/sum(r["quotes"] for r in report)),
            "largest_volatility_error": worst["largest_volatility_error"], "largest_error_ttm": worst["ttm"],
            "no_butterfly_condition": eta*(1+abs(rho)), "no_butterfly_limit": 2.,
            "arbitrage_state": "FREE_OF_CALENDAR_AND_BUTTERFLY_ARBITRAGE_BY_CONSTRUCTION",
            "constraint_binding": bool(eta*(1+abs(rho)) > 2-1e-6 or gamma > .5-1e-6 or bool((np.diff(theta) < 1e-9).any())),
            "optimizer_limits": "LOCAL_LEAST_SQUARES_FROM_TWELVE_STARTS", "classification": "MODEL_ESTIMATE"}


def greek_hedge(book, instruments, tolerances) -> dict:
    """Fewest-cost whole contracts that bring every named Greek inside its tolerance."""
    if not isinstance(tolerances, dict) or not 1 <= len(tolerances) <= 8 or not isinstance(book, dict) or set(book) != set(tolerances):
        raise ValueError("book and tolerances must name the same 1 to 8 Greeks")
    names = sorted(tolerances)
    if any(not isinstance(name, str) or not 1 <= len(name) <= 32 for name in names):
        raise ValueError("Greek names must be short strings")
    start = np.array([checks.number(book[name], name, low=-1e15, high=1e15) for name in names])
    band = np.array([checks.number(tolerances[name], "tolerance", low=0., high=1e15) for name in names])
    items = _entries(instruments, "instruments", 1, 64, {"name", "greeks", "cost", "max_contracts"})
    labels = [row["name"] for row in items]
    if any(not isinstance(label, str) or not 1 <= len(label) <= 64 for label in labels) or len(set(labels)) != len(labels):
        raise ValueError("instrument names must be distinct short strings")
    table = np.zeros((len(names), len(items)))
    for j, row in enumerate(items):
        if not isinstance(row["greeks"], dict) or not set(row["greeks"]) <= set(names):
            raise ValueError("instrument greeks may name only the book's Greeks")
        for i, name in enumerate(names):
            table[i, j] = checks.number(row["greeks"].get(name, 0.), name, low=-1e12, high=1e12)
    cost = np.array([checks.number(row["cost"], "cost", low=0., high=1e9) for row in items])
    limit = np.array([checks.integer(row["max_contracts"], "max_contracts", 0, 1_000_000) for row in items], dtype=float)
    scale = np.maximum(np.maximum(np.abs(start), band), 1.)
    # A vanishing charge per contract picks the smallest hedge among equally cheap ones.
    charge = cost+1e-9*max(1., float(cost.max()))
    solved = milp(np.r_[charge, charge], integrality=np.ones(2*len(items)), bounds=Bounds(np.zeros(2*len(items)), np.r_[limit, limit]),
                  constraints=LinearConstraint(np.hstack([table, -table])/scale[:, None], (-band-start)/scale, (band-start)/scale),
                  options={"time_limit": 10., "mip_rel_gap": 0.})
    if solved.status == 2:
        raise ValueError("no whole-contract hedge meets every tolerance within the contract limits")
    if solved.x is None or solved.status != 0:
        raise ValueError("the hedge search did not finish; relax a tolerance or reduce the instruments")
    counts = np.rint(solved.x[:len(items)])-np.rint(solved.x[len(items):])
    after = start+table @ counts
    if (np.abs(after) > band*(1+1e-6)+1e-6*scale).any():
        raise ValueError("the hedge search returned an inconsistent result")
    return {"method": "INTEGER_GREEK_NEUTRALIZATION", "instruments": len(items),
            "contracts": [{"name": label, "contracts": int(n), "cost": float(abs(n)*c)}
                          for label, n, c in zip(labels, counts, cost, strict=True) if n],
            "total_contracts": int(np.abs(counts).sum()), "hedge_cost": float(np.abs(counts) @ cost),
            "before": dict(zip(names, start.tolist(), strict=True)), "after": dict(zip(names, after.tolist(), strict=True)),
            "tolerances": dict(zip(names, band.tolist(), strict=True)), "optimality": "PROVEN",
            "assumption_limits": "LOCAL_GREEKS_ONLY_CALLER_COSTS_NO_FILL_OR_REPRICING_RISK", "orders_submitted": 0,
            "classification": "MODEL_ESTIMATE"}


def option_structure(quotes, prices, *, probabilities=None, max_loss, max_contracts=10, max_legs=4, fee=0.,
                     multiplier=100.) -> dict:
    """Best expected-profit structure from bid and ask quotes with a hard expiry loss limit.

    All quotes share one expiry. The loss limit holds at every expiry price, not
    only in the scenarios: profit is linear between strikes, so it is enforced at
    zero, at each strike and through the slope above the highest strike.
    """
    rows = _entries(quotes, "quotes", 1, 64, {"kind", "strike", "bid", "ask"})
    parsed = []
    for row in rows:
        if row["kind"] not in ("CALL", "PUT"):
            raise ValueError("quote kind must be CALL or PUT")
        strike = checks.number(row["strike"], "strike", positive=True, high=1e9)
        bid, ask = checks.number(row["bid"], "bid", low=0., high=1e9), checks.number(row["ask"], "ask", positive=True, high=1e9)
        if bid > ask:
            raise ValueError("bid must not exceed ask")
        parsed.append((row["kind"], strike, bid, ask))
    if len({item[:2] for item in parsed}) != len(parsed):
        raise ValueError("list each contract once")
    at = checks.array(prices, "prices", dimensions=1, maximum=2000)
    if at.min() < 0:
        raise ValueError("prices must be nonnegative")
    chance = np.full(len(at), 1/len(at))
    if probabilities is not None:
        chance = checks.array(probabilities, "probabilities", dimensions=1, maximum=2000)
        if chance.shape != at.shape or chance.min() < 0 or abs(chance.sum()-1) > 1e-9:
            raise ValueError("probabilities must be nonnegative, sum to one and match prices")
    size = checks.number(multiplier, "multiplier", positive=True, high=1e6)
    loss = checks.number(max_loss, "max_loss", positive=True, high=1e12)/size
    charge = checks.number(fee, "fee", low=0., high=1e6)/size
    most, legs = checks.integer(max_contracts, "max_contracts", 1, 1000), checks.integer(max_legs, "max_legs", 1, 8)
    n = len(parsed)

    def payoff(points: np.ndarray) -> np.ndarray:
        return np.column_stack([np.maximum(points-k, 0.) if kind == "CALL" else np.maximum(k-points, 0.)
                                for kind, k, _, _ in parsed])

    buy = np.array([ask+charge for *_, ask in parsed])
    sell = np.array([bid-charge for _, _, bid, _ in parsed])
    average = chance @ payoff(at)
    knots = np.array(sorted({0., *(k for _, k, _, _ in parsed)}))
    table = payoff(knots)
    calls = np.array([float(kind == "CALL") for kind, *_ in parsed])
    # Variables: contracts bought, contracts sold, then whether each contract is bought or sold.
    objective = np.r_[buy-average, average-sell, np.full(2*n, 1e-9)]
    eye, none = np.eye(n), np.zeros((n, n))
    constraints = [
        LinearConstraint(np.hstack([table-buy, sell-table, np.zeros((len(knots), 2*n))]), -loss, np.inf),
        LinearConstraint(np.r_[calls, -calls, np.zeros(2*n)][None], 0., np.inf),
        LinearConstraint(np.vstack([np.hstack([eye, none, -most*eye, none]), np.hstack([none, eye, none, -most*eye])]), -np.inf, 0.),
        LinearConstraint(np.hstack([none, none, eye, eye]), -np.inf, 1.),
        LinearConstraint(np.r_[np.zeros(2*n), np.ones(2*n)][None], 0., legs),
    ]
    solved = milp(objective, integrality=np.ones(4*n), bounds=Bounds(np.zeros(4*n), np.r_[np.full(2*n, most), np.ones(2*n)]),
                  constraints=constraints, options={"time_limit": 15., "mip_rel_gap": 0.})
    if solved.x is None or solved.status not in (0, 1):
        raise ValueError("the structure search did not finish")
    counts = np.rint(solved.x[:n])-np.rint(solved.x[n:2*n])
    result: dict[str, Any] = {
        "method": "INTEGER_OPTION_STRUCTURE_SEARCH", "quotes": n, "scenarios": len(at), "max_loss_limit": loss*size,
        "optimality": "PROVEN" if solved.status == 0 else "BEST_FOUND_WITHIN_TIME_LIMIT",
        "assumption_limits": "CALLER_SCENARIOS_ONE_EXPIRY_NO_EARLY_EXERCISE_MARGIN_OR_DEPTH_BEYOND_QUOTES",
        "orders_submitted": 0, "classification": "MODEL_ESTIMATE"}
    if not counts.any():
        return {**result, "state": "NO_POSITIVE_EXPECTED_STRUCTURE", "legs": [], "expected_profit": 0., "max_loss": 0.,
                "probability_of_profit": None}
    chosen = [{"kind": kind, "strike": k, "quantity": int(c), "premium": ask if c > 0 else bid}
              for (kind, k, bid, ask), c in zip(parsed, counts, strict=True) if c]
    fees = charge*float(np.abs(counts).sum())
    paid = float(np.where(counts > 0, counts*np.array([ask for *_, ask in parsed]), counts*np.array([b for _, _, b, _ in parsed])).sum())
    profit = (payoff(at) @ counts-paid-fees)*size
    profile = strategy(chosen, multiplier=size)
    if profile["max_loss_state"] != "BOUNDED" or profile["max_loss"]+fees*size > loss*size*(1+1e-6)+1e-6:
        raise ValueError("the structure search returned an inconsistent result")
    return {**result, "state": "AVAILABLE", "legs": chosen, "expected_profit": float(chance @ profit), "net_premium": paid*size,
            "fees": fees*size, "max_loss": profile["max_loss"]+fees*size,
            "max_profit": None if profile["max_profit"] is None else profile["max_profit"]-fees*size,
            "max_profit_state": profile["max_profit_state"], "breakevens_before_fees": profile["breakevens"],
            "probability_of_profit": float(chance[profit > 0].sum()), "worst_scenario_profit": float(profit.min())}


def volatility_premium(returns, implied, *, annualization=252) -> dict:
    """Compare implied volatility by term with a forecast of realized volatility.

    The forecast regresses each term's future realized variance on daily, weekly
    and monthly past variance. Its error is measured only on later dates than
    those used to fit it, and a term is called rich or cheap only beyond it.
    """
    series = checks.array(returns, "returns", dimensions=1, maximum=5000, minimum=250)
    terms = _entries(implied, "implied", 1, 16, {"days", "volatility"})
    year = checks.integer(annualization, "annualization", 1, 366)
    square = series**2
    total = np.r_[0., np.cumsum(square)]
    n = len(series)

    def average(end: np.ndarray, width: int) -> np.ndarray:
        return (total[end]-total[end-width])/width

    rows: list[dict[str, Any]] = []
    seen: set[int] = set()
    for term in terms:
        days = checks.integer(term["days"], "days", 1, 126)
        quoted = checks.number(term["volatility"], "volatility", positive=True, high=5.)
        if days in seen:
            raise ValueError("list each term once")
        seen.add(days)
        ends = np.arange(22, n-days+1)
        if len(ends) < 4*days+60:
            raise ValueError("too little history to forecast and test this term")
        design = np.column_stack([np.ones(len(ends)), average(ends, 1), average(ends, 5), average(ends, 22)])
        future = average(ends+days, days)
        split = len(ends)*2//3
        # Outcomes overlapping the test period are excluded from the fit.
        train = np.arange(max(split-days, 30))
        beta = np.linalg.lstsq(design[train], future[train], rcond=None)[0]
        floor = float(future[train].min())
        predicted = np.maximum(design[split:] @ beta, floor)
        errors = np.sqrt(predicted*year)-np.sqrt(future[split:]*year)
        final = np.linalg.lstsq(design, future, rcond=None)[0]
        last = np.array([n])
        latest = np.r_[1., average(last, 1), average(last, 5), average(last, 22)]
        forecast = math.sqrt(max(float(latest @ final), float(future.min()))*year)
        rmse = float(np.sqrt(np.mean(errors**2)))
        realized = np.sqrt(future*year)
        adjusted = forecast-float(errors.mean())
        gap = quoted-adjusted
        rows.append({"days": days, "implied_volatility": quoted, "forecast_volatility": forecast,
                     "bias_adjusted_forecast": adjusted, "premium": gap, "variance_premium": quoted**2-max(adjusted, 0.)**2,
                     "forecast_rmse": rmse, "premium_in_forecast_errors": gap/rmse if rmse > 0 else None,
                     "implied_percentile_of_realized": float(np.mean(realized < quoted)),
                     "state": "RICH" if gap > rmse else "CHEAP" if gap < -rmse else "WITHIN_FORECAST_ERROR",
                     "test_dates": len(errors), "independent_test_periods": len(errors)//days})
    ranked = sorted(rows, key=lambda r: -abs(r["premium_in_forecast_errors"] or 0.))
    return {"method": "HETEROGENEOUS_VARIANCE_FORECAST_VERSUS_IMPLIED", "observations": n, "terms": rows,
            "largest_premium_days": ranked[0]["days"], "largest_premium": ranked[0]["premium"],
            "largest_premium_in_errors": ranked[0]["premium_in_forecast_errors"], "largest_premium_state": ranked[0]["state"],
            "assumption_limits": "DAILY_RETURNS_ONLY_OVERLAPPING_PERIODS_NO_JUMP_OR_EVENT_CALENDAR_NO_TRADE_COST",
            "classification": "MODEL_ESTIMATE"}


def hedge_simulation(spot, strike, ttm, *, implied_volatility, realized_volatility, rate=0., drift=0., call=True, quantity=-1.,
                     rebalances=21, cost_bps=0., delta_band=0., hedge_volatility=None, paths=20000, seed=0) -> dict:
    """Seeded profit of holding one option to expiry while delta hedging at discrete times.

    The option trades at ``implied_volatility`` and the underlying moves with
    ``realized_volatility``. With ``delta_band`` the hedge is left alone until
    it drifts further than the band from its target.
    """
    s = checks.number(spot, "spot", positive=True, high=1e9)
    k = checks.number(strike, "strike", positive=True, high=1e9)
    years = checks.number(ttm, "ttm", positive=True, high=10.)
    sigma = checks.number(implied_volatility, "implied_volatility", positive=True, high=5.)
    actual = checks.number(realized_volatility, "realized_volatility", positive=True, high=5.)
    hedge = sigma if hedge_volatility is None else checks.number(hedge_volatility, "hedge_volatility", positive=True, high=5.)
    r, mu = checks.number(rate, "rate", low=-.2, high=1.), checks.number(drift, "drift", low=-5., high=5.)
    size = checks.number(quantity, "quantity", low=-1e9, high=1e9)
    steps, count = checks.integer(rebalances, "rebalances", 1, 2000), checks.integer(paths, "paths", 100, 200000)
    charge = checks.number(cost_bps, "cost_bps", low=0., high=1000.)/1e4
    band = checks.number(delta_band, "delta_band", low=0., high=1.)
    draw = checks.integer(seed, "seed", 0, 2**32-1)
    if not isinstance(call, bool) or size == 0 or steps*count > 40_000_000:
        raise ValueError("call must be boolean, quantity nonzero and rebalances times paths at most 40 million")
    step, sign = years/steps, 1. if call else -1.

    def greeks(price: np.ndarray, left: float, vol: float) -> tuple[np.ndarray, np.ndarray]:
        d1 = (np.log(price/k)+(r+.5*vol*vol)*left)/(vol*math.sqrt(left))
        value = sign*(price*norm.cdf(sign*d1)-k*math.exp(-r*left)*norm.cdf(sign*(d1-vol*math.sqrt(left))))
        return value, sign*norm.cdf(sign*d1)

    rng = np.random.default_rng(draw)
    price = np.full(count, s)
    premium = float(greeks(np.array([s]), years, sigma)[0][0])
    shares = -size*greeks(price, years, hedge)[1]
    costs = charge*np.abs(shares)*price
    cash = -size*premium-shares*price-costs
    trades = np.zeros(count)
    for i in range(1, steps+1):
        price = price*np.exp((mu-.5*actual**2)*step+actual*math.sqrt(step)*rng.standard_normal(count))
        cash *= math.exp(r*step)
        if i < steps:
            target = -size*greeks(price, years-i*step, hedge)[1]
            move = np.where(np.abs(target-shares) > band*abs(size), target-shares, 0.)
            fee = charge*np.abs(move)*price
            cash -= move*price+fee
            costs += fee
            trades += move != 0
            shares = shares+move
    closing = charge*np.abs(shares)*price
    profit = cash+shares*price-closing+size*np.maximum(sign*(price-k), 0.)
    tail = np.sort(profit)[:max(1, count//20)]
    deviation = float(profit.std(ddof=1))
    fair = float(greeks(np.array([s]), years, actual)[0][0])
    return {"method": "SEEDED_DISCRETE_DELTA_HEDGE", "paths": count, "seed": draw, "rebalances": steps, "premium": premium,
            "mean_profit": float(profit.mean()), "standard_error": deviation/math.sqrt(count), "profit_deviation": deviation,
            "mean_cost": float((costs+closing).mean()), "mean_rebalance_trades": float(trades.mean()),
            "worst_five_percent_mean": float(tail.mean()), "probability_of_loss": float(np.mean(profit < 0)),
            "quantiles": {str(q): float(np.quantile(profit, q)) for q in (.01, .05, .5, .95, .99)},
            "volatility_edge_at_expiry": -size*(premium-fair)*math.exp(r*years),
            "assumption_limits": "LOGNORMAL_CONSTANT_VOLATILITY_NO_JUMPS_CONTINUOUS_QUOTES_AT_REBALANCE",
            "simulation_state": "SEEDED_MONTE_CARLO", "classification": "MODEL_ESTIMATE"}


def expiry_plan(positions, spot, ttm, volatility, *, shares=0., cash=0., rate=0., pin_band=.01, multiplier=100.) -> dict:
    """Share and cash position after expiry for every price region of one underlying.

    Contracts in the money by any amount are exercised. Probabilities come from
    a lognormal price at the stated volatility.
    """
    legs = _entries(positions, "positions", 1, 128, {"kind", "strike", "quantity"})
    s = checks.number(spot, "spot", positive=True, high=1e9)
    years = checks.number(ttm, "ttm", positive=True, high=5.)
    sigma = checks.number(volatility, "volatility", positive=True, high=5.)
    held = checks.number(shares, "shares", low=-1e12, high=1e12)
    money = checks.number(cash, "cash", low=-1e15, high=1e15)
    r = checks.number(rate, "rate", low=-.2, high=1.)
    band = checks.number(pin_band, "pin_band", low=0., high=.2)
    size = checks.number(multiplier, "multiplier", positive=True, high=1e6)
    parsed = []
    for leg in legs:
        if leg["kind"] not in ("CALL", "PUT"):
            raise ValueError("position kind must be CALL or PUT")
        quantity = checks.integer(leg["quantity"], "quantity", -1_000_000, 1_000_000)
        parsed.append((leg["kind"], checks.number(leg["strike"], "strike", positive=True, high=1e9), quantity))
    spread = sigma*math.sqrt(years)

    def below(price: float) -> float:
        return float(norm.cdf((math.log(price/s)-(r-.5*sigma**2)*years)/spread)) if price > 0 else 0.

    strikes = sorted({k for _, k, _ in parsed})
    edges = [0., *strikes, math.inf]
    regions: list[dict[str, Any]] = []
    for low, high in zip(edges, edges[1:], strict=False):
        delivered = paid = 0.
        for kind, k, quantity in parsed:
            if (kind == "CALL" and low >= k) or (kind == "PUT" and high <= k):
                change = quantity*size*(1 if kind == "CALL" else -1)
                delivered += change
                paid -= change*k
        regions.append({"from": low, "to": None if math.isinf(high) else high,
                        "probability": (1. if math.isinf(high) else below(high))-below(low), "shares_delivered": delivered,
                        "shares_after": held+delivered, "cash_after": money+paid})
    pins: list[dict[str, Any]] = []
    for k in strikes:
        net = sum(quantity for _, strike, quantity in parsed if strike == k)
        short = -sum(min(quantity, 0) for _, strike, quantity in parsed if strike == k)
        pins.append({"strike": k, "net_contracts": net, "short_contracts": short,
                     "probability_near_strike": below(k*(1+band))-below(k*(1-band)), "uncertain_shares": short*size})
    exposed = [p for p in pins if p["short_contracts"]]
    needed = min(row["cash_after"] for row in regions)
    return {"method": "LOGNORMAL_EXPIRY_DELIVERY_PLAN", "regions": regions, "pins": pins,
            "expected_shares_after": math.fsum(row["probability"]*row["shares_after"] for row in regions),
            "largest_long_shares": max(row["shares_after"] for row in regions),
            "largest_short_shares": -min(min(row["shares_after"] for row in regions), 0.),
            "largest_cash_shortfall": -min(needed, 0.),
            "probability_of_cash_shortfall": math.fsum(row["probability"] for row in regions if row["cash_after"] < 0),
            "largest_pin_probability": max((p["probability_near_strike"] for p in exposed), default=0.),
            "assumption_limits": "EXERCISE_IF_IN_THE_MONEY_NO_EARLY_OR_CONTRARY_EXERCISE_LOGNORMAL_PRICE",
            "classification": "MODEL_ESTIMATE"}
