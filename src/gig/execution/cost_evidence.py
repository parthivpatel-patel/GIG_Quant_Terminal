"""Executed-cost evidence that keeps estimated, simulated and observed costs apart.

Four evidence classes never share an aggregate:

* ``ESTIMATED``: pre-trade model output (spread + commission + square-root impact).
* ``SIMULATED``: offline simulator fills. Print corroboration never promotes them.
* ``OBSERVED_HISTORICAL``: caller-asserted historical executions. They enter the
  observed aggregate only when exactly one independent print corroborates them.
* ``BROKER_RECONCILED``: requires broker statements from an authorized account
  connection. Brokerage connectivity is disabled, so this class is rejected.

Fill decomposition is exact Decimal arithmetic against a causal arrival quote:
``side * (price - arrival_mid) * qty + fees == spread + slippage + fees``.
Market impact needs a post-trade midpoint observed after the fill; it is a
measured price move, not a causal attribution, and is UNKNOWN when absent.
"""
from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation, getcontext, localcontext
from typing import Any

from gig.timestamps import aware_timestamp

VERSION = "executed-cost-evidence-v2"
ESTIMATED, SIMULATED, OBSERVED, BROKER = (
    "ESTIMATED", "SIMULATED", "OBSERVED_HISTORICAL", "BROKER_RECONCILED")
FILL_CLASSES = frozenset({SIMULATED, OBSERVED, BROKER})
SIMULATOR_SOURCES = frozenset({"offline-simulator", "offline-oms", "synthetic"})
_MAX_ROWS = 5000
_TOP = {"currency", "as_of", "estimates", "fills", "prints", "match_tolerance_seconds",
        "max_participation", "benchmark_source"}
_ESTIMATE = {"estimate_id", "instrument", "side", "quantity", "reference_price", "spread_bps",
             "commission_bps", "impact_eta", "adv_value"}
_FILL = {"fill_id", "instrument", "side", "quantity", "price", "fees", "executed_at",
         "knowledge_at", "evidence_class", "source", "arrival", "post_trade"}
_ARRIVAL = {"bid", "ask", "observed_at", "source"}
_POST = {"mid", "observed_at", "source"}
_PRINT = {"print_id", "instrument", "price", "size", "observed_at", "source"}


def _decimal(value: Any, name: str, *, positive: bool = False) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError(f"{name} must be a finite decimal")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{name} must be finite")
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"{name} must be a finite decimal") from exc
    if not number.is_finite() or number < 0 or (positive and number == 0) or abs(number) > Decimal("1e15"):
        raise ValueError(f"{name} out of bounds")
    return number


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError(f"{name} must be a nonempty string")
    return value


def _source(value: Any, name: str) -> str:
    source = _text(value, name)
    # Do not silently normalize evidence identities or allow a padded known
    # simulator label to bypass the observed-evidence admission boundary.
    if source != source.strip() or any(unicodedata.category(character) in {"Cc", "Cf", "Cs"} for character in source):
        raise ValueError(f"{name} requires an unpadded source identity without control characters")
    return source


def _source_key(source: str) -> str:
    # Keep the submitted spelling for evidence. Case or display variants alone
    # cannot establish that two records originated from independent sources.
    return unicodedata.normalize("NFKC", source).casefold()


def _side(value: Any) -> int:
    if value not in ("BUY", "SELL"):
        raise ValueError("side must be BUY or SELL")
    return 1 if value == "BUY" else -1


def _fields(row: Any, required: set[str], optional: frozenset[str] | set[str] = frozenset(),
            name: str = "row") -> Mapping[str, Any]:
    if not isinstance(row, Mapping) or not required <= set(row) or set(row) - required - optional:
        raise ValueError(f"{name} fields do not match the contract")
    return row


def _rows(value: Any, name: str) -> Sequence[Any]:
    if not isinstance(value, list) or len(value) > _MAX_ROWS:
        raise ValueError(f"{name} must be a bounded list")
    return value


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     default=str).encode()).hexdigest()


