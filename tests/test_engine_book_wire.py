"""Exact interchange compatibility, original-byte binding and admission boundaries."""
import asyncio
import hashlib
import json

import httpx
import pytest

from gig.microstructure.engine_book import METRICS, inspect_book
from gig.service.app import create_app


def book():
    def ratio(n, d="1"):
        return {"numerator": n, "denominator": d}
    rules = {"instrument": "18446744073709551615", "venue": "2", "lot_size": ratio("1"),
             "tick_size": ratio("1", "100"), "minimum_price": "-1000", "maximum_price": "1000",
             "maximum_quantity": "500"}
    source = {"run_id": "authored-test", "revision": "2", "journal_prefix": "9007199254740993",
              "session": {"session": "offline", "epoch": "0"}, "rules": rules}
    metrics = {name: {"unavailable": "10", "value": None} for name in METRICS}
    metrics["top_imbalance"] = {"unavailable": "0", "value": ratio("-1", "3")}
    return {"schema": "gig.metric_result", "version": "1.0",
            "data": {"kind": "book", "result": {"source": source, "depth": "1", "metrics": metrics}}}


def test_exact_wire_and_http_restart(tmp_path):
    raw = json.dumps(book(), indent=1) + "\n"
    expected = hashlib.sha256(raw.encode()).hexdigest()
    payload = {"wire_json": raw, "expected_sha256": expected}
    response = inspect_book(payload)
    assert response["source"]["journal_prefix"] == "9007199254740993"
    assert response["market_data_origin"] == "UNKNOWN" and response["observation_time"] is None
    assert response["trading_authorized"] is False and response["engine_authorship_verified"] is False
    assert response["rows"][0]["state"] == "UNAVAILABLE" and response["rows"][0]["fraction"] is None
    assert response["rows"][5]["fraction"] == {"numerator": "-1", "denominator": "3"}
    async def check_service():
        transport = httpx.ASGITransport(app=create_app(state_dir=tmp_path))
        async with httpx.AsyncClient(transport=transport, base_url="http://local.test") as client:
            result = await client.post("/api/v1/analytics/engine-book-metrics", json=payload)
            assert result.status_code == 200 and result.json()["data"] == response
            invalid = await client.post("/api/v1/analytics/engine-book-metrics", json={**payload, "wire_json": raw.rstrip()})
            assert invalid.status_code == 422

    for _ in range(2):
        asyncio.run(check_service())
    assert not list(tmp_path.rglob("*.sqlite"))


@pytest.mark.parametrize(("field", "value"), [
    ("schema", "gig.book_snapshot"), ("version", "1.1"), ("data.kind", "flow"),
    ("data.result.depth", "4097"), ("data.result.depth", 1), ("data.result.depth", "01"),
    ("data.result.source.session.epoch", "-0"), ("data.result.source.run_id", "two words"),
    ("data.result.source.rules.venue", "0"), ("data.result.source.rules.lot_size.denominator", "0"),
    ("data.result.source.rules.instrument", "18446744073709551616"),
    ("data.result.source.rules.minimum_price", "1001"), ("data.result.source.rules.maximum_quantity", True),
    ("data.result.metrics.best_ask.unavailable", "11"), ("data.result.metrics.best_ask.unavailable", "0"),
    ("data.result.metrics.top_imbalance.unavailable", "2"),
    ("data.result.metrics.top_imbalance.value.denominator", "0"),
    ("data.result.metrics.top_imbalance.value.numerator", "3"),
    ("data.result.metrics.top_imbalance.value.numerator", str(2**127)), ("data.result.extra", "X"),
])
def test_incompatible_or_ambiguous_wire_rejected(field, value):
    document = book()
    parent = document
    *parents, leaf = field.split(".")
    for key in parents:
        parent = parent[key]
    parent[leaf] = value
    with pytest.raises(ValueError):
        inspect_book({"wire_json": json.dumps(document)})


def test_parser_bounds_duplicate_keys_and_digest():
    raw = json.dumps(book())
    for invalid in [raw.replace('"version":', '"version":"1.0","version":'), " " * 16384 + raw, raw + raw]:
        with pytest.raises(ValueError):
            inspect_book({"wire_json": invalid})
    with pytest.raises(ValueError):
        inspect_book({"wire_json": raw, "expected_sha256": "0" * 64})
