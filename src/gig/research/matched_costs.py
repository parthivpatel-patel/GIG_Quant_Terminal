"""Matched counterfactuals for two scheduled fixed-unit books, including abstention."""
from __future__ import annotations

from fractions import Fraction

from gig.research.ensemble_validation import carry_policy
from gig.research.path_costs import cost_grid
from gig.research.regret import regret_mix


def compare_paths(left: dict, right: dict, *, review: bool = False) -> dict:
    """Compare per gross entry dollar, without turning a later comparison into a signal."""
    for key in ("decision_as_of", "dataset_id", "outcome_dataset_id", "as_of",
                "input_classification", "mark_method", "return_basis"):
        if left[key] != right[key]:
            raise ValueError("both outcomes must share all decision and scoring evidence")
    if left["mark_method"] != "FROZEN_RAW_ENTRY_V2":
        raise ValueError("fixed raw entry marks required")
    if left["tick_id"] == right["tick_id"]:
        raise ValueError("a second independent schedule decision is required")
    if left["barriers"]["horizon_bars"] != right["barriers"]["horizon_bars"]:
        raise ValueError("different observation horizons")
    costs = []
    grids = []
    for report in (left, right):
        table = report.get("cost_sensitivity")
        if not table:
            raise ValueError("both outcomes require cost sensitivity")
        grids.append(cost_grid([s["one_way_bps"] for s in table["scenarios"]]))
        costs.append(table)
    if grids[0] != grids[1]:
        raise ValueError("identical one-way cost grids required")
    details = [{"outcome_id": r["outcome_id"], "schedule_id": r["schedule_id"],
                "size_id": r["size_id"], "barriers": r["barriers"],
                "entry": c["total_entry"], "covered": c["covered_entry"], "state": c["state"]}
               for r, c in zip((left, right), costs, strict=True)]
    base = {"books": details, "scope": "SINGLE_MATCHED_DECISION_PER_GROSS_ENTRY",
            "observed_execution_costs": False, "funding_and_borrow_modeled": False,
            "decision_as_of": left["decision_as_of"], "outcome_dataset_id": left["outcome_dataset_id"],
            "break_even_difference_bps": None, "scenarios": []}
    if any(c.get("funding_and_borrow_modeled") or "carry" in c for c in costs):
        if not all(c.get("funding_and_borrow_modeled") is True and
                   c.get("carry", {}).get("method") == "ACT_365F_FIXED_ENTRY_V1" for c in costs):
            raise ValueError("matching funding and borrow conventions required")
        policies = [carry_policy(c["carry"]["assumptions"]) for c in costs]
        if policies[0] != policies[1]:
            raise ValueError("matching funding and borrow assumptions required")
        base.update(funding_and_borrow_modeled=True, carry_assumptions=policies[0])
        for detail, c in zip(details, costs, strict=True):
            detail["holding_cost"] = c["carry"]["total"]
    if any(c["state"] != "AVAILABLE" for c in costs):
        return {**base, "state": "UNAVAILABLE", "reason": "INCOMPLETE_EXIT_PATHS"}
    rates = []
    for cost in costs:
        entry = Fraction(cost["total_entry"])
        if entry <= 0 or entry != Fraction(cost["covered_entry"]):
            raise ValueError("complete positive gross entry required")
        charge = Fraction(cost["carry"]["exact_total"]) if "carry" in cost else Fraction()
        if charge < 0:
            raise ValueError("negative holding cost")
        rates.append(((Fraction(cost["gross_change"]) - charge) / entry, Fraction(cost["turnover"]) / entry))
    if review:
        base["regret_review"] = regret_mix(rates, grids[0])
    gross_gap = rates[0][0] - rates[1][0]
    turnover_gap = rates[0][1] - rates[1][1]
    crossover = 10000 * gross_gap / turnover_gap if turnover_gap else None
    scenarios = []
    for bps in grids[0]:
        a, b = [g - t * bps / 10000 for g, t in rates]
        scenarios.append({"one_way_bps": bps, "left_net": float(a), "right_net": float(b),
                          "left_minus_right": float(a-b),
                          "best_after_cost": "FLAT" if max(a, b) <= 0 else
                          "TIE" if a == b else "LEFT" if a > b else "RIGHT"})
    return {**base, "state": "AVAILABLE", "scenarios": scenarios,
            "break_even_difference_bps": float(crossover) if crossover is not None
            and grids[0][0] <= crossover <= grids[0][-1] else None}
