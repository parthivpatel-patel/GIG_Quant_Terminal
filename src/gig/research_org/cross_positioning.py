"""Retrospective report-order study. No historical release clock or trading use."""
from __future__ import annotations

import hashlib
import itertools
import json
from fractions import Fraction
from math import isfinite
from statistics import mean

from gig.artifacts import read_pinned_bytes
from gig.data import energy_positioning as oil
from gig.data import equity_positioning as equity
from gig.data.cftc_positions import MAX_BYTES
from gig.research.bootstrap import stationary_bootstrap
from gig.research.experiment import config_hash

OBJECTIVE = "cftc-cross-positioning-v1"
HYPOTHESIS = "cftc-emini-wti-report-direction-2023-v1"
DATASET = "cftc-emini-wti-aligned-reports-2023"
METHOD = "cross-market-conditional-brier"
QUESTION = "Does the previous E-mini leveraged-money net-share change improve the WTI managed-money direction score?"
FOLDS = (16, 28, 40)


def _inputs():
    left, x = equity.load_equity_positions()
    right, y = oil.load_energy_positions()
    dates = [r["report_date"] for r in x]
    if len(dates) != 52 or dates != sorted(set(dates)) or dates != [r["report_date"] for r in y]:
        raise ValueError("paired CFTC dates differ")
    keys = ("provider", "source_url", "license_url", "attribution", "contract_market_code", "acquired_at", "raw_sha256")
    sources = [{k: m[k] for k in keys} for m in (left, right)]
    identity = hashlib.sha256(json.dumps(sources, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return sources, identity, x, y


def readiness():
    try:
        sources, identity, x, _ = _inputs()
    except (ValueError, TypeError, OSError, KeyError):
        return {"dataset_id": DATASET, "state": "UNAVAILABLE", "reason": "Both verified CFTC archives are required.",
                "sha256": None}
    return {"dataset_id": DATASET, "state": "AVAILABLE", "reason": "Aligned CFTC report dates only.",
            "sha256": identity, "provider": "CFTC", "sources": sources, "observation_count": len(x),
            "publication_time": "UNKNOWN", "revision_knowledge_time": "UNKNOWN",
            "point_in_time_backtest_eligible": False, "funded_allocation_eligible": False}


def _changes(rows, category):
    ratios = [Fraction(next(v["net"] for v in r["categories"] if v["id"] == category), r["open_interest"]) for r in rows]
    return [int(b > a) for a, b in zip(ratios, ratios[1:], strict=False)]


def _scores(x, y):
    driver = _changes(x, "leveraged_money")
    outcome = _changes(y, "managed_money")
    scored = []
    for start in FOLDS:
        # Target report t uses only the driver change ending at t-1. Purge t=start-1 from fitting.
        training = [(driver[t-2], outcome[t-1]) for t in range(2, start-1)]
        base = (sum(v for _, v in training) + .5) / (len(training) + 1)
        for t in range(start, start + 12):
            feature = driver[t-2]
            matched = [v for key, v in training if key == feature]
            forecast = (sum(matched) + .5) / (len(matched) + 1)
            label = outcome[t-1]
            scored.append({"feature_date": x[t-1]["report_date"], "target_date": y[t]["report_date"],
                           "feature_report_id": x[t-1]["report_id"], "target_report_id": y[t]["report_id"],
                           "training_end": y[start-2]["report_date"], "matches": len(matched),
                           "driver_rise": feature, "outcome_rise": label, "probability": forecast,
                           "baseline_probability": base, "brier": (forecast-label)**2,
                           "baseline_brier": (base-label)**2})
    return scored


def _raw(source, prefix, suffix):
    rows = json.loads(read_pinned_bytes(source.FIXTURE, MAX_BYTES, source.RAW_SHA256))
    rows.sort(key=lambda r: r["report_date_as_yyyy_mm_dd"])
    levels = [(int(r[prefix + "_long" + suffix])-int(r[prefix + "_short" + suffix]), int(r["open_interest_all"]))
              for r in rows]
    directions = {i: int(levels[i][0]*levels[i-1][1] > levels[i-1][0]*levels[i][1]) for i in range(1, len(rows))}
    return rows, directions


def challenge(scored):
    """Rebuild labels from original provider fields with integer cross-products and rational counts."""
    x, sign = _raw(equity, "lev_money_positions", "")
    y, target = _raw(oil, "m_money_positions", "_all")
    if not isinstance(scored, list) or len(scored) != 36:
        return False
    for i, row in enumerate(scored, 16):
        if (not isinstance(row, dict) or set(row) != {"feature_report_id", "target_report_id", "feature_date",
                "target_date", "training_end", "driver_rise", "outcome_rise", "matches", "probability",
                "baseline_probability", "brier", "baseline_brier"}
                or any(type(row[key]) is not int for key in ("driver_rise", "outcome_rise", "matches"))):
            return False
        last = 14 + 12*((i-16)//12)
        past = list(range(2, last+1))
        selected = [j for j in past if sign[j-1] == sign[i-1]]
        if (row["feature_report_id"] != x[i-1]["id"] or row["target_report_id"] != y[i]["id"]
                or row["feature_date"] != x[i-1]["report_date_as_yyyy_mm_dd"][:10]
                or row["target_date"] != y[i]["report_date_as_yyyy_mm_dd"][:10]
                or row["training_end"] != y[last]["report_date_as_yyyy_mm_dd"][:10]
                or row["driver_rise"] != sign[i-1] or row["outcome_rise"] != target[i]
                or row["matches"] != len(selected)):
            return False
        for group, key in ((past, "baseline_"), (selected, "")):
            p = Fraction(1 + 2*sum(target[j] for j in group), 2 + 2*len(group))
            if (type(row[key+"probability"]) is not float or type(row[key+"brier"]) is not float
                    or row[key+"probability"] != float(p) or not isfinite(row[key+"brier"])
                    or row[key+"brier"] != (float(p)-target[i])**2
                    or abs(row[key+"brier"] - float((p-target[i])**2)) > 1e-15):
                return False
    return True


def run_cross_positioning():
    sources, identity, x, y = _inputs()
    scored = _scores(x, y)
    if not challenge(scored):
        raise ValueError("paired CFTC reconstruction failed")
    return _report(sources, identity, x, scored)


def verify_result(digest, report):
    """Recheck the persisted candidate without refitting or trusting reported aggregates."""
    try:
        scored = report["metrics"]["prediction_rows"]
        if not challenge(scored):
            return False
        sources, identity, x, _ = _inputs()
        key, expected = _report(sources, identity, x, scored)
        return digest == key and expected == report
    except (KeyError, TypeError, ValueError, OSError, OverflowError):
        return False


def _report(sources, identity, x, scored):
    differences = [r["brier"] - r["baseline_brier"] for r in scored]
    interval = stationary_bootstrap(differences, mean_block=4, replications=512, seed=922)["mean_interval"]
    blocks = [sum(differences[j:j+6]) for j in range(0, 36, 6)]
    null = [sum(a*b for a, b in zip(blocks, signs, strict=True)) for signs in itertools.product((-1, 1), repeat=6)]
    p = sum(v <= sum(blocks) for v in null)/len(null)
    config = {"hypothesis_id": HYPOTHESIS, "dataset": DATASET, "source_sha256": identity, "method": METHOD,
              "version": 1, "fold_starts": list(FOLDS), "fold_weeks": 12, "purge_weeks": 1, "prior_alpha_beta": [.5, .5],
              "bootstrap_seed": 922, "replications": 512, "mean_block_weeks": 4, "sign_flip_block_weeks": 6}
    folds = []
    for i, start in enumerate(FOLDS):
        rows = scored[12*i:12*(i+1)]
        folds.append({"validation_start": rows[0]["target_date"], "validation_end": rows[-1]["target_date"],
                      "training_pairs": start-3, "validation_pairs": len(rows), "sample_unit": "reports",
                      "model_mean_score": mean(r["brier"] for r in rows),
                      "baseline_mean_score": mean(r["baseline_brier"] for r in rows)})
    metrics = {"folds": folds, "score_name": "Cross-market Brier loss", "score_units": "squared probability error",
               "lower_score_is_better": True, "validation_weeks": len(scored),
               "model_mean_score": mean(r["brier"] for r in scored),
               "baseline_mean_score": mean(r["baseline_brier"] for r in scored),
               "mean_paired_loss_difference": mean(differences), "bootstrap_interval_95": interval,
               "fold_loss_differences": [mean(differences[i:i+12]) for i in (0, 12, 24)],
               "exploratory_block_flip_p": p, "bonferroni_two_wti_tests_p": min(1., 2*p), "prediction_rows": scored}
    verdict = "NEGATIVE" if mean(differences) >= 0 else "INCONCLUSIVE"
    skeptic = {"checks": {"raw_cross_products": True, "purged_clock_alignment": True, "independent_scores": True},
               "verdict": verdict, "reason": "One retrospective year shared with the WTI study. Six-block sign flips assume "
               "symmetric independent blocks. Selection outside this two-test family remains uncontrolled."}
    report = {"hypothesis_id": HYPOTHESIS, "question": QUESTION, "method": METHOD, "strategy": __name__,
              "configuration": config, "experiment_version": 1, "classification": "HISTORICAL", "n_obs": len(x),
              "metrics": metrics, "skeptic": skeptic, "dataset": {"id": DATASET, "sha256": identity,
                  "provider": "CFTC", "sources": sources}, "period": {"start": x[0]["report_date"], "end": x[-1]["report_date"]},
              "training_boundary": "Three expanding folds. One report purged before each 12-week test block.",
              "definition": "E-mini leveraged-money and WTI managed-money net positions divided by own open interest. Ties are non-rises.",
              "interpretation": f"Conditional Brier loss {metrics['model_mean_score']:.6f} against {metrics['baseline_mean_score']:.6f} for the training-only base rate.",
              "verdict": verdict, "evidence_class": verdict, "point_in_time_backtest_eligible": False,
              "historical_publication_time": "UNKNOWN", "revision_knowledge_time": "UNKNOWN",
              "post_selection_reuse": True, "allocation_eligibility": "UNAVAILABLE",
              "economic_claim": "NONE", "orders_submitted": 0, "models_promoted": 0, "total_return": None,
              "sharpe_after_cost": None, "independent_confirmation": False,
              "multiplicity_adjustment": "TWO_EXPLORATORY_WTI_DIRECTION_TESTS_ONLY",
              "role_outputs": {"macro": {"state": "COMPLETED", "output": "Aligned two CFTC reporting categories by date."},
                               "quant": {"state": "COMPLETED", "output": metrics["fold_loss_differences"]},
                               "skeptic": {"state": "COMPLETED", "output": skeptic},
                               "risk": {"state": "COMPLETED", "output": "Unknown historical publication times exclude trading."}},
              "reproduce": f"python -m gig.research_org --compute {HYPOTHESIS}"}
    report["result_hash"] = hashlib.sha256(json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return config_hash(config), report
