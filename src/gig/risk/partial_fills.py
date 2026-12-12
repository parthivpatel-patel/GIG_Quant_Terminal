"""Fixed-mark PCA volatility across every independent partial fill.

For a PSD covariance, variance is convex in each executed fraction. The
maximum over a box occurs at a vertex. For wide baskets bound each factor's
absolute loading separately and add a diagonal specific variance bound.
"""
from __future__ import annotations

import numpy as np

from gig.checks import integer, number
from gig.risk.factor_model import RiskModel, fit_statistical_risk_model

try:
    from gig._speed import fill_vertices as _cpp_vertices
except ImportError:
    _cpp_vertices = None

EXACT_LEGS = 12


def _vertices(initial, target, moving):
    if _cpp_vertices is not None:
        return _cpp_vertices(initial, target)
    tested = 1 << len(moving)
    flags = ((np.arange(tested)[:, None] >> np.arange(len(moving))) & 1).astype(bool)
    rows = np.broadcast_to(initial, (tested, len(initial))).copy()
    rows[:, moving] = np.where(flags, target[moving], initial[moving])
    return rows


def fill_policy(value):
    if not isinstance(value, dict) or "max_annual_vol" not in value or set(value) - {
            "max_annual_vol", "n_factors", "min_obs", "shrinkage"}:
        raise ValueError("explicit partial-fill volatility policy required")
    return {
        "max_annual_vol": number(value["max_annual_vol"], "max_annual_vol", positive=True, high=5),
        "min_obs": integer(value.get("min_obs", 40), "min_obs", 20, 252),
        "n_factors": integer(value.get("n_factors", 3), "n_factors", 1, 8),
        "shrinkage": number(value.get("shrinkage", 0.15), "shrinkage", low=0, high=1),
    }


def inherit_fill_policy(factor, explicit=None):
    """A saved PCA budget follows the book through lot rounding and partial fills."""
    inherited = fill_policy({"max_annual_vol": float(factor["max_ex_ante_vol"]),
        **{k: factor[k] for k in ("n_factors", "min_obs", "shrinkage") if k in factor}})
    if explicit is not None:
        nested = fill_policy(explicit)
        if any(nested[k] != inherited[k] for k in ("n_factors", "min_obs", "shrinkage")):
            raise ValueError("conflicting partial-fill model settings")
        inherited["max_annual_vol"] = min(inherited["max_annual_vol"], nested["max_annual_vol"])
    return inherited


def envelope(model: RiskModel, before, after, annualization: int) -> dict:
    clock = integer(annualization, "annualization", 1, 525600)
    names = list(model.exposures.index)
    if (not 2 <= len(names) <= 32 or len(set(names)) != len(names)
            or set(names) != set(before) or set(names) != set(after)):
        raise ValueError("complete position and model coverage required")
    initial = np.array([float(before[s]) for s in names])
    target = np.array([float(after[s]) for s in names])
    factors = model.exposures.to_numpy(dtype=float)
    specific = model.specific_var.reindex(names).to_numpy(dtype=float)
    if any(not np.isfinite(a).all() for a in (initial, target, factors, specific)) or (specific < 0).any():
        raise ValueError("invalid factor risk inputs")
    def variance(rows):
        return (np.square(rows @ factors).sum(axis=-1) + np.square(rows) @ specific) * clock
    moving = np.flatnonzero(target != initial)
    endpoint = np.sqrt(variance(np.stack([initial, target])))
    tested, witness = 0, None
    if len(moving) <= EXACT_LEGS:
        method = "EXACT_BOX_VERTICES"
        tested = 1 << len(moving)
        rows = _vertices(initial, target, moving)
        risks = variance(rows)
        peak = int(risks.argmax())
        bound = float(np.sqrt(risks[peak]))
        witness = [names[idx] for bit, idx in enumerate(moving) if peak & (1 << bit)]
    else:
        method = "FACTOR_INTERVAL_UPPER_BOUND"
        left, right = initial[:, None] * factors, target[:, None] * factors
        peak_loading = np.maximum(abs(np.minimum(left, right).sum(axis=0)), abs(np.maximum(left, right).sum(axis=0)))
        bound = float(np.sqrt((peak_loading @ peak_loading + np.maximum(initial**2, target**2) @ specific) * clock))
    if not np.isfinite(bound) or not np.isfinite(endpoint).all():
        raise ValueError("partial-fill volatility is nonfinite")
    return {"method": method, "periods_per_year": clock, "observations": model.n_obs,
            "components": model.n_factors, "changing_positions": len(moving), "vertices_tested": tested,
            "initial_vol": float(endpoint[0]), "target_vol": float(endpoint[1]),
            "vol_upper_bound": max(bound, float(endpoint.max())), "worst_filled_instruments": witness}


def partial_fill_risk(panel, before, after, annualization, policy):
    options = fill_policy(policy)
    maximum = options.pop("max_annual_vol")
    if "return_1" not in panel:
        return None
    complete = panel.pivot(index="timestamp", columns="instrument_id", values="return_1").reindex(
        columns=sorted(before)).replace([np.inf, -np.inf], np.nan).dropna()
    fitted = fit_statistical_risk_model(complete, **options)
    if fitted is None:
        return None
    result = envelope(fitted, before, after, annualization)
    return {**result, "max_annual_vol": maximum, "within_limit": result["vol_upper_bound"] <= maximum,
            "version": "fixed-mark-pca-fill-box-v1", "fit": options, "trading_approved": False,
            "scope": "Saved complete returns and rounded lots at fixed marks and starting NAV. No gap, cost or liquidity shock."}
