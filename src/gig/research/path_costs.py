"""Turnover sensitivity on completed, fixed-unit research paths."""
from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext


def cost_grid(values):
    if (not isinstance(values, list) or not 1 <= len(values) <= 12
            or any(type(v) is not int or not 0 <= v <= 1000 for v in values)
            or values != sorted(set(values))):
        raise ValueError("one to twelve increasing integer cost levels in 0..1000 bps required")
    return list(values)


def path_costs(book, evaluation, grid):
    """Apply one-way bps to both entry value and the unsigned exit value."""
    if (evaluation["size_id"] != book["size_id"] or evaluation["dataset_id"] != book["dataset_id"]
            or evaluation["return_basis"] != "SIGNED_FIXED_UNITS_FROM_ENTRY_CLOSE_EXCLUDING_COSTS"):
        raise ValueError("path costs require the original fixed-unit book")
    holdings = {r["instrument_id"]: r for r in book["rows"]}
    if len(holdings) != len(book["rows"]) or len(holdings) != len(evaluation["rows"]):
        raise ValueError("one outcome per sized instrument required")
    with localcontext(Context(prec=64, rounding=ROUND_HALF_EVEN)):
        total = covered = gross = turnover = Decimal(0)
        paths = []
        for row in evaluation["rows"]:
            position = holdings.pop(row["instrument_id"], None)
            if not position or position["side"] != row["side"] or row["side"] not in ("buy", "sell"):
                raise ValueError("exit evidence differs from saved position")
            entry = Decimal(position["quantity"])*Decimal(position["reference_price"])
            if not entry.is_finite() or entry <= 0:
                raise ValueError("positive sized entry value required")
            total += entry
            if row["outcome"] in ("PARTIAL_PATH", "NO_FORWARD_PATH"):
                continue
            if row["outcome"] not in ("STOP_LOSS", "TAKE_PROFIT", "HORIZON") or row["path_return"] is None:
                raise ValueError("completed path evidence required")
            performance = Decimal(str(row["path_return"]))
            pnl = entry*performance
            terminal = entry+pnl if row["side"] == "buy" else entry-pnl
            if not terminal.is_finite() or terminal < 0:
                raise ValueError("invalid implied terminal value")
            if evaluation.get("mark_method") == "FROZEN_RAW_ENTRY_V2":
                if row["entry_mark"] != position["reference_price"]:
                    raise ValueError("exit evidence entry mark differs from sized book")
                terminal = Decimal(position["quantity"]) * Decimal(row["exit_mark"])
                if not terminal.is_finite() or terminal <= 0:
                    raise ValueError("positive raw exit value required")
                pnl = (terminal - entry) * (1 if row["side"] == "buy" else -1)
                if float(pnl / entry) != float(performance):
                    raise ValueError("exit return differs from raw marks")
            turnover += entry+terminal
            gross += pnl
            covered += entry
            paths.append({"instrument_id": row["instrument_id"], "side": row["side"],
                          "entry_value": str(entry), "implied_exit_value": str(terminal), "gross_change": str(pnl)})
        scenarios = []
        for bps in cost_grid(grid):
            cost = turnover*bps/10000
            scenarios.append({"one_way_bps": bps, "modeled_cost": str(cost) if covered else None,
                              "net_change": str(gross-cost) if covered else None,
                              "net_return_on_covered_entry": str((gross-cost)/covered) if covered else None})
        return {"version": "fixed-unit-path-cost-v1", "state": "UNAVAILABLE" if not covered else
                "AVAILABLE" if covered == total else "PARTIAL",
                "covered_entry": str(covered), "total_entry": str(total), "paths": paths,
                "gross_change": str(gross) if covered else None, "turnover": str(turnover) if covered else None,
                "break_even_one_way_bps": str(gross*10000/turnover) if gross >= 0 and turnover else None,
                "scenarios": scenarios, "scope": "MODELED_ON_COMPLETED_PATHS_ONLY",
                "funding_and_borrow_modeled": False, "executed_costs_observed": False}
