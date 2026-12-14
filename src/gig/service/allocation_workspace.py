"""Saved research -> constrained offline targets -> atomic durable intents.

Planning never submits or fills. Every mark comes from admitted source evidence,
and worst-case asynchronous fills must fit the explicit exposure policy.
"""
from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from decimal import Decimal, DecimalException
from fractions import Fraction
from pathlib import Path
from typing import Any

import pandas as pd

from gig.artifacts import write_immutable
from gig.data.validated import PointInTimeStore
from gig.execution.commitments import execution_gaps
from gig.execution.oms import TERMINAL, OfflineOMS, OrderReader, _decimal, _exact
from gig.execution.outbox import ExecutionOutbox
from gig.execution.scheduler import DurableTWAPScheduler
from gig.portfolio.construct import dollar_neutral_quantiles
from gig.portfolio.turnover import allocation_eligible
from gig.research.model_pipeline import integer, sha256
from gig.risk.analytics import portfolio_risk
from gig.risk.partial_fills import fill_policy, inherit_fill_policy, partial_fill_risk
from gig.risk.remaining_exposure import remaining_exposure, signed_bounds
from gig.risk.trade_capacity import assess_changes, capacity_limits
from gig.service.contracts import Contract, State
from gig.service.execution_workspace import _stamp
from gig.service.serialization import dumps, loads, public_error
from gig.service.workspace import TerminalWorkspace, _age, _fields, _number
from gig.timestamps import aware_timestamp


def _hash(value: Any) -> str:
    return hashlib.sha256(dumps(value).encode()).hexdigest()


def _fresh_at(at: pd.Timestamp, stamp: Any, maximum: float) -> bool:
    age_ns = at.value - aware_timestamp(stamp).value
    return 0 <= age_ns <= Fraction(str(maximum)) * 1_000_000_000


def _screen_allowed(root: Path, screen: dict[str, Any], decision: Any, size_id: str | None) -> bool:
    from gig.service.research_screen import screen_expired
    from gig.service.research_strategy import ResearchStrategyWorkspace

    return (screen["usable_for_portfolio"] and not screen_expired(screen, decision)
            and not ResearchStrategyWorkspace(root)._invalidation_hits(screen_id=screen["screen_id"], size_id=size_id))


def _worst_signed(initial: Fraction, changes: Iterable[Fraction]) -> Fraction:
    negative, positive = signed_bounds(initial, changes)
    return max(abs(positive), abs(negative))


@_exact
def _execution_legs(document: dict) -> list[dict]:
    """Decompose reversals only after aggregate sizing, turnover and capacity checks.

    Both legs move in the same direction. Any partial-fill ordering stays
    on the segment between the original and final quantities. The OMS
    still reserves each leg against the original position cap.
    """
    legs = []
    for row in document["rows"]:
        quantity = _decimal(row["quantity"])
        cap = _decimal(row["max_position_quantity"])
        if quantity <= cap:
            legs.append(row)
            continue
        symbol = row["instrument_id"]
        start = Decimal(document["prior_positions"].get(symbol, "0"))
        end = Decimal(row["target_quantity"])
        if (start != Decimal(row["prior_quantity"]) or start*end >= 0
                or max(abs(start), abs(end)) > cap or abs(start-end) != quantity
                or row["side"] != ("buy" if end > 0 else "sell")):
            raise ValueError("order exceeds the admitted reversal bound")
        legs.extend([{**row, "quantity": str(abs(start)), "target_quantity": "0", "weight": 0.,
                      "reversal_leg": "TO_FLAT"},
                     {**row, "quantity": str(abs(end)), "prior_quantity": "0",
                      "reversal_leg": "FROM_FLAT"}])
    return legs


