"""Factor discovery, nested tuning, feature contribution, retraining policy and drift.

Every selection is made on earlier periods and judged on later ones. Rows carry
a period number, so names observed on one date never straddle a split, and
training rows whose outcome is still open at the test date are dropped.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from typing import Any

import numpy as np
from scipy.stats import ks_2samp, rankdata

from gig import checks

MODELS = ("RIDGE", "ELASTIC_NET", "RANDOM_FOREST", "GRADIENT_BOOSTING")
DEFAULTS: dict[str, dict[str, Any]] = {
    "RIDGE": {"alpha": 1.}, "ELASTIC_NET": {"alpha": .1, "l1_ratio": .5},
    "RANDOM_FOREST": {"max_depth": 4, "min_samples_leaf": 10, "max_features": .6},
    "GRADIENT_BOOSTING": {"learning_rate": .1, "max_leaf_nodes": 8, "min_samples_leaf": 20, "l2_regularization": 1., "max_iter": 60}}


def _long_run_error(values: np.ndarray, lags: int) -> float:
    """Newey-West standard error of a mean."""
    n = len(values)
    centred = values-values.mean()
    total = float(centred @ centred)
    for lag in range(1, min(lags, n-1)+1):
        total += 2*(1-lag/(lags+1))*float(centred[lag:] @ centred[:-lag])
    return math.sqrt(max(total, 0.))/n


def _block_means(values: np.ndarray, block: int, count: int, rng: np.random.Generator) -> np.ndarray:
    """Means of circular block resamples, one row per resample and one column per series."""
    n = len(values)
    blocks = math.ceil(n/block)
    starts = rng.integers(0, n, (count, blocks))
    index = ((starts[:, :, None]+np.arange(block)) % n).reshape(count, -1)[:, :n]
    return np.stack([values[row].mean(axis=0) for row in index])


def _stepdown(statistics: np.ndarray, null: np.ndarray) -> np.ndarray:
    """Romano-Wolf adjusted p-values for one-sided statistics against a joint resampled null."""
    order, adjusted, floor = np.argsort(-statistics), np.empty(len(statistics)), 0.
    for position, k in enumerate(order):
        peak = null[:, order[position:]].max(axis=1)
        floor = max(floor, (1+int((peak >= statistics[k]).sum()))/(1+len(null)))
        adjusted[k] = floor
    return adjusted


# Factor discovery


def _rolling(values: np.ndarray, width: int, function: Callable[[np.ndarray], np.ndarray]) -> np.ndarray:
    output = np.full(values.shape, np.nan)
    windows = np.lib.stride_tricks.sliding_window_view(values, width, axis=0)
    output[width-1:] = function(windows)
    return output


def _correlation(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    x, y = a-a.mean(axis=-1, keepdims=True), b-b.mean(axis=-1, keepdims=True)
    scale = np.sqrt((x*x).sum(axis=-1)*(y*y).sum(axis=-1))
    return np.divide((x*y).sum(axis=-1), scale, out=np.zeros(scale.shape), where=scale > 0)


def _candidates(returns: np.ndarray, volumes: np.ndarray | None, windows: list[int]) -> dict[str, np.ndarray]:
    logs = np.log1p(returns)
    price = np.cumsum(logs, axis=0)
    market = np.repeat(returns.mean(axis=1, keepdims=True), returns.shape[1], axis=1)
    found = {"last return": returns}
    for w in windows:
        momentum = _rolling(logs, w, lambda x: x.sum(axis=-1))
        deviation = _rolling(returns, w, lambda x: x.std(axis=-1, ddof=1))
        found[f"momentum {w}"] = momentum
        found[f"volatility {w}"] = deviation
        found[f"momentum per volatility {w}"] = np.divide(momentum, deviation, out=np.zeros_like(momentum), where=deviation > 0)
        found[f"largest return {w}"] = _rolling(returns, w, lambda x: x.max(axis=-1))
        found[f"distance from high {w}"] = price-_rolling(price, w, lambda x: x.max(axis=-1))
        centred = _rolling(returns, w, lambda x: ((x-x.mean(axis=-1, keepdims=True))**3).mean(axis=-1))
        found[f"skewness {w}"] = np.divide(centred, deviation**3, out=np.zeros_like(centred), where=deviation > 0)
        if w >= 10:
            joint = _rolling(returns*market, w, lambda x: x.mean(axis=-1))-_rolling(returns, w, lambda x: x.mean(axis=-1)) * \
                _rolling(market, w, lambda x: x.mean(axis=-1))
            spread = _rolling(market, w, lambda x: x.var(axis=-1))
            beta = np.divide(joint, spread, out=np.zeros_like(joint), where=spread > 0)
            found[f"beta {w}"] = beta
            found[f"residual momentum {w}"] = momentum-beta*_rolling(np.log1p(market), w, lambda x: x.sum(axis=-1))
        if w >= 20:
            recent = _rolling(logs, w//4, lambda x: x.sum(axis=-1))
            found[f"momentum {w} skipping {w//4}"] = momentum-recent
        if volumes is not None:
            level = np.log1p(volumes)
            found[f"volume surprise {w}"] = level-_rolling(level, w, lambda x: x.mean(axis=-1))
            pair = np.full(returns.shape, np.nan)
            pair[w-1:] = _correlation(np.lib.stride_tricks.sliding_window_view(returns, w, axis=0),
                                      np.lib.stride_tricks.sliding_window_view(level, w, axis=0))
            found[f"return-volume correlation {w}"] = pair
    return found


def _ranks(values: np.ndarray) -> np.ndarray:
    return (rankdata(values, axis=1)-.5)/values.shape[1]-.5


def _compose(ranks: dict[str, np.ndarray], recipe: dict[str, Any]) -> np.ndarray:
    parts = [ranks[name] for name in recipe["parts"]]
    if recipe["how"] == "SINGLE":
        return parts[0]
    if recipe["how"] == "PRODUCT":
        return _ranks(parts[0]*parts[1])
    return _ranks(np.sum([sign*part for sign, part in zip(recipe["signs"], parts, strict=True)], axis=0))


def recipe_signals(recipes: list[dict[str, Any]], returns: np.ndarray, volumes: np.ndarray | None, windows: list[int]) -> np.ndarray:
    """Cross-sectional ranks of saved factors, high meaning good. Dates before the longest window are absent.

    Row ``i`` belongs to date ``max(windows)+i`` and uses nothing after it.
    """
    start = max(windows)
    found = _candidates(returns, volumes, sorted(windows))
    ranks = {name: _ranks(found[name][start:]) for recipe in recipes for name in recipe["parts"]}
    return np.stack([recipe["direction"]*_compose(ranks, recipe) for recipe in recipes])


def holdout_split(periods: int, windows: list[int], horizon: int, share: float) -> int:
    """First date of the later period, which the search never sees."""
    return max(windows)+int((periods-horizon-max(windows))*(1-share))


def discover_factors(returns, *, volumes=None, windows=None, horizon=1, holdout=.4, max_selected=5, correlation_limit=.7,
                     replications=1000, seed=0, exclude=None) -> dict:
    """Search a fixed grammar of price and volume factors, then test the winners on later dates.

    The search period ranks every candidate and the pairwise combinations of its
    six best. Selected factors keep the sign found there. Their later rank
    correlations are tested together, allowing for having picked several.
    ``exclude`` names factors that may not be selected again.
    """
    barred = [] if exclude is None else exclude
    if not isinstance(barred, list) or len(barred) > 256 or any(not isinstance(name, str) or len(name) > 200 for name in barred):
        raise ValueError("exclude must be a short list of factor names")
    r = checks.array(returns, "returns", dimensions=2, maximum=400_000)
    periods, names = r.shape
    if not 120 <= periods <= 3000 or not 5 <= names <= 300 or r.min() <= -1:
        raise ValueError("returns need 120 to 3000 periods and 5 to 300 names, each above -100 percent")
    v = None
    if volumes is not None:
        v = checks.array(volumes, "volumes", dimensions=2, maximum=400_000)
        if v.shape != r.shape or v.min() < 0:
            raise ValueError("volumes must be nonnegative and match returns")
    spans = [5, 10, 20, 60] if windows is None else windows
    if not isinstance(spans, list) or not 1 <= len(spans) <= 6:
        raise ValueError("windows must list 1 to 6 lengths")
    spans = sorted({checks.integer(w, "windows", 3, 250) for w in spans})
    ahead = checks.integer(horizon, "horizon", 1, 21)
    share = checks.number(holdout, "holdout", low=.2, high=.6)
    most = checks.integer(max_selected, "max_selected", 1, 10)
    limit = checks.number(correlation_limit, "correlation_limit", positive=True, high=1.)
    draws, start = checks.integer(replications, "replications", 200, 5000), spans[-1]
    rng = np.random.default_rng(checks.integer(seed, "seed", 0, 2**32-1))
    # A signal known at t is paired with the return from t+1 to t+horizon.
    stop = periods-ahead
    split = holdout_split(periods, spans, ahead, share)
    if split-ahead-start < 40 or stop-split < 40:
        raise ValueError("the search and holdout periods each need at least 40 dates; add history or shorten the windows")
    growth = np.vstack([np.zeros(names), np.cumsum(np.log1p(r), axis=0)])
    future = np.expm1(growth[1+ahead:]-growth[1:-ahead])
    outcome = _ranks(future[start:stop])
    signals = {name: _ranks(x[start:stop]) for name, x in _candidates(r, v, spans).items()}
    cut, search = split-start, slice(0, split-ahead-start)
    lags = max(ahead-1, round(4*((split-start)/100)**(2/9)))
    history = {name: _correlation(x, outcome) for name, x in signals.items()}
    recipes: dict[str, dict[str, Any]] = {name: {"parts": [name], "how": "SINGLE", "signs": [1]} for name in signals}

    def strength(name: str) -> float:
        ic = history[name][search]
        error = _long_run_error(ic, lags)
        return float(ic.mean()/error) if error > 0 else 0.

    best = sorted(signals, key=lambda name: (-abs(strength(name)), name))[:6]
    for i, a in enumerate(best):
        for b in best[i+1:]:
            signs = [int(np.sign(strength(name))) for name in (a, b)]
            for label, how in ((f"{a} times {b}", "PRODUCT"), (f"{a} with {b}", "SUM")):
                recipes[label] = {"parts": [a, b], "how": how, "signs": signs}
                signals[label] = _compose(signals, recipes[label])
                history[label] = _correlation(signals[label], outcome)
    scores = {name: strength(name) for name in signals}
    labels = sorted(signals, key=lambda name: (-abs(scores[name]), name))
    block = max(ahead, math.ceil((split-start)**(1/3)))
    trial = np.column_stack([history[name][search] for name in labels])
    error = np.array([_long_run_error(trial[:, k], lags) for k in range(len(labels))])
    scale = np.where(error > 0, error, np.inf)
    null = np.abs(_block_means(trial-trial.mean(axis=0), block, draws, rng))/scale
    searched = _stepdown(np.abs(trial.mean(axis=0))/scale, null)
    chosen: list[str] = []
    for name in labels:
        overlap = [abs(float(_correlation(signals[name][search], signals[other][search]).mean())) for other in chosen]
        if len(chosen) < most and name not in barred and scores[name] and max(overlap, default=0.) <= limit:
            chosen.append(name)
    if not chosen:
        raise ValueError("no candidate varies across names and dates")
    direction = np.array([np.sign(scores[name]) for name in chosen])
    later = np.column_stack([history[name][cut:] for name in chosen])*direction
    later_error = np.array([_long_run_error(later[:, k], lags) for k in range(len(chosen))])
    later_scale = np.where(later_error > 0, later_error, np.inf)
    null = _block_means(later-later.mean(axis=0), max(ahead, math.ceil(len(later)**(1/3))), draws, rng)/later_scale
    adjusted = _stepdown(later.mean(axis=0)/later_scale, null)
    rows = []
    for k, name in enumerate(chosen):
        before = float(direction[k]*history[name][search].mean())
        rows.append({"factor": name, "direction": "HIGH_IS_GOOD" if direction[k] > 0 else "LOW_IS_GOOD", "search_ic": before,
                     "search_t": abs(scores[name]), "search_adjusted_p": float(searched[labels.index(name)]),
                     "holdout_ic": float(later[:, k].mean()), "holdout_t": float(later[:, k].mean()/later_scale[k]),
                     "holdout_adjusted_p": float(adjusted[k]), "retained_share": float(later[:, k].mean()/before) if before else None,
                     "state": "HELD_UP" if adjusted[k] <= .05 else "NOT_CONFIRMED",
                     "recipe": {**recipes[name], "direction": int(direction[k])}})
    blend = _ranks(np.sum([s*signals[name][cut:] for s, name in zip(direction, chosen, strict=True)], axis=0))
    order = np.argsort(np.argsort(blend, axis=1, kind="stable"), axis=1, kind="stable")
    size = max(1, names//5)
    weights = ((order >= names-size).astype(float)-(order < size))/size
    book = weights[::ahead]
    turnover = float(np.abs(np.diff(book, axis=0)).sum(axis=1).mean()) if len(book) > 1 else 0.
    spread = (book*future[split:stop][::ahead]).sum(axis=1)
    return {"method": "GRAMMAR_FACTOR_SEARCH_WITH_LATER_HOLDOUT", "candidates": len(labels), "names": names,
            "search_periods": split-ahead-start, "holdout_periods": stop-split, "holdout_start": split, "purged_periods": ahead, "horizon": ahead,
            "factors": rows, "held_up": sum(row["state"] == "HELD_UP" for row in rows), "best_factor": rows[0]["factor"],
            "best_holdout_ic": rows[0]["holdout_ic"],
            "blend": {"holdout_ic": float(_correlation(blend, outcome[cut:]).mean()), "long_short_mean": float(spread.mean()),
                      "rebalances": len(spread), "turnover": turnover,
                      "break_even_cost_bps": 1e4*float(spread.mean())/turnover if turnover > 0 else None},
            "leaders": [{"factor": name, "t": scores[name], "adjusted_p": float(p)} for name, p in
                        zip(labels[:15], searched[:15], strict=False)],
            "assumption_limits": "SURVIVING_NAMES_AS_SUPPLIED_CLOSE_TO_CLOSE_FILLS_NO_BORROW_OR_IMPACT_HOLDOUT_IS_SPENT_ONCE_READ",
            "classification": "MODEL_ESTIMATE"}


# Supervised rows


def _rows(features, target, periods, names, horizon) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str], int]:
    x = checks.array(features, "features", dimensions=2, maximum=200_000)
    n, width = x.shape
    if not 60 <= n <= 20_000 or not 1 <= width <= 64:
        raise ValueError("features need 60 to 20000 rows and 1 to 64 columns")
    y = np.zeros(n)
    if target is not None:
        y = checks.array(target, "target", dimensions=1, maximum=20_000)
        if len(y) != n or not np.ptp(y):
            raise ValueError("target must vary and match the feature rows")
    when = np.arange(n)
    if periods is not None:
        if not isinstance(periods, list) or len(periods) != n:
            raise ValueError("periods must give one whole number per row")
        when = np.array([checks.integer(p, "periods", 0, 10**7) for p in periods])
        if (np.diff(when) < 0).any():
            raise ValueError("rows must be in period order")
    labels = [f"feature {i+1}" for i in range(width)] if names is None else names
    if (not isinstance(labels, list) or len(labels) != width or len(set(labels)) != width
            or any(not isinstance(s, str) or not 1 <= len(s) <= 64 for s in labels)):
        raise ValueError("names must be distinct short strings, one per feature")
    return x, y, when, labels, checks.integer(horizon, "horizon", 1, 250)


def _splits(when: np.ndarray, folds: int, horizon: int, first: float = .5) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Expanding training rows and the next block of dates, without outcomes still open at the test start."""
    dates = np.unique(when)
    edges = np.linspace(int(len(dates)*first), len(dates), folds+1).astype(int)
    for low, high in zip(edges, edges[1:], strict=False):
        train = np.flatnonzero(when <= dates[low]-horizon)
        test = np.flatnonzero((when >= dates[low]) & (when <= dates[high-1]))
        if high <= low or len(train) < 20 or not len(test):
            raise ValueError("too few dates for this many folds and this horizon")
        yield train, test


