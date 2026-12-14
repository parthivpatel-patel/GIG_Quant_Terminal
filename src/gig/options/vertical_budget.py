"""Exact bounded enumeration of non-overlapping debit verticals at one expiry."""
from __future__ import annotations

import itertools
import math
from decimal import Decimal

from gig.checks import integer
from gig.execution.oms import _decimal, _exact
from gig.options.vertical_stress import (
    adverse_marks,
    gross_delta,
    offset_review,
    offset_terms,
    reprice,
    stress_terms,
)


def _usd(value):
    if not isinstance(value, str):
        raise ValueError("use exact decimal strings for the scenario budget")
    return _decimal(value, positive=False)


def _expiry_grid(legs):
    """Independent underlying prices, continuous nonnegative domain, flat upper tails."""
    grid = {}
    for symbol in sorted({leg[0] for leg in legs}):
        indices = [i for i, leg in enumerate(legs) if leg[0] == symbol]
        knots = {Decimal(0)}
        for i in indices:
            _, sign, buy, sell, mult, _ = legs[i]
            if min(buy, sell) <= 0 or sign * (sell-buy) <= 0 or mult <= 0:
                raise ValueError("positive strikes, multiplier and correct debit spread ordering required")
            knots.update((buy, sell))
        payoffs = []
        for spot in sorted(knots):
            contributions = []
            for i in indices:
                _, sign, buy, sell, mult, cost = legs[i]
                intrinsic = max(0, sign*(spot-buy)) - max(0, sign*(spot-sell))
                contributions.append((i, mult*intrinsic - cost))
            payoffs.append((spot, contributions))
        grid[symbol] = payoffs
    return grid


def _expiry_floor(grid, counts):
    # Piecewise-linear between knots. Per-name minima are jointly attainable
    # when spot can vary independently, including opposite moves.
    floor = Decimal(0)
    witness = []
    for symbol, points in grid.items():
        value, spot = min((sum((counts[i]*v for i, v in contributions), Decimal(0)), price)
                          for price, contributions in points)
        floor += value
        witness.append({"underlying_id": symbol, "spot_usd": str(spot), "pnl_usd": str(value),
                        "knots_checked": len(points)})
    return floor, witness