class ResearchAllocationWorkspace:
    def __init__(self, base_dir: Path):
        self.workspace = TerminalWorkspace(base_dir)
        self.base_dir = self.workspace.base_dir

    def _path(self, name: str) -> Path:
        return self.workspace._path(f"allocations/{name}")

    @staticmethod
    def _contract(data, at, *, state=State.AVAILABLE, identity=None, evidence="SIMULATED_NOT_BROKER_OBSERVED"):
        return Contract.admit(state, data if state in (State.AVAILABLE, State.STALE) else None,
                              source="persisted-research-offline-allocation",
                              classification="MODEL_ESTIMATE", as_of=at,
                              scope="workspace.research-allocation", source_identity=identity,
                              evidence_state=evidence,
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE
                              else public_error("INVALID_REQUEST") if state == State.ERROR else None)

    def load(self, allocation_id: str) -> dict[str, Any]:
        document = loads(self._path(f"{sha256(allocation_id)}.json").read_bytes())
        body = {k: v for k, v in document.items() if k != "allocation_id"}
        if document.get("allocation_id") != allocation_id or _hash(body) != allocation_id:
            raise ValueError("allocation integrity mismatch")
        # A valid hash cannot make an invalidated research lineage reusable.
        # This read precedes every cached view and OMS preparation mutation.
        kind = document.get("source_kind", "run_id")
        source_id = sha256(document.get("research_source_identity") or document.get("run_id"))
        if kind == "run_id":
            from gig.service.persisted_research import PersistedResearchWorkspace
            source = PersistedResearchWorkspace(self.base_dir).load(source_id)
        elif kind == "signal_id":
            from gig.service.signal_workspace import SignalWorkspace
            source = SignalWorkspace(self.base_dir).load(source_id)
        elif kind == "screen_id":
            from gig.service.research_screen import ResearchScreenWorkspace
            source = ResearchScreenWorkspace(self.base_dir).load(source_id)
        elif kind == "pair_run_id":
            from gig.service.pairs_workspace import PairsResearchWorkspace
            source = PairsResearchWorkspace(self.base_dir).load(source_id)
        else:
            raise ValueError("unsupported saved allocation research source")
        if source["dataset_id"] != document["dataset_id"]:
            raise ValueError("saved allocation differs from its research dataset")
        return document

    def _positions(self) -> tuple[dict[str, Decimal], bool]:
        path = self.workspace._path("execution-engine/oms.sqlite")
        if not path.is_file():
            return {}, False
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as connection:
            positions = {symbol: Decimal(quantity) for symbol, quantity in
                         connection.execute("SELECT symbol,quantity FROM positions")}
            open_orders = any(state not in TERMINAL for (state,) in connection.execute("SELECT state FROM orders"))
        return positions, open_orders

    @_exact
    def build(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"trade_capacity", "fill_risk", "run_id", "signal_id", "screen_id", "size_id", "rebalance_id", "factor_rebalance_id", "pair_run_id", "max_turnover", "max_transaction_cost", "now", "initial_cash", "n_long", "n_short", "gross_leverage",
                          "max_name_weight", "lot_size", "max_age_seconds", "annualization",
                          "metadata", "limits", "commission_bps", "slippage_bps", "price_tick"},
                {"now", "initial_cash", "n_long", "n_short", "gross_leverage",
                 "max_name_weight", "lot_size", "max_age_seconds", "annualization", "metadata", "limits"})
        request = loads(dumps(payload))
        if "trade_capacity" in request:
            capacity_limits(request["trade_capacity"])
        sources = set(request) & {"run_id", "signal_id", "screen_id", "pair_run_id"}
        if len(sources) != 1:
            raise ValueError("allocation requires exactly one saved model, signal, screen or pair source")
        source_key = next(iter(sources))
        source_id = sha256(request[source_key])
        at, maximum = _age(request["now"], request["max_age_seconds"])
        if maximum is None:
            raise ValueError("allocation requires an explicit freshness bound")
        cash = _decimal(request["initial_cash"])
        lot = _decimal(request["lot_size"])
        price_tick = _decimal(request["price_tick"]) if "price_tick" in request else None
        long_count = integer(request["n_long"], 1, 16, "n_long")
        short_count = integer(request["n_short"], 1, 16, "n_short")
        annualization = integer(request["annualization"], 1, 525600, "annualization")
        gross, name = _number(request["gross_leverage"], positive=True), _number(request["max_name_weight"], positive=True)
        if gross > 4 or name > 1:
            raise ValueError("allocation leverage or concentration exceeds research bounds")
        costs = {k: _number(request.get(k, 0)) for k in ("commission_bps", "slippage_bps")}
        if any(not 0 <= value <= 1000 for value in costs.values()):
            raise ValueError("modeled transaction costs exceed bounds")
        turnover_cap = _number(request["max_turnover"]) if "max_turnover" in request else None
        if turnover_cap is not None and not 0 <= turnover_cap <= 8:
            raise ValueError("turnover cap must be between zero and eight NAV units")
        transaction_cost_cap = _decimal(request["max_transaction_cost"], positive=False) if "max_transaction_cost" in request else None
        metadata, limits = request["metadata"], request["limits"]
        if not isinstance(metadata, dict) or len(metadata) > 32 or not isinstance(limits, dict):
            raise ValueError("bounded explicit instrument metadata and limits required")
        _fields(limits, {"max_gross", "max_abs_net", "max_name_weight", "max_sector_gross", "max_factor_exposure", "min_cash"},
                {"max_gross", "max_abs_net", "max_name_weight", "max_sector_gross", "max_factor_exposure", "min_cash"})
        scalar_limits = {key: _number(limits[key]) for key in ("max_gross", "max_abs_net", "max_name_weight", "max_sector_gross")}
        factors = limits["max_factor_exposure"]
        if not isinstance(factors, dict) or len(factors) > 16 or any(not isinstance(k, str) or not k for k in factors):
            raise ValueError("explicit bounded factor limits required")
        factor_limits = {key: _number(value) for key, value in factors.items()}
        minimum_cash = _decimal(limits["min_cash"], positive=False)
        if any(v < 0 or v > 4 for v in [*scalar_limits.values(), *factor_limits.values()]):
            raise ValueError("invalid exposure limits")
        from gig.service.dataset_workspace import PersistedDatasetWorkspace
        from gig.service.portfolio_workspace import PortfolioWorkspace
        from gig.service.risk_coordination import reconcile_with_risk_controls

        try:
            if source_key == "run_id":
                from gig.service.persisted_research import PersistedResearchWorkspace
                run = PersistedResearchWorkspace(self.base_dir).load(source_id)
            elif source_key == "signal_id":
                from gig.service.signal_workspace import SignalWorkspace
                run = SignalWorkspace(self.base_dir).load(source_id)
            elif source_key == "screen_id":
                from gig.service.research_screen import ResearchScreenWorkspace
                from gig.service.signal_workspace import SignalWorkspace
                run = ResearchScreenWorkspace(self.base_dir).load(source_id)
                if not _screen_allowed(self.base_dir, run, at, request.get("size_id")):
                    return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
                run = {**run, "model_ids": SignalWorkspace(self.base_dir).load(run["signal_id"])["model_ids"]}
            else:
                from gig.service.pairs_workspace import PairsResearchWorkspace
                run = PairsResearchWorkspace(self.base_dir).load(source_id)
            dataset = PersistedDatasetWorkspace(self.base_dir).load(run["dataset_id"])
        except FileNotFoundError:
            return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
        if not run["usable_for_portfolio"] or aware_timestamp(run["as_of"]) > at:
            return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
        proposal_keys = [key for key in ("rebalance_id", "factor_rebalance_id") if key in request]
        if proposal_keys and "size_id" not in request:
            raise ValueError("rebalance limits require their saved size")
        fill_limits = fill_policy(request["fill_risk"]) if "fill_risk" in request else None
        size_caps = None
        skip_trades = set()
        if "size_id" in request:
            from gig.service.research_strategy import ResearchStrategyWorkspace
            strategies = ResearchStrategyWorkspace(self.base_dir)
            try:
                sized = strategies.load_size(request["size_id"])
            except FileNotFoundError:
                return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
            if source_key != "screen_id" or sized["screen_id"] != source_id or sized["dataset_id"] != run["dataset_id"]:
                raise ValueError("size caps require the same saved screen and dataset")
            if aware_timestamp(sized["as_of"]) != at or Decimal(sized["request"]["lot_size"]) != lot:
                raise ValueError("size caps require the same decision time and lot")
            if (not allocation_eligible(sized)
                    or strategies._invalidation_hits(screen_id=source_id, size_id=sized["size_id"])):
                return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
            size_caps = {r["instrument_id"]: Decimal(r["quantity"]) * (1 if r["side"] == "buy" else -1)
                         for r in sized["rows"]}
            for key in proposal_keys:
                loader = strategies.load_rebalance if key == "rebalance_id" else strategies.load_factor_rebalance
                try:
                    proposal = loader(request[key])
                except FileNotFoundError:
                    return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
                if proposal["size_id"] != sized["size_id"] or aware_timestamp(proposal["as_of"]) != at:
                    raise ValueError("rebalance limits require the same saved size and decision time")
                if key == "factor_rebalance_id":
                    saved = proposal["request"]
                    if saved["annualization"] != annualization:
                        raise ValueError("allocation and factor clocks must agree")
                    fill_limits = inherit_fill_policy(saved, fill_limits)
                limits_by_name = {r["instrument_id"]: r for r in proposal["rows"]}
                for symbol, cap in size_caps.items():
                    row = limits_by_name.get(symbol)
                    if not row or row["side"] != ("buy" if cap > 0 else "sell"):
                        size_caps[symbol] = Decimal(0)
                        continue
                    units = int(Fraction(Decimal(row["target_notional"])) / Fraction(Decimal(row["reference_price"])) / Fraction(lot))
                    size_caps[symbol] = min(abs(cap), units * lot).copy_sign(cap)
                skip_trades.update(r["instrument_id"] for r in proposal["rows"] if r["action"] == "SKIP")
        current, open_orders = self._positions()
        if open_orders:
            return self._contract(None, at.isoformat(), state=State.UNKNOWN)
        pair_weights: dict[str, float] | None = None
        if source_key == "pair_run_id":
            proposals = [p for p in run["proposals"] if p["state"] == "AVAILABLE"]
            if not proposals:
                return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
            latest = max(aware_timestamp(p["timestamp"]) for p in proposals)
            pair_weights = {}
            for proposal in proposals:
                if aware_timestamp(proposal["timestamp"]) == latest:
                    for symbol, weight in proposal["weights"].items():
                        pair_weights[symbol] = pair_weights.get(symbol, 0.) + _number(weight)
            scores = {s: w for s, w in pair_weights.items() if w != 0.}
        elif source_key == "screen_id":
            rows = run["rows"]
            if not rows:
                return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
            latest = max(aware_timestamp(row["timestamp"]) for row in rows)
            # Stance-weighted shares among actionable names only; HOLDs are omitted.
            scores = {row["instrument_id"]: _number(row["research_weight"]) for row in rows
                      if aware_timestamp(row["timestamp"]) == latest and _number(row["research_weight"]) != 0}
        else:
            rows = run["rows"]
            if not rows:
                return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
            latest = max(aware_timestamp(row["timestamp"]) for row in rows)
            scores = {row["instrument_id"]: _number(row["prediction"]) for row in rows
                      if aware_timestamp(row["timestamp"]) == latest}
        if not _fresh_at(at, latest, maximum):
            return self._contract(None, latest.isoformat(), state=State.UNAVAILABLE)
        if len(scores) < long_count + short_count or max(scores.values()) == min(scores.values()):
            return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
        symbols = sorted(set(scores) | set(current))
        for symbol in symbols:
            item = metadata.get(symbol)
            if not isinstance(item, dict) or set(item) != {"sector", "factors"} or not isinstance(item["sector"], str) or not item["sector"]:
                raise ValueError("every instrument requires explicit sector/factor metadata")
            if not isinstance(item["factors"], dict) or not set(factors) <= item["factors"].keys():
                raise ValueError("required factor exposure is unknown")
            for value in item["factors"].values():
                _number(value)
        source_policy = dataset["provenance"]["stored_corporate_action_policy"]
        snapshot = PointInTimeStore(self.workspace._path("bars.sqlite"), read_only=True).snapshot(at, source=dataset["source"])
        marks: dict[str, dict[str, str]] = {}
        for row in snapshot["rows"]:
            symbol = row["instrument_id"]
            if (symbol in symbols and row["classification"] == dataset["classification"]
                    and row["currency"] == request.get("currency", dataset.get("currency", "USD"))
                    and row["corporate_action_policy"] == source_policy
                    and (symbol not in marks or aware_timestamp(row["timestamp"]) > aware_timestamp(marks[symbol]["as_of"]))):
                marks[symbol] = {"price": str(row["close"]), "as_of": row["timestamp"], "source_sha256": row["snapshot_hash"]}
        if set(marks) != set(symbols) or any(not _fresh_at(at, v["as_of"], maximum) for v in marks.values()):
            return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
        if price_tick is not None:
            for mark in marks.values():
                mark["source_price"] = mark["price"]
                quote = Decimal(round(Fraction(Decimal(mark["price"])) / Fraction(price_tick))) * price_tick
                mark["price"] = str(_decimal(quote))
        nav, actual_cash = cash, cash
        prior_fills = _hash([])
        if self.workspace._path("execution-engine/oms.sqlite").is_file():
            response = reconcile_with_risk_controls(self.base_dir, {"operation": "reconcile", "initial_cash": str(cash),
                "now": at.isoformat(), "marks": {k: {a: v[a] for a in ("price", "as_of")} for k, v in marks.items()},
                "max_age_seconds": maximum, "metadata": metadata, "limits": limits,
                "source_identity": source_id, "input_classification": dataset["classification"]}).to_dict()
            if response["state"] != "AVAILABLE":
                return self._contract(None, at.isoformat(), state=State.ERROR if response["state"] == "ERROR" else State.UNKNOWN)
            account = PortfolioWorkspace(self.base_dir).load(response["provenance"]["source_identity"])
            if account["oms_positions"] != {s: str(q) for s, q in current.items()}:
                raise ValueError("account positions changed during allocation")
            nav, actual_cash = Decimal(account["nav"]), Decimal(account["cash"])
            prior_fills = account["executions_sha256"]
        if nav <= 0:
            return self._contract(None, at.isoformat(), state=State.ERROR)
        if size_caps is not None:
            for symbol in size_caps.keys() & marks.keys():
                pinned_mark = sized["marks"].get(symbol)
                if (not pinned_mark or aware_timestamp(pinned_mark["as_of"]) != aware_timestamp(marks[symbol]["as_of"])
                        or (pinned_mark.get("source_sha256") is not None and pinned_mark["source_sha256"] != marks[symbol]["source_sha256"])
                        or Decimal(pinned_mark["price"]) != Decimal(marks[symbol].get("source_price", marks[symbol]["price"]))):
                    raise ValueError("allocation mark differs from the pinned size evidence")
        if pair_weights is None:
            weights = dollar_neutral_quantiles(pd.Series(scores).sort_index(), n_long=long_count, n_short=short_count,
                                               max_name_weight=name, gross_leverage=gross)
        else:
            # Preserve the pair hedge ratio and signs, reducing all legs by one
            # common factor. Never turn hedge weights into independent ranks.
            weights = pd.Series(pair_weights).sort_index()
            if (weights > 0).sum() != long_count or (weights < 0).sum() != short_count:
                raise ValueError("pair proposal leg counts differ from explicit allocation request")
            total_gross, maximum_name = float(weights.abs().sum()), float(weights.abs().max())
            if total_gross <= 0 or maximum_name <= 0:
                return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
            weights *= min(1., gross/total_gross, name/maximum_name)
        targets = {symbol: int(Fraction(Decimal(str(weights.get(symbol, 0)))) * Fraction(nav)
                               / Fraction(Decimal(marks[symbol]["price"])) / Fraction(lot)) * lot for symbol in symbols}
        if size_caps is not None:
            for symbol, target in targets.items():
                cap = size_caps.get(symbol, Decimal(0))
                targets[symbol] = (min(abs(cap), abs(target)).copy_sign(target)
                                   if cap * target > 0 else Decimal(0))
            for symbol in skip_trades.intersection(targets):
                held = current.get(symbol, Decimal(0))
                cap = size_caps.get(symbol, Decimal(0))
                if held and (held * cap <= 0 or abs(held) > abs(cap)):
                    raise ValueError("cost hold conflicts with the saved exposure ceiling")
                targets[symbol] = held
        prior_weights: dict[str, Fraction] = {s: Fraction(current.get(s, Decimal(0)) * Decimal(marks[s]["price"])) / Fraction(nav) for s in symbols}
        target_weights: dict[str, Fraction] = {s: Fraction(targets[s] * Decimal(marks[s]["price"])) / Fraction(nav) for s in symbols}
        deltas = {s: target_weights[s] - prior_weights[s] for s in symbols}
        worst = {s: max(abs(prior_weights[s]), abs(target_weights[s])) for s in symbols}
        violations = []
        def check(label, value, cap):
            if value > Fraction(Decimal(str(cap))):
                violations.append(label)
        check("gross", sum(worst.values()), scalar_limits["max_gross"])
        check("concentration", max(worst.values()), scalar_limits["max_name_weight"])
        prior_net = sum(prior_weights.values(), Fraction(0))
        check("asynchronous_net", _worst_signed(prior_net, deltas.values()), scalar_limits["max_abs_net"])
        for sector in {metadata[s]["sector"] for s in symbols}:
            check("sector:" + sector, sum(worst[s] for s in symbols if metadata[s]["sector"] == sector), scalar_limits["max_sector_gross"])
        for factor, cap in factor_limits.items():
            initial = sum((prior_weights[s] * Fraction(Decimal(str(metadata[s]["factors"][factor]))) for s in symbols), Fraction(0))
            changes = [deltas[s] * Fraction(Decimal(str(metadata[s]["factors"][factor]))) for s in symbols]
            check("asynchronous_factor:" + factor, _worst_signed(initial, changes), cap)
        traded_value = {s: (targets[s] - current.get(s, Decimal(0))) * Decimal(marks[s]["price"]) for s in symbols}
        modeled_cost = sum(abs(v) for v in traded_value.values()) * Decimal(str(sum(costs.values()))) / 10000
        turnover = sum((abs(v) for v in deltas.values()), Fraction(0))
        if turnover_cap is not None:
            check("turnover", turnover, turnover_cap)
        if transaction_cost_cap is not None and modeled_cost > transaction_cost_cap:
            violations.append("transaction_cost")
        buying_cash = sum(max(v, Decimal(0)) for v in traded_value.values())
        if actual_cash - buying_cash - modeled_cost < minimum_cash:
            violations.append("worst_case_cash")
        if violations:
            return self._contract(None, at.isoformat(), state=State.ERROR)
        planned = []
        for s in symbols:
            delta = targets[s] - current.get(s, Decimal(0))
            if delta:
                planned.append({"instrument_id": s, "quantity": str(abs(delta)), "side": "buy" if delta > 0 else "sell",
                                "prior_quantity": str(current.get(s, Decimal(0))), "target_quantity": str(targets[s]),
                                "weight": float(target_weights[s]), "reference_price": marks[s]["price"], "price_asof": marks[s]["as_of"],
                                "max_position_quantity": str(max(abs(targets[s]), abs(current.get(s, Decimal(0))), lot))})
        if not planned and size_caps is None:
            return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
        panel = pd.DataFrame(dataset["panel_rows"])
        risk: dict[str, Any] = {"state": "UNAVAILABLE", "data": None}
        if "return_1" in panel:
            complete = panel.pivot(index="timestamp", columns="instrument_id", values="return_1").reindex(columns=symbols).dropna()
            if len(complete) >= 20:
                risk = {"state": "AVAILABLE", "data": portfolio_risk(complete.to_numpy(),
                    [float(target_weights[s]) for s in symbols], annualization=annualization)}
        if "trade_capacity" in request:
            capacity = assess_changes(dataset, at, marks, planned, request["trade_capacity"])
            if capacity is None:
                return self._contract(None, at.isoformat(), state=State.UNAVAILABLE, evidence="TRADE_CAPACITY_UNKNOWN")
            if not capacity["within_limit"]:
                return self._contract(None, at.isoformat(), state=State.ERROR, evidence="TRADE_CAPACITY_BREACH")
            risk["trade_capacity"] = capacity
        if fill_limits is not None:
            bounds = partial_fill_risk(panel, prior_weights, target_weights, annualization, fill_limits)
            if bounds is None:
                return self._contract(None, at.isoformat(), state=State.UNAVAILABLE, evidence="FILL_RISK_UNKNOWN")
            if not bounds["within_limit"]:
                return self._contract(None, at.isoformat(), state=State.ERROR, evidence="FILL_VOL_BREACH")
            risk["partial_fills"] = bounds
        body = {"schema_version": "1", "as_of": at.isoformat(), "run_id": source_id if source_key == "run_id" else None,
                "source_kind": source_key, "research_source_identity": source_id, "dataset_id": run["dataset_id"],
                "request": request, "model_ids": run["model_ids"], "score_as_of": latest.isoformat(),
                "source_classification": dataset["classification"],
                "rows": planned, "marks": marks, "risk": risk, "prior_executions_sha256": prior_fills,
                "prior_positions": {s: str(q) for s, q in current.items()},
                "metrics": {"nav": str(nav), "cash": str(actual_cash), "modeled_transaction_cost": str(modeled_cost),
                            "turnover_nav": float(turnover),
                            "gross": float(sum(abs(v) for v in target_weights.values())), "net": float(sum(target_weights.values())),
                            "score_age_seconds": (at - latest).total_seconds(),
                            "worst_case_fill_gross": float(sum(worst.values())), "broker_connected": False},
                "execution_quote_policy": "CALLER_TICK_ROUND_HALF_EVEN_SIMULATED" if price_tick is not None else "EXACT_SOURCE_VALUE",
                "trading_approved": False, "classification": "SIMULATED_PLAN", "economically_validated": False}
        identity = _hash(body)
        document = {**body, "allocation_id": identity}
        contract = self._contract({**document, "title": "Constrained offline research allocation"}, at.isoformat(), identity=identity)
        write_immutable(self._path(identity + ".json"), dumps(document).encode())
        with sqlite3.connect(self._path("index.sqlite")) as connection:
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute("CREATE TABLE IF NOT EXISTS allocations (identity TEXT PRIMARY KEY, as_of TEXT NOT NULL)")
            connection.execute("INSERT OR IGNORE INTO allocations VALUES(?,?)", (identity, at.isoformat()))
        return contract

    def _eligible(self, document, at):
        decision, maximum = _age(at, document["request"]["max_age_seconds"])
        if (maximum is None or decision < aware_timestamp(document["as_of"])
                or not _fresh_at(decision, document["score_as_of"], maximum)
                or any(not _fresh_at(decision, mark["as_of"], maximum) for mark in document["marks"].values())):
            return False
        if document.get("source_kind") == "screen_id":
            from gig.service.research_screen import ResearchScreenWorkspace
            screen = ResearchScreenWorkspace(self.base_dir).load(document["research_source_identity"])
            size_id = document["request"].get("size_id")
            if size_id:
                from gig.service.research_strategy import ResearchStrategyWorkspace
                if not allocation_eligible(ResearchStrategyWorkspace(self.base_dir).load_size(size_id)):
                    return False
            return _screen_allowed(self.base_dir, screen, decision, size_id)
        return True

    @staticmethod
    @_exact
    def _check_account(oms, document, clients=()):
        from gig.portfolio.ledger import reconcile_account
        from gig.service.portfolio_workspace import execution_evidence

        fills = execution_evidence(oms.connection)
        planned = dict(zip(clients, _execution_legs(document), strict=True)) if clients else {}
        history = [row for row in fills if row["client_id"] not in planned]
        pinned = document.get("prior_executions_sha256")
        if pinned is not None and _hash(history) != pinned:
            raise ValueError("execution history changed since allocation")
        # Check older plans without a fingerprint against reconstructed cash
        # and NAV as well. A fee-bearing round trip can leave quantities equal.
        marks = {k: row["price"] for k, row in document["marks"].items()}
        account = reconcile_account(history, str(document["request"]["initial_cash"]), marks)
        if any(Decimal(account[k]) != Decimal(document["metrics"][k]) for k in ("nav", "cash")):
            raise ValueError("allocation cash or NAV changed")
        expected = {k: Decimal(v) for k, v in document["prior_positions"].items()}
        if {row["instrument_id"]: Decimal(row["quantity"]) for row in account["rows"]} != expected:
            raise ValueError("allocation prior positions disagree with executions")
        # A split dispatch may follow fills in this same allocation. Only
        # exact fixed-mark, zero-fee fills stay inside the saved fill box.
        filled = dict.fromkeys(planned, Decimal(0))
        for row in fills:
            key = row["client_id"]
            if key not in planned:
                continue
            leg = planned[key]
            if Decimal(row["price"]) != Decimal(leg["reference_price"]) or Decimal(row["fee"]) != 0:
                raise ValueError("partial allocation fill changed fixed-mark cash")
            amount = Decimal(row["quantity"])
            filled[key] += amount
            symbol = row["symbol"]
            expected[symbol] = expected.get(symbol, Decimal(0)) + (amount if row["side"] == "buy" else -amount)
        for key, quantity in filled.items():
            if quantity != Decimal(oms.order(key)["filled"]) or quantity > Decimal(planned[key]["quantity"]):
                raise ValueError("allocation fill reconciliation required")
        actual = {s: Decimal(q) for s, q in oms.connection.execute("SELECT symbol,quantity FROM positions")}
        if actual != expected:
            raise ValueError("account state changed since allocation")

    def dispatch_clients(self, oms: OfflineOMS, identity: str, at) -> list[str]:
        """Resolve an immutable allocation against its committed OMS receipt."""
        document = self.load(identity)
        if not self._eligible(document, at):
            raise ValueError("prepared allocation is no longer eligible")
        return self._verified_clients(oms, document, at)

    def _verified_clients(self, oms: OrderReader, document: dict, at) -> list[str]:
        identity = document["allocation_id"]
        if not oms.connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='allocation_preparations'"
        ).fetchone():
            raise ValueError("allocation preparation receipt required")
        receipt = oms.connection.execute(
            "SELECT wire FROM allocation_preparations WHERE identity=?", (identity,)
        ).fetchone()
        if not receipt:
            raise ValueError("allocation preparation receipt required")
        saved = Contract(bytes(receipt[0])).to_dict()
        data = saved.get("data") or {}
        legs = _execution_legs(document)
        expected = [f"allocation:{identity}:{i}" for i in range(len(legs))]
        if (saved["state"] != "AVAILABLE" or data.get("allocation_id") != identity
                or data.get("prepared_client_ids") != expected or data.get("rows") != legs
                or data.get("broker_connected") is not False or data.get("trading_approved") is not False
                or aware_timestamp(saved["provenance"]["as_of"]) > aware_timestamp(at)):
            raise ValueError("allocation preparation receipt mismatch")
        for client, row in zip(expected, legs, strict=True):
            order = oms.order(client)
            if (order["symbol"] != row["instrument_id"] or order["side"] != row["side"]
                    or order["limit_price"] is not None or Decimal(order["quantity"]) != Decimal(row["quantity"])
                    or Decimal(order["risk"]["reference_price"]) != Decimal(row["reference_price"])
                    or aware_timestamp(order["risk"]["price_asof"]) != aware_timestamp(row["price_asof"])
                    or Decimal(order["risk"]["max_position_quantity"]) != Decimal(row["max_position_quantity"])):
                raise ValueError("prepared order differs from the saved allocation")
        self._check_account(oms, document, expected)
        return expected

    def inspect_commitments(self, cycle: dict) -> dict:
        """Read the last cycle's local exposure. Never grant dispatch or change OMS state."""
        identity = cycle["allocation_id"]
        source = {"cycle_id": cycle["cycle_id"], "allocation_id": identity,
                  "classification": "SIMULATED_FIXED_MARK", "trading_approved": False,
                  "broker_connected": False}
        path = self.workspace._path("execution-engine/oms.sqlite")
        if not path.is_file():
            return {**source, "state": "UNAVAILABLE", "reason": "OFFLINE_LEDGER_MISSING"}
        try:
            plan = self.load(identity)
            if (plan.get("research_source_identity") != cycle["screen_id"]
                    or plan["dataset_id"] != cycle["dataset_id"]):
                raise ValueError("cycle differs from allocation")
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                db.row_factory = sqlite3.Row
                db.execute("BEGIN")
                reader = OrderReader(db)
                clients = self._verified_clients(reader, plan, cycle["as_of"])
                if clients != cycle["prepared_client_ids"]:
                    raise ValueError("cycle differs from preparation")
                control = db.execute("SELECT value FROM controls WHERE name='kill_switch'").fetchone()
                if control is None or control[0] not in ("true", "false"):
                    raise ValueError("missing kill switch state")
                orders = []
                for key in clients:
                    submit = db.execute("SELECT state,attempts FROM transport_outbox WHERE client_id=? AND kind='SUBMIT'",
                                        (key,)).fetchone()
                    if submit is None or type(submit[1]) is not int or submit[1] < 0:
                        raise ValueError("missing submission evidence")
                    orders.append({**reader.order(key), "submit_state": submit[0], "attempts": submit[1]})
                gaps = execution_gaps(orders, cash_before=plan["metrics"]["cash"], kill_switch=control[0] == "true")
                exposure = remaining_exposure(plan, orders, gaps["cash_after_usd"])
                return {**source, **gaps, "remaining_exposure": exposure}
        except (sqlite3.Error, OSError, DecimalException, ValueError, TypeError, KeyError, IndexError):
            return {**source, "state": "UNKNOWN", "reason": "ACCOUNT_OR_PREPARATION_UNVERIFIED"}

    @_exact
    def prepare(self, payload: dict[str, Any]) -> Contract:
        _fields(payload, {"allocation_id", "now"}, {"allocation_id", "now"})
        document = self.load(payload["allocation_id"])
        at = _stamp(payload["now"])
        if aware_timestamp(at) < aware_timestamp(document["as_of"]):
            raise ValueError("execution cannot precede allocation knowledge")
        path = self.workspace._path("execution-engine/oms.sqlite")
        with OfflineOMS(path) as oms:
            outbox = ExecutionOutbox(oms)
            oms.connection.execute("CREATE TABLE IF NOT EXISTS allocation_preparations (identity TEXT PRIMARY KEY, wire BLOB NOT NULL)")
            with oms._transaction():
                prior = oms.connection.execute("SELECT wire FROM allocation_preparations WHERE identity=?", (document["allocation_id"],)).fetchone()
                if prior:
                    return Contract(bytes(prior[0]))
                # A replay returns the original receipt above. New intents
                # must still satisfy the saved freshness policy at dispatch.
                if not self._eligible(document, at):
                    return self._contract(None, at.isoformat(), state=State.UNAVAILABLE)
                DurableTWAPScheduler(oms, outbox, create=False).ensure_not_before(at)
                if oms.kill_switch:
                    raise ValueError("offline kill switch is engaged")
                positions, opened = self._positions()
                if opened or {s: str(q) for s, q in positions.items()} != document["prior_positions"]:
                    raise ValueError("account state changed; construct a new allocation")
                self._check_account(oms, document)
                count = oms.connection.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
                legs = _execution_legs(document)
                if count + len(legs) > 100:
                    raise ValueError("offline retained-order bound exceeded")
                clients = []
                for i, row in enumerate(legs):
                    client = "allocation:" + document["allocation_id"] + ":" + str(i)
                    px, qty = Decimal(row["reference_price"]), Decimal(row["quantity"])
                    outbox.admit_order(client, row["instrument_id"], row["side"], row["quantity"],
                        reference_price=row["reference_price"], price_asof=_stamp(row["price_asof"]),
                        max_notional=str(px * qty), max_position_quantity=row["max_position_quantity"], now=at)
                    clients.append(client)
                contract = self._contract({"title": "Prepared durable offline allocation", "allocation_id": document["allocation_id"],
                    "prepared_client_ids": clients, "rows": legs, "broker_connected": False,
                    "trading_approved": False, "classification": "SIMULATED_INTENT"}, at.isoformat(), identity=document["allocation_id"])
                oms.connection.execute("INSERT INTO allocation_preparations VALUES(?,?)", (document["allocation_id"], contract.wire))
                return contract

    def section(self, section: str, as_of: Any, maximum: float | None) -> Contract | None:
        if section not in {"portfolio", "risk"}:
            return None
        at, maximum = _age(as_of, maximum)
        path = self._path("index.sqlite")
        if not path.is_file():
            return None
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as connection:
            choices = [(aware_timestamp(t), i) for i, t in connection.execute("SELECT identity,as_of FROM allocations") if aware_timestamp(t) <= at]
        if not choices:
            return None
        observed, identity = max(choices)
        document = self.load(identity)
        if aware_timestamp(document["as_of"]) != observed:
            raise ValueError("allocation index differs from preserved evidence")
        state = State.UNKNOWN if maximum is None else State.STALE if (at-observed).total_seconds() > maximum else State.AVAILABLE
        return self._contract({**document, "title": "Offline planned portfolio" if section == "portfolio" else "Offline planned risk"}, observed.isoformat(), state=state, identity=identity)