def _ridge(x: np.ndarray, y: np.ndarray, alpha: float) -> Callable[[np.ndarray], np.ndarray]:
    centre, spread = x.mean(axis=0), x.std(axis=0)
    spread = np.where(spread > 1e-12*np.maximum(np.abs(centre), 1e-300), spread, np.inf)
    z = (x-centre)/spread
    beta = np.linalg.solve(z.T @ z+alpha*np.eye(x.shape[1]), z.T @ (y-y.mean()))
    return lambda new: y.mean()+(new-centre)/spread @ beta


def _fit(model: str, parameters: dict[str, Any], x: np.ndarray, y: np.ndarray, seed: int) -> Callable[[np.ndarray], np.ndarray]:
    if model == "RIDGE":
        return _ridge(x, y, parameters["alpha"])
    if model == "ELASTIC_NET":
        from sklearn.linear_model import ElasticNet
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler

        # The penalty is stated relative to the target's own scale.
        scale = float(y.std()) or 1.
        fitted = make_pipeline(StandardScaler(), ElasticNet(**parameters, max_iter=5000)).fit(x, y/scale)
        return lambda new: scale*fitted.predict(new)
    if model == "RANDOM_FOREST":
        from sklearn.ensemble import RandomForestRegressor

        return RandomForestRegressor(n_estimators=60, random_state=seed, n_jobs=1, **parameters).fit(x, y).predict
    from sklearn.ensemble import HistGradientBoostingRegressor
    from threadpoolctl import threadpool_limits

    with threadpool_limits(1):
        return HistGradientBoostingRegressor(random_state=seed, early_stopping=False, **parameters).fit(x, y).predict


