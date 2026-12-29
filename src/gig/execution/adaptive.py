"""Transient-impact schedules, cross-venue order splitting and execution-policy learning.

These are planning models under caller assumptions. None submits, routes or
approves an order, and no fill is observed.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix

from gig import checks


def transient_impact_schedule(shares, times, *, impact, decay, kernel="EXPONENTIAL", permanent_impact=0.) -> dict:
    """Cost-minimizing trades when each trade's price impact decays over time.

    Cost is ``x'Gx/2`` with ``G[i, j] = impact*g(|t_i-t_j|)`` plus permanent
    impact, which no schedule can change. ``g`` is ``exp(-decay*t)`` or
    ``(1+t)**-decay``; both are positive definite, so the optimum is unique.
    """
    total = checks.number(shares, "shares", positive=True, high=1e12)
    when = checks.array(times, "times", dimensions=1, maximum=400, minimum=2)
    if (np.diff(when) <= 0).any() or when[0] < 0:
        raise ValueError("times must be nonnegative and strictly increasing")
    scale = checks.number(impact, "impact", positive=True, high=1e9)
    speed = checks.number(decay, "decay", positive=True, high=1e6)
    permanent = checks.number(permanent_impact, "permanent_impact", low=0., high=1e9)
    if kernel not in ("EXPONENTIAL", "POWER"):
        raise ValueError("kernel must be EXPONENTIAL or POWER")
    lag = np.abs(when[:, None]-when[None, :])
    shape = np.exp(-speed*lag) if kernel == "EXPONENTIAL" else (1+lag)**-speed
    if np.linalg.cond(shape) > 1e12:
        raise ValueError("impact barely decays between these times; use fewer or wider intervals")
    raw = np.linalg.solve(shape, np.ones(len(when)))
    trades = total*raw/raw.sum()

    def cost(x: np.ndarray) -> float:
        return float(.5*scale*x @ shape @ x)

    even, block = np.full(len(when), total/len(when)), np.r_[total, np.zeros(len(when)-1)]
    fixed = .5*permanent*total**2
    remaining = np.maximum(total-np.cumsum(trades), 0.) if trades.min() >= 0 else total-np.cumsum(trades)
    return {"method": "TRANSIENT_LINEAR_IMPACT_OPTIMAL_TRADES", "kernel": kernel, "shares": total, "times": when.tolist(),
            "trades": trades.tolist(), "remaining": remaining.tolist(), "expected_cost": cost(trades)+fixed,
            "even_schedule_cost": cost(even)+fixed, "single_trade_cost": cost(block)+fixed,
            "saving_against_even": 1-(cost(trades)+fixed)/(cost(even)+fixed), "cost_per_share": (cost(trades)+fixed)/total,
            "first_trade_share": float(trades[0]/total), "sells_and_buys": bool(trades.min() < -1e-9*total),
            "assumption_limits": "LINEAR_TRANSIENT_IMPACT_MARTINGALE_PRICE_NO_RISK_AVERSION_CERTAIN_FILLS",
            "classification": "MODEL_ESTIMATE"}


def venue_order_split(shares, venues, queue_outflows, *, half_spread, take_fee, shortfall_penalty) -> dict:
    """Split one order between an immediate trade and resting orders on several venues.

    ``queue_outflows[s][k]`` is the volume leaving venue ``k``'s queue in
    scenario ``s``. A resting order fills by the outflow beyond the size already
    ahead of it. Unfilled shares later cost ``shortfall_penalty`` each. The plan
    never rests more than the order, so it cannot overfill.
    """
    total = checks.number(shares, "shares", positive=True, high=1e12)
    if not isinstance(venues, list) or not 1 <= len(venues) <= 16:
        raise ValueError("venues must list 1 to 16 entries")
    fields = {"name", "queue_ahead", "rebate"}
    if any(not isinstance(v, dict) or set(v) != fields for v in venues):
        raise ValueError("each venue needs exactly name, queue_ahead and rebate")
    names = [v["name"] for v in venues]
    if any(not isinstance(name, str) or not 1 <= len(name) <= 64 for name in names) or len(set(names)) != len(names):
        raise ValueError("venue names must be distinct short strings")
    ahead = np.array([checks.number(v["queue_ahead"], "queue_ahead", low=0., high=1e12) for v in venues])
    rebate = np.array([checks.number(v["rebate"], "rebate", low=-1e6, high=1e6) for v in venues])
    outflow = checks.array(queue_outflows, "queue_outflows", dimensions=2, maximum=16*1000)
    count, k = outflow.shape
    if k != len(venues) or outflow.min() < 0 or count > 1000:
        raise ValueError("queue_outflows needs 1 to 1000 scenarios with one nonnegative value per venue")
    half = checks.number(half_spread, "half_spread", low=0., high=1e6)
    fee = checks.number(take_fee, "take_fee", low=-1e6, high=1e6)
    penalty = checks.number(shortfall_penalty, "shortfall_penalty", low=0., high=1e6)
    gain = half+rebate+penalty
    if gain.min() < 0:
        raise ValueError("a resting fill must not cost more than leaving the shares unfilled")
    capacity = np.maximum(outflow-ahead, 0.)/total
    # Variables: immediate share, resting shares, then filled shares per scenario and venue.
    size = 1+k+count*k
    objective = np.r_[half+fee-penalty, np.zeros(k), np.tile(-gain/count, count)]
    filled = np.arange(count*k)
    rows = np.r_[filled, filled, np.full(k+1, count*k)]
    columns = np.r_[1+k+filled, 1+filled % k, np.arange(k+1)]
    data = np.r_[np.ones(count*k), -np.ones(count*k), np.ones(k+1)]
    upper = coo_matrix((data, (rows, columns)), shape=(count*k+1, size)).tocsr()
    bounds = [(0., 1.)]*(1+k)+[(0., float(value)) for value in capacity.ravel()]
    solved = linprog(objective, A_ub=upper, b_ub=np.r_[np.zeros(count*k), 1.], bounds=bounds, method="highs")
    if solved.status != 0:
        raise ValueError("the venue split did not solve")
    now, resting = float(solved.x[0]), np.maximum(solved.x[1:1+k], 0.)

    def outcome(immediate: float, rest: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        fills = np.minimum(rest, capacity)
        unfilled = np.maximum(1-immediate-fills.sum(axis=1), 0.)
        return fills, total*((half+fee)*immediate-fills @ (half+rebate)+penalty*unfilled)

    fills, cost = outcome(now, resting)
    single = [float(outcome(0., np.eye(k)[i])[1].mean()) for i in range(k)]
    return {"method": "SCENARIO_LINEAR_PROGRAM_VENUE_SPLIT", "shares": total, "scenarios": count,
            "immediate_shares": now*total,
            "venues": [{"name": name, "resting_shares": float(rest*total), "expected_fill": float(fill*total),
                        "fill_rate": float(fill/rest) if rest > 1e-9 else None}
                       for name, rest, fill in zip(names, resting, fills.mean(axis=0), strict=True)],
            "expected_cost": float(cost.mean()), "worst_scenario_cost": float(cost.max()),
            "all_immediate_cost": total*(half+fee), "best_single_venue_cost": min(single),
            "expected_unfilled_shares": float(total*np.maximum(1-now-fills.sum(axis=1), 0.).mean()),
            "assumption_limits": "CALLER_OUTFLOW_SCENARIOS_FIFO_QUEUES_NO_LATENCY_NO_ADVERSE_SELECTION",
            "orders_submitted": 0, "classification": "MODEL_ESTIMATE"}


def learn_execution_policy(units, steps, regime_impact, transition, *, volatility, risk_aversion=0., initial_regime=0,
                           episodes=20000, seed=0) -> dict:
    """Train tabular Q-learning on a liquidity-regime execution problem and score it exactly.

    Selling ``n`` units in regime ``r`` costs ``impact[r]*n**2``. Inventory held
    over a step costs ``risk_aversion*volatility**2*held**2``. The final step
    sells everything left. Dynamic programming gives the true optimum, so the
    learned policy's regret is exact rather than simulated.
    """
    inventory = checks.integer(units, "units", 2, 30)
    horizon = checks.integer(steps, "steps", 2, 20)
    impact = checks.array(regime_impact, "regime_impact", dimensions=1, maximum=5)
    regimes = len(impact)
    move = checks.array(transition, "transition", dimensions=2, maximum=25)
    if impact.min() <= 0 or move.shape != (regimes, regimes) or move.min() < 0 or np.abs(move.sum(axis=1)-1).max() > 1e-9:
        raise ValueError("regime_impact must be positive and transition a matching stochastic matrix")
    holding = checks.number(risk_aversion, "risk_aversion", low=0., high=1e6)*checks.number(
        volatility, "volatility", low=0., high=1e6)**2
    first = checks.integer(initial_regime, "initial_regime", 0, regimes-1)
    runs, draw = checks.integer(episodes, "episodes", 100, 100000), checks.integer(seed, "seed", 0, 2**32-1)
    if runs*horizon > 1_000_000:
        raise ValueError("episodes times steps must not exceed one million")
    level = np.arange(inventory+1)
    left = level[:, None]-level[None, :]
    allowed = left >= 0
    immediate = impact[:, None, None]*level[None, None, :]**2+holding*np.where(allowed, left, 0)[None]**2
    immediate = np.where(allowed[None], immediate, np.inf)
    final = impact[:, None]*level[None, :]**2

    def evaluate(policy: np.ndarray | None) -> tuple[np.ndarray, np.ndarray]:
        value, chosen = final, np.zeros((horizon-1, regimes, inventory+1), dtype=int)
        for t in reversed(range(horizon-1)):
            onward = move @ value
            total = immediate+np.where(allowed[None], onward[:, np.where(allowed, left, 0)], 0.)
            chosen[t] = total.argmin(axis=2) if policy is None else policy[t]
            value = np.take_along_axis(total, chosen[t][:, :, None], axis=2)[:, :, 0]
        return value, chosen

    best, optimal = evaluate(None)
    rng = np.random.default_rng(draw)
    table = np.where(allowed[None, None], 0., np.inf)*np.ones((horizon-1, regimes, 1, 1))
    visits = np.zeros((horizon-1, regimes, inventory+1, inventory+1), dtype=int)
    steps_random = rng.random((runs, horizon-1, 3))
    cumulative = move.cumsum(axis=1)
    cumulative[:, -1] = 1.
    for run in range(runs):
        stock, regime = inventory, first
        explore = max(.05, 1-run/(.7*runs))
        for t in range(horizon-1):
            chance, pick, change = steps_random[run, t]
            row = table[t, regime, stock]
            action = int(pick*(stock+1)) if chance < explore else int(row.argmin())
            following = int(np.searchsorted(cumulative[regime], change, side="right"))
            rest = stock-action
            onward = final[following, rest] if t == horizon-2 else table[t+1, following, rest].min()
            visits[t, regime, stock, action] += 1
            rate = 1/visits[t, regime, stock, action]**.7
            row[action] += rate*(immediate[regime, stock, action]+onward-row[action])
            stock, regime = rest, following
    # Unvisited actions keep their optimistic zero; only tried actions may be chosen.
    tried = np.where(visits > 0, table, np.inf)
    fallback = np.minimum(np.ceil(level[None, :]/np.arange(horizon, 1, -1)[:, None]).astype(int), level[None, :])
    learned = np.where(np.isfinite(tried).any(axis=3), tried.argmin(axis=3), fallback[:, None, :])
    even = np.broadcast_to(fallback[:, None, :], learned.shape).copy()
    target, reached, uniform = (float(value[first, inventory]) for value in (best, evaluate(learned)[0], evaluate(even)[0]))
    return {"method": "TABULAR_Q_LEARNING_SCORED_BY_DYNAMIC_PROGRAMMING", "units": inventory, "steps": horizon, "regimes": regimes,
            "episodes": runs, "seed": draw, "optimal_cost": target, "learned_cost": reached, "even_schedule_cost": uniform,
            "learned_regret": reached/target-1 if target > 0 else None,
            "even_schedule_regret": uniform/target-1 if target > 0 else None,
            "optimal_first_trade": [int(v) for v in optimal[0][:, inventory]],
            "learned_first_trade": int(learned[0][first, inventory]),
            "learned_beats_even_schedule": reached < uniform,
            "state_action_coverage": float((visits > 0).sum()/(allowed.sum()*regimes*(horizon-1))),
            "promotion_state": "NOT_ELIGIBLE_SIMULATED_ENVIRONMENT_ONLY",
            "assumption_limits": "KNOWN_SIMULATOR_QUADRATIC_IMPACT_MARKOV_REGIMES_NO_REAL_FEEDBACK",
            "simulation_state": "SEEDED_TRAINING_EXACT_EVALUATION", "classification": "MODEL_ESTIMATE"}

