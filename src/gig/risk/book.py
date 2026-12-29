"""One risk view of a held book: how much it can lose, what drives the loss, how fast it can be sold, and the smallest cut that meets its limits.

Past returns are applied to today's holdings. Losses are positive and in the currency of the prices.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, eye, hstack, vstack

from gig import checks
from gig.portfolio.construction import ledoit_wolf
from gig.risk.var_models import backtest, tail_weights

WARMUP = 20
FIRST_TEST = 60
WINDOWS = (1, 5, 20)
ROUNDS = 12
TOLERANCE = 1+1e-9
LIMITS = ("PAST_MOVES_APPLIED_TO_TODAYS_HOLDINGS. LINEAR_POSITIONS_ONLY. EXIT_TIMES_ASSUME_AVERAGE_VOLUME_LASTS_AND_NO_PRICE_IMPACT. "
          "THE_CUT_ONLY_REDUCES_POSITIONS_AND_IGNORES_COSTS")


def _shortfall(losses: np.ndarray, level: float) -> float:
    return float(tail_weights(losses, level)[0] @ losses)


def _volatility_scale(profit: np.ndarray, half_life: float) -> np.ndarray:
    """Tomorrow's volatility forecast over each date's own forecast, both made from earlier dates only."""
    decay = .5**(1/half_life)
    variance = np.empty(len(profit)+1)
    variance[:WARMUP+1] = np.mean(profit[:WARMUP]**2)
    for t in range(WARMUP, len(profit)):
        variance[t+1] = decay*variance[t]+(1-decay)*profit[t]**2
    floor = 1e-8*float(np.mean(profit**2))
    return np.sqrt(np.maximum(variance, floor))


def _loss_tables(moves: np.ndarray, half_life: float) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Each position's loss on every past date, as it happened and rescaled to the book's volatility now."""
    forecast = _volatility_scale(moves.sum(axis=1), half_life)
    return {"history": -moves, "current_volatility": -moves[WARMUP:]*(forecast[-1]/forecast[WARMUP:-1])[:, None]}, forecast


def _track_record(profit: np.ndarray, forecast: np.ndarray, level: float) -> dict[str, dict[str, Any]]:
    """Losses beyond the value-at-risk that each method would have stated the day before."""
    stated: dict[str, list[float]] = {"history": [], "current_volatility": []}
    for t in range(FIRST_TEST, len(profit)):
        stated["history"].append(tail_weights(-profit[:t], level)[1])
        scaled = profit[WARMUP:t]*forecast[t]/forecast[WARMUP:t]
        stated["current_volatility"].append(tail_weights(-scaled, level)[1])
    floor = 1e-9*float(np.abs(profit).max())
    found = {}
    for name, values in stated.items():
        test = backtest(profit[FIRST_TEST:], np.maximum(values, floor), confidence=level)
        found[name] = {"tested_dates": test["observations"], "losses_beyond": test["exceptions"], "expected_beyond": test["expected_exceptions"],
                       "chance": test["kupiec_p_value"], "state": "TOO_MANY" if test["cumulative_probability"] >= .95 else "IN_LINE"}
    return found


def _smallest_cut(contributions: list[np.ndarray], value: np.ndarray, ceiling: np.ndarray, gross: float | None, loss: float | None, level: float) -> np.ndarray:
    """Share of each position to keep, selling as little as possible. A linear program over every past date."""
    count, size = len(value), np.abs(value)
    unit = float(size.max())
    rows, bounds = [], []
    if gross is not None:
        rows.append(csr_matrix((size/unit)[None, :]))
        bounds.append([gross/unit])
    blocks = contributions if loss is not None else []
    extra = sum(len(block)+1 for block in blocks)
    matrix = [hstack([row, csr_matrix((1, extra))]) for row in rows]
    offset = 0
    for block in blocks:
        t = len(block)
        before, after = csr_matrix((t, offset)), csr_matrix((t, extra-offset-t-1))
        matrix.append(hstack([csr_matrix(block/unit), before, csr_matrix(-np.ones((t, 1))), -eye(t), after]))
        bounds.append([0.]*t)
        tail = np.concatenate([np.zeros(count+offset), [1.], np.full(t, 1/((1-level)*t)), np.zeros(extra-offset-t-1)])
        matrix.append(csr_matrix(tail[None, :]))
        bounds.append([(loss or 0.)/unit])
        offset += t+1
    free: list[tuple[float | None, float | None]] = []
    for block in blocks:
        free += [(None, None), *[(0., None)]*len(block)]
    solution = linprog(np.concatenate([-size/unit, np.zeros(extra)]), A_ub=vstack(matrix, format="csr") if matrix else None,
                       b_ub=np.concatenate(bounds) if matrix else None, bounds=[(0., float(top)) for top in ceiling]+free, method="highs")
    if not solution.success:
        raise RuntimeError("the reduction linear program failed")
    return np.clip(solution.x[:count], 0., ceiling)


