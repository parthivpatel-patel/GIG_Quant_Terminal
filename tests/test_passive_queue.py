"""Event-clock FIFO sensitivities with authored observations."""
import tempfile
import unittest
from pathlib import Path

from gig.service.microstructure_workspace import MicrostructureWorkspace
from test_persisted_microstructure import microstructure_fixture, microstructure_request, stamp


class PassiveQueueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = MicrostructureWorkspace(self.root)
        self.fixture = microstructure_fixture()
        self.events = self.fixture["events"]
        self.request = microstructure_request(passive_side="BUY", proposed_quantity=5)

    def report(self, **changes):
        self.workspace.ingest(self.fixture)
        return self.workspace.run({**self.request, **changes}).to_dict()["data"]

    def test_priority_partition_restart_later_correction_and_level_exit(self):
        self.events[5].update(price=99, size=13)
        doc = self.report()
        queue = doc["passive_queue"]
        self.assertEqual(queue["stop"], "LEVEL_EXIT")
        self.assertEqual(queue["matched_print_units"], 13)
        self.assertEqual([(r["modeled_units"], r["remaining_ahead"]) for r in queue["scenarios"]],
                         [(5, 0), (3, 0), (0, 7)])
        self.assertEqual(queue["scenarios"][0]["completion_at"], stamp(.5))
        self.assertIsNone(queue["scenarios"][1]["completion_at"])
        self.assertIsNone(queue["execution_probability"])
        self.assertFalse(queue["trading_approved"])
        self.workspace.ingest({**self.fixture, "events": [
            {**self.events[5], "knowledge_at": stamp(6), "size": 20},
            {**self.events[0], "knowledge_at": stamp(6), "bid_size": 1}]})
        self.assertEqual(self.report(as_of=stamp(8))["passive_queue"], queue)
        restored = MicrostructureWorkspace(self.root).replay({"report_id": doc["report_id"]}).to_dict()
        self.assertEqual(restored["data"], doc)

    def test_sells_and_size_reductions_do_not_consume_queue(self):
        self.events[1].update(ask=101, bid=99, ask_size=1)
        self.events[5].update(size=11)
        self.events[6].update(price=101, size=14)
        queue = self.report(passive_side="SELL", end=stamp(1.5))["passive_queue"]
        self.assertEqual(queue["stop"], "END_OF_WINDOW")
        self.assertEqual(queue["matched_print_units"], 25)
        self.assertEqual(queue["scenarios"][1]["completion_known_at"], stamp(1.5))
        self.assertEqual(queue["scenarios"][2]["remaining_ahead"], 15)
        self.assertEqual(len(queue["print_evidence"]), 2)

    def test_arrival_knowledge_and_staleness_boundaries(self):
        self.events[0]["knowledge_at"] = stamp(.1)
        self.assertEqual(self.report()["passive_queue"]["stop"], "NO_ARRIVAL_QUOTE")
        queue = self.report(start=stamp(.25), max_quote_age_ns=249999999)["passive_queue"]
        self.assertEqual(queue["stop"], "STALE_ARRIVAL")
        queue = self.report(start=stamp(.25), max_quote_age_ns=250000000)["passive_queue"]
        self.assertEqual(queue["stop"], "STALE_BOOK")
        self.assertEqual(queue["state"], "PARTIAL")
        self.assertEqual(queue["print_evidence"], [])

    def test_no_reordering_or_fractional_print_imputation(self):
        self.events[5]["knowledge_at"] = stamp(1.2)
        self.assertEqual(self.report()["passive_queue"]["stop"], "OUT_OF_ORDER_DELIVERY")
        queue = self.report(passive_side="SELL")["passive_queue"]
        self.assertEqual(queue["stop"], "OUT_OF_ORDER_DELIVERY")
        self.assertEqual(queue["print_evidence"], [])

    def test_fractional_print_ends_prefix(self):
        self.events[5]["size"] = .75
        queue = self.report(passive_side="SELL")["passive_queue"]
        self.assertEqual(queue["stop"], "FRACTIONAL_PRINT")
        self.assertEqual(queue["print_evidence"], [])

    def test_synthetic_only(self):
        for invalid in ({"classification": "HISTORICAL"}, {"passive_side": None}, {"proposed_quantity": .5}, {"lag_ns": 1}):
            with self.subTest(invalid), self.assertRaises(ValueError):
                self.workspace.run({**self.request, **invalid})