def _draw(model: str, rng: np.random.Generator) -> dict[str, Any]:
    if model == "RIDGE":
        return {"alpha": float(10**rng.uniform(-3, 5))}
    if model == "ELASTIC_NET":
        return {"alpha": float(10**rng.uniform(-3, 0)), "l1_ratio": float(rng.uniform(.05, 1.))}
    if model == "RANDOM_FOREST":
        return {"max_depth": int(rng.integers(2, 9)), "min_samples_leaf": int(rng.integers(3, 41)),
                "max_features": float(rng.uniform(.2, 1.))}
    return {"learning_rate": float(10**rng.uniform(-2, -.5)), "max_leaf_nodes": int(rng.integers(3, 17)),
            "min_samples_leaf": int(rng.integers(5, 41)), "l2_regularization": float(10**rng.uniform(-2, 2)),
            "max_iter": int(rng.integers(20, 121))}


def _halving(model: str, trials: list[dict[str, Any]], x: np.ndarray, y: np.ndarray, when: np.ndarray, folds: int, horizon: int,
             seed: int) -> tuple[dict[str, Any], float, int]:
    """Score every setting on the first inner block, keep the better half, and repeat on the next block."""
    alive, fits = list(range(len(trials))), 0
    losses: dict[int, list[float]] = {i: [] for i in alive}
    for train, test in _splits(when, folds, horizon):
        for i in alive:
            losses[i].append(float(np.mean((_fit(model, trials[i], x[train], y[train], seed)(x[test])-y[test])**2)))
            fits += 1
        alive = sorted(alive, key=lambda i: (float(np.mean(losses[i])), i))[:max(1, math.ceil(len(alive)/2))]
    return trials[alive[0]], float(np.mean(losses[alive[0]])), fits


