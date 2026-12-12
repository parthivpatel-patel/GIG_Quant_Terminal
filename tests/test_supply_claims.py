"""Source wording and original-byte evidence, never verified commercial links."""
import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

from gig.service.financial_workspace import FinancialIntelligenceWorkspace

EARLY = "2026-11-01T00:00:00.000000001Z"
LATE = "2026-11-01T00:00:00.000000002Z"


class SupplyClaimsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.workspace = FinancialIntelligenceWorkspace(self.base)

    def admit(self, text, at=EARLY, kind="text", source="supplier"):
        self.workspace.corpus.clock = lambda: at
        return self.workspace.run({"operation": "admit-html" if kind == "html" else "admit-authored",
                                   "title": "Authored statements", "license": "GIG-AUTHORED",
                                   "source_id": source, kind: text}).to_dict()["data"]["document_id"]

    def claims(self, ids, at=EARLY):
        return self.workspace.run({"operation": "supply-claims", "document_ids": ids, "as_of": at}).to_dict()["data"]

    def test_direction_contradictions_and_original_utf8_offsets(self):
        text = "Résumé\nNASDAQ: XYZ.A buys from NYSE:ABC.\nNYSE:XYZ may supply NASDAQ:ABC."
        html = "<p>Café</p><p><b>NYSE:ABC</b> does not supply NASDAQ:XYZ.A.</p>"
        first = self.admit(text)
        second = self.admit(html, LATE, "html", "buyer")
        with self.assertRaises(ValueError):
            self.claims([first, second])
        result = self.claims([first, second], LATE)
        self.assertEqual(self.claims([second, first], LATE), result)
        self.assertEqual(result["metrics"]["conflicting_pairs"], 1)
        row = result["rows"][0]
        self.assertEqual((row["supplier_mention"], row["customer_mention"]), ("NYSE:ABC", "NASDAQ:XYZ.A"))
        self.assertEqual(row["wording_state"], "CONFLICTING")
        self.assertEqual(row["relationship_truth"], "UNKNOWN")
        self.assertEqual(result["rows"][1]["wording_state"], "POSSIBLE")
        self.assertFalse(result["trading_approved"])
        for evidence in row["evidence"]:
            citation = evidence["citation"]
            raw = {first: text, second: html}[citation["document_id"]].encode()
            excerpt = raw[citation["source_start"]:citation["source_end"]]
            self.assertEqual(hashlib.sha256(excerpt).hexdigest(), citation["excerpt_sha256"])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), citation["raw_sha256"])

    def test_superseded_sources_cannot_be_counted_twice_and_early_replay_survives(self):
        first = self.admit("NYSE:ABC supplies NASDAQ:XYZ.")
        result = self.claims([first])
        open_cutoff = self.claims([first], LATE)
        second = self.admit("NASDAQ:XYZ does not buy from NYSE:ABC.", LATE)
        self.assertEqual(self.claims([second], LATE)["rows"][0]["wording_state"], "DENIED")
        for ids in ([first, first], [first, second], [first], [], [{}]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                self.claims(ids, LATE)
        reopened = FinancialIntelligenceWorkspace(self.base)
        pinned = reopened.run({"operation": "research-replay", "record_id": open_cutoff["record_id"]}).to_dict()
        self.assertEqual(pinned["data"]["rows"], open_cutoff["rows"])
        request = {"operation": "research-replay", "record_id": result["record_id"]}
        self.assertEqual(reopened.run(request).to_dict()["data"]["rows"], result["rows"])
        with sqlite3.connect(reopened.corpus.path) as db:
            db.execute("UPDATE documents SET raw=? WHERE id=?", (b"changed", first))
        with self.assertRaisesRegex(ValueError, "integrity"):
            reopened.run(request)

    def test_ambiguous_syntax_never_becomes_a_directed_edge(self):
        first = self.admit("\n".join(["NYSE:A and NYSE:B", "If NYSE:A supplies NYSE:B.",
                                      "NYSE:A supplies NYSE:B?", "NYSE:A supplies NYSE:A.",
                                      "NYSE:A supplies NYSE:B.A.B", "NYSE:A supplies NYSE:B but denies it."]))
        result = self.claims([first])
        self.assertEqual((result["claim_state"], result["rows"]), ("NO_SUPPORTED_DECLARATIONS", []))
        many = self.admit("NYSE:A supplies NYSE:B.\n"*65, LATE)
        with self.assertRaisesRegex(ValueError, "64"):
            self.claims([many], LATE)

    def test_path_direction_shortest_alternatives_and_opposed_wording(self):
        first = self.admit("NYSE:A supplies NYSE:B.\nNYSE:A supplies NYSE:C.\nNYSE:B supplies NYSE:D.")
        second = self.admit("NYSE:D buys from NYSE:C.\nNYSE:D supplies NYSE:A.\n"
                            "NYSE:E supplies NYSE:A.\nNYSE:E does not supply NYSE:A.\n"
                            "NYSE:F may supply NYSE:A.", LATE, source="second")
        request = dict(operation="dependency-paths", as_of=LATE, focus="NYSE:D", direction="UPSTREAM",
                       document_ids=[second, first], max_hops=4)
        report = self.workspace.run(request).to_dict()["data"]
        self.assertEqual([w["mention"] for w in report["witnesses"]], ["NYSE:B", "NYSE:C", "NYSE:A"])
        witness = report["witnesses"][-1]
        self.assertEqual(witness["shortest_path_count"], 2)
        self.assertEqual(witness["path"], ["NYSE:D", "NYSE:B", "NYSE:A"])
        self.assertEqual(witness["latest_cited_knowledge"], EARLY.replace("Z", "+00:00"))
        self.assertEqual(witness["relationship_truth"], "UNKNOWN")
        self.assertEqual([report["rows"][i]["supplier_mention"] for i in witness["claim_indices"]], ["NYSE:B", "NYSE:A"])
        self.assertEqual(report["metrics"]["excluded_pairs"], 2)
        self.assertFalse(report["trading_approved"])
        direct = self.workspace.run({**request, "direction": "DOWNSTREAM", "max_hops": 1}).to_dict()["data"]
        self.assertEqual([w["mention"] for w in direct["witnesses"]], ["NYSE:A"])
        self.assertEqual(direct["witnesses"][0]["latest_cited_knowledge"], LATE.replace("Z", "+00:00"))
        self.assertEqual(self.workspace.run({**request, "focus": "NYSE:VOID"}).to_dict()["data"]["path_state"],
                         "NO_UNOPPOSED_PATH")
        for change in ({"as_of": EARLY}, {"focus": "D"}, {"direction": "BOTH"}, {"max_hops": 5}, {"max_hops": True}):
            with self.subTest(change), self.assertRaises(ValueError):
                self.workspace.run({**request, **change})
        reopened = FinancialIntelligenceWorkspace(self.base)
        replay = {"operation": "research-replay", "record_id": report["record_id"]}
        self.assertEqual(reopened.run(replay).to_dict()["data"]["witnesses"], report["witnesses"])
        with sqlite3.connect(reopened.corpus.path) as db:
            db.execute("UPDATE documents SET raw=? WHERE id=?", (b"changed", second))
        with self.assertRaisesRegex(ValueError, "integrity"):
            reopened.run(replay)
