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

    def test_revision_audit_compares_only_matched_sources_and_preserves_old_evidence(self):
        def save(document, at, **changes):
            payload = dict(operation="dependency-paths", document_ids=[document], as_of=at,
                           focus="NYSE:C", direction="UPSTREAM", max_hops=4)
            return self.workspace.run({**payload, **changes}).to_dict()["data"]["record_id"]

        first = self.admit("NYSE:A supplies NYSE:B.\nNYSE:B supplies NYSE:C.\nNYSE:D supplies NYSE:C.")
        base = save(first, EARLY)
        later = self.admit("NYSE:A supplies NYSE:B.\nNYSE:B does not supply NYSE:C.\nNYSE:E supplies NYSE:C.", LATE)
        update = save(later, LATE)
        query = {"operation": "dependency-changes", "base_record_id": base, "comparison_record_id": update}
        report = self.workspace.run(query).to_dict()["data"]
        self.assertEqual(report["metrics"], {"revised_documents": 1, "wording_changes": 3, "path_changes": 4})
        self.assertEqual([row["change"] for row in report["path_changes"]], ["PATH_LOST"] * 3 + ["NEW_PATH"])
        self.assertEqual(report["path_changes"][0]["before"]["path"], ["NYSE:C", "NYSE:B", "NYSE:A"])
        denial, absent, added = report["wording_changes"]
        self.assertEqual(denial["after"], "DENIED")
        self.assertEqual(denial["before_evidence"][0]["citation"]["document_id"], first)
        self.assertEqual(denial["after_evidence"][0]["citation"]["document_id"], later)
        self.assertEqual(absent["after"], "NOT_MENTIONED")
        self.assertEqual(added["before"], "NOT_MENTIONED")
        self.assertFalse(report["trading_approved"])
        self.assertEqual(report["economic_exposure"], "UNKNOWN")
        third = "2026-11-01T00:00:00.000000003Z"
        different = self.admit("NYSE:A supplies NYSE:C.", third, source="other")
        for wrong in (base, save(later, LATE, max_hops=2), save(different, third), report["record_id"]):
            with self.subTest(wrong), self.assertRaises(ValueError):
                self.workspace.run({**query, "comparison_record_id": wrong})
        self.admit("NYSE:A supplies NYSE:C.", "2026-11-02T00:00:00Z")
        reopened = FinancialIntelligenceWorkspace(self.base)
        replay = {"operation": "research-replay", "record_id": report["record_id"]}
        self.assertEqual(reopened.run(replay).to_dict()["data"]["wording_changes"], report["wording_changes"])
        with sqlite3.connect(reopened.corpus.path) as db:
            db.execute("UPDATE documents SET raw=? WHERE id=?", (b"changed", first))
        with self.assertRaisesRegex(ValueError, "integrity"):
            reopened.run(replay)

    def test_alternatives_only_and_backfilled_disclosures(self):
        a = self.admit("NYSE:A supplies NYSE:B.\nNYSE:B supplies NYSE:D.\nNYSE:C supplies NYSE:D.")
        def path(key, at):
            return self.workspace.run(dict(operation="dependency-paths", document_ids=[key], as_of=at,
                                           focus="NYSE:D", direction="UPSTREAM", max_hops=2)).to_dict()["data"]["record_id"]
        old = path(a, EARLY)
        future = path(a, LATE)
        b = self.admit("NYSE:A supplies NYSE:C.\nNYSE:A supplies NYSE:B.\nNYSE:B supplies NYSE:D.\nNYSE:C supplies NYSE:D.", LATE)
        q = dict(operation="dependency-changes", base_record_id=old,
                 comparison_record_id=path(b, "2026-11-02T00:00:00Z"))
        result = self.workspace.run(q).to_dict()["data"]
        self.assertEqual([w["change"] for w in result["path_changes"]], ["ALTERNATIVE_COUNT_CHANGED"])
        with self.assertRaisesRegex(ValueError, "already known"):
            self.workspace.run({**q, "base_record_id": future})

    def test_shock_rebuilds_alternatives_without_counting_opposed_or_removed_paths(self):
        text = ("NYSE:B supplies NYSE:A.\nNYSE:C supplies NYSE:A.\nNYSE:D supplies NYSE:B.\n"
                "NYSE:D supplies NYSE:C.\nNYSE:E supplies NYSE:B.\nNYSE:F supplies NYSE:C.\n"
                "NYSE:E supplies NYSE:F.\nNYSE:G supplies NYSE:B.\nNYSE:G may supply NYSE:C.\n"
                "NYSE:A supplies NYSE:D.")
        doc = self.admit(text)
        paths = self.workspace.run(dict(operation="dependency-paths", document_ids=[doc], as_of=EARLY,
                                        focus="NYSE:A", direction="UPSTREAM", max_hops=3)).to_dict()["data"]
        params = dict(operation="dependency-stress", path_record_id=paths["record_id"], removed_mentions=["NYSE:B"])
        result = self.workspace.run(params).to_dict()["data"]
        effects = {r["mention"]: r for r in result["effects"]}
        self.assertEqual(effects["NYSE:D"]["effect"], "FEWER_SHORTEST_PATHS")
        self.assertEqual(effects["NYSE:D"]["after"]["path"], ["NYSE:A", "NYSE:C", "NYSE:D"])
        self.assertEqual(effects["NYSE:E"]["effect"], "LONGER_PATH")
        self.assertEqual(effects["NYSE:E"]["after"]["hops"], 3)
        self.assertEqual(effects["NYSE:G"]["effect"], "NO_PATH_WITHIN_BOUND")
        self.assertEqual(result["metrics"]["indirect_losses"], 1)
        self.assertFalse(result["trading_approved"])
        self.assertEqual(result["financial_impact"], "UNKNOWN")
        self.assertNotIn("NYSE:A", effects)
        for edge in effects["NYSE:E"]["after"]["claim_indices"]:
            c = result["rows"][edge]["evidence"][0]["citation"]
            self.assertEqual(hashlib.sha256(text.encode()[c["source_start"]:c["source_end"]]).hexdigest(), c["excerpt_sha256"])
        self.admit("NYSE:B does not supply NYSE:A.", LATE)
        restored = FinancialIntelligenceWorkspace(self.base).run({"operation": "research-replay",
                                                                "record_id": result["record_id"]}).to_dict()["data"]
        self.assertEqual(restored["record_id"], result["record_id"])
        self.assertEqual(restored["effects"], result["effects"])
        joint = self.workspace.run({**params, "removed_mentions": ["NYSE:C", "NYSE:B"]}).to_dict()
        self.assertEqual(joint["data"]["metrics"]["reachable_after"], 0)
        self.assertEqual(joint, self.workspace.run({**params, "removed_mentions": ["NYSE:B", "NYSE:C"]}).to_dict())
        for bad in ([], "NYSE:B", ["NYSE:B"]*2, ["NYSE:A"], ["NYSE:X"], [{}], ["NYSE:B"]*5):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.workspace.run({**params, "removed_mentions": bad})
        with self.assertRaisesRegex(ValueError, "saved dependency"):
            self.workspace.run({**params, "path_record_id": result["record_id"]})
