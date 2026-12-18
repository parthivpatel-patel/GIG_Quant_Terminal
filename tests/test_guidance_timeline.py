"""Multi-revision trajectory cannot bridge omissions or skip an intervening local version."""
import hashlib
import sqlite3
from decimal import localcontext

import pytest

from gig.service.financial_workspace import FinancialIntelligenceWorkspace
from test_guidance_ranges import A, B, C, D, admit, declaration


def history(ws, key, at):
    return ws.run(dict(operation="guidance-history", document_id=key, as_of=at)).to_dict()["data"]


def test_pinned_history_recovers_every_revision_at_nanosecond_cutoff(tmp_path):
    ws = FinancialIntelligenceWorkspace(tmp_path)
    raw = [declaration("8% to 10%"), declaration("5% to 7%"), declaration("9% to 11%")]
    ids = [admit(ws, value, at) for value, at in zip(raw, [A, B, C], strict=True)]
    with localcontext() as ctx:
        ctx.prec = 2
        report = history(ws, ids[-1], D)
    row = report["rows"][0]
    assert (row["net_change_pp"], row["absolute_change_pp"], row["reversals"]) == ("1", "7", 1)
    assert [x["document_id"] for x in report["revisions"]] == ids
    for event, source in zip(row["events"], raw, strict=True):
        item = event["declarations"][0]
        cite = item["citation"]
        quoted = source.encode()[cite["source_start"]:cite["source_end"]]
        assert quoted.decode() == item["text"]
        assert hashlib.sha256(quoted).hexdigest() == cite["excerpt_sha256"]
    assert len(history(ws, ids[1], B)["revisions"]) == 2
    for key, at in [(ids[1], C), (ids[2], B), (ids[0], A)]:
        with pytest.raises(ValueError):
            history(ws, key, at)
    admit(ws, declaration("7% to 8%"), D)
    with pytest.raises(ValueError):
        history(ws, ids[-1], D)
    payload = dict(operation="research-replay", record_id=report["record_id"])
    assert FinancialIntelligenceWorkspace(tmp_path).run(payload).to_dict()["data"]["rows"] == report["rows"]
    with sqlite3.connect(ws.corpus.path) as db:
        db.execute("UPDATE documents SET raw=? WHERE id=?", (b"invalid", ids[1]))
    with pytest.raises(ValueError):
        ws.run(payload)


@pytest.mark.parametrize(("middle", "state"), [
    ("CEO: We have no guidance.", "NOT_FOUND"),
    (declaration("8% to 1%"), "INVALID_RANGE"),
    (declaration()+"\n"+declaration("4% to 7%"), "AMBIGUOUS"),
])
def test_never_bridge_gaps_or_infer_withdrawal(tmp_path, middle, state):
    ws = FinancialIntelligenceWorkspace(tmp_path)
    admit(ws, declaration(), A)
    admit(ws, middle, B)
    last = admit(ws, declaration("4% to 5%"), C)
    row = history(ws, last, D)["rows"][0]
    assert row["events"][1]["state"] == state
    assert row["events"][2]["change_pp"] is None
    assert row["net_change_pp"] is row["absolute_change_pp"] is row["reversals"] is None


def test_never_mix_distinct_calls_or_count_a_duplicate_as_an_update(tmp_path):
    ws = FinancialIntelligenceWorkspace(tmp_path)
    first = admit(ws, declaration(), A)
    assert admit(ws, declaration(), B) == first
    admit(ws, declaration("1% to 12%"), B, source="other")
    second = admit(ws, declaration("9% to 10%"), C)
    report = history(ws, second, C)
    assert [r["document_id"] for r in report["revisions"]] == [first, second]
    assert report["rows"][0]["reversals"] == 0 and report["publication_state"] == "UNKNOWN"
    with sqlite3.connect(ws.corpus.path) as db:
        db.execute("UPDATE documents SET known_ns=0 WHERE id=?", (first,))
    with pytest.raises(ValueError):
        history(ws, second, D)
