"""Standalone monetary declarations. No issuer or accounting-policy assurance."""
import hashlib
from decimal import localcontext

import pytest

from gig.service.financial_workspace import FinancialIntelligenceWorkspace
from test_financial_xbrl import XML, authored

TAX = "urn:gig:authored:taxonomy}"


def bridge_xml():
    def instant(name, day):
        return (f'<x:context id="{name}"><x:entity><x:identifier scheme="urn:gig:authored">Authored Δ Entity'
                f'</x:identifier></x:entity><x:period><x:instant>{day}</x:instant></x:period></x:context>')
    extra = instant("start", "2023-12-31") + instant("end", "2024-12-31")
    facts = """
<g:Cash contextRef="start" unitRef="USD" decimals="2">90.00</g:Cash>
<g:Cash contextRef="end" unitRef="USD" decimals="2">105.00</g:Cash>
<g:Receipts contextRef="c" unitRef="USD" decimals="2">20.00</g:Receipts>
<g:Paid contextRef="c" unitRef="USD" decimals="2">5.00</g:Paid>
"""
    return XML.replace('<x:unit id=', extra + '<x:unit id=').replace('</x:xbrl>', facts + '</x:xbrl>')


def setup_bridge(root, text):
    ws = FinancialIntelligenceWorkspace(root)
    ws.corpus.clock = lambda: "2026-01-01T00:00:00.000000001Z"
    document = ws.run(authored(text)).to_dict()["data"]
    instance = ws.run(dict(operation="xbrl-instance", document_id=document["document_id"])).to_dict()["data"]
    return ws, dict(operation="xbrl-balance-bridge", instance_id=instance["record_id"], duration_id="c",
                    balance=TAX+"Cash", movements={TAX+"Receipts": 1, TAX+"Paid": -1},
                    as_of=instance["known_at"], unit="{http://www.xbrl.org/2003/iso4217}USD")


@pytest.mark.parametrize(("close", "state"), [
    ("105.02", "CONSISTENT_WITH_ROUNDING"), ("105.03", "DISCREPANCY")])
def test_declared_rounding_boundaries_and_original_utf8_citations(tmp_path, close, state):
    xml = bridge_xml().replace("105.00", close)
    ws, query = setup_bridge(tmp_path, xml)
    with localcontext() as context:
        context.prec = 2
        report = ws.run(query).to_dict()["data"]
    assert report["bridge_state"] == state and report["content_truth_state"] == "UNKNOWN"
    assert not report["trading_approved"] and not report["certified"]
    for leg in report["rows"]:
        cite = leg["declarations"][0]["citation"]
        excerpt = xml.encode()[cite["source_start"]:cite["source_end"]]
        assert hashlib.sha256(excerpt).hexdigest() == cite["quoted_bytes_sha256"]
        assert excerpt.decode() == cite["source_excerpt"]
    replayed = FinancialIntelligenceWorkspace(tmp_path).run(
        dict(operation="research-replay", record_id=report["record_id"])).to_dict()["data"]
    assert replayed["record_id"] == report["record_id"] and replayed["rows"] == report["rows"]


@pytest.mark.parametrize(("before", "after", "state"), [
    ("2023-12-31", "2024-01-01", "INCOMPLETE"),
    ('decimals="2"', 'decimals="INF"', "EXACT_DECLARATIONS"),
    ('decimals="2"', '', "UNKNOWN_PRECISION"),
    ("</x:xbrl>", '<g:Cash contextRef="end" unitRef="USD" decimals="2">105.00</g:Cash></x:xbrl>', "INCOMPLETE")])
def test_unavailable_precision_and_duplicate_handling(tmp_path, before, after, state):
    ws, query = setup_bridge(tmp_path, bridge_xml().replace(before, after))
    report = ws.run(query).to_dict()["data"]
    assert report["bridge_state"] == state
    if state == "INCOMPLETE":
        assert report["residual"] is report["rounding_interval"] is None


def test_assumptions_clock_and_signed_terms_are_bound(tmp_path):
    ws, query = setup_bridge(tmp_path, bridge_xml())
    for update in [dict(as_of="2026-01-01T00:00:00Z"), dict(movements={TAX+"Paid": True}),
                   dict(movements={TAX+"Cash": -1}), dict(duration_id="start"), dict(unit="USD")]:
        with pytest.raises(ValueError):
            ws.run({**query, **update})
    opposite = {**query, "movements": {TAX+"Receipts": 1, TAX+"Paid": 1}}
    assert ws.run(opposite).to_dict()["data"]["residual"] == "10.00"
