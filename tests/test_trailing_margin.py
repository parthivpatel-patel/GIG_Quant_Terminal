"""Original-byte financial ratio research with shared annual terms."""
import hashlib
from decimal import localcontext
from fractions import Fraction
from itertools import product

import pytest

from gig.service.financial_workspace import FinancialIntelligenceWorkspace
from test_balance_bridge import TAX
from test_trailing_flow import build, source


def margin_xml():
    partials = """
<g:Income contextRef="old" unitRef="USD" decimals="2">-15.00</g:Income>
<g:Income contextRef="new" unitRef="USD" decimals="2">12.50</g:Income>
"""
    return source().replace("</x:xbrl>", partials+"</x:xbrl>")


def setup(root, xml):
    ws, query = build(root, xml)
    revenue = query.pop("concept")
    return ws, dict(query, operation="xbrl-trailing-ratio", numerator=TAX+"Income", denominator=revenue)


def test_change_encloses_all_original_declaration_corners_and_replays(tmp_path):
    raw = margin_xml()
    ws, query = setup(tmp_path, raw)
    with localcontext() as ctx:
        ctx.prec = 2
        result = ws.run(query).to_dict()["data"]
    comparison = result["comparison"]
    assert comparison["direction"] == "INCREASE" and not result["trading_approved"]
    assert Fraction(comparison["annual_fraction"]) == Fraction(-1005, 123450)
    assert Fraction(comparison["trailing_fraction"]) == Fraction(1745, 128475)
    low, high = map(Fraction, comparison["change_bounds_bps"])
    assert 0 < low < Fraction(comparison["change_bps"]) < high
    for errors in product((-1, 1), repeat=6):
        x, y, z, a, b, c = [2*v+e for v, e in zip([-1005, -1500, 1250, 123450, 48000, 53025],
                                                  errors, strict=True)]
        change = 10000*(Fraction(x-y+z, a-b+c)-Fraction(x, a))
        assert low <= change <= high
    assert len(result["rows"]) == 6
    for row in result["rows"]:
        cite = row["declarations"][0]["citation"]
        excerpt = raw.encode()[cite["source_start"]:cite["source_end"]]
        assert hashlib.sha256(excerpt).hexdigest() == cite["quoted_bytes_sha256"]
    saved = FinancialIntelligenceWorkspace(tmp_path).run({"operation": "research-replay",
                                                         "record_id": result["record_id"]}).to_dict()["data"]
    assert saved["comparison"] == comparison and saved["rows"] == result["rows"]
    for change in (dict(numerator=query["denominator"]), dict(as_of="2026-01-01T00:00:00Z"),
                   dict(current_id="old"), dict(denominator="Revenue")):
        with pytest.raises(ValueError):
            ws.run({**query, **change})


@pytest.mark.parametrize(("old", "new", "reason"), [
    ('decimals="2">-15.00', '>-15.00', 'MISSING_DECLARED_PRECISION'),
    ('1234.50', '0.005', 'DENOMINATOR_NOT_STRICTLY_POSITIVE'),
    ('530.25', '-754.49', 'DENOMINATOR_NOT_STRICTLY_POSITIVE'),
    ('>12.50</g:Income>', '>12.50</g:Income><g:Income contextRef="new" unitRef="USD">1</g:Income>',
     'INCOMPLETE_OR_AMBIGUOUS_FLOW'),
])
def test_unsafe_inputs_withhold_change(tmp_path, old, new, reason):
    ws, query = setup(tmp_path, margin_xml().replace(old, new))
    comparison = ws.run(query).to_dict()["data"]["comparison"]
    assert comparison["reason"] == reason
    assert comparison["direction"] == "UNKNOWN" and comparison["change_bps"] is None


def test_shared_annual_uncertainty_cannot_reverse_an_exact_improvement(tmp_path):
    xml = margin_xml().replace('decimals="2"', 'decimals="INF"').replace('530.25', '480.00')
    xml = xml.replace('decimals="INF">-10.05', 'decimals="-2">0').replace('12.50', '-14.99')
    ws, query = setup(tmp_path, xml)
    result = ws.run(query).to_dict()["data"]["comparison"]
    assert result["direction"] == "INCREASE"
    assert Fraction(result["change_bps"]) == Fraction(10000, 123450)
    ws, query = setup(tmp_path / "wide", xml.replace('decimals="INF">-14.99', 'decimals="0">-15'))
    assert ws.run(query).to_dict()["data"]["comparison"]["direction"] == "INDETERMINATE"
