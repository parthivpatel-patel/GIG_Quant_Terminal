"""Work a list of orders over several days: choose a schedule, fill it on daily bars, and explain the shortfall.

Everything here is simulated. A day's fills are at the average of its open, high, low and close, plus half the spread, a square-root
impact and a fee, and never take more than a stated share of that day's volume.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from gig import checks
from gig.portfolio.construction import ledoit_wolf

MAX_ORDERS, MAX_DAYS = 32, 30
DEFAULTS: dict[str, float] = {"days": 5, "risk_weight": .5, "max_participation": .1, "spread_bps": 4., "impact": .5, "fee_bps": .5}
CAUSES = ("market_move", "spread", "impact", "fees", "unfilled")
STYLES = ("CHOSEN", "FASTEST", "EVEN")
LIMITS = ("SIMULATED_FILLS_AT_THE_AVERAGE_OF_OPEN_HIGH_LOW_AND_CLOSE_PLUS_STATED_COSTS. VOLUME_LIMIT_USES_EACH_DAYS_FULL_VOLUME. "
          "RAW_PRICES_SO_A_SPLIT_WHILE_WORKING_IS_NOT_HANDLED. NO_ORDER_REACHES_A_BROKER")


def terms_from(value: Any) -> dict[str, float]:
    if value is None:
        value = {}
    if not isinstance(value, dict) or set(value)-set(DEFAULTS):
        raise ValueError(f"execution terms may only set {', '.join(DEFAULTS)}")
    given = {**DEFAULTS, **value}
    return {"days": checks.integer(given["days"], "days", 1, MAX_DAYS), "risk_weight": checks.number(given["risk_weight"], "risk_weight", low=0., high=10.),
            "max_participation": checks.number(given["max_participation"], "max_participation", positive=True, high=.5),
            **{key: checks.number(given[key], key, low=0., high=high) for key, high in (("spread_bps", 1000.), ("impact", 10.), ("fee_bps", 500.))}}


def orders_from(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_ORDERS:
        raise ValueError(f"a program has 1 to {MAX_ORDERS} orders")
    found = []
    for row in value:
        if not isinstance(row, dict) or not {"instrument_id", "shares"} <= set(row) <= {"instrument_id", "shares", "limit"} or not isinstance(row["instrument_id"], str) or not 0 < len(row["instrument_id"]) <= 128:
            raise ValueError("each order needs an instrument_id and shares, and may have a limit")
        shares = checks.integer(row["shares"], "shares", -10**12, 10**12)
        if not shares:
            raise ValueError("an order needs shares other than zero")
        found.append({"instrument_id": row["instrument_id"], "shares": shares, "limit": None if row.get("limit") is None else checks.number(row["limit"], "limit", positive=True)})
    if len({row["instrument_id"] for row in found}) != len(found):
        raise ValueError("a name may be ordered once")
    return sorted(found, key=lambda row: row["instrument_id"])


def _project(value: np.ndarray, cap: np.ndarray, total: np.ndarray) -> np.ndarray:
    """The nearest schedule between zero and each day's cap that places each name's total."""
    low, high = value.min(axis=1)-cap[:, 0], value.max(axis=1)
    for _ in range(60):
        middle = (low+high)/2
        more = np.clip(value-middle[:, None], 0., cap).sum(axis=1) > total
        low, high = np.where(more, middle, low), np.where(more, high, middle)
    return np.clip(value-high[:, None], 0., cap)


class _Costs:
    """Expected cost and risk of a dollar schedule, one row for each name and one column for each day."""

    def __init__(self, signed: np.ndarray, traded: np.ndarray, volatility: np.ndarray, covariance: np.ndarray, terms: dict[str, float]):
        self.signed, self.traded, self.volatility, self.covariance, self.terms = signed, traded, volatility, covariance, terms

    def impact(self, plan: np.ndarray) -> float:
        return float((self.terms["impact"]*self.volatility[:, None]*plan*np.sqrt(plan/self.traded[:, None])).sum())

    def _waiting(self, plan: np.ndarray) -> np.ndarray:
        before = np.concatenate([np.zeros((len(plan), 1)), np.cumsum(plan, axis=1)[:, :-1]], axis=1)
        return self.signed[:, None]-np.sign(self.signed)[:, None]*before

    def risk(self, plan: np.ndarray) -> float:
        waiting = self._waiting(plan)
        return math.sqrt(max(float((waiting*(self.covariance @ waiting)).sum()), 0.))

    def objective(self, plan: np.ndarray) -> float:
        return self.impact(plan)+self.terms["risk_weight"]*self.risk(plan)

    def slope(self, plan: np.ndarray) -> np.ndarray:
        waiting = self._waiting(plan)
        pull = np.sign(self.signed)[:, None]*(self.covariance @ waiting)
        later = np.concatenate([np.cumsum(pull[:, ::-1], axis=1)[:, ::-1][:, 1:], np.zeros((len(plan), 1))], axis=1)
        risk = self.risk(plan)
        return 1.5*self.terms["impact"]*self.volatility[:, None]*np.sqrt(plan/self.traded[:, None])-(self.terms["risk_weight"]/risk*later if risk > 0 else 0.)


def _cheapest(slope: np.ndarray, cap: np.ndarray, total: np.ndarray) -> np.ndarray:
    """The feasible schedule that is lowest along a slope: fill the cheapest days first."""
    found = np.zeros_like(slope)
    for row, order in enumerate(np.argsort(slope, axis=1, kind="stable")):
        left = total[row]
        for day in order:
            found[row, day] = min(cap[row, day], left)
            left -= found[row, day]
    return found


def _balanced(costs: _Costs, cap: np.ndarray, total: np.ndarray, start: np.ndarray) -> tuple[np.ndarray, float]:
    """Accelerated projected descent. The returned gap bounds how far the schedule can be from the best one."""
    plan = ahead = start
    best, step, momentum = costs.objective(plan), float(total.max())**2/max(costs.objective(plan), 1e-12), 1.
    gap = math.inf
    for turn in range(3000):
        slope, value = costs.slope(ahead), costs.objective(ahead)
        for _ in range(60):
            moved = _project(ahead-step*slope, cap, total)
            change = moved-ahead
            if costs.objective(moved) <= value+float((slope*change).sum())+float((change**2).sum())/(2*step)+1e-12*abs(value):
                break
            step /= 2
        reached = costs.objective(moved)
        if reached > best:
            if ahead is plan:
                break
            ahead, momentum = plan, 1.
            continue
        following = (1+math.sqrt(1+4*momentum**2))/2
        ahead, plan, best, momentum = np.clip(moved+(momentum-1)/following*(moved-plan), 0., cap), moved, reached, following
        step *= 1.3
        if turn % 10 == 0:
            slope = costs.slope(plan)
            gap = float((slope*(plan-_cheapest(slope, cap, total))).sum())
            if gap <= 1e-5*max(best, 1e-9):
                break
    slope = costs.slope(plan)
    return plan, max(float((slope*(plan-_cheapest(slope, cap, total))).sum()), 0.)


def plan(orders: list[dict[str, Any]], history: dict[str, dict[str, list[float]]], terms: dict[str, float]) -> dict[str, Any]:
    """Whole-share schedules for the orders from their last known closes and volumes.

    ``history`` holds aligned closes and volumes per name, oldest first, ending at the decision. The chosen schedule makes expected impact plus
    ``risk_weight`` times one standard deviation of the outcome as small as possible; the other two are the fastest allowed and an even one.
    """
    names, days = [row["instrument_id"] for row in orders], int(terms["days"])
    closes, volumes = (np.array([history[name][key] for name in names], dtype=float) for key in ("closes", "volumes"))
    if closes.shape[1] < 21 or closes.min() <= 0:
        raise ValueError("each name needs at least 21 shared closes before the decision")
    returns = (closes[:, 1:]/closes[:, :-1]-1)[:, -120:]
    covariance = np.array(ledoit_wolf(returns.T.tolist())["covariance"]) if len(names) > 1 else np.array([[float(returns.var(ddof=1))]])
    volatility, price = returns[:, -20:].std(axis=1), closes[:, -1]
    wanted, average = np.array([abs(row["shares"]) for row in orders], dtype=float), volumes[:, -20:].mean(axis=1)
    cap = np.floor(terms["max_participation"]*average)
    placed = np.minimum(wanted, cap*days)
    if not placed.any():
        raise ValueError("no order can be placed: the names have too little volume for this share of it")
    costs = _Costs(np.array([row["shares"] for row in orders])*price, np.maximum(average*price, 1e-9), volatility, covariance, terms)
    dollars, total = np.repeat((cap*price)[:, None], days, axis=1), placed*price
    fastest = np.diff(np.minimum(np.outer(cap, np.arange(days+1)), placed[:, None]), axis=1)*price[:, None]
    even = np.repeat((total/days)[:, None], days, axis=1)
    balanced, gap = _balanced(costs, dollars, total, (fastest+even)/2)

    def whole(schedule: np.ndarray) -> np.ndarray:
        cumulative = np.rint(np.cumsum(schedule/price[:, None], axis=1)*(1-1e-12))
        cumulative[:, -1] = placed
        return np.diff(np.concatenate([np.zeros((len(names), 1)), cumulative], axis=1), axis=1)

    rate = (terms["spread_bps"]/2+terms["fee_bps"])/1e4
    styles, schedules = [], {}
    for style, schedule in zip(STYLES, (balanced, fastest, even), strict=True):
        shares = whole(schedule)
        value = shares*price[:, None]
        impact, risk = costs.impact(value), costs.risk(value)
        styles.append({"style": style, "expected_cost": impact+float(value.sum())*rate, "impact": impact, "spread_and_fees": float(value.sum())*rate, "risk": risk,
                       "cost_bps": 1e4*(impact/float(value.sum())+rate), "days_used": int(np.max(np.nonzero(shares.sum(axis=0))[0]))+1})
        schedules[style] = shares.astype(int).tolist()
    left = {style: 1-np.cumsum(np.array(shares)*price[:, None], axis=1).sum(axis=0)/(wanted*price).sum() for style, shares in schedules.items()}
    return {"orders": [{**row, "arrival": float(price[k]), "value": float(row["shares"]*price[k]), "average_volume": float(average[k]), "volatility": float(volatility[k]),
                        "days_of_volume": float(wanted[k]/average[k]) if average[k] else None, "not_placed": int(wanted[k]-placed[k])} for k, row in enumerate(orders)],
            "schedules": schedules, "styles": styles, "optimality_gap": gap/max(costs.objective(balanced), 1e-12),
            "remaining": [{"day": day, **{style.lower(): 1. if not day else float(left[style][day-1]) for style in STYLES}} for day in range(days+1)],
            "total_value": float((wanted*price).sum()), "net_value": float(costs.signed.sum()), "terms": terms}


def work(planned: dict[str, Any], style: str, bars: list[dict[str, Any]]) -> dict[str, Any]:
    """Fill one schedule on the days that followed. Each of ``bars`` is a date with the names that traded on it.

    What volume or a limit keeps from filling is tried again on the next day, until the schedule's last day.
    """
    terms, orders, schedule = planned["terms"], planned["orders"], planned["schedules"][style]
    half, fee, days = terms["spread_bps"]/2e4, terms["fee_bps"]/1e4, int(terms["days"])
    done, lost = [0]*len(orders), [dict.fromkeys(CAUSES, 0.) for _ in orders]
    last = [row["arrival"] for row in orders]
    paid, seen, fills, path = [0.]*len(orders), [[0., 0.] for _ in orders], [], []
    for place, day in enumerate(bars[:days]):
        for k, row in enumerate(orders):
            bar = day["bars"].get(row["instrument_id"])
            if bar is None:
                continue
            last[k] = bar["close"]
            side = 1 if row["shares"] > 0 else -1
            price = (bar["open"]+bar["high"]+bar["low"]+bar["close"])/4
            seen[k][0] += price*bar["volume"]
            seen[k][1] += bar["volume"]
            gap = sum(schedule[k][:place+1])-done[k]
            if gap <= 0 or (row["limit"] is not None and side*(price-row["limit"]) > 0):
                continue
            count = min(gap, int(terms["max_participation"]*bar["volume"]))
            if count <= 0:
                continue
            value, taken = count*price, count/bar["volume"]
            pushed = value*terms["impact"]*row["volatility"]*math.sqrt(taken)
            for cause, amount in (("market_move", side*count*(price-row["arrival"])), ("spread", value*half), ("impact", pushed), ("fees", value*fee)):
                lost[k][cause] += amount
            done[k] += count
            paid[k] += value
            fills.append({"date": day["date"], "instrument_id": row["instrument_id"], "shares": side*count, "price": price, "cost": value*(half+fee)+pushed, "share_of_volume": taken})
        path.append({"day": place+1, "date": day["date"], "filled": sum(count*row["arrival"] for count, row in zip(done, orders, strict=True))/planned["total_value"]})
    rows = []
    for k, row in enumerate(orders):
        side, left = 1 if row["shares"] > 0 else -1, abs(row["shares"])-done[k]
        lost[k]["unfilled"] = side*left*(last[k]-row["arrival"])
        average = paid[k]/done[k] if done[k] else None
        market = seen[k][0]/seen[k][1] if seen[k][1] else None
        rows.append({"instrument_id": row["instrument_id"], "shares": row["shares"], "filled": side*done[k], "left": side*left, "arrival": row["arrival"], "average_price": average,
                     "market_average": market, "against_market_bps": 1e4*side*(average/market-1) if average and market else None, "last_price": last[k],
                     "shortfall": math.fsum(lost[k].values()), **lost[k]})
    totals = {cause: math.fsum(row[cause] for row in lost) for cause in CAUSES}
    shortfall = math.fsum(totals.values())
    return {"style": style, "days": min(len(bars), days), "filled_share": path[-1]["filled"] if path else 0., "orders": rows, "fills": fills, "path": path,
            "shortfall": shortfall, "shortfall_bps": 1e4*shortfall/planned["total_value"], "costs": totals["spread"]+totals["impact"]+totals["fees"],
            "causes": [{"cause": cause, "amount": totals[cause]} for cause in CAUSES], "complete": all(count == abs(row["shares"]) for count, row in zip(done, orders, strict=True))}
