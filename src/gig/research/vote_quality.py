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
