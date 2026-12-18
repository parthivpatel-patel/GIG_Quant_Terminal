"""Offline research strategy simulation from a saved buy/hold/sell screen.

Builds an allocation, prepares durable intents, and optionally acknowledges
and fills them in the offline OMS. Position sizing converts research weights
into capped notionals and lot quantities. Nothing here enables broker
connectivity or trading approval.
"""
from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing
from datetime import timedelta
from decimal import Context, Decimal, InvalidOperation, localcontext
from fractions import Fraction
from functools import wraps
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from gig.artifacts import write_immutable
from gig.checks import integer, number
from gig.data.validated import PointInTimeStore
from gig.portfolio.turnover import POLICY as TURNOVER_POLICY
from gig.portfolio.turnover import REBALANCE_POLICY, allocation_eligible, constrain_targets
from gig.research.delayed_exits import delayed_comparison
from gig.research.ensemble_validation import carry_policy
from gig.research.entry_capacity import VolumeWindow, conservative_amount
from gig.research.exit_paths import close_path
from gig.research.matched_costs import compare_paths
from gig.research.model_pipeline import sha256
from gig.research.path_costs import cost_grid, path_costs
from gig.research.vote_quality import vote_quality
from gig.risk.analytics import portfolio_risk
from gig.risk.exit_capacity import assess_exits, exit_limits
from gig.risk.partial_fills import fill_policy, inherit_fill_policy
from gig.risk.trade_capacity import capacity_limits
from gig.service.allocation_workspace import ResearchAllocationWorkspace
from gig.service.contracts import Contract, State
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.execution_workspace import ExecutionWorkspace
from gig.service.research_screen import ResearchScreenWorkspace, screen_expired
from gig.service.serialization import dumps, loads, public_error
from gig.service.workspace import TerminalWorkspace, _fields
from gig.timestamps import aware_timestamp

IMPLEMENTATION = "gig.research-strategy.v1"
SIZING = "gig.research-strategy.sizing.v1"
CYCLE = "gig.research-strategy.cycle.v1"
WATCH = "gig.research-strategy.watch.v1"
EXIT_EVAL = "gig.research-strategy.exit-eval.v1"
FEEDBACK = "gig.research-strategy.feedback.v1"
INVALIDATION = "gig.research-strategy.invalidation.v1"
SCHEDULE = "gig.research-strategy.schedule.v1"
TICK = "gig.research-strategy.schedule-tick.v1"
COST = "gig.research-strategy.estimate-cost.v1"
COST_REBALANCE = "gig.research-strategy.cost-rebalance.v1"
FACTOR_EXPOSURE = "gig.research-strategy.factor-exposure.v1"
FACTOR_REBALANCE = "gig.research-strategy.factor-rebalance.v1"
FACTOR_ATTRIBUTION = "gig.research-strategy.factor-attribution.v1"
_INVALIDATION_REASONS = frozenset({
    "SIGNAL_EXPIRED", "MANUAL", "REGIME_BREAK", "DATA_STALE", "FEEDBACK_STOP", "ALPHA_DECAY",
    "FACTOR_BREACH",
})
_SCHEDULE_ACTIONS = frozenset({"cycle", "watch"})


def _hash(value: Any) -> str:
    return hashlib.sha256(dumps(value).encode()).hexdigest()


def _research_context(function):
    """Research divisions are rounded locally. The OMS keeps its own exact context."""
    @wraps(function)
    def invoke(*args, **kwargs):
        with localcontext(Context(prec=80)):
            return function(*args, **kwargs)
    return invoke


def _positive(value: Any, name: str, *, zero: bool = False) -> Decimal:
    if (isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal))
            or (isinstance(value, str) and len(value) > 128)):
        raise ValueError(f"{name} must be a bounded decimal")
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"{name} must be a bounded decimal") from exc
    parts = number.as_tuple()
    if (not number.is_finite() or not isinstance(parts.exponent, int)
            or abs(parts.exponent) > 64 or len(parts.digits) > 64
            or (number < 0 if zero else number <= 0)):
        raise ValueError(f"{name} outside supported decimal range")
    return number


def _liquidity_stop(missing: bool) -> Contract:
    return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                          classification="UNAVAILABLE", scope="workspace.research-strategy",
                          evidence_state="INCOMPLETE_VOLUME_WINDOW" if missing else "ZERO_WINDOW_VOLUME",
                          error=public_error("DATA_UNAVAILABLE"))


def _whole_lot(value: Any) -> int:
    # Allocation forms also submit integral USD equity lots as ASCII text.
    if isinstance(value, str) and len(value) <= 19 and value.isascii() and value.isdecimal():
        value = int(value)
    return integer(value, "lot_size", 1, 2**63 - 1)


def _sizing_controls(fields: dict, *, cycle: bool = False) -> None:
    """Validate before discovery, journal writes or schedule registration."""
    for key in ("portfolio_notional", "max_name_notional", "max_gross_exposure", "vol_scale",
                "target_volatility", "max_expected_shortfall", "max_size_turnover"):
        if key in fields:
            _positive(fields[key], key)
    if "min_trade_notional" in fields:
        _positive(fields["min_trade_notional"], "min_trade_notional", zero=True)
    if "lot_size" in fields:
        _whole_lot(fields["lot_size"])
    if "max_age_seconds" in fields:
        integer(fields["max_age_seconds"], "max_age_seconds", 0, 366 * 86400)
    if "regime_short_bars" in fields or "regime_long_bars" in fields:
        short = integer(fields.get("regime_short_bars"), "regime_short_bars", 5, 251)
        integer(fields.get("regime_long_bars"), "regime_long_bars", short + 1, 252)
    if "adv_lookback_bars" in fields:
        integer(fields["adv_lookback_bars"], "adv_lookback_bars", 5, 252)
        # A cycle template can retain a validated cost window while estimation is off.
        if "max_adv_participation" not in fields and not cycle:
            raise ValueError("adv_lookback_bars requires participation or cost estimation")
    if "max_adv_participation" in fields:
        if "adv_lookback_bars" not in fields:
            raise ValueError("max_adv_participation requires adv_lookback_bars")
        if _positive(fields["max_adv_participation"], "max_adv_participation") > 1:
            raise ValueError("max_adv_participation must lie in (0, 1]")


def _cycle_factor_policy(fields: dict) -> bool:
    if "trade_capacity" in fields:
        capacity_limits(fields["trade_capacity"])
    if "fill_risk" in fields:
        fill_policy(fields["fill_risk"])
    rebalance = fields.get("factor_rebalance", False)
    if not isinstance(rebalance, bool):
        raise ValueError("factor_rebalance must be a boolean")
    if not rebalance and {"exposure_id", "max_ex_ante_vol", "max_systematic_share",
                          "factor_rebalance_mode"}.intersection(fields):
        raise ValueError("cycle factor controls require factor_rebalance")
    if rebalance:
        if "max_ex_ante_vol" not in fields:
            raise ValueError("factor_rebalance requires max_ex_ante_vol")
        if _positive(fields["max_ex_ante_vol"], "max_ex_ante_vol") > 5:
            raise ValueError("max_ex_ante_vol exceeds the research bound")
        if fields.get("factor_rebalance_mode", "SHRINK_TO_VOL") != "SHRINK_TO_VOL":
            raise ValueError("invalid factor_rebalance_mode")
        if "max_systematic_share" in fields and _positive(fields["max_systematic_share"], "max_systematic_share") > 1:
            raise ValueError("max_systematic_share exceeds one")
    if "annualization" in fields:
        integer(fields["annualization"], "annualization", 1, 1000000)
    return rebalance


def _evidence_clock(now: Any, *records: dict[str, Any] | None) -> pd.Timestamp:
    at = aware_timestamp(now)
    if any(record is not None and aware_timestamp(record["as_of"]) > at for record in records):
        raise ValueError("saved research evidence postdates the decision")
    return at


class _ScheduledRequest(dict[str, Any]):
    """Process-local dispatch metadata, never admitted as caller JSON fields."""

    def __init__(self, plan: dict, started: dict):
        super().__init__(plan["request"], now=started["as_of"])
        if "previous_size_id" not in self and plan.get("last_size_id"):
            self["previous_size_id"] = plan["last_size_id"]
        self.exposure_id: str | None = None
        self.attempt = dict(started)
        self.plan = plan
        self.stop: dict[str, Any] | None = None
        self.vote_review: dict[str, Any] | None = None

    def evidence(self) -> dict:
        return {"attempt": self.attempt, "request_sha256": _hash(dict(self))}


def _verify_dispatch(plan: dict, started: dict, result: dict) -> None:
    if started.get("version") == "bound-attempt-v3":
        expected = _ScheduledRequest(plan, started).evidence()
        if "ensemble_sha256" in plan:
            discovery = result.get("discovery") or {}
            proof = {"dataset_id": result.get("dataset_id"), "run_ids": discovery.get("run_ids")}
            if discovery.get("operation") != "from-runs" or _hash(proof) != plan["ensemble_sha256"]:
                raise ValueError("schedule result differs from pinned model runs or dataset")
        if (dumps(result.get("schedule_dispatch")) != dumps(expected)
                or result.get("trading_approved") is not False or result.get("broker_connected", False) is not False):
            raise ValueError("schedule result differs from original dispatch")


