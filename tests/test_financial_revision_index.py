"""An inconsistent index must not resurrect old evidence or redirect idempotent admission."""
import sqlite3

import pytest

from gig.financial_intelligence.reference import treasury_document
from gig.financial_intelligence.store import FinancialCorpus
from test_financial_intelligence import T0, T1, authored


@pytest.mark.parametrize("column,value", [
    ("known_ns", 1900000000000000000), ("known_ns", 1),
    ("logical_id", "0"*64), ("revision_key", "1"*64),
])
def test_changed_revision_index_rejects_retrieval_and_new_writes(tmp_path, column, value):
    corpus = FinancialCorpus(tmp_path, clock=lambda: T0)
    first = corpus.admit_authored(authored("Revenue grew."))
    corpus.clock = lambda: T1
    second = corpus.admit_authored(authored("Revenue fell."))
    assert corpus.search("Revenue", T0)["corpus_document_ids"] == [first["document_id"]]
    saved = corpus.search("Revenue", T1)
    assert saved["corpus_document_ids"] == [second["document_id"]]
    with sqlite3.connect(corpus.path) as db:
        db.execute(f"UPDATE documents SET {column}=? WHERE id=?", (value, second["document_id"]))
    restarted = FinancialCorpus(tmp_path, clock=lambda: "2026-11-14T00:00:00Z")
    for action in (lambda: restarted.search("Revenue", T1), lambda: restarted.replay(saved["snapshot_id"]),
                   lambda: restarted.admit_authored(authored("Another report.")),
                   lambda: restarted.admit_authored(authored("Revenue fell."))):
        with pytest.raises(ValueError, match="revision index"):
            action()
    with sqlite3.connect(corpus.path) as db:
        assert db.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 2


def test_no_reserved_metadata_before_persistence(tmp_path):
    corpus = FinancialCorpus(tmp_path, clock=lambda: T1)
    raw, metadata, passages = treasury_document()
    for key in ("known_at", "normalizer", "passage_hashes", "document_id"):
        with pytest.raises(ValueError, match="reserved"):
            corpus.admit(raw, {**metadata, key: T0}, passages)
    assert not corpus.path.exists()