def _estimate(row: Mapping[str, Any]) -> dict[str, Any]:
    side = _side(row["side"])
    quantity = _decimal(row["quantity"], "quantity", positive=True)
    price = _decimal(row["reference_price"], "reference_price", positive=True)
    adv = _decimal(row["adv_value"], "adv_value")
    notional = quantity * price
    spread_bps = _decimal(row["spread_bps"], "spread_bps")
    commission_bps = _decimal(row["commission_bps"], "commission_bps")
    eta = _decimal(row["impact_eta"], "impact_eta")
    # Square-root participation is irrational; Decimal.sqrt keeps it deterministic.
    impact_bps = None if adv == 0 else eta * (notional / adv).sqrt() * 10_000
    bp = Decimal("0.0001")
    return {
        "estimate_id": _text(row["estimate_id"], "estimate_id"),
        "instrument": _text(row["instrument"], "instrument"), "side": row["side"],
        "evidence_class": ESTIMATED, "notional": notional,
        "transaction_fees": notional * commission_bps * bp,
        "spread_cost": notional * spread_bps * bp / 2,
        "slippage": None,
        "market_impact": None if impact_bps is None else notional * impact_bps * bp,
        "market_impact_state": "UNKNOWN_NO_ADV" if impact_bps is None else "MODEL_ESTIMATE",
        "model": "half-spread + commission + square-root impact (TransactionCostModel parameters)",
        "direction": side,
    }


def _match_prints(fills: list[dict[str, Any]], prints: list[dict[str, Any]], tolerance_ns: int) -> None:
    # Count overlapping candidate intervals instead of materializing a dense
    # fill-by-print graph. At the admitted 5,000-row limits that graph can have
    # 25 million edges, even when every match is necessarily ambiguous.
    groups: dict[tuple[str, Decimal, Decimal], list[dict[str, Any]]] = {}
    for printed in prints:
        groups.setdefault((printed["instrument"], printed["price"], printed["size"]), []).append(printed)
    times, changes = {}, {}
    for key, group in groups.items():
        group.sort(key=lambda printed: printed["observed_ns"])
        times[key] = [printed["observed_ns"] for printed in group]
        changes[key] = [0] * (len(group) + 1)
    candidates: list[tuple[int, dict[str, Any] | None]] = []
    for fill in fills:
        key = (fill["instrument"], fill["price"], fill["quantity"])
        stamps = times.get(key, [])
        start = bisect_left(stamps, fill["executed_ns"] - tolerance_ns)
        end = bisect_right(stamps, fill["executed_ns"] + tolerance_ns)
        count = end - start
        candidates.append((count, groups[key][start] if count == 1 else None))
        if count:
            changes[key][start] += 1
            changes[key][end] -= 1
    claims: dict[str, int] = {}
    for key, group in groups.items():
        count = 0
        for index, printed in enumerate(group):
            count += changes[key][index]
            claims[printed["print_id"]] = count
    for fill, (count, candidate) in zip(fills, candidates, strict=True):
        if not count:
            status, matched = "UNMATCHED", None
        elif count > 1 or candidate is None or claims[candidate["print_id"]] > 1:
            status, matched = "AMBIGUOUS", None
        else:
            matched = candidate
            independent = _source_key(matched["source"]) != _source_key(fill["source"])
            status = "MATCHED" if independent else "SAME_SOURCE_UNVERIFIED"
        fill["print_corroboration"] = status
        fill["matched_print_id"] = None if matched is None else matched["print_id"]


def _evidence_clock(row, observed, cutoff_ns, required):
    if "knowledge_at" not in row:
        if required:
            raise ValueError("the selected tape benchmark requires explicit evidence knowledge clocks")
        return None
    known = aware_timestamp(row["knowledge_at"])
    if known < observed or known.value > cutoff_ns:
        raise ValueError("evidence knowledge clock falls outside the admissible interval")
    return known.isoformat()


