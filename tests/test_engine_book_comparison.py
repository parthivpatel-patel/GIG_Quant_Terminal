"""Paired wire exports remain bound to one replay stream and original bytes."""
import copy
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from gig.microstructure.engine_book import compare_books
from gig.service.calculator_journal import CalculatorJournal
from test_engine_book_wire import book


def pair():
    earlier = book()
    later = copy.deepcopy(earlier)
    result = later["data"]["result"]
    result["source"].update(revision="3", journal_prefix="9007199254740999")
    result["metrics"]["top_imbalance"]["value"] = {"numerator": "1", "denominator": "7"}
    result["metrics"]["spread"] = {"unavailable": "0", "value": {"numerator": "2", "denominator": "1"}}
    return earlier, later


def inputs(earlier, later):
    return {"earlier": {"wire_json": json.dumps(earlier)}, "later": {"wire_json": json.dumps(later)}}


def test_exact_changes_original_bytes_concurrency_and_restart(tmp_path):
    payload = inputs(*pair())
    journal = CalculatorJournal(tmp_path)
    with ThreadPoolExecutor(max_workers=3) as pool:
        records = list(pool.map(lambda _: journal.save("engine-book-comparison", payload), range(6)))
    first = records[0]
    assert all(r == first for r in records)
    assert first["classification"] == "SNAPSHOT" and first["trading_approved"] is False
    rows = {r["metric"]: r for r in first["result"]["rows"]}
    assert rows["top_imbalance"]["delta"] == {"numerator": "10", "denominator": "21"}
    assert rows["spread"]["change_state"] == "BECAME_AVAILABLE" and rows["spread"]["delta"] is None
    assert rows["best_ask"]["change_state"] == "UNAVAILABLE"
    replay = CalculatorJournal(tmp_path).replay(first["record_id"])
    assert replay["result"] == first["result"] and replay["inputs"] == payload
    payload["earlier"]["wire_json"] += "\n"
    second = journal.save("engine-book-comparison", payload)
    assert second["record_id"] != first["record_id"]
    assert second["result"]["earlier_sha256"] != first["result"]["earlier_sha256"]
    assert second["result"]["rows"] == first["result"]["rows"]


@pytest.mark.parametrize(("field", "value"), [
    ("depth", "2"), ("source.run_id", "different"), ("source.rules.venue", "3"),
    ("source.rules.tick_size.numerator", "3"), ("source.session.epoch", "1"),
    ("source.journal_prefix", "9007199254740993"), ("source.revision", "1"), ("source.revision", "2")
])
def test_incompatible_pairs_fail_before_creating_journal(tmp_path, field, value):
    old, new = pair()
    *path, key = field.split(".")
    dest = new["data"]["result"]
    for name in path:
        dest = dest[name]
    dest[key] = value
    journal = CalculatorJournal(tmp_path)
    with pytest.raises(ValueError):
        journal.save("engine-book-comparison", inputs(old, new))
    assert not journal.path.exists()


def test_unchanged_book_and_disappearing_values():
    old, new = pair()
    new["data"]["result"]["metrics"] = copy.deepcopy(old["data"]["result"]["metrics"])
    new["data"]["result"]["source"]["revision"] = old["data"]["result"]["source"]["revision"]
    row = compare_books(inputs(old, new))["rows"][5]
    assert row["delta"] == {"numerator": "0", "denominator": "1"}
    new["data"]["result"]["source"]["revision"] = "3"
    new["data"]["result"]["metrics"]["top_imbalance"] = {"unavailable": "2", "value": None}
    row = compare_books(inputs(old, new))["rows"][5]
    assert row["change_state"] == "BECAME_UNAVAILABLE" and row["delta"] is None
