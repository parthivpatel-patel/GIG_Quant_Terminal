"""Exact excerpts, immutable revisions and abstention for ambiguous management labels."""
import hashlib
import sqlite3

import pytest

from gig.service.financial_workspace import FinancialIntelligenceWorkspace

A = "2026-11-01T00:00:00.000000001Z"
B = "2026-11-01T00:00:00.000000002Z"
C = "2026-11-01T00:00:00.000000003Z"
D = "2026-11-01T00:00:00.000000004Z"


def declaration(bounds="8.25% to 10.5%"):
    return "Renée Müller - CFO: Café. We expect full-year 2025 revenue growth of approximately " + bounds + "."


def admit(ws, text, at, source="authored"):
    ws.corpus.clock = lambda: at
    return ws.run({"operation": "admit-authored", "title": "Authored", "license": "GIG-AUTHORED",
                   "source_id": source, "text": text}).to_dict()["data"]["document_id"]


def compare(ws, base, revised, at=D):
    return ws.run({"operation": "guidance-change", "as_of": at, "base_document_id": base,
                   "revised_document_id": revised}).to_dict()["data"]


def test_changes_exact_bytes_restart_and_acquisition_clock(tmp_path):
    ws = FinancialIntelligenceWorkspace(tmp_path)
    texts = ["GIG — offline\r\n"+declaration(), declaration("-2.5% to +4.5%")]
    a, b = admit(ws, texts[0], A), admit(ws, texts[1], B)
    for pair in [(a, b, A), (b, a, C), (a, a, D)]:
        with pytest.raises(ValueError):
            compare(ws, *pair)
    saved = compare(ws, a, b)
    row, = saved["rows"]
    assert row["state"] == "COMPARABLE" and row["midpoint_change_pp"] == "-8.375"
    assert row["width_change_pp"] == "4.75" and not row["intervals_overlap"]
    for text, mention in zip(texts, row["earlier"]+row["later"], strict=True):
        citation = mention["citation"]
        original = text.encode()[citation["source_start"]:citation["source_end"]]
        assert original.decode() == mention["text"] and original.startswith(b"We expect")
        assert citation["excerpt_sha256"] == hashlib.sha256(original).hexdigest()
        assert mention["role_label"] == "CFO" and mention["qualifier"] == "approximately"
    assert saved["publication_state"] == saved["content_truth_state"] == "UNKNOWN"
    assert not saved["trading_approved"]
    admit(ws, declaration("5% to 6%"), C)
    with pytest.raises(ValueError, match="active revision"):
        compare(ws, a, b)
    request = {"operation": "research-replay", "record_id": saved["record_id"]}
    reopened = FinancialIntelligenceWorkspace(tmp_path)
    assert reopened.run(request).to_dict()["data"]["rows"] == [row]
    with sqlite3.connect(ws.corpus.path) as db:
        db.execute("UPDATE documents SET raw=? WHERE id=?", (b"changed", a))
    with pytest.raises(ValueError, match="integrity"):
        reopened.run(request)


def test_abstain_on_ambiguity_inversion_unmatched_or_different_sources(tmp_path):
    ws = FinancialIntelligenceWorkspace(tmp_path)
    text = declaration()
    a = admit(ws, text, A)
    b = admit(ws, text+"\n"+text, B)
    assert compare(ws, a, b)["rows"][0]["state"] == "AMBIGUOUS"
    c = admit(ws, declaration("20% to 10%"), C)
    invalid, = compare(ws, a, c)["rows"]
    assert invalid["state"] == "INVALID_RANGE" and invalid["midpoint_change_pp"] is None
    other = admit(ws, text, D, source="other")
    with pytest.raises(ValueError, match="same source"):
        compare(ws, a, other)


def test_no_numerical_inference_from_analyst_or_unmatched_period(tmp_path):
    ws = FinancialIntelligenceWorkspace(tmp_path)
    text = declaration()
    a = admit(ws, text, A)
    b = admit(ws, text.replace("2025", "2026"), B)
    assert all(row["state"] == "UNMATCHED" for row in compare(ws, a, b)["rows"])
    c = admit(ws, text.replace("CFO", "Analyst")+"\n"+text.replace("We expect", "We do not expect"), C)
    d = admit(ws, text.replace("CFO", "Acting Analyst") + "\n" + text.replace("10.5%.", "10.5% if demand holds."), D)
    assert compare(ws, c, d)["range_evidence"] == "NO_SUPPORTED_DECLARATIONS"
