"""Joint prior out-of-sample evidence for the active vote, before order preparation."""
from __future__ import annotations

import math
from fractions import Fraction
from typing import Any


def vote_quality(signal: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    """The same run must pass every requested test for its weight to count."""
    limits = {key: policy[key] for key in ("min_ic_ir", "min_ic_half_life_steps") if policy.get(key) is not None}
    required = policy["min_qualified_weight_bps"]
    if not limits or type(required) is not int or not 1 <= required <= 10000:
        raise ValueError("invalid joint vote limits")
    rows = []
    total = passed = Fraction()
    unknown = False
    for row in signal["diagnostics"]:
        weight = row["adaptive_weight"]
        if type(weight) not in (int, float) or not math.isfinite(weight) or not 0 <= weight <= 1:
            raise ValueError("invalid active vote weight")
        if not weight:
            continue
        w = Fraction(str(weight))
        total += w
        half = row.get("ic_half_life") or {}
        observed = {"min_ic_ir": (row.get("ic_ir_state"), row.get("ic_ir")),
                    "min_ic_half_life_steps": (half.get("state"), half.get("half_life_steps"))}
        failed, missing = [], []
        evidence = {}
        for key, limit in limits.items():
            state, value = observed[key]
            if state != "AVAILABLE" or type(value) not in (int, float) or not math.isfinite(value):
                missing.append(key)
                unknown = True
            else:
                evidence[key] = value
                if value < limit:
                    failed.append(key)
        if not failed and not missing:
            passed += w
        rows.append({"run_id": row["run_id"], "model": row["model"], "weight": weight,
                     "observed": evidence, "failed": failed, "unknown": missing})
    share = passed / total if total and not unknown else None
    return {"signal_id": signal["signal_id"], "limits": limits, "min_qualified_weight_bps": required,
            "state": "UNKNOWN" if share is None else "PASS" if share*10000 >= required else "BREACH",
            "qualified_share": float(share) if share is not None else None,
            "qualified_fraction": str(share) if share is not None else None, "active": rows,
            "method": "JOINT_PER_ACTIVE_RUN_NORMALIZED_WEIGHT_V1", "trading_approved": False}


def vote_rotation(frozen, diagnostics, weights, cap):
    """Total variation from the held-out allocation to today's proposed vote."""
    report = {"method": "NORMALIZED_RUN_WEIGHT_TV_V1", "max_rotation_bps": cap,
              "state": "UNKNOWN", "rotation": None, "rotation_fraction": None, "changes": [],
              "scope": "Estimator weight change only. No portfolio turnover or economic validation."}
    if not frozen or not any(weights):
        return report
    past = {d["run_id"]: d["adaptive_weight"] for d in frozen}
    current = {d["run_id"]: w for d, w in zip(diagnostics, weights, strict=True)}
    if set(past) != set(current) or len(past) != len(frozen) or len(current) != len(diagnostics):
        raise ValueError("distinct matched model runs required")
    for vector in (past, current):
        if any(type(w) not in (float, int) or not math.isfinite(w) or not 0 <= w <= 1 for w in vector.values()):
            raise ValueError("invalid model weight")
        total = sum((Fraction(str(w)) for w in vector.values()), Fraction())
        if not math.isclose(float(total), 1., abs_tol=1e-12, rel_tol=0):
            raise ValueError("incomplete vote vector")
        for key in vector:
            vector[key] = Fraction(str(vector[key])) / total
    distance = sum((abs(past[k]-current[k]) for k in past), Fraction())/2
    return {**report, "state": "PASS" if distance*10000 <= cap else "ABSTAIN",
            "rotation": float(distance), "rotation_fraction": str(distance),
            "changes": [{"run_id": k, "frozen": float(past[k]), "proposed": float(current[k]),
                         "change": float(current[k]-past[k])} for k in sorted(past)]}
