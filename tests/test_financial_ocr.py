"""Local OCR, image provenance, temporal visibility and failure-before-admission."""
from __future__ import annotations

import base64
import hashlib
import struct
import tempfile
import unittest
import zlib
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from gig.financial_intelligence.ocr import WEIGHTS, _dimensions, _lines
from gig.service.financial_workspace import FinancialIntelligenceWorkspace

FIXTURE = Path(__file__).parent/"fixtures/financial/authored-revenue-scan.png"
KNOWN = "2026-12-02T00:00:00Z"


class FinancialOCRTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.workspace = FinancialIntelligenceWorkspace(self.base)
        self.workspace.corpus.clock = lambda: KNOWN
        self.raw = FIXTURE.read_bytes()
        self.payload = {"operation": "admit-scan", "source_id": "authored-raster", "title": "Authored financial scan",
                        "license": "GIG-AUTHORED", "png_base64": base64.b64encode(self.raw).decode("ascii")}

    def test_local_cpu_ocr_model_boxes_hash_and_replay(self):
        receipt = self.workspace.run(self.payload).to_dict()
        self.assertEqual(receipt, self.workspace.run(self.payload).to_dict())
        metadata = receipt["data"]["metadata"]
        self.assertTrue(metadata["extractor"].startswith("tesseract 5."))
        self.assertEqual(metadata["traineddata_sha256"], hashlib.sha256(WEIGHTS.read_bytes()).hexdigest())
        self.assertIsNone(self.workspace.corpus.search("Revenue", "2026-12-01T23:59:59Z"))
        saved = self.workspace.run({"operation": "answer", "query": "revenue", "as_of": KNOWN}).to_dict()["data"]
        self.assertIn("Revenue USD 72 million", saved["answer"])
        audit = {"operation": "verify-citation", "snapshot_id": saved["snapshot_id"], "passage_id": saved["rows"][0]["passage_id"]}
        proof = self.workspace.run(audit).to_dict()
        data = proof["data"]
        self.assertEqual(base64.b64decode(data["source_excerpt"], validate=True), self.raw)
        self.assertEqual((data["source_start"], data["source_end"]), (0, len(self.raw)))
        self.assertEqual(data["quoted_bytes_sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertFalse(data["direct_text_byte_match"])
        self.assertFalse(data["ocr_verified_by_human"])
        line, = [line for line in data["ocr_lines"] if "Revenue" in line["text"]]
        self.assertTrue(15 <= line["left"] < line["right"] <= 500)
        self.assertTrue(80 <= line["top"] < line["bottom"] <= 145)
        self.assertTrue(0 <= Decimal(line["min_engine_word_score"]) <= 100)
        self.assertTrue(data["citation_range"] == "COMPLETE_ORIGINAL_PNG" and not data["trading_approved"])
        with patch("gig.financial_intelligence.ocr.BINARY", self.base/"absent"):
            self.assertEqual(FinancialIntelligenceWorkspace(self.base).run(audit).to_dict(), proof)

    def test_missing_engine_and_invalid_inputs_create_no_financial_records(self):
        with patch("gig.financial_intelligence.ocr.WEIGHTS", self.base/"absent"):
            result = self.workspace.run(self.payload).to_dict()
            self.assertEqual((result["state"], result["data"]), ("UNAVAILABLE", None))
        for extra in ({"png_base64": "!?"}, {"png_base64": self.payload["png_base64"]+"AAAA"}, {"license": "UNKNOWN"}, {"traineddata": "remote"}):
            with self.subTest(key=tuple(extra)), self.assertRaises(ValueError):
                self.workspace.run({**self.payload, **extra})
        self.assertFalse(self.workspace.corpus.path.exists())

    def test_bounds_apply_before_ocr_and_to_returned_pixel_coordinates(self):
        for width, height in ((2001, 1), (1600, 1000)):
            content = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
            raw = self.raw[:16]+content+struct.pack(">I", zlib.crc32(b"IHDR"+content))+self.raw[33:]
            with self.assertRaises(ValueError):
                _dimensions(raw)
        with self.assertRaises(ValueError):
            _dimensions(self.raw[:-1])
        for score, left in (("NaN", "1"), ("100", "-1"), ("101", "0")):
            tsv = "level\tpage_num\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            with self.assertRaises(ValueError):
                _lines(tsv+f"5\t1\t1\t1\t1\t{left}\t1\t5\t5\t{score}\tRevenue", 10, 10)
