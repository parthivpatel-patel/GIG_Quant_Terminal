"""Frozen earlier rank votes versus equal votes on matched held-out predictions."""
from __future__ import annotations

import hashlib
from fractions import Fraction

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from gig.checks import integer
from gig.research.ic import newey_west_tstat
from gig.timestamps import aware_timestamp


def _legs(ranks, targets, names):
    # One gross dollar, half on each side. Split exact ties equally.
    result = {}
    change, turnover = Fraction(0), Fraction(1)
    for side, sign, best in (("long", 1, max(ranks)), ("short", -1, min(ranks))):
        indices = np.flatnonzero(ranks == best)
        result[side] = [names[int(i)] for i in indices]
        weight = Fraction(1, 2 * len(indices))
        for i in indices:
            ret = Fraction(str(targets[int(i)]))
            change += sign * weight * ret
            turnover += weight * (1 + ret)
    return result, change, turnover


def carry_policy(raw):
    """Ex-ante scalar scenarios only. No borrow availability or historical rate claim."""
    keys = {"annual_long_funding_bps", "annual_short_borrow_bps"}
    if not isinstance(raw, dict) or set(raw) != keys:
        raise ValueError("carry requires explicit long funding and short borrow assumptions")
    terms = {k: integer(raw[k], k, 0, 100000) for k in sorted(keys)}
    if not any(terms.values()):
        raise ValueError("carry requires a positive stress")
    return terms


def _carry(trial, policy):
    if policy is None:
        return Fraction()
    elapsed = aware_timestamp(trial["end"]).value - aware_timestamp(trial["timestamp"]).value
    if elapsed <= 0:
        raise ValueError("holding window must have positive duration")
    # Each leg is half of gross. No short proceeds credit or compounding.
    return Fraction(elapsed * sum(policy.values()), 365 * 86400 * 10**9 * 20000)


def _score_round_trips(trials, grid, carry=None):
    charges = [_carry(t, carry) for t in trials]
    mean_cost = sum(charges, Fraction()) / len(trials)
    paths = []
    for key in ("frozen", "equal"):
        gross = sum(t[key][1] for t in trials) / len(trials)
        turnover = sum(t[key][2] for t in trials) / len(trials)
        paths.append([gross - mean_cost - turnover*cost/10000 for cost in grid])
    rows = [{"one_way_bps": cost, "frozen_net": float(a), "equal_net": float(b),
             "difference": float(a-b), "beats_flat_and_equal": a > max(0, b)}
            for cost, a, b in zip(grid, *paths, strict=True)]
    extra = {}
    scope = "Fixed gross entry. No financing, borrow, execution evidence, or compounding."
    if carry is not None:
        extra["carry"] = {"method": "ACT_365F_SIMPLE_HALF_GROSS_V1", "assumptions": carry,
                          "mean_charge_per_gross": float(mean_cost), "observed_borrow_available": None,
                          "charge_by_window": [{"timestamp": t["timestamp"], "end": t["end"],
                                                "per_gross": float(c)} for t, c in zip(trials, charges, strict=True)]}
        scope = ("Fixed gross entry. Both books pay simple ACT/365F funding on long entry and borrow on short "
                 "entry. No short proceeds credit, compounding, locate evidence or execution evidence.")
    return {**extra, "state": "PASS" if all(row["beats_flat_and_equal"] for row in rows) else "ABSTAIN",
            "scenarios": rows, "positions": [{"timestamp": t["timestamp"], "end": t["end"],
                **{key: {**t[key][0], "gross": float(t[key][1]), "turnover": float(t[key][2])}
                   for key in ("frozen", "equal")}} for t in trials],
            "scope": "Nonoverlapping adjusted-return labels. Half long and half short, fully closed each window. "
                     + scope,
            "economically_validated": False, "trading_approved": False}