def _by_period(values: np.ndarray, when: np.ndarray) -> np.ndarray:
    _, index = np.unique(when, return_inverse=True)
    return np.bincount(index, values)/np.bincount(index)


def tune_model(features, target, *, model="RIDGE", periods=None, names=None, horizon=1, trials=16, outer_folds=4, inner_folds=3,
               seed=0) -> dict:
    """Search settings inside each training window only, then score the winner on the dates that follow.

    The default settings are scored on the same dates. The gap between the
    search score and the later score shows how optimistic the search was.
    """
    if model not in MODELS:
        raise ValueError(f"model must be one of {', '.join(MODELS)}")
    x, y, when, _, ahead = _rows(features, target, periods, names, horizon)
    count = checks.integer(trials, "trials", 2, 64)
    outer, inner = checks.integer(outer_folds, "outer_folds", 2, 8), checks.integer(inner_folds, "inner_folds", 2, 5)
    draw = checks.integer(seed, "seed", 0, 2**32-1)
    rng = np.random.default_rng(draw)
    settings = [dict(DEFAULTS[model]), *(_draw(model, rng) for _ in range(count-1))]
    rows: list[dict[str, Any]] = []
    fits = 0
    parts: list[list[np.ndarray]] = [[], [], [], []]
    for train, test in _splits(when, outer, ahead):
        chosen, inside, used = _halving(model, settings, x[train], y[train], when[train], inner, ahead, draw)
        fits += used+2
        errors = [(_fit(model, p, x[train], y[train], draw)(x[test])-y[test])**2 for p in (chosen, DEFAULTS[model])]
        flat = (y[train].mean()-y[test])**2
        rows.append({"train_rows": len(train), "test_rows": len(test), "first_test_period": int(when[test[0]]), "parameters": chosen,
                     "search_loss": inside, "later_loss": float(errors[0].mean()), "default_loss": float(errors[1].mean()),
                     "average_loss": float(flat.mean())})
        for kept, value in zip(parts, (errors[0], errors[1], flat, when[test]), strict=True):
            kept.append(value)
    a, b, c, d = (np.concatenate(part) for part in parts)
    lags = max(ahead-1, round(4*(len(np.unique(d))/100)**(2/9)))

    def compare(other: np.ndarray) -> tuple[float, float]:
        gap = _by_period(other-a, d)
        error = _long_run_error(gap, lags)
        return float(gap.mean()), float(gap.mean()/error) if error > 0 else 0.

    (gain, gain_t), (edge, edge_t) = compare(b), compare(c)
    final, _, used = _halving(model, settings, x, y, when, inner, ahead, draw)
    searched, later = (float(np.mean([row[k] for row in rows])) for k in ("search_loss", "later_loss"))
    return {"method": "NESTED_WALK_FORWARD_SUCCESSIVE_HALVING", "model": model, "trials": count, "fits": fits+used, "horizon": ahead,
            "folds": rows, "later_r_squared": 1-float(a.mean()/c.mean()), "default_r_squared": 1-float(b.mean()/c.mean()),
            "gain_over_default": gain, "gain_over_default_t": gain_t, "gain_over_average": edge, "gain_over_average_t": edge_t,
            "tuning_state": "HELPED" if gain_t > 1.96 else "HURT" if gain_t < -1.96 else "NO_CLEAR_DIFFERENCE",
            "predictive_state": "BEATS_AVERAGE" if edge_t > 1.96 else "NOT_BETTER_THAN_AVERAGE",
            "search_optimism": later/searched-1 if searched > 0 else None, "distinct_choices": len({str(r["parameters"]) for r in rows}),
            "suggested_parameters": final, "simulation_state": "SEEDED_SEARCH", "seed": draw,
            "assumption_limits": "SQUARED_ERROR_ONLY_RESULTS_DESCRIBE_THE_PROCEDURE_NOT_THE_SUGGESTED_SETTINGS",
            "classification": "MODEL_ESTIMATE"}