@_exact
def allocate_verticals(rows, runs, policy):
    """Maximize the smallest named expiry P&L, including the zero-exposure alternative."""
    if not isinstance(policy, dict) or set(policy) - {"max_expiry_loss_usd", "pre_expiry"} != {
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
    cap_loss = _usd(policy["max_expiry_loss_usd"]) if "max_expiry_loss_usd" in policy else None
    pre_limit = delta_limit = offset = None
    delta_groups: dict[str, list] = {}
    groups: dict[str, list] = {}
    if "pre_expiry" in policy:
        days, pairs = stress_terms(policy["pre_expiry"])
        pre_limit = _usd(policy["pre_expiry"]["max_loss_usd"])
        if "offset_review" in policy["pre_expiry"]:
            offset = offset_terms(policy["pre_expiry"]["offset_review"])
        if "max_gross_delta_usd" in policy["pre_expiry"]:
            delta_limit = _usd(policy["pre_expiry"]["max_gross_delta_usd"])
    legs = []
    selected = [rows[i-1] for i in ranks]
    if len({r["expiry"] for r in selected}) != 1:
        raise ValueError("all candidates must share an expiry")
    sources = {run["run_id"]: run for run in runs}
    if pre_limit is not None and len({sources[r["options_run_id"]].get("valuation_clock") for r in selected}) != 1:
        raise ValueError("pre-expiry stress requires a common valuation clock")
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
        if row["structure"] not in {"DEBIT_CALL_VERTICAL", "DEBIT_PUT_VERTICAL"}:
            raise ValueError("unsupported vertical payoff")
        sign = 1 if row["structure"] == "DEBIT_CALL_VERTICAL" else -1
        legs.append((name, sign, Decimal(str(long["strike"])), Decimal(str(short["strike"])), mult, cost))
        outcomes = []
        for shock in shocks:
            terminal = Decimal(str(run["spot"])) * (10000 + shock) / 10000
            a, b = (max(Decimal(0), sign * (terminal - Decimal(str(leg["strike"])))) for leg in (long, short))
            outcomes.append(mult * (a - b) - cost)
        if pre_limit is not None:
            if long["multiplier"] != mult or short["multiplier"] != mult:
                raise ValueError("mismatched scenario contract multipliers")
            pnl_path, delta_path = reprice(run, long, short, cost, days, pairs)
            if delta_limit is not None or offset is not None:
                delta_groups.setdefault(name, []).append((len(units), delta_path))
            groups.setdefault(name, []).append((len(units), pnl_path))
        units.append((cost, Decimal(str(row["modeled_greeks"]["vega"])), outcomes))

    def total(weights, values):
        return sum((q * v for q, v in zip(weights, values, strict=True)), Decimal(0))

    grid = _expiry_grid(legs) if cap_loss is not None else {}
    delta_blocked = 0
    pre_blocked = 0
    blocked = 0
    best = None
    feasible = 0
    for counts in itertools.product(range(cap + 1), repeat=len(ranks)):
        debit = total(counts, (unit[0] for unit in units))
        if debit > budget:
            continue
        vega = total(counts, (unit[1] for unit in units))
        if abs(vega) > vega_cap:
            continue
        if cap_loss is not None and _expiry_floor(grid, counts)[0] < -cap_loss:
            blocked += 1
            continue
        if pre_limit is not None and adverse_marks(groups, counts, pairs)[0] < -pre_limit:
            pre_blocked += 1
            continue
        if delta_limit is not None and gross_delta(delta_groups, counts, pairs)[0] > delta_limit:
            delta_blocked += 1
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
    extra = {}
    if pre_limit is not None:
        floor, witness = adverse_marks(groups, counts, pairs)
        extra["pre_expiry"] = {
            "method": "INDEPENDENT_UNDERLYING_BSM_MARKS_V1", "days": days,
            "classification": "MODEL_ESTIMATE", "minimum_sampled_pnl_usd": str(floor),
            "loss_limit_usd": str(pre_limit), "additional_rejections": pre_blocked, "witness": witness,
            "per_unit": [{"structure_rank": ranks[i], "underlying_id": name,
                          "scenarios": [{"spot_bps": move, "iv_bps": shift, "pnl_usd": str(value)}
                                        for (move, shift), value in zip(pairs, path, strict=True)]}
                         for name in sorted(groups) for i, path in groups[name]],
            "scope": "ACT/365F elapsed days. Sticky-strike IV plus absolute shocks, unchanged rates and yields. "
                     "Independent worst sampled mark by underlying less crossed debit and entry fees. "
                     "No financing, liquidation quotes, early exercise or probability estimate."}
    if offset is not None:
        spots = {name: sources[identity]["spot"] for name, identity in symbols.items()}
        extra["offset_review"] = offset_review(delta_groups, counts, pairs, offset, spots, ranks)
    if delta_limit is not None:
        exposure, witness = gross_delta(delta_groups, counts, pairs)
        extra["shocked_delta"] = {
            "method": "INDEPENDENT_ABS_DOLLAR_DELTA_V1", "gross_delta_usd": str(exposure),
            "max_gross_delta_usd": str(delta_limit), "witness": witness,
            "additional_rejections": delta_blocked,
            "per_unit": [{"structure_rank": ranks[i], "underlying_id": name,
                          "scenarios": [{"spot_bps": move, "iv_bps": shift, "signed_delta_usd": str(value)}
                                        for (move, shift), value in zip(pairs, path, strict=True)]}
                         for name in sorted(delta_groups) for i, path in delta_groups[name]],
            "scope": "Modeled delta times shocked spot and multiplier. Net within each underlying, "
                     "then sum the largest absolute exposure per name. Sampled shocks only."}
    if cap_loss is not None:
        floor, witness = _expiry_floor(grid, counts)
        if floor > score[0] or floor < -debit:
            raise ValueError("expiry payoff envelope inconsistent with named shocks or debit")
        extra["expiry_stress"] = {
            "method": "INDEPENDENT_STRIKE_KNOTS_V1", "loss_limit_usd": str(cap_loss),
            "minimum_pnl_usd": str(floor), "maximum_loss_usd": str(max(Decimal(0), -floor)),
            "sample_optimism_usd": str(score[0] - floor), "additional_rejections": blocked, "witness": witness,
            "scope": "Independent nonnegative expiry spots. Flat above final strikes. Both legs fully established. "
                     "No protection against entry legging, early close or settlement failure."}
    return {**extra, "method": "BOUNDED_MAXIMIN_VERTICAL_GRID_V1", "expiry": selected[0]["expiry"],
            "selection": "SCENARIO_ONLY" if any(counts) else "ABSTAIN",
            "grid_size": (cap+1)**len(ranks), "feasible_combinations": feasible,
            "allocation": allocation, "debit_including_fees_usd": str(debit), "entry_fees_usd": str(sum(counts)*2*fee),
            "parallel_vega_usd_per_point": str(vega), "modeled_greeks_by_underlying": sensitivities,
            "worst_sampled_pnl_usd": str(score[0]), "loss_bound_at_expiry_usd": str(debit),
            "scenarios": [{"shock_bps": shock, "expiry_pnl_usd": str(value)} for shock, value in zip(shocks, pnl, strict=True)],
            "trading_approved": False, "orders_submitted": 0, "execution_probability": None,
            "scope": "Parallel expiry scenarios at admitted spots. Entry crosses both quotes and includes two leg fees. "
                     "European cash payoff only. No exit fees, financing, margin, liquidity or probability model."}
