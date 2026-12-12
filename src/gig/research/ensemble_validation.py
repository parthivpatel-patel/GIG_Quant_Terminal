"""Frozen earlier rank votes versus equal votes on matched held-out predictions."""
from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from gig.research.ic import newey_west_tstat
from gig.timestamps import aware_timestamp


def heldout_votes(runs, labels, cutoff, dates, weights_at):
    """Leave one prediction date out for target maturity. Never move a missing date."""
    panel = {}
    for index, run in enumerate(runs):
        for row in run["rows"]:
            stamp = row["timestamp"]
            if aware_timestamp(stamp) >= cutoff:
                continue
            cross = panel.setdefault(stamp, {}).setdefault(index, {})
            name = row["instrument_id"]
            if name in cross:
                raise ValueError("duplicate model prediction for held-out instrument")
            cross[name] = row
    times = sorted(panel, key=aware_timestamp)
    test = times[-dates-1:-1]
    report = {"method": "FROZEN_OOS_RANK_VOTES_V1", "state": "UNKNOWN", "requested_dates": dates,
              "reason": None, "embargo_date": times[-1] if times else None, "rows": [],
              "mean_ic": None, "equal_mean_ic": None, "mean_difference": None, "nw_tstat": None,
              "scope": "Retrospective weight-policy diagnostic. OOS estimators may refit. No economic or selection-bias validation."}

    def missing(reason, stamp=None):
        return {**report, "reason": reason, "unavailable_at": stamp}

    if len(test) != dates:
        return missing("INSUFFICIENT_DATES")
    if any(len(panel[time]) != len(runs) for time in test):
        return missing("INCOMPLETE_MODEL_DATES")
    first = test[0]
    report["weight_cutoff"] = first
    # Reuse the exact vote, overlap and trial policy, resolving each label
    # against the earlier clock, before the first held-out outcome is known.
    trained = weights_at(first)
    diagnostics = trained["diagnostics"]
    if trained["signal_as_of"] != first or trained["model_budget"]["state"] != "AVAILABLE":
        return missing("NO_ELIGIBLE_PRIOR_WEIGHTS", first)
    frozen = [d["adaptive_weight"] for d in diagnostics]
    if not np.isclose(sum(frozen), 1.):
        return missing("NO_ELIGIBLE_PRIOR_WEIGHTS", first)
    report["frozen_votes"] = [{key: d[key] for key in ("run_id", "model", "adaptive_weight",
                                                        "selected_label_evidence_hash")} for d in diagnostics]
    for stamp in test:
        block = panel[stamp]
        names = sorted(block[0])
        if len(names) < 3 or any(sorted(predictions) != names for predictions in block.values()):
            return missing("INSUFFICIENT_MATCHED_BREADTH", stamp)
        target, evidence = [], []
        for name in names:
            source = labels.get((name, stamp))
            vintages = source.get("label_vintages", []) if source else []
            eligible = [v for v in vintages if aware_timestamp(v["knowledge_at"]) < cutoff
                        and aware_timestamp(v["label_end"]) < cutoff]
            if not eligible:
                return missing("MISSING_MATURE_TARGET", stamp)
            chosen = max(eligible, key=lambda v: (aware_timestamp(v["knowledge_at"]), aware_timestamp(v["label_end"])))
            if not aware_timestamp(stamp) < aware_timestamp(chosen["label_end"]) <= aware_timestamp(chosen["knowledge_at"]):
                raise ValueError("invalid held-out target clock")
            target.append(chosen["target"])
            evidence.append([name, chosen])
        votes = []
        for i in range(len(runs)):
            rows = [block[i][name] for name in names]
            if any(row.get("fit_state", "CONVERGED") != "CONVERGED" for row in rows):
                return missing("INCOMPLETE_FIT", stamp)
            ranks = rankdata([row["prediction"] for row in rows], method="average")
            votes.append((ranks - ranks.mean()) / max(1., float(np.ptp(ranks))))
        actual = rankdata(target)
        blend = rankdata(np.average(votes, axis=0, weights=frozen))
        equal = rankdata(np.mean(votes, axis=0))
        if any(not np.isfinite(series).all() or np.ptp(series) == 0 for series in (actual, blend, equal)):
            return missing("UNIDENTIFIED_RANK_IC", stamp)
        left, right = (float(np.corrcoef(series, actual)[0, 1]) for series in (blend, equal))
        report["rows"].append({"timestamp": stamp, "names": len(names), "ic": left, "equal_ic": right,
                               "difference": left-right, "target_sha256": _digest(evidence)})
    diff = pd.Series([r["difference"] for r in report["rows"]])
    _, tstat, _ = newey_west_tstat(diff)
    mean = float(np.mean([r["ic"] for r in report["rows"]]))
    gain = float(diff.mean())
    passed = mean > 0 and gain > 1e-12
    return {**report, "state": "PASS" if passed else "ABSTAIN", "mean_ic": mean, "mean_difference": gain,
            "equal_mean_ic": float(np.mean([r["equal_ic"] for r in report["rows"]])),
            "nw_tstat": float(tstat) if np.isfinite(tstat) else None,
            "reason": None if passed else "NO_POSITIVE_EDGE_OVER_EQUAL_RANKS"}


def _digest(rows):
    from gig.service.serialization import dumps

    return hashlib.sha256(dumps(rows).encode()).hexdigest()