def feature_contribution(features, target, *, periods=None, names=None, horizon=1, folds=4, alpha=1.) -> dict:
    """Exact Shapley shares of later-date fit, from refitting a ridge model on every subset of features."""
    x, y, when, labels, ahead = _rows(features, target, periods, names, horizon)
    width = x.shape[1]
    if width > 12:
        raise ValueError("exact contributions support at most 12 features")
    penalty, count = checks.number(alpha, "alpha", positive=True, high=1e9), checks.integer(folds, "folds", 2, 8)
    fit = np.zeros((count, 2**width))
    base = 0.
    for f, (train, test) in enumerate(_splits(when, count, ahead)):
        a, centre = x[train], x[train].mean(axis=0)
        spread = a.std(axis=0)
        spread = np.where(spread > 1e-12*np.maximum(np.abs(centre), 1e-300), spread, np.inf)
        z, later = (a-centre)/spread, (x[test]-centre)/spread
        gram, cross = z.T @ z+penalty*np.eye(width), z.T @ (y[train]-y[train].mean())
        left = y[test]-y[train].mean()
        start = float(left @ left)
        base += start
        for mask in range(1, 2**width):
            keep = [i for i in range(width) if mask >> i & 1]
            error = left-later[:, keep] @ np.linalg.solve(gram[np.ix_(keep, keep)], cross[keep])
            fit[f, mask] = start-float(error @ error)
    weight = [math.factorial(s)*math.factorial(width-s-1)/math.factorial(width) for s in range(width)]
    sizes = np.array([mask.bit_count() for mask in range(2**width)])
    share = np.zeros((count, width))
    for i in range(width):
        without = np.array([mask for mask in range(2**width) if not mask >> i & 1])
        share[:, i] = (fit[:, without | 1 << i]-fit[:, without]) @ np.array([weight[s] for s in sizes[without]])
    total = share.sum(axis=0)/base
    alone = fit[:, [1 << i for i in range(width)]].sum(axis=0)/base
    needed = (fit[:, -1:]-fit[:, [2**width-1-(1 << i) for i in range(width)]]).sum(axis=0)/base
    last = _ridge(x, y, penalty)
    centre = x.mean(axis=0)
    average = float(last(centre[None])[0])
    pushes = [float(last(np.where(np.arange(width) == i, x[-1], centre)[None])[0])-average for i in range(width)]
    rows: list[dict[str, Any]] = [{"feature": labels[i], "contribution": float(total[i]), "alone": float(alone[i]),
                                   "lost_if_removed": float(needed[i]),
                                   "helpful_folds": int((share[:, i] > 0).sum()), "latest_push": pushes[i],
                                   "state": "HELPS" if total[i] > 0 and (share[:, i] > 0).all() else "HURTS" if total[i] <= 0 else "MIXED"}
                                  for i in range(width)]
    rows.sort(key=lambda row: -row["contribution"])
    return {"method": "EXACT_SHAPLEY_OF_LATER_DATE_R_SQUARED", "features": rows, "folds": count, "subsets": 2**width, "horizon": ahead,
            "later_r_squared": float(fit[:, -1].sum()/base), "top_feature": rows[0]["feature"], "top_contribution": rows[0]["contribution"],
            "helpful_features": sum(row["state"] == "HELPS" for row in rows), "latest_prediction": float(last(x[-1:])[0]),
            "average_prediction": average, "assumption_limits": "RIDGE_MODEL_ONLY_ASSOCIATION_NOT_CAUSE",
            "classification": "MODEL_ESTIMATE"}


