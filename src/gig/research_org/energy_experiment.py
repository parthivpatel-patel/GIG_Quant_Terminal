"""Retrospective probability scores for changes in reported WTI managed-money positioning."""

from __future__ import annotations

import hashlib
import json
import math
from fractions import Fraction
from statistics import mean
from typing import Any

from gig.data.cftc_positions import MAX_BYTES
from gig.data.energy_positioning import FIXTURE, METADATA_SHA256, RAW_SHA256, load_energy_positions
from gig.research.bootstrap import stationary_bootstrap
from gig.research.experiment import config_hash

OBJECTIVE = "cftc-wti-managed-direction-v1"
HYPOTHESIS = "cftc-wti-managed-direction-2023-v1"
DATASET = "cftc-disaggregated-wti-2023"
METHOD = "purged-conditional-direction-brier"
QUESTION = "Does conditioning on the previous change improve the probability forecast of a rise in WTI managed-money net share?"
STARTS = (16, 28, 40)


def _scores(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # labels[j] compares reports j and j+1. A tie is a non-rise.
    levels = [
        Fraction(
            next(c["net"] for c in r["categories"] if c["id"] == "managed_money"),
            r["open_interest"],
        )
        for r in rows
    ]
    labels = [int(b > a) for a, b in zip(levels, levels[1:], strict=False)]
    scored = []
    for start in STARTS:
        # Both forecasts train on exactly the same targets, reports 2 through start-2.
        # Report start-1 is purged from fitting, but is available as a lag for start.
        train = list(zip(labels[: start - 3], labels[1 : start - 2], strict=True))
        for i in range(start, start + 12):
            previous, outcome = labels[i - 2 : i]
            matched = [v for k, v in train if k == previous]
            pred = (sum(matched) + 0.5) / (len(matched) + 1)
            base = (sum(v for _, v in train) + 0.5) / (len(train) + 1)
            scored.append(
                {
                    "report_id": rows[i]["report_id"],
                    "target_date": rows[i]["report_date"],
                    "feature_date": rows[i - 1]["report_date"],
                    "training_end": rows[start - 2]["report_date"],
                    "training_examples": len(train),
                    "matched_examples": len(matched),
                    "outcome_rise": outcome,
                    "probability": pred,
                    "baseline_probability": base,
                    "brier": (outcome - pred) ** 2,
                    "baseline_brier": (outcome - base) ** 2,
                }
            )
    return scored


def challenge(records: list[dict[str, Any]], original: bytes) -> dict[str, bool]:
    """Independently reconstruct the forecasts and Brier losses from official contract counts."""
    if hashlib.sha256(original).hexdigest() != RAW_SHA256 or len(records) != 36:
        return {"pinned_source_and_complete_holdout": False}
    raw = sorted(json.loads(original), key=lambda r: r["report_date_as_yyyy_mm_dd"])
    counts = [
        (
            int(r["m_money_positions_long_all"]) - int(r["m_money_positions_short_all"]),
            int(r["open_interest_all"]),
        )
        for r in raw
    ]

    def rise(i: int) -> int:
        now, prev = counts[i], counts[i - 1]
        return int(now[0] * prev[1] > prev[0] * now[1])

    clocks = scores = True
    for index, row in enumerate(records):
        i = 16 + index
        end = 14 + 12 * (index // 12)
        training = range(2, end + 1)
        same = [j for j in training if rise(j - 1) == rise(i - 1)]
        actual = rise(i)
        clocks &= (
            row["report_id"] == raw[i]["id"]
            and row["target_date"] == raw[i]["report_date_as_yyyy_mm_dd"][:10]
            and row["training_end"] == raw[end]["report_date_as_yyyy_mm_dd"][:10]
            and row["feature_date"] == raw[i - 1]["report_date_as_yyyy_mm_dd"][:10]
        )
        scores &= (
            row["outcome_rise"] == actual
            and row["matched_examples"] == len(same)
            and row["training_examples"] == len(training)
        )
        for indices, probability, loss in (
            (same, "probability", "brier"),
            (training, "baseline_probability", "baseline_brier"),
        ):
            p = Fraction(1 + 2 * sum(rise(j) for j in indices), 2 + 2 * len(indices))
            scores &= math.isclose(row[probability], float(p), rel_tol=1e-14) and math.isclose(
                row[loss], float((actual - p) ** 2), rel_tol=1e-14
            )
    return {
        "pinned_source_and_complete_holdout": True,
        "purged_report_clocks": clocks,
        "independent_rational_scores": scores,
    }


def run_energy_direction() -> tuple[str, dict[str, Any]]:
    source, rows = load_energy_positions()
    scored = _scores(rows)
    with FIXTURE.open("rb") as stream:
        checks = challenge(scored, stream.read(MAX_BYTES + 1))
    if not all(checks.values()):
        raise ValueError("independent WTI study reconstruction failed")
    differences = [r["brier"] - r["baseline_brier"] for r in scored]
    interval = stationary_bootstrap(differences, mean_block=4, replications=512, seed=921)[
        "mean_interval"
    ]
    metrics = {
        "score_name": "Brier loss for a rise in net share",
        "lower_score_is_better": True,
        "score_units": "squared probability error",
        "model_mean_score": mean(r["brier"] for r in scored),
        "baseline_mean_score": mean(r["baseline_brier"] for r in scored),
        "mean_paired_loss_difference": mean(differences),
        "bootstrap_interval_95": interval,
        "mean_probability": mean(r["probability"] for r in scored),
        "observed_rise_rate": mean(r["outcome_rise"] for r in scored),
        "validation_weeks": len(scored),
        "prediction_rows": scored,
    }
    config = {
        "hypothesis_id": HYPOTHESIS,
        "dataset": DATASET,
        "source_sha256": RAW_SHA256,
        "metadata_sha256": METADATA_SHA256,
        "method": METHOD,
        "version": 1,
        "fold_starts": list(STARTS),
        "fold_weeks": 12,
        "purge_weeks": 1,
        "prior_alpha_beta": [0.5, 0.5],
        "mean_block_weeks": 4,
        "bootstrap_seed": 921,
        "bootstrap_replications": 512,
    }
    verdict = (
        "NEGATIVE"
        if metrics["model_mean_score"] >= metrics["baseline_mean_score"]
        else "INCONCLUSIVE"
    )
    skeptic = {
        "checks": checks,
        "verdict": verdict,
        "reason": "Single retrospective contract-year. Historical release vintages and independent replication are unavailable.",
    }
    report = {
        "hypothesis_id": HYPOTHESIS,
        "question": QUESTION,
        "method": METHOD,
        "strategy": __name__,
        "configuration": config,
        "experiment_version": 1,
        "classification": "HISTORICAL",
        "n_obs": len(rows),
        "metrics": metrics,
        "skeptic": skeptic,
        "dataset": {
            "id": DATASET,
            "sha256": RAW_SHA256,
            "metadata_sha256": METADATA_SHA256,
            **{
                k: source[k]
                for k in (
                    "provider",
                    "source_url",
                    "acquired_at",
                    "attribution",
                    "license_url",
                    "contract_market_code",
                )
            },
        },
        "period": {"start": rows[0]["report_date"], "end": rows[-1]["report_date"]},
        "training_boundary": "Three expanding folds with a one-report purge. Forecast parameters stay fixed within each fold.",
        "definition": "A rise is a strictly positive weekly change in managed-money net contracts divided by total open interest.",
        "interpretation": f"Held-out conditional Brier loss {metrics['model_mean_score']:.6f} versus unconditional {metrics['baseline_mean_score']:.6f}.",
        "verdict": verdict,
        "evidence_class": verdict,
        "point_in_time_backtest_eligible": False,
        "historical_publication_time": "UNKNOWN",
        "allocation_eligibility": "UNAVAILABLE",
        "economic_claim": "NONE",
        "orders_submitted": 0,
        "models_promoted": 0,
        "total_return": None,
        "sharpe_after_cost": None,
        "independent_confirmation": False,
        "multiplicity_adjustment": "NONE_EXPLORATORY_SINGLE_CONTRACT_YEAR",
        "role_outputs": {
            "macro": {
                "state": "COMPLETED",
                "output": "Normalized 52 official managed-money observations.",
            },
            "quant": {
                "state": "COMPLETED",
                "output": "Compared conditional and unconditional probability forecasts.",
            },
            "skeptic": {"state": "COMPLETED", "output": skeptic},
            "risk": {"state": "COMPLETED", "output": "Historical trading eligibility unavailable."},
        },
        "reproduce": f"python -m gig.research_org --compute {HYPOTHESIS}",
    }
    report["result_hash"] = hashlib.sha256(
        json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    return config_hash(config), report
