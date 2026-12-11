"""Source bytes, page-level retrieval, budgets, admission rollback and deterministic replay."""
from __future__ import annotations

import base64
import hashlib
import io
import subprocess
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

from gig.financial_intelligence.citations import verify_citation
from gig.financial_intelligence.pdf_text import pdf_document
from gig.service.financial_workspace import FinancialIntelligenceWorkspace

FIXTURE = Path(__file__).parent / "fixtures/financial/authored-two-page.pdf"
KNOWN = "2026-12-01T00:00:00Z"


def payload(raw):
    return {"source_id": "authored-december", "title": "Authored financial document", "license": "GIG-AUTHORED",
            "pdf_base64": base64.b64encode(raw).decode("ascii")}


class FinancialPDFTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workspace = FinancialIntelligenceWorkspace(self.root)
        self.workspace.corpus.clock = lambda: KNOWN
        self.raw = FIXTURE.read_bytes()

    def test_actual_page_evidence_round_trips_through_search_and_restart(self):
        request = {"operation": "admit-pdf", **payload(self.raw)}
        receipt = self.workspace.run(request).to_dict()
        self.assertEqual(self.workspace.run(request).to_dict(), receipt)
        metadata = receipt["data"]["metadata"]
        self.assertEqual(metadata["classification"], "SYNTHETIC")
        self.assertEqual(metadata["page_count"], 2)
        self.assertEqual(metadata["extractor"], "pypdf")
        self.assertEqual(metadata["raw_sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(self.workspace.corpus.document(metadata["document_id"])["passages"][0]["page_number"], 1)
        self.assertIsNone(self.workspace.corpus.search("revenue", "2026-11-30T23:59:59Z"))
        saved = self.workspace.corpus.search("revenue", KNOWN, limit=1, answer=True)
        selected, = saved["rows"]
        self.assertEqual(saved["answer"], "Revenue USD 72 million (authored).")
        reopened = FinancialIntelligenceWorkspace(self.root).corpus
        proof = verify_citation(reopened, saved["snapshot_id"], selected["passage_id"])
        original = self.raw[proof["source_start"]:proof["source_end"]]
        self.assertEqual(original.decode("ascii"), proof["source_excerpt"])
        self.assertEqual(hashlib.sha256(original).hexdigest(), proof["quoted_bytes_sha256"])
        self.assertEqual(proof["page_number"], 2)
        self.assertEqual(proof["citation_range"], "ORIGINAL_PDF_PAGE_CONTENT_STREAM")
        self.assertFalse(proof["direct_text_byte_match"])
        self.assertEqual(proof["content_truth_state"], "UNKNOWN")
        self.assertFalse(proof["trading_approved"])
        self.assertIsNone(proof["publication_time"])
        self.assertEqual(reopened.replay(saved["snapshot_id"]), saved)

    def test_blank_unrecognized_filter_encrypted_and_partial_documents_fail_before_admission(self):
        for kind in ("blank", "unsupported-filter", "oversize-page", "encrypted"):
            writer = PdfWriter()
            writer.add_page(PdfReader(io.BytesIO(self.raw)).pages[0])
            if kind == "blank":
                writer.add_blank_page(width=612, height=792)
            elif kind == "unsupported-filter":
                writer.pages[0]["/Contents"][NameObject("/Filter")] = NameObject("/RunLengthDecode")
            elif kind == "oversize-page":
                writer.pages[0]["/Contents"].set_data(b"q Q "*2100)
                writer.pages[0].compress_content_streams()
            else:
                writer.encrypt("authored-fixture")
            stream = io.BytesIO()
            writer.write(stream)
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                self.workspace.run({"operation": "admit-pdf", **payload(stream.getvalue())})
        for extra in ({"pdf_base64": "!?"}, {"license": "UNKNOWN"}, {"source_id": "../doc"}, {"source_url": "https://example.invalid"},
                      {"pdf_base64": "A"*65540}):
            with self.subTest(fields=tuple(extra)), self.assertRaises(ValueError):
                self.workspace.run({"operation": "admit-pdf", **payload(self.raw), **extra})
        self.assertFalse(self.workspace.corpus.path.exists())

    def test_flate_and_ascii85_original_compressed_bytes_match_independent_ranges(self):
        writer = PdfWriter()
        writer.add_page(PdfReader(io.BytesIO(self.raw)).pages[1])
        writer.pages[0].compress_content_streams()
        buffer = io.BytesIO()
        writer.write(buffer)
        fixtures = ((buffer.getvalue(), ["/FlateDecode"], "revenue"),
                    (FIXTURE.with_name("authored-compressed.pdf").read_bytes(), ["/ASCII85Decode", "/FlateDecode"], "operating"))
        for index, (raw, filters, query) in enumerate(fixtures):
            corpus = FinancialIntelligenceWorkspace(self.root / str(index)).corpus
            corpus.clock = lambda: KNOWN
            metadata = corpus.admit(*pdf_document(payload(raw)))
            search = corpus.search(query, KNOWN)
            selected, = search["rows"]
            audit = verify_citation(corpus, search["snapshot_id"], selected["passage_id"])
            original = raw[audit["source_start"]:audit["source_end"]]
            self.assertEqual(base64.b64decode(audit["source_excerpt"], validate=True), original)
            self.assertEqual(audit["source_excerpt_encoding"], "BASE64")
            self.assertEqual(audit["content_filters"], filters)
            self.assertEqual(audit["quoted_bytes_sha256"], hashlib.sha256(original).hexdigest())
            self.assertEqual(audit["quoted_byte_length"], len(original))
            self.assertFalse(audit["direct_text_byte_match"])
            self.assertEqual(audit["page_number"], 1)
            self.assertEqual(metadata["raw_sha256"], hashlib.sha256(raw).hexdigest())
            reopened = FinancialIntelligenceWorkspace(self.root / str(index)).corpus
            self.assertEqual(verify_citation(reopened, search["snapshot_id"], selected["passage_id"]), audit)

    def test_bounded_parallel_reads_and_timeout_recovery(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            documents = list(pool.map(pdf_document, [payload(self.raw)]*2))
        self.assertEqual(documents[0], documents[1])
        with patch("gig.financial_intelligence.pdf_text._slots", threading.BoundedSemaphore(0)), self.assertRaisesRegex(ValueError, "capacity"):
            pdf_document(payload(self.raw))
        with (patch("gig.financial_intelligence.pdf_text.subprocess.run", side_effect=subprocess.TimeoutExpired("reader", 6)),
              self.assertRaisesRegex(ValueError, "resource budget")):
            self.workspace.run({"operation": "admit-pdf", **payload(self.raw)})
        self.assertFalse(self.workspace.corpus.path.exists())
        self.assertEqual(pdf_document(payload(self.raw)), documents[0])
