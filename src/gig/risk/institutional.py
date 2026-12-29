"""Tail, reverse-stress, counterparty and margin risk on caller-supplied inputs.

Losses are positive numbers. Each routine states the assumptions it relies on;
none reproduces a clearing house's, dealer's or regulator's own calculation.
"""
from __future__ import annotations

import math
from fractions import Fraction
from typing import Any

import numpy as np
from scipy.optimize import brentq, minimize
from scipy.stats import norm

from gig import checks
from gig.ml.bounded.tails import MIN_EXCEEDANCES, SHAPE_BOUNDS, _gpd_loglike
from gig.options.analytics import black_scholes
from gig.risk.var_models import CONVENTION, _covariance, _exposures


def _rows(value, name: str, maximum: int, required: set[str], optional: frozenset[str] = frozenset()) -> list[dict]:
    if not isinstance(value, list) or not 1 <= len(value) <= maximum:
        raise ValueError(f"{name} must list 1 to {maximum} entries")
    for row in value:
        if not isinstance(row, dict) or not required <= set(row) <= required | optional:
            raise ValueError(f"each {name} entry needs exactly: {', '.join(sorted(required))}"
                             + (f"; optional: {', '.join(sorted(optional))}" if optional else ""))
    return value


def _label(value, name: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= 64 or value != value.strip():
        raise ValueError(f"{name} must be a short trimmed string")
    return value


def generalized_pareto_tail(returns, *, threshold_quantile=.9, confidence=.99) -> dict:
    """Peaks-over-threshold value at risk and expected shortfall of one return series."""
    loss = -checks.array(returns, "returns", dimensions=1, maximum=5000, minimum=100)
    cut = checks.number(threshold_quantile, "threshold_quantile", low=.5, high=.99)
    level = checks.confidence(confidence)
    if level <= cut:
        raise ValueError("confidence must exceed threshold_quantile; the tail model covers only the tail")
    threshold = float(np.quantile(loss, cut))
    excess = loss[loss > threshold]-threshold
    if len(excess) < MIN_EXCEEDANCES or excess.min() == excess.max():
        raise ValueError("the threshold must leave at least ten distinct exceedances")
    unit = float(excess.mean())
    scaled = excess/unit

    def negative(parameters):
        value = _gpd_loglike(scaled, float(parameters[0]), float(parameters[1]))
        return -value if math.isfinite(value) else 1e12

    fits = [minimize(negative, [shape, scale], method="Nelder-Mead", bounds=[SHAPE_BOUNDS, (1e-9, 1e6)],
                     options={"xatol": 1e-10, "fatol": 1e-12, "maxiter": 4000, "maxfev": 8000})
            for shape, scale in ((.1, 1.), (-.2, 1.2), (.5, .6))]
    best = min(fits, key=lambda fit: fit.fun)
    if not best.success:
        raise ValueError("the tail likelihood did not converge")
    shape, scale = float(best.x[0]), float(best.x[1])*unit
    ratio = len(loss)*(1-level)/len(excess)
    var = threshold+scale*(-math.log(ratio) if abs(shape) < 1e-9 else (ratio**-shape-1)/shape)
    shortfall = (var+scale-shape*threshold)/(1-shape)
    empirical = float(np.quantile(loss, level))
    beyond = loss[loss >= empirical]
    boundary = min(shape-SHAPE_BOUNDS[0], SHAPE_BOUNDS[1]-shape) < 1e-6
    return {"method": "PEAKS_OVER_THRESHOLD_GENERALIZED_PARETO", "loss_convention": CONVENTION, "confidence": level,
            "observations": len(loss), "exceedances": len(excess), "threshold": threshold, "shape": shape, "scale": scale,
            "shape_standard_error": None if boundary else (1+shape)/math.sqrt(len(excess)),
            "shape_at_bound": boundary, "var": var, "expected_shortfall": shortfall, "historical_var": empirical,
            "historical_expected_shortfall": float(beyond.mean()), "largest_loss": float(loss.max()),
            "finite_loss_bound": threshold-scale/shape if shape < -1e-9 else None,
            "extrapolated_beyond_sample": bool(level > 1-1/len(loss)),
            "assumption_limits": "IID_EXCEEDANCES_VOLATILITY_CLUSTERING_NOT_MODELLED", "classification": "MODEL_ESTIMATE"}


def reverse_stress(weights, covariance, target_loss, *, gamma=None) -> dict:
    """The most plausible joint move that produces a stated portfolio loss.

    Minimizes the Mahalanobis distance of the asset move ``s`` subject to
    ``w's + s'Gs/2 = -target_loss``. With ``gamma`` the constraint is quadratic;
    the stationary equation is solved on the interval where the Lagrangian stays
    convex, which makes the returned move the global minimum.
    """
    cov = _covariance(covariance)
    n = cov.shape[0]
    w = _exposures(weights, n)
    loss = checks.number(target_loss, "target_loss", positive=True, high=1e15)
    root = np.linalg.cholesky(cov)
    curvature = np.zeros((n, n))
    if gamma is not None:
        curvature = checks.array(gamma, "gamma", dimensions=2, maximum=n*n)
        if curvature.shape != (n, n) or not np.allclose(curvature, curvature.T, rtol=0, atol=1e-12):
            raise ValueError("gamma must be a symmetric matrix matching the assets")
    unit = max(float(np.abs(w).max()), float(np.abs(curvature).max()))
    values, vectors = np.linalg.eigh(root.T @ (curvature/unit) @ root)
    slope, goal = vectors.T @ root.T @ (w/unit), -loss/unit

    def move(multiplier: float) -> np.ndarray:
        return -multiplier*slope/(1+multiplier*values)

    def result(y: np.ndarray) -> float:
        return float(slope @ y+.5*values @ y**2)

    low, high = 0., math.inf if values[0] >= 0 else -1/float(values[0])
    if math.isinf(high):
        high = 1.
        while result(move(high)) > goal:
            low, high = high, high*2
            if high > 1e12:
                raise ValueError("target_loss exceeds the largest loss this position can produce")
        y = move(brentq(lambda m: result(move(m))-goal, low, high, xtol=1e-14, rtol=1e-14, maxiter=500))
    else:
        edge = high*(1-1e-10)
        if result(move(edge)) <= goal:
            y = move(brentq(lambda m: result(move(m))-goal, low, edge, xtol=1e-14, rtol=1e-14, maxiter=500))
        else:
            # Hard case: the slope is orthogonal to the most concave direction; travel along that direction.
            flat = values <= values[0]+1e-9*max(1., abs(float(values[0])))
            y = np.where(flat, 0., move(edge))
            y[int(np.argmax(flat))] = math.sqrt(max(2*(goal-result(y))/float(values[0]), 0.))
    shock = root @ vectors @ y
    linear, quadratic = w*shock, .5*shock*(curvature @ shock)
    distance = float(np.linalg.norm(y))
    achieved = -float(linear.sum()+quadratic.sum())
    if abs(achieved-loss) > 1e-6*loss:
        raise ValueError("the reverse stress did not reach the requested loss")
    volatility = math.sqrt(w @ cov @ w)
    return {"method": "MINIMUM_MAHALANOBIS_REVERSE_STRESS", "assets": n, "target_loss": loss, "achieved_loss": achieved,
            "asset_moves": shock.tolist(), "moves_in_standard_deviations": (shock/np.sqrt(np.diag(cov))).tolist(),
            "loss_contributions": (-(linear+quadratic)).tolist(), "mahalanobis_distance": distance,
            "linear_loss_volatility": volatility,
            "linear_loss_probability": float(norm.sf(loss/volatility)) if gamma is None else None,
            "assumption_limits": "ZERO_MEAN_ELLIPTICAL_MOVES_CALLER_COVARIANCE_CORRELATIONS_MAY_BREAK_IN_STRESS",
            "classification": "MODEL_ESTIMATE"}


def counterparty_exposure(netting_sets, horizon, *, steps=12, recovery=.4, discount_rate=0., confidence=.95) -> dict:
    """Netted current exposure, potential future exposure and unilateral CVA per counterparty.

    Each netting set's value is normal around its current net mark with the
    stated annual volatility. Collateral is static after its haircut. Defaults
    are independent of exposure and follow a constant hazard rate.
    """
    sets = _rows(netting_sets, "netting_sets", 64, {"counterparty", "trade_values", "annual_volatility", "hazard_rate"},
                 frozenset({"collateral", "haircut"}))
    years = checks.number(horizon, "horizon", positive=True, high=30.)
    count = checks.integer(steps, "steps", 1, 120)
    recovered = checks.number(recovery, "recovery", low=0., high=1.)
    rate = checks.number(discount_rate, "discount_rate", low=-.2, high=1.)
    level = checks.confidence(confidence)
    times = np.linspace(0., years, count+1)[1:]
    earlier = np.r_[0., times[:-1]]
    z, rows, names = float(norm.ppf(level)), [], set()
    for item in sets:
        name = _label(item["counterparty"], "counterparty")
        if name in names:
            raise ValueError("list each counterparty netting set once")
        names.add(name)
        values = checks.array(item["trade_values"], "trade_values", dimensions=1, maximum=1000)
        volatility = checks.number(item["annual_volatility"], "annual_volatility", low=0., high=1e15)
        hazard = checks.number(item["hazard_rate"], "hazard_rate", low=0., high=10.)
        haircut = checks.number(item.get("haircut", 0.), "haircut", low=0., high=1.)
        held = checks.number(item.get("collateral", 0.), "collateral", low=0., high=1e15)*(1-haircut)
        net = math.fsum(values)
        mean, deviation = net-held, volatility*np.sqrt(times)
        with np.errstate(divide="ignore", invalid="ignore"):
            d = np.where(deviation > 0, mean/deviation, 0.)
        expected = np.where(deviation > 0, mean*norm.cdf(d)+deviation*norm.pdf(d), max(mean, 0.))
        potential = np.maximum(mean+z*deviation, 0.)
        default = np.exp(-hazard*earlier)-np.exp(-hazard*times)
        charge = (1-recovered)*float(np.sum(expected*default*np.exp(-rate*times)))
        gross = float(values[values > 0].sum())
        rows.append({"counterparty": name, "net_value": net, "gross_positive_value": gross,
                     "netting_benefit": gross-max(net, 0.), "collateral_after_haircut": held,
                     "current_exposure": max(mean, 0.), "expected_positive_exposure": float(expected.mean()),
                     "peak_potential_exposure": float(potential.max()), "default_probability": float(-math.expm1(-hazard*years)),
                     "cva": charge, "expected_exposure_profile": expected.tolist()})
    current = [row["current_exposure"] for row in rows]
    total = math.fsum(current)
    return {"method": "NORMAL_NETTING_SET_EXPOSURE_AND_UNILATERAL_CVA", "counterparties": rows, "times": times.tolist(),
            "current_exposure": total, "cva": math.fsum(row["cva"] for row in rows), "confidence": level,
            "sum_of_peak_exposures": math.fsum(row["peak_potential_exposure"] for row in rows),
            "largest_counterparty_share": max(current)/total if total else None,
            "exposure_concentration": math.fsum((v/total)**2 for v in current) if total else None,
            "assumption_limits": "ZERO_DRIFT_NORMAL_VALUES_STATIC_COLLATERAL_NO_WRONG_WAY_RISK_NO_OWN_DEFAULT",
            "classification": "MODEL_ESTIMATE"}


# Price moves as fractions of the scan range, volatility direction, and the share of the loss charged.
_SCENARIOS = tuple((third/3, shift, 1.) for third in (0, 1, -1, 2, -2, 3, -3) for shift in (1, -1)) + ((3., 0, .33), (-3., 0, .33))


def scenario_margin(positions, *, price_scan=.15, volatility_scan=.1, short_option_minimum=.01, rate=0.) -> dict:
    """Portfolio margin as the worst repriced loss over sixteen price and volatility scenarios.

    Positions net only within one underlying; losses add across underlyings.
    The two extreme scenarios move three scan ranges and charge a third of the loss.
    """
    legs = _rows(positions, "positions", 256, {"underlying", "kind", "quantity", "spot"},
                 frozenset({"strike", "volatility", "ttm", "multiplier"}))
    scan = checks.number(price_scan, "price_scan", positive=True, high=.33)
    shift = checks.number(volatility_scan, "volatility_scan", low=0., high=2.)
    minimum = checks.number(short_option_minimum, "short_option_minimum", low=0., high=1.)
    interest = checks.number(rate, "rate", low=-.2, high=1.)
    books: dict[str, dict] = {}
    for leg in legs:
        name = _label(leg["underlying"], "underlying")
        if leg["kind"] not in ("UNDERLYING", "CALL", "PUT"):
            raise ValueError("kind must be UNDERLYING, CALL or PUT")
        option = leg["kind"] != "UNDERLYING"
        if option != ({"strike", "volatility", "ttm"} <= set(leg)) or (not option and {"strike", "volatility", "ttm"} & set(leg)):
            raise ValueError("options need strike, volatility and ttm; the underlying takes none of them")
        spot = checks.number(leg["spot"], "spot", positive=True, high=1e9)
        quantity = checks.number(leg["quantity"], "quantity", low=-1e12, high=1e12)
        size = quantity*checks.number(leg.get("multiplier", 100 if option else 1), "multiplier", positive=True, high=1e6)
        book = books.setdefault(name, {"spot": spot, "profit": np.zeros(len(_SCENARIOS)), "short": 0., "gross": 0., "legs": 0})
        if book["spot"] != spot:
            raise ValueError("positions on one underlying must share its spot")
        if option:
            strike = checks.number(leg["strike"], "strike", positive=True, high=1e9)
            vol = checks.number(leg["volatility"], "volatility", positive=True, high=5.)
            ttm = checks.number(leg["ttm"], "ttm", positive=True, high=10.)

            def price(at: float, sigma: float, strike=strike, ttm=ttm, call=leg["kind"] == "CALL") -> float:
                return float(black_scholes(at, strike, interest, 0., max(sigma, .01), ttm, call)["price"])

            base = price(spot, vol)
            change = np.array([price(spot*(1+scan*move), vol+shift*sign)-base for move, sign, _ in _SCENARIOS])
            book["short"] += max(-size, 0.)*spot*minimum
        else:
            base = spot
            change = np.array([spot*scan*move for move, _, _ in _SCENARIOS])
        book["profit"] += size*change*np.array([share for _, _, share in _SCENARIOS])
        book["gross"] += abs(size*base)
        book["legs"] += 1
    rows = []
    for name, book in sorted(books.items()):
        worst = int(np.argmin(book["profit"]))
        risk = max(-float(book["profit"][worst]), 0.)
        rows.append({"underlying": name, "legs": book["legs"], "scan_loss": risk, "short_option_minimum": book["short"],
                     "margin": max(risk, book["short"]), "gross_value": book["gross"],
                     "worst_price_move": scan*_SCENARIOS[worst][0], "worst_volatility_move": shift*_SCENARIOS[worst][1],
                     "scenario_profit": book["profit"].tolist()})
    total, gross = math.fsum(row["margin"] for row in rows), math.fsum(row["gross_value"] for row in rows)
    return {"method": "SIXTEEN_SCENARIO_PORTFOLIO_MARGIN", "underlyings": rows, "margin": total, "gross_value": gross,
            "margin_to_gross": total/gross if gross else None, "scenarios": len(_SCENARIOS),
            "largest_underlying_margin": max(row["margin"] for row in rows),
            "assumption_limits": "BLACK_SCHOLES_REPRICING_NO_CROSS_UNDERLYING_OFFSET_NOT_AN_EXCHANGE_OR_BROKER_MARGIN",
            "classification": "MODEL_ESTIMATE"}


def margin_call(assets, loan, *, cash=0., shocks=None) -> dict:
    """Cheapest and fastest asset sales that cure a secured-financing deficit after a shock.

    Lending value is market value after its haircut. Selling one unit of value
    repays ``1-cost`` of the loan and removes ``1-haircut`` of lending value, so
    it cures ``haircut-cost``. Sales are chosen by cost per unit cured, which is
    optimal for this fractional problem.
    """
    items = _rows(assets, "assets", 256, {"name", "value", "haircut", "daily_sale_value"}, frozenset({"sale_cost"}))
    borrowed = checks.number(loan, "loan", low=0., high=1e15)
    free = checks.number(cash, "cash", low=0., high=1e15)
    moves = shocks if shocks is not None else {}
    names = [_label(item["name"], "asset name") for item in items]
    if len(set(names)) != len(names) or not isinstance(moves, dict) or not set(moves) <= set(names):
        raise ValueError("asset names must be distinct and shocks may name only listed assets")
    rows: list[dict[str, Any]] = []
    for item, name in zip(items, names, strict=True):
        value = checks.number(item["value"], "value", low=0., high=1e15)
        haircut = checks.number(item["haircut"], "haircut", low=0., high=1.)
        cost = checks.number(item.get("sale_cost", 0.), "sale_cost", low=0., high=1.)
        daily = checks.number(item["daily_sale_value"], "daily_sale_value", positive=True, high=1e15)
        shock = checks.number(moves.get(name, 0.), "shock", low=-1., high=10.)
        rows.append({"name": name, "before": value, "value": value*(1+shock), "haircut": haircut, "cost": cost,
                     "daily": daily, "cure": haircut-cost, "sale": 0.})
    before = math.fsum(r["before"]*(1-r["haircut"]) for r in rows)
    lending = math.fsum(r["value"]*(1-r["haircut"]) for r in rows)
    deficit = max(borrowed-free-lending, 0.)
    useful = [r for r in rows if r["cure"] > 0 and r["value"] > 0]
    remaining = Fraction(deficit)
    for row in sorted(useful, key=lambda r: (r["cost"]/r["cure"], -r["cure"], r["name"])):
        sale = min(Fraction(row["value"]), remaining/Fraction(row["cure"]))
        row["sale"] = float(sale)
        remaining = max(remaining-sale*Fraction(row["cure"]), Fraction())
        if not remaining:
            break
    uncured = float(remaining)

    def cured_within(days: int) -> float:
        return math.fsum(r["cure"]*min(r["value"], r["daily"]*days) for r in useful)

    fastest = None
    if not uncured:
        low, high = 0, 1
        while cured_within(high) < deficit*(1-1e-12):
            low, high = high, high*2
        while high-low > 1:
            middle = (low+high)//2
            low, high = (low, middle) if cured_within(middle) >= deficit*(1-1e-12) else (middle, high)
        fastest = high if deficit else 0
    assets_now = math.fsum(r["value"] for r in rows)
    equity = assets_now+free-borrowed
    return {"method": "FRACTIONAL_MARGIN_CURE_BY_COST_PER_UNIT", "deficit": deficit, "cured": not uncured,
            "uncured_deficit": uncured, "lending_value": lending, "equity": equity,
            "leverage": (assets_now+free)/equity if equity > 0 else None,
            "excess_before_shock": before+free-borrowed,
            "uniform_decline_to_margin_call": max(1-(borrowed-free)/before, 0.) if borrowed > free and before > 0 else None,
            "sales": [{"name": r["name"], "sale_value": r["sale"], "sale_cost": r["sale"]*r["cost"],
                       "days": math.ceil(r["sale"]/r["daily"]-1e-12)} for r in rows if r["sale"] > 0],
            "liquidation_cost": math.fsum(r["sale"]*r["cost"] for r in rows),
            "cheapest_cure_days": max((math.ceil(r["sale"]/r["daily"]-1e-12) for r in rows if r["sale"] > 0), default=0) if not uncured else None,
            "fastest_cure_days": fastest,
            "assumption_limits": "CALLER_HAIRCUTS_AND_SALE_CAPACITY_NO_FURTHER_PRICE_IMPACT_OR_HAIRCUT_CHANGE",
            "classification": "MODEL_ESTIMATE"}
