"""Exact bounded enumeration of non-overlapping debit verticals at one expiry."""
from __future__ import annotations

import itertools
import math
from decimal import Decimal

from gig.checks import integer
from gig.execution.oms import _decimal, _exact


def _usd(value):
    if not isinstance(value, str):
        raise ValueError("use exact decimal strings for the scenario budget")
    return _decimal(value, positive=False)


@_exact
def allocate_verticals(rows, runs, policy):
    """Maximize the smallest named expiry P&L, including the zero-exposure alternative."""
    if not isinstance(policy, dict) or set(policy) != {
        "ranks", "max_units_each", "max_debit_usd", "entry_fee_per_contract_usd", "max_abs_vega_usd", "spot_shocks_bps"
    }:
        raise ValueError("complete vertical budget and scenarios required")
    ranks = policy["ranks"]
    if not isinstance(ranks, list) or not 1 <= len(ranks) <= 8:
        raise ValueError("select one to eight distinct verticals")
    ranks = sorted(integer(i, "structure rank", 1, len(rows)) for i in ranks)
    cap = integer(policy["max_units_each"], "per-vertical capacity", 1, 20)
    if len(set(ranks)) != len(ranks) or (cap + 1)**len(ranks) > 4096:
        raise ValueError("distinct ranks and at most 4096 combinations required")
    shocks = policy["spot_shocks_bps"]
    if not isinstance(shocks, list) or not 2 <= len(shocks) <= 12:
        raise ValueError("two to twelve distinct parallel spot shocks required")
    shocks = sorted(integer(i, "spot shocks", -10000, 100000) for i in shocks)
    if len(set(shocks)) != len(shocks):
        raise ValueError("duplicate spot shock")
    budget = _usd(policy["max_debit_usd"])
    fee = _usd(policy["entry_fee_per_contract_usd"])
    vega_cap = _usd(policy["max_abs_vega_usd"])
    selected = [rows[i-1] for i in ranks]
    if len({r["expiry"] for r in selected}) != 1:
        raise ValueError("all candidates must share an expiry")
    sources = {run["run_id"]: run for run in runs}
    used = set()
    symbols = {}
    units = []
    for row in selected:
        run = sources[row["options_run_id"]]
        name = row["underlying_id"]
        if symbols.setdefault(name, run["run_id"]) != run["run_id"]:
            raise ValueError("one source run per underlying required")
        quotes = {q["contract_id"]: q for q in run["rows"]}
        long, short = (quotes[row[key]] for key in ("long_contract_id", "short_contract_id"))
        for leg in (long, short):
            if leg["contract_id"] in used:
                raise ValueError("overlapping or ambiguous contracts")
            used.add(leg["contract_id"])
        mult = row["multiplier"]
        cost = mult * (Decimal(str(long["ask"])) - Decimal(str(short["bid"]))) + 2 * fee
        if cost <= 0:
            raise ValueError("positive debit required")
        sign = 1 if row["structure"] == "DEBIT_CALL_VERTICAL" else -1
        outcomes = []
        for shock in shocks:
            terminal = Decimal(str(run["spot"])) * (10000 + shock) / 10000
            a, b = (max(Decimal(0), sign * (terminal - Decimal(str(leg["strike"])))) for leg in (long, short))
            outcomes.append(mult * (a - b) - cost)
        units.append((cost, Decimal(str(row["modeled_greeks"]["vega"])), outcomes))

    def total(weights, values):
        return sum((q * v for q, v in zip(weights, values, strict=True)), Decimal(0))

    best = None
    feasible = 0
    for counts in itertools.product(range(cap + 1), repeat=len(ranks)):
        debit = total(counts, (unit[0] for unit in units))
        if debit > budget:
            continue
        vega = total(counts, (unit[1] for unit in units))
        if abs(vega) > vega_cap:
            continue
        feasible += 1
        pnl = [total(counts, (unit[2][j] for unit in units)) for j in range(len(shocks))]
        score = (min(pnl), -debit, -sum(counts))
        if best is None or score > best[0]:
            best = (score, counts, debit, pnl, vega)
    assert best is not None  # Flat always satisfies the nonnegative bounds.
    score, counts, debit, pnl, vega = best
    allocation = [{"structure_rank": rank, "units": q, "debit_usd": str(unit[0] * q),
                   "one_unit_debit_usd": str(unit[0]), "one_unit_worst_sampled_pnl_usd": str(min(unit[2]))}
                  for rank, q, unit in
                  zip(ranks, counts, units, strict=True)]
    sensitivities = {}
    for name in sorted(symbols):
        sensitivities[name] = {key: math.fsum(q * row["modeled_greeks"][key] for q, row in
            zip(counts, selected, strict=True) if row["underlying_id"] == name)
            for key in ("delta", "gamma", "vega", "theta", "rho")}
    return {"method": "BOUNDED_MAXIMIN_VERTICAL_GRID_V1", "expiry": selected[0]["expiry"],
            "selection": "SCENARIO_ONLY" if any(counts) else "ABSTAIN",
            "grid_size": (cap+1)**len(ranks), "feasible_combinations": feasible,
            "allocation": allocation, "debit_including_fees_usd": str(debit), "entry_fees_usd": str(sum(counts)*2*fee),
            "parallel_vega_usd_per_point": str(vega), "modeled_greeks_by_underlying": sensitivities,
            "worst_sampled_pnl_usd": str(score[0]), "loss_bound_at_expiry_usd": str(debit),
            "scenarios": [{"shock_bps": shock, "expiry_pnl_usd": str(value)} for shock, value in zip(shocks, pnl, strict=True)],
            "trading_approved": False, "orders_submitted": 0, "execution_probability": None,
            "scope": "Parallel expiry scenarios at admitted spots. Entry crosses both quotes and includes two leg fees. "
                     "European cash payoff only. No exit fees, financing, margin, liquidity or probability model."}
