"""Cross-check a declared currency flow against nested cumulative contexts."""
import hashlib
from decimal import localcontext

import pytest

from gig.service.financial_workspace import FinancialIntelligenceWorkspace
from test_balance_bridge import TAX, setup_bridge
from test_financial_xbrl import XML


def source():
    context = XML.splitlines()[2]
    stub = context.replace('id="c"', 'id="prior"').replace("2024-12-31", "2024-09-30")
    quarter = context.replace('id="c"', 'id="four"').replace("2024-01-01", "2024-10-01")
    facts = """
<g:Revenue contextRef="prior" unitRef="USD" decimals="2">930.00</g:Revenue>
<g:Revenue contextRef="four" unitRef="USD" decimals="2">304.52</g:Revenue>
"""
    return XML.replace(context, context+stub+quarter).replace("</x:xbrl>", facts+"</x:xbrl>")


def setup(root, xml):
    ws, request = setup_bridge(root, xml)
    return ws, dict(operation="xbrl-quarter-check", instance_id=request["instance_id"], prior_id="prior",
                    cumulative_id="c", concept=TAX+"Revenue", as_of=request["as_of"], unit=request["unit"])


def test_exact_mass_balance_and_source_replay(tmp_path):
    raw = source()
    ws, query = setup(tmp_path, raw)
    with localcontext() as ctx:
        ctx.prec = 2
        report = ws.run(query).to_dict()["data"]
    assert report["comparison_state"] == "DISCREPANCY" and report["residual"] == "-0.02"
    assert report["implied"] == "304.50" and report["implied_interval"] == ["304.490", "304.510"]
    assert report["content_truth_state"] == "UNKNOWN" and not report["trading_approved"]
    for row in report["rows"]:
        cite = row["declarations"][0]["citation"]
        excerpt = raw.encode()[cite["source_start"]:cite["source_end"]]
        assert hashlib.sha256(excerpt).hexdigest() == cite["quoted_bytes_sha256"]
    reopened = FinancialIntelligenceWorkspace(tmp_path)
    replay = reopened.run({"operation": "research-replay", "record_id": report["record_id"]}).to_dict()["data"]
    assert replay["record_id"] == report["record_id"] and replay["rows"] == report["rows"]


@pytest.mark.parametrize(("before", "after", "state"), [
    ("304.52", "304.51", "CONSISTENT_WITH_ROUNDING"),
    ("304.52", "304.50", "CONSISTENT_WITH_ROUNDING"),
    ('decimals="2"', '', "UNKNOWN_PRECISION"),
    ('contextRef="four"', 'contextRef="prior"', "INCOMPLETE_CUMULATIVES"),
    ('<g:Revenue contextRef="four" unitRef="USD" decimals="2">304.52</g:Revenue>', '', "NO_UNIQUE_QUARTER"),
    ('304.52</g:Revenue>', '304.52</g:Revenue><g:Revenue contextRef="four" unitRef="USD">304.52</g:Revenue>',
     "NO_UNIQUE_QUARTER")])
def test_ambiguity_and_declared_accuracy(tmp_path, before, after, state):
    ws, query = setup(tmp_path, source().replace(before, after))
    report = ws.run(query).to_dict()["data"]
    assert report["comparison_state"] == state
    if state == "INCOMPLETE_CUMULATIVES":
        assert report["implied"] is report["residual"] is None
    if state == "NO_UNIQUE_QUARTER":
        assert report["implied"] == "304.50" and report["residual"] is None


def test_time_currency_and_alignment_guards(tmp_path):
    ws, query = setup(tmp_path, source())
    for bad in [dict(as_of="2026-01-01T00:00:00Z"), dict(concept="Revenue"), dict(prior_id="four"),
                dict(prior_id="c"), dict(cumulative_id="prior"), dict(unit="USD"), dict(prior_id=True)]:
        with pytest.raises(ValueError):
            ws.run({**query, **bad})
    ws, query = setup(tmp_path/"other", source().replace("2024-09-30", "2024-06-30"))
    with pytest.raises(ValueError):
        ws.run(query)
