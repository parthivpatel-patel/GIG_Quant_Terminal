"""Single-estimator omission sensitivity on a fixed common cross-section."""
from fractions import Fraction


def _leaders(totals):
    top, bottom = max(totals.values()), min(totals.values())
    high = [s for s, score in totals.items() if score == top]
    low = [s for s, score in totals.items() if score == bottom]
    if top == bottom or len(high) != 1 or len(low) != 1:
        return None
    return {"highest": high[0], "lowest": low[0]}


def deletion_review(active, ranks, baseline):
    """Keep names fixed and renormalize surviving weights without refitting."""
    report = {"method": "FIXED_PANEL_SINGLE_VOTE_DELETION_V1", "state": "UNKNOWN",
              "reason": "NEED_TWO_ACTIVE_MODELS_AND_TWO_NAMES", "baseline": None,
              "cases": [], "usable_for_trading": False, "trading_approved": False,
              "scope": "Latest common ranks only. No refit, missing-model substitution or predictive confidence."}
    if len(active) < 2 or len(baseline) < 2:
        return report
    if len(active) > 8 or len({r["run_id"] for r in active}) != len(active):
        raise ValueError("distinct bounded active votes required")
    if len(ranks) != len(active) or any(panel.keys() != baseline.keys() for panel in ranks):
        raise ValueError("fixed common cross-section required")
    weights = [Fraction(str(r["adaptive_weight"])) for r in active]
    if any(not 0 < w <= 1 for w in weights):
        raise ValueError("positive finite vote weights required")
    mass = sum(weights)
    total = {key: sum(panel[key]*w for panel, w in zip(ranks, weights, strict=True)) for key in baseline}
    leaders = _leaders(total)
    if leaders is None or leaders != _leaders(baseline):
        return {**report, "reason": "NO_UNIQUE_STABLE_BASELINE"}
    cases = []
    for model, panel, weight in zip(active, ranks, weights, strict=True):
        scores = {key: (value-weight*panel[key])/(mass-weight) for key, value in total.items()}
        pair = _leaders(scores)
        shift = max(abs(scores[k]-total[k]/mass) for k in baseline)
        cases.append({"omitted_run_id": model["run_id"], "model": model["model"], "leaders": pair,
                      "preserved": leaders == pair, "max_score_shift": float(shift), "shift_fraction": str(shift)})
    passed = all(case["preserved"] for case in cases)
    return {**report, "baseline": leaders, "cases": cases, "state": "PASS" if passed else "ABSTAIN",
            "reason": None if passed else "LEADER_CHANGED_OR_TIED"}