def _execution_spreads(row, executed, side, price, quantity, post_mid, post_at, post_source):
    fields = {"instrument", "bid", "ask", "source", "observed_at", "knowledge_at", "max_age_ms"}
    quote = _fields(row["execution_quote"], fields, name="execution_quote")
    if quote["instrument"] != row["instrument"]:
        raise ValueError("execution quote must identify the same instrument as the fill")
    source = _source(quote["source"], "execution_quote.source")
    if row["evidence_class"] == OBSERVED and _source_key(source) in SIMULATOR_SOURCES:
        raise ValueError("historical spread evidence requires a nonsimulated execution quote")
    observed = aware_timestamp(quote["observed_at"])
    known = _evidence_clock(quote, observed, executed.value, True)
    maximum = quote["max_age_ms"]
    if type(maximum) is not int or not 0 <= maximum <= 60000:
        raise ValueError("execution quote age policy must be 0..60000 milliseconds")
    bid = _decimal(quote["bid"], "execution quote bid", positive=True)
    ask = _decimal(quote["ask"], "execution quote ask", positive=True)
    if bid > ask:
        raise ValueError("crossed execution quote")
    age = executed.value - observed.value
    result = {"quote_source": source, "quote_at": observed.isoformat(), "quote_known_at": known,
              "quote_age_ns": age, "max_age_ms": maximum,
              "same_timestamp_ordering": "UNKNOWN" if age == 0 else "QUOTE_PRECEDES_FILL", "effective_spread_per_unit": None,
              "realized_spread_per_unit": None, "signed_midpoint_move_per_unit": None,
              "effective_half_spread_cost_usd": None, "post_horizon_ns": None,
              "evidence_class": row["evidence_class"], "causal_impact_established": False,
              "basis": "FULL_SIGNED_SPREAD_USD_PER_UNIT_EXCLUDING_FEES", "quote_coverage": "CALLER_DECLARED"}
    if age > maximum * 1_000_000:
        return {**result, "state": "UNAVAILABLE", "reason": "EXECUTION_QUOTE_TOO_OLD"}
    # Finite decimal arithmetic within a bounded price and size domain.
    for value in (bid, ask, price, quantity, post_mid):
        if value is not None and (len(value.as_tuple().digits) > 32 or value.as_tuple().exponent < -18):
            raise ValueError("spread attribution exceeds supported decimal precision")
    with localcontext() as ctx:
        ctx.prec = 100
        mid = (bid + ask) / 2
        effective = 2 * side * (price-mid)
        result.update(state="AVAILABLE", effective_spread_per_unit=effective,
                      effective_half_spread_cost_usd=effective*quantity/2, execution_mid=mid)
        if post_mid is None:
            return {**result, "realized_state": "UNKNOWN_NO_POST_TRADE_QUOTE"}
        if _source_key(post_source) != _source_key(source):
            return {**result, "realized_state": "UNKNOWN_DIFFERENT_QUOTE_SOURCES"}
        realized = 2 * side * (price-post_mid)
        move = side * (post_mid-mid)
        if effective != realized + 2*move:
            raise ArithmeticError("spread attribution must reconcile")
        return {**result, "realized_state": "AVAILABLE", "realized_spread_per_unit": realized,
                "signed_midpoint_move_per_unit": move, "post_horizon_ns": post_at.value-executed.value}