def book_risk(returns, shares, prices, dollar_volumes, *, names=None, dates=None, cash=0., confidence=.975, half_life=30., participation=.1,
              loss_limit=None, max_name=None, max_gross=None, max_exit_days=None) -> dict[str, Any]:
    """Measure a book of whole-share positions and test it against the limits that are given."""
    r = checks.array(returns, "returns", dimensions=2, maximum=64_000)
    periods, count = r.shape
    if not 100 <= periods <= 1000 or not 1 <= count <= 64:
        raise ValueError("returns must hold 100 to 1000 dates of 1 to 64 positions")
    if (r <= -1).any():
        raise ValueError("a return must be above -100 percent")
    if not isinstance(shares, list) or len(shares) != count:
        raise ValueError("shares must hold one whole number per position")
    held = np.array([checks.integer(value, "shares", -10**12, 10**12) for value in shares], float)
    price, volume = (checks.array(value, name, dimensions=1, maximum=64) for value, name in ((prices, "prices"), (dollar_volumes, "dollar_volumes")))
    if price.shape != (count,) or volume.shape != (count,) or (price <= 0).any() or (volume < 0).any() or not held.all():
        raise ValueError("each position needs shares other than zero, a positive price and a traded value that is not negative")
    names = [f"POSITION {k+1}" for k in range(count)] if names is None else names
    if not isinstance(names, list) or len(names) != count or len(set(map(str, names))) != count or any(not isinstance(n, str) or not 0 < len(n) <= 64 for n in names):
        raise ValueError("names must be distinct short texts, one per position")
    if dates is not None and (not isinstance(dates, list) or len(dates) != periods or any(not isinstance(d, str) or not 0 < len(d) <= 64 for d in dates)):
        raise ValueError("dates must hold one short text per return date")
    level = checks.confidence(confidence)
    if (1-level)*(periods-WARMUP) < 1:
        raise ValueError("too few dates for this confidence; at least one must fall in the tail")
    half_life = checks.number(half_life, "half_life", low=2., high=500.)
    share = checks.number(participation, "participation", low=1e-4, high=1.)
    value = held*price
    worth = checks.number(cash, "cash", low=-1e15, high=1e15)+float(value.sum())
    gross = float(np.abs(value).sum())
    if worth <= 0:
        raise ValueError("the book must be worth more than nothing after borrowing")
    limits = {name: None if given is None else checks.number(given, name, positive=True, high=high) for name, given, high in
              (("loss_limit", loss_limit, 1e15), ("max_name", max_name, 100.), ("max_gross", max_gross, 100.), ("max_exit_days", max_exit_days, 1e4))}

    moves = r*value
    profit = moves.sum(axis=1)
    if not profit.any():
        raise ValueError("the book never changed value in this record")
    contributions, forecast = _loss_tables(moves, half_life)
    losses = {name: block.sum(axis=1) for name, block in contributions.items()}
    measures = {name: {"expected_shortfall": _shortfall(loss, level), "value_at_risk": tail_weights(loss, level)[1]} for name, loss in losses.items()}
    used = max(measures, key=lambda name: measures[name]["expected_shortfall"])
    block, loss = contributions[used], losses[used]
    shortfall = measures[used]["expected_shortfall"]
    if shortfall <= 0:
        raise ValueError("the book has no loss in the tail of this record")
    by_name = tail_weights(loss, level)[0] @ block
    alone = [_shortfall(block[:, k], level) for k in range(count)]
    without = [_shortfall(loss-block[:, k], level) if count > 1 else 0. for k in range(count)]
    daily = share*volume
    days = [float(abs(v)/d) if d > 0 else None for v, d in zip(value, daily, strict=True)]
    slowest = None if None in days else max(d for d in days if d is not None)
    covariance = np.array(ledoit_wolf(r)["covariance"]) if count > 1 else np.array([[float(r.var())]])
    roots, vectors = np.linalg.eigh(covariance)
    variance = roots*(vectors.T @ value)**2
    windows = []
    for length in (w for w in WINDOWS if w < periods):
        rolling = np.convolve(profit, np.ones(length), "valid")
        worst = int(rolling.argmin())
        windows.append({"days": length, "loss": float(-rolling[worst]), "share_of_value": float(-rolling[worst]/worth), "last_period": worst+length-1,
                        "last_date": dates[worst+length-1] if dates is not None else None})

    over = []
    if limits["loss_limit"] is not None and shortfall > limits["loss_limit"]:
        over.append("LOSS")
    if limits["max_name"] is not None and np.abs(value).max() > limits["max_name"]*worth*TOLERANCE:
        over.append("LARGEST_POSITION")
    if limits["max_gross"] is not None and gross > limits["max_gross"]*worth*TOLERANCE:
        over.append("TOTAL_EXPOSURE")
    if limits["max_exit_days"] is not None and (slowest is None or slowest > limits["max_exit_days"]*TOLERANCE):
        over.append("TIME_TO_SELL")
    cut: list[dict[str, Any]] = []
    after = None
    if over:
        room = np.full(count, math.inf)
        if limits["max_name"] is not None:
            room = np.minimum(room, limits["max_name"]*worth)
        if limits["max_exit_days"] is not None:
            room = np.minimum(room, limits["max_exit_days"]*daily)
        # Rounding to whole shares moves each date by less than one share of each name.
        slack = max(float((np.abs(part)/np.abs(held)).max(axis=0).sum()) for part in contributions.values())
        target = None if limits["loss_limit"] is None else limits["loss_limit"]-slack
        kept, left = np.zeros(count), 0.
        # A smaller book has its own volatility path, so the result is measured afresh and the target tightened until it passes.
        for _ in range(ROUNDS):
            if target is not None and target <= 0:
                break
            keep = _smallest_cut(list(contributions.values()), value, np.minimum(1., room/np.abs(value)),
                                 None if limits["max_gross"] is None else limits["max_gross"]*worth*(1-1e-6), target, level)
            trial = np.sign(held)*np.minimum(np.floor(np.abs(held)*keep+1e-7), np.floor(np.minimum(room, np.abs(value))/price*TOLERANCE))
            if not (moves @ (trial/held)).any():
                break
            fresh = _loss_tables(moves*(trial/held), half_life)[0]
            measured = max(0., *(_shortfall(part.sum(axis=1), level) for part in fresh.values()))
            if limits["loss_limit"] is None or measured <= limits["loss_limit"]:
                kept, left = trial, measured
                break
            target = target*limits["loss_limit"]/measured*.999 if target is not None else None
        after = {"expected_shortfall": left,
                 "total_exposure": float(np.abs(kept*price).sum()/worth), "largest_position": float(np.abs(kept*price).max()/worth),
                 "value_traded": float(np.abs((held-kept)*price).sum())}
        cut = [{"name": name, "trade_shares": int(new-old), "shares_after": int(new), "value_traded": float(abs(new-old)*p)}
               for name, old, new, p in zip(names, held, kept, price, strict=True) if new != old]
        cut.sort(key=lambda row: -row["value_traded"])
    verdict = "OVER_LIMITS" if over else "INSIDE_LIMITS" if any(v is not None for v in limits.values()) else "NO_LIMITS_GIVEN"
    rows = [{"name": names[k], "shares": int(held[k]), "price": float(price[k]), "value": float(value[k]), "share_of_value": float(value[k]/worth),
             "loss_contribution": float(by_name[k]), "share_of_loss": float(by_name[k]/shortfall), "loss_change_if_sold": without[k]-shortfall,
             "days_to_sell": days[k]} for k in np.argsort(-by_name, kind="stable")]
    return {"verdict": verdict, "over": over, "book_value": worth, "total_exposure": gross/worth, "net_exposure": float(value.sum()/worth),
            "confidence": level, "measure": used.upper(), "expected_shortfall": shortfall, "value_at_risk": measures[used]["value_at_risk"],
            "shortfall_share": shortfall/worth, "measures": [{"measure": name.upper(), **values, **record} for (name, values), record in
                                                              zip(measures.items(), _track_record(profit, forecast, level).values(), strict=True)],
            "diversification": 1-shortfall/sum(alone) if sum(alone) > 0 else None, "loss_if_all_fall_together": float(sum(alone)),
            "common_driver_share": float(variance[-1]/variance.sum()), "days_to_sell": slowest,
            "sold_by_day": [{"day": day, "share": float(np.minimum(np.abs(value), day*daily).sum()/gross)} for day in (1, 5, 10, 20)],
            "worst_windows": windows, "by_position": rows, "cut": cut, "after_cut": after, "limits": LIMITS, "trading_approved": False}