class ResearchStrategyWorkspace:
    def __init__(self, base_dir: Path):
        self.workspace = TerminalWorkspace(base_dir)
        self.base_dir = self.workspace.base_dir
        self.screens = ResearchScreenWorkspace(base_dir)
        self.allocations = ResearchAllocationWorkspace(base_dir)
        self.execution = ExecutionWorkspace(self.workspace._path("execution-engine"))

    def _path(self, name: str) -> Path:
        return self.workspace._path("research-strategies/" + name)

    @staticmethod
    def _contract(document: dict[str, Any], *, state: State = State.AVAILABLE,
                  title: str = "Unapproved offline research strategy simulation",
                  model_version: str = IMPLEMENTATION,
                  evidence: str = "HASH_VERIFIED_OFFLINE_STRATEGY_SIMULATION",
                  identity_key: str = "strategy_id") -> Contract:
        return Contract.admit(
            state,
            {**document, "title": title}
            if state in {State.AVAILABLE, State.STALE} else None,
            source=document["source"],
            classification="MODEL_ESTIMATE",
            as_of=document["as_of"],
            scope="workspace.research-strategy",
            source_identity=document["dataset_id"],
            model_identity=document[identity_key],
            model_version=model_version,
            evidence_state=evidence,
            readiness="RESEARCH_ONLY",
        )

    def run(self, payload: dict[str, Any]) -> Contract:
        allowed = {"trade_capacity", "fill_risk", "screen_id", "size_id", "rebalance_id", "factor_rebalance_id", "now", "initial_cash", "n_long", "n_short", "gross_leverage",
                   "max_name_weight", "lot_size", "max_age_seconds", "annualization", "metadata",
                   "limits", "commission_bps", "slippage_bps", "price_tick", "max_turnover",
                   "max_transaction_cost", "fill"}
        fields = _fields(payload, allowed, {"screen_id", "now", "initial_cash", "n_long", "n_short",
                                            "gross_leverage", "max_name_weight", "lot_size",
                                            "max_age_seconds", "annualization", "metadata", "limits"})
        fill = fields.get("fill", False)
        if not isinstance(fill, bool):
            raise ValueError("fill must be a boolean")
        try:
            screen = self.screens.load(fields["screen_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if self._invalidation_hits(screen_id=screen["screen_id"]):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        allocation_payload = {key: fields[key] for key in fields if key not in {"fill"}}
        allocation_payload["screen_id"] = screen["screen_id"]
        allocated = self.allocations.build(allocation_payload).to_dict()
        if allocated["state"] != State.AVAILABLE.value or not isinstance(allocated.get("data"), dict):
            return Contract.admit(allocated["state"], allocated.get("data"),
                                  source="persisted-research-strategy",
                                  classification=allocated["provenance"]["classification"],
                                  as_of=allocated["provenance"].get("as_of"),
                                  scope="workspace.research-strategy",
                                  evidence_state=allocated["provenance"]["evidence_state"],
                                  error=allocated.get("error"),
                                  readiness="RESEARCH_ONLY")
        plan = allocated["data"]
        prepared = self.allocations.prepare({
            "allocation_id": plan["allocation_id"], "now": fields["now"],
        }).to_dict()
        if prepared["state"] != State.AVAILABLE.value or not isinstance(prepared.get("data"), dict):
            return Contract.admit(prepared["state"], prepared.get("data"),
                                  source="persisted-research-strategy",
                                  classification=prepared["provenance"]["classification"],
                                  as_of=prepared["provenance"].get("as_of"),
                                  scope="workspace.research-strategy",
                                  error=prepared.get("error"),
                                  readiness="RESEARCH_ONLY")
        prep = prepared["data"]
        fills: list[dict[str, Any]] = []
        if fill and prep["rows"]:
            dispatched = self.execution.run({"operation": "dispatch", "now": fields["now"],
                                             "allocation_id": plan["allocation_id"]}).to_dict()
            evidence = dispatched.get("data") or {}
            acknowledged = {row["client_id"] for row in evidence.get("rows", [])
                            if row["state"] == "ACKNOWLEDGED"}
            if (dispatched["state"] != State.AVAILABLE.value or evidence.get("metrics", {}).get("kill_switch")
                    or not set(prep["prepared_client_ids"]) <= acknowledged):
                raise ValueError("offline allocation lacks complete acknowledgement")
            for client, row in zip(prep["prepared_client_ids"], prep["rows"], strict=True):
                filled = self.execution.run({
                    "operation": "fill", "client_id": client, "quantity": row["quantity"],
                    "price": row["reference_price"], "fee": "0", "now": fields["now"],
                }).to_dict()
                if filled["state"] != State.AVAILABLE.value:
                    raise ValueError("offline fill failed during research simulation")
                fills.append({"client_id": client, "instrument_id": row["instrument_id"],
                              "side": row["side"], "quantity": row["quantity"],
                              "price": row["reference_price"]})
            reconciled = self.execution.run({"operation": "reconcile", "now": fields["now"]}).to_dict()
            if (reconciled["state"] != State.AVAILABLE.value
                    or not reconciled["data"]["operation_result"]["positions"]["matched"]):
                raise ValueError("offline simulation requires reconciled positions")
        body = {
            "schema_version": IMPLEMENTATION,
            "as_of": aware_timestamp(fields["now"]).isoformat(),
            "dataset_id": screen["dataset_id"],
            "screen_id": screen["screen_id"],
            "signal_id": screen["signal_id"],
            "allocation_id": plan["allocation_id"],
            "source": screen["source"],
            "input_classification": screen["input_classification"],
            "prepared_client_ids": list(prep["prepared_client_ids"]),
            "allocation_rows": plan["rows"],
            "fills": fills,
            "fill_requested": fill,
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "SIMULATED_PLAN",
            "metrics": {
                "prepared_orders": len(prep["prepared_client_ids"]),
                "filled_orders": len(fills),
                "turnover_nav": plan["metrics"]["turnover_nav"],
                "trading_approved": False,
            },
            "notes": [
                "Simulation uses the offline OMS only. Broker connectivity stays disabled.",
                "Fills reuse the allocation reference prices and are not market observations.",
                "No trading approval or funded certification is established.",
            ],
        }
        if "trade_capacity" in plan["risk"]:
            body["trade_capacity"] = plan["risk"]["trade_capacity"]
        if "partial_fills" in plan["risk"]:
            body["partial_fills"] = plan["risk"]["partial_fills"]
        identity = _hash(body)
        document = {**body, "strategy_id": identity}
        self._path("runs").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("runs/" + identity + ".json"), dumps(document).encode())
        return self._contract(document)

    def _qualified_votes(self, plan: dict, screen: dict) -> dict:
        signal = self.screens.signals.load(screen["signal_id"])
        if (signal.get("dataset_id") != plan["dataset_id"] or
                sorted(signal["run_ids"]) != plan["request"]["run_ids"] or
                sorted(d["run_id"] for d in signal["diagnostics"]) != plan["request"]["run_ids"]):
            raise ValueError("vote evidence differs from scheduled model membership")
        return vote_quality(signal, plan)

    def _preparation_gate(self, request: _ScheduledRequest, screen: dict, book: dict) -> Contract | None:
        """Apply schedule thresholds to the proposed book before any simulated intents."""
        plan = request.plan
        reason = None
        policy = None
        exposure_id = None
        if "min_qualified_weight_bps" in plan:
            request.vote_review = self._qualified_votes(plan, screen)
            if request.vote_review["state"] == "UNKNOWN":
                reason = "JOINT_VOTE_UNKNOWN"
            elif request.vote_review["state"] == "BREACH":
                reason, policy = "JOINT_VOTE_BREACH", "ALPHA_DECAY"
        elif plan.get("min_ic_ir") is not None or plan.get("min_ic_half_life_steps") is not None:
            signal = self.screens.signals.load(screen["signal_id"])
            active = [d for d in signal["diagnostics"] if d.get("adaptive_weight", 0) > 0]
            for key in ("min_ic_ir", "min_ic_half_life_steps"):
                if plan.get(key) is None:
                    continue
                values = []
                for item in active:
                    if key == "min_ic_ir":
                        state, value = item.get("ic_ir_state"), item.get("ic_ir")
                    else:
                        decay = item.get("ic_half_life") or {}
                        state, value = decay.get("state"), decay.get("half_life_steps")
                    if state == "AVAILABLE" and value is not None and np.isfinite(float(value)):
                        values.append(float(value))
                if not values or len(values) != len(active):
                    reason = key.upper() + "_UNKNOWN"
                elif max(values) < plan[key]:
                    reason, policy = key.upper() + "_BREACH", "ALPHA_DECAY"
                if reason:
                    break
        factor = plan.get("factor_exposure_request") or {}
        limits = {"max_ex_ante_vol": "ex_ante_vol", "max_systematic_share": "systematic_share"}
        # Older schedule receipts may have omitted a nonstandard cycle clock.
        if (reason is None and limits.keys() & factor.keys()
                and factor.get("annualization", 252) != request.get("annualization", 252)):
            reason = "FACTOR_CLOCK_MISMATCH"
        if reason is None and limits.keys() & factor.keys():
            response = self.factor_exposure({"size_id": book["size_id"], "now": request["now"], **factor}).to_dict()
            exposure = response.get("data") or {}
            report = exposure.get("report") or {}
            exposure_id = exposure.get("exposure_id")
            if (response["state"] != "AVAILABLE" or not report.get("available") or not exposure_id
                    or any(report.get(field) is None or not np.isfinite(float(report[field]))
                           for key, field in limits.items() if key in factor)):
                reason = "FACTOR_RISK_UNKNOWN"
            elif exposure["breaches"]:
                reason, policy = exposure["breaches"][0], "FACTOR_BREACH"
        request.exposure_id = exposure_id
        if reason is None:
            return None
        return self._stop_preparation(request, screen, book, reason, policy)

    def _stop_preparation(self, request: _ScheduledRequest, screen: dict, book: dict,
                          reason: str, policy: str | None) -> Contract:
        plan = request.plan
        invalidation = None
        action = "alpha_decay_action" if policy == "ALPHA_DECAY" else "factor_breach_action"
        if policy and plan.get(action) == "invalidate":
            invalidation = self.invalidate({"screen_id": screen["screen_id"], "reason": policy,
                                            "now": request["now"]}).to_dict()["data"]["invalidation_id"]
        request.stop = {"schedule_id": plan["schedule_id"], "sequence": request.attempt["sequence"],
                        "as_of": request["now"], "screen_id": screen["screen_id"], "size_id": book["size_id"],
                        "reason": reason, "exposure_id": request.exposure_id, "invalidation_id": invalidation,
                        "prepared_orders": 0, "trading_approved": False, "broker_connected": False}
        if request.vote_review is not None:
            request.stop["vote_quality"] = request.vote_review
        return self._uncertain_tick(plan["schedule_id"], aware_timestamp(request["now"]), reason)

    def cycle(self, payload: dict[str, Any]) -> Contract:
        """One research cycle: discover → size → offline simulate.

        Discovery accepts saved model ``run_ids``, a factor ``dataset_id``
        (including ``market_neutral_momentum``), or a ``pair_run_id``. Broker
        connectivity stays disabled. The cycle never grants trading approval.
        """
        allowed = {"trade_capacity", "fill_risk", "run_ids", "dataset_id", "pair_run_id", "model_budget", "mode", "momentum_lookback",
                   "reversion_lookback", "momentum_weight", "reversion_weight", "now", "lookback",
                   "min_ic_observations", "ttl_seconds", "buy_threshold", "sell_threshold", "previous_screen_id",
                   "portfolio_notional", "max_name_notional", "vol_scale", "target_volatility",
                   "max_expected_shortfall", "regime_short_bars", "regime_long_bars",
                   "max_gross_exposure", "max_adv_participation", "adv_lookback_bars",
                   "previous_size_id", "max_size_turnover", "initial_cash", "n_long", "n_short",
                   "gross_leverage", "max_name_weight", "lot_size", "max_age_seconds",
                   "annualization", "metadata", "limits", "commission_bps", "slippage_bps",
                   "price_tick", "max_turnover", "max_transaction_cost", "fill", "document_id",
                   "nlp_profile", "estimate_cost", "spread_bps", "impact_eta", "findings_id",
                   "financial_watch_id", "financial_watch_policy", "calculator_record_id", "cost_rebalance", "rebalance_mode",
                   "min_trade_notional", "max_one_way_bps", "max_cost_nav", "alpha_scale",
                   "factor_rebalance", "factor_rebalance_mode", "n_factors", "min_obs",
                   "shrinkage", "max_ex_ante_vol", "max_systematic_share", "exposure_id"}
        fields = _fields(payload, allowed, {"now", "portfolio_notional", "max_name_notional",
                                            "initial_cash", "n_long", "n_short", "gross_leverage",
                                            "max_name_weight", "lot_size", "max_age_seconds",
                                            "annualization", "metadata", "limits"})
        _sizing_controls(fields, cycle=True)
        do_factor_reb = _cycle_factor_policy(fields)
        watch_policy = fields.get("financial_watch_policy", "annotate")
        if watch_policy not in {"annotate", "gate-hold", "weight-adjust"}:
            raise ValueError("unknown financial watch policy")
        if ("financial_watch_policy" in fields and "financial_watch_id" not in fields
                or "financial_watch_id" in fields and "findings_id" in fields):
            raise ValueError("provide a single financial watch or existing findings")
        estimate = fields.get("estimate_cost", False)
        if not isinstance(estimate, bool):
            raise ValueError("estimate_cost must be a boolean")
        sources = [key for key in ("run_ids", "dataset_id", "pair_run_id") if key in fields]
        if len(sources) != 1:
            raise ValueError("cycle requires exactly one of run_ids, dataset_id, or pair_run_id")
        discover_keys = {"run_ids", "dataset_id", "pair_run_id", "model_budget", "mode", "momentum_lookback",
                         "reversion_lookback", "momentum_weight", "reversion_weight", "now",
                         "lookback", "min_ic_observations", "ttl_seconds", "buy_threshold", "sell_threshold",
                         "previous_screen_id"}
        discover_payload = {key: fields[key] for key in fields if key in discover_keys}
        discovered = self.screens.discover(discover_payload).to_dict()
        if discovered["state"] != State.AVAILABLE.value or not isinstance(discovered.get("data"), dict):
            return Contract.admit(discovered["state"], discovered.get("data"),
                                  source="persisted-research-strategy",
                                  classification=discovered["provenance"]["classification"],
                                  as_of=discovered["provenance"].get("as_of"),
                                  evidence_state=discovered["provenance"]["evidence_state"],
                                  scope="workspace.research-strategy",
                                  error=discovered.get("error"),
                                  readiness="RESEARCH_ONLY")
        screen = discovered["data"]
        enrich_data = None
        if "document_id" in fields:
            enrich_payload = {"screen_id": screen["screen_id"], "document_id": fields["document_id"],
                              "decision_at": fields["now"]}
            if "nlp_profile" in fields:
                enrich_payload["nlp_profile"] = fields["nlp_profile"]
            enriched = self.screens.enrich_mentions(enrich_payload).to_dict()
            if enriched["state"] != State.AVAILABLE.value or not isinstance(enriched.get("data"), dict):
                return Contract.admit(enriched["state"], enriched.get("data"),
                                      source="persisted-research-strategy",
                                      classification=enriched["provenance"]["classification"],
                                      as_of=enriched["provenance"].get("as_of"),
                                      scope="workspace.research-strategy",
                                      error=enriched.get("error"),
                                      readiness="RESEARCH_ONLY")
            enrich_data = enriched["data"]
        size_payload = {
            "screen_id": screen["screen_id"], "now": fields["now"],
            "portfolio_notional": fields["portfolio_notional"],
            "max_name_notional": fields["max_name_notional"],
            "lot_size": fields["lot_size"],
        }
        for key in ("max_age_seconds", "vol_scale", "target_volatility", "max_expected_shortfall",
                    "regime_short_bars", "regime_long_bars", "max_gross_exposure",
                    "max_adv_participation", "previous_size_id", "max_size_turnover",
                    "annualization", "findings_id", "calculator_record_id"):
            if key in fields:
                size_payload[key] = fields[key]
        watch_check = None
        if "financial_watch_id" in fields:
            from gig.service.financial_workspace import FinancialIntelligenceWorkspace
            checked = FinancialIntelligenceWorkspace(self.base_dir).run({
                "operation": "watch-check", "watch_id": fields["financial_watch_id"], "as_of": fields["now"]})
            if checked.to_dict()["state"] != State.AVAILABLE.value:
                return checked
            watch_check = checked.to_dict()["data"]
            annotated = self.screens.annotate_fi_findings({
                "screen_id": screen["screen_id"], "watch_check_id": watch_check["record_id"],
                "policy": watch_policy, "nlp_profile": fields.get("nlp_profile", "v2")})
            if annotated.to_dict()["state"] != State.AVAILABLE.value:
                return annotated
            size_payload["findings_id"] = annotated.to_dict()["data"]["findings_id"]
        if "max_adv_participation" in fields and "adv_lookback_bars" in fields:
            size_payload["adv_lookback_bars"] = fields["adv_lookback_bars"]
        sized = self.size(size_payload).to_dict()
        if sized["state"] != State.AVAILABLE.value or not isinstance(sized.get("data"), dict):
            return Contract.admit(sized["state"], sized.get("data"),
                                  source="persisted-research-strategy",
                                  classification=sized["provenance"]["classification"],
                                  evidence_state=sized["provenance"]["evidence_state"],
                                  as_of=sized["provenance"].get("as_of"),
                                  scope="workspace.research-strategy",
                                  error=sized.get("error"),
                                  readiness="RESEARCH_ONLY")
        if isinstance(payload, _ScheduledRequest):
            rejected = self._preparation_gate(payload, screen, sized["data"])
            if rejected is not None:
                return rejected
        cost_data = None
        if estimate:
            cost_payload: dict[str, Any] = {
                "size_id": sized["data"]["size_id"], "now": fields["now"],
            }
            for key in ("previous_size_id", "spread_bps", "commission_bps", "impact_eta",
                        "adv_lookback_bars"):
                if key in fields:
                    cost_payload[key] = fields[key]
            costed = self.estimate_cost(cost_payload).to_dict()
            if costed["state"] != State.AVAILABLE.value or not isinstance(costed.get("data"), dict):
                return Contract.admit(costed["state"], costed.get("data"),
                                      source="persisted-research-strategy",
                                      classification=costed["provenance"]["classification"],
                                      as_of=costed["provenance"].get("as_of"),
                                      scope="workspace.research-strategy",
                                      error=costed.get("error"),
                                      readiness="RESEARCH_ONLY")
            cost_data = costed["data"]
        rebalance = fields.get("cost_rebalance", False)
        if not isinstance(rebalance, bool):
            raise ValueError("cost_rebalance must be a boolean")
        rebalance_data = None
        if rebalance:
            if cost_data is None:
                # ensure cost exists when rebalance requested without estimate_cost
                cost_payload = {
                    "size_id": sized["data"]["size_id"], "now": fields["now"],
                }
                for key in ("previous_size_id", "spread_bps", "commission_bps", "impact_eta",
                            "adv_lookback_bars"):
                    if key in fields:
                        cost_payload[key] = fields[key]
                costed = self.estimate_cost(cost_payload).to_dict()
                if costed["state"] != State.AVAILABLE.value or not isinstance(costed.get("data"), dict):
                    return Contract.admit(costed["state"], costed.get("data"),
                                          source="persisted-research-strategy",
                                          classification=costed["provenance"]["classification"],
                                          as_of=costed["provenance"].get("as_of"),
                                          scope="workspace.research-strategy",
                                          error=costed.get("error"),
                                          readiness="RESEARCH_ONLY")
                cost_data = costed["data"]
            reb_payload: dict[str, Any] = {
                "size_id": sized["data"]["size_id"],
                "cost_id": cost_data["cost_id"],
                "now": fields["now"],
                "mode": fields.get("rebalance_mode", "SKIP_BELOW_COST"),
            }
            for key in ("min_trade_notional", "max_one_way_bps", "max_cost_nav", "alpha_scale"):
                if key in fields:
                    reb_payload[key] = fields[key]
            rebalanced = self.cost_rebalance(reb_payload).to_dict()
            if rebalanced["state"] != State.AVAILABLE.value or not isinstance(rebalanced.get("data"), dict):
                return Contract.admit(rebalanced["state"], rebalanced.get("data"),
                                      source="persisted-research-strategy",
                                      classification=rebalanced["provenance"]["classification"],
                                      as_of=rebalanced["provenance"].get("as_of"),
                                      scope="workspace.research-strategy",
                                      error=rebalanced.get("error"),
                                      readiness="RESEARCH_ONLY")
            rebalance_data = rebalanced["data"]
        factor_reb_data = None
        if do_factor_reb:
            factor_payload: dict[str, Any] = {
                "size_id": sized["data"]["size_id"],
                "now": fields["now"],
                "mode": fields.get("factor_rebalance_mode", "SHRINK_TO_VOL"),
            }
            for key in ("n_factors", "min_obs", "lookback", "shrinkage", "max_ex_ante_vol",
                        "max_systematic_share", "annualization", "exposure_id"):
                if key in fields:
                    factor_payload[key] = fields[key]
            factor_rebalanced = self.factor_rebalance(factor_payload).to_dict()
            if (factor_rebalanced["state"] != State.AVAILABLE.value
                    or not isinstance(factor_rebalanced.get("data"), dict)):
                return Contract.admit(factor_rebalanced["state"], factor_rebalanced.get("data"),
                                      source="persisted-research-strategy",
                                      classification=factor_rebalanced["provenance"]["classification"],
                                      as_of=factor_rebalanced["provenance"].get("as_of"),
                                      scope="workspace.research-strategy",
                                      error=factor_rebalanced.get("error"),
                                      readiness="RESEARCH_ONLY")
            factor_reb_data = factor_rebalanced["data"]
        size_only = {"run_ids", "model_budget", "dataset_id", "pair_run_id", "mode", "momentum_lookback",
                     "reversion_lookback", "momentum_weight", "reversion_weight", "lookback",
                     "min_ic_observations", "ttl_seconds", "buy_threshold", "sell_threshold", "previous_screen_id",
                     "portfolio_notional", "max_name_notional", "vol_scale", "target_volatility",
                     "max_expected_shortfall", "regime_short_bars", "regime_long_bars",
                     "max_gross_exposure", "max_adv_participation", "adv_lookback_bars",
                     "previous_size_id", "max_size_turnover", "document_id", "nlp_profile",
                     "estimate_cost", "spread_bps", "impact_eta", "findings_id",
                     "financial_watch_id", "financial_watch_policy", "calculator_record_id", "cost_rebalance", "rebalance_mode",
                     "min_trade_notional", "max_one_way_bps", "max_cost_nav", "alpha_scale",
                     "factor_rebalance", "factor_rebalance_mode", "n_factors", "min_obs",
                     "shrinkage", "max_ex_ante_vol", "max_systematic_share", "exposure_id"}
        simulate_payload = {key: fields[key] for key in fields if key not in size_only}
        simulate_payload["screen_id"] = screen["screen_id"]
        simulate_payload["size_id"] = sized["data"]["size_id"]
        if rebalance_data is not None:
            simulate_payload["rebalance_id"] = rebalance_data["rebalance_id"]
        if factor_reb_data is not None:
            simulate_payload["factor_rebalance_id"] = factor_reb_data["factor_rebalance_id"]
        if isinstance(payload, _ScheduledRequest):
            factor = payload.plan.get("factor_exposure_request") or {}
            if "max_ex_ante_vol" in factor:
                simulate_payload["fill_risk"] = inherit_fill_policy(factor, fields.get("fill_risk"))
        simulated = self.run(simulate_payload).to_dict()
        denial = simulated["provenance"]["evidence_state"]
        if isinstance(payload, _ScheduledRequest) and denial in {
                "FILL_VOL_BREACH", "FILL_RISK_UNKNOWN", "TRADE_CAPACITY_UNKNOWN", "TRADE_CAPACITY_BREACH"}:
            policy = "FACTOR_BREACH" if denial == "FILL_VOL_BREACH" else None
            return self._stop_preparation(payload, screen, sized["data"], denial, policy)
        if simulated["state"] != State.AVAILABLE.value or not isinstance(simulated.get("data"), dict):
            return Contract.admit(simulated["state"], simulated.get("data"),
                                  source="persisted-research-strategy",
                                  classification=simulated["provenance"]["classification"],
                                  as_of=simulated["provenance"].get("as_of"),
                                  scope="workspace.research-strategy",
                                  evidence_state=denial, error=simulated.get("error"),
                                  readiness="RESEARCH_ONLY")
        strategy = simulated["data"]
        body = {
            "schema_version": CYCLE,
            "as_of": strategy["as_of"],
            "dataset_id": screen["dataset_id"],
            "screen_id": screen["screen_id"],
            "signal_id": screen["signal_id"],
            "size_id": sized["data"]["size_id"],
            "cost_id": cost_data["cost_id"] if cost_data is not None else None,
            "rebalance_id": rebalance_data["rebalance_id"] if rebalance_data is not None else None,
            "exposure_id": factor_reb_data["exposure_id"] if factor_reb_data is not None else None,
            "factor_rebalance_id": (
                factor_reb_data["factor_rebalance_id"] if factor_reb_data is not None else None),
            "enrichment_id": enrich_data.get("enrichment_id") if enrich_data is not None else None,
            "strategy_id": strategy["strategy_id"],
            "allocation_id": strategy["allocation_id"],
            "source": screen["source"],
            "input_classification": screen["input_classification"],
            "discovery": screen.get("discovery"),
            "size_metrics": sized["data"]["metrics"],
            "cost_metrics": cost_data["metrics"] if cost_data is not None else None,
            "rebalance_metrics": rebalance_data["metrics"] if rebalance_data is not None else None,
            "factor_rebalance_metrics": (
                factor_reb_data["metrics"] if factor_reb_data is not None else None),
            "fi_metrics": enrich_data["metrics"] if enrich_data is not None else None,
            "strategy_metrics": strategy["metrics"],
            "prepared_client_ids": strategy["prepared_client_ids"],
            "fills": strategy["fills"],
            "fill_requested": strategy["fill_requested"],
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "SIMULATED_PLAN",
            "metrics": {
                "research_buys": screen["metrics"]["research_buys"],
                "research_sells": screen["metrics"]["research_sells"],
                "sized_names": sized["data"]["metrics"]["names"],
                "fi_matched": (enrich_data["metrics"]["matched_count"] if enrich_data is not None else 0),
                "estimated_cost_nav": (
                    None if cost_data is None else cost_data["metrics"]["cost_nav"]),
                "rebalance_trades_skipped": (
                    None if rebalance_data is None else rebalance_data["metrics"]["trades_skipped"]),
                "factor_shrink_scale": (
                    None if factor_reb_data is None
                    else factor_reb_data["request"]["shrink_scale"]),
                "prepared_orders": strategy["metrics"]["prepared_orders"],
                "filled_orders": strategy["metrics"]["filled_orders"],
                "trading_approved": False,
            },
            "notes": [
                "Research cycle chains discovery, optional FI enrich, position sizing, optional pre-trade TCA, optional cost-aware rebalance, optional factor shrink-to-vol, and offline simulation.",
                "Discovery may use model ensembles or cross-sectional factor ranks including market-neutral momentum.",
                "Sizing is advisory relative to the separate allocation/OMS simulation path.",
                "Pre-trade costs stay ESTIMATED and are never mixed with simulated fills.",
                "Broker connectivity stays disabled; trading stays unapproved.",
            ],
        }
        body["execution_quantity_cap_source"] = sized["data"]["size_id"]
        if watch_check is not None:
            body["financial_watch"] = {
                "watch_id": watch_check["watch_id"], "check_id": watch_check["record_id"],
                "findings_id": size_payload["findings_id"], "policy": watch_policy,
                "as_of": watch_check["as_of"], "alert_state": watch_check["alert_state"],
                "classification": watch_check["classification"],
            }
        if isinstance(payload, _ScheduledRequest):
            body["schedule_dispatch"] = payload.evidence()
        if "trade_capacity" in strategy:
            body["trade_capacity"] = strategy["trade_capacity"]
        if "partial_fills" in strategy:
            body["partial_fills"] = strategy["partial_fills"]
        identity = _hash(body)
        document = {**body, "cycle_id": identity}
        self._path("cycles").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("cycles/" + identity + ".json"), dumps(document).encode())
        if isinstance(payload, _ScheduledRequest):
            # Diagnostic pointer only. A crash here still requires independent OMS reconciliation.
            attempt = payload.attempt
            stem = f"schedule-attempts/{attempt['schedule_id']}/{attempt['sequence']}"
            write_immutable(self._path(stem + ".candidate.json"), dumps({"cycle_id": identity}).encode())
        return self._contract(document, title="Unapproved research opportunity cycle",
                              model_version=CYCLE,
                              evidence="HASH_VERIFIED_RESEARCH_OPPORTUNITY_CYCLE",
                              identity_key="cycle_id")

    def load_cycle(self, cycle_id: str) -> dict[str, Any]:
        identity = sha256(cycle_id)
        path = self._path("cycles/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research cycle unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "cycle_id"}
        if document.get("cycle_id") != identity or _hash(body) != identity or body.get("schema_version") != CYCLE:
            raise ValueError("research cycle artifact integrity mismatch")
        return document

    def replay_cycle(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"cycle_id"}, {"cycle_id"})
        try:
            document = self.load_cycle(payload["cycle_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document, title="Unapproved research opportunity cycle",
                              model_version=CYCLE,
                              evidence="HASH_VERIFIED_RESEARCH_OPPORTUNITY_CYCLE",
                              identity_key="cycle_id")

    def watch(self, payload: dict[str, Any]) -> Contract:
        """Research watch pass: monitor successive signals, size latest, optional options scan.

        Explicit caller invocation only — not a live market subscription.
        """
        allowed = {"signal_ids", "buy_threshold", "sell_threshold", "ttl_seconds", "now", "portfolio_notional",
                   "max_name_notional", "lot_size", "max_age_seconds", "vol_scale", "target_volatility",
                   "max_expected_shortfall", "regime_short_bars", "regime_long_bars",
                   "max_gross_exposure", "max_adv_participation", "adv_lookback_bars",
                   "previous_size_id", "max_size_turnover", "annualization", "options_run_ids",
                   "document_id", "nlp_profile"}
        fields = _fields(payload, allowed, {"signal_ids", "now", "portfolio_notional",
                                            "max_name_notional", "lot_size"})
        _sizing_controls(fields)
        monitor_payload = {key: fields[key] for key in fields
                           if key in {"signal_ids", "buy_threshold", "sell_threshold", "ttl_seconds", "now"}}
        monitored = self.screens.monitor(monitor_payload).to_dict()
        if monitored["state"] != State.AVAILABLE.value or not isinstance(monitored.get("data"), dict):
            return Contract.admit(monitored["state"], monitored.get("data"),
                                  source="persisted-research-strategy",
                                  classification=monitored["provenance"]["classification"],
                                  as_of=monitored["provenance"].get("as_of"),
                                  scope="workspace.research-strategy",
                                  error=monitored.get("error"),
                                  readiness="RESEARCH_ONLY")
        monitor = monitored["data"]
        screen_id = monitor["latest_screen_id"]
        enrich_data = None
        if "document_id" in fields:
            enrich_payload = {"screen_id": screen_id, "document_id": fields["document_id"],
                              "decision_at": fields["now"]}
            if "nlp_profile" in fields:
                enrich_payload["nlp_profile"] = fields["nlp_profile"]
            enriched = self.screens.enrich_mentions(enrich_payload).to_dict()
            if enriched["state"] != State.AVAILABLE.value or not isinstance(enriched.get("data"), dict):
                return Contract.admit(enriched["state"], enriched.get("data"),
                                      source="persisted-research-strategy",
                                      classification=enriched["provenance"]["classification"],
                                      as_of=enriched["provenance"].get("as_of"),
                                      scope="workspace.research-strategy",
                                      error=enriched.get("error"),
                                      readiness="RESEARCH_ONLY")
            enrich_data = enriched["data"]
        size_payload = {
            "screen_id": screen_id, "now": fields["now"],
            "portfolio_notional": fields["portfolio_notional"],
            "max_name_notional": fields["max_name_notional"],
            "lot_size": fields["lot_size"],
        }
        for key in ("max_age_seconds", "vol_scale", "target_volatility", "max_expected_shortfall",
                    "regime_short_bars", "regime_long_bars", "max_gross_exposure",
                    "max_adv_participation", "adv_lookback_bars", "previous_size_id",
                    "max_size_turnover", "annualization"):
            if key in fields:
                size_payload[key] = fields[key]
        sized = self.size(size_payload).to_dict()
        if sized["state"] != State.AVAILABLE.value or not isinstance(sized.get("data"), dict):
            return Contract.admit(sized["state"], sized.get("data"),
                                  source="persisted-research-strategy",
                                  classification=sized["provenance"]["classification"],
                                  evidence_state=sized["provenance"]["evidence_state"],
                                  as_of=sized["provenance"].get("as_of"),
                                  scope="workspace.research-strategy",
                                  error=sized.get("error"),
                                  readiness="RESEARCH_ONLY")
        scan_data = None
        if "options_run_ids" in fields:
            scanned = self.screens.scan_options({
                "screen_id": screen_id, "options_run_ids": fields["options_run_ids"], "decision_at": fields["now"],
            }).to_dict()
            if scanned["state"] != State.AVAILABLE.value or not isinstance(scanned.get("data"), dict):
                return Contract.admit(scanned["state"], scanned.get("data"),
                                      source="persisted-research-strategy",
                                      classification=scanned["provenance"]["classification"],
                                      as_of=scanned["provenance"].get("as_of"),
                                      scope="workspace.research-strategy",
                                      error=scanned.get("error"),
                                      readiness="RESEARCH_ONLY")
            scan_data = scanned["data"]
        body = {
            "schema_version": WATCH,
            "as_of": sized["data"]["as_of"],
            "dataset_id": monitor["dataset_id"],
            "monitor_id": monitor["monitor_id"],
            "screen_id": screen_id,
            "size_id": sized["data"]["size_id"],
            "enrichment_id": enrich_data.get("enrichment_id") if enrich_data is not None else None,
            "scan_id": scan_data["scan_id"] if scan_data is not None else None,
            "source": monitor["source"],
            "input_classification": monitor["input_classification"],
            "timeline": monitor["timeline"],
            "size_metrics": sized["data"]["metrics"],
            "fi_metrics": enrich_data["metrics"] if enrich_data is not None else None,
            "options_metrics": scan_data["metrics"] if scan_data is not None else None,
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "SIMULATED_PLAN",
            "metrics": {
                "screens": monitor["metrics"]["screens"],
                "timing_entries": monitor["metrics"]["timing_entries"],
                "timing_exits": monitor["metrics"]["timing_exits"],
                "sized_names": sized["data"]["metrics"]["names"],
                "fi_matched": (enrich_data["metrics"]["matched_count"] if enrich_data is not None else 0),
                "options_actionable": (scan_data["metrics"]["actionable"] if scan_data is not None else 0),
                "trading_approved": False,
            },
            "notes": [
                "Watch pass chains monitor → optional FI enrich → size → optional options scan.",
                "It is not a live market subscription or broker order path.",
                "Trading stays unapproved.",
            ],
        }
        if isinstance(payload, _ScheduledRequest):
            body["schedule_dispatch"] = payload.evidence()
        identity = _hash(body)
        document = {**body, "watch_id": identity}
        self._path("watches").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("watches/" + identity + ".json"), dumps(document).encode())
        return self._contract(document, title="Unapproved research opportunity watch pass",
                              model_version=WATCH,
                              evidence="HASH_VERIFIED_RESEARCH_OPPORTUNITY_WATCH",
                              identity_key="watch_id")

    def load_watch(self, watch_id: str) -> dict[str, Any]:
        identity = sha256(watch_id)
        path = self._path("watches/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research watch unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "watch_id"}
        if document.get("watch_id") != identity or _hash(body) != identity or body.get("schema_version") != WATCH:
            raise ValueError("research watch artifact integrity mismatch")
        return document

    def replay_watch(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"watch_id"}, {"watch_id"})
        try:
            document = self.load_watch(payload["watch_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document, title="Unapproved research opportunity watch pass",
                              model_version=WATCH,
                              evidence="HASH_VERIFIED_RESEARCH_OPPORTUNITY_WATCH",
                              identity_key="watch_id")

    def _outcome_panel(self, dataset: dict[str, Any], fields: dict[str, Any], decision: str) -> tuple[dict[str, Any], pd.Timestamp]:
        outcome = (PersistedDatasetWorkspace(self.base_dir).load(fields["outcome_dataset_id"])
                   if "outcome_dataset_id" in fields else dataset)
        at = _evidence_clock(fields.get("now", decision), outcome, {"as_of": decision})
        if any(dataset["request"][key] != outcome["request"].get(key)
               for key in dataset["request"] if key not in {"as_of", "end"}):
            raise ValueError("outcome dataset must preserve the decision panel source, universe and return conventions")
        return outcome, at

    def exit_eval(self, payload: dict[str, Any], *, _verify_id: str | None = None) -> Contract:
        """Historical stop-loss / take-profit path evaluation on saved research sizes.

        Uses the saved dataset return panel after the size decision clock.
        Results are research-only path diagnostics, not broker exits.
        """
        fields = _fields(payload, {"size_id", "now", "outcome_dataset_id", "stop_loss_pct", "take_profit_pct", "horizon_bars"},
                         {"size_id", "stop_loss_pct", "take_profit_pct", "horizon_bars"})
        stop = _positive(fields["stop_loss_pct"], "stop_loss_pct")
        take = _positive(fields["take_profit_pct"], "take_profit_pct")
        if stop > Decimal("1") or take > Decimal("5"):
            raise ValueError("stop_loss_pct or take_profit_pct exceeds the research bound")
        horizon = integer(fields["horizon_bars"], "horizon_bars", 1, 252)
        try:
            sized = self.load_size(fields["size_id"])
            dataset = PersistedDatasetWorkspace(self.base_dir).load(sized["dataset_id"])
            outcome_dataset, at = self._outcome_panel(dataset, fields, sized["as_of"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if self._invalidation_hits(screen_id=sized["screen_id"], size_id=sized["size_id"], as_of=at):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        panel = pd.DataFrame(outcome_dataset["panel_rows"])
        if "return_1" not in panel or "timestamp" not in panel:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        decision = aware_timestamp(sized["as_of"])
        grid = panel.pivot(index="timestamp", columns="instrument_id", values="return_1")
        grid.index = pd.to_datetime(grid.index, utc=True)
        window = grid.loc[(grid.index > decision) & (grid.index <= at)].sort_index().head(horizon)
        closes = panel.pivot(index="timestamp", columns="instrument_id", values="raw_close")
        closes.index = pd.to_datetime(closes.index, utc=True)
        raw = dataset["request"]["adjustment"] == "RAW"
        rows_out = []
        for row in sized["rows"]:
            symbol = row["instrument_id"]
            rows_out.append(close_path(row, window.reindex(columns=[symbol])[symbol],
                                      closes.reindex(index=window.index, columns=[symbol])[symbol],
                                      raw=raw, horizon=horizon, stop=stop, take=take))
        counts = {key: sum(1 for row in rows_out if row["outcome"] == key)
                  for key in ("STOP_LOSS", "TAKE_PROFIT", "HORIZON", "NO_FORWARD_PATH", "PARTIAL_PATH")}
        body = {
            "schema_version": EXIT_EVAL,
            "as_of": at.isoformat(),
            "decision_as_of": sized["as_of"],
            "outcome_dataset_id": outcome_dataset["dataset_id"],
            "mark_method": "FROZEN_RAW_ENTRY_V2" if raw else "CHAINED_ADJUSTED_RETURNS_V2",
            "return_basis": "SIGNED_FIXED_UNITS_FROM_ENTRY_CLOSE_EXCLUDING_COSTS",
            "dataset_id": sized["dataset_id"],
            "screen_id": sized["screen_id"],
            "size_id": sized["size_id"],
            "source": sized["source"],
            "input_classification": sized["input_classification"],
            "request": {
                "stop_loss_pct": str(stop), "take_profit_pct": str(take),
                "horizon_bars": horizon,
            },
            "rows": rows_out,
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "MODEL_ESTIMATE",
            "metrics": {**counts, "names": len(rows_out), "trading_approved": False},
            "notes": [
                "Raw paths use the sized entry and subsequent unadjusted closes. Adjusted paths chain saved returns.",
                "Extrema include the entry and observed closes through exit. Intrabar moves and fills are unknown.",
                "Stops and targets are research barriers on path returns; they are not broker orders.",
                "Missing forward paths remain NO_FORWARD_PATH and are never filled with zeros.",
            ],
        }
        identity = _hash(body)
        document = {**body, "exit_eval_id": identity}
        if _verify_id is not None:
            if identity != _verify_id or self.load_exit_eval(_verify_id) != document:
                raise ValueError("saved exit_eval differs from rebuilt schedule evidence")
        else:
            self._path("exit-evals").mkdir(parents=True, exist_ok=True)
            write_immutable(self._path("exit-evals/" + identity + ".json"), dumps(document).encode())
        return self._contract(document, title="Unapproved research stop/take-profit evaluation",
                              model_version=EXIT_EVAL,
                              evidence="HASH_VERIFIED_RESEARCH_EXIT_EVALUATION",
                              identity_key="exit_eval_id")

    def load_exit_eval(self, exit_eval_id: str) -> dict[str, Any]:
        identity = sha256(exit_eval_id)
        path = self._path("exit-evals/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research exit evaluation unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "exit_eval_id"}
        if (document.get("exit_eval_id") != identity or _hash(body) != identity
                or body.get("schema_version") != EXIT_EVAL):
            raise ValueError("research exit evaluation integrity mismatch")
        return document

    def replay_exit_eval(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"exit_eval_id"}, {"exit_eval_id"})
        try:
            document = self.load_exit_eval(payload["exit_eval_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document, title="Unapproved research stop/take-profit evaluation",
                              model_version=EXIT_EVAL,
                              evidence="HASH_VERIFIED_RESEARCH_EXIT_EVALUATION",
                              identity_key="exit_eval_id")

    def feedback(self, payload: dict[str, Any], *, _verify_id: str | None = None) -> Contract:
        """Aggregate historical exit-eval outcomes into research performance feedback."""
        fields = _fields(payload, {"exit_eval_ids"}, {"exit_eval_ids"})
        ids = fields["exit_eval_ids"]
        if not isinstance(ids, list) or not 1 <= len(ids) <= 32 or len(set(ids)) != len(ids):
            raise ValueError("feedback requires one to thirty-two distinct exit evaluation identities")
        evaluations: list[dict[str, Any]] = []
        try:
            for identity in ids:
                evaluations.append(self.load_exit_eval(identity))
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        dataset_ids = {item["dataset_id"] for item in evaluations}
        if len(dataset_ids) != 1:
            raise ValueError("exit evaluations must share one dataset identity")
        if len({item["size_id"] for item in evaluations}) != len(evaluations):
            raise ValueError("duplicate position book in exit feedback")
        if len({dumps(item["request"]) for item in evaluations}) != 1 or len({
                (item.get("return_basis", "LEGACY_SIGNED_PERIOD_COMPOUNDING"), item.get("mark_method")) for item in evaluations}) != 1:
            raise ValueError("exit feedback requires comparable barriers, horizons and return conventions")
        totals = {"STOP_LOSS": 0, "TAKE_PROFIT": 0, "HORIZON": 0, "NO_FORWARD_PATH": 0, "PARTIAL_PATH": 0, "names": 0}
        path_returns: list[float] = []
        for item in evaluations:
            for key in ("STOP_LOSS", "TAKE_PROFIT", "HORIZON", "NO_FORWARD_PATH", "PARTIAL_PATH"):
                totals[key] += int(item["metrics"].get(key, 0))
            totals["names"] += int(item["metrics"].get("names", 0))
            for row in item["rows"]:
                if row["outcome"] in {"STOP_LOSS", "TAKE_PROFIT", "HORIZON"} and row.get("path_return") is not None:
                    path_returns.append(float(row["path_return"]))
        observed = totals["STOP_LOSS"] + totals["TAKE_PROFIT"] + totals["HORIZON"]
        mean_path = (sum(path_returns) / len(path_returns)) if path_returns else None
        body = {
            "schema_version": FEEDBACK,
            "as_of": max(aware_timestamp(item["as_of"]) for item in evaluations).isoformat(),
            "dataset_id": next(iter(dataset_ids)),
            "exit_eval_ids": [sha256(i) for i in ids],
            "source": evaluations[-1]["source"],
            "input_classification": evaluations[-1]["input_classification"],
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "MODEL_ESTIMATE",
            "metrics": {
                **totals,
                "evaluations": len(evaluations),
                "observed_paths": observed,
                "take_profit_rate": (totals["TAKE_PROFIT"] / observed) if observed else None,
                "stop_loss_rate": (totals["STOP_LOSS"] / observed) if observed else None,
                "mean_path_return": mean_path,
                "trading_approved": False,
            },
            "notes": [
                "Feedback aggregates saved exit-eval path outcomes only.",
                "Rates are descriptive research diagnostics, not calibrated expectancy.",
                "No broker order or trading approval is established.",
            ],
        }
        identity = _hash(body)
        document = {**body, "feedback_id": identity}
        if _verify_id is not None:
            if identity != _verify_id or self.load_feedback(_verify_id) != document:
                raise ValueError("saved feedback differs from rebuilt schedule evidence")
        else:
            self._path("feedback").mkdir(parents=True, exist_ok=True)
            write_immutable(self._path("feedback/" + identity + ".json"), dumps(document).encode())
        return self._contract(document, title="Unapproved research strategy performance feedback",
                              model_version=FEEDBACK,
                              evidence="HASH_VERIFIED_RESEARCH_STRATEGY_FEEDBACK",
                              identity_key="feedback_id")

    def load_feedback(self, feedback_id: str) -> dict[str, Any]:
        identity = sha256(feedback_id)
        path = self._path("feedback/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research strategy feedback unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "feedback_id"}
        if (document.get("feedback_id") != identity or _hash(body) != identity
                or body.get("schema_version") != FEEDBACK):
            raise ValueError("research strategy feedback integrity mismatch")
        return document

    def replay_feedback(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"feedback_id"}, {"feedback_id"})
        try:
            document = self.load_feedback(payload["feedback_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document, title="Unapproved research strategy performance feedback",
                              model_version=FEEDBACK,
                              evidence="HASH_VERIFIED_RESEARCH_STRATEGY_FEEDBACK",
                              identity_key="feedback_id")

    def _invalidation_hits(self, *, screen_id: str | None = None,
                           size_id: str | None = None, as_of: pd.Timestamp | None = None) -> list[dict[str, Any]]:
        directory = self._path("invalidations")
        if not directory.is_dir():
            return []
        hits: list[dict[str, Any]] = []
        for path in sorted(directory.glob("*.json")):
            document = self.load_invalidation(path.stem)
            if as_of is not None and aware_timestamp(document["as_of"]) > as_of:
                continue
            if ((screen_id is not None and document.get("screen_id") == screen_id)
                    or (size_id is not None and document.get("size_id") == size_id)):
                hits.append(document)
        return hits

    def invalidate(self, payload: dict[str, Any]) -> Contract:
        """Record a research strategy invalidation that blocks later size/simulate use."""
        fields = _fields(payload, {"screen_id", "size_id", "reason", "now", "notes"},
                         {"reason", "now"})
        reason = fields["reason"]
        if reason not in _INVALIDATION_REASONS:
            raise ValueError("reason must be a supported research invalidation reason")
        if ("screen_id" in fields) == ("size_id" in fields):
            raise ValueError("invalidate requires exactly one of screen_id or size_id")
        screen_id = None
        size_id = None
        dataset_id = None
        source = None
        input_classification = None
        try:
            if "size_id" in fields:
                sized = self.load_size(fields["size_id"])
                _evidence_clock(fields["now"], sized)
                size_id = sized["size_id"]
                screen_id = sized["screen_id"]
                dataset_id = sized["dataset_id"]
                source = sized["source"]
                input_classification = sized["input_classification"]
            else:
                screen = self.screens.load(fields["screen_id"])
                _evidence_clock(fields["now"], screen)
                screen_id = screen["screen_id"]
                dataset_id = screen["dataset_id"]
                source = screen["source"]
                input_classification = screen["input_classification"]
            if reason == "SIGNAL_EXPIRED" and not screen_expired(self.screens.load(screen_id), fields["now"]):
                raise ValueError("SIGNAL_EXPIRED requires an expired research screen")
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if self._invalidation_hits(screen_id=screen_id, size_id=size_id):
            raise ValueError("research strategy lineage is already invalidated")
        notes = fields.get("notes")
        if notes is not None and (not isinstance(notes, str) or not 1 <= len(notes) <= 240):
            raise ValueError("notes must be a short string when provided")
        body = {
            "schema_version": INVALIDATION,
            "as_of": aware_timestamp(fields["now"]).isoformat(),
            "dataset_id": dataset_id,
            "screen_id": screen_id,
            "size_id": size_id,
            "reason": reason,
            "source": source,
            "input_classification": input_classification,
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "MODEL_ESTIMATE",
            "usable_for_simulation": False,
            "metrics": {"trading_approved": False},
            "notes": [
                "Invalidation permanently blocks later size and simulate ops on this lineage.",
                "It does not cancel offline OMS intents or approve trading.",
                *([notes] if notes else []),
            ],
        }
        identity = _hash(body)
        document = {**body, "invalidation_id": identity}
        self._path("invalidations").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("invalidations/" + identity + ".json"), dumps(document).encode())
        return self._contract(document, title="Unapproved research strategy invalidation",
                              model_version=INVALIDATION,
                              evidence="HASH_VERIFIED_RESEARCH_STRATEGY_INVALIDATION",
                              identity_key="invalidation_id")

    def load_invalidation(self, invalidation_id: str) -> dict[str, Any]:
        identity = sha256(invalidation_id)
        path = self._path("invalidations/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research strategy invalidation unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "invalidation_id"}
        if (document.get("invalidation_id") != identity or _hash(body) != identity
                or body.get("schema_version") != INVALIDATION):
            raise ValueError("research strategy invalidation integrity mismatch")
        return document

    def replay_invalidation(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"invalidation_id"}, {"invalidation_id"})
        try:
            document = self.load_invalidation(payload["invalidation_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document, title="Unapproved research strategy invalidation",
                              model_version=INVALIDATION,
                              evidence="HASH_VERIFIED_RESEARCH_STRATEGY_INVALIDATION",
                              identity_key="invalidation_id")

    def schedule(self, payload: dict[str, Any]) -> Contract:
        """Persist a bounded research scan schedule for explicit later ticks.

        Cadence is advisory. Nothing runs in the background; each tick must be
        requested. Broker connectivity stays disabled.
        """
        fields = _fields(payload, {"action", "cadence_seconds", "now", "request", "max_ticks",
                                   "exit_eval", "stop_loss_pct", "take_profit_pct", "horizon_bars",
                                   "feedback_every_n_ticks",
                                   "min_ic_ir", "min_ic_half_life_steps", "alpha_decay_action", "min_qualified_weight_bps",
                                   "cost_rebalance", "rebalance_mode", "min_trade_notional",
                                   "max_one_way_bps", "max_cost_nav", "alpha_scale",
                                   "factor_exposure", "n_factors", "min_obs", "lookback",
                                   "shrinkage", "max_ex_ante_vol", "max_systematic_share",
                                   "annualization", "factor_breach_action",
                                   "factor_rebalance", "factor_rebalance_mode",
                                   "materialize_rebalance", "factor_attribution",
                                   "attribution_horizon_bars"},
                         {"action", "cadence_seconds", "now", "request"})
        action = fields["action"]
        if action not in _SCHEDULE_ACTIONS:
            raise ValueError("schedule action must be cycle or watch")
        cadence = integer(fields["cadence_seconds"], "cadence_seconds", 60, 86_400)
        maximum = integer(fields.get("max_ticks", 32), "max_ticks", 1, 128)
        request = fields["request"]
        if not isinstance(request, dict) or "now" in request:
            raise ValueError("schedule request must be an object without a now clock")
        _sizing_controls(request, cycle=action == "cycle")
        if action == "cycle":
            _cycle_factor_policy(request)
        if "annualization" in request:
            integer(request["annualization"], "annualization", 1, 1000000)
            if "annualization" in fields and fields["annualization"] != request["annualization"]:
                raise ValueError("factor and cycle annualization must agree")
        if "annualization" in fields:
            integer(fields["annualization"], "annualization", 1, 1000000)
        if "ttl_seconds" in request:
            integer(request["ttl_seconds"], "ttl_seconds", 1, 366 * 86400)
        do_exit = fields.get("exit_eval", False)
        if not isinstance(do_exit, bool):
            raise ValueError("exit_eval must be a boolean")
        feedback_every = integer(fields.get("feedback_every_n_ticks", 0), "feedback_every_n_ticks", 0, 32)
        if feedback_every and not do_exit:
            raise ValueError("feedback_every_n_ticks requires exit_eval")
        exit_request = None
        if do_exit:
            for key in ("stop_loss_pct", "take_profit_pct", "horizon_bars"):
                if key not in fields:
                    raise ValueError(f"exit_eval requires {key}")
            stop = _positive(fields["stop_loss_pct"], "stop_loss_pct")
            take = _positive(fields["take_profit_pct"], "take_profit_pct")
            if stop > Decimal("1") or take > Decimal("5"):
                raise ValueError("stop_loss_pct or take_profit_pct exceeds the research bound")
            horizon = integer(fields["horizon_bars"], "horizon_bars", 1, 252)
            exit_request = {
                "stop_loss_pct": str(stop),
                "take_profit_pct": str(take),
                "horizon_bars": horizon,
            }
        do_rebalance = fields.get("cost_rebalance", False)
        if not isinstance(do_rebalance, bool):
            raise ValueError("cost_rebalance must be a boolean")
        rebalance_modes = frozenset({"SKIP_BELOW_COST", "SHRINK_TO_COST", "ALPHA_COST_GATE"})
        rebalance_request: dict[str, Any] | None = None
        if do_rebalance:
            mode = fields.get("rebalance_mode", "SKIP_BELOW_COST")
            if mode not in rebalance_modes:
                raise ValueError(
                    "rebalance_mode must be SKIP_BELOW_COST, SHRINK_TO_COST, or ALPHA_COST_GATE")
            rebalance_request = {"mode": mode}
            for key in ("min_trade_notional", "max_one_way_bps", "max_cost_nav", "alpha_scale"):
                if key in fields:
                    rebalance_request[key] = fields[key]
        do_factor = fields.get("factor_exposure", False)
        if not isinstance(do_factor, bool):
            raise ValueError("factor_exposure must be a boolean")
        factor_request: dict[str, Any] | None = None
        if do_factor:
            factor_request = {}
            if "annualization" in request:
                factor_request["annualization"] = request["annualization"]
            for key in ("n_factors", "min_obs", "lookback", "shrinkage",
                        "max_ex_ante_vol", "max_systematic_share", "annualization"):
                if key in fields:
                    factor_request[key] = fields[key]
        if action == "cycle":
            if not do_factor and {"max_ex_ante_vol", "max_systematic_share"}.intersection(fields):
                raise ValueError("scheduled exposure thresholds require factor_exposure")
            if "max_ex_ante_vol" in fields and _positive(fields["max_ex_ante_vol"], "max_ex_ante_vol") > 5:
                raise ValueError("max_ex_ante_vol exceeds the research bound")
            if "max_systematic_share" in fields and _positive(fields["max_systematic_share"], "max_systematic_share") > 1:
                raise ValueError("max_systematic_share exceeds one")
            if factor_request and "max_ex_ante_vol" in factor_request:
                inherited = inherit_fill_policy(factor_request, request.get("fill_risk"))
                if request.get("factor_rebalance"):
                    inherit_fill_policy(request, inherited)
        factor_breach_action = fields.get("factor_breach_action", "soft_skip")
        if factor_breach_action not in {"soft_skip", "invalidate"}:
            raise ValueError("factor_breach_action must be soft_skip or invalidate")
        if factor_breach_action == "invalidate" and not do_factor:
            raise ValueError("factor_breach_action invalidate requires factor_exposure")
        if (do_factor and factor_breach_action and "factor_breach_action" in fields
                and not any(key in (factor_request or {})
                            for key in ("max_ex_ante_vol", "max_systematic_share"))):
            # Soft-stop needs at least one research breach bound to evaluate.
            raise ValueError(
                "factor_breach_action requires max_ex_ante_vol or max_systematic_share")
        do_attr = fields.get("factor_attribution", False)
        if not isinstance(do_attr, bool):
            raise ValueError("factor_attribution must be a boolean")
        attribution_request: dict[str, Any] | None = None
        if do_attr:
            horizon_raw = fields.get("attribution_horizon_bars")
            if horizon_raw is None and exit_request is not None:
                horizon_raw = exit_request["horizon_bars"]
            if horizon_raw is None and "horizon_bars" in fields:
                horizon_raw = fields["horizon_bars"]
            if horizon_raw is None:
                raise ValueError(
                    "factor_attribution requires attribution_horizon_bars or horizon_bars")
            attr_horizon = integer(horizon_raw, "attribution_horizon_bars", 1, 252)
            attribution_request = {"horizon_bars": attr_horizon}
            if "annualization" in request:
                attribution_request["annualization"] = request["annualization"]
            for key in ("n_factors", "min_obs", "lookback", "shrinkage", "annualization"):
                if key in fields:
                    attribution_request[key] = fields[key]
        do_factor_reb = fields.get("factor_rebalance", False)
        if not isinstance(do_factor_reb, bool):
            raise ValueError("factor_rebalance must be a boolean")
        factor_reb_modes = frozenset({"SHRINK_TO_VOL"})
        factor_reb_request: dict[str, Any] | None = None
        if do_factor_reb:
            mode = fields.get("factor_rebalance_mode", "SHRINK_TO_VOL")
            if mode not in factor_reb_modes:
                raise ValueError("factor_rebalance_mode must be SHRINK_TO_VOL")
            if "max_ex_ante_vol" not in fields:
                raise ValueError("factor_rebalance requires max_ex_ante_vol")
            factor_reb_request = {"mode": mode, "max_ex_ante_vol": fields["max_ex_ante_vol"]}
            if "annualization" in request:
                factor_reb_request["annualization"] = request["annualization"]
            for key in ("n_factors", "min_obs", "lookback", "shrinkage",
                        "max_systematic_share", "annualization"):
                if key in fields:
                    factor_reb_request[key] = fields[key]
        do_materialize = fields.get("materialize_rebalance", False)
        if not isinstance(do_materialize, bool):
            raise ValueError("materialize_rebalance must be a boolean")
        if do_materialize and not (do_rebalance or do_factor_reb):
            raise ValueError("materialize_rebalance requires cost_rebalance or factor_rebalance")
        decay_action = fields.get("alpha_decay_action", "soft_skip")
        if decay_action not in {"soft_skip", "invalidate"}:
            raise ValueError("alpha_decay_action must be soft_skip or invalidate")
        min_ir = fields.get("min_ic_ir")
        if min_ir is not None:
            if isinstance(min_ir, bool) or not isinstance(min_ir, (str, float, int)):
                raise ValueError("min_ic_ir must be a finite decimal")
            min_ir = float(min_ir)
            if not np.isfinite(min_ir):
                raise ValueError("min_ic_ir must be a finite decimal")
        min_hl = fields.get("min_ic_half_life_steps")
        if min_hl is not None:
            if isinstance(min_hl, bool) or not isinstance(min_hl, (str, float, int)):
                raise ValueError("min_ic_half_life_steps must be positive")
            min_hl = float(min_hl)
            if not np.isfinite(min_hl) or not (min_hl > 0):
                raise ValueError("min_ic_half_life_steps must be positive")
        origin = aware_timestamp(fields["now"])
        body = {
            "schema_version": SCHEDULE,
            "as_of": origin.isoformat(),
            "dataset_id": request.get("dataset_id") or request.get("run_ids") or "schedule",
            "action": action,
            "cadence_seconds": cadence,
            "max_ticks": maximum,
            "ticks_completed": 0,
            "next_due": origin.isoformat(),
            "request": request,
            "exit_eval": do_exit,
            "exit_eval_request": exit_request,
            "feedback_every_n_ticks": feedback_every,
            "cost_rebalance": do_rebalance,
            "cost_rebalance_request": rebalance_request,
            "factor_exposure": do_factor,
            "factor_exposure_request": factor_request,
            "factor_breach_action": factor_breach_action if do_factor else None,
            "factor_attribution": do_attr,
            "factor_attribution_request": attribution_request,
            "factor_rebalance": do_factor_reb,
            "factor_rebalance_request": factor_reb_request,
            "materialize_rebalance": do_materialize,
            "min_ic_ir": min_ir,
            "min_ic_half_life_steps": min_hl,
            "alpha_decay_action": decay_action,
            "source": "persisted-research-strategy-schedule",
            "input_classification": "MODEL_ESTIMATE",
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "MODEL_ESTIMATE",
            "metrics": {"ticks_completed": 0, "exit_eval": do_exit,
                        "feedback_every_n_ticks": feedback_every,
                        "cost_rebalance": do_rebalance,
                        "factor_exposure": do_factor,
                        "factor_attribution": do_attr,
                        "factor_rebalance": do_factor_reb,
                        "materialize_rebalance": do_materialize,
                        "factor_breach_gated": bool(
                            do_factor and factor_request
                            and any(key in factor_request
                                    for key in ("max_ex_ante_vol", "max_systematic_share"))),
                        "alpha_decay_gated": min_ir is not None or min_hl is not None,
                        "trading_approved": False},
            "notes": [
                "Schedules are durable research plans; ticks are explicit and CPU-local.",
                "Optional exit_eval runs stop/take path diagnostics on each tick size_id.",
                "Optional feedback_every_n_ticks aggregates successful exit-evals into research feedback.",
                "Optional cost_rebalance proposes KEEP/TRADE/SKIP/SHRINK from each tick size+TCA.",
                "Optional factor_exposure attributes PCA risk on each tick size_id.",
                "Optional factor_breach_action soft-stops or invalidates when exposure breaches trip.",
                "Optional factor_attribution walks ex-post PCA path PnL on each tick size_id.",
                "Optional factor_rebalance proposes SHRINK_TO_VOL from each tick size_id.",
                "Optional materialize_rebalance promotes a cost/factor proposal into a chained size_id.",
                "Optional min_ic_ir / min_ic_half_life_steps soft-stop or invalidate when signal diagnostics decay.",
                "No background worker, broker path, or trading approval is established.",
            ],
        }
        if "min_qualified_weight_bps" in fields:
            if "run_ids" not in request or (min_ir is None and min_hl is None):
                raise ValueError("joint vote quality requires pinned runs and at least one IC threshold")
            body["min_qualified_weight_bps"] = integer(fields["min_qualified_weight_bps"], "min_qualified_weight_bps", 1, 10000)
        # Canonical model order and panel identity are fixed before creating a schedule.
        if "run_ids" in request:
            if action != "cycle" or {"dataset_id", "pair_run_id", "signal_ids"}.intersection(request):
                raise ValueError("scheduled models require a cycle with one discovery source")
            keys = {"run_ids", "lookback", "min_ic_observations", "model_budget"}
            query = {key: request[key] for key in keys if key in request}
            resolved, _, dataset = self.screens.signals.resolve_ensemble({**query, "now": origin.isoformat()})
            body["dataset_id"] = dataset["dataset_id"]
            body["request"] = {**request, "run_ids": resolved["run_ids"]}
            body["ensemble_sha256"] = _hash({"dataset_id": body["dataset_id"], "run_ids": resolved["run_ids"]})
        elif isinstance(request.get("dataset_id"), str):
            body["dataset_id"] = sha256(request["dataset_id"])
        elif isinstance(request.get("signal_ids"), list) and request["signal_ids"]:
            body["dataset_id"] = _hash(sorted(sha256(i) for i in request["signal_ids"]))
        else:
            body["dataset_id"] = _hash({"action": action, "request": request})
        identity = _hash(body)
        document = {**body, "schedule_id": identity}
        self._path("schedules").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("schedules/" + identity + ".json"), dumps(document).encode())
        return self._contract(document, title="Unapproved research strategy scan schedule",
                              model_version=SCHEDULE,
                              evidence="HASH_VERIFIED_RESEARCH_STRATEGY_SCHEDULE",
                              identity_key="schedule_id")

    def load_schedule(self, schedule_id: str) -> dict[str, Any]:
        identity = sha256(schedule_id)
        path = self._path("schedules/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research strategy schedule unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "schedule_id"}
        if (document.get("schedule_id") != identity or _hash(body) != identity
                or body.get("schema_version") != SCHEDULE):
            raise ValueError("research strategy schedule integrity mismatch")
        return document


    def _alpha_decay_tripped(self, plan: dict[str, Any], screen_id: str | None) -> dict[str, Any] | None:
        """Evaluate optional schedule alpha-decay thresholds against signal diagnostics."""
        min_ir = plan.get("min_ic_ir")
        min_hl = plan.get("min_ic_half_life_steps")
        if min_ir is None and min_hl is None:
            return None
        if not screen_id:
            return None
        action = plan.get("alpha_decay_action", "soft_skip")
        if action not in {"soft_skip", "invalidate"}:
            raise ValueError("alpha_decay_action must be soft_skip or invalidate")
        try:
            screen = self.screens.load(screen_id)
            from gig.service.signal_workspace import SignalWorkspace
            signal = SignalWorkspace(self.base_dir).load(screen["signal_id"])
        except FileNotFoundError:
            return None
        diagnostics = signal.get("diagnostics") or []
        ir_values = [float(d["ic_ir"]) for d in diagnostics
                     if d.get("ic_ir_state") == "AVAILABLE" and d.get("ic_ir") is not None]
        hl_values = [float(d["ic_half_life"]["half_life_steps"]) for d in diagnostics
                     if isinstance(d.get("ic_half_life"), dict)
                     and d["ic_half_life"].get("state") == "AVAILABLE"
                     and d["ic_half_life"].get("half_life_steps") is not None]
        tripped = False
        reasons: list[str] = []
        if min_ir is not None and ir_values and all(value < float(min_ir) for value in ir_values):
            tripped = True
            reasons.append("MIN_IC_IR")
        if min_hl is not None and hl_values and all(value < float(min_hl) for value in hl_values):
            tripped = True
            reasons.append("MIN_IC_HALF_LIFE")
        if not tripped:
            return None
        return {
            "alpha_decayed": True,
            "alpha_decay_action": action,
            "alpha_decay_reasons": reasons,
            "min_ic_ir": None if min_ir is None else float(min_ir),
            "min_ic_half_life_steps": None if min_hl is None else float(min_hl),
            "observed_ic_ir": ir_values,
            "observed_half_life_steps": hl_values,
            "signal_id": signal["signal_id"],
            "screen_id": screen["screen_id"],
        }

    @staticmethod
    def _read_attempt(path: Path, identity: str, sequence: int, due: str) -> dict:
        started = loads(path.read_bytes())
        _fields(started, {"schedule_id", "sequence", "as_of", "version"}, {"schedule_id", "sequence", "as_of"})
        if "version" in started and started["version"] not in ("bound-attempt-v2", "bound-attempt-v3"):
            raise ValueError("unsupported schedule attempt format")
        if (started["schedule_id"] != identity or type(started["sequence"]) is not int
                or started["sequence"] != sequence or aware_timestamp(started["as_of"]) < aware_timestamp(due)):
            raise ValueError("schedule attempt identity or clock mismatch")
        return started

    def _read_receipt(self, path: Path, plan: dict, started: dict) -> tuple[str, dict]:
        receipt = loads(path.read_bytes())
        keys = {"attempt", "result_id"}
        if "version" in started:
            keys.add("binding_sha256")
        _fields(receipt, keys, keys)
        if "binding_sha256" in keys and receipt["binding_sha256"] != _hash(
                {"attempt": started, "result_id": receipt["result_id"]}):
            raise ValueError("schedule receipt binding mismatch")
        if dumps(receipt["attempt"]) != dumps(started):
            raise ValueError("schedule receipt differs from the pending attempt")
        identity = sha256(receipt["result_id"])
        result = self.load_cycle(identity) if plan["action"] == "cycle" else self.load_watch(identity)
        dataset_id = plan["request"].get("dataset_id")
        if (aware_timestamp(result["as_of"]) != aware_timestamp(started["as_of"])
                or (dataset_id is not None and result["dataset_id"] != dataset_id)):
            raise ValueError("schedule result differs from its decision clock or dataset")
        _verify_dispatch(plan, started, result)
        if plan["action"] == "cycle" and started.get("version") == "bound-attempt-v3":
            pointer = path.with_name(str(started["sequence"]) + ".candidate.json")
            if loads(pointer.read_bytes()) != {"cycle_id": identity}:
                raise ValueError("schedule receipt differs from local candidate")
        return identity, result

    def schedule_recovery(self, payload: dict[str, Any]) -> Contract:
        fields = _fields(payload, {"schedule_id"}, {"schedule_id"})
        identity = sha256(fields["schedule_id"])
        try:
            plan = self.load_schedule_state(identity)
        except FileNotFoundError:
            if self._path("schedules/" + identity + ".json").is_file():
                raise ValueError("committed schedule evidence is missing") from None
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        sequence = plan["ticks_completed"] + 1
        stem = f"schedule-attempts/{identity}/{sequence}"
        intent, receipt = self._path(stem + ".intent.json"), self._path(stem + ".result.json")
        has_intent, has_receipt = intent.is_file(), receipt.is_file()
        result_id = attempt_clock = receipt_integrity = None
        pointer = self._path(stem + ".candidate.json")
        has_pointer = pointer.is_file()
        candidate = None
        status = "NO_PENDING_MARKER"
        if has_intent:
            try:
                started = self._read_attempt(intent, identity, sequence, plan["next_due"])
            except FileNotFoundError:
                return self._inspection_changed(identity)
            attempt_clock = started["as_of"]
            status = "CYCLE_EFFECTS_UNCONFIRMED" if plan["action"] == "cycle" else "WATCH_RESULT_UNCONFIRMED"
            if has_pointer and started.get("version") == "bound-attempt-v3":
                if plan["action"] != "cycle":
                    raise ValueError("watch cannot produce a cycle pointer")
                try:
                    value = _fields(loads(pointer.read_bytes()), {"cycle_id"}, {"cycle_id"})
                    saved = self.load_cycle(value["cycle_id"])
                    _verify_dispatch(plan, started, saved)
                    candidate = {"cycle_id": saved["cycle_id"], "strategy_id": saved["strategy_id"],
                                 "prepared_client_ids": saved["prepared_client_ids"],
                                 "recorded_fills": len(saved["fills"]), "status": "LOCAL_RESULT_ONLY"}
                except FileNotFoundError:
                    status = "CANDIDATE_EVIDENCE_MISSING"
            if has_receipt:
                try:
                    result_id, _ = self._read_receipt(receipt, plan, started)
                    if candidate and candidate["cycle_id"] != result_id:
                        raise ValueError("schedule receipt differs from local candidate")
                    status = "RESULT_VERIFIED_PROGRESS_PENDING"
                    receipt_integrity = "ATTEMPT_RESULT_DIGEST_VERIFIED" if "version" in started else "LEGACY_RECEIPT"
                except FileNotFoundError:
                    status = "RECEIPT_RESULT_MISSING"
        elif has_receipt or has_pointer:
            if intent.is_file():
                return self._inspection_changed(identity)
            raise ValueError("schedule result receipt lacks its start marker")
        commitments = None
        if plan.get("ensemble_sha256") and plan.get("last_tick_id"):
            tick = self._schedule_tick_document(plan["last_tick_id"])
            commitments = self.allocations.inspect_commitments(self.load_cycle(tick["cycle_id"]))
        latest = self.load_schedule_state(identity)
        if (latest.get("last_tick_id") != plan.get("last_tick_id") or
                latest.get("preparation_stop") != plan.get("preparation_stop") or
                (intent.is_file(), receipt.is_file(), pointer.is_file()) != (has_intent, has_receipt, has_pointer)):
            return self._inspection_changed(identity)
        stopped = plan.get("preparation_stop") or plan.get("alpha_decayed") or plan.get("factor_breached")
        budget_remaining = plan["max_ticks"] - plan["ticks_completed"]
        schedule_state = "STOPPED_BY_RISK_POLICY" if stopped else "BUDGET_EXHAUSTED" if budget_remaining == 0 else "OPEN"
        watch_receipt = None
        if plan["action"] == "watch" and plan.get("last_tick_id"):
            last = self._schedule_tick_document(plan["last_tick_id"])
            if last["schedule_id"] != identity or last["action"] != "watch" or last["tick_index"] != plan["ticks_completed"]:
                raise ValueError("watch receipt differs from committed schedule")
            last_watch = self.load_watch(last["watch_id"])
            if last_watch["screen_id"] != last["screen_id"]:
                raise ValueError("watch selection differs from committed screen")
            watch_receipt = {"watch_id": last["watch_id"], "screen_id": last["screen_id"],
                             "size_id": last["size_id"], "as_of": last_watch["as_of"],
                             "signal_id": self.screens.load(last["screen_id"])["signal_id"]}
        data = {"schedule_id": identity, "preparation_stop": plan.get("preparation_stop"), "last_watch": watch_receipt, "recovery_status": status, "schedule_state": schedule_state, "action": plan["action"],
                "committed_ticks": plan["ticks_completed"], "last_committed_tick_id": plan.get("last_tick_id"),
                "tick_budget": plan["max_ticks"], "next_sequence": sequence if schedule_state == "OPEN" or has_intent else None, "attempt_clock": attempt_clock,
                "next_due": plan["next_due"], "result_id": result_id, "receipt_present": has_receipt,
                "receipt_integrity": receipt_integrity, "local_candidate": candidate,
                "alpha_decay_stop": plan.get("alpha_decayed", False), "factor_breach_stop": plan.get("factor_breached", False),
                "writer_liveness": "UNKNOWN", "oms_effects_reconciled": False, "trading_approved": False}
        if commitments is not None:
            data["last_cycle_commitments"] = commitments
        return Contract.admit(State.AVAILABLE, data, source="persisted-research-strategy", classification="SNAPSHOT",
                              scope="workspace.research-strategy", model_identity=identity,
                              evidence_state="READ_ONLY_SCHEDULE_INSPECTION", readiness="RESEARCH_ONLY")

    @staticmethod
    def _inspection_changed(identity: str) -> Contract:
        return Contract.admit(State.UNKNOWN, None, source="persisted-research-strategy", classification="UNKNOWN",
                              scope="workspace.research-strategy", model_identity=identity,
                              evidence_state="SCHEDULE_CHANGED_DURING_INSPECTION")

    def tick_schedule(self, payload: dict[str, Any], *, _watch_after: int | None = None) -> Contract:
        """Run one due schedule action and persist a tick receipt.

        If ``now`` is before ``next_due``, returns STALE without executing.
        After ``max_ticks``, further ticks are UNAVAILABLE.
        """
        fields = _fields(payload, {"schedule_id", "now"}, {"schedule_id", "now"})
        identity = sha256(fields["schedule_id"])
        clock = aware_timestamp(fields["now"])
        try:
            self.load_schedule(identity)
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        journal = self._path("schedules/" + identity + ".sqlite")
        with closing(sqlite3.connect(journal, timeout=0)) as connection, connection:
            try:
                connection.execute("CREATE TABLE IF NOT EXISTS progress (id INTEGER PRIMARY KEY CHECK(id=1), pointer BLOB NOT NULL)")
                connection.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                if (getattr(exc, "sqlite_errorcode", 0) & 255) != sqlite3.SQLITE_BUSY:
                    raise
                return self._uncertain_tick(identity, clock, "SCHEDULE_TICK_IN_PROGRESS")
            plan = self.load_schedule_state(identity)
            if _watch_after is not None:
                # Additional fence for the opt-in local watch process. Never
                # resume an ambiguous attempt or switch to an offline cycle.
                if plan["action"] != "watch" or plan["ticks_completed"] != _watch_after:
                    return self._uncertain_tick(identity, clock, "WATCH_PROGRESS_CHANGED")
                stem = f"schedule-attempts/{identity}/{_watch_after + 1}"
                if any(self._path(stem + suffix).exists() for suffix in (
                        ".intent.json", ".result.json", ".candidate.json")):
                    return self._uncertain_tick(identity, clock, "INSPECTION_REQUIRED")
            return self._tick_locked(plan, clock, connection)

    @staticmethod
    def _uncertain_tick(identity: str, clock: pd.Timestamp, reason: str) -> Contract:
        return Contract.admit(State.UNKNOWN, None, source="persisted-research-strategy",
                              classification="UNKNOWN", as_of=clock.isoformat(),
                              scope="workspace.research-strategy", model_identity=identity,
                              model_version=TICK, evidence_state=reason, readiness="RESEARCH_ONLY")

    def _tick_locked(self, plan: dict[str, Any], clock: pd.Timestamp, connection: sqlite3.Connection) -> Contract:

        due = aware_timestamp(plan["next_due"])
        if int(plan["ticks_completed"]) >= int(plan["max_ticks"]):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if plan.get("preparation_stop"):
            return self._uncertain_tick(plan["schedule_id"], clock, plan["preparation_stop"]["reason"])
        if plan.get("alpha_decayed"):
            return Contract.admit(
                State.STALE,
                {
                    **plan,
                    "title": "Research schedule soft-stopped after alpha decay",
                    "tick_state": "ALPHA_DECAYED",
                    "observed_at": clock.isoformat(),
                    "trading_approved": False,
                },
                source=plan["source"],
                classification="MODEL_ESTIMATE",
                as_of=clock.isoformat(),
                scope="workspace.research-strategy",
                source_identity=str(plan["dataset_id"]),
                model_identity=plan["schedule_id"],
                model_version=TICK,
                evidence_state="HASH_VERIFIED_RESEARCH_STRATEGY_SCHEDULE_TICK",
                readiness="RESEARCH_ONLY",
            )
        if plan.get("factor_breached"):
            return Contract.admit(
                State.STALE,
                {
                    **plan,
                    "title": "Research schedule soft-stopped after factor exposure breach",
                    "tick_state": "FACTOR_BREACHED",
                    "observed_at": clock.isoformat(),
                    "trading_approved": False,
                },
                source=plan["source"],
                classification="MODEL_ESTIMATE",
                as_of=clock.isoformat(),
                scope="workspace.research-strategy",
                source_identity=str(plan["dataset_id"]),
                model_identity=plan["schedule_id"],
                model_version=TICK,
                evidence_state="HASH_VERIFIED_RESEARCH_STRATEGY_SCHEDULE_TICK",
                readiness="RESEARCH_ONLY",
            )
        if clock < due:
            return Contract.admit(
                State.STALE,
                {
                    **plan,
                    "title": "Research schedule tick not yet due",
                    "tick_state": "NOT_DUE",
                    "observed_at": clock.isoformat(),
                    "trading_approved": False,
                },
                source=plan["source"],
                classification="MODEL_ESTIMATE",
                as_of=clock.isoformat(),
                scope="workspace.research-strategy",
                source_identity=str(plan["dataset_id"]),
                model_identity=plan["schedule_id"],
                model_version=TICK,
                evidence_state="HASH_VERIFIED_RESEARCH_STRATEGY_SCHEDULE_TICK",
                readiness="RESEARCH_ONLY",
            )
        # The database write lock serializes callers. The immutable start marker
        # survives a process death before SQLite can commit the progress pointer.
        sequence = int(plan["ticks_completed"]) + 1
        stem = f"schedule-attempts/{plan['schedule_id']}/{sequence}"
        intent = self._path(stem + ".intent.json")
        receipt = self._path(stem + ".result.json")
        if intent.is_file():
            started = self._read_attempt(intent, plan["schedule_id"], sequence, plan["next_due"])
            original_clock = aware_timestamp(started["as_of"])
            if clock < original_clock:
                return self._uncertain_tick(plan["schedule_id"], clock, "SCHEDULE_ATTEMPT_POSTDATES_REQUEST")
            clock = original_clock
            if plan["action"] == "cycle" and not receipt.is_file():
                return self._uncertain_tick(plan["schedule_id"], clock, "OFFLINE_CYCLE_RECONCILIATION_REQUIRED")
        else:
            if receipt.is_file() or self._path(stem + ".candidate.json").is_file():
                raise ValueError("schedule result receipt lacks its start marker")
            started = {"schedule_id": plan["schedule_id"], "sequence": sequence, "as_of": clock.isoformat(),
                       "version": "bound-attempt-v3"}
            write_immutable(intent, dumps(started).encode())
        request = _ScheduledRequest(plan, started)
        resume_result = receipt.is_file()
        if resume_result:
            try:
                _, saved_result = self._read_receipt(receipt, plan, started)
            except FileNotFoundError:
                return self._uncertain_tick(plan["schedule_id"], clock, "SCHEDULE_RESULT_UNAVAILABLE")
            result_contract = self._contract(saved_result, identity_key=plan["action"] + "_id")
        else:
            result_contract = self.cycle(request) if plan["action"] == "cycle" else self.watch(request)
        if request.stop is not None:
            # Only the pre-OMS gate can set this field. A denied decision
            # consumes no tick. Persist the reason under the same writer lock.
            connection.execute("CREATE TABLE preparation_stop (id INTEGER PRIMARY KEY CHECK(id=1), evidence BLOB NOT NULL)")
            payload = dumps({"stop": request.stop, "sha256": _hash(request.stop)}).encode()
            connection.execute("INSERT INTO preparation_stop VALUES (1, ?)", (payload,))
            intent.unlink()
            return result_contract
        executed = result_contract.to_dict()
        if executed["state"] != State.AVAILABLE.value or not isinstance(executed.get("data"), dict):
            # A normal non-admission may be retried with newly available data.
            # An interrupted/raised offline action retains its uncertainty fence.
            intent.unlink()
            return Contract.admit(executed["state"], executed.get("data"),
                                  source="persisted-research-strategy",
                                  classification=executed["provenance"]["classification"],
                                  as_of=executed["provenance"].get("as_of"),
                                  evidence_state=executed["provenance"]["evidence_state"],
                                  scope="workspace.research-strategy",
                                  error=executed.get("error"),
                                  readiness="RESEARCH_ONLY")
        result = executed["data"]
        if not resume_result:
            _verify_dispatch(plan, started, result)
            binding = {"attempt": started, "result_id": result[plan["action"] + "_id"]}
            if "version" in started:
                binding["binding_sha256"] = _hash(binding)
            write_immutable(receipt, dumps(binding).encode())
        completed = int(plan["ticks_completed"]) + 1
        next_due = (clock + timedelta(seconds=int(plan["cadence_seconds"]))).isoformat()
        exit_eval_id = None
        feedback_id = None
        rebalance_id = None
        exit_eval_ids = list(plan.get("exit_eval_ids") or [])
        if plan.get("exit_eval") and result.get("size_id") and plan.get("exit_eval_request"):
            eval_payload = {
                "size_id": result["size_id"],
                **plan["exit_eval_request"],
            }
            evaluated = self.exit_eval(eval_payload).to_dict()
            if evaluated["state"] == State.AVAILABLE.value and isinstance(evaluated.get("data"), dict):
                exit_eval_id = evaluated["data"]["exit_eval_id"]
                fresh_evaluation = exit_eval_id not in exit_eval_ids
                if fresh_evaluation:
                    exit_eval_ids.append(exit_eval_id)
                exit_eval_ids = exit_eval_ids[-32:]
                every = int(plan.get("feedback_every_n_ticks") or 0)
                if fresh_evaluation and every > 0 and len(exit_eval_ids) >= every and completed % every == 0:
                    window = exit_eval_ids[-every:]
                    fed = self.feedback({"exit_eval_ids": window}).to_dict()
                    if fed["state"] == State.AVAILABLE.value and isinstance(fed.get("data"), dict):
                        feedback_id = fed["data"]["feedback_id"]
        if plan.get("cost_rebalance") and result.get("size_id") and plan.get("cost_rebalance_request"):
            reb_payload: dict[str, Any] = {
                "size_id": result["size_id"],
                "now": clock.isoformat(),
                **plan["cost_rebalance_request"],
            }
            if result.get("cost_id"):
                reb_payload["cost_id"] = result["cost_id"]
            elif request.get("previous_size_id"):
                reb_payload["previous_size_id"] = request["previous_size_id"]
            for key in ("spread_bps", "commission_bps", "impact_eta", "adv_lookback_bars"):
                if key in plan["request"]:
                    reb_payload[key] = plan["request"][key]
            rebalanced = self.cost_rebalance(reb_payload).to_dict()
            if rebalanced["state"] == State.AVAILABLE.value and isinstance(rebalanced.get("data"), dict):
                rebalance_id = rebalanced["data"]["rebalance_id"]
        exposure_id = None
        factor_breaches: list[str] = []
        if plan.get("factor_exposure") and result.get("size_id"):
            exp_payload: dict[str, Any] = {
                "size_id": result["size_id"],
                "now": clock.isoformat(),
                **(plan.get("factor_exposure_request") or {}),
            }
            attributed = self.factor_exposure(exp_payload).to_dict()
            if attributed["state"] == State.AVAILABLE.value and isinstance(attributed.get("data"), dict):
                exposure_id = attributed["data"]["exposure_id"]
                factor_breaches = list(attributed["data"].get("breaches") or [])
        factor_rebalance_id = None
        if plan.get("factor_rebalance") and result.get("size_id") and plan.get("factor_rebalance_request"):
            factor_payload: dict[str, Any] = {
                "size_id": result["size_id"],
                "now": clock.isoformat(),
                **plan["factor_rebalance_request"],
            }
            if exposure_id is not None:
                factor_payload["exposure_id"] = exposure_id
            factor_rebalanced = self.factor_rebalance(factor_payload).to_dict()
            if (factor_rebalanced["state"] == State.AVAILABLE.value
                    and isinstance(factor_rebalanced.get("data"), dict)):
                factor_rebalance_id = factor_rebalanced["data"]["factor_rebalance_id"]
                if exposure_id is None:
                    exposure_id = factor_rebalanced["data"].get("exposure_id")
        source_size_id = result.get("size_id")
        materialized_size_id = None
        materialization: dict[str, Any] | None = None
        if plan.get("materialize_rebalance") and source_size_id:
            mat_payload: dict[str, Any] | None = None
            # Prefer factor shrink materialization when both proposals exist.
            if factor_rebalance_id is not None:
                mat_payload = {
                    "factor_rebalance_id": factor_rebalance_id,
                    "now": clock.isoformat(),
                }
            elif rebalance_id is not None:
                mat_payload = {
                    "rebalance_id": rebalance_id,
                    "now": clock.isoformat(),
                }
            if mat_payload is not None:
                materialized = self.size_from_rebalance(mat_payload).to_dict()
                materialization = {"state": materialized["state"],
                                   "evidence_state": materialized["provenance"]["evidence_state"],
                                   "proposal_id": next(v for k, v in mat_payload.items() if k != "now"),
                                   "source_size_id": source_size_id}
                if (materialized["state"] == State.AVAILABLE.value
                        and isinstance(materialized.get("data"), dict)):
                    materialized_size_id = materialized["data"]["size_id"]
                    result = {**result, "size_id": materialized_size_id}
        attribution_id = None
        if (plan.get("factor_attribution") and result.get("size_id")
                and plan.get("factor_attribution_request")):
            attr_payload: dict[str, Any] = {
                "size_id": result["size_id"],
                "now": clock.isoformat(),
                **plan["factor_attribution_request"],
            }
            path_attr = self.factor_attribution(attr_payload).to_dict()
            if path_attr["state"] == State.AVAILABLE.value and isinstance(path_attr.get("data"), dict):
                attribution_id = path_attr["data"]["attribution_id"]
        decay = self._alpha_decay_tripped(plan, result.get("screen_id"))
        invalidation_id = None
        if decay is not None and decay["alpha_decay_action"] == "invalidate" and result.get("screen_id"):
            invalidated = self.invalidate({
                "screen_id": result["screen_id"],
                "reason": "ALPHA_DECAY",
                "now": clock.isoformat(),
                "notes": "Schedule alpha-decay gate tripped on signal diagnostics",
            }).to_dict()
            if invalidated["state"] == State.AVAILABLE.value and isinstance(invalidated.get("data"), dict):
                invalidation_id = invalidated["data"]["invalidation_id"]
        factor_breached = bool(factor_breaches)
        if (factor_breached and plan.get("factor_breach_action") == "invalidate"
                and result.get("screen_id") and invalidation_id is None):
            invalidated = self.invalidate({
                "screen_id": result["screen_id"],
                "reason": "FACTOR_BREACH",
                "now": clock.isoformat(),
                "notes": "Schedule factor-exposure breach gate tripped",
            }).to_dict()
            if invalidated["state"] == State.AVAILABLE.value and isinstance(invalidated.get("data"), dict):
                invalidation_id = invalidated["data"]["invalidation_id"]
        tick_size_id = result.get("size_id")
        body = {
            "schema_version": TICK,
            "as_of": clock.isoformat(),
            "dataset_id": result.get("dataset_id", plan["dataset_id"]),
            "schedule_id": plan["schedule_id"],
            "action": plan["action"],
            "tick_index": completed,
            "max_ticks": plan["max_ticks"],
            "next_due": next_due,
            "cycle_id": result.get("cycle_id"),
            "watch_id": result.get("watch_id"),
            "screen_id": result.get("screen_id"),
            "size_id": tick_size_id,
            "materialization": materialization,
            "source_size_id": source_size_id if materialized_size_id is not None else None,
            "previous_size_id": request.get("previous_size_id"),
            "cost_id": result.get("cost_id"),
            "exit_eval_id": exit_eval_id,
            "feedback_id": feedback_id,
            "rebalance_id": rebalance_id,
            "factor_rebalance_id": factor_rebalance_id,
            "exposure_id": exposure_id,
            "attribution_id": attribution_id,
            "factor_breaches": factor_breaches,
            "strategy_id": result.get("strategy_id"),
            "invalidation_id": invalidation_id,
            "alpha_decay": decay,
            "source": result.get("source", plan["source"]),
            "input_classification": result.get("input_classification", plan["input_classification"]),
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "SIMULATED_PLAN",
            "metrics": {
                "tick_index": completed,
                "prepared_orders": (result.get("metrics") or {}).get("prepared_orders"),
                "estimated_cost_nav": (result.get("metrics") or {}).get("estimated_cost_nav"),
                "size_chained": bool(request.get("previous_size_id")),
                "exit_eval_attached": exit_eval_id is not None,
                "feedback_attached": feedback_id is not None,
                "cost_rebalance_attached": rebalance_id is not None,
                "factor_rebalance_attached": factor_rebalance_id is not None,
                "materialize_rebalance_attached": materialized_size_id is not None,
                "factor_exposure_attached": exposure_id is not None,
                "factor_attribution_attached": attribution_id is not None,
                "factor_breached": factor_breached,
                "factor_breach_action": plan.get("factor_breach_action") if factor_breached else None,
                "exit_eval_count": len(exit_eval_ids),
                "alpha_decayed": decay is not None,
                "alpha_decay_action": None if decay is None else decay["alpha_decay_action"],
                "trading_approved": False,
            },
            "notes": [
                "Schedule tick executed one research cycle or watch pass under an explicit clock.",
                "next_due advances by cadence_seconds from the tick clock.",
                "Later ticks inject previous_size_id from the prior tick when the schedule request omits it.",
                "Optional cycle estimate_cost attaches ESTIMATED pre-trade TCA on the sized book.",
                "Optional exit_eval, feedback, cost_rebalance, factor_rebalance, factor_exposure, and factor_attribution hooks are soft-fail; UNAVAILABLE post-hooks leave null ids.",
                "Optional materialize_rebalance promotes a cost or factor proposal into size_id and advances last_size_id.",
                "Optional factor_breach_action soft-stops or invalidates when exposure breaches trip.",
                "Optional min_ic_ir / min_ic_half_life_steps soft-stop or invalidate when signal diagnostics decay.",
                "No background scheduler or trading approval is established.",
            ],
        }
        if "min_qualified_weight_bps" in plan:
            proof = self._qualified_votes(plan, self.screens.load(result["screen_id"]))
            if proof["state"] != "PASS":
                raise ValueError("committed cycle lacks joint vote support")
            body["vote_quality"] = proof
        identity = _hash(body)
        document = {**body, "tick_id": identity}
        self._path("schedule-ticks").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("schedule-ticks/" + identity + ".json"), dumps(document).encode())
        # Commit progress after the durable result and tick receipt exist.
        pointer = {
            "schedule_id": plan["schedule_id"],
            "ticks_completed": completed,
            "next_due": next_due,
            "last_tick_id": identity,
            "last_size_id": tick_size_id,
            "last_cost_id": result.get("cost_id"),
            "last_exit_eval_id": exit_eval_id if exit_eval_id is not None else plan.get("last_exit_eval_id"),
            "exit_eval_ids": exit_eval_ids,
            "last_feedback_id": feedback_id if feedback_id is not None else plan.get("last_feedback_id"),
            "last_rebalance_id": rebalance_id if rebalance_id is not None else plan.get("last_rebalance_id"),
            "last_factor_rebalance_id": (
                factor_rebalance_id if factor_rebalance_id is not None
                else plan.get("last_factor_rebalance_id")),
            "last_exposure_id": exposure_id if exposure_id is not None else plan.get("last_exposure_id"),
            "last_attribution_id": (
                attribution_id if attribution_id is not None else plan.get("last_attribution_id")),
            "alpha_decayed": bool(decay is not None or plan.get("alpha_decayed")),
            "alpha_decay_tick_id": identity if decay is not None else plan.get("alpha_decay_tick_id"),
            "factor_breached": bool(factor_breached or plan.get("factor_breached")),
            "factor_breach_tick_id": identity if factor_breached else plan.get("factor_breach_tick_id"),
            "factor_breaches": factor_breaches if factor_breached else plan.get("factor_breaches") or [],
            "invalidation_id": invalidation_id if invalidation_id is not None else plan.get("invalidation_id"),
        }
        connection.execute("CREATE TABLE IF NOT EXISTS completed_ticks (tick_index INTEGER PRIMARY KEY, tick_id TEXT UNIQUE NOT NULL)")
        connection.execute("INSERT INTO completed_ticks VALUES (?, ?)", (completed, identity))
        wire = dumps({"pointer": pointer, "sha256": _hash(pointer)}).encode()
        connection.execute("INSERT OR REPLACE INTO progress (id, pointer) VALUES (1, ?)", (wire,))
        return self._contract(document, title="Unapproved research strategy schedule tick",
                              model_version=TICK,
                              evidence="HASH_VERIFIED_RESEARCH_STRATEGY_SCHEDULE_TICK",
                              identity_key="tick_id")

    def _verify_ensemble_tick(self, plan: dict, tick: dict) -> None:
        """Rebind a recovered ensemble decision to its pre-commit dispatch artifacts."""
        index = tick["tick_index"]
        if type(index) is not int or not 1 <= index <= plan["max_ticks"]:
            raise ValueError("schedule receipt sequence mismatch")
        stem = "schedule-attempts/" + plan["schedule_id"] + "/" + str(index)
        attempt = self._read_attempt(self._path(stem + ".intent.json"), plan["schedule_id"],
                                     index, plan["as_of"])
        if attempt.get("version") != "bound-attempt-v3":
            raise ValueError("schedule receipt requires a bound ensemble dispatch")
        dispatched = dict(plan, last_size_id=tick.get("previous_size_id"))
        identity, result = self._read_receipt(self._path(stem + ".result.json"), dispatched, attempt)
        due = aware_timestamp(attempt["as_of"]) + timedelta(seconds=plan["cadence_seconds"])
        if (tick["cycle_id"] != identity or tick["action"] != plan["action"]
                or tick["as_of"] != attempt["as_of"] or tick["next_due"] != due.isoformat()
                or tick.get("trading_approved") is not False or tick.get("broker_connected") is not False
                or any(tick[k] != result[k] for k in ("dataset_id", "strategy_id", "screen_id", "cost_id"))
                or (tick.get("source_size_id") or tick["size_id"]) != result["size_id"]):
            raise ValueError("schedule receipt differs from committed decision")
        material = tick.get("materialization") or {}
        if material.get("state") == State.AVAILABLE.value or tick.get("source_size_id") is not None:
            target = self.load_size(tick["size_id"])
            proposal = tick.get("factor_rebalance_id") or tick.get("rebalance_id")
            if (not plan.get("materialize_rebalance") or not proposal
                    or material.get("state") != State.AVAILABLE.value
                    or material.get("proposal_id") != proposal
                    or tick["source_size_id"] != target["previous_size_id"]
                    or material.get("source_size_id") != result["size_id"]
                    or target["screen_id"] != result["screen_id"]
                    or (target.get("factor_rebalance_id") or target.get("rebalance_id")) != proposal):
                raise ValueError("schedule receipt differs from materialized decision")

    def _schedule_tick_document(self, tick_id: str) -> dict[str, Any]:
        identity = sha256(tick_id)
        document = loads(self._path("schedule-ticks/" + identity + ".json").read_bytes())
        body = {key: value for key, value in document.items() if key != "tick_id"}
        if document.get("tick_id") != identity or _hash(body) != identity or body.get("schema_version") != TICK:
            raise ValueError("schedule tick integrity mismatch")
        plan = self.load_schedule(document["schedule_id"])
        if "ensemble_sha256" in plan:
            self._verify_ensemble_tick(plan, document)
        if ("vote_quality" in document) != ("min_qualified_weight_bps" in plan):
            raise ValueError("tick vote evidence differs from schedule policy")
        if "min_qualified_weight_bps" in plan:
            proof = self._qualified_votes(plan, self.screens.load(document["screen_id"]))
            if proof["state"] != "PASS" or dumps(document["vote_quality"]) != dumps(proof):
                raise ValueError("tick vote evidence differs from replay")
        return document

    def schedule_outcome(self, payload: dict[str, Any], *, _saved: dict | None = None) -> Contract:
        """Score the committed decision using the original schedule's fixed barriers."""
        keys = {"schedule_id", "tick_id", "outcome_dataset_id", "now"}
        fields = _fields(payload, keys | {"one_way_cost_bps", "carry"}, keys)
        carry = carry_policy(fields["carry"]) if "carry" in fields else None
        if carry is not None and "one_way_cost_bps" not in fields:
            raise ValueError("holding cost sensitivity requires a transaction cost grid")
        grid = cost_grid(fields["one_way_cost_bps"]) if "one_way_cost_bps" in fields else None
        try:
            plan = self.load_schedule_state(fields["schedule_id"])
            tick = self._schedule_tick_document(fields["tick_id"])
            if tick["schedule_id"] != plan["schedule_id"]:
                raise ValueError("tick belongs to a different research schedule")
            at = _evidence_clock(fields["now"], tick)
            if not plan.get("exit_eval_request"):
                raise ValueError("the schedule did not register an exit evaluation")
            if tick["tick_id"] != plan.get("last_tick_id"):
                # A result file can survive a rollback. Only a committed index
                # or the validated legacy pointer establishes completion.
                journal = self._path("schedules/" + plan["schedule_id"] + ".sqlite")
                committed = None
                if journal.is_file():
                    with closing(sqlite3.connect(journal.as_uri() + "?mode=ro", uri=True)) as reader:
                        if reader.execute("SELECT 1 FROM sqlite_master WHERE name='completed_ticks' AND type='table'").fetchone():
                            committed = reader.execute("SELECT tick_id FROM completed_ticks WHERE tick_index=?",
                                                       (tick["tick_index"],)).fetchone()
                if committed != (tick["tick_id"],):
                    return self._uncertain_tick(plan["schedule_id"], at, "TICK_COMMIT_UNCONFIRMED")
            size = tick.get("source_size_id") or tick.get("size_id")
            if not size:
                return self._uncertain_tick(plan["schedule_id"], at, "NO_SIZED_BOOK")
            evaluated = self.exit_eval({"size_id": size, "now": at.isoformat(),
                                        "outcome_dataset_id": fields["outcome_dataset_id"], **plan["exit_eval_request"]},
                                       _verify_id=sha256(_saved["exit_eval_id"]) if _saved is not None else None)
            exit_result = evaluated.to_dict()
            if exit_result["state"] != State.AVAILABLE.value:
                return evaluated
            saved = exit_result["data"]
            feedback = self.feedback({"exit_eval_ids": [saved["exit_eval_id"]]},
                                     _verify_id=sha256(_saved["feedback_id"]) if _saved is not None else None)
            result = feedback.to_dict()
            if result["state"] != State.AVAILABLE.value:
                return feedback
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        report = {"schema_version": "gig.research-strategy.schedule-outcome.v1", "as_of": at.isoformat(),
                  "schedule_id": plan["schedule_id"], "tick_id": tick["tick_id"], "tick_index": tick["tick_index"],
                  "decision_as_of": saved["decision_as_of"], "size_id": size, "dataset_id": saved["dataset_id"],
                  "outcome_dataset_id": saved["outcome_dataset_id"], "exit_eval_id": saved["exit_eval_id"],
                  "feedback_id": result["data"]["feedback_id"], "barriers": saved["request"], "rows": saved["rows"],
                  "metrics": result["data"]["metrics"], "source": saved["source"],
                  "input_classification": saved["input_classification"], "return_basis": saved["return_basis"],
                  "mark_method": saved["mark_method"],
                  "broker_connected": False, "trading_approved": False, "economically_validated": False}
        if grid is not None:
            report["cost_sensitivity"] = path_costs(self.load_size(size), saved, grid, carry=carry)
        identity = _hash(report)
        report["outcome_id"] = identity
        if _saved is not None:
            if dumps(report) != dumps(_saved):
                raise ValueError("scheduled outcome differs from rebuilt decision evidence")
        else:
            write_immutable(self._path("schedule-outcomes/" + identity + ".json"), dumps(report).encode())
        return self._contract(report, title="Scheduled research outcome", model_version=report["schema_version"],
                              evidence="COMMITTED_TICK_AND_PINNED_OUTCOME_PANEL", identity_key="outcome_id")

    def replay_schedule_outcome(self, payload: dict[str, Any]) -> Contract:
        fields = _fields(payload, {"outcome_id"}, {"outcome_id"})
        identity = sha256(fields["outcome_id"])
        try:
            report = loads(self._path("schedule-outcomes/" + identity + ".json").read_bytes())
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if (report.get("outcome_id") != identity or report.get("schema_version") != "gig.research-strategy.schedule-outcome.v1"
                or _hash({key: value for key, value in report.items() if key != "outcome_id"}) != identity):
            raise ValueError("scheduled outcome integrity mismatch")
        request = {key: report[key] for key in ("schedule_id", "tick_id", "outcome_dataset_id")}
        request["now"] = report["as_of"]
        if "cost_sensitivity" in report:
            request["one_way_cost_bps"] = [r["one_way_bps"] for r in report["cost_sensitivity"]["scenarios"]]
            if "carry" in report["cost_sensitivity"]:
                request["carry"] = report["cost_sensitivity"]["carry"]["assumptions"]
        return self.schedule_outcome(request, _saved=report)

    def compare_outcomes(self, payload: dict[str, Any], *, _verify_id: str | None = None) -> Contract:
        keys = {"left_outcome_id", "right_outcome_id"}
        fields = _fields(payload, keys | {"exit_capacity", "regret_review", "delay_review", "delayed_economics", "timing_review"}, keys)
        delayed = fields.get("delay_review", False)
        if type(delayed) is not bool or (delayed and "exit_capacity" not in fields):
            raise ValueError("delay_review requires a boolean and exit capacity")
        economics = fields.get("delayed_economics", False)
        if type(economics) is not bool or (economics and not delayed):
            raise ValueError("delayed_economics requires a boolean and delay review")
        timing = fields.get("timing_review", False)
        if type(timing) is not bool or (timing and not economics):
            raise ValueError("timing_review requires a boolean and delayed economics")
        review = fields.get("regret_review", False)
        if type(review) is not bool:
            raise ValueError("regret_review must be a boolean")
        limits = exit_limits(fields["exit_capacity"]) if "exit_capacity" in fields else None
        results = []
        for key in ("left_outcome_id", "right_outcome_id"):
            verified = self.replay_schedule_outcome({"outcome_id": fields[key]})
            response = verified.to_dict()
            if response["state"] != State.AVAILABLE.value:
                return verified
            results.append(response["data"])
        left, right = results
        comparison = compare_paths(left, right, review=review)
        if limits is not None:
            panel = PersistedDatasetWorkspace(self.base_dir).load(left["outcome_dataset_id"])
            reviews = [assess_exits(panel, item, self.load_size(item["size_id"]), limits, delay_review=delayed) for item in results]
            comparison["exit_capacity"] = reviews
            if any(review["state"] != "WITHIN_LIMIT" for review in reviews):
                comparison.update(state="UNAVAILABLE", reason="EXIT_CAPACITY_NOT_ESTABLISHED",
                                  scenarios=[], break_even_difference_bps=None)
        if economics:
            details = delayed_comparison(results, comparison, timing_review=timing)
            if timing and details["state"] != "AVAILABLE":
                details["timing_review"] = {"state": "UNAVAILABLE", "weights": None,
                                            "reason": details["reason"], "trading_approved": False}
            comparison["delayed_economics"] = details
        if review and comparison["state"] != "AVAILABLE":
            comparison["regret_review"] = {"state": "UNAVAILABLE", "reason": comparison["reason"],
                                           "weights": None, "trading_approved": False}
        report = {"schema_version": "gig.research-strategy.matched-outcomes.v1",
                  "dataset_id": left["dataset_id"], "source": left["source"],
                  "input_classification": left["input_classification"], "as_of": left["as_of"],
                  "request": fields, "comparison": comparison, "broker_connected": False,
                  "trading_approved": False, "economically_validated": False}
        identity = _hash(report)
        report["comparison_id"] = identity
        if _verify_id is not None:
            if identity != _verify_id:
                raise ValueError("matched decision evidence has changed")
        else:
            write_immutable(self._path("matched-outcomes/" + identity + ".json"), dumps(report).encode())
        return self._contract(report, title="Matched research decisions", model_version=report["schema_version"],
                              evidence="REBUILT_SAME_WINDOW_MODEL_COSTS", identity_key="comparison_id")

    def replay_comparison(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"comparison_id"}, {"comparison_id"})
        identity = sha256(payload["comparison_id"])
        try:
            document = loads(self._path("matched-outcomes/" + identity + ".json").read_bytes())
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if document.pop("comparison_id", None) != identity or _hash(document) != identity:
            raise ValueError("matched decision integrity mismatch")
        return self.compare_outcomes(document["request"], _verify_id=identity)

    def load_schedule_state(self, schedule_id: str) -> dict[str, Any]:
        plan = self.load_schedule(schedule_id)
        pointer_path = self._path("schedules/" + plan["schedule_id"] + ".pointer.json")
        journal = self._path("schedules/" + plan["schedule_id"] + ".sqlite")
        pointer = None
        last_indexed = None
        if journal.is_file():
            with closing(sqlite3.connect(journal.as_uri() + "?mode=ro", uri=True)) as reader:
                reader.execute("BEGIN")
                if reader.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='preparation_stop'").fetchone():
                    saved_stop = reader.execute("SELECT evidence FROM preparation_stop WHERE id=1").fetchone()
                    if not saved_stop:
                        raise ValueError("missing preparation stop")
                    record = loads(bytes(saved_stop[0]))
                    stop = record["stop"]
                    if _hash(stop) != record["sha256"] or stop["schedule_id"] != plan["schedule_id"]:
                        raise ValueError("preparation stop integrity mismatch")
                    if "min_qualified_weight_bps" in plan:
                        proof = self._qualified_votes(plan, self.screens.load(stop["screen_id"]))
                        if (dumps(stop.get("vote_quality")) != dumps(proof) or
                                (proof["state"] != "PASS" and stop["reason"] != "JOINT_VOTE_"+proof["state"])):
                            raise ValueError("stopped vote evidence differs from replay")
                    plan["preparation_stop"] = stop
                if reader.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='completed_ticks'").fetchone():
                    last_indexed = reader.execute("SELECT tick_index,tick_id FROM completed_ticks ORDER BY tick_index DESC LIMIT 1").fetchone()
                if reader.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='progress'").fetchone():
                    row = reader.execute("SELECT pointer FROM progress WHERE id=1").fetchone()
                    if row:
                        stored = loads(bytes(row[0]))
                        pointer = stored["pointer"]
                        if _hash(pointer) != stored["sha256"]:
                            raise ValueError("schedule progress checksum mismatch")
        if pointer is None and pointer_path.is_file():
            pointer = loads(pointer_path.read_bytes())
        if plan.get("preparation_stop") and plan["preparation_stop"]["sequence"] != (pointer or {}).get("ticks_completed", 0) + 1:
            raise ValueError("preparation stop differs from committed progress")
        if last_indexed and (pointer is None or last_indexed != (pointer.get("ticks_completed"), pointer.get("last_tick_id"))):
            raise ValueError("schedule pointer differs from the committed tick index")
        if pointer is not None:
            if pointer.get("schedule_id") != plan["schedule_id"]:
                raise ValueError("schedule pointer integrity mismatch")
            tick_id = sha256(pointer["last_tick_id"])
            tick = self._schedule_tick_document(tick_id)
            if (tick["schedule_id"] != plan["schedule_id"] or tick["tick_index"] != pointer["ticks_completed"]
                    or tick["next_due"] != pointer["next_due"]):
                raise ValueError("schedule progress differs from its saved tick")
            for field in ("factor_breached", "alpha_decayed"):
                if tick.get("metrics", {}).get(field) is True and pointer.get(field) is not True:
                    raise ValueError("schedule pointer dropped a committed stop")
            for artifact in ("size_id", "cost_id"):
                if artifact in tick and pointer.get("last_" + artifact) != tick[artifact]:
                    raise ValueError("schedule progress differs from the committed research book")
            return {**plan, "ticks_completed": pointer["ticks_completed"],
                    "next_due": pointer["next_due"], "last_tick_id": pointer.get("last_tick_id"),
                    "last_size_id": pointer.get("last_size_id"),
                    "last_cost_id": pointer.get("last_cost_id"),
                    "last_exit_eval_id": pointer.get("last_exit_eval_id"),
                    "exit_eval_ids": pointer.get("exit_eval_ids") or [],
                    "last_feedback_id": pointer.get("last_feedback_id"),
                    "last_rebalance_id": pointer.get("last_rebalance_id"),
                    "last_factor_rebalance_id": pointer.get("last_factor_rebalance_id"),
                    "last_exposure_id": pointer.get("last_exposure_id"),
                    "last_attribution_id": pointer.get("last_attribution_id"),
                    "alpha_decayed": pointer.get("alpha_decayed", False),
                    "alpha_decay_tick_id": pointer.get("alpha_decay_tick_id"),
                    "factor_breached": pointer.get("factor_breached", False),
                    "factor_breach_tick_id": pointer.get("factor_breach_tick_id"),
                    "factor_breaches": pointer.get("factor_breaches") or [],
                    "invalidation_id": pointer.get("invalidation_id")}
        return plan
    def due_schedules(self, payload: dict[str, Any]) -> Contract:
        """List hash-verified schedules that are due at ``now`` for agent ticks.

        Advisory inventory only. Does not execute ticks, start workers, or
        approve trading. Agents must call ``schedule-tick`` explicitly per row
        (or ``tick-due`` for a bounded batch).
        """
        fields = _fields(payload, {"now", "limit"}, {"now"})
        clock = aware_timestamp(fields["now"])
        limit = integer(fields.get("limit", 32), "limit", 1, 128)
        rows, selection = self._select_batch(clock, limit, advance=False)
        body = {
            "schema_version": "gig.research-strategy.due-schedules.v1",
            "as_of": clock.isoformat(),
            "dataset_id": "due-schedules", "selection": selection,
            "source": "persisted-research-strategy-schedule",
            "input_classification": "MODEL_ESTIMATE",
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "MODEL_ESTIMATE",
            "rows": rows,
            "metrics": {"due": len(rows), "trading_approved": False},
            "notes": [
                "Due schedules are advisory for explicit agent ticks.",
                "No background worker or trading approval is established.",
            ],
        }
        return Contract.admit(
            State.AVAILABLE, body, source=body["source"],
            classification="MODEL_ESTIMATE", as_of=clock.isoformat(),
            scope="workspace.research-strategy",
            source_identity="due-schedules",
            model_identity=_hash({"as_of": clock.isoformat(), "rows": rows, "selection": selection}),
            model_version="gig.research-strategy.due-schedules.v1",
            evidence_state="HASH_VERIFIED_RESEARCH_STRATEGY_DUE_SCHEDULES",
            readiness="RESEARCH_ONLY",
        )

    def _select_batch(self, clock: pd.Timestamp, limit: int, *, advance: bool
                      ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Rotate bounded batches without marking any schedule action complete.

        Commit selection before processing. After a crash a skipped schedule is
        revisited on wraparound. Tick progress and attempt fences remain authoritative.
        """
        directory = self._path("schedules")
        cursor = self._path("batch-rotation.sqlite")
        empty: dict[str, Any] = {"policy": "PERSISTENT_ROUND_ROBIN_V1", "after": None, "last_selected": None,
                 "advanced": False, "inspection_errors": 0, "preview": not advance}
        if not directory.is_dir():
            return [], empty
        if not advance and not cursor.is_file():
            return self._rotating_rows(clock, limit, None, empty)
        target = cursor.as_uri() + ("?mode=rwc" if advance else "?mode=ro")
        with closing(sqlite3.connect(target, uri=True)) as db:
            if advance:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS batch_cursor(slot INTEGER PRIMARY KEY CHECK(slot=1), "
                           "last_id TEXT NOT NULL, checksum TEXT NOT NULL)")
            elif not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='batch_cursor'").fetchone():
                return self._rotating_rows(clock, limit, None, empty)
            record = db.execute("SELECT last_id,checksum FROM batch_cursor WHERE slot=1").fetchone()
            previous = sha256(record[0]) if record else None
            if record and record[1] != _hash({"last_selected": previous}):
                raise ValueError("schedule rotation checksum failed")
            rows, selection = self._rotating_rows(clock, limit, previous, empty)
            if advance:
                if rows:
                    last = rows[-1]["schedule_id"]
                    db.execute("INSERT OR REPLACE INTO batch_cursor VALUES(1,?,?)",
                               (last, _hash({"last_selected": last})))
                    selection["advanced"] = True
                db.commit()
            return rows, selection

    def _rotating_rows(self, clock: pd.Timestamp, limit: int, previous: str | None,
                       selection: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        selection["after"] = previous
        paths = (p for p in self._path("schedules").glob("*.json") if not p.name.endswith(".pointer.json"))
        for path in sorted(paths, key=lambda p: (p.stem <= (previous or ""), p.stem)):
            try:
                plan = self.load_schedule_state(path.stem)
                due = aware_timestamp(plan["next_due"])
            except (FileNotFoundError, ValueError, sqlite3.DatabaseError):
                selection["inspection_errors"] += 1
                continue
            if (plan["ticks_completed"] >= plan["max_ticks"] or plan.get("alpha_decayed")
                    or plan.get("factor_breached") or plan.get("preparation_stop") or clock < due):
                continue
            rows.append({key: plan[key] for key in ("schedule_id", "action", "next_due", "ticks_completed",
                                                      "max_ticks", "dataset_id")})
            selection["last_selected"] = path.stem
            if len(rows) >= limit:
                break
        return rows, selection

    def tick_due_schedules(self, payload: dict[str, Any]) -> Contract:
        """Execute one tick for each due schedule under an explicit agent clock.

        Bounded batch for orchestrators. Failures are recorded per schedule;
        the batch itself stays research-only and never starts a worker.
        """
        fields = _fields(payload, {"now", "limit"}, {"now"})
        clock = aware_timestamp(fields["now"])
        limit = integer(fields.get("limit", 8), "limit", 1, 32)
        due, selection = self._select_batch(clock, limit, advance=True)
        ticks: list[dict[str, Any]] = []
        for row in due:
            try:
                result = self.tick_schedule({
                    "schedule_id": row["schedule_id"], "now": clock.isoformat(),
                }).to_dict()
            except (ValueError, ArithmeticError):
                # A rejected action can already have an attempt fence. Its
                # effects stay unconfirmed while other plans keep their budgets.
                result = self._uncertain_tick(row["schedule_id"], clock, "SCHEDULE_ACTION_UNCONFIRMED").to_dict()
            entry: dict[str, Any] = {
                "schedule_id": row["schedule_id"],
                "action": row["action"],
                "state": result["state"],
            }
            if result["state"] == State.UNKNOWN.value:
                entry["evidence_state"] = result["provenance"]["evidence_state"]
            data = result.get("data")
            if isinstance(data, dict):
                entry["tick_id"] = data.get("tick_id")
                entry["tick_index"] = data.get("tick_index")
                entry["cycle_id"] = data.get("cycle_id")
                entry["watch_id"] = data.get("watch_id")
            if result.get("error") is not None:
                entry["error"] = result["error"]
            ticks.append(entry)
        available = sum(1 for tick in ticks if tick["state"] == State.AVAILABLE.value)
        body = {
            "schema_version": "gig.research-strategy.tick-due.v1",
            "as_of": clock.isoformat(),
            "dataset_id": "tick-due", "selection": selection,
            "source": "persisted-research-strategy-schedule",
            "input_classification": "MODEL_ESTIMATE",
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "MODEL_ESTIMATE",
            "ticks": ticks,
            "metrics": {
                "attempted": len(ticks),
                "available": available,
                "trading_approved": False,
            },
            "notes": [
                "tick-due runs one explicit schedule-tick per due plan under a shared clock.",
                "Per-schedule failures do not abort the batch inventory.",
                "No background worker or trading approval is established.",
            ],
        }
        return Contract.admit(
            State.AVAILABLE, body, source=body["source"],
            classification="MODEL_ESTIMATE", as_of=clock.isoformat(),
            scope="workspace.research-strategy",
            source_identity="tick-due",
            model_identity=_hash({"as_of": clock.isoformat(), "ticks": ticks, "selection": selection}),
            model_version="gig.research-strategy.tick-due.v1",
            evidence_state="HASH_VERIFIED_RESEARCH_STRATEGY_TICK_DUE",
            readiness="RESEARCH_ONLY",
        )

    @_research_context
    def size(self, payload: dict[str, Any]) -> Contract:
        """Convert screen research weights into capped research lot sizes.

        Prices come from admitted bar evidence. ``vol_scale`` may be caller-
        supplied, or derived from ``target_volatility`` against the saved
        dataset return panel. No order is prepared or submitted.
        """
        fields = _fields(payload, {"screen_id", "now", "portfolio_notional", "max_name_notional",
                                   "lot_size", "max_age_seconds", "vol_scale", "target_volatility",
                                   "max_expected_shortfall", "regime_short_bars", "regime_long_bars",
                                   "max_gross_exposure", "max_adv_participation", "adv_lookback_bars",
                                   "previous_size_id", "max_size_turnover", "annualization",
                                   "findings_id", "calculator_record_id"},
                         {"screen_id", "now", "portfolio_notional", "max_name_notional", "lot_size"})
        if "vol_scale" in fields and "target_volatility" in fields:
            raise ValueError("provide vol_scale or target_volatility, not both")
        _sizing_controls(fields)
        if "max_size_turnover" in fields and "previous_size_id" not in fields:
            raise ValueError("max_size_turnover requires previous_size_id")
        allocation_record = None
        try:
            screen = self.screens.load(fields["screen_id"])
            dataset = PersistedDatasetWorkspace(self.base_dir).load(screen["dataset_id"])
            previous_size = (self.load_size(fields["previous_size_id"])
                             if "previous_size_id" in fields else None)
            findings = (self.screens.load_fi_findings(fields["findings_id"])
                        if "findings_id" in fields else None)
            if "calculator_record_id" in fields:
                from gig.service.calculator_journal import CalculatorJournalWorkspace
                allocation_record = CalculatorJournalWorkspace(self.base_dir).journal.replay(
                    fields["calculator_record_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if findings is not None and findings["screen_id"] != screen["screen_id"]:
            raise ValueError("findings_id must reference the same screen_id")
        if findings is not None:
            if (findings.get("evidence_kind") == "watch-check" and findings.get("policy") != "annotate"
                    and findings.get("watch_evidence_scope") != "NEW_RETRIEVED_PASSAGES_ONLY"):
                raise ValueError("rerun the financial annotation to bind retrieved watch passages")
            if "evidence_as_of" not in findings:
                raise ValueError("rerun the financial annotation to establish its evidence cutoff")
            if aware_timestamp(findings["as_of"]) > aware_timestamp(fields["now"]):
                raise ValueError("financial annotation evidence postdates the sizing decision")
        allocation_weights: dict[str, float] | None = None
        if allocation_record is not None:
            from gig.service.calculator_journal import SIZE_WEIGHT_KINDS
            if allocation_record.get("kind") not in SIZE_WEIGHT_KINDS:
                raise ValueError("calculator_record_id must be a weight-producing allocation kind")
            source = allocation_record.get("source")
            if not isinstance(source, dict):
                raise ValueError("calculator allocation record must pin its source")
            if source.get("screen_id") not in (None, screen["screen_id"]):
                raise ValueError("calculator_record_id screen lineage must match screen_id")
            if source.get("dataset_id") not in (None, screen["dataset_id"]):
                raise ValueError("calculator_record_id must share the screen dataset")
            instruments = source.get("instruments")
            weights = allocation_record.get("result", {}).get("weights")
            if (not isinstance(instruments, list) or not isinstance(weights, list)
                    or len(instruments) != len(weights) or not instruments):
                raise ValueError("calculator allocation record must pin instruments and weights")
            allocation_weights = {str(name): float(weight)
                                  for name, weight in zip(instruments, weights, strict=True)}
        if self._invalidation_hits(screen_id=screen["screen_id"]):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if previous_size is not None:
            if previous_size["dataset_id"] != screen["dataset_id"]:
                raise ValueError("previous_size_id must share the screen dataset")
            if self._invalidation_hits(size_id=previous_size["size_id"]):
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE",
                                      scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
        at = _evidence_clock(fields["now"], screen, dataset, previous_size)
        if not screen["usable_for_portfolio"] or screen_expired(screen, at):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  evidence_state="SCREEN_NOT_ACTIONABLE", error=public_error("DATA_UNAVAILABLE"))
        portfolio = _positive(fields["portfolio_notional"], "portfolio_notional")
        name_cap = _positive(fields["max_name_notional"], "max_name_notional")
        lot = _whole_lot(fields["lot_size"])
        maximum = fields.get("max_age_seconds", 86_400)
        annualization = integer(fields.get("annualization", 252), "annualization", 1, 1000000)
        scale = Decimal("1")
        scale_source = "IDENTITY"
        risk_metrics: dict[str, Any] | None = None
        if "vol_scale" in fields:
            scale = _positive(fields["vol_scale"], "vol_scale")
            if scale > Decimal("10"):
                raise ValueError("vol_scale exceeds the research bound")
            scale_source = "CALLER"
        if any(row.get("expiration_state") == "EXPIRED" for row in screen["rows"]):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        screen_rows = list(screen["rows"])
        findings_applied = False
        if findings is not None:
            by_name = {row["instrument_id"]: row for row in findings["rows"]}
            overlaid: list[dict[str, Any]] = []
            for row in screen_rows:
                overlay = by_name.get(row["instrument_id"])
                if overlay is None:
                    overlaid.append(row)
                    continue
                updated = dict(row)
                if overlay.get("stance_override"):
                    updated["stance"] = overlay["stance_override"]
                    updated["research_weight"] = 0.0
                    updated["fi_gate_reason"] = overlay.get("gate_reason")
                elif overlay.get("adjusted_weight") is not None:
                    updated["research_weight"] = float(overlay["adjusted_weight"])
                    updated["fi_weight_adjusted"] = True
                if overlay.get("mention_count"):
                    updated["fi_mention_count"] = int(overlay["mention_count"])
                overlaid.append(updated)
            screen_rows = overlaid
            findings_applied = True
        allocation_applied = False
        if allocation_weights is not None:
            assert allocation_record is not None
            weight_kind = str(allocation_record["kind"])
            remapped: list[dict[str, Any]] = []
            for row in screen_rows:
                alloc_weight = allocation_weights.get(row["instrument_id"])
                updated = dict(row)
                if not alloc_weight or row["stance"] == "RESEARCH_HOLD" or row["research_weight"] == 0:
                    updated["research_weight"] = 0.0
                else:
                    sign = 1.0 if float(row.get("research_weight", 0)) >= 0 else -1.0
                    if row.get("stance") == "RESEARCH_SELL":
                        sign = -1.0
                    elif row.get("stance") == "RESEARCH_BUY":
                        sign = 1.0
                    adjustment = 1.0
                    if findings and row.get("fi_weight_adjusted"):
                        adjustment = findings["request"]["weight_demote"] ** min(row["fi_mention_count"], 8)
                    updated["research_weight"] = sign * abs(float(alloc_weight)) * adjustment
                    updated["allocation_weight_source"] = weight_kind
                remapped.append(updated)
            screen_rows = remapped
            allocation_applied = True
        actionable = [row for row in screen_rows if float(row["research_weight"]) != 0.0]
        if not actionable:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        symbols = sorted({row["instrument_id"] for row in actionable})
        need_risk = ("target_volatility" in fields or "max_expected_shortfall" in fields
                     or "regime_short_bars" in fields)
        complete = None
        weights = None
        if need_risk:
            panel = pd.DataFrame(dataset["panel_rows"])
            if "return_1" not in panel:
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE", scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
            complete = panel.pivot(index="timestamp", columns="instrument_id", values="return_1").reindex(
                columns=symbols).dropna()
            if len(complete) < 20:
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE", scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
            weights = [float(next(row["research_weight"] for row in actionable if row["instrument_id"] == symbol))
                       for symbol in symbols]
            risk_metrics = portfolio_risk(complete.to_numpy(), weights, annualization=annualization)
        if "target_volatility" in fields:
            target = _positive(fields["target_volatility"], "target_volatility")
            if target > Decimal("5"):
                raise ValueError("target_volatility exceeds the research bound")
            assert risk_metrics is not None
            realized = Decimal(str(risk_metrics["annualized_volatility"]))
            if realized <= 0:
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE", scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
            scale = min(target / realized, Decimal("10"))
            scale_source = "TARGET_VOLATILITY"
        if "max_expected_shortfall" in fields:
            bound = _positive(fields["max_expected_shortfall"], "max_expected_shortfall")
            if bound > Decimal("5"):
                raise ValueError("max_expected_shortfall exceeds the research bound")
            assert risk_metrics is not None
            expected = Decimal(str(risk_metrics["loss_risk"]["expected_shortfall"]))
            if expected > 0 and expected > bound:
                scale = min(scale * (bound / expected), Decimal("10"))
                scale_source = (scale_source + "+MAX_EXPECTED_SHORTFALL"
                                if scale_source != "IDENTITY" else "MAX_EXPECTED_SHORTFALL")
            risk_metrics = {**risk_metrics, "max_expected_shortfall": str(bound),
                            "expected_shortfall_bound_applied": expected > bound}
        if "regime_short_bars" in fields:
            short_bars = int(fields["regime_short_bars"])
            long_bars = int(fields["regime_long_bars"])
            assert complete is not None and weights is not None and risk_metrics is not None
            if len(complete) < long_bars:
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE", scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
            series = complete.to_numpy() @ np.asarray(weights, dtype=float)
            short_vol = float(np.std(series[-short_bars:], ddof=1))
            long_vol = float(np.std(series[-long_bars:], ddof=1))
            if not (short_vol == short_vol and long_vol == long_vol) or long_vol <= 0:
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE", scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
            ratio = Decimal(str(long_vol / short_vol)) if short_vol > 0 else Decimal("1")
            regime_scale = min(max(ratio, Decimal("0.1")), Decimal("10"))
            scale = min(scale * regime_scale, Decimal("10"))
            scale_source = (scale_source + "+TRAILING_VOL_REGIME"
                            if scale_source != "IDENTITY" else "TRAILING_VOL_REGIME")
            risk_metrics = {
                **risk_metrics,
                "regime": {
                    "short_bars": short_bars, "long_bars": long_bars,
                    "short_vol": short_vol, "long_vol": long_vol,
                    "regime_scale": str(regime_scale),
                    "method": "DESCRIPTIVE_TRAILING_VOLATILITY_NOT_HMM",
                },
            }
        source_policy = dataset["provenance"]["stored_corporate_action_policy"]
        snapshot = PointInTimeStore(self.workspace._path("bars.sqlite"), read_only=True).snapshot(
            at, source=dataset["source"])
        marks: dict[str, dict[str, str]] = {}
        for row in snapshot["rows"]:
            symbol = row["instrument_id"]
            if (symbol in symbols and row["classification"] == dataset["classification"]
                    and row["currency"] == dataset.get("currency", "USD")
                    and row["corporate_action_policy"] == source_policy
                    and (symbol not in marks
                         or aware_timestamp(row["timestamp"]) > aware_timestamp(marks[symbol]["as_of"]))):
                marks[symbol] = {"price": str(row["close"]), "as_of": row["timestamp"],
                                 "source_sha256": row["snapshot_hash"]}
        if set(marks) != set(symbols):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        for mark in marks.values():
            age_ns = at.value - aware_timestamp(mark["as_of"]).value
            if age_ns < 0 or age_ns > maximum * 1_000_000_000:
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE", scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
        sized: list[dict[str, Any]] = []
        for row in sorted(actionable, key=lambda item: item["instrument_id"]):
            weight = Decimal(str(row["research_weight"]))
            raw = (weight * portfolio * scale).copy_abs()
            notional = min(raw, name_cap)
            price = Decimal(marks[row["instrument_id"]]["price"])
            quantity = int(Fraction(notional) / Fraction(price) / Fraction(lot)) * lot
            if quantity <= 0:
                continue
            sized.append({
                "instrument_id": row["instrument_id"],
                "stance": row["stance"],
                "research_weight": float(row["research_weight"]),
                "side": "buy" if weight > 0 else "sell",
                "target_notional": str(notional),
                "uncapped_notional": str(raw),
                "capped": raw > name_cap,
                "quantity": str(quantity),
                "reference_price": marks[row["instrument_id"]]["price"],
                "price_asof": marks[row["instrument_id"]]["as_of"],
                "trading_approved": False,
            })
        if not sized:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        gross_cap_applied = False
        if "max_gross_exposure" in fields:
            gross_cap = _positive(fields["max_gross_exposure"], "max_gross_exposure")
            if gross_cap > Decimal("10"):
                raise ValueError("max_gross_exposure exceeds the research bound")
            gross_exact = sum((Fraction(row["target_notional"]) for row in sized), Fraction())
            ceiling = Fraction(gross_cap) * Fraction(portfolio)
            if gross_exact > ceiling:
                gross_ratio = ceiling / gross_exact
                rescaled: list[dict[str, Any]] = []
                for row in sized:
                    notional = conservative_amount(Fraction(row["target_notional"]) * gross_ratio)
                    price = Decimal(row["reference_price"])
                    quantity = int(Fraction(notional) / Fraction(price) / Fraction(lot)) * lot
                    if quantity <= 0:
                        continue
                    updated = {**row, "target_notional": str(notional), "quantity": str(quantity),
                               "gross_scaled": True}
                    rescaled.append(updated)
                sized = rescaled
                gross_cap_applied = True
                if not sized:
                    return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                          classification="UNAVAILABLE",
                                          scope="workspace.research-strategy",
                                          error=public_error("DATA_UNAVAILABLE"))
        adv_cap_applied = False
        if "max_adv_participation" in fields:
            participation = _positive(fields["max_adv_participation"], "max_adv_participation")
            lookback = fields["adv_lookback_bars"]
            volume_window = VolumeWindow(dataset, at, lookback)
            limited: list[dict[str, Any]] = []
            for row in sized:
                measured = volume_window.measure(row["instrument_id"])
                if measured is None or measured[0] <= 0:
                    return _liquidity_stop(measured is None)
                adv, _, evidence = measured
                cap = conservative_amount(Fraction(adv) * Fraction(participation))
                notional = min(Decimal(row["target_notional"]), cap)
                price = Decimal(row["reference_price"])
                quantity = int(Fraction(notional) / Fraction(price) / Fraction(lot)) * lot
                if quantity <= 0:
                    continue
                updated = {
                    **row,
                    "target_notional": str(notional),
                    "quantity": str(quantity),
                    "adv_dollar": str(adv),
                    "volume_window": evidence,
                    "adv_cap": str(cap),
                    "adv_capped": Decimal(row["target_notional"]) > cap,
                }
                if updated["adv_capped"]:
                    adv_cap_applied = True
                limited.append(updated)
            sized = limited
            if not sized:
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE", scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
        turnover_nav = None
        turnover_cap_applied = False
        if previous_size is not None:
            turnover_cap = None
            if "max_size_turnover" in fields:
                turnover_cap = _positive(fields["max_size_turnover"], "max_size_turnover")
                if turnover_cap > Decimal("8"):
                    raise ValueError("max_size_turnover must lie in (0, 8]")
            constrained = constrain_targets(sized, previous_size["rows"], portfolio, lot, turnover_cap)
            if constrained is None:
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE", scope="workspace.research-strategy",
                                      evidence_state="TURNOVER_CONSTRAINT_CONFLICT",
                                      error=public_error("DATA_UNAVAILABLE"))
            sized, turnover_nav, turnover_cap_applied = constrained
        gross = sum((Decimal(row["target_notional"]) for row in sized), Decimal(0))
        net = sum((Decimal(row["target_notional"]) * (1 if row["side"] == "buy" else -1)
                   for row in sized), Decimal(0))
        request = {
            "portfolio_notional": str(portfolio),
            "max_name_notional": str(name_cap),
            "lot_size": lot,
            "max_age_seconds": maximum,
            "vol_scale": str(scale),
            "vol_scale_source": scale_source,
            "annualization": annualization,
        }
        if "target_volatility" in fields:
            request["target_volatility"] = str(_positive(fields["target_volatility"], "target_volatility"))
        if "max_expected_shortfall" in fields:
            request["max_expected_shortfall"] = str(
                _positive(fields["max_expected_shortfall"], "max_expected_shortfall"))
        if "regime_short_bars" in fields:
            request["regime_short_bars"] = int(fields["regime_short_bars"])
            request["regime_long_bars"] = int(fields["regime_long_bars"])
        if "max_gross_exposure" in fields:
            request["max_gross_exposure"] = str(_positive(fields["max_gross_exposure"], "max_gross_exposure"))
            request["gross_exposure_cap_applied"] = gross_cap_applied
        if "max_adv_participation" in fields:
            request["max_adv_participation"] = str(
                _positive(fields["max_adv_participation"], "max_adv_participation"))
            request["adv_lookback_bars"] = int(fields["adv_lookback_bars"])
            request["adv_participation_cap_applied"] = adv_cap_applied
        if previous_size is not None:
            request["previous_size_id"] = previous_size["size_id"]
            request["size_turnover_nav"] = str(turnover_nav)
            if "max_size_turnover" in fields:
                request["max_size_turnover"] = str(
                    _positive(fields["max_size_turnover"], "max_size_turnover"))
                request["size_turnover_cap_applied"] = turnover_cap_applied
                request["turnover_policy"] = TURNOVER_POLICY
        if findings is not None:
            request["findings_id"] = findings["findings_id"]
            request["findings_policy"] = findings["policy"]
            request["findings_applied"] = findings_applied
        if allocation_record is not None:
            request["calculator_record_id"] = allocation_record["record_id"]
            request["calculator_kind"] = allocation_record["kind"]
            request["allocation_weights_applied"] = allocation_applied
            regime = (allocation_record.get("source") or {}).get("regime")
            if isinstance(regime, dict):
                request["allocation_regime"] = {
                    "short_bars": regime.get("short_bars"),
                    "long_bars": regime.get("long_bars"),
                    "regime_scale": regime.get("regime_scale"),
                    "method": regime.get("method"),
                }
        body = {
            "schema_version": SIZING,
            "as_of": at.isoformat(),
            "dataset_id": screen["dataset_id"],
            "screen_id": screen["screen_id"],
            "signal_id": screen["signal_id"],
            "previous_size_id": previous_size["size_id"] if previous_size is not None else None,
            "findings_id": findings["findings_id"] if findings is not None else None,
            "calculator_record_id": (allocation_record["record_id"]
                                     if allocation_record is not None else None),
            "source": screen["source"],
            "input_classification": screen["input_classification"],
            "request": request,
            "rows": sized,
            "marks": marks,
            "risk": {"state": "AVAILABLE", "data": risk_metrics} if risk_metrics is not None
            else {"state": "NOT_REQUESTED", "data": None},
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "SIMULATED_PLAN",
            "metrics": {
                "names": len(sized),
                "gross_notional": str(gross),
                "net_notional": str(net),
                "gross_exposure": str(gross / portfolio),
                "net_exposure": str(net / portfolio),
                "capped_names": sum(1 for row in sized if row["capped"]),
                "vol_scale": str(scale),
                "vol_scale_source": scale_source,
                "gross_exposure_cap_applied": gross_cap_applied,
                "adv_participation_cap_applied": adv_cap_applied,
                "size_turnover_nav": None if turnover_nav is None else str(turnover_nav),
                "size_turnover_cap_applied": turnover_cap_applied,
                "findings_applied": findings_applied,
                "allocation_weights_applied": allocation_applied,
                "trading_approved": False,
            },
            "notes": [
                "Position sizes are research lot targets from screen weights and admitted marks.",
                "max_name_notional caps each name; target_volatility, max_expected_shortfall, max_gross_exposure, and max_adv_participation constrain notionals.",
                "ADV caps use trailing close×volume means from the saved panel; they are descriptive liquidity bounds.",
                "previous_size_id measures one-way NAV turnover; max_size_turnover funds mandatory cuts before prorating increases.",
                "Optional findings_id applies FI gate-hold / weight-adjust overlays before sizing; the screen artifact is unchanged.",
                "Optional calculator_record_id replaces screen research_weight with saved risk-parity / HRP / max-div weights.",
                "No broker order, OMS prepare, or trading approval is established.",
            ],
        }
        identity = _hash(body)
        document = {**body, "size_id": identity}
        self._path("sizes").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("sizes/" + identity + ".json"), dumps(document).encode())
        return self._contract(document, title="Unapproved research position sizes",
                              model_version=SIZING,
                              evidence="HASH_VERIFIED_RESEARCH_POSITION_SIZING",
                              identity_key="size_id")

    def load_size(self, size_id: str) -> dict[str, Any]:
        identity = sha256(size_id)
        path = self._path("sizes/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research position size unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "size_id"}
        if document.get("size_id") != identity or _hash(body) != identity or body.get("schema_version") != SIZING:
            raise ValueError("position size artifact integrity mismatch")
        return document

    def replay_size(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"size_id"}, {"size_id"})
        try:
            document = self.load_size(payload["size_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document, title="Unapproved research position sizes",
                              model_version=SIZING,
                              evidence="HASH_VERIFIED_RESEARCH_POSITION_SIZING",
                              identity_key="size_id")

    @_research_context
    def size_from_rebalance(self, payload: dict[str, Any]) -> Contract:
        """Materialize a cost or factor rebalance proposal into a chained size book.

        Provide exactly one of ``rebalance_id`` (cost) or ``factor_rebalance_id``.
        Promotes KEEP/TRADE/SKIP/SHRINK proposed notionals into an immutable
        ``sizing`` artifact whose ``previous_size_id`` is the proposal's
        ``size_id``. Enables later TCA, factor exposure, and schedule chaining
        on the gated book. Research-only; broker stays off.
        """
        fields = _fields(payload, {"rebalance_id", "factor_rebalance_id", "now", "lot_size"},
                         {"now"})
        if ("rebalance_id" in fields) == ("factor_rebalance_id" in fields):
            raise ValueError("provide exactly one of rebalance_id or factor_rebalance_id")
        try:
            if "rebalance_id" in fields:
                proposal = self.load_rebalance(fields["rebalance_id"])
                origin = "COST_REBALANCE"
                proposal_key = "rebalance_id"
                proposal_id = proposal["rebalance_id"]
            else:
                proposal = self.load_factor_rebalance(fields["factor_rebalance_id"])
                origin = "FACTOR_REBALANCE"
                proposal_key = "factor_rebalance_id"
                proposal_id = proposal["factor_rebalance_id"]
            source = self.load_size(proposal["size_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if proposal["dataset_id"] != source["dataset_id"]:
            raise ValueError(f"{proposal_key} must share the size dataset")
        if proposal["screen_id"] != source["screen_id"]:
            raise ValueError(f"{proposal_key} must share the size screen")
        if self._invalidation_hits(screen_id=source["screen_id"], size_id=source["size_id"]):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        at = _evidence_clock(fields["now"], source, proposal)
        lot = _whole_lot(fields.get("lot_size", source["request"]["lot_size"]))
        portfolio = Decimal(source["request"]["portfolio_notional"])
        source_by_name = {row["instrument_id"]: row for row in source["rows"]}
        def conflict() -> Contract:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  evidence_state="REBALANCE_SOURCE_CONFLICT", error=public_error("DATA_UNAVAILABLE"))

        if not allocation_eligible(source):
            return conflict()
        seen = set()
        marks = dict(source.get("marks") or {})
        sized: list[dict[str, Any]] = []
        actions_kept = 0
        actions_traded = 0
        actions_skipped = 0
        actions_shrunk = 0
        for row in sorted(proposal["rows"], key=lambda item: item["instrument_id"]):
            action = row.get("action", "KEEP")
            if action == "KEEP":
                actions_kept += 1
            elif action == "TRADE":
                actions_traded += 1
            elif action == "SKIP":
                actions_skipped += 1
            elif action == "SHRINK":
                actions_shrunk += 1
            else:
                raise ValueError("rebalance row action must be KEEP, TRADE, SKIP, or SHRINK")
            name = row["instrument_id"]
            if name in seen:
                return conflict()
            seen.add(name)
            side = row["side"]
            notional = Decimal(row["target_notional"])
            if side == "flat" and notional == 0:
                continue
            base = source_by_name.get(name)
            price = Decimal(row["reference_price"])
            if (not base or side != base["side"] or not 0 < notional <= Decimal(base["target_notional"])
                    or price <= 0 or price != Decimal(base["reference_price"])
                    or name not in marks or price != Decimal(marks[name]["price"])):
                return conflict()
            quantity = int(Fraction(notional) / Fraction(price) / Fraction(lot)) * lot
            if quantity > Decimal(base["quantity"]):
                return conflict()
            if quantity <= 0:
                continue
            sized.append({
                **base,
                "side": side,
                "target_notional": str(notional),
                "quantity": str(quantity),
                "reference_price": str(price),
                "research_weight": float(row.get("research_weight", base.get("research_weight", 0))),
                "rebalance_action": action,
                "rebalance_skip_reason": row.get("skip_reason"),
                "trading_approved": False,
            })
        if not sized:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        prior = {
            row["instrument_id"]: Decimal(row["target_notional"]) * (
                Decimal(1) if row["side"] == "buy" else Decimal(-1))
            for row in source["rows"]
        }
        current = {
            row["instrument_id"]: Decimal(row["target_notional"]) * (
                Decimal(1) if row["side"] == "buy" else Decimal(-1))
            for row in sized
        }
        names = set(prior) | set(current)
        turnover = sum((abs(current.get(name, Decimal(0)) - prior.get(name, Decimal(0)))
                        for name in names), Decimal(0)) / Decimal(2)
        turnover_nav = turnover / portfolio if portfolio > 0 else Decimal(0)
        gross = sum((Decimal(row["target_notional"]) for row in sized), Decimal(0))
        net = sum((Decimal(row["target_notional"]) * (1 if row["side"] == "buy" else -1)
                   for row in sized), Decimal(0))
        request = {
            "portfolio_notional": str(portfolio),
            "max_name_notional": source["request"]["max_name_notional"],
            "lot_size": lot,
            "max_age_seconds": source["request"].get("max_age_seconds", 86_400),
            "vol_scale": source["request"].get("vol_scale", "1"),
            "vol_scale_source": origin,
            "annualization": source["request"].get("annualization", 252),
            "previous_size_id": source["size_id"],
            "size_turnover_nav": str(turnover_nav),
            proposal_key: proposal_id,
            "materialized_from": origin,
            "source_guard": REBALANCE_POLICY,
            "rebalance_mode": (proposal.get("request") or {}).get("mode"),
        }
        body = {
            "schema_version": SIZING,
            "as_of": at.isoformat(),
            "dataset_id": source["dataset_id"],
            "screen_id": source["screen_id"],
            "signal_id": source["signal_id"],
            "previous_size_id": source["size_id"],
            "rebalance_id": proposal_id if origin == "COST_REBALANCE" else None,
            "factor_rebalance_id": proposal_id if origin == "FACTOR_REBALANCE" else None,
            "findings_id": source.get("findings_id"),
            "calculator_record_id": source.get("calculator_record_id"),
            "source": source["source"],
            "input_classification": source["input_classification"],
            "request": request,
            "rows": sized,
            "marks": marks,
            "risk": {"state": "NOT_REQUESTED", "data": None},
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "SIMULATED_PLAN",
            "metrics": {
                "names": len(sized),
                "gross_notional": str(gross),
                "net_notional": str(net),
                "gross_exposure": str(gross / portfolio if portfolio > 0 else Decimal(0)),
                "net_exposure": str(net / portfolio if portfolio > 0 else Decimal(0)),
                "capped_names": sum(1 for row in sized if row.get("capped")),
                "vol_scale": request["vol_scale"],
                "vol_scale_source": origin,
                "gross_exposure_cap_applied": False,
                "adv_participation_cap_applied": False,
                "size_turnover_nav": str(turnover_nav),
                "size_turnover_cap_applied": False,
                "findings_applied": False,
                "allocation_weights_applied": False,
                "rebalance_actions_kept": actions_kept,
                "rebalance_actions_traded": actions_traded,
                "rebalance_actions_skipped": actions_skipped,
                "rebalance_actions_shrunk": actions_shrunk,
                "materialized_from": origin,
                "trading_approved": False,
            },
            "notes": [
                "Position sizes materialized from a cost or factor rebalance proposal.",
                "previous_size_id chains to the proposal size_id for turnover and delta TCA.",
                "KEEP/TRADE/SKIP/SHRINK notionals are preserved; flat SKIP/KEEP zeros are dropped.",
                "No broker order, OMS prepare, or trading approval is established.",
            ],
        }
        identity = _hash(body)
        document = {**body, "size_id": identity}
        self._path("sizes").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("sizes/" + identity + ".json"), dumps(document).encode())
        return self._contract(document, title="Unapproved research position sizes from rebalance",
                              model_version=SIZING,
                              evidence="HASH_VERIFIED_RESEARCH_POSITION_SIZING",
                              identity_key="size_id")

    @_research_context
    def estimate_cost(self, payload: dict[str, Any]) -> Contract:
        """Pre-trade TCA on research sizes using square-root impact against ADV.

        Trades are the full size book from flat cash, or the signed notional
        delta versus ``previous_size_id``. Costs stay ESTIMATED; nothing here
        observes fills, connects a broker, or approves trading.
        """
        fields = _fields(payload, {"size_id", "now", "previous_size_id", "spread_bps",
                                   "commission_bps", "impact_eta", "adv_lookback_bars"},
                         {"size_id", "now"})
        try:
            sized = self.load_size(fields["size_id"])
            previous = (self.load_size(fields["previous_size_id"])
                        if "previous_size_id" in fields else None)
            dataset = PersistedDatasetWorkspace(self.base_dir).load(sized["dataset_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if self._invalidation_hits(screen_id=sized["screen_id"], size_id=sized["size_id"]):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if previous is not None:
            if previous["dataset_id"] != sized["dataset_id"]:
                raise ValueError("previous_size_id must share the size dataset")
            if self._invalidation_hits(size_id=previous["size_id"]):
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE",
                                      scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
        at = _evidence_clock(fields["now"], sized, previous)
        spread_bps = _positive(fields.get("spread_bps", "4"), "spread_bps")
        commission_bps = _positive(fields.get("commission_bps", "1"), "commission_bps")
        if spread_bps > Decimal("500") or commission_bps > Decimal("500"):
            raise ValueError("spread_bps and commission_bps must lie in (0, 500]")
        impact_eta = _positive(fields.get("impact_eta", "0.10"), "impact_eta")
        if impact_eta > Decimal("10"):
            raise ValueError("impact_eta must lie in (0, 10]")
        lookback = integer(fields.get("adv_lookback_bars", 20), "adv_lookback_bars", 5, 252)
        portfolio = Decimal(sized["request"]["portfolio_notional"])
        current = {
            row["instrument_id"]: Decimal(row["target_notional"]) * (
                Decimal(1) if row["side"] == "buy" else Decimal(-1))
            for row in sized["rows"]
        }
        prior = {}
        if previous is not None:
            prior = {
                row["instrument_id"]: Decimal(row["target_notional"]) * (
                    Decimal(1) if row["side"] == "buy" else Decimal(-1))
                for row in previous["rows"]
            }
        marks = {row["instrument_id"]: row for row in sized["rows"]}
        if previous is not None:
            for row in previous["rows"]:
                marks.setdefault(row["instrument_id"], row)
        names = sorted(set(current) | set(prior))
        volume_window = VolumeWindow(dataset, at, lookback)
        bp = Decimal("0.0001")
        rows_out: list[dict[str, Any]] = []
        total_notional = Decimal(0)
        total_fees = Decimal(0)
        total_spread = Decimal(0)
        total_impact = Decimal(0)
        for name in names:
            delta = current.get(name, Decimal(0)) - prior.get(name, Decimal(0))
            if delta == 0:
                continue
            trade_notional = abs(delta)
            mark = marks[name]
            price = Decimal(mark["reference_price"])
            if price <= 0:
                raise ValueError("reference_price must be positive")
            quantity = trade_notional / price
            measured = volume_window.measure(name)
            if measured is None or measured[0] <= 0:
                return _liquidity_stop(measured is None)
            adv, _, evidence = measured
            participation = trade_notional / adv
            impact_bps = impact_eta * participation.sqrt() * Decimal(10_000)
            fees = trade_notional * commission_bps * bp
            spread_cost = trade_notional * spread_bps * bp / Decimal(2)
            impact_cost = trade_notional * impact_bps * bp
            one_way_bps = commission_bps + (spread_bps / Decimal(2)) + impact_bps
            side = "BUY" if delta > 0 else "SELL"
            rows_out.append({
                "instrument_id": name,
                "side": side,
                "trade_notional": str(trade_notional),
                "quantity": str(quantity),
                "reference_price": str(price),
                "adv_dollar": str(adv),
                "volume_window": evidence,
                "participation": str(participation),
                "spread_bps": str(spread_bps),
                "commission_bps": str(commission_bps),
                "impact_eta": str(impact_eta),
                "impact_bps": str(impact_bps),
                "one_way_bps": str(one_way_bps),
                "transaction_fees": str(fees),
                "spread_cost": str(spread_cost),
                "market_impact": str(impact_cost),
                "evidence_class": "ESTIMATED",
                "model": "half-spread + commission + square-root impact",
                "trading_approved": False,
            })
            total_notional += trade_notional
            total_fees += fees
            total_spread += spread_cost
            total_impact += impact_cost
        total_cost = total_fees + total_spread + total_impact
        turnover_nav = (total_notional / Decimal(2) / portfolio) if portfolio > 0 else Decimal(0)
        # A zero-delta book is an AVAILABLE zero-cost estimate (no rebalance trades),
        # not an unavailable research artifact — schedule ticks rely on this.
        body = {
            "schema_version": COST,
            "as_of": at.isoformat(),
            "dataset_id": sized["dataset_id"],
            "screen_id": sized["screen_id"],
            "signal_id": sized["signal_id"],
            "size_id": sized["size_id"],
            "previous_size_id": previous["size_id"] if previous is not None else None,
            "source": sized["source"],
            "input_classification": sized["input_classification"],
            "request": {
                "spread_bps": str(spread_bps),
                "commission_bps": str(commission_bps),
                "impact_eta": str(impact_eta),
                "adv_lookback_bars": lookback,
                "portfolio_notional": str(portfolio),
                "trade_basis": "DELTA_VS_PREVIOUS" if previous is not None else "OPEN_FROM_FLAT",
            },
            "rows": rows_out,
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "MODEL_ESTIMATE",
            "metrics": {
                "names": len(rows_out),
                "trade_notional": str(total_notional),
                "turnover_nav": str(turnover_nav),
                "transaction_fees": str(total_fees),
                "spread_cost": str(total_spread),
                "market_impact": str(total_impact),
                "total_estimated_cost": str(total_cost),
                "total_estimated_cost_bps": (
                    None if total_notional == 0 else str(total_cost / total_notional * Decimal(10_000))),
                "cost_nav": str(total_cost / portfolio),
                "evidence_class": "ESTIMATED",
                "trading_approved": False,
            },
            "notes": [
                "Pre-trade costs use half-spread, commission, and square-root impact against trailing ADV.",
                "ADV is the mean of close×volume over adv_lookback_bars ending at the request clock.",
                "Estimates are never summed with simulated or observed fills.",
                "No broker order, OMS prepare, or trading approval is established.",
            ],
        }
        identity = _hash(body)
        document = {**body, "cost_id": identity}
        self._path("costs").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("costs/" + identity + ".json"), dumps(document).encode())
        return self._contract(document, title="Unapproved research pre-trade cost estimate",
                              model_version=COST,
                              evidence="HASH_VERIFIED_RESEARCH_PRETRADE_COST",
                              identity_key="cost_id")

    def load_cost(self, cost_id: str) -> dict[str, Any]:
        identity = sha256(cost_id)
        path = self._path("costs/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research cost estimate unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "cost_id"}
        if document.get("cost_id") != identity or _hash(body) != identity or body.get("schema_version") != COST:
            raise ValueError("cost estimate artifact integrity mismatch")
        return document

    def replay_cost(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"cost_id"}, {"cost_id"})
        try:
            document = self.load_cost(payload["cost_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document, title="Unapproved research pre-trade cost estimate",
                              model_version=COST,
                              evidence="HASH_VERIFIED_RESEARCH_PRETRADE_COST",
                              identity_key="cost_id")

    @_research_context
    def cost_rebalance(self, payload: dict[str, Any]) -> Contract:
        """Propose a cost-aware research book from a sized target and TCA estimate.

        Modes skip expensive or tiny trades, shrink turnover when cost_nav exceeds a
        bound, or gate trades whose ESTIMATED cost exceeds an uncalibrated alpha budget.
        Emits a research proposal only — no OMS prepare, broker, or trading approval.
        """
        modes = frozenset({"SKIP_BELOW_COST", "SHRINK_TO_COST", "ALPHA_COST_GATE"})
        fields = _fields(payload, {"size_id", "cost_id", "now", "mode", "previous_size_id",
                                   "spread_bps", "commission_bps", "impact_eta",
                                   "adv_lookback_bars", "min_trade_notional", "max_one_way_bps",
                                   "max_cost_nav", "alpha_scale"},
                         {"size_id", "now", "mode"})
        mode = fields["mode"]
        if mode not in modes:
            raise ValueError("mode must be SKIP_BELOW_COST, SHRINK_TO_COST, or ALPHA_COST_GATE")
        try:
            sized = self.load_size(fields["size_id"])
            if "cost_id" in fields:
                cost = self.load_cost(fields["cost_id"])
            else:
                cost_payload = {"size_id": fields["size_id"], "now": fields["now"]}
                for key in ("previous_size_id", "spread_bps", "commission_bps", "impact_eta",
                            "adv_lookback_bars"):
                    if key in fields:
                        cost_payload[key] = fields[key]
                costed = self.estimate_cost(cost_payload).to_dict()
                if costed["state"] != State.AVAILABLE.value or not isinstance(costed.get("data"), dict):
                    return Contract.admit(costed["state"], costed.get("data"),
                                          source="persisted-research-strategy",
                                          classification=costed["provenance"]["classification"],
                                          as_of=costed["provenance"].get("as_of"),
                                          scope="workspace.research-strategy",
                                          error=costed.get("error"),
                                          readiness="RESEARCH_ONLY")
                cost = costed["data"]
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if cost["size_id"] != sized["size_id"]:
            raise ValueError("cost_id must reference the same size_id")
        if cost["dataset_id"] != sized["dataset_id"]:
            raise ValueError("cost_id must share the size dataset")
        if self._invalidation_hits(screen_id=sized["screen_id"], size_id=sized["size_id"]):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        previous = None
        previous_id = cost.get("previous_size_id")
        if previous_id:
            try:
                previous = self.load_size(previous_id)
            except FileNotFoundError:
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE",
                                      scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
            if previous["dataset_id"] != sized["dataset_id"]:
                raise ValueError("previous_size_id must share the size dataset")
            if self._invalidation_hits(size_id=previous["size_id"]):
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE",
                                      scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
        at = _evidence_clock(fields["now"], sized, cost, previous)
        portfolio = Decimal(sized["request"]["portfolio_notional"])
        target = {
            row["instrument_id"]: Decimal(row["target_notional"]) * (
                Decimal(1) if row["side"] == "buy" else Decimal(-1))
            for row in sized["rows"]
        }
        weights = {row["instrument_id"]: Decimal(str(row.get("research_weight", 0)))
                   for row in sized["rows"]}
        marks = {row["instrument_id"]: row for row in sized["rows"]}
        prior: dict[str, Decimal] = {}
        if previous is not None:
            prior = {
                row["instrument_id"]: Decimal(row["target_notional"]) * (
                    Decimal(1) if row["side"] == "buy" else Decimal(-1))
                for row in previous["rows"]
            }
            for row in previous["rows"]:
                marks.setdefault(row["instrument_id"], row)
        cost_by_name = {row["instrument_id"]: row for row in cost["rows"]}
        min_trade = _positive(fields.get("min_trade_notional", "0"), "min_trade_notional", zero=True)
        max_bps = None
        if "max_one_way_bps" in fields:
            max_bps = _positive(fields["max_one_way_bps"], "max_one_way_bps")
            if max_bps > Decimal("10_000"):
                raise ValueError("max_one_way_bps must lie in (0, 10000]")
        max_cost_nav: Decimal | None = None
        if mode == "SHRINK_TO_COST":
            max_cost_nav = _positive(fields.get("max_cost_nav", "0.001"), "max_cost_nav")
            if max_cost_nav > Decimal("1"):
                raise ValueError("max_cost_nav must lie in (0, 1]")
        alpha_scale: Decimal | None = None
        if mode == "ALPHA_COST_GATE":
            alpha_scale = _positive(fields.get("alpha_scale", "0.01"), "alpha_scale")
            if alpha_scale > Decimal("10"):
                raise ValueError("alpha_scale must lie in (0, 10]")

        proposed = dict(target)
        actions: dict[str, tuple[str, str | None]] = {}
        cost_nav = Decimal(cost["metrics"]["cost_nav"])
        scale = Decimal(1)

        if mode == "SHRINK_TO_COST":
            assert max_cost_nav is not None
            if cost_nav > max_cost_nav and cost_nav > 0:
                scale = max_cost_nav / cost_nav
                if scale > 1:
                    scale = Decimal(1)
                for name in set(target) | set(prior):
                    delta = target.get(name, Decimal(0)) - prior.get(name, Decimal(0))
                    proposed[name] = prior.get(name, Decimal(0)) + scale * delta
                for name in set(proposed):
                    if proposed[name] == 0 and name not in target and name not in prior:
                        del proposed[name]

        for name in set(target) | set(prior) | set(cost_by_name):
            tgt = target.get(name, Decimal(0))
            prv = prior.get(name, Decimal(0))
            prop = proposed.get(name, tgt)
            delta = tgt - prv
            trade_notional = abs(delta)
            skip_reason = None
            action = "KEEP"
            if trade_notional == 0 and abs(prop - prv) == 0:
                action = "KEEP"
                proposed[name] = prv
            elif mode == "SHRINK_TO_COST":
                if scale < 1 and trade_notional > 0:
                    action = "SHRINK"
                    skip_reason = "COST_NAV_SHRINK"
                elif abs(prop - prv) > 0:
                    action = "TRADE"
                else:
                    action = "KEEP"
            elif mode == "SKIP_BELOW_COST":
                row = cost_by_name.get(name)
                if row is None or trade_notional == 0:
                    action = "KEEP" if abs(tgt - prv) == 0 else "TRADE"
                    proposed[name] = tgt
                else:
                    one_way = Decimal(row["one_way_bps"])
                    notional = Decimal(row["trade_notional"])
                    if min_trade > 0 and notional < min_trade:
                        action, skip_reason = "SKIP", "BELOW_MIN_TRADE_NOTIONAL"
                        proposed[name] = prv
                    elif max_bps is not None and one_way > max_bps:
                        action, skip_reason = "SKIP", "ABOVE_MAX_ONE_WAY_BPS"
                        proposed[name] = prv
                    else:
                        action = "TRADE"
                        proposed[name] = tgt
            else:  # ALPHA_COST_GATE
                assert alpha_scale is not None
                row = cost_by_name.get(name)
                if row is None or trade_notional == 0:
                    action = "KEEP" if abs(tgt - prv) == 0 else "TRADE"
                    proposed[name] = tgt
                else:
                    trade_est = (Decimal(row["transaction_fees"]) + Decimal(row["spread_cost"])
                                 + Decimal(row["market_impact"]))
                    weight = abs(weights.get(name, Decimal(0)))
                    budget = weight * alpha_scale * portfolio
                    if trade_est > budget:
                        action, skip_reason = "SKIP", "ALPHA_COST_GATE"
                        proposed[name] = prv
                    else:
                        action = "TRADE"
                        proposed[name] = tgt
            actions[name] = (action, skip_reason)

        rows_out: list[dict[str, Any]] = []
        trades_proposed = 0
        trades_skipped = 0
        total_est = Decimal(0)
        trade_notional_sum = Decimal(0)
        for name in sorted(set(proposed) | set(actions)):
            signed = proposed.get(name, Decimal(0))
            if signed == 0 and name not in target and name not in prior:
                continue
            mark = marks.get(name)
            if mark is None:
                continue
            price = Decimal(mark["reference_price"])
            notional = abs(signed)
            quantity = (notional / price) if price > 0 else Decimal(0)
            action, skip_reason = actions.get(name, ("KEEP", None))
            if action == "TRADE" or action == "SHRINK":
                trades_proposed += 1
            elif action == "SKIP":
                trades_skipped += 1
            row_cost = cost_by_name.get(name)
            est: Decimal | None = None
            trade_n: Decimal | None = None
            if row_cost is not None and action in {"TRADE", "SHRINK"}:
                base_est = (Decimal(row_cost["transaction_fees"]) + Decimal(row_cost["spread_cost"])
                            + Decimal(row_cost["market_impact"]))
                est = base_est * scale if action == "SHRINK" else base_est
                trade_n = abs(signed - prior.get(name, Decimal(0)))
                total_est += est
                trade_notional_sum += trade_n
            elif row_cost is not None and action == "SKIP":
                trade_n = Decimal(row_cost["trade_notional"])
            entry = {
                "instrument_id": name,
                "side": "buy" if signed > 0 else ("sell" if signed < 0 else "flat"),
                "target_notional": str(notional),
                "quantity": str(quantity),
                "reference_price": str(price),
                "action": action,
                "trade_notional": None if trade_n is None else str(trade_n),
                "estimated_cost": None if est is None else str(est),
                "skip_reason": skip_reason,
                "research_weight": float(weights.get(name, Decimal(0))),
                "trading_approved": False,
            }
            rows_out.append(entry)
        # Drop pure flat KEEP zeros with no prior/target interest
        rows_out = [r for r in rows_out if not (
            r["side"] == "flat" and r["action"] == "KEEP" and Decimal(r["target_notional"]) == 0)]
        turnover = Decimal(0)
        for name in set(proposed) | set(prior):
            turnover += abs(proposed.get(name, Decimal(0)) - prior.get(name, Decimal(0)))
        turnover = turnover / Decimal(2)
        turnover_nav = turnover / portfolio if portfolio > 0 else Decimal(0)
        body = {
            "schema_version": COST_REBALANCE,
            "as_of": at.isoformat(),
            "dataset_id": sized["dataset_id"],
            "screen_id": sized["screen_id"],
            "signal_id": sized["signal_id"],
            "size_id": sized["size_id"],
            "previous_size_id": previous["size_id"] if previous is not None else None,
            "cost_id": cost["cost_id"],
            "source": sized["source"],
            "input_classification": sized["input_classification"],
            "request": {
                "mode": mode,
                "min_trade_notional": str(min_trade),
                "max_one_way_bps": None if max_bps is None else str(max_bps),
                "max_cost_nav": None if max_cost_nav is None else str(max_cost_nav),
                "alpha_scale": None if alpha_scale is None else str(alpha_scale),
                "shrink_scale": str(scale),
                "portfolio_notional": str(portfolio),
                "trade_basis": cost["request"]["trade_basis"],
            },
            "rows": rows_out,
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "MODEL_ESTIMATE",
            "metrics": {
                "names": len(rows_out),
                "trades_proposed": trades_proposed,
                "trades_skipped": trades_skipped,
                "turnover_nav": str(turnover_nav),
                "trade_notional": str(trade_notional_sum),
                "total_estimated_cost": str(total_est),
                "cost_nav": str(total_est / portfolio if portfolio > 0 else Decimal(0)),
                "input_cost_nav": str(cost_nav),
                "evidence_class": "ESTIMATED",
                "trading_approved": False,
            },
            "notes": [
                "Cost-aware rebalance proposes KEEP/TRADE/SKIP/SHRINK actions from ESTIMATED TCA.",
                "ALPHA_COST_GATE uses uncalibrated research_weight × alpha_scale × portfolio as a dollar budget.",
                "Proposals never prepare OMS intents, connect a broker, or approve trading.",
                "Sized books are not rewritten; this artifact is advisory relative to size_id.",
            ],
        }
        identity = _hash(body)
        document = {**body, "rebalance_id": identity}
        self._path("rebalances").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("rebalances/" + identity + ".json"), dumps(document).encode())
        return self._contract(document, title="Unapproved research cost-aware rebalance proposal",
                              model_version=COST_REBALANCE,
                              evidence="HASH_VERIFIED_RESEARCH_COST_REBALANCE",
                              identity_key="rebalance_id")

    def load_rebalance(self, rebalance_id: str) -> dict[str, Any]:
        identity = sha256(rebalance_id)
        path = self._path("rebalances/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research cost rebalance unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "rebalance_id"}
        if (document.get("rebalance_id") != identity or _hash(body) != identity
                or body.get("schema_version") != COST_REBALANCE):
            raise ValueError("cost rebalance artifact integrity mismatch")
        return document

    def replay_rebalance(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"rebalance_id"}, {"rebalance_id"})
        try:
            document = self.load_rebalance(payload["rebalance_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document, title="Unapproved research cost-aware rebalance proposal",
                              model_version=COST_REBALANCE,
                              evidence="HASH_VERIFIED_RESEARCH_COST_REBALANCE",
                              identity_key="rebalance_id")

    @_research_context
    def factor_exposure(self, payload: dict[str, Any]) -> Contract:
        """Attribute PCA factor risk for a saved size book from its dataset panel.

        Fits ``Σ = BB′ + D`` on aligned return_1 rows, reports ex-ante vol,
        systematic/specific shares, factor loadings, and trailing equal-weight
        market beta. Optional ``max_ex_ante_vol`` / ``max_systematic_share`` flag
        research breaches without approving or blocking trading.
        """
        fields = _fields(payload, {"size_id", "now", "n_factors", "min_obs", "lookback",
                                   "shrinkage", "max_ex_ante_vol", "max_systematic_share",
                                   "annualization"},
                         {"size_id", "now"})
        try:
            sized = self.load_size(fields["size_id"])
            dataset = PersistedDatasetWorkspace(self.base_dir).load(sized["dataset_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if self._invalidation_hits(screen_id=sized["screen_id"], size_id=sized["size_id"]):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        at = _evidence_clock(fields["now"], sized)
        n_factors = integer(fields.get("n_factors", 3), "n_factors", 1, 8)
        min_obs = integer(fields.get("min_obs", 40), "min_obs", 20, 252)
        lookback = integer(fields.get("lookback", min(63, min_obs)), "lookback", 5, 252)
        shrinkage = number(fields.get("shrinkage", 0.15), "shrinkage", low=0, high=1)
        annualization = integer(fields.get("annualization", 252), "annualization", 1, 1000000)
        portfolio = Decimal(sized["request"]["portfolio_notional"])
        if portfolio <= 0:
            raise ValueError("sized portfolio_notional must be positive")
        weights = pd.Series({
            row["instrument_id"]: float(
                Decimal(row["target_notional"]) * (Decimal(1) if row["side"] == "buy" else Decimal(-1))
                / portfolio)
            for row in sized["rows"]
        }, dtype=float)
        if weights.empty or float(weights.abs().sum()) <= 0:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        panel = pd.DataFrame(dataset["panel_rows"])
        if "return_1" not in panel.columns:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        symbols = sorted(weights.index.tolist())
        complete = panel.pivot(index="timestamp", columns="instrument_id", values="return_1").reindex(
            columns=symbols).dropna()
        if len(complete) < min_obs:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        from gig.risk.exposures import factor_exposures
        from gig.risk.factor_model import fit_statistical_risk_model, risk_report
        report = risk_report(weights, complete, n_factors=n_factors, shrinkage=shrinkage, annualization=annualization)
        if not report.get("available"):
            # Fallback with explicit min_obs for shorter research panels.
            model = fit_statistical_risk_model(
                complete, n_factors=n_factors, min_obs=min_obs, shrinkage=shrinkage)
            if model is None:
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE",
                                      scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
            decomposition = model.decompose(weights, annualization=annualization)
            book_exposure = model.factor_exposure(weights)
            report = {
                "available": True,
                "n_obs": model.n_obs,
                "n_factors": model.n_factors,
                "explained": model.explained,
                "ex_ante_vol": decomposition["ex_ante_vol"],
                "systematic_share": decomposition["systematic_share"],
                "specific_share": decomposition["specific_share"],
                "factor_exposure": {str(k): float(v) for k, v in book_exposure.items()},
                "shrinkage": shrinkage,
                "equation": "Σ = BB′ + D",
            }
        report["annualization"] = annualization
        window = min(lookback, len(complete))
        trailing = factor_exposures(weights, complete, pd.Series(dtype=object), window=window)
        breaches: list[str] = []
        if "max_ex_ante_vol" in fields:
            bound = _positive(fields["max_ex_ante_vol"], "max_ex_ante_vol")
            if bound > Decimal("5"):
                raise ValueError("max_ex_ante_vol exceeds the research bound")
            if report.get("ex_ante_vol") is not None and Decimal(str(report["ex_ante_vol"])) > bound:
                breaches.append("MAX_EX_ANTE_VOL")
        if "max_systematic_share" in fields:
            share_bound = float(_positive(fields["max_systematic_share"], "max_systematic_share"))
            if not 0 < share_bound <= 1:
                raise ValueError("max_systematic_share must lie in (0, 1]")
            sys_share = report.get("systematic_share")
            if sys_share is not None and sys_share == sys_share and float(sys_share) > share_bound:
                breaches.append("MAX_SYSTEMATIC_SHARE")
        body = {
            "schema_version": FACTOR_EXPOSURE,
            "as_of": at.isoformat(),
            "dataset_id": sized["dataset_id"],
            "screen_id": sized["screen_id"],
            "size_id": sized["size_id"],
            "source": sized["source"],
            "input_classification": sized["input_classification"],
            "request": {
                "n_factors": n_factors,
                "min_obs": min_obs,
                "lookback": lookback,
                "shrinkage": shrinkage,
                "annualization": annualization,
                "max_ex_ante_vol": None if "max_ex_ante_vol" not in fields
                else str(_positive(fields["max_ex_ante_vol"], "max_ex_ante_vol")),
                "max_systematic_share": None if "max_systematic_share" not in fields
                else float(fields["max_systematic_share"]),
            },
            "weights": {name: float(weights[name]) for name in symbols},
            "report": report,
            "trailing": {
                "lookback": window,
                "trailing_beta": trailing.get("trailing_beta"),
                "net": trailing.get("net"),
                "gross": trailing.get("gross"),
                "n_long": trailing.get("n_long"),
                "n_short": trailing.get("n_short"),
                "method": "EQUAL_WEIGHT_UNIVERSE_TRAILING_BETA",
            },
            "breaches": breaches,
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "MODEL_ESTIMATE",
            "metrics": {
                "names": len(symbols),
                "ex_ante_vol": report.get("ex_ante_vol"),
                "systematic_share": report.get("systematic_share"),
                "trailing_beta": trailing.get("trailing_beta"),
                "breach_count": len(breaches),
                "trading_approved": False,
            },
            "notes": [
                "Factor exposures are a descriptive PCA risk attribution on the sized research book.",
                "Σ = BB′ + D uses asymptotic principal components; not a licensed Barra/Axioma model.",
                "Optional max_ex_ante_vol / max_systematic_share only flag research breaches.",
                "No broker order, OMS prepare, or trading approval is established.",
            ],
        }
        identity = _hash(body)
        document = {**body, "exposure_id": identity}
        self._path("factor-exposures").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("factor-exposures/" + identity + ".json"), dumps(document).encode())
        return self._contract(document, title="Unapproved research factor exposure attribution",
                              model_version=FACTOR_EXPOSURE,
                              evidence="HASH_VERIFIED_RESEARCH_FACTOR_EXPOSURE",
                              identity_key="exposure_id")

    def load_factor_exposure(self, exposure_id: str) -> dict[str, Any]:
        identity = sha256(exposure_id)
        path = self._path("factor-exposures/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research factor exposure unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "exposure_id"}
        if (document.get("exposure_id") != identity or _hash(body) != identity
                or body.get("schema_version") != FACTOR_EXPOSURE):
            raise ValueError("factor exposure artifact integrity mismatch")
        return document

    def replay_factor_exposure(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"exposure_id"}, {"exposure_id"})
        try:
            document = self.load_factor_exposure(payload["exposure_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document, title="Unapproved research factor exposure attribution",
                              model_version=FACTOR_EXPOSURE,
                              evidence="HASH_VERIFIED_RESEARCH_FACTOR_EXPOSURE",
                              identity_key="exposure_id")

    @_research_context
    def factor_rebalance(self, payload: dict[str, Any]) -> Contract:
        """Propose a factor-risk shrink of a sized research book.

        ``SHRINK_TO_VOL`` scales gross target notionals uniformly until
        ex-ante vol ≤ ``max_ex_ante_vol`` (portfolio vol is homogeneous of
        degree 1 under ``Σ = BB′ + D``). Optional ``exposure_id`` reuses a
        prior attribution; otherwise a PCA exposure is fitted and persisted.
        Advisory only — sized books are not rewritten; broker stays off.
        """
        modes = frozenset({"SHRINK_TO_VOL"})
        fields = _fields(payload, {"size_id", "now", "mode", "exposure_id", "n_factors",
                                   "min_obs", "lookback", "shrinkage", "max_ex_ante_vol",
                                   "max_systematic_share", "annualization"},
                         {"size_id", "now", "mode", "max_ex_ante_vol"})
        mode = fields["mode"]
        if mode not in modes:
            raise ValueError("mode must be SHRINK_TO_VOL")
        max_vol = _positive(fields["max_ex_ante_vol"], "max_ex_ante_vol")
        if max_vol > Decimal("5"):
            raise ValueError("max_ex_ante_vol exceeds the research bound")
        try:
            sized = self.load_size(fields["size_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if self._invalidation_hits(screen_id=sized["screen_id"], size_id=sized["size_id"]):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        at = _evidence_clock(fields["now"], sized)
        exposure: dict[str, Any] | None = None
        if "exposure_id" in fields:
            try:
                exposure = self.load_factor_exposure(fields["exposure_id"])
            except FileNotFoundError:
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE",
                                      scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
            _evidence_clock(at, exposure)
            if exposure["size_id"] != sized["size_id"]:
                raise ValueError("exposure_id must reference the same size_id")
            if exposure["dataset_id"] != sized["dataset_id"]:
                raise ValueError("exposure_id must share the size dataset")
        else:
            exp_payload: dict[str, Any] = {
                "size_id": sized["size_id"], "now": fields["now"],
                "max_ex_ante_vol": str(max_vol),
            }
            for key in ("n_factors", "min_obs", "lookback", "shrinkage",
                        "max_systematic_share", "annualization"):
                if key in fields:
                    exp_payload[key] = fields[key]
            attributed = self.factor_exposure(exp_payload).to_dict()
            if attributed["state"] != State.AVAILABLE.value or not isinstance(attributed.get("data"), dict):
                return Contract.admit(attributed["state"], attributed.get("data"),
                                      source="persisted-research-strategy",
                                      classification=attributed["provenance"]["classification"],
                                      as_of=attributed["provenance"].get("as_of"),
                                      scope="workspace.research-strategy",
                                      error=attributed.get("error"),
                                      readiness="RESEARCH_ONLY")
            exposure = attributed["data"]
        report = exposure.get("report") or {}
        if not report.get("available") or report.get("ex_ante_vol") is None:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        saved = exposure["request"]
        clock = integer(fields.get("annualization", saved["annualization"]), "annualization", 1, 1000000)
        if report.get("annualization", 252) != clock or saved["annualization"] != clock:
            raise ValueError("saved exposure annualization mismatch, refit the exposure")
        for key in ("n_factors", "min_obs", "lookback", "shrinkage"):
            if key in fields and (isinstance(fields[key], bool) or fields[key] != saved[key]):
                raise ValueError(f"saved exposure {key} mismatch")
        share_limit = fields.get("max_systematic_share", saved.get("max_systematic_share"))
        if share_limit is not None:
            bound = _positive(share_limit, "max_systematic_share")
            if bound > 1:
                raise ValueError("max_systematic_share exceeds one")
            observed = report.get("systematic_share")
            # Uniform gross scaling cannot repair a variance share violation.
            if observed is None or not np.isfinite(observed) or Decimal(str(observed)) > bound:
                return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                      classification="UNAVAILABLE", scope="workspace.research-strategy",
                                      error=public_error("DATA_UNAVAILABLE"))
        input_vol = Decimal(str(report["ex_ante_vol"]))
        if input_vol < 0 or not input_vol.is_finite():
            raise ValueError("ex_ante_vol from exposure must be a finite non-negative decimal")
        scale = Decimal(1)
        if input_vol > max_vol and input_vol > 0:
            scale = max_vol / input_vol
            if scale > 1:
                scale = Decimal(1)
        proposed_vol = input_vol * scale
        portfolio = Decimal(sized["request"]["portfolio_notional"])
        rows_out: list[dict[str, Any]] = []
        names_shrunk = 0
        gross = Decimal(0)
        for row in sorted(sized["rows"], key=lambda item: item["instrument_id"]):
            signed = Decimal(row["target_notional"]) * (
                Decimal(1) if row["side"] == "buy" else Decimal(-1))
            proposed = signed * scale
            notional = abs(proposed)
            price = Decimal(row["reference_price"])
            quantity = (notional / price) if price > 0 else Decimal(0)
            action = "KEEP"
            skip_reason = None
            if scale < 1 and abs(signed) > 0:
                action = "SHRINK"
                skip_reason = "EX_ANTE_VOL_SHRINK"
                names_shrunk += 1
            gross += notional
            rows_out.append({
                "instrument_id": row["instrument_id"],
                "side": "buy" if proposed > 0 else ("sell" if proposed < 0 else "flat"),
                "target_notional": str(notional),
                "quantity": str(quantity),
                "reference_price": str(price),
                "action": action,
                "skip_reason": skip_reason,
                "research_weight": float(
                    Decimal(str(row.get("research_weight", 0))) * scale),
                "trading_approved": False,
            })
        body = {
            "schema_version": FACTOR_REBALANCE,
            "as_of": at.isoformat(),
            "dataset_id": sized["dataset_id"],
            "screen_id": sized["screen_id"],
            "size_id": sized["size_id"],
            "exposure_id": exposure["exposure_id"],
            "source": sized["source"],
            "input_classification": sized["input_classification"],
            "request": {
                "mode": mode,
                "max_ex_ante_vol": str(max_vol),
                "max_systematic_share": None if share_limit is None else str(share_limit),
                "shrink_scale": str(scale),
                "portfolio_notional": str(portfolio),
                "n_factors": exposure["request"].get("n_factors"),
                "min_obs": exposure["request"].get("min_obs"),
                "lookback": exposure["request"].get("lookback"),
                "shrinkage": exposure["request"].get("shrinkage"),
                "annualization": exposure["request"].get("annualization"),
            },
            "rows": rows_out,
            "input_breaches": list(exposure.get("breaches") or []),
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "MODEL_ESTIMATE",
            "metrics": {
                "names": len(rows_out),
                "names_shrunk": names_shrunk,
                "shrink_scale": str(scale),
                "input_ex_ante_vol": str(input_vol),
                "proposed_ex_ante_vol": str(proposed_vol),
                "max_ex_ante_vol": str(max_vol),
                "systematic_share": report.get("systematic_share"),
                "gross_notional": str(gross),
                "trading_approved": False,
            },
            "notes": [
                "Factor rebalance proposes KEEP/SHRINK actions from PCA ex-ante vol bounds.",
                "SHRINK_TO_VOL scales gross notionals uniformly; systematic share is scale-invariant.",
                "Proposals never prepare OMS intents, connect a broker, or approve trading.",
                "Sized books are not rewritten; this artifact is advisory relative to size_id.",
            ],
        }
        identity = _hash(body)
        document = {**body, "factor_rebalance_id": identity}
        self._path("factor-rebalances").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("factor-rebalances/" + identity + ".json"), dumps(document).encode())
        return self._contract(document, title="Unapproved research factor shrink-to-vol proposal",
                              model_version=FACTOR_REBALANCE,
                              evidence="HASH_VERIFIED_RESEARCH_FACTOR_REBALANCE",
                              identity_key="factor_rebalance_id")

    def load_factor_rebalance(self, factor_rebalance_id: str) -> dict[str, Any]:
        identity = sha256(factor_rebalance_id)
        path = self._path("factor-rebalances/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research factor rebalance unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "factor_rebalance_id"}
        if (document.get("factor_rebalance_id") != identity or _hash(body) != identity
                or body.get("schema_version") != FACTOR_REBALANCE):
            raise ValueError("factor rebalance artifact integrity mismatch")
        return document

    def replay_factor_rebalance(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"factor_rebalance_id"}, {"factor_rebalance_id"})
        try:
            document = self.load_factor_rebalance(payload["factor_rebalance_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document, title="Unapproved research factor shrink-to-vol proposal",
                              model_version=FACTOR_REBALANCE,
                              evidence="HASH_VERIFIED_RESEARCH_FACTOR_REBALANCE",
                              identity_key="factor_rebalance_id")

    @_research_context
    def factor_attribution(self, payload: dict[str, Any]) -> Contract:
        """Ex-post PCA path attribution for a sized research book.

        Fits ``Σ = BB′ + D`` on the return panel up to the size clock, then
        walks ``horizon_bars`` of forward returns to split portfolio path PnL
        into systematic (common-factor) and specific contributions. Research
        diagnostics only — not broker P&L or trading approval.
        """
        fields = _fields(payload, {"size_id", "now", "horizon_bars", "outcome_dataset_id", "n_factors", "min_obs",
                                   "lookback", "shrinkage", "annualization"},
                         {"size_id", "now", "horizon_bars"})
        horizon = integer(fields["horizon_bars"], "horizon_bars", 1, 252)
        n_factors = integer(fields.get("n_factors", 3), "n_factors", 1, 8)
        min_obs = integer(fields.get("min_obs", 40), "min_obs", 20, 252)
        lookback = integer(fields.get("lookback", min(63, min_obs)), "lookback", 5, 252)
        shrinkage = number(fields.get("shrinkage", 0.15), "shrinkage", low=0, high=1)
        annualization = integer(fields.get("annualization", 252), "annualization", 1, 1000000)
        try:
            sized = self.load_size(fields["size_id"])
            datasets = PersistedDatasetWorkspace(self.base_dir)
            dataset = datasets.load(sized["dataset_id"])
            outcome, at = self._outcome_panel(dataset, fields, sized["as_of"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        if self._invalidation_hits(screen_id=sized["screen_id"], size_id=sized["size_id"]):
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        decision = aware_timestamp(sized["as_of"])
        portfolio = Decimal(sized["request"]["portfolio_notional"])
        if portfolio <= 0:
            raise ValueError("sized portfolio_notional must be positive")
        weights = pd.Series({
            row["instrument_id"]: float(
                (Fraction(row["quantity"]) * Fraction(row["reference_price"]) * (1 if row["side"] == "buy" else -1))
                / Fraction(portfolio))
            for row in sized["rows"]
        }, dtype=float)
        if weights.empty or float(weights.abs().sum()) <= 0:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        panel = pd.DataFrame(dataset["panel_rows"])
        if "return_1" not in panel.columns or "timestamp" not in panel.columns:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        symbols = sorted(weights.index.tolist())
        wide = panel.pivot(index="timestamp", columns="instrument_id", values="return_1")
        wide.index = pd.to_datetime(wide.index, utc=True)
        wide = wide.sort_index().reindex(columns=symbols)
        estimation = wide.loc[wide.index <= decision].dropna()
        if len(estimation) > lookback:
            estimation = estimation.iloc[-lookback:]
        if len(estimation) < min_obs:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        from gig.risk.factor_model import fit_statistical_risk_model
        model = fit_statistical_risk_model(
            estimation, n_factors=n_factors, min_obs=min_obs, shrinkage=shrinkage)
        if model is None:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        raw = dataset["request"]["adjustment"] == "RAW"
        outcome_rows = pd.DataFrame(outcome["panel_rows"])
        closes = outcome_rows.pivot(index="timestamp", columns="instrument_id", values="raw_close")
        closes.index = pd.to_datetime(closes.index, utc=True)
        closes = closes.reindex(columns=symbols)
        entry = {r["instrument_id"]: float(r["reference_price"]) for r in sized["rows"]}
        previous = np.array([entry[name] for name in symbols])
        outcomes = outcome_rows.pivot(index="timestamp", columns="instrument_id", values="return_1")
        outcomes.index = pd.to_datetime(outcomes.index, utc=True)
        forward = outcomes.loc[(outcomes.index > decision) & (outcomes.index <= at)].sort_index().reindex(columns=symbols).head(horizon)
        b = model.exposures.reindex(index=symbols).to_numpy(dtype=float)
        w = weights.reindex(symbols).to_numpy(dtype=float)
        if not np.isfinite(b).all() or not np.isfinite(w).all():
            raise ValueError("incomplete attribution exposures")
        projection = np.linalg.pinv(b)
        marked_weights = w.copy()
        path_rows: list[dict[str, Any]] = []
        cum_total = 0.0
        cum_systematic = 0.0
        cum_specific = 0.0
        factor_names = list(model.exposures.columns)
        cum_factors = {name: 0.0 for name in factor_names}
        for stamp, row in forward.iterrows():
            r = row.to_numpy(dtype=float)
            if not np.isfinite(r).all():
                break
            if raw:
                current = closes.loc[stamp].to_numpy(dtype=float)
                if not np.isfinite(current).all() or (current <= 0).any():
                    break
                r = current / previous - 1
                previous = current
            # Contribution is in units of initial capital. Exposures drift
            # with the fixed quantities, with no implicit daily rebalance.
            total = float(marked_weights @ r)
            scores = projection @ r
            book_loadings = b.T @ marked_weights
            marked_weights *= 1 + r
            factor_parts = {
                name: float(book_loadings[index] * scores[index])
                for index, name in enumerate(factor_names)
            }
            systematic = float(sum(factor_parts.values()))
            specific = total - systematic
            cum_total += total
            cum_systematic += systematic
            cum_specific += specific
            for name, value in factor_parts.items():
                cum_factors[name] += value
            path_rows.append({
                "timestamp": pd.Timestamp(stamp).isoformat(),
                "portfolio_return": total,
                "systematic_return": systematic,
                "specific_return": specific,
                "factor_returns": factor_parts,
                "cumulative_total": cum_total,
                "cumulative_systematic": cum_systematic,
                "cumulative_specific": cum_specific,
                "trading_approved": False,
            })
        decomposition = model.decompose(weights, annualization=annualization)
        body = {
            "schema_version": FACTOR_ATTRIBUTION,
            "attribution_basis": "SIZED_LOTS_ON_INITIAL_CAPITAL_V2",
            "mark_method": "FROZEN_RAW_ENTRY_V2" if raw else "CHAINED_ADJUSTED_RETURNS_V2",
            "as_of": at.isoformat(),
            "dataset_id": sized["dataset_id"],
            "outcome_dataset_id": outcome["dataset_id"],
            "screen_id": sized["screen_id"],
            "size_id": sized["size_id"],
            "source": sized["source"],
            "input_classification": sized["input_classification"],
            "request": {
                "horizon_bars": horizon,
                "n_factors": model.n_factors,
                "min_obs": min_obs,
                "lookback": lookback,
                "shrinkage": shrinkage,
                "annualization": annualization,
                "decision_as_of": decision.isoformat(),
            },
            "weights": {name: float(weights[name]) for name in symbols},
            "ex_ante": {
                "ex_ante_vol": decomposition["ex_ante_vol"],
                "systematic_share": decomposition["systematic_share"],
                "specific_share": decomposition["specific_share"],
                "explained": model.explained,
                "n_obs": model.n_obs,
                "equation": "Σ = BB′ + D",
            },
            "path": path_rows,
            "broker_connected": False,
            "trading_approved": False,
            "economically_validated": False,
            "classification": "MODEL_ESTIMATE",
            "metrics": {
                "bars_observed": len(path_rows),
                "outcome_status": "COMPLETE" if len(path_rows) == horizon else ("PARTIAL" if path_rows else "UNAVAILABLE"),
                "horizon_bars": horizon,
                "cumulative_total": cum_total if path_rows else None,
                "cumulative_systematic": cum_systematic if path_rows else None,
                "cumulative_specific": cum_specific if path_rows else None,
                "factor_cumulative": cum_factors if path_rows else None,
                "systematic_share_of_path": (
                    cum_systematic / cum_total if cum_total != 0 else None),
                "trading_approved": False,
            },
            "notes": [
                "Attribution starts from whole sized lots at saved marks. Exposure drifts with prices without daily rebalancing.",
                "Contributions use initial research capital and exclude fees, financing and borrow.",
                "Systematic path PnL uses OLS factor scores on Σ = BB′ + D exposures fitted before the decision.",
                "Specific path PnL is the residual portfolio return; not a licensed Barra/Axioma attribution.",
                "No broker P&L, OMS prepare, or trading approval is established.",
            ],
        }
        identity = _hash(body)
        document = {**body, "attribution_id": identity}
        self._path("factor-attributions").mkdir(parents=True, exist_ok=True)
        write_immutable(self._path("factor-attributions/" + identity + ".json"), dumps(document).encode())
        return self._contract(document, title="Unapproved research factor path attribution",
                              model_version=FACTOR_ATTRIBUTION,
                              evidence="HASH_VERIFIED_RESEARCH_FACTOR_ATTRIBUTION",
                              identity_key="attribution_id")

    def load_factor_attribution(self, attribution_id: str) -> dict[str, Any]:
        identity = sha256(attribution_id)
        path = self._path("factor-attributions/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research factor attribution unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "attribution_id"}
        if (document.get("attribution_id") != identity or _hash(body) != identity
                or body.get("schema_version") != FACTOR_ATTRIBUTION):
            raise ValueError("factor attribution artifact integrity mismatch")
        return document

    def replay_factor_attribution(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"attribution_id"}, {"attribution_id"})
        try:
            document = self.load_factor_attribution(payload["attribution_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document, title="Unapproved research factor path attribution",
                              model_version=FACTOR_ATTRIBUTION,
                              evidence="HASH_VERIFIED_RESEARCH_FACTOR_ATTRIBUTION",
                              identity_key="attribution_id")

    def load(self, strategy_id: str) -> dict[str, Any]:
        identity = sha256(strategy_id)
        path = self._path("runs/" + identity + ".json")
        if not path.is_file():
            raise FileNotFoundError("research strategy unavailable")
        document = loads(path.read_bytes())
        body = {k: v for k, v in document.items() if k != "strategy_id"}
        if document.get("strategy_id") != identity or _hash(body) != identity or body.get("schema_version") != IMPLEMENTATION:
            raise ValueError("strategy artifact integrity mismatch")
        return document

    def replay(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"strategy_id"}, {"strategy_id"})
        try:
            document = self.load(payload["strategy_id"])
        except FileNotFoundError:
            return Contract.admit(State.UNAVAILABLE, None, source="persisted-research-strategy",
                                  classification="UNAVAILABLE", scope="workspace.research-strategy",
                                  error=public_error("DATA_UNAVAILABLE"))
        return self._contract(document)
