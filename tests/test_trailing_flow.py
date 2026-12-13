"""An additive trailing-year calculation over one analyst-supplied XML vintage."""
import hashlib
from decimal import localcontext

import pytest

from gig.service.financial_workspace import FinancialIntelligenceWorkspace
from test_balance_bridge import TAX, setup_bridge
from test_financial_xbrl import XML


def source():
    context = XML.splitlines()[2]
    prior = context.replace('id="c"', 'id="old"').replace('12-31', '06-30')
    current = prior.replace('id="old"', 'id="new"').replace("2024-", "2025-")
    facts = """
<g:Revenue contextRef="old" unitRef="USD" decimals="2">480.00</g:Revenue>
<g:Revenue contextRef="new" unitRef="USD" decimals="2">530.25</g:Revenue>
"""
    return XML.replace(context, context+prior+current).replace("</x:xbrl>", facts+"</x:xbrl>")


def build(root, raw):
    ws, payload = setup_bridge(root, raw)
    return ws, dict(operation="xbrl-trailing-flow", instance_id=payload["instance_id"], annual_id="c",
                    prior_id="old", current_id="new", concept=TAX+"Revenue", unit=payload["unit"], as_of=payload["as_of"])


def test_signed_terms_exact_rounding_clock_and_original_bytes(tmp_path):
    raw = source()
    ws, query = build(tmp_path, raw)
    with localcontext() as ctx:
        ctx.prec = 2
        result = ws.run(query).to_dict()["data"]
    assert (result["start_date"], result["end_date"]) == ("2024-07-01", "2025-06-30")
    assert result["amount"] == "1284.75" and result["rounding_interval"] == ["1284.735", "1284.765"]
    assert result["flow_state"] == "AVAILABLE" and result["content_truth_state"] == "UNKNOWN"
    assert result["issuer_identity_state"] == "UNKNOWN" and not result["trading_approved"]
    assert [r["coefficient"] for r in result["rows"]] == [1, -1, 1]
    for row in result["rows"]:
        cite = row["declarations"][0]["citation"]
        excerpt = raw.encode()[cite["source_start"]:cite["source_end"]]
        assert hashlib.sha256(excerpt).hexdigest() == cite["quoted_bytes_sha256"]
    replay = FinancialIntelligenceWorkspace(tmp_path).run(
        dict(operation="research-replay", record_id=result["record_id"])).to_dict()["data"]
    assert replay["record_id"] == result["record_id"] and replay["rows"] == result["rows"]
    for change in (dict(annual_id="new"), dict(prior_id="new"), dict(concept="Revenue"),
                   dict(as_of="2026-01-01T00:00:00Z"), dict(unit="USD"), dict(current_id=[])):
        with pytest.raises(ValueError):
            ws.run({**query, **change})


@pytest.mark.parametrize("before,after", [
    ("2025-06-30", "2025-09-30"), ("2024-06-30", "2024-06-29"),
    ("2025-01-01", "2025-02-01"), ("2025-", "2026-"),
    ('id="new"><x:entity><x:identifier scheme="urn:gig:authored">Authored',
     'id="new"><x:entity><x:identifier scheme="urn:gig:authored">Different')])
def test_reject_incomparable_periods_or_entities(tmp_path, before, after):
    ws, query = build(tmp_path, source().replace(before, after))
    with pytest.raises(ValueError):
        ws.run(query)


@pytest.mark.parametrize("replacement,expected", [
    ('<g:Revenue contextRef="new" unitRef="USD" xsi:nil="true"/>', "NIL"),
    ("", "MISSING"),
    ('<g:Revenue contextRef="new" unitRef="USD">1</g:Revenue>'*2, "AMBIGUOUS")])
def test_withhold_on_incomplete_declarations(tmp_path, replacement, expected):
    raw = source().replace('<g:Revenue contextRef="new" unitRef="USD" decimals="2">530.25</g:Revenue>', replacement)
    ws, query = build(tmp_path, raw)
    data = ws.run(query).to_dict()["data"]
    assert data["rows"][2]["state"] == expected and data["flow_state"] == "UNAVAILABLE"
    assert data["amount"] is None and data["rounding_interval"] is None


def test_signed_negative_and_unknown_precision(tmp_path):
    ws, query = build(tmp_path, source().replace(' decimals="2">530.25', '>-900.25'))
    data = ws.run(query).to_dict()["data"]
    assert data["amount"] == "-145.75" and data["rounding_interval"] is None
