"""Knowledge-time OOS IC diagnostics and reproducible unapproved score ensembles."""
from __future__ import annotations

import hashlib
import sqlite3
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import t as student_t

from gig.artifacts import write_immutable
from gig.research.ensemble_validation import carry_policy, heldout_votes
from gig.research.entry_capacity import capacity_policy, entry_challenge
from gig.research.factor_screen import FACTOR_SCHEMA, FactorWindowUnavailable, score_factor_dataset
from gig.research.ic import information_ratio, newey_west_tstat
from gig.research.model_pipeline import integer, sha256
from gig.research.path_costs import cost_grid
from gig.research.vote_deletion import deletion_review
from gig.research.vote_overlap import overlap_policy, select_votes
from gig.research.vote_quality import vote_rotation
from gig.research.workflow import drift_report
from gig.service.contracts import Contract, State
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.persisted_research import PersistedResearchWorkspace
from gig.service.serialization import dumps, loads, public_error
from gig.service.workspace import TerminalWorkspace, _age, _fields
from gig.timestamps import aware_timestamp

IMPLEMENTATION = "pit-oos-rank-ic-v1"
PAIRS_SCHEMA = "pair-weight-signal-v1"
BUDGET_SCHEMA = "pit-oos-model-budget-v1"
SCHEMAS = frozenset({IMPLEMENTATION, BUDGET_SCHEMA, FACTOR_SCHEMA, PAIRS_SCHEMA})
PREDICTION_KIND_PAIRS = "UNAPPROVED_PAIR_TARGET_WEIGHT_SCORE"


def _hash(value):
    return hashlib.sha256(dumps(value).encode()).hexdigest()


def ic_half_life(ics: list[float]) -> dict[str, Any]:
    """Descriptive lag-1 AR half-life on the trailing OOS IC path.

    Uses ``ln(2) / -ln(|phi|)`` when the AR(1) coefficient ``phi`` is in
    ``(-1, 1)`` excluding zero. Not a claim of alpha lifetime in markets.
    """
    if len(ics) < 8:
        return {"state": "UNKNOWN", "observations": len(ics), "phi": None,
                "half_life_steps": None, "method": "AR1_ABS_PHI_HALF_LIFE"}
    series = np.asarray(ics, dtype=float)
    if not np.isfinite(series).all():
        return {"state": "UNKNOWN", "observations": len(ics), "phi": None,
                "half_life_steps": None, "method": "AR1_ABS_PHI_HALF_LIFE"}
    centered = series - float(series.mean())
    prior, current = centered[:-1], centered[1:]
    denom = float(prior @ prior)
    if denom <= 0:
        return {"state": "UNKNOWN", "observations": len(ics), "phi": None,
                "half_life_steps": None, "method": "AR1_ABS_PHI_HALF_LIFE"}
    phi = float(prior @ current / denom)
    magnitude = abs(phi)
    if not (0.0 < magnitude < 1.0):
        return {"state": "UNKNOWN", "observations": len(ics), "phi": phi,
                "half_life_steps": None, "method": "AR1_ABS_PHI_HALF_LIFE"}
    half_life = float(np.log(2.0) / -np.log(magnitude))
    return {
        "state": "AVAILABLE",
        "observations": len(ics),
        "phi": phi,
        "half_life_steps": half_life,
        "method": "AR1_ABS_PHI_HALF_LIFE",
    }