def _paired_blocks(trials, grid, carry, minimum_bps):
    """Enumerate *all* ordered pairs of circular half-window starts.

    Both policies keep the same dates and costs. The net margins versus flat
    and equal votes are affine in fees, so the endpoints cover the whole grid.
    """
    n = len(trials)
    lengths = (n // 2, n - n // 2)
    margins = []
    for trial in trials:
        charge = _carry(trial, carry)
        _, gain, traded = trial["frozen"]
        _, base, baseline_turnover = trial["equal"]
        margins.append((gain - charge - traded * grid[-1] / 10000,
                        gain - base - (traded - baseline_turnover) * grid[0] / 10000,
                        gain - base - (traded - baseline_turnover) * grid[-1] / 10000))

    def blocks(width):
        return [tuple(sum(values, Fraction()) for values in zip(
            *(margins[(i+j) % n] for j in range(width)), strict=True)) for i in range(n)]

    first, second = map(blocks, lengths)
    distribution = []
    for i, left in enumerate(first):
        for j, right in enumerate(second):
            margin, k = min(((a+b)/n, index) for index, (a, b) in enumerate(zip(left, right, strict=True)))
            distribution.append((margin, i, j, k))
    distribution.sort()
    count = len(distribution)
    failing = sum(margin <= 0 for margin, *_ in distribution)
    worst, a, b, k = distribution[0]
    return {"state": "PASS" if (count-failing)*10000 >= minimum_bps*count else "ABSTAIN",
            "method": "EXHAUSTIVE_CIRCULAR_TWO_BLOCK_V1", "minimum_passing_bps": minimum_bps,
            "block_lengths": list(lengths), "pairs": count, "failed_pairs": failing,
            "worst": {"starts": [trials[i]["timestamp"] for i in (a, b)], "margin": float(worst),
                      "comparator": "FLAT" if k == 0 else "EQUAL", "one_way_bps": grid[0] if k == 1 else grid[-1]},
            "lower_decile_margin": float(distribution[(count-1)//10][0]),
            "scope": "Paired circular block sensitivity. Overlap and repeated dates allowed. "
                     "The passing fraction is neither a probability nor a significance test."}


def _block_stability(rows, trips, grid, width, carry=None):
    """Delete contiguous matched dates without changing any predictions or weights."""
    cases = []
    count = len(rows) - width
    for offset in range(count + 1):
        keep = rows[:offset] + rows[offset+width:]
        subset = trips[:offset] + trips[offset+width:]
        ic = float(np.mean([r["ic"] for r in keep]))
        gain = float(np.mean([r["difference"] for r in keep]))
        net = _score_round_trips(subset, grid, carry)["scenarios"]
        worst = min(net, key=lambda r: min(r["frozen_net"], r["difference"]))
        cases.append({"omit_from": rows[offset]["timestamp"], "omit_through": rows[offset+width-1]["timestamp"],
                      "mean_ic": ic, "mean_ic_gain": gain, "weakest_cost": worst,
                      "passes": ic > 0 and gain > 1e-12 and all(r["beats_flat_and_equal"] for r in net)})
    failures = [i for i, case in enumerate(cases) if not case["passes"]]
    return {"state": "ABSTAIN" if failures else "PASS", "method": "DELETE_MATCHED_DATES_V1",
            "omit_dates": width, "retained_dates": count, "failed_windows": len(failures), "windows": cases,
            "scope": "Omit each contiguous block once, retaining frozen votes. Require positive rank IC, "
                     "improvement over equal votes and a net gain over both baselines at every cost. "
                     "Overlapping deletions are sensitivity checks, not independent trials."}


def heldout_votes(runs, labels, cutoff, dates, weights_at, *, round_trip_bps=None, omit_dates=None, carry=None, paired_blocks_bps=None):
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

    if omit_dates is not None:
        if (type(omit_dates) is not int or not 1 <= omit_dates <= dates // 4 or not round_trip_bps):
            raise ValueError("a bounded omission and explicit trading costs are required")
        report["stability"] = {"state": "UNKNOWN", "omit_dates": omit_dates, "windows": []}
    if carry is not None:
        carry = carry_policy(carry)
        if not round_trip_bps:
            raise ValueError("carry requires round trip costs")
    if paired_blocks_bps is not None:
        integer(paired_blocks_bps, "paired_blocks_bps", 5000, 10000)
        if not round_trip_bps or not 8 <= dates <= 32:
            raise ValueError("paired stress requires cost scenarios and 8 to 32 dates")
        report["paired_blocks"] = {"state": "UNKNOWN", "minimum_passing_bps": paired_blocks_bps,
                                   "pairs": None, "failed_pairs": None, "worst": None, "lower_decile_margin": None}
    trips = []
    if round_trip_bps is not None:
        report["round_trips"] = {"state": "UNKNOWN", "scenarios": [], "one_way_bps": round_trip_bps}

    if carry is not None:
        report["round_trips"]["carry"] = {"assumptions": carry, "mean_charge_per_gross": None,
                                         "charge_by_window": [], "observed_borrow_available": None}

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
    for stamp, next_stamp in zip(test, times[-dates:], strict=True):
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
        if round_trip_bps is not None:
            ends = {aware_timestamp(v["label_end"]) for _, v in evidence}
            if len(ends) != 1 or next(iter(ends)) > aware_timestamp(next_stamp):
                return missing("UNMATCHED_OR_OVERLAPPING_TARGET_WINDOWS", stamp)
            if not np.isfinite(target).all() or min(target) < -1:
                return missing("INVALID_LONG_RETURN", stamp)
            trips.append({"timestamp": stamp, "end": next(iter(ends)).isoformat(),
                          "frozen": _legs(blend, target, names), "equal": _legs(equal, target, names)})
        left, right = (float(np.corrcoef(series, actual)[0, 1]) for series in (blend, equal))
        report["rows"].append({"timestamp": stamp, "names": len(names), "ic": left, "equal_ic": right,
                               "difference": left-right, "target_sha256": _digest(evidence)})
    diff = pd.Series([r["difference"] for r in report["rows"]])
    _, tstat, _ = newey_west_tstat(diff)
    mean = float(np.mean([r["ic"] for r in report["rows"]]))
    gain = float(diff.mean())
    passed = mean > 0 and gain > 1e-12
    reason = None if passed else "NO_POSITIVE_EDGE_OVER_EQUAL_RANKS"
    if round_trip_bps is not None:
        report["round_trips"] = _score_round_trips(trips, round_trip_bps, carry)
        if passed and report["round_trips"]["state"] != "PASS":
            passed = False
            reason = "NO_ROBUST_NET_EDGE_OVER_FLAT_AND_EQUAL"
    if omit_dates is not None:
        report["stability"] = _block_stability(report["rows"], trips, round_trip_bps, omit_dates, carry)
        if passed and report["stability"]["state"] != "PASS":
            passed = False
            reason = "SENSITIVE_TO_HELDOUT_WINDOW"
    if paired_blocks_bps is not None:
        report["paired_blocks"] = _paired_blocks(trips, round_trip_bps, carry, paired_blocks_bps)
        if passed and report["paired_blocks"]["state"] != "PASS":
            passed, reason = False, "FRAGILE_PAIRED_NET_MARGINS"
    return {**report, "state": "PASS" if passed else "ABSTAIN", "mean_ic": mean, "mean_difference": gain,
            "equal_mean_ic": float(np.mean([r["equal_ic"] for r in report["rows"]])),
            "nw_tstat": float(tstat) if np.isfinite(tstat) else None,
            "reason": reason}


def _digest(rows):
    from gig.service.serialization import dumps

    return hashlib.sha256(dumps(rows).encode()).hexdigest()