def _fill(row: Mapping[str, Any], as_of_ns: int, clocked: bool = False) -> dict[str, Any]:
    evidence_class = row["evidence_class"]
    if not isinstance(evidence_class, str) or evidence_class not in FILL_CLASSES:
        raise ValueError("unsupported fill evidence class")
    if evidence_class == BROKER:
        raise ValueError("BROKER_RECONCILED evidence requires an authorized broker connection; brokerage is disabled")
    source = _source(row["source"], "source")
    if evidence_class == OBSERVED and _source_key(source) in SIMULATOR_SOURCES:
        raise ValueError("simulator output cannot be admitted as observed historical execution")
    executed = aware_timestamp(row["executed_at"])
    knowledge = aware_timestamp(row["knowledge_at"])
    if knowledge < executed or knowledge.value > as_of_ns:
        raise ValueError("fill knowledge must follow execution and precede the report cutoff")
    side = _side(row["side"])
    quantity = _decimal(row["quantity"], "quantity", positive=True)
    price = _decimal(row["price"], "price", positive=True)
    fees = _decimal(row["fees"], "fees")
    arrival = _fields(row["arrival"], _ARRIVAL, {"knowledge_at"}, name="arrival")
    arrival_source = _source(arrival["source"], "arrival.source")
    simulated_arrival = _source_key(arrival_source) in SIMULATOR_SOURCES
    if evidence_class == OBSERVED and simulated_arrival:
        raise ValueError("observed historical costs require a nonsimulated arrival quote")
    bid, ask = _decimal(arrival["bid"], "bid", positive=True), _decimal(arrival["ask"], "ask", positive=True)
    if bid > ask:
        raise ValueError("crossed arrival quote is not admitted")
    arrival_at = aware_timestamp(arrival["observed_at"])
    if arrival_at > executed:
        raise ValueError("arrival quote must be observed at or before execution")
    arrival_known = _evidence_clock(arrival, arrival_at, executed.value, clocked)
    mid = (bid + ask) / 2
    touch = ask if side == 1 else bid
    spread = side * (touch - mid) * quantity
    slippage = side * (price - touch) * quantity
    shortfall = side * (price - mid) * quantity + fees
    if spread + slippage + fees != shortfall:  # pragma: no cover - exact Decimal identity
        raise ArithmeticError("cost decomposition does not conserve shortfall")
    impact = None
    impact_state = "UNKNOWN_NO_POST_TRADE_QUOTE"
    post_source = None
    post_at = None
    post_known = None
    post_mid = None
    post = row.get("post_trade")
    if post is not None:
        post = _fields(post, _POST, {"knowledge_at"}, name="post_trade")
        post_source = _source(post["source"], "post_trade.source")
        simulated_post = _source_key(post_source) in SIMULATOR_SOURCES
        if evidence_class == OBSERVED and simulated_post:
            raise ValueError("observed historical costs require a nonsimulated post-trade quote")
        post_at = aware_timestamp(post["observed_at"])
        if post_at <= executed or post_at.value > as_of_ns:
            raise ValueError("post-trade midpoint must follow execution and precede the cutoff")
        post_known = _evidence_clock(post, post_at, as_of_ns, clocked or "execution_quote" in row)
        post_mid = _decimal(post["mid"], "post_trade_mid", positive=True)
        impact = side * (post_mid - mid) * quantity
        impact_state = ("SIMULATED_QUOTE_MOVE_NOT_CAUSAL" if simulated_arrival or simulated_post
                        else "MEASURED_PRICE_MOVE_NOT_CAUSAL")
    notional = price * quantity
    return {
        "fill_id": _text(row["fill_id"], "fill_id"), "instrument": _text(row["instrument"], "instrument"),
        "side": row["side"], "evidence_class": evidence_class, "source": source,
        "arrival_source": arrival_source, "knowledge_at": knowledge.isoformat(),
        **({"arrival_knowledge_at": arrival_known} if arrival_known else {}),
        **({"post_trade_knowledge_at": post_known} if post_known else {}),
        "post_trade_source": post_source, "post_trade_at": post_at.isoformat() if post_at is not None else None,
        "quantity": quantity, "price": price, "notional": notional, "arrival_mid": mid,
        "executed_at": executed.isoformat(), "executed_ns": executed.value,
        "arrival_at": arrival_at.isoformat(), "arrival_ns": arrival_at.value,
        "transaction_fees": fees, "spread_cost": spread, "slippage": slippage,
        "market_impact": impact, "market_impact_state": impact_state,
        "implementation_shortfall": shortfall,
        "shortfall_bps": shortfall / notional * 10_000,
        **({"spread_attribution": _execution_spreads(row, executed, side, price, quantity, post_mid, post_at, post_source)}
           if "execution_quote" in row else {}),
    }


