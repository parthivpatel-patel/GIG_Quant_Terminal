"""Retrospective diagnostic of reported CFTC asset-manager long positioning."""
from __future__ import annotations

import hashlib
import json
import math
import statistics
from fractions import Fraction
from typing import Any

from gig.data.cftc_positions import SP500_EMINI, canonical_date
from gig.data.equity_positioning import (
    DATASET_ID,
    PROVENANCE_SHA256,
    RAW_SHA256,
    load_equity_positions,
)
from gig.research.bootstrap import stationary_bootstrap
from gig.research.experiment import config_hash

OBJECTIVE_ID = "cftc-emini-asset-manager-long-share-v1"
HYPOTHESIS_ID = "cftc-emini-asset-manager-long-share-2023-v1"
METHOD = "purged-long-share-persistence-mae"
QUESTION = "Does last week's asset-manager long share of E-mini S&P 500 open interest beat a purged training-median forecast?"
WINDOWS = ((16, 28), (28, 40), (40, 52))
SEED = 274
REPLICATIONS = 512
MEAN_BLOCK = 4


def _levels(rows: list[dict[str, Any]]) -> list[float]:
    if len(rows) != 52:
        raise ValueError("complete 52-week positioning sample required")
    levels = []
    for week, row in enumerate(rows, start=1):
        observed = canonical_date(row["report_date"])
        category = [c for c in row["categories"] if c["id"] == "asset_manager"]
        oi = row["open_interest"]
        if (observed.isocalendar()[:2] != (2023, week) or row["report_week"] != week
                or row["report_id"] != observed.strftime("%y%m%d") + SP500_EMINI.code + "F"
                or len(category) != 1 or type(oi) is not int or oi <= 0):
            raise ValueError("unique sequential CFTC contract reports and positive open interest required")
        count = category[0]["long"]
        if type(count) is not int or not 0 <= count <= oi:
            raise ValueError("bounded asset-manager long count required")
        levels.append(count / oi)
    return levels


def evaluate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    levels = _levels(rows)
    forecasts = []
    for fold, (start, end) in enumerate(WINDOWS, start=1):
        baseline = statistics.median(levels[:start - 1])
        for i in range(start, end):
            target, previous = levels[i], levels[i - 1]
            forecasts.append({
                "fold": fold, "report_id": rows[i]["report_id"], "target_date": rows[i]["report_date"],
                "feature_date": rows[i - 1]["report_date"], "training_end": rows[start - 2]["report_date"],
                "training_weeks": start - 1, "actual": target, "prediction": previous, "baseline_prediction": baseline,
                "model_score": abs(target - previous), "baseline_score": abs(target - baseline),
            })
    differences = [r["model_score"] - r["baseline_score"] for r in forecasts]
    interval = None
    if min(differences) != max(differences):
        interval = stationary_bootstrap(differences, mean_block=MEAN_BLOCK,
                                        replications=REPLICATIONS, seed=SEED)["mean_interval"]
    return {"score_name": "Mean absolute error of asset-manager long share",
            "score_units": "fraction of reported open interest", "lower_score_is_better": True,
            "model_mean_score": statistics.mean(r["model_score"] for r in forecasts),
            "baseline_mean_score": statistics.mean(r["baseline_score"] for r in forecasts),
            "mean_paired_loss_difference": statistics.mean(differences),
            "bootstrap_interval_95": interval, "interval_state": "AVAILABLE" if interval else "UNAVAILABLE_CONSTANT_LOSS_DIFFERENCE",
            "uncertainty_method": "Paired weekly stationary block bootstrap; assumes approximate stationarity of loss differences.",
            "validation_weeks": len(forecasts), "prediction_rows": forecasts}


