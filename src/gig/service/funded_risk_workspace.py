"""Scoped multi-asset model risk on actual isolated offline-account positions.

An admitted research model supplies per-unit Greeks; its hypothetical positions
are never imported. Risk evidence and kill controls share the existing OMS
transaction. Neither a risk report nor its replay approves trading.
"""
from __future__ import annotations

import hashlib
import math
import sqlite3
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from gig.artifacts import write_immutable
from gig.execution.oms import TERMINAL, OfflineOMS, _decimal
from gig.options import black_scholes
from gig.risk.analytics import historical_loss_risk
from gig.risk.delta_offset import assess_offset, stress_offset
from gig.risk.nav_windows import compare_nav_windows
from gig.risk.scenario_attribution import attribute_scenario, exact_scenarios, order_reserves
from gig.service.contracts import Contract, State
from gig.service.execution_workspace import _stamp
from gig.service.funded_publications import latest_publications, record_publication
from gig.service.funded_workspace import FundedWorkspace
from gig.service.options_workspace import OptionsWorkspace
from gig.service.serialization import dumps, loads, public_error
from gig.service.workspace import TerminalWorkspace, _age, _fields, _number, _text
from gig.timestamps import aware_timestamp

VERSION = "funded-scoped-risk-v1"
LIMITS = {"max_gross_notional", "max_name_notional", "max_abs_delta_notional", "max_abs_gamma_dollar",
          "max_abs_vega_per_point", "max_abs_theta_per_day", "max_scenario_loss", "min_available_cash"}
OPTIONAL_LIMITS = {"max_sector_gross_notional", "max_abs_factor_exposure", "max_drawdown"}
METADATA_FIELDS = {"metadata", "metadata_source_identity", "metadata_available_at"}


def _hash(value):
    return hashlib.sha256(dumps(value).encode()).hexdigest()


def _seconds(later, earlier):
    return (aware_timestamp(later).value-aware_timestamp(earlier).value)/1e9


class RiskUnavailable(ValueError):
    pass


class RiskMetadataUnavailable(RiskUnavailable):
    """A requested budget lacks knowable metadata; it is not a zero exposure."""


def _exposure_bounds(account, orders):
    """Exact endpoints for every subset of independent remaining buys and sells."""
    positions = {name: Fraction(value) for name, value in account["effective_positions"].items()}
    lower, upper = positions.copy(), positions.copy()
    for order in orders:
        symbol = order["symbol"]
        amount = Fraction(order["quantity"]) - Fraction(order["filled"])
        if amount < 0 or order["side"] not in {"buy", "sell"}:
            raise RiskUnavailable("invalid funded working exposure")
        lower[symbol] = lower.get(symbol, Fraction()) - (amount if order["side"] == "sell" else 0)
        upper[symbol] = upper.get(symbol, Fraction()) + (amount if order["side"] == "buy" else 0)
    return {s: max(abs(lower[s]), abs(upper[s])) for s in lower}


def _notional_bounds(snapshot, request, units, bounds, required):
    """Use decimal marks directly. Option deltas remain model approximations."""
    gross_by_name: dict[str, Fraction] = {}
    deltas = {}
    for symbol in required:
        instrument = snapshot["instruments"][symbol]
        value = bounds[symbol] * Fraction(request["marks"][symbol]["price"]) * instrument["multiplier"]
        name = units[symbol]["underlying_id"]
        gross_by_name[name] = gross_by_name.get(name, Fraction()) + value
        deltas[symbol] = (value if instrument["kind"] == "EQUITY"
                          else bounds[symbol] * abs(Fraction(str(units[symbol]["delta_notional"]))))
    limits = {"max_gross_notional": sum(gross_by_name.values(), Fraction()),
              "max_name_notional": max(gross_by_name.values(), default=Fraction()),
              "max_abs_delta_notional": sum(deltas.values(), Fraction())}
    return limits, deltas, gross_by_name


