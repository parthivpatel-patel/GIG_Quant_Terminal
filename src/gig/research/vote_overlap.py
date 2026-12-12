"""Bounded selection of dissimilar prior cross-sectional rank votes."""

from __future__ import annotations

import hashlib
from itertools import combinations
from math import fsum, sqrt

from gig.research.model_pipeline import integer
from gig.service.serialization import dumps


def overlap_policy(value: dict) -> dict:
    if not isinstance(value, dict) or set(value) != {"min_dates", "max_mean_absolute_rank_bps"}:
        raise ValueError("an explicit overlap window and ceiling are required")
    return {
        "min_dates": integer(value["min_dates"], 5, 200, "min_dates"),
        "max_mean_absolute_rank_bps": integer(
            value["max_mean_absolute_rank_bps"], 0, 9999, "max_mean_absolute_rank_bps"
        ),
    }


def _centered(values):
    """Twice the midrank minus twice its cross-sectional mean, including ties."""
    ordered = sorted(values)
    ranks = {}
    for i, value in enumerate(ordered):
        if value not in ranks:
            ranks[value] = 2 * i + 1 - len(values)
        else:
            ranks[value] += 1
    return [ranks[v] for v in values]


def _measure(left, right, policy):
    scores = []
    for day in sorted(left.keys() & right.keys()):
        names = sorted(left[day].keys() & right[day].keys())
        if len(names) < 3:
            continue
        x, y = (_centered([history[day][key] for key in names]) for history in (left, right))
        norm = sum(v * v for v in x) * sum(v * v for v in y)
        if not norm:
            continue
        rho = sum(a * b for a, b in zip(x, y, strict=True)) / sqrt(norm)
        scores.append((day, names, x, y, abs(rho)))
    mean = fsum(s[-1] for s in scores) / len(scores) if len(scores) >= policy["min_dates"] else None
    state = (
        "UNKNOWN"
        if mean is None
        else "PASS"
        if mean <= policy["max_mean_absolute_rank_bps"] / 10000
        else "REJECT"
    )
    return {
        "state": state,
        "common_dates": len(scores),
        "mean_absolute_rank_correlation": mean,
        "evidence_sha256": hashlib.sha256(dumps(scores).encode()).hexdigest(),
    }


def select_votes(diagnostics, histories, budget):
    """Enumerate all subsets of up to eight nominated estimators, requiring every pair to pass."""
    if len(histories) != len(diagnostics) or not 1 <= len(histories) <= 8:
        raise ValueError("at most eight aligned vote histories required")
    policy = overlap_policy(budget["overlap"])
    eligible = sorted(
        (i for i, d in enumerate(diagnostics) if d["raw_adaptive_weight"] > 0),
        key=lambda i: diagnostics[i]["model"],
    )
    pairs, compatible = [], set()
    for a, b in combinations(eligible, 2):
        row = _measure(histories[a], histories[b], policy)
        pairs.append({"left": diagnostics[a]["model"], "right": diagnostics[b]["model"], **row})
        if row["state"] == "PASS":
            compatible.add((a, b))
    selected: tuple[int, ...] = ()
    for n in range(len(eligible), budget["min_active_models"] - 1, -1):
        if n * budget["max_model_weight_bps"] < 10000:
            break
        feasible = (
            subset
            for subset in combinations(eligible, n)
            if all(pair in compatible for pair in combinations(subset, 2))
        )
        selected = max(
            feasible,
            default=(),
            key=lambda s: fsum(diagnostics[i]["raw_adaptive_weight"] for i in s),
        )
        if selected:
            break
    for i, diagnostic in enumerate(diagnostics):
        diagnostic["pre_overlap_weight"] = diagnostic["raw_adaptive_weight"]
        if i not in selected:
            diagnostic["raw_adaptive_weight"] = 0.0
    return {
        "method": "PRIOR_MEAN_ABSOLUTE_SPEARMAN_V1",
        "pairs": pairs,
        "selected_models": [diagnostics[i]["model"] for i in selected],
        "state": "AVAILABLE" if selected else "ABSTAIN",
        "scope": "At least three shared names per date. Maximum compatible count, then prior IC weight, then name. "
        "Dissimilar historical ranks do not establish independent risk or profitable returns.",
    }
