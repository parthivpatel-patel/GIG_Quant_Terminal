"""News desk: admit cited text, search, extract an answer, verify a citation, and brief a company."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gig.service.news_desk_workspace import NewsDeskWorkspace

TEXT = "\n".join(["Northwind Synthetic Co", "Item | FY2024", "Revenue | 1,125", "Net income | 80", "In millions of USD"])


class NewsDeskTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.desk = NewsDeskWorkspace(Path(scratch.name))

    def call(self, operation, **fields):
        found = self.desk.run({"operation": operation, **fields}).to_dict()
        self.assertEqual(found["state"], "AVAILABLE", operation)
        self.assertFalse(found["data"]["trading_approved"])
        return found["data"]

    def test_an_empty_desk_lists_no_documents(self):
        self.assertEqual(self.call("list")["documents"], [])

    def test_authored_text_can_be_searched_answered_and_checked(self):
        saved = self.call("admit", source_id="northwind", title="Northwind note", text=TEXT)
        self.assertIsNone(saved["refused"])
        listed = self.call("list")
        self.assertEqual(listed["documents"][0]["document_id"], saved["document"]["document_id"])
        found = self.call("search", query="Revenue", answer=True)
        self.assertIsNone(found["refused"])
        self.assertTrue(found["rows"])
        self.assertIn("Revenue", found["answer"])
        checked = self.call("verify", snapshot_id=found["snapshot_id"], passage_id=found["rows"][0]["passage_id"])
        self.assertIsNone(checked["refused"])
        self.assertEqual(checked["verified"]["content_truth_state"], "UNKNOWN")
        brief = self.call("brief", company="Northwind Synthetic Co", document_ids=[saved["document"]["document_id"]])
        self.assertIsNone(brief["refused"])
        self.assertEqual(brief["brief"]["brief_state"], "AVAILABLE")
        self.assertTrue(any(row["metric"] == "revenue" for row in brief["brief"]["history"]))

    def test_a_refused_document_and_an_empty_search_are_returned_as_data(self):
        refused = self.call("admit", source_id="bad id", title="Note", text="Revenue rose.")
        self.assertIsNone(refused["document"])
        self.assertTrue(refused["refused"])
        empty = self.call("search", query="Revenue")
        self.assertTrue(empty["refused"])
        self.assertEqual(empty["rows"], [])
        missing = self.call("verify", snapshot_id="0"*64, passage_id="1"*64)
        self.assertTrue(missing["refused"])
