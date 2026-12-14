"""Historical USD losses on frozen, comparable, simulated daily marks."""
from __future__ import annotations

from fractions import Fraction
from typing import Any


def compare_nav_windows(report: dict[str, Any], days: int, target: float) -> dict[str, Any]:
    """Compare endpoint loss to the same dollar target as the authored scenarios.

    Input comes from FundedRiskWorkspace.load, which checks each source, the
    current NAV and the contiguous daily clock. Never fill gaps or annualize.
    """
    history = report["historical_var_es"]
    snapshot = report["account_snapshot"]
    out = {"horizon_days": days, "breach_probability": None, "trading_approved": False,
           "scope": "SIMULATED_DAILY_NAV_ENDPOINTS_INCLUDING_PORTFOLIO_CHANGES"}
    if history["state"] != "AVAILABLE" or "risk_nav_rejections" not in snapshot:
        return {**out, "state": "UNAVAILABLE", "reason": history.get("reason", "LEGACY_NAV_ADMISSION"),
                "windows": None, "target_hits": None, "worst_loss_usd": None}
    samples = snapshot["risk_nav_samples"]
    if len(samples) != 21 or history["source_snapshot_ids"] != [s["snapshot_id"] for s in samples]:
        raise ValueError("daily loss evidence differs from saved history")
    nav = [Fraction(s["nav"]) for s in samples]
    losses = [max(Fraction(), nav[i] - nav[i+days]) for i in range(len(nav)-days)]
    threshold = Fraction(str(target))
    rows = []
    for start, loss in enumerate(losses):
        end = start+days
        # Recovery is only knowable at a sampled close at or after the endpoint.
        recovery = next((i for i in range(end, len(nav)) if nav[i] >= nav[start]), None)
        rows.append({"from_snapshot_id": samples[start]["snapshot_id"], "to_snapshot_id": samples[end]["snapshot_id"],
                     "from_as_of": samples[start]["as_of"], "to_as_of": samples[end]["as_of"],
                     "loss_usd": float(loss), "loss_usd_fraction": str(loss), "reaches_target": loss >= threshold,
                     "recovery_state": "NO_ENDPOINT_LOSS" if not loss else
                     "RECOVERED" if recovery is not None else "UNOBSERVED_BY_CUTOFF",
                     "days_after_end_to_recovery": recovery-end if loss and recovery is not None else None,
                     "recovery_snapshot_id": samples[recovery]["snapshot_id"] if loss and recovery is not None else None})
    worst = max(losses)
    return {**out, "state": "AVAILABLE", "windows": rows, "window_count": len(rows),
            "target_hits": sum(loss >= threshold for loss in losses),
            "worst_loss_usd": float(worst), "worst_periods": [row for row, loss in zip(rows, losses, strict=True)
                                                              if loss == worst and loss > 0],
            "overlap_possible": 1 < days < 20,
            "interpretation": "Endpoint losses only. Window counts do not estimate future probabilities."}