def score_pair_run(pair_run: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
    """Collapse latest available pair proposals into centered research scores."""
    now = aware_timestamp(request["now"])
    proposals = [
        proposal for proposal in pair_run.get("proposals", [])
        if proposal.get("state") == "AVAILABLE"
        and aware_timestamp(proposal["timestamp"]) <= now
        and isinstance(proposal.get("weights"), dict)
    ]
    if not proposals:
        raise ValueError("no available pair proposals at or before now")
    latest = max(aware_timestamp(proposal["timestamp"]) for proposal in proposals)
    weights: dict[str, float] = {}
    for proposal in proposals:
        if aware_timestamp(proposal["timestamp"]) != latest:
            continue
        for symbol, weight in proposal["weights"].items():
            value = float(weight)
            if not np.isfinite(value):
                raise ValueError("pair proposal weights must be finite")
            weights[symbol] = weights.get(symbol, 0.0) + value
    if len(weights) < 2:
        raise ValueError("pair proposals must cover at least two instruments")
    series = pd.Series(weights, dtype=float).sort_index()
    if series.nunique(dropna=False) < 2:
        raise ValueError("pair weights lack cross-sectional variation")
    centered = series - float(series.mean())
    decision = latest.isoformat()
    rows = [{
        "instrument_id": symbol,
        "timestamp": decision,
        "prediction": float(centered[symbol]),
        "prediction_kind": PREDICTION_KIND_PAIRS,
        "trading_approved": False,
        "confidence": {"state": "UNKNOWN", "value": None},
        "uncertainty": {"state": "NOT_CALIBRATED", "value": None},
    } for symbol in centered.index]
    usable = bool(rows and max(r["prediction"] for r in rows) > min(r["prediction"] for r in rows))
    return {
        "schema_version": PAIRS_SCHEMA,
        "request": request,
        "as_of": now.isoformat(),
        "dataset_id": pair_run["dataset_id"],
        "source": pair_run["source"],
        "input_classification": pair_run["input_classification"],
        "signal_as_of": decision,
        "run_ids": [],
        "model_ids": list(pair_run.get("model_ids", [])),
        "pair_run_id": pair_run["run_id"],
        "rows": rows,
        "diagnostics": [{
            "factor": "pair_weights",
            "proposals": len(proposals),
            "instruments": len(rows),
            "confidence": {"state": "UNKNOWN", "value": None,
                           "method": "NO_PROBABILITY_CALIBRATION"},
        }],
        "scoring_state": "AVAILABLE" if usable else "UNKNOWN",
        "usable_for_portfolio": usable,
        "trading_approved": False,
        "economically_validated": False,
        "metrics": {"eligible_models": 0, "instruments": len(rows), "trading_approved": False},
        "method": "PAIR_PROPOSAL_CENTERED_WEIGHT_SCORE_V1",
        "library_versions": {"numpy": np.__version__, "pandas": pd.__version__},
        "notes": [
            "Pair scores sum latest AVAILABLE proposal weights per instrument, then center.",
            "They inherit Engle–Granger / Kalman research caveats from the pair run.",
            "No broker order or trading approval is established.",
        ],
    }


def _trial_control(diagnostics, control):
    """Screen estimators before reweighting. Never reduce the family for missing or rejected trials."""
    count = integer(control["declared_trials"], len(diagnostics), 10000, "declared_trials")
    alpha = integer(control["family_alpha_bps"], 1, 1000, "family_alpha_bps") / 10000
    for row in diagnostics:
        n = row["observations"]
        reason = None
        if row["two_instrument_dates"]:
            reason = "TWO_NAME_IC"
        elif n < 20 or row["ic_state"] != "AVAILABLE":
            reason = "INSUFFICIENT_DATES"
        elif row["ic_nw_state"] != "AVAILABLE" or np.ptp([point["ic"] for point in row["dates"]]) < 1e-12:
            reason = "UNIDENTIFIED_STANDARD_ERROR"
        adjusted = None
        if reason is None:
            # Survival function avoids losing the upper tail to cancellation in 1 - CDF.
            raw = float(2 * student_t.sf(abs(row["ic_tstat_nw"]), n - 1))
            if not 0 < raw <= 1:
                reason = "UNRESOLVED_NUMERIC_TAIL"
            else:
                adjusted = min(1., raw * count)
        state = "UNKNOWN" if adjusted is None else "PASS" if adjusted <= alpha else "REJECT"
        row["trial_control"] = {"state": state, "reason": reason, "adjusted_pvalue": adjusted,
                                "pre_screen_weight": row["raw_adaptive_weight"]}
        if state != "PASS":
            row["raw_adaptive_weight"] = 0.
        if state == "UNKNOWN":
            row["unavailable_budget_gates"].append("multiple_testing")
    return {"method": "BONFERRONI_TWO_SIDED_NW_IC_V1", "declared_trials": count, "family_alpha": alpha,
            "nominated": len(diagnostics), "trial_count_verified": False,
            "scope": "Approximate HAC inference over a declared fixed family. Repeated monitoring is not controlled."}


def _budgeted_weights(diagnostics, policy):
    """Cap proportional positive-IC votes, redistributing within the remaining eligible models."""
    if len({row["model"] for row in diagnostics}) != len(diagnostics):
        raise ValueError("model budgets require one nominated run per estimator")
    positive = {i: row["raw_adaptive_weight"] for i, row in enumerate(diagnostics) if row["raw_adaptive_weight"] > 0}
    slots = len(positive)
    limit_bps = policy["max_model_weight_bps"]
    report = {"eligible_models": slots, "eligible_model_names": sorted(diagnostics[i]["model"] for i in positive),
              "state": "UNKNOWN", "reason": "INSUFFICIENT_ELIGIBLE_MODELS", "effective_model_count": None}
    weights = [0.] * len(diagnostics)
    if slots < policy["min_active_models"] or slots * limit_bps < 10000:
        return weights, report
    cap = limit_bps / 10000
    remaining_bps = 10000
    while positive:
        total = sum(positive.values())
        proposed = {i: (remaining_bps / 10000) * weight / total for i, weight in positive.items()}
        capped = [i for i, weight in proposed.items() if weight > cap]
        if not capped:
            for i, weight in proposed.items():
                weights[i] = weight
            break
        for i in capped:
            weights[i] = cap
            remaining_bps -= limit_bps
            del positive[i]
    report.update(state="AVAILABLE", reason=None, effective_model_count=1 / sum(w*w for w in weights))
    return weights, report


def score_runs(runs, dataset, request):
    """Per-date rank IC; only labels strictly known before the selected decision.

    Two-name IC is allowed but explicitly disclosed as a degenerate +/-1 rank
    statistic. It has no significance, probability, or calibrated-confidence claim.
    Negative historical IC never causes an automatic sign reversal.
    """
    now = aware_timestamp(request["now"])
    latest_sets = [{r["timestamp"] for r in run["rows"] if aware_timestamp(r["timestamp"]) <= now}
                   for run in runs]
    common = set.intersection(*latest_sets)
    if not common:
        raise ValueError("model runs have no common out-of-sample decision")
    decision = max(common, key=aware_timestamp)
    cutoff = aware_timestamp(decision)
    labels = {(r["instrument_id"], r["timestamp"]): r for r in dataset["rows"]}
    diagnostics, latest, histories = [], [], []
    for run in runs:
        by_time = defaultdict(list)
        for row in run["rows"]:
            if aware_timestamp(row["timestamp"]) < cutoff:
                by_time[row["timestamp"]].append(row)
        observations, evidence = [], []
        for stamp in sorted(by_time, key=aware_timestamp):
            predictions, targets, known_rows = [], [], []
            for row in by_time[stamp]:
                source = labels.get((row["instrument_id"], stamp))
                if source is None:
                    continue
                vintages = source.get("label_vintages", [{"target": source["target"],
                    "label_end": source["label_end"], "knowledge_at": source["label_end"]}])
                eligible = [v for v in vintages if aware_timestamp(v["knowledge_at"]) < cutoff
                            and aware_timestamp(v["label_end"]) < cutoff]
                if not eligible or row.get("fit_state", "CONVERGED") != "CONVERGED":
                    continue
                vintage = max(eligible, key=lambda v: (aware_timestamp(v["knowledge_at"]), aware_timestamp(v["label_end"])))
                predictions.append(row["prediction"])
                targets.append(vintage["target"])
                known_rows.append({"instrument_id": row["instrument_id"], "timestamp": stamp,
                    "prediction": row["prediction"], "model_id": row["model_id"], "label": vintage})
            if len(predictions) < 2 or len(set(predictions)) < 2 or len(set(targets)) < 2:
                continue
            a, b = pd.Series(predictions).rank(), pd.Series(targets).rank()
            ic = float(np.corrcoef(a, b)[0, 1])
            if np.isfinite(ic):
                observations.append({"timestamp": stamp, "ic": ic, "instruments": len(predictions)})
                evidence.append(known_rows)
        observations, evidence = observations[-request["lookback"]:], evidence[-request["lookback"]:]
        if "overlap" in request.get("model_budget", {}):
            histories.append({group[0]["timestamp"]: {r["instrument_id"]: r["prediction"] for r in group}
                              for group in evidence})
        n = len(observations)
        mean = float(np.mean([r["ic"] for r in observations])) if n else None
        sufficient = n >= request["min_ic_observations"]
        weight = max(0., mean or 0.) * n / (n + 20.) if sufficient else 0.
        ics = [float(row["ic"]) for row in observations]
        if len(ics) >= 20:
            mid = len(ics) // 2
            ic_drift = drift_report(ics[:mid], ics[mid:], bins=5)
        else:
            ic_drift = {
                "psi": None, "standardized_mean_shift": None,
                "reference_count": min(len(ics), len(ics) // 2),
                "current_count": max(0, len(ics) - len(ics) // 2),
                "bins": 0, "binning": "reference_quantiles", "pseudocount": .5,
                "state": "UNKNOWN",
            }
        limit = request.get("max_ic_drift_psi")
        if (limit is not None and ic_drift.get("state") == "AVAILABLE"
                and ic_drift.get("psi") is not None and float(ic_drift["psi"]) > float(limit)):
            weight = 0.
            ic_drift = {**ic_drift, "weight_zeroed": True, "max_ic_drift_psi": float(limit)}
        else:
            ic_drift = {**ic_drift, "weight_zeroed": False,
                        "max_ic_drift_psi": None if limit is None else float(limit)}
        decay = ic_half_life(ics)
        ic_series = pd.Series(ics, dtype=float)
        ic_ir = float(information_ratio(ic_series)) if len(ics) >= 2 else float("nan")
        _, ic_tstat_nw, ic_pvalue_nw = newey_west_tstat(ic_series)
        hit_rate = float(np.mean([1.0 if value > 0 else 0.0 for value in ics])) if ics else float("nan")
        ic_ir_state = "AVAILABLE" if np.isfinite(ic_ir) else "UNKNOWN"
        ic_nw_state = ("AVAILABLE" if np.isfinite(ic_tstat_nw) and np.isfinite(ic_pvalue_nw)
                       else "UNKNOWN")
        ir_limit = request.get("min_ic_ir")
        tstat_limit = request.get("min_ic_tstat")
        ir_zeroed = False
        tstat_zeroed = False
        if (ir_limit is not None and ic_ir_state == "AVAILABLE"
                and float(ic_ir) < float(ir_limit)):
            weight = 0.
            ir_zeroed = True
        if (tstat_limit is not None and ic_nw_state == "AVAILABLE"
                and float(ic_tstat_nw) < float(tstat_limit)):
            weight = 0.
            tstat_zeroed = True
        missing_gates = [name for name, state in (("min_ic_ir", ic_ir_state), ("min_ic_tstat", ic_nw_state),
                                                  ("max_ic_drift_psi", ic_drift["state"]))
                         if name in request and state != "AVAILABLE"]
        if "model_budget" in request and missing_gates:
            weight = 0.
        selected = [r for r in run["rows"] if r["timestamp"] == decision]
        if any(r.get("fit_state", "CONVERGED") != "CONVERGED" for r in selected):
            weight = 0.
        latest.append(selected)
        diagnostics.append({"run_id": run["run_id"], "model": run["model"],
            "prediction_kind": run["prediction_kind"], "ic_state": "AVAILABLE" if sufficient else "UNKNOWN",
            "mean_oos_rank_ic": mean, "observations": n, "dates": observations,
            "selected_label_evidence_hash": _hash(evidence),
            "two_instrument_dates": sum(r["instruments"] == 2 for r in observations),
            "ic_drift": ic_drift,
            "ic_half_life": decay,
            "ic_ir": None if not np.isfinite(ic_ir) else ic_ir,
            "ic_ir_state": ic_ir_state,
            "ic_tstat_nw": None if not np.isfinite(ic_tstat_nw) else float(ic_tstat_nw),
            "ic_pvalue_nw": None if not np.isfinite(ic_pvalue_nw) else float(ic_pvalue_nw),
            "ic_nw_state": ic_nw_state,
            "ic_hit_rate": None if not np.isfinite(hit_rate) else hit_rate,
            "min_ic_ir": None if ir_limit is None else float(ir_limit),
            "min_ic_tstat": None if tstat_limit is None else float(tstat_limit),
            "ic_ir_weight_zeroed": ir_zeroed,
            "ic_tstat_weight_zeroed": tstat_zeroed,
            **({"unavailable_budget_gates": missing_gates} if "model_budget" in request else {}),
            "raw_adaptive_weight": weight, "adaptive_weight": 0.,
            "confidence": {"state": "UNKNOWN", "value": None, "method": "NO_PROBABILITY_CALIBRATION"}})
    budget = request.get("model_budget")
    control = budget.get("multiple_testing") if budget is not None else None
    trial_report = _trial_control(diagnostics, control) if control is not None else None
    overlap = select_votes(diagnostics, histories, budget) if budget is not None and "overlap" in budget else None
    total = sum(d["raw_adaptive_weight"] for d in diagnostics)
    report = None
    weights = [d["raw_adaptive_weight"] / total if total > 0 else 0. for d in diagnostics]
    if budget is not None:
        weights, report = _budgeted_weights(diagnostics, budget)
        if overlap is not None:
            report["overlap"] = overlap
            if overlap["state"] == "ABSTAIN":
                report["reason"] = "NO_ELIGIBLE_DISSIMILAR_SUBSET"
        if trial_report is not None:
            report["multiple_testing"] = trial_report
        if "validation_dates" in budget:
            prior_policy = {key: value for key, value in budget.items() if key not in {"validation_dates", "one_way_cost_bps", "omit_dates", "entry_capacity", "carry", "paired_blocks_bps", "max_vote_rotation_bps", "require_stable_leaders"}}

            def freeze(stamp):
                return score_runs(runs, dataset, {**request, "model_budget": prior_policy, "now": stamp})

            validation = heldout_votes(runs, labels, cutoff, budget["validation_dates"], freeze,
                                       round_trip_bps=budget.get("one_way_cost_bps"), omit_dates=budget.get("omit_dates"),
                                       carry=budget.get("carry"), paired_blocks_bps=budget.get("paired_blocks_bps"))
            if "entry_capacity" in budget:
                capacity = entry_challenge(dataset, validation, budget["entry_capacity"])
                validation["entry_capacity"] = capacity
                if validation["state"] == "PASS" and capacity["state"] != "PASS":
                    validation.update(state=capacity["state"], reason=capacity["reason"])
            if "max_vote_rotation_bps" in budget:
                change = vote_rotation(validation.get("frozen_votes"), diagnostics, weights,
                                       budget["max_vote_rotation_bps"])
                validation["vote_rotation"] = change
                if validation["state"] == "PASS" and change["state"] != "PASS":
                    reason = "VOTE_ROTATION_UNKNOWN" if change["state"] == "UNKNOWN" else "VOTE_ROTATION_BREACH"
                    validation.update(state=change["state"], reason=reason)
            report["heldout"] = validation
            if validation["state"] != "PASS":
                weights = [0.] * len(weights)
                report.update(state="UNKNOWN", reason=validation["reason"], effective_model_count=None)
    eligible = [values for values, w in zip(latest, weights, strict=True) if budget is None or w > 0]
    symbols = sorted(set.intersection(*[{r["instrument_id"] for r in values} for values in eligible])) if eligible else []
    rows = []
    challenge = budget is not None and budget.get("require_stable_leaders") is True
    active, ranks = [], []
    if challenge:
        report["deletion_review"] = deletion_review([], [], {})
    if any(weights) and len(symbols) >= 2:
        blended = {symbol: 0. for symbol in symbols}
        votes: dict[str, list[tuple[float, float]]] = defaultdict(list)
        for diagnostic, selected, weight in zip(diagnostics, latest, weights, strict=True):
            diagnostic["adaptive_weight"] = weight
            if budget is not None and not weight:
                continue
            scores = pd.Series({r["instrument_id"]: r["prediction"] for r in selected}).reindex(symbols)
            rank = scores.rank(method="average")
            centered = (rank - rank.mean()) / max(1., float(rank.max() - rank.min()))
            if challenge:
                # Average ranks are multiples of one half. Preserve exact
                # ties even if float summation would separate two names.
                denominator = max(2, int(2*(rank.max()-rank.min())))
                active.append(diagnostic)
                ranks.append({key: Fraction(int(2*rank[key])-(len(symbols)+1), denominator)
                              for key in symbols})
            for symbol in symbols:
                vote = float(centered[symbol])
                blended[symbol] += weight * vote
                if budget is not None:
                    votes[symbol].append((weight, vote))
        rows = [{"instrument_id": s, "timestamp": decision, "prediction": blended[s],
                 "prediction_kind": "IC_WEIGHTED_CENTERED_RANK_SCORE", "trading_approved": False,
                 "confidence": {"state": "UNKNOWN", "value": None},
                 "uncertainty": {"state": "NOT_CALIBRATED", "value": None}} for s in symbols]
        if budget is not None:
            for row in rows:
                symbol = row["instrument_id"]
                row["weighted_rank_dispersion"] = sum(w * (v - blended[symbol])**2 for w, v in votes[symbol])**0.5
        if challenge:
            review = deletion_review(active, ranks, blended)
            report["deletion_review"] = review
            if review["state"] != "PASS":
                rows = []
                report.update(state="UNKNOWN", reason=review["reason"], effective_model_count=None)
                for diagnostic in diagnostics:
                    diagnostic["adaptive_weight"] = 0.
    elif report is not None and report["state"] == "AVAILABLE":
        report.update(state="UNKNOWN", reason="INSUFFICIENT_COMMON_INSTRUMENTS", effective_model_count=None)
    usable = bool(rows and max(r["prediction"] for r in rows) > min(r["prediction"] for r in rows))
    return {"schema_version": BUDGET_SCHEMA if budget is not None else IMPLEMENTATION,
        **({"model_budget": report} if budget is not None else {}), "request": request, "as_of": now.isoformat(),
        "dataset_id": dataset["dataset_id"], "source": dataset["source"],
        "input_classification": dataset["classification"], "signal_as_of": decision,
        "run_ids": [r["run_id"] for r in runs], "model_ids": sorted({m for r in runs for m in r["model_ids"]}),
        "rows": rows, "diagnostics": diagnostics, "scoring_state": "AVAILABLE" if usable else "UNKNOWN",
        "usable_for_portfolio": usable, "trading_approved": False, "economically_validated": False,
        "metrics": {"eligible_models": sum(d["adaptive_weight"] > 0 for d in diagnostics),
                    "instruments": len(rows), "trading_approved": False},
        "method": "MODEL_CAPPED_PRIOR_OOS_RANK_IC" if budget is not None else "MEAN_PRIOR_OOS_CS_SPEARMAN_POSITIVE_PART_SHRINK_N_OVER_N_PLUS_20",
        "library_versions": {"numpy": np.__version__, "pandas": pd.__version__},
        "notes": ["Latest-decision outcome and later-known label revisions are excluded from IC adaptation.",
                  "Two-name rank IC takes +/-1; neither IC nor shrinkage is calibrated confidence or economic validation.",
                  "Nonpositive or insufficient IC gets zero ensemble weight; no automatic sign reversal.",
                  "ic_drift is a descriptive PSI on the prior OOS IC path; max_ic_drift_psi may zero a model weight.",
                  "ic_half_life is a descriptive AR(1) half-life on the OOS IC path, not an alpha lifetime claim.",
                  "ic_ir annualizes mean/std of the OOS IC path; ic_tstat_nw is Newey–West on that path.",
                  "min_ic_ir and min_ic_tstat may zero a model weight; they are not calibrated alpha gates."]}


class SignalWorkspace:
    def __init__(self, base_dir: Path):
        self.workspace = TerminalWorkspace(base_dir)
        self.base_dir = self.workspace.base_dir

    def _path(self, name):
        return self.workspace._path("research-signals/" + name)

    @staticmethod
    def _contract(document, state=State.AVAILABLE):
        schema = document.get("schema_version", IMPLEMENTATION)
        if schema == FACTOR_SCHEMA:
            title = "Unapproved cross-sectional factor research ranks"
            evidence = "HASH_VERIFIED_CS_FACTOR_RESEARCH"
        elif schema == PAIRS_SCHEMA:
            title = "Unapproved statistical-arbitrage pair weight scores"
            evidence = "HASH_VERIFIED_PAIR_WEIGHT_RESEARCH"
        else:
            title = "Unapproved IC-aware research ensemble"
            evidence = "HASH_VERIFIED_PIT_OOS_RESEARCH"
        return Contract.admit(state, {**document, "title": title}
            if state in {State.AVAILABLE, State.STALE} else None, source=document["source"],
            classification="MODEL_ESTIMATE", as_of=document["as_of"], scope="workspace.research-signals",
            source_identity=document["dataset_id"], model_identity=document["signal_id"],
            model_version=schema, evidence_state=evidence, readiness="RESEARCH_ONLY")

    def _persist(self, body: dict[str, Any]) -> Contract:
        identity = _hash(body)
        document = {**body, "signal_id": identity}
        result = self._contract(document)
        self._path("runs").mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self._path("signals.sqlite")) as connection:
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute("CREATE TABLE IF NOT EXISTS signals(identity TEXT PRIMARY KEY,as_of TEXT NOT NULL)")
            count = connection.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
            old = connection.execute("SELECT as_of FROM signals WHERE identity=?", (identity,)).fetchone()
            if old is not None and old[0] != document["as_of"]:
                raise ValueError("signal index conflicts with immutable evidence")
            if old is None and count >= 1000:
                raise ValueError("signal registry exceeds retention bound")
            write_immutable(self._path("runs/" + identity + ".json"), dumps(document).encode())
            connection.execute("INSERT OR IGNORE INTO signals VALUES(?,?)", (identity, document["as_of"]))
        return result

    def run(self, payload: dict[str, Any]) -> Contract:
        if isinstance(payload, dict) and payload.get("operation") == "from-dataset":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self.run_from_dataset(body)
        if isinstance(payload, dict) and payload.get("operation") == "from-pairs":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self.run_from_pairs(body)
        try:
            request, runs, dataset = self.resolve_ensemble(payload)
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-signals", classification="UNAVAILABLE",
                scope="workspace.research-signals", error=public_error("DATA_UNAVAILABLE"))
        return self._persist(score_runs(runs, dataset, request))

    def resolve_ensemble(self, payload: dict[str, Any]):
        """Validate model inputs at the supplied decision clock without writing a signal."""
        fields = _fields(payload, {"run_ids", "now", "lookback", "min_ic_observations",
                                   "max_ic_drift_psi", "min_ic_ir", "min_ic_tstat", "model_budget", "operation"},
                         {"run_ids", "now"})
        ids = fields["run_ids"]
        if not isinstance(ids, list) or not 1 <= len(ids) <= 8:
            raise ValueError("one to eight distinct saved run identities required")
        checked = sorted(sha256(i) for i in ids)
        if len(set(checked)) != len(checked):
            raise ValueError("one to eight distinct saved run identities required")
        request = {"run_ids": checked, "now": aware_timestamp(fields["now"]).isoformat(),
            "lookback": integer(fields.get("lookback", 20), 2, 200, "lookback"),
            "min_ic_observations": integer(fields.get("min_ic_observations", 5), 2, 200, "min_ic_observations")}
        if "model_budget" in fields:
            keys = {"min_active_models", "max_model_weight_bps"}
            policy = _fields(fields["model_budget"], keys | {"multiple_testing", "overlap", "validation_dates", "one_way_cost_bps", "omit_dates", "entry_capacity", "carry", "paired_blocks_bps", "max_vote_rotation_bps", "require_stable_leaders"}, keys)
            request["model_budget"] = {
                "min_active_models": integer(policy["min_active_models"], 2, 8, "min_active_models"),
                "max_model_weight_bps": integer(policy["max_model_weight_bps"], 1250, 10000, "max_model_weight_bps"),
            }
            if "require_stable_leaders" in policy:
                if type(policy["require_stable_leaders"]) is not bool:
                    raise ValueError("require_stable_leaders must be boolean")
                request["model_budget"]["require_stable_leaders"] = policy["require_stable_leaders"]
            if "validation_dates" in policy:
                request["model_budget"]["validation_dates"] = integer(policy["validation_dates"], 8, 32, "validation_dates")
            if "max_vote_rotation_bps" in policy:
                if "validation_dates" not in policy:
                    raise ValueError("vote rotation requires validation_dates")
                request["model_budget"]["max_vote_rotation_bps"] = integer(
                    policy["max_vote_rotation_bps"], 0, 10000, "max_vote_rotation_bps")
            if "one_way_cost_bps" in policy:
                grid = cost_grid(policy["one_way_cost_bps"])
                if "validation_dates" not in policy or grid[-1] == 0:
                    raise ValueError("cost sensitivity requires validation_dates and a positive stress")
                request["model_budget"]["one_way_cost_bps"] = grid
            if "paired_blocks_bps" in policy:
                if "one_way_cost_bps" not in policy:
                    raise ValueError("paired block sensitivity requires cost scenarios and validation dates")
                request["model_budget"]["paired_blocks_bps"] = integer(
                    policy["paired_blocks_bps"], 5000, 10000, "paired_blocks_bps")
            if "carry" in policy:
                if "one_way_cost_bps" not in policy:
                    raise ValueError("carry requires cost scenarios and validation dates")
                request["model_budget"]["carry"] = carry_policy(policy["carry"])
            if "entry_capacity" in policy:
                if "one_way_cost_bps" not in policy:
                    raise ValueError("entry_capacity requires cost scenarios and validation dates")
                request["model_budget"]["entry_capacity"] = capacity_policy(policy["entry_capacity"])
            if "omit_dates" in policy:
                if "one_way_cost_bps" not in policy:
                    raise ValueError("omit_dates requires cost scenarios and validation dates")
                request["model_budget"]["omit_dates"] = integer(
                    policy["omit_dates"], 1, request["model_budget"]["validation_dates"] // 4, "omit_dates")
            if "overlap" in policy:
                request["model_budget"]["overlap"] = overlap_policy(policy["overlap"])
                if request["model_budget"]["overlap"]["min_dates"] > request["lookback"]:
                    raise ValueError("overlap requires enough prior dates within lookback")
            if "multiple_testing" in policy:
                required = {"family_alpha_bps", "declared_trials"}
                control = _fields(policy["multiple_testing"], required, required)
                request["model_budget"]["multiple_testing"] = {
                    "declared_trials": integer(control["declared_trials"], len(ids), 10000, "declared_trials"),
                    "family_alpha_bps": integer(control["family_alpha_bps"], 1, 1000, "family_alpha_bps"),
                }
        for key in ("max_ic_drift_psi", "min_ic_ir", "min_ic_tstat"):
            if key in fields:
                value = fields[key]
                if type(value) not in (int, float, str):
                    raise ValueError(f"{key} must be a finite decimal")
                try:
                    threshold = float(value)
                except (ValueError, OverflowError) as exc:
                    raise ValueError(f"{key} must be a finite decimal") from exc
                if not np.isfinite(threshold) or (key == "max_ic_drift_psi" and threshold <= 0):
                    raise ValueError(f"invalid {key} threshold")
                request[key] = threshold
        if request["min_ic_observations"] > request["lookback"]:
            raise ValueError("minimum IC observations exceeds the selected lookback")
        runs = [PersistedResearchWorkspace(self.base_dir).load(i) for i in request["run_ids"]]
        if len({r["dataset_id"] for r in runs}) != 1:
            raise ValueError("ensemble models must share one admitted dataset identity")
        dataset = PersistedDatasetWorkspace(self.base_dir).load(runs[0]["dataset_id"])
        if any(not r["usable_for_portfolio"] or aware_timestamp(r["as_of"]) > aware_timestamp(request["now"]) for r in runs):
            raise ValueError("run is unavailable at this time or is not an eligible forecasting/ranking model")
        return request, runs, dataset

    def run_from_dataset(self, payload: dict[str, Any]) -> Contract:
        """Cross-sectional momentum / mean-reversion ranks from a saved return panel."""
        fields = _fields(payload, {"dataset_id", "now", "mode", "momentum_lookback", "reversion_lookback",
                                   "momentum_weight", "reversion_weight"},
                         {"dataset_id", "now"})
        for key in ("momentum_weight", "reversion_weight"):
            if key in fields:
                try:
                    valid = type(fields[key]) in (int, float, str) and 0 <= float(fields[key]) <= 1
                except (ValueError, OverflowError):
                    valid = False
                if not valid:
                    raise ValueError("finite factor weights in [0, 1] required")
        mode = fields.get("mode", "blend")
        if mode not in {"momentum", "mean_reversion", "blend", "market_neutral_momentum"}:
            raise ValueError("mode must be momentum, mean_reversion, blend, or market_neutral_momentum")
        request = {
            "dataset_id": sha256(fields["dataset_id"]),
            "now": aware_timestamp(fields["now"]).isoformat(),
            "mode": mode,
            "momentum_lookback": integer(fields.get("momentum_lookback", 20), 2, 252, "momentum_lookback"),
            "reversion_lookback": integer(fields.get("reversion_lookback", 5), 2, 60, "reversion_lookback"),
            "momentum_weight": float(fields.get("momentum_weight", 0.5)),
            "reversion_weight": float(fields.get("reversion_weight", 0.5)),
        }
        try:
            dataset = PersistedDatasetWorkspace(self.base_dir).load(request["dataset_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-signals",
                                  classification="UNAVAILABLE", scope="workspace.research-signals",
                                  error=public_error("DATA_UNAVAILABLE"))
        try:
            score = score_factor_dataset(dataset, request)
        except FactorWindowUnavailable:
            return Contract.admit(State.UNKNOWN, None, source="persisted-research-signals", classification="UNKNOWN",
                                  scope="workspace.research-signals", as_of=request["now"],
                                  evidence_state="UNAVAILABLE_TRAILING_FACTOR_WINDOW")
        return self._persist(score)

    def run_from_pairs(self, payload: dict[str, Any]) -> Contract:
        """Project saved pair-target weights into unapproved research scores."""
        fields = _fields(payload, {"pair_run_id", "now"}, {"pair_run_id", "now"})
        request = {
            "pair_run_id": sha256(fields["pair_run_id"]),
            "now": aware_timestamp(fields["now"]).isoformat(),
        }
        try:
            from gig.service.pairs_workspace import PairsResearchWorkspace
            pair_run = PairsResearchWorkspace(self.base_dir).load(request["pair_run_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-signals",
                                  classification="UNAVAILABLE", scope="workspace.research-signals",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._persist(score_pair_run(pair_run, request))

    def load(self, signal_id: str) -> dict[str, Any]:
        identity = sha256(signal_id)
        document = loads(self._path("runs/" + identity + ".json").read_bytes())
        body = {k: v for k, v in document.items() if k != "signal_id"}
        schema = body.get("schema_version")
        if document.get("signal_id") != identity or _hash(body) != identity or schema not in SCHEMAS:
            raise ValueError("signal artifact integrity mismatch")
        with sqlite3.connect(self._path("signals.sqlite").as_uri() + "?mode=ro", uri=True) as connection:
            row = connection.execute("SELECT as_of FROM signals WHERE identity=?", (identity,)).fetchone()
        if row is None or row[0] != document["as_of"]:
            raise ValueError("signal index differs from preserved artifact")
        if schema == FACTOR_SCHEMA:
            dataset = PersistedDatasetWorkspace(self.base_dir).load(document["request"]["dataset_id"])
            if _hash(score_factor_dataset(dataset, document["request"])) != identity:
                raise ValueError("signal evidence differs from deterministic replay")
            return document
        if schema == PAIRS_SCHEMA:
            from gig.service.pairs_workspace import PairsResearchWorkspace
            pair_run = PairsResearchWorkspace(self.base_dir).load(document["request"]["pair_run_id"])
            if _hash(score_pair_run(pair_run, document["request"])) != identity:
                raise ValueError("signal evidence differs from deterministic replay")
            return document
        request, runs, dataset = self.resolve_ensemble(document["request"])
        if _hash(score_runs(runs, dataset, request)) != identity:
            raise ValueError("signal evidence differs from deterministic replay")
        return document

    def replay(self, payload):
        _fields(payload, {"signal_id"}, {"signal_id"})
        try:
            document = self.load(payload["signal_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-signals", classification="UNAVAILABLE",
                scope="workspace.research-signals", error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document)

    def section(self, section, as_of, maximum):
        if section not in {"signals", "models", "research", "portfolio", "risk"}:
            return None
        at, maximum = _age(as_of, maximum)
        path = self._path("signals.sqlite")
        if not path.is_file():
            return None
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as connection:
            entries = connection.execute("SELECT identity,as_of FROM signals LIMIT 1001").fetchall()
        if len(entries) > 1000:
            raise ValueError("bounded signal registry read required")
        visible = [(aware_timestamp(stamp), i) for i, stamp in entries if aware_timestamp(stamp) <= at]
        if not visible:
            return None
        stamp, identity = max(visible)
        document = self.load(identity)
        if aware_timestamp(document["as_of"]) != stamp:
            raise ValueError("signal index time differs from evidence")
        state = State.UNKNOWN if maximum is None else State.STALE if (at-stamp).total_seconds() > maximum else State.AVAILABLE
        return self._contract(document, state)
