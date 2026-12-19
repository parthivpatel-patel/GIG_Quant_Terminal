"""Retrospective matched exits at later bar closes, without manufacturing fills."""
from __future__ import annotations

from fractions import Fraction

from gig.research.path_costs import holding_charge
from gig.research.regret import execution_regret
from gig.timestamps import aware_timestamp


def _reprice(outcome, capacity, policy):
    paths = {row["instrument_id"]: row for row in outcome["rows"]}
    if (len(paths) != len(outcome["rows"]) or not paths
            or capacity["outcome_id"] != outcome["outcome_id"]):
        raise ValueError("delay review differs from the scored decision")
    decision = aware_timestamp(outcome["decision_as_of"])
    cutoff = aware_timestamp(outcome["as_of"])
    entry = gross = turnover = carry = shortfall = Fraction()
    for row in capacity["rows"]:
        path = paths.pop(row["instrument_id"], None)
        if not path or path["side"] not in ("buy", "sell") or row["delay"]["state"] != "COMPLETE":
            raise ValueError("complete distinct exit paths required")
        direction = 1 if path["side"] == "buy" else -1
        opening, mark = Fraction(path["entry_mark"]), Fraction(path["exit_mark"])
        previous = aware_timestamp(path["last_observed_at"])
        if previous != aware_timestamp(row["trigger"]) or previous <= decision or min(opening, mark) <= 0:
            raise ValueError("invalid trigger or opening mark")
        remaining = Fraction(row["units"])
        if remaining <= 0:
            raise ValueError("positive size required")
        for item in row["delay"]["slices"]:
            event = aware_timestamp(item["event_at"])
            known = aware_timestamp(item["known_at"])
            end = aware_timestamp(item["decision"])
            if not previous < event <= known <= end <= cutoff:
                raise ValueError("exit slice outside its admissible window")
            previous = end
            n, price = Fraction(item["applied_units"]), Fraction(item["close"])
            if n < 0 or n != min(remaining, Fraction(item["capacity_units"])) or price <= 0:
                raise ValueError("invalid exit slice")
            remaining -= n
            entry += n * opening
            gross += n * (price - opening) * direction
            turnover += n * (price + opening)
            shortfall += n * (mark - price) * direction
            if policy is not None:
                carry += holding_charge(policy, path["side"], n * opening, end.value - decision.value)
        if remaining:
            raise ValueError("unpriced residual units")
    costs = outcome["cost_sensitivity"]
    if (paths or entry != Fraction(costs["total_entry"]) or gross + shortfall != Fraction(costs["gross_change"])
            or shortfall != Fraction(capacity["delay_review"]["shortfall_usd_fraction"])):
        raise ValueError("delayed cash flows do not reconcile with trigger evidence")
    original = Fraction(costs["carry"]["exact_total"]) if policy is not None else Fraction()
    if carry < original:
        raise ValueError("holding charge decreased after delay")
    detail = {"outcome_id": outcome["outcome_id"], "entry_usd": str(entry), "gross_change_usd": str(gross),
              "turnover_usd": str(turnover), "holding_cost_usd": str(carry) if policy is not None else None,
              "extra_carry_usd": float(carry-original) if policy is not None else None,
              "turnover_change_usd": float(turnover-Fraction(costs["turnover"]))}
    return detail, ((gross-carry)/entry, turnover/entry)


def delayed_comparison(outcomes, comparison, *, timing_review=False):
    """Score each matched book separately. Missing coverage withholds the entire comparison."""
    body = {"method": "SLICED_CLOSE_COSTS_V1", "state": "UNAVAILABLE", "scenarios": [], "books": [],
            "execution_observed": False, "trading_approved": False,
            "scope": "Independent later-close proxies. Entry plus sliced exit costs. No quotes, impact or fills."}
    if comparison["state"] != "AVAILABLE":
        return {**body, "reason": comparison["reason"]}
    policy = comparison.get("carry_assumptions")
    rates = []
    for outcome, review in zip(outcomes, comparison["exit_capacity"], strict=True):
        if review["state"] != "WITHIN_LIMIT" or review["delay_review"]["shortfall_usd_fraction"] is None:
            return {**body, "books": [], "reason": "DELAY_COVERAGE_UNKNOWN"}
        evidence, rate = _reprice(outcome, review, policy)
        body["books"].append(evidence)
        rates.append(rate)
    for row in comparison["scenarios"]:
        bps = row["one_way_bps"]
        a, b = [gross-cost*bps/10000 for gross, cost in rates]
        winner = "FLAT" if max(a, b) <= 0 else "TIE" if a == b else "LEFT" if a > b else "RIGHT"
        body["scenarios"].append({"one_way_bps": bps, "left_net": float(a), "right_net": float(b),
                                  "left_exact": str(a), "right_exact": str(b), "best_after_delay": winner,
                                  "best_at_trigger": row["best_after_cost"],
                                  "ranking_changed": winner != row["best_after_cost"]})
    if timing_review:
        original = []
        for outcome in outcomes:
            cost = outcome["cost_sensitivity"]
            charge = Fraction(cost["carry"]["exact_total"]) if policy is not None else Fraction()
            entry = Fraction(cost["total_entry"])
            original.append(((Fraction(cost["gross_change"])-charge)/entry, Fraction(cost["turnover"])/entry))
        body["timing_review"] = execution_regret(original, rates, [s["one_way_bps"] for s in body["scenarios"]])
    return {**body, "state": "AVAILABLE", "carry_modeled": policy is not None}