def _print(row: Mapping[str, Any], as_of_ns: int, clocked: bool = False) -> dict[str, Any]:
    observed = aware_timestamp(row["observed_at"])
    if observed.value > as_of_ns:
        raise ValueError("print observed after the report cutoff")
    source = _source(row["source"], "source")
    return {"print_id": _text(row["print_id"], "print_id"), "instrument": _text(row["instrument"], "instrument"),
            "price": _decimal(row["price"], "price", positive=True),
            "size": _decimal(row["size"], "size", positive=True),
            "observed_ns": observed.value, "knowledge_at": _evidence_clock(row, observed, as_of_ns, clocked),
            "source": source, "source_key": _source_key(source)}


class _IntervalVolume:
    """Independent submitted print volume; retain legacy Decimal precision and report hashes."""

    def __init__(self, prints: list[dict[str, Any]]) -> None:
        self.rows: dict[str, list[dict[str, Any]]] = {}
        for row in prints:
            self.rows.setdefault(row["instrument"], []).append(row)
        self.series: dict[tuple[str, str | None], tuple[list[int], list[Decimal]]] = {}
        context = getcontext()
        for instrument, rows in self.rows.items():
            # At most 5,000 strictly positive sizes <= 1e15. With a common
            # scale and <= 8 fractional places, all prefixes and differences
            # are exact in 28 digits, with the original sum's representation.
            exponent = rows[0]["size"].as_tuple().exponent
            if (context.clamp or context.prec < 28 or context.Emax < 19 or context.Emin > -8 or
                    not -8 <= exponent <= 0 or
                    any(row["size"].as_tuple().exponent != exponent for row in rows)):
                continue
            for row in sorted(rows, key=lambda item: item["observed_ns"]):
                for key in ((instrument, None), (instrument, row["source_key"])):
                    if key not in self.series:
                        self.series[key] = ([], [Decimal(0)])
                    stamps, totals = self.series[key]
                    stamps.append(row["observed_ns"])
                    totals.append(totals[-1] + row["size"])

    def volume(self, fill: dict[str, Any]) -> Decimal:
        instrument = fill["instrument"]
        source = _source_key(fill["source"])
        start, end = fill["arrival_ns"], fill["executed_ns"]
        total = self.series.get((instrument, None))
        if total is None:
            # Mixed scales and unusual contexts must retain original summation
            # order; even changing a trailing zero changes the evidence digest.
            return sum((row["size"] for row in self.rows.get(instrument, [])
                        if start <= row["observed_ns"] <= end and row["source_key"] != source), Decimal(0))
        volume = self._window(total, start, end)
        own = self.series.get((instrument, source))
        return volume if own is None else volume - self._window(own, start, end)

    @staticmethod
    def _window(series: tuple[list[int], list[Decimal]], start: int, end: int) -> Decimal:
        stamps, totals = series
        return totals[bisect_right(stamps, end)] - totals[bisect_left(stamps, start)]


def _participation(fill: dict[str, Any], volume: Decimal, limit: Decimal | None) -> None:
    if volume == 0:
        fill["observed_interval_volume"] = None
        fill["participation"] = None
        fill["capacity_state"] = "UNKNOWN_NO_INDEPENDENT_PRINTS"
        return
    fill["observed_interval_volume"] = volume
    fill["participation"] = fill["quantity"] / volume
    if limit is None:
        fill["capacity_state"] = "NO_ASSUMPTION_SUPPLIED"
    else:
        fill["capacity_state"] = "WITHIN_ASSUMPTION" if fill["participation"] <= limit else "EXCEEDS_ASSUMPTION"


