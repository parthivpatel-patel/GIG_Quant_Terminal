"""Read-only consumer of the independent engine's version 1.0 book metric export."""
from __future__ import annotations

import hashlib
import math
import re
from typing import Any

from gig.service.serialization import Limits, loads

SPEC_COMMIT = "0ca4038bcab6d7f46045166d532e8629623f290b"
METRICS = ("best_bid", "best_ask", "spread", "midpoint", "microprice", "top_imbalance",
           "bid_depth", "ask_depth", "depth_imbalance")
_REASONS = (None, "empty book", "one-sided book", "insufficient depth", "zero denominator",
            "missing observation", "gap or reset", "horizon pending", "unknown direction",
            "arithmetic capacity", "nonpositive reference")
_UINT64 = 2**64 - 1
_MAGNITUDE = 2**127 - 1
_LIMITS = Limits(max_bytes=16_384, max_depth=10, max_nodes=256, max_items=32, max_string=256)


def _record(value: Any, *fields: str) -> dict:
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError("unexpected engine record fields")
    return value


def _int(text: Any, low: int = 0, high: int = _UINT64) -> int:
    if not isinstance(text, str) or len(text) > 40 or re.fullmatch(r"0|-?[1-9][0-9]*", text) is None:
        raise ValueError("engine integers require canonical decimal strings")
    number = int(text)
    if not low <= number <= high:
        raise ValueError("engine integer exceeds the supported range")
    return number


def _identity(text: Any) -> None:
    if not isinstance(text, str) or re.fullmatch(r"[!-~]{1,128}", text) is None:
        raise ValueError("invalid engine run or session identity")


def _source(value: Any) -> dict:
    source = _record(value, "run_id", "journal_prefix", "revision", "rules", "session")
    _identity(source["run_id"])
    _int(source["journal_prefix"])
    _int(source["revision"])
    session = _record(source["session"], "epoch", "session")
    _int(session["epoch"])
    _identity(session["session"])
    rules = _record(source["rules"], "instrument", "venue", "minimum_price", "maximum_price",
                    "maximum_quantity", "tick_size", "lot_size")
    for key in ("instrument", "venue", "maximum_quantity"):
        _int(rules[key], 1)
    lower, upper = (_int(rules[key], -(2**63), 2**63 - 1) for key in ("minimum_price", "maximum_price"))
    if lower > upper:
        raise ValueError("reversed instrument price bounds")
    for key in ("tick_size", "lot_size"):
        ratio = _record(rules[key], "numerator", "denominator")
        _int(ratio["numerator"], 1)
        _int(ratio["denominator"], 1)
    return source


def inspect_book(payload: dict[str, Any]) -> dict[str, Any]:
    """Inspect the submitted UTF-8 wire bytes. The result carries no execution authority."""
    if set(payload) not in ({"wire_json"}, {"wire_json", "expected_sha256"}):
        raise ValueError("engine inspection requires a wire document")
    raw = payload["wire_json"]
    if not isinstance(raw, str):
        raise ValueError("engine wire JSON text required")
    document = _record(loads(raw, limits=_LIMITS), "schema", "version", "data")
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    if "expected_sha256" in payload and digest != payload["expected_sha256"]:
        raise ValueError("engine document digest differs")
    if (document["schema"], document["version"]) != ("gig.metric_result", "1.0"):
        raise ValueError("unsupported engine interchange")
    data = _record(document["data"], "kind", "result")
    if data["kind"] != "book":
        raise ValueError("only book metric results are supported")
    result = _record(data["result"], "depth", "metrics", "source")
    source = _source(result["source"])
    _int(result["depth"], 1, 4096)
    metrics = _record(result["metrics"], *METRICS)
    rows = []
    for name in METRICS:
        metric = _record(metrics[name], "unavailable", "value")
        reason = _int(metric["unavailable"], 0, 10)
        value = metric["value"]
        if reason == 0:
            ratio = _record(value, "numerator", "denominator")
            n = _int(ratio["numerator"], -_MAGNITUDE, _MAGNITUDE)
            d = _int(ratio["denominator"], 1, _MAGNITUDE)
            if math.gcd(n, d) != 1:
                raise ValueError("engine metric fraction must be reduced")
        elif value is not None:
            raise ValueError("unavailable metric contains a value")
        rows.append({"metric": name, "state": "UNAVAILABLE" if reason else "AVAILABLE",
                     "engine_reason_code": metric["unavailable"], "reason": _REASONS[reason], "fraction": value})
    return {"wire_schema": document["schema"], "wire_version": document["version"],
            "specification_commit": SPEC_COMMIT, "wire_sha256": digest,
            "expected_digest_matched": "expected_sha256" in payload, "source": source,
            "depth": result["depth"], "rows": rows, "market_data_origin": "UNKNOWN",
            "observation_time": None, "engine_authorship_verified": False,
            "executable_liquidity_verified": False, "trading_authorized": False}