def challenge(rows: list[dict[str, Any]], metrics: dict[str, Any]) -> dict[str, Any]:
    """Reconstruct the point forecasts and scores with exact rational arithmetic."""
    levels = [Fraction(next(c["long"] for c in row["categories"] if c["id"] == "asset_manager"),
                       row["open_interest"]) for row in rows]
    records = metrics.get("prediction_rows", [])
    checks = {"complete_panel": len(records) == 36, "purged_report_ids_and_clocks": True,
              "rational_forecasts_and_losses": True, "aggregate_scores": True}
    model_losses: list[Fraction] = []
    median_losses: list[Fraction] = []

    def agrees(value: Any, exact: Fraction) -> bool:
        return type(value) in (int, float) and math.isclose(value, float(exact), rel_tol=1e-12, abs_tol=1e-15)

    for offset, record in enumerate(records[:36]):
        target = offset + 16
        first = 16 + 12 * (offset // 12)
        training = sorted(levels[:first - 1])
        middle = len(training) // 2
        baseline = (training[(len(training) - 1) // 2] + training[middle]) / 2
        actual, prediction = levels[target], levels[target - 1]
        model_losses.append(abs(actual - prediction))
        median_losses.append(abs(actual - baseline))
        checks["purged_report_ids_and_clocks"] &= (
            record.get("fold") == offset // 12 + 1 and record.get("training_weeks") == len(training)
            and record.get("training_end") == rows[first - 2]["report_date"]
            and record.get("feature_date") == rows[target - 1]["report_date"]
            and record.get("target_date") == rows[target]["report_date"]
            and record.get("report_id") == rows[target]["report_id"]
            and rows[first - 2]["report_date"] < rows[target - 1]["report_date"] < rows[target]["report_date"])
        checks["rational_forecasts_and_losses"] &= all(
            agrees(record.get(key), value) for key, value in
            (("actual", actual), ("prediction", prediction), ("baseline_prediction", baseline),
             ("model_score", model_losses[-1]), ("baseline_score", median_losses[-1])))
    if model_losses:
        model_mean = sum(model_losses, Fraction(0)) / len(model_losses)
        median_mean = sum(median_losses, Fraction(0)) / len(median_losses)
        checks["aggregate_scores"] = all(
            agrees(metrics.get(key), value) for key, value in
            (("model_mean_score", model_mean), ("baseline_mean_score", median_mean),
             ("mean_paired_loss_difference", model_mean - median_mean)))
    else:
        checks["aggregate_scores"] = False
    return {"checks": checks, "verdict": "INCONCLUSIVE" if all(checks.values()) else "REJECTED_NUMERICAL_OR_TEMPORAL_INTEGRITY",
            "review_independence": "Separate rational-number score and reporting-clock reconstruction using the same official observations.",
            "reason": "One archived contract-year; historical publication vintages and independent replication unavailable."}


def run_positioning() -> tuple[str, dict[str, Any]]:
    source, rows = load_equity_positions()
    metrics = evaluate(rows)
    skeptic = challenge(rows, metrics)
    config = {"hypothesis_id": HYPOTHESIS_ID, "dataset": DATASET_ID, "contract_market_code": SP500_EMINI.code,
              "source_sha256": RAW_SHA256, "metadata_sha256": PROVENANCE_SHA256, "method": METHOD, "method_version": 1,
              "folds": [list(window) for window in WINDOWS], "purge_weeks": 1, "bootstrap_seed": SEED,
              "bootstrap_replications": REPLICATIONS, "mean_block_weeks": MEAN_BLOCK}
    report = {
        "hypothesis_id": HYPOTHESIS_ID, "question": QUESTION, "method": METHOD, "strategy": __name__,
        "configuration": config, "experiment_version": 1, "classification": "HISTORICAL", "n_obs": len(rows),
        "dataset": {"id": DATASET_ID, "sha256": RAW_SHA256, "metadata_sha256": PROVENANCE_SHA256,
                    **{k: source[k] for k in ("provider", "contract_market_code", "market", "dataset_name", "source_url",
                                             "license_url", "attribution", "redistribution", "acquired_at")}},
        "period": {"start": rows[0]["report_date"], "end": rows[-1]["report_date"]},
        "training_boundary": "Three expanding chronological folds. One reporting week is excluded between training and validation.",
        "definition": "Reported asset-manager long contracts divided by total open interest. Spreading contracts are separately reported and excluded from the numerator.",
        "metrics": metrics, "skeptic": skeptic, "verdict": skeptic["verdict"], "evidence_class": skeptic["verdict"],
        "interpretation": f"Held-out positioning MAE {metrics['model_mean_score']:.6f} versus training-median MAE {metrics['baseline_mean_score']:.6f}.",
        "historical_publication_time": "UNKNOWN", "revision_knowledge_time": "UNKNOWN",
        "point_in_time_backtest_eligible": False, "allocation_eligibility": "UNAVAILABLE", "economic_claim": "NONE",
        "design_status": "EXPLORATORY_SINGLE_CONTRACT_YEAR", "freshness": "STALE_FOR_CURRENT_MARKETS",
        "independent_confirmation": False, "models_promoted": 0, "orders_submitted": 0, "total_return": None,
        "sharpe_after_cost": None, "multiplicity_adjustment": "NONE_EXPLORATORY_SINGLE_DIAGNOSTIC",
        "role_outputs": {
            "macro": {"state": "COMPLETED", "output": "Computed weekly reported asset-manager long/open-interest ratios."},
            "quant": {"state": "COMPLETED", "output": "Compared lagged positioning with purged training-only medians."},
            "skeptic": {"state": "COMPLETED", "output": skeptic},
            "risk": {"state": "COMPLETED", "output": "Allocation remains ineligible without historical information vintages and return observations."}},
        "reproduce": f"python -m gig.research_org --compute {HYPOTHESIS_ID}"}
    report["result_hash"] = hashlib.sha256(json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return config_hash(config), report