def _tape_benchmarks(fills: list[dict[str, Any]], prints: list[dict[str, Any]], source: str) -> None:
    """Inclusive single-source print windows; prefix differences avoid a fill-by-print scan."""
    source_key = _source_key(source)
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in prints:
        if row["source_key"] == source_key:
            groups.setdefault(row["instrument"], []).append(row)
    windows = {}
    # Inputs are bounded by 1e15 and 5,000 rows. At most 18 fractional
    # places makes both prefix sums exact, including a tiny late trade.
    with localcontext() as context:
        context.prec = 80
        for symbol, tape in groups.items():
            stamps, sizes, values = [], [Decimal(0)], [Decimal(0)]
            for row in sorted(tape, key=lambda item: item["observed_ns"]):
                size, price = row["size"], row["price"]
                if any(number.as_tuple().exponent < -18 for number in (size, price)):
                    raise ValueError("tape benchmark permits at most 18 fractional places")
                stamps.append(row["observed_ns"])
                sizes.append(sizes[-1] + size)
                values.append(values[-1] + size * price)
            windows[symbol] = stamps, sizes, values
        for fill in fills:
            result: dict[str, Any] = {"source": source, "state": "UNKNOWN", "reason": "NO_ELIGIBLE_PRINTS",
                      "vwap": None, "volume": None, "print_count": 0, "side_adjusted_bps": None}
            fill["interval_benchmark"] = result
            if _source_key(fill["source"]) == source_key:
                result["reason"] = "SAME_SOURCE"
                continue
            if fill["instrument"] not in windows:
                continue
            stamps, sizes, values = windows[fill["instrument"]]
            left = bisect_left(stamps, fill["arrival_ns"])
            right = bisect_right(stamps, fill["executed_ns"])
            if right > left:
                volume = sizes[right] - sizes[left]
                total_value = values[right] - values[left]
                if fill["price"].as_tuple().exponent < -18:
                    raise ValueError("tape benchmark fill price permits at most 18 fractional places")
                signed_difference = _side(fill["side"]) * (fill["price"] * volume - total_value)
                with localcontext() as display:
                    display.prec = 28
                    result.update(state="AVAILABLE", reason=None, print_count=right - left, volume=volume,
                                  vwap=total_value / volume, side_adjusted_bps=signed_difference * 10_000 / total_value)


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    notional = sum((r["notional"] for r in rows), Decimal(0))
    out: dict[str, Any] = {"count": len(rows), "notional": notional}
    for key in ("transaction_fees", "spread_cost", "slippage", "market_impact"):
        known = [r[key] for r in rows if r.get(key) is not None]
        total = sum(known, Decimal(0)) if known else None
        out[key] = total
        out[f"{key}_known_count"] = len(known)
        out[f"{key}_bps"] = None if total is None or notional == 0 or len(known) != len(rows) else total / notional * 10_000
    return out