def retraining_policy(features, target, *, periods=None, names=None, horizon=1, windows=None, intervals=None, alpha=1., refit_cost=0.,
                      replications=1000, seed=0) -> dict:
    """Compare how often to refit and how much history to keep, on the same later dates.

    The suggestion is the policy with the fewest refits whose loss is within
    resampling noise of the lowest one. ``refit_cost`` is in units of loss per
    refit, spread over the test dates.
    """
    x, y, when, _, ahead = _rows(features, target, periods, names, horizon)
    dates = np.unique(when)
    spans = [None, max(40, len(dates)//4)] if windows is None else windows
    gaps = [5, 21, 63] if intervals is None else intervals
    if not isinstance(spans, list) or not isinstance(gaps, list) or not 1 <= len(spans) <= 6 or not 1 <= len(gaps) <= 6:
        raise ValueError("windows and intervals must each list 1 to 6 values")
    spans = [None if w is None else checks.integer(w, "windows", 20, 10_000) for w in spans]
    gaps = [checks.integer(g, "intervals", 1, 10_000) for g in gaps]
    if len(set(spans)) != len(spans) or len(set(gaps)) != len(gaps):
        raise ValueError("windows and intervals must not repeat")
    penalty, cost = checks.number(alpha, "alpha", positive=True, high=1e9), checks.number(refit_cost, "refit_cost", low=0., high=1e9)
    draws = checks.integer(replications, "replications", 200, 5000)
    rng = np.random.default_rng(checks.integer(seed, "seed", 0, 2**32-1))
    start = max([len(dates)//2, *(w+ahead for w in spans if w is not None)])
    if len(dates)-start < 30:
        raise ValueError("at least 30 later dates are required after the longest window")
    test_dates = dates[start:]
    rows: list[dict[str, Any]] = []
    losses: list[np.ndarray] = []
    for window, gap in [(None, len(test_dates)), *((w, g) for w in spans for g in gaps if g < len(test_dates))]:
        loss, refits = [], 0
        for i in range(0, len(test_dates), gap):
            train = when <= test_dates[i]-ahead
            if window is not None:
                train &= when > test_dates[i]-ahead-window
            if train.sum() < 20:
                raise ValueError("a training window holds fewer than 20 rows")
            test = (when >= test_dates[i]) & (when <= test_dates[min(i+gap, len(test_dates))-1])
            error = (_ridge(x[train], y[train], penalty)(x[test])-y[test])**2
            loss.append(_by_period(error, when[test]))
            refits += 1
        losses.append(np.concatenate(loss)+cost*refits/len(test_dates))
        rows.append({"history": "ALL" if window is None else window, "refit_every": None if gap == len(test_dates) else gap,
                     "refits": refits, "loss": float(losses[-1].mean())})
    table = np.column_stack(losses)
    low = int(table.mean(axis=0).argmin())
    gap_table = table-table[:, [low]]
    block = max(ahead, math.ceil(len(table)**(1/3)))
    noise = _block_means(gap_table-gap_table.mean(axis=0), block, draws, rng)
    for k, row in enumerate(rows):
        row["excess_loss"] = float(gap_table[:, k].mean())
        row["chance_as_good"] = 1. if k == low else (1+int((noise[:, k] >= gap_table[:, k].mean()).sum()))/(1+draws)
    pick = min((row for row in rows if row["chance_as_good"] > .1), key=lambda row: (row["refits"], row["loss"]))
    never = rows[0]
    return {"method": "WALK_FORWARD_RETRAINING_POLICY_COMPARISON", "test_periods": len(test_dates), "horizon": ahead, "policies": rows,
            "suggested_history": pick["history"], "suggested_refit_every": pick["refit_every"], "suggested_refits": pick["refits"],
            "lowest_loss": rows[low]["loss"], "never_refit_loss": never["loss"],
            "retraining_state": "RETRAINING_HELPS" if never["chance_as_good"] <= .1 else "NO_CLEAR_BENEFIT",
            "gain_over_never": never["loss"]-rows[low]["loss"], "simulation_state": "SEEDED_BLOCK_RESAMPLING",
            "assumption_limits": "RIDGE_MODEL_SQUARED_ERROR_LOWEST_POLICY_CHOSEN_ON_THE_DATES_SHOWN", "classification": "MODEL_ESTIMATE"}


def feature_drift(features, *, recent_periods, periods=None, names=None) -> dict:
    """Has the latest stretch of each feature left its past range?

    The distance between recent and earlier values is compared with the same
    distance for every earlier stretch of equal length, so slow-moving features
    are not flagged merely for being slow.
    """
    x, _, when, labels, _ = _rows(features, None, periods, names, 1)
    recent = checks.integer(recent_periods, "recent_periods", 5, 1000)
    dates = np.unique(when)
    if len(dates) < 11*recent:
        raise ValueError("history must cover at least eleven times the recent stretch")
    past = when < dates[-recent]
    step = max(1, (len(dates)-2*recent)//200)
    stretches = [(when >= dates[i]) & (when <= dates[i+recent-1]) for i in range(0, len(dates)-2*recent+1, step)]
    distances, usual = np.empty(len(labels)), np.empty((len(stretches), len(labels)))
    rows: list[dict[str, Any]] = []
    for j, name in enumerate(labels):
        column = x[:, j]
        distances[j] = ks_2samp(column[past], column[~past], method="asymp").statistic
        usual[:, j] = [ks_2samp(column[past & ~s], column[s], method="asymp").statistic for s in stretches]
        edges = np.unique(np.quantile(column[past], np.linspace(0, 1, 11)[1:-1]))
        before, after = (np.bincount(np.searchsorted(edges, column[part], side="right"), minlength=len(edges)+1)+.5 for part in (past, ~past))
        before, after = before/before.sum(), after/after.sum()
        spread = float(column[past].std())
        rows.append({"feature": name, "distance": float(distances[j]), "usual_distance": float(np.median(usual[:, j])),
                     "stability_index": float(((after-before)*np.log(after/before)).sum()),
                     "mean_shift_in_deviations": float((column[~past].mean()-column[past].mean())/spread) if spread > 0 else None})
    # Overlapping stretches carry less information than their count, so the smallest claimable chance is one per separate stretch.
    floor = recent/(len(dates)-recent)
    typical = np.maximum(np.median(usual, axis=0), 1e-9)
    peak = (usual/typical).max(axis=1)
    for j, row in enumerate(rows):
        row["chance"] = max(float((usual[:, j] >= distances[j]-1e-12).mean()), floor)
        row["joint_chance"] = max(float((peak >= distances[j]/typical[j]-1e-12).mean()), floor)
        row["state"] = "DRIFTED" if row["joint_chance"] <= .1 else "UNUSUAL" if row["chance"] <= .1 else "WITHIN_PAST_RANGE"
    rows.sort(key=lambda row: (row["joint_chance"], row["chance"], -row["distance"]))
    drifted = sum(row["state"] == "DRIFTED" for row in rows)
    return {"method": "RECENT_STRETCH_AGAINST_PAST_STRETCHES", "features": rows, "recent_periods": recent, "past_periods": len(dates)-recent,
            "separate_past_stretches": (len(dates)-recent)//recent, "drifted": drifted, "most_changed": rows[0]["feature"],
            "most_changed_chance": rows[0]["joint_chance"], "drift_state": "DRIFT_FOUND" if drifted else "NO_CLEAR_DRIFT",
            "assumption_limits": "INPUTS_ONLY_DRIFT_DOES_NOT_PROVE_WORSE_PREDICTIONS_FEW_STRETCHES_LIMIT_CERTAINTY",
            "classification": "MODEL_ESTIMATE"}