class FundedRiskWorkspace:
    def __init__(self, base_dir: Path, *, fault_hook=None):
        self.base_dir = Path(base_dir).absolute()
        self.workspace = TerminalWorkspace(base_dir)
        self.book = FundedWorkspace(base_dir)
        self.hook = fault_hook or (lambda _: None)

    def _path(self, name):
        return self.workspace._path("funded-account/risk/" + name)

    @staticmethod
    def _schema(oms):
        oms.connection.execute("CREATE TABLE IF NOT EXISTS funded_risk_policy(name TEXT PRIMARY KEY,wire TEXT NOT NULL)")
        oms.connection.execute("CREATE TABLE IF NOT EXISTS funded_risk_reports(report_id TEXT PRIMARY KEY,as_of TEXT NOT NULL)")

    @staticmethod
    def _request(payload):
        required = {"now", "marks", "options_run_ids", "max_age_seconds", "limits", "scenarios"}
        _fields(payload, required | {"liquidity", "max_participation_rate"} | METADATA_FIELDS, required)
        request = loads(dumps(payload))
        request["now"] = _stamp(request["now"]).isoformat()
        _, maximum = _age(request["now"], request["max_age_seconds"])
        if maximum is None or maximum > 86400:
            raise ValueError("explicit risk freshness of at most one day required")
        request["max_age_seconds"] = maximum
        _fields(request["limits"], LIMITS | OPTIONAL_LIMITS, LIMITS)
        for key in LIMITS:
            value = _number(request["limits"][key])
            if not 0 <= value <= 1e15:
                raise ValueError("finite bounded nonnegative USD risk caps required")
            request["limits"][key] = value
        if "max_sector_gross_notional" in request["limits"]:
            cap = _number(request["limits"]["max_sector_gross_notional"])
            if not 0 <= cap <= 1e15:
                raise ValueError("finite bounded sector USD cap required")
            request["limits"]["max_sector_gross_notional"] = cap
        if "max_drawdown" in request["limits"]:
            cap = _number(request["limits"]["max_drawdown"])
            if not 0 <= cap <= 1:
                raise ValueError("drawdown cap must lie between zero and one")
            request["limits"]["max_drawdown"] = cap
        if "max_abs_factor_exposure" in request["limits"]:
            factors = request["limits"]["max_abs_factor_exposure"]
            if not isinstance(factors, dict) or not 1 <= len(factors) <= 16:
                raise ValueError("one to 16 explicit factor USD caps required")
            for factor, cap in factors.items():
                _text(factor, bound=128)
                cap = _number(cap)
                if not 0 <= cap <= 1e15:
                    raise ValueError("finite bounded factor USD cap required")
                factors[factor] = cap
        if "metadata" in request and request["metadata"] is not None:
            metadata = request["metadata"]
            if not isinstance(metadata, dict) or len(metadata) > 64:
                raise ValueError("bounded underlying metadata required")
            for underlying, item in metadata.items():
                _text(underlying, bound=128)
                _fields(item, {"sector", "factors"}, {"sector", "factors"})
                if item["sector"] is not None:
                    _text(item["sector"], bound=128)
                if not isinstance(item["factors"], dict) or len(item["factors"]) > 16:
                    raise ValueError("bounded explicit factor metadata required")
                for factor, value in item["factors"].items():
                    _text(factor, bound=128)
                    if value is not None and not -100 <= _number(value) <= 100:
                        raise ValueError("factor loading outside declared bound")
        if "metadata_source_identity" in request and request["metadata_source_identity"] is not None:
            _text(request["metadata_source_identity"], bound=128)
        if "metadata_available_at" in request and request["metadata_available_at"] is not None:
            request["metadata_available_at"] = aware_timestamp(request["metadata_available_at"]).isoformat()
        ids = request["options_run_ids"]
        if not isinstance(ids, list) or len(ids) > 8:
            raise ValueError("at most eight saved option-model runs required")
        if any(not isinstance(i, str) or len(i) != 64 or any(c not in "0123456789abcdef" for c in i) for i in ids) or len(set(ids)) != len(ids):
            raise ValueError("distinct canonical model identities required")
        request["options_run_ids"] = sorted(ids)
        marks = request["marks"]
        if not isinstance(marks, dict) or len(marks) > 64:
            raise ValueError("bounded explicit risk marks required")
        for symbol, mark in marks.items():
            _text(symbol, bound=128)
            _fields(mark, {"price", "as_of"}, {"price", "as_of"})
            mark["price"] = str(_decimal(mark["price"], positive=False))
            mark["as_of"] = aware_timestamp(mark["as_of"]).isoformat()
            if aware_timestamp(mark["as_of"]) > aware_timestamp(request["now"]):
                raise ValueError("future mark is unavailable")
        scenarios = request["scenarios"]
        if not isinstance(scenarios, list) or not 1 <= len(scenarios) <= 25:
            raise ValueError("one to 25 explicit bounded scenarios required")
        names = set()
        for scenario in scenarios:
            _fields(scenario, {"name", "spot_shocks", "vol_shocks", "elapsed_days"}, {"name", "spot_shocks", "vol_shocks", "elapsed_days"})
            _text(scenario["name"], bound=128)
            if scenario["name"] in names:
                raise ValueError("duplicate scenario identity")
            names.add(scenario["name"])
            elapsed = _number(scenario["elapsed_days"])
            if not 0 <= elapsed <= 366:
                raise ValueError("scenario time shock outside supported domain")
            for key in ("spot_shocks", "vol_shocks"):
                if not isinstance(scenario[key], dict) or len(scenario[key]) > 64:
                    raise ValueError("bounded explicit per-underlying shocks required")
                for symbol, value in scenario[key].items():
                    _text(symbol, bound=128)
                    value = _number(value)
                    if not (-1 < value <= 10 if key == "spot_shocks" else -5 <= value <= 5):
                        raise ValueError("scenario shock outside supported domain")
        liquidity = request.setdefault("liquidity", {})
        if not isinstance(liquidity, dict) or len(liquidity) > 64:
            raise ValueError("bounded liquidity evidence required")
        for symbol, item in liquidity.items():
            _text(symbol, bound=128)
            _fields(item, {"executed_volume", "as_of", "source_identity", "kind"}, {"executed_volume", "as_of", "source_identity", "kind"})
            if item["kind"] != "EXECUTED_PRINTS" or not 0 <= _number(item["executed_volume"]) <= 1e12:
                raise ValueError("executed-print volume cannot be inferred from displayed depth")
            item["as_of"] = aware_timestamp(item["as_of"]).isoformat()
            _text(item["source_identity"], bound=128)
        if "max_participation_rate" in request and not 0 < _number(request["max_participation_rate"]) <= 1:
            raise ValueError("participation fraction must lie in (0,1]")
        return request

    def _units(self, snapshot, request, *, current_catalog):
        now, maximum = aware_timestamp(request["now"]), request["max_age_seconds"]
        models = {}
        options = OptionsWorkspace(self.base_dir)
        for identity in request["options_run_ids"]:
            artifact = options.load(identity)
            if aware_timestamp(artifact["as_of"]) > now or _seconds(now, artifact["observation_at"]) > maximum:
                raise RiskUnavailable("option-model knowledge or freshness unavailable")
            if current_catalog:
                selected = options._select({**artifact["request"], "as_of": now.isoformat()})
                if selected is None or selected["snapshot_id"] != artifact["source_snapshot_id"]:
                    raise RiskUnavailable("option observation revised; new research required")
            for quote in artifact["rows"]:
                if quote["contract_id"] in models:
                    raise ValueError("ambiguous duplicate option-model identity")
                models[quote["contract_id"]] = (artifact, quote)
        units = {}
        for symbol, terms in snapshot["instruments"].items():
            mark = request["marks"].get(symbol)
            if mark is None:
                continue
            age = _seconds(now, mark["as_of"])
            if age < 0 or age > maximum:
                continue
            multiplier, price = terms["multiplier"], float(mark["price"])
            if terms["kind"] == "EQUITY":
                if price <= 0:
                    raise RiskUnavailable("equity price unavailable")
                underlying, spot = symbol, price
                values = {"delta": 1., "gamma": 0., "vega": 0., "theta": 0., "price": price}
                option = None
            else:
                if symbol not in models:
                    continue
                artifact, quote = models[symbol]
                if (quote["state"] != "AVAILABLE" or quote["right"] != terms["right"]
                        or Decimal(str(quote["strike"])) != Decimal(terms["strike"])
                        or quote["multiplier"] != multiplier or quote["style"] != terms["style"]
                        or aware_timestamp(quote["expiry"]) != aware_timestamp(terms["expiry"])
                        or artifact["underlying_id"] != terms["underlying_id"]):
                    raise RiskUnavailable("actual contract and saved model terms disagree")
                underlying, spot = terms["underlying_id"], artifact["spot"]
                spot_mark = request["marks"].get(underlying)
                if (spot_mark is None or Decimal(spot_mark["price"]) != Decimal(str(spot))
                        or aware_timestamp(spot_mark["as_of"]) != aware_timestamp(artifact["observation_at"])):
                    raise RiskUnavailable("underlying spot/clock must match admitted option evidence")
                ttm = (aware_timestamp(terms["expiry"])-now).total_seconds()/(365*86400)
                if ttm <= 0:
                    raise RiskUnavailable("expired Greeks unsupported before settlement")
                option = {"spot": spot, "strike": float(terms["strike"]), "rate": artifact["request"]["rate"],
                          "div": artifact["request"]["dividend_yield"], "vol": quote["implied_volatility"],
                          "ttm": ttm, "call": terms["right"] == "CALL"}
                values = black_scholes(**option)
            changes = {}
            for scenario in request["scenarios"]:
                if underlying not in scenario["spot_shocks"]:
                    raise RiskUnavailable("every modeled underlying needs an explicit spot shock")
                shock = scenario["spot_shocks"][underlying]
                if option is None:
                    change = price*shock
                else:
                    if underlying not in scenario["vol_shocks"]:
                        raise RiskUnavailable("option stress requires an explicit volatility shock")
                    changed = {**option, "spot": spot*(1+shock), "vol": option["vol"]+scenario["vol_shocks"][underlying],
                               "ttm": option["ttm"]-scenario["elapsed_days"]/365}
                    if changed["ttm"] <= 0 or changed["vol"] <= 0:
                        raise RiskUnavailable("scenario reaches unsupported expiry or volatility")
                    change = black_scholes(**changed)["price"]-values["price"]
                changes[scenario["name"]] = change*multiplier
            units[symbol] = {"underlying_id": underlying, "mark_value": price*multiplier,
                "delta_notional": values["delta"]*spot*multiplier, "gamma_dollar": values["gamma"]*spot*spot*multiplier,
                "vega_per_point": values["vega"]*multiplier, "theta_per_day": values["theta"]*multiplier,
                "model_mark_basis_difference": (values["price"]-price)*multiplier,
                "scenario_pnl": changes, "multiplier": multiplier}
        return units

    @staticmethod
    def _factor_budgets(request, units, quantities, worst_quantity, *, deltas=None):
        """Conservative delta-equivalent USD budgets, never guessed loadings."""
        limits = request["limits"]
        sector_requested = "max_sector_gross_notional" in limits
        factor_caps = limits.get("max_abs_factor_exposure", {})
        if not sector_requested and not factor_caps:
            return None, []
        metadata = request.get("metadata")
        known = request.get("metadata_available_at")
        source = request.get("metadata_source_identity")
        if metadata is None or known is None or source is None:
            raise RiskMetadataUnavailable("requested risk metadata has no complete provenance")
        age = _seconds(request["now"], known)
        if not 0 <= age <= request["max_age_seconds"]:
            raise RiskMetadataUnavailable("requested risk metadata is stale or future")
        zero = Fraction() if deltas is not None else 0.
        sectors, factor_bounds, signed_factors = {}, dict.fromkeys(factor_caps, zero), dict.fromkeys(factor_caps, 0.)
        underlying_bounds = {}
        for symbol in sorted(worst_quantity):
            unit = units[symbol]
            underlying = unit["underlying_id"]
            item = metadata.get(underlying)
            if item is None:
                raise RiskMetadataUnavailable("a required underlying has no risk metadata")
            delta_bound = (deltas[symbol] if deltas is not None
                           else worst_quantity[symbol]*abs(unit["delta_notional"]))
            underlying_bounds[underlying] = underlying_bounds.get(underlying, zero)+delta_bound
            if sector_requested:
                if item.get("sector") is None:
                    raise RiskMetadataUnavailable("a required sector is unknown")
                sectors[item["sector"]] = sectors.get(item["sector"], zero)+delta_bound
            for factor in factor_caps:
                loading = item["factors"].get(factor)
                if loading is None:
                    raise RiskMetadataUnavailable("a requested factor loading is unknown")
                factor_bounds[factor] += delta_bound*abs(Fraction(str(loading)) if deltas is not None else loading)
                signed_factors[factor] += quantities.get(symbol, 0.)*unit["delta_notional"]*loading

        def exceeds(value, cap):
            return value > (Fraction(str(cap)) if deltas is not None else cap)

        violations = []
        if sector_requested:
            violations += ["sector:"+sector for sector, value in sorted(sectors.items())
                           if exceeds(value, limits["max_sector_gross_notional"])]
        violations += ["factor:"+factor for factor, value in sorted(factor_bounds.items()) if exceeds(value, factor_caps[factor])]
        evidence = {}
        if deltas is not None:
            evidence = {"sector_budget_fractions": {k: str(v) for k, v in sectors.items()},
                        "factor_budget_fractions": {k: str(v) for k, v in factor_bounds.items()}}
            underlying_bounds, sectors, factor_bounds = (
                {k: float(v) for k, v in values.items()} for values in (underlying_bounds, sectors, factor_bounds))
        return {"state": "AVAILABLE", "metadata_source_identity": source, "metadata_available_at": known,
                "metadata_evidence_state": "CALLER_DECLARED_NOT_INDEPENDENTLY_VALIDATED",
                **evidence, "underlying_delta_gross_usd": underlying_bounds, "sector_delta_gross_usd": sectors,
                "factor_abs_budget_usd": factor_bounds, "current_signed_factor_exposure_usd": signed_factors,
                "method": "SUM_ABSOLUTE_PER_LEG_DELTA_USD_TIMES_ABSOLUTE_LOADING_NO_NETTING_CREDIT",
                "point_and_budget_units": "USD_DELTA_EQUIVALENT", "calibrated_factor_model": False}, violations

    def _drawdown_budget(self, oms, snapshot, request):
        """Freeze complete admitted NAV observations; do not infer unseen peaks."""
        samples = snapshot.get("risk_drawdown_samples")
        if samples is None:
            entries = oms.connection.execute("SELECT snapshot_id,as_of FROM funded_snapshots ORDER BY rowid LIMIT 1001").fetchall()
            if len(entries) > 1000:
                raise ValueError("drawdown history read bound exceeded")
            samples = []
            for identity, stamp in entries:
                if aware_timestamp(stamp) > aware_timestamp(request["now"]):
                    continue
                source = self.book.load(identity)
                account = source["account"]
                if (account["mark_state"] != "AVAILABLE" or account["funding_state"] != "AVAILABLE"
                        or account.get("reconciliation_state") != "AVAILABLE" or account["nav"] is None
                        or account["pending_expiries"] or Decimal(account["nav"]) < 0):
                    continue
                if Decimal(account["initial_cash"]) != Decimal(snapshot["account"]["initial_cash"]):
                    raise RiskUnavailable("drawdown capital bases differ")
                samples.append({"snapshot_id": identity, "as_of": stamp, "nav": account["nav"],
                                "initial_cash": account["initial_cash"]})
            snapshot["risk_drawdown_samples"] = samples
            snapshot["drawdown_comparison"] = "EXACT_NAV_FRACTION_V1"
        if not samples or snapshot["account"]["nav"] is None:
            raise RiskUnavailable("no complete admitted drawdown history")
        current = Decimal(snapshot["account"]["nav"])
        if current < 0:
            raise RiskUnavailable("negative NAV outside funded drawdown scope")
        peak = max([Decimal(snapshot["account"]["initial_cash"]), current, *[Decimal(row["nav"]) for row in samples]])
        loss = (Fraction(peak)-Fraction(current))/Fraction(peak)
        loss_fraction = float(loss)
        cap = request["limits"]["max_drawdown"]
        if snapshot.get("drawdown_comparison") == "EXACT_NAV_FRACTION_V1":
            breached = loss > Fraction(str(cap))
        elif "drawdown_comparison" not in snapshot and oms is None:
            # Historical reports pinned the binary64 comparison before this upgrade.
            breached = loss_fraction > cap
        else:
            raise RiskUnavailable("unknown drawdown comparison policy")
        return {"state": "AVAILABLE", "current_drawdown": -loss_fraction, "loss_fraction": loss_fraction,
                "peak_nav": str(peak), "current_nav": str(current), "observations": len(samples),
                "source_snapshot_ids": [s["snapshot_id"] for s in samples],
                "scope": "INITIAL_CAPITAL_CURRENT_NAV_AND_COMPLETE_ADMITTED_NAV_OBSERVATIONS_ONLY",
                "unobserved_peak_state": "UNKNOWN", "units": "FRACTION_OF_OBSERVED_CAPITAL_PEAK"}, breached

    def _historical(self, oms, snapshot, request):
        now = aware_timestamp(request["now"])
        day = 86400*1_000_000_000
        samples = snapshot.get("risk_nav_samples")
        if samples is None:
            latest = latest_publications(oms.connection, "account")
            clocks = sorted(t for t in latest if t <= now.value and t % day == now.value % day)
            samples, rejected = [], []
            for instant in clocks[-21:]:
                source = self.book.load(latest[instant])
                account = source["account"]
                if (account["mark_state"] != "AVAILABLE" or account["funding_state"] != "AVAILABLE"
                        or account.get("reconciliation_state") != "AVAILABLE" or account["pending_expiries"]
                        or account["nav"] is None or Decimal(account["nav"]) <= 0
                        or any(Decimal(r["quantity"]) and aware_timestamp(r["mark_asof"]).value != instant for r in account["rows"])):
                    rejected.append({"snapshot_id": source["snapshot_id"], "as_of": source["as_of"]})
                    continue
                samples.append({"snapshot_id": source["snapshot_id"], "as_of": source["as_of"], "nav": account["nav"],
                                "initial_cash": account["initial_cash"]})
            snapshot["risk_nav_samples"] = samples
            snapshot["risk_nav_rejections"] = rejected
        if snapshot.get("risk_nav_rejections"):
            return {"state": "UNAVAILABLE", "var": None, "es": None, "reason": "INCOMPLETE_LATEST_DAILY_NAV",
                    "rejected_snapshots": snapshot["risk_nav_rejections"]}
        if len(samples) < 21 or aware_timestamp(samples[-1]["as_of"]) != now:
            return {"state": "UNAVAILABLE", "var": None, "es": None, "reason": "NEED_21_CURRENT_COMPARABLE_DAILY_FUNDED_NAV_MARKS"}
        if (len({s["initial_cash"] for s in samples}) != 1
                or any(aware_timestamp(b["as_of"]).value-aware_timestamp(a["as_of"]).value != day for a, b in zip(samples, samples[1:], strict=False))):
            return {"state": "UNAVAILABLE", "var": None, "es": None, "reason": "IRREGULAR_HISTORY_OR_DIFFERENT_CAPITAL_BASE"}
        if "risk_nav_rejections" in snapshot:
            current = snapshot["account"]
            if (current.get("reconciliation_state") != "AVAILABLE" or current["nav"] is None
                    or Decimal(samples[-1]["nav"]) != Decimal(current["nav"])
                    or Decimal(samples[-1]["initial_cash"]) != Decimal(current["initial_cash"])
                    or any(Decimal(row["quantity"]) and aware_timestamp(row["mark_asof"]) != now for row in current["rows"])):
                return {"state": "UNAVAILABLE", "var": None, "es": None, "reason": "CURRENT_NAV_DIFFERS_FROM_DAILY_EVIDENCE"}
            navs = [Fraction(s["nav"]) for s in samples]
            returns = [float((end-start)/start) for start, end in zip(navs, navs[1:], strict=False)]
        else:
            # Preserve the arithmetic used to identify older immutable reports.
            returns = [float(Fraction(Decimal(b["nav"])-Decimal(a["nav"]))/Fraction(Decimal(a["nav"])))
                       for a, b in zip(samples, samples[1:], strict=False)]
        risk = historical_loss_risk(returns, .99)
        if "risk_nav_rejections" in snapshot:
            worst = min(returns)
            risk["worst_return_periods"] = [{"from_snapshot_id": samples[i]["snapshot_id"],
                "to_snapshot_id": samples[i+1]["snapshot_id"], "from_as_of": samples[i]["as_of"],
                "to_as_of": samples[i+1]["as_of"], "arithmetic_return": change}
                for i, change in enumerate(returns) if change == worst]
            risk["tail_interpretation"] = "20_DAILY_RETURNS_AT_99_PERCENT_BOTH_ESTIMATES_USE_THE_WORST_OBSERVED_RETURN"
        return {"state": "AVAILABLE", **risk, "es": risk["expected_shortfall"],
                "period": "EXACT_24_HOUR_SIMULATED_ACCOUNT_MARKS", "source_snapshot_ids": [s["snapshot_id"] for s in samples],
                "scope": "FUNDED_SIMULATION_NAV_RETURNS_NO_UNREPORTED_EXTERNAL_CASH_FLOWS",
                "economic_validation": False}

    def _evaluate(self, oms, request, candidate=None, *, snapshot_override=None):
        at = _stamp(request["now"])
        clock = self.book.effective_clock(oms) if oms is not None else None
        if clock is not None and aware_timestamp(clock) > aware_timestamp(at):
            raise RiskUnavailable("risk clock precedes current account")
        if oms is not None:
            for table, field in (("events", "timestamp"), ("transport_events", "received_at")):
                if oms.connection.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():
                    values = oms.connection.execute(f"SELECT {field} FROM {table} LIMIT 100001").fetchall()
                    if len(values) > 100000 or any(aware_timestamp(v[0]) > aware_timestamp(at) for v in values):
                        raise RiskUnavailable("risk cannot precede execution knowledge")
        snapshot = snapshot_override if snapshot_override is not None else self.book._snapshot(oms, at, request["marks"], request["max_age_seconds"])
        account = snapshot["account"]
        # New admissions check all currently known revisions. Historical replay
        # recomputes from the verified model and snapshot IDs saved at admission.
        units = self._units(snapshot, request, current_catalog=snapshot_override is None)
        quantities = {key: float(value) for key, value in account["effective_positions"].items() if Decimal(value)}
        orders = [o for o in snapshot["orders"] if o["state"] not in TERMINAL]
        existing_clients = {o["client_id"] for o in snapshot["orders"]}
        if candidate is not None and candidate["client_id"] not in existing_clients:
            orders.append({"symbol": candidate["instrument_id"], "side": candidate["side"],
                           "quantity": candidate["quantity"], "filled": "0", "funded_limit_price": candidate["limit_price"],
                           "fee_budget": candidate["fee_budget"], "client_id": candidate["client_id"]})
        changes: dict[str, list[float]] = {}
        for order in orders:
            remaining = float(Decimal(order["quantity"])-Decimal(order["filled"]))
            changes.setdefault(order["symbol"], []).append(remaining*(1 if order["side"] == "buy" else -1))
        required = sorted(set(quantities) | set(changes))
        if set(required) - units.keys() or account["pending_expiries"] or account["mark_state"] != "AVAILABLE":
            raise RiskUnavailable("position or order risk exposure unavailable")
        if account["funding_state"] == "UNKNOWN" or account.get("reconciliation_state") == "UNKNOWN":
            raise RiskUnavailable("funded lifecycle or reconciliation input is unresolved")
        if oms is not None:
            stored = self.book._config(oms, "marks", {"marks": {}})["marks"]
            for symbol in quantities:
                if symbol not in stored or stored[symbol] != request["marks"][symbol]:
                    raise RiskUnavailable("configured risk marks differ from current funded marks")
        worst_quantity = {s: max(abs(quantities.get(s, 0.)+sum(max(0., v) for v in changes.get(s, []))),
                                 abs(quantities.get(s, 0.)+sum(min(0., v) for v in changes.get(s, [])))) for s in required}
        measures = {"max_gross_notional": sum(worst_quantity[s]*abs(units[s]["mark_value"]) for s in required),
                    "max_name_notional": max((worst_quantity[s]*abs(units[s]["mark_value"]) for s in required), default=0.)}
        by_underlying = {}
        for symbol in required:
            underlying = units[symbol]["underlying_id"]
            by_underlying[underlying] = by_underlying.get(underlying, 0.)+worst_quantity[symbol]*abs(units[symbol]["mark_value"])
        measures["max_name_notional"] = max(by_underlying.values(), default=0.)
        for metric, field in (("max_abs_delta_notional", "delta_notional"), ("max_abs_gamma_dollar", "gamma_dollar"),
                              ("max_abs_vega_per_point", "vega_per_point"), ("max_abs_theta_per_day", "theta_per_day")):
            # Conservative per-leg absolute budgets prevent asynchronous fills or
            # cross-underlying cancellation from hiding exposure.
            measures[metric] = sum(worst_quantity[s]*abs(units[s][field]) for s in required)
        if oms is not None:
            snapshot["scenario_comparison"] = "FRACTIONAL_CASH_FLOWS_V1"
        if snapshot.get("scenario_comparison") not in (None, "FRACTIONAL_CASH_FLOWS_V1"):
            raise RiskUnavailable("unknown scenario comparison")
        scenario_loss = None
        if snapshot.get("scenario_comparison") is not None or candidate is not None:
            scenarios = [summary for summary, _ in exact_scenarios(snapshot, orders, units, request, required)]
            scenario_loss = max([Fraction()] + [-Fraction(r["working_fraction"]) for r in scenarios])
            measures["max_scenario_loss"] = float(scenario_loss)
        else:
            # Pre-upgrade reports retain their original arithmetic and hashes.
            scenarios = []
            entry_cost = 0.
            for _, _, concession, fees in order_reserves(snapshot, orders, units):
                entry_cost += concession
                entry_cost += fees
            for scenario in request["scenarios"]:
                name = scenario["name"]
                current = sum(quantities.get(s, 0.)*units[s]["scenario_pnl"][name] for s in required)
                worst = current+sum(min(0., change*units[s]["scenario_pnl"][name]) for s in required for change in changes.get(s, []))-entry_cost
                scenarios.append({"name": name, "current_model_pnl": current, "worst_async_model_pnl": worst})
            measures["max_scenario_loss"] = max((max(0., -r["worst_async_model_pnl"]) for r in scenarios), default=0.)
        # Old immutable reports replay their original calculations. Every new
        # decision, including an offset against a saved report, uses exact marks.
        if oms is not None:
            snapshot["notional_comparison"] = "DECIMAL_MARK_BOUNDS_V1"
        if snapshot.get("notional_comparison") not in (None, "DECIMAL_MARK_BOUNDS_V1"):
            raise RiskUnavailable("unknown notional comparison")
        bounds = _exposure_bounds(account, orders)
        notional, deltas = {}, None
        if snapshot.get("notional_comparison") is not None or candidate is not None:
            notional, deltas, gross = _notional_bounds(snapshot, request, units, bounds, required)
            by_underlying = {k: float(v) for k, v in gross.items()}
            measures.update({k: float(v) for k, v in notional.items()})
        exact_limits = dict(notional)
        if scenario_loss is not None:
            exact_limits["max_scenario_loss"] = scenario_loss
        violations = [key for key, value in measures.items()
                      if (exact_limits[key] > Fraction(str(request["limits"][key])) if key in exact_limits
                          else value > request["limits"][key])]
        available = Decimal(account["available_cash"])
        if candidate is not None and candidate["client_id"] not in existing_clients:
            amount = Decimal(candidate["quantity"])*Decimal(candidate["limit_price"])*snapshot["instruments"][candidate["instrument_id"]]["multiplier"] if candidate["side"] == "buy" else Decimal(0)
            available -= amount+Decimal(candidate["fee_budget"])
        if available < Decimal(str(request["limits"]["min_available_cash"])) or account["funding_state"] != "AVAILABLE":
            violations.append("min_available_cash_or_funding")
        liquidity_rows = []
        cap = request.get("max_participation_rate")
        # Preserve old stored calculations on read. All admissions, including
        # candidate offsets against historical snapshots, use exact comparisons.
        if cap is not None and oms is not None:
            snapshot["liquidity_comparison"] = "EXACT_PARTICIPATION_V1"
        method = snapshot.get("liquidity_comparison")
        if method not in (None, "EXACT_PARTICIPATION_V1"):
            raise RiskUnavailable("unknown participation comparison")
        exact = cap is not None and (method is not None or candidate is not None)
        for symbol in sorted(required):
            item = request["liquidity"].get(symbol)
            known = item is not None and 0 <= _seconds(request["now"], item["as_of"]) <= request["max_age_seconds"]
            measured = known and item["executed_volume"] > 0
            evidence = {}
            if exact:
                fraction = bounds[symbol] / Fraction(str(item["executed_volume"])) if measured else None
                breached = fraction is None or fraction > Fraction(str(cap))
                try:
                    ratio = float(fraction) if fraction is not None else None
                except OverflowError:
                    ratio = None
                evidence = {"participation_exact": str(fraction) if fraction is not None else None,
                            "limit_exceeded_or_unknown": breached}
            else:
                ratio = worst_quantity[symbol]/item["executed_volume"] if measured else None
                if ratio is not None and not math.isfinite(ratio):
                    ratio = None
                breached = cap is not None and (ratio is None or ratio > cap)
            liquidity_rows.append({"instrument_id": symbol, "participation": ratio,
                                   "state": "AVAILABLE" if ratio is not None else "UNKNOWN", **evidence})
            if breached:
                violations.append("liquidity:"+symbol)
        rows = [{"instrument_id": s, "actual_quantity": quantities.get(s, 0.), "worst_working_quantity": worst_quantity[s], **units[s]} for s in sorted(required)]
        historical = self._historical(oms, snapshot, request)
        extension = {}
        if notional:
            extension["notional_fractions_usd"] = {key: str(value) for key, value in notional.items()}
            extension["notional_basis"] = "Exact mark fractions. Option delta uses the declared model estimate."
        factor_risk, extra_violations = self._factor_budgets(request, units, quantities, worst_quantity, deltas=deltas)
        if factor_risk is not None:
            extension["sector_factor_risk"] = factor_risk
            violations += extra_violations
        if "max_drawdown" in request["limits"]:
            extension["drawdown_risk"], breached = self._drawdown_budget(oms, snapshot, request)
            if breached:
                violations.append("max_drawdown")
        return {"schema_version": VERSION, "as_of": request["now"], "request": request, "account_source_identity": snapshot["source_identity"],
            "account_cash": account["cash"], "account_nav": account["nav"], "available_cash": account["available_cash"],
            "account_snapshot": snapshot, "underlying_gross_notional": by_underlying,
            "rows": rows, "units": units, "scenarios": scenarios, "metrics": measures, "violations": violations,
            "state": "ERROR" if violations else "AVAILABLE", "liquidity": liquidity_rows,
            "historical_var_es": historical,
            "risk_scope": "CONSERVATIVE_LONG_ONLY_MODEL_BUDGETS_AND_ASYNCHRONOUS_ORDERS",
            "liquidity_evidence_state": "CALLER_DECLARED_EXECUTED_PRINTS_NOT_EXECUTABLE_LIQUIDITY",
            "model_assumptions": "BSM_FIXED_ADMITTED_IV_CONTINUOUS_RATES_AND_DIVIDENDS; OPTION_MARK_BASIS_DIFFERENCES_DISCLOSED",
            "trading_approved": False, "fully_funded_certified": False, "economically_validated": False, **extension}

    @staticmethod
    def _missing():
        return Contract.admit(State.UNAVAILABLE, None, source="funded-scoped-risk", classification="UNAVAILABLE",
                              scope="workspace.funded-risk", error=public_error("DATA_UNAVAILABLE"))

    @staticmethod
    def _contract(document, state=None):
        state = State(state or document["state"])
        return Contract.admit(state, {"title": "Actual offline-account scoped model risk", **document} if state in {State.AVAILABLE, State.STALE} else None,
            source="funded-scoped-risk", classification="MODEL_ESTIMATE", as_of=document["as_of"],
            scope="workspace.funded-risk", source_identity=document["account_source_identity"], model_identity=document["report_id"],
            model_version=VERSION, evidence_state="ACTUAL_SIMULATED_POSITIONS_WITH_RESEARCH_MODELS", readiness="RESEARCH_ONLY",
            error=public_error("INVALID_REQUEST") if state == State.ERROR else None)

    def _publish(self, oms, body):
        identity = _hash(body)
        document = {**body, "report_id": identity}
        result = self._contract(document)
        write_immutable(self._path(identity+".json"), dumps(body).encode())
        if oms.connection.execute("SELECT COUNT(*) FROM funded_risk_reports").fetchone()[0] >= 1000 and not oms.connection.execute("SELECT 1 FROM funded_risk_reports WHERE report_id=?", (identity,)).fetchone():
            raise ValueError("risk registry retention bound exceeded")
        oms.connection.execute("INSERT OR IGNORE INTO funded_risk_reports VALUES(?,?)", (identity, body["as_of"]))
        record_publication(oms.connection, "risk", body["as_of"], identity)
        self.hook("risk_indexed")
        if body["state"] == "ERROR" and not oms.kill_switch:
            oms.set_kill_switch(True, now=_stamp(body["as_of"]))
        self.hook("risk_controls_applied")
        return result

    def run(self, payload):
        request = self._request(payload)
        path = self.book._path("oms.sqlite")
        if not path.is_file():
            return self._missing()
        with OfflineOMS(path) as oms, oms._transaction():
            self._schema(oms)
            try:
                body = self._evaluate(oms, request)
            except RiskMetadataUnavailable:
                return Contract.admit(State.UNKNOWN, None, source="funded-scoped-risk", classification="UNKNOWN",
                                      scope="workspace.funded-risk", evidence_state="REQUESTED_RISK_METADATA_UNKNOWN")
            except (RiskUnavailable, FileNotFoundError):
                return self._missing()
            result = self._publish(oms, body)
            oms.connection.execute("INSERT INTO funded_risk_policy VALUES('active',?) ON CONFLICT(name) DO UPDATE SET wire=excluded.wire", (dumps(request),))
            return result

    def load(self, report_id):
        if not isinstance(report_id, str) or len(report_id) != 64 or any(c not in "0123456789abcdef" for c in report_id):
            raise ValueError("canonical risk identity required")
        wire = self._path(report_id+".json").read_bytes()
        body = loads(wire)
        if hashlib.sha256(wire).hexdigest() != report_id or body.get("schema_version") != VERSION:
            raise ValueError("risk evidence integrity failure")
        path = self.book._path("oms.sqlite")
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as db:
            entry = db.execute("SELECT as_of FROM funded_risk_reports WHERE report_id=?", (report_id,)).fetchone()
        if entry is None or entry[0] != body["as_of"]:
            raise ValueError("risk index differs from immutable evidence")
        for identity in body["request"]["options_run_ids"]:
            OptionsWorkspace(self.base_dir).load(identity)
        for sample in body.get("account_snapshot", {}).get("risk_nav_samples", []):
            source = self.book.load(sample["snapshot_id"])
            if (source["as_of"], source["account"]["nav"], source["account"]["initial_cash"]) != (sample["as_of"], sample["nav"], sample["initial_cash"]):
                raise ValueError("risk historical NAV evidence differs")
        for rejected in body.get("account_snapshot", {}).get("risk_nav_rejections", []):
            if self.book.load(rejected["snapshot_id"])["as_of"] != rejected["as_of"]:
                raise ValueError("rejected daily NAV evidence differs")
        for sample in body.get("account_snapshot", {}).get("risk_drawdown_samples", []):
            source = self.book.load(sample["snapshot_id"])
            if (source["as_of"], source["account"]["nav"], source["account"]["initial_cash"]) != (sample["as_of"], sample["nav"], sample["initial_cash"]):
                raise ValueError("risk drawdown evidence differs")
        if "account_snapshot" in body and self._evaluate(None, body["request"], snapshot_override=body["account_snapshot"]) != body:
            raise ValueError("saved risk calculation differs from immutable replay")
        return {**body, "report_id": report_id}

    def replay(self, payload):
        _fields(payload, {"report_id"}, {"report_id"})
        try:
            return self._contract(self.load(payload["report_id"]))
        except FileNotFoundError:
            return self._missing()

    def _reverse_stress(self, report, spec, target):
        """Reprice along one registered joint shock, including the unshocked book."""
        _fields(spec, {"scenario", "steps"}, {"scenario", "steps"})
        steps = spec["steps"]
        if type(steps) is not int or not 2 <= steps <= 24:
            raise ValueError("two to twenty-four reverse stress intervals required")
        base = next((row for row in report["request"]["scenarios"] if row["name"] == spec["scenario"]), None)
        if base is None:
            raise ValueError("reverse stress requires an existing saved scenario")
        scenarios = []
        for index in range(steps + 1):
            weight = index / steps
            shocks = {k: v*weight for k, v in base["spot_shocks"].items()}
            if "scenario_comparison" in report["account_snapshot"]:
                # Internal grid only. Keep fractional steps until the final modeled valuation.
                shocks = {k: Fraction(str(v))*index/steps for k, v in base["spot_shocks"].items()}
            scenarios.append({"name": str(index), "elapsed_days": base["elapsed_days"]*weight,
                              "spot_shocks": shocks,
                              "vol_shocks": {k: v*weight for k, v in base["vol_shocks"].items()}})
        request = {**report["request"], "scenarios": scenarios}
        values = self._evaluate(None, request, snapshot_override=report["account_snapshot"])["scenarios"]
        points = [{"fraction": i / steps, "current_loss_usd": max(0., -v["current_model_pnl"]),
                   "working_loss_usd": max(0., -v["worst_async_model_pnl"])} for i, v in enumerate(values)]
        def first_hit(key, field):
            return next((point["fraction"] for point, row in zip(points, values, strict=True)
                         if (-Fraction(row[key]) >= Fraction(str(target)) if key in row else point[field] >= target)), None)

        # Nonlinear option losses need not increase along a joint spot/volatility path.
        # Scan every point so a recovery at the endpoint cannot hide an earlier hit.
        return {"scenario": base["name"], "intervals": steps, "points": points,
                "first_held_fraction": first_hit("held_fraction", "current_loss_usd"),
                "first_working_fraction": first_hit("working_fraction", "working_loss_usd"),
                "method": "FULL_REPRICING_PROPORTIONAL_SPOT_VOL_TIME_GRID",
                "between_grid_points": "UNKNOWN", "breach_probability": None}

    def screen_losses(self, payload):
        """Find authored scenarios reaching a USD loss target in a verified saved report."""
        keys = {"report_id", "loss_target_usd"}
        _fields(payload, keys | {"reverse_stress", "attribute_scenario", "nav_horizon_days"}, keys)
        if "nav_horizon_days" in payload:
            days = payload["nav_horizon_days"]
            if type(days) is not int or not 1 <= days <= 20:
                raise ValueError("NAV horizon must be one to twenty full days")
        target = _number(payload["loss_target_usd"], positive=True)
        if target > 1e15:
            raise ValueError("loss target exceeds the supported USD range")
        provenance = {"scope": "workspace.funded-loss-screen", "source": "funded-scoped-risk"}
        try:
            report = self.load(payload["report_id"])
        except FileNotFoundError:
            report = None
        if report is None or not report.get("scenarios") or "account_snapshot" not in report:
            return Contract.admit(State.UNAVAILABLE, None, classification="UNAVAILABLE",
                                  error=public_error("DATA_UNAVAILABLE"), **provenance)
        assumptions = {s["name"]: s for s in report["request"]["scenarios"]}
        rows = []
        for scenario in report["scenarios"]:
            current = max(0., -scenario["current_model_pnl"])
            working = max(0., -scenario["worst_async_model_pnl"])
            held_hit = current >= target
            working_hit = working >= target
            if "working_fraction" in scenario:
                held_hit = -Fraction(scenario["held_fraction"]) >= Fraction(str(target))
                working_hit = -Fraction(scenario["working_fraction"]) >= Fraction(str(target))
            rows.append({**assumptions[scenario["name"]], "current_loss_usd": current,
                         "worst_working_loss_usd": working, "current_reaches_target": held_hit,
                         "worst_working_reaches_target": working_hit})
        rows.sort(key=lambda row: (-row["worst_working_loss_usd"], row["name"]))
        data = {"title": "Funded scenario loss screen", "report_id": report["report_id"],
                "as_of": report["as_of"], "source_risk_state": report["state"], "loss_target_usd": target,
                "evaluated_scenarios": len(rows), "current_matches": sum(r["current_reaches_target"] for r in rows),
                "working_matches": sum(r["worst_working_reaches_target"] for r in rows), "scenarios": rows,
                "scope": "SAVED_DISCRETE_SCENARIOS_ONLY", "breach_probability": None, "trading_approved": False}
        version = "funded-loss-screen-v1"
        if "reverse_stress" in payload:
            data["reverse_stress"] = self._reverse_stress(report, payload["reverse_stress"], target)
            data["scope"] = "SAVED_SCENARIOS_AND_MODELED_REPRICING_GRID"
            version = "funded-loss-screen-v2"
        if "attribute_scenario" in payload:
            data["attribution"] = attribute_scenario(report, payload["attribute_scenario"])
            version = "funded-loss-screen-v3"
        if "nav_horizon_days" in payload:
            data["nav_history"] = compare_nav_windows(report, payload["nav_horizon_days"], target)
            version = "funded-loss-screen-v4"
        return Contract.admit(State.AVAILABLE, data, classification="MODEL_ESTIMATE", as_of=report["as_of"],
                              source_identity=report["report_id"], model_version=version,
                              model_identity=_hash(data), evidence_state="REPLAYED_SIMULATED_ACCOUNT_SCENARIOS",
                              readiness="RESEARCH_ONLY", **provenance)

    def delta_bands(self, payload):
        """Signed share-equivalent delta ranges at the saved spot and model Greeks."""
        _fields(payload, {"report_id", "offset", "stress_offset"}, {"report_id"})
        stress = payload.get("stress_offset", False)
        if not isinstance(stress, bool) or (stress and "offset" not in payload):
            raise ValueError("stress_offset requires a boolean and an explicit lot comparison")
        provenance = {"source": "funded-scoped-risk", "scope": "workspace.funded-delta-bands"}
        try:
            report = self.load(payload["report_id"])
        except FileNotFoundError:
            report = None
        if report is None or "account_snapshot" not in report:
            return Contract.admit(State.UNAVAILABLE, None, classification="UNAVAILABLE",
                                  error=public_error("DATA_UNAVAILABLE"), **provenance)
        snapshot = report["account_snapshot"]
        units = {}
        held = {}
        for row in report["rows"]:
            symbol, underlying = row["instrument_id"], row["underlying_id"]
            spot = Fraction(report["request"]["marks"][underlying]["price"])
            unit = Fraction(str(row["delta_notional"])) / spot
            units[symbol] = (underlying, unit)
            quantity = Fraction(snapshot["account"]["effective_positions"].get(symbol, "0"))
            held[underlying] = held.get(underlying, Fraction()) + quantity * unit
        lower, upper = held.copy(), held.copy()
        for order in snapshot["orders"]:
            if order["state"] in TERMINAL:
                continue
            underlying, unit = units[order["symbol"]]
            remaining = Fraction(order["quantity"]) - Fraction(order["filled"])
            effect = remaining * unit * (1 if order["side"] == "buy" else -1)
            lower[underlying] += min(0, effect)
            upper[underlying] += max(0, effect)
        rows = []
        for underlying in sorted(held):
            low, high = lower[underlying], upper[underlying]
            rows.append({"underlying_id": underlying, "held_delta_shares": float(held[underlying]),
                         "min_delta_shares": float(low), "max_delta_shares": float(high),
                         "theoretical_offset_shares": float(-(low + high) / 2),
                         "worst_residual_after_offset_shares": float((high - low) / 2)})
        data = {"title": "Funded delta exposure by underlying", "report_id": report["report_id"],
                "as_of": report["as_of"], "source_risk_state": report["state"], "rows": rows,
                "scope": "FIXED_GREEKS_INDEPENDENT_WORKING_ORDER_FILLS", "units": "UNDERLYING_SHARES",
                "funding_assessed_for_offset": False, "trading_approved": False}
        if "offset" in payload:
            data["lot_comparison"] = assess_offset(report, payload["offset"], lower, upper)
        if stress:
            name = payload["offset"]["underlying_id"]

            def evaluate(candidate):
                return self._evaluate(None, report["request"], candidate, snapshot_override=snapshot)

            try:
                data["offset_stress"] = stress_offset(report, data["lot_comparison"], lower[name], upper[name], evaluate)
            except RiskUnavailable:
                data["offset_stress"] = {"state": "UNAVAILABLE", "reason": "INCOMPLETE_EXPOSURE",
                                         "trading_approved": False, "orders_submitted": 0}
        return Contract.admit(State.AVAILABLE, data, classification="MODEL_ESTIMATE", as_of=report["as_of"],
                              source_identity=report["report_id"], model_identity=_hash(data),
                              model_version="funded-delta-stress-v1" if stress else "funded-delta-lots-v1" if "offset" in payload else "funded-delta-bands-v1", evidence_state="REPLAYED_SIMULATED_ACCOUNT",
                              readiness="RESEARCH_ONLY", **provenance)

    def section(self, section, as_of, max_age_seconds):
        if section not in {"risk", "portfolio", "options", "execution"}:
            return None
        cutoff, maximum = _age(as_of, max_age_seconds)
        path = self.book._path("oms.sqlite")
        if not path.is_file():
            return None
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='funded_risk_reports'").fetchone():
                return None
            latest = latest_publications(db, "risk")
        instant = max((t for t in latest if t <= cutoff.value), default=None)
        if instant is None:
            return None
        document = self.load(latest[instant])
        observed = aware_timestamp(document["as_of"])
        state = State(document["state"])
        if state != State.ERROR:
            state = State.UNKNOWN if maximum is None else State.STALE if _seconds(cutoff, observed) > maximum else State.AVAILABLE
        return self._contract(document, state)


def guard_funded_order(base_dir, oms, candidate, now):
    policy = FundedWorkspace.risk_policy(oms)
    if policy is None:
        return
    workspace = FundedRiskWorkspace(base_dir)
    request = {**policy, "now": now.isoformat()}
    body = workspace._evaluate(oms, request, candidate)
    if body["violations"]:
        raise ValueError("configured model-risk budgets reject this proposed order")


def reconcile_funded_risk(base_dir, oms, now):
    policy = FundedWorkspace.risk_policy(oms)
    if policy is None:
        return
    workspace = FundedRiskWorkspace(base_dir)
    request = {**policy, "now": now.isoformat()}
    try:
        body = workspace._evaluate(oms, request)
    except (ValueError, FileNotFoundError):
        body = {"schema_version": VERSION, "as_of": request["now"], "request": request,
                "account_source_identity": "UNAVAILABLE", "state": "ERROR", "rows": [],
                "violations": ["POST_EVENT_MODEL_RISK_UNAVAILABLE"], "trading_approved": False}
    workspace._publish(oms, body)