def cost_evidence_report(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Build a deterministic, class-separated executed-cost evidence report."""
    _fields(payload, {"currency", "as_of"}, _TOP - {"currency", "as_of"}, name="request")
    currency = _text(payload["currency"], "currency")
    if currency != "USD":
        raise ValueError("only USD cost evidence is supported")
    as_of = aware_timestamp(payload["as_of"])
    tolerance = payload.get("match_tolerance_seconds", 1)
    if isinstance(tolerance, bool) or not isinstance(tolerance, int) or not 0 <= tolerance <= 3600:
        raise ValueError("match_tolerance_seconds must be an integer in [0, 3600]")
    limit = payload.get("max_participation")
    limit = None if limit is None else _decimal(limit, "max_participation", positive=True)
    if limit is not None and limit > 1:
        raise ValueError("max_participation must be at most 1")
    benchmark = payload.get("benchmark_source")
    if "benchmark_source" in payload:
        benchmark = _source(benchmark, "benchmark_source")
        if _source_key(benchmark) in SIMULATOR_SOURCES:
            raise ValueError("tape benchmarks require an independent nonsimulator source")
    estimates = [_estimate(_fields(r, _ESTIMATE, name="estimate"))
                 for r in _rows(payload.get("estimates", []), "estimates")]
    fills = [_fill(_fields(r, _FILL - {"post_trade"}, {"post_trade", "execution_quote"}, name="fill"), as_of.value, benchmark is not None)
             for r in _rows(payload.get("fills", []), "fills")]
    prints = [_print(_fields(r, _PRINT, {"knowledge_at"}, name="print"), as_of.value, benchmark is not None)
              for r in _rows(payload.get("prints", []), "prints")]
    for name, rows, key in (("estimate", estimates, "estimate_id"), ("fill", fills, "fill_id"),
                            ("print", prints, "print_id")):
        if len({r[key] for r in rows}) != len(rows):
            raise ValueError(f"duplicate {name} identity")
    market_prints = [p for p in prints if p["source_key"] not in SIMULATOR_SOURCES]
    if benchmark is not None:
        _tape_benchmarks(fills, market_prints, benchmark)
    _match_prints(fills, market_prints, tolerance * 1_000_000_000)
    volumes = _IntervalVolume(market_prints if fills else [])
    for fill in fills:
        _participation(fill, volumes.volume(fill), limit)
        corroborated = fill["print_corroboration"] == "MATCHED"
        if fill["evidence_class"] == SIMULATED:
            fill["evidence_state"] = "SIMULATED_NOT_MARKET_EXECUTION"
        else:
            fill["evidence_state"] = ("OBSERVED_PRINT_CORROBORATED" if corroborated
                                      else "CALLER_ASSERTED_UNCORROBORATED")
    observed = [f for f in fills if f["evidence_state"] == "OBSERVED_PRINT_CORROBORATED"]
    uncorroborated = [f for f in fills if f["evidence_state"] == "CALLER_ASSERTED_UNCORROBORATED"]
    simulated = [f for f in fills if f["evidence_class"] == SIMULATED]
    for fill in fills:
        fill.pop("executed_ns")
        fill.pop("arrival_ns")
    inputs_sha256 = _hash(payload)
    report = {
        "version": "executed-cost-evidence-v4" if any("spread_attribution" in f for f in fills) else
                   "executed-cost-evidence-v3" if (benchmark is not None or any(p["knowledge_at"] for p in prints)
                 or any("arrival_knowledge_at" in f or "post_trade_knowledge_at" in f for f in fills)) else VERSION,
        **({"benchmark_scope": "SUBMITTED_SINGLE_SOURCE_PRINTS_AS_OF_REPORT"} if benchmark is not None else {}),
        "currency": currency, "as_of": as_of.isoformat(),
        "inputs_sha256": inputs_sha256,
        "classes": {
            ESTIMATED: _aggregate(estimates),
            SIMULATED: _aggregate(simulated),
            OBSERVED: _aggregate(observed),
            "OBSERVED_UNCORROBORATED_EXCLUDED": {"count": len(uncorroborated)},
            BROKER: {"state": "UNAVAILABLE", "reason": "BROKER_DISCONNECTED"},
        },
        "estimates": estimates, "fills": fills,
        "prints_admitted": len(prints),
        "prints_excluded_simulator_source": len(prints) - len(market_prints),
        "claims": {
            "observed_executions_print_corroborated": bool(observed),
            "broker_reconciled": False,
            "simulated_promoted_by_prints": False,
            "market_impact_causal": False,
            "aggregates_cross_evidence_classes": False,
        },
        "limitations": [
            "Estimated, simulated and observed costs are never summed together.",
            "Print corroboration matches price, size, instrument and time only; it does not prove counterparty identity.",
            "Market impact is the post-trade midpoint move and is not a causal impact estimate.",
            "Capacity uses independent prints between arrival and execution only; absent prints leave it UNKNOWN.",
            "Known simulator prints cannot corroborate executions or supply observed volume. Other source identities are caller-declared.",
            "Broker reconciliation is unavailable because no broker account is connected.",
        ],
    }
    report["report_sha256"] = _hash({k: v for k, v in report.items()})
    return report
