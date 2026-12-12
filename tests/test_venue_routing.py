"""Only authored displayed books can be used for offline venue allocation."""
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from gig.service.microstructure_workspace import MicrostructureWorkspace

TIME = "2026-11-01T00:00:00.000000001Z"
LATE = "2026-11-01T00:00:00.000000003Z"


class VenueRoutingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.workspace = MicrostructureWorkspace(self.root)
        self.request = dict(operation="route", instrument_id="SYN101", feed="AUTHORED", side="BUY", quantity=12,
                            limit_usd="102", as_of=TIME, max_quote_age_ns=2,
                            venues=[dict(source="a", fee_usd_per_unit="0.020"), dict(source="b", fee_usd_per_unit="0.001")])

    def book(self, source, *, knowledge=TIME, classification="SYNTHETIC", **changes):
        quote = dict(kind="QUOTE", event_id="top", event_at=TIME, sequence=1, knowledge_at=knowledge,
                     acquired_at=knowledge, bid=99, ask=100, bid_size=5, ask_size=10)
        self.workspace.ingest(dict(source=source, instrument_id="SYN101", feed="AUTHORED", currency="USD",
                                   classification=classification, events=[{**quote, **changes}]))

    def route(self, **changes):
        return self.workspace.run({**self.request, **changes}).to_dict()["data"]

    def test_fee_reversal_partial_size_and_cash_conservation(self):
        self.book("a")
        self.book("b", ask=100.01, ask_size=8)
        plan = self.route()
        self.assertEqual([(v["source"], v["proposed_units"]) for v in plan["venues"]], [("b", 8), ("a", 4)])
        self.assertEqual(Decimal(plan["metrics"]["modeled_cash_change_usd"]), Decimal("-1200.168"))
        self.assertIsNone(plan["fill_probability"])
        self.assertFalse(plan["trading_approved"])
        self.assertEqual(plan["orders_submitted"], 0)
        self.assertEqual(plan, self.route(venues=self.request["venues"][::-1]))
        limited = self.route(limit_usd="100.011")
        self.assertEqual(limited["route_state"], "PARTIAL")
        self.assertEqual(limited["metrics"]["unallocated_units"], 4)
        self.assertEqual(limited["venues"][1]["status"], "OUTSIDE_ALL_IN_LIMIT")
        sell = self.route(side="SELL", limit_usd="98.98")
        self.assertEqual(sell["metrics"]["unallocated_units"], 2)
        self.assertEqual(Decimal(sell["metrics"]["modeled_cash_change_usd"]), Decimal("989.895"))
        self.assertEqual(self.route(side="SELL", limit_usd="99")["route_state"], "UNAVAILABLE")

    def test_as_of_revision_freshness_and_restart(self):
        self.book("a")
        self.assertIsNone(self.route())
        self.book("b", ask=101)
        plan = self.route()
        self.book("b", knowledge=LATE, ask=99.5)
        self.workspace = MicrostructureWorkspace(self.root)
        self.assertEqual(self.route(), plan)
        self.assertEqual(self.workspace.replay({"report_id": plan["report_id"]}).to_dict()["data"], plan)
        later = self.route(as_of=LATE)
        self.assertEqual(later["venues"][0]["source"], "b")
        self.assertNotEqual(later["report_id"], plan["report_id"])
        stale = self.route(as_of=LATE, max_quote_age_ns=1)
        self.assertEqual(stale["route_state"], "UNAVAILABLE")
        self.assertTrue(all(row["status"] == "STALE" for row in stale["venues"]))
        self.assertEqual(stale["metrics"]["unallocated_units"], 12)

    def test_reject_incompatible_depth_or_assumptions(self):
        self.book("a", ask_size=0)
        self.book("b", ask_size=1.25)
        for change in ({"side": "SHORT"}, {"venues": self.request["venues"][:1]*2}, {"limit_usd": "NaN"},
                       {"quantity": True}, {"max_quote_age_ns": -1}, {"submit": True}, {}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.route(**change)
        self.book("b", knowledge=LATE, ask_size=0)
        self.assertEqual(self.route(as_of=LATE)["route_state"], "UNAVAILABLE")
        self.assertIsNone(self.route(feed="ANOTHER"))

    def test_exhaustive_small_integer_cost_and_proceeds_reference(self):
        self.book("a", bid=99.01, ask=100, ask_size=4, bid_size=4)
        self.book("b", bid=99, ask=100.01, ask_size=6, bid_size=6)
        for side, limit in [("BUY", "101"), ("SELL", "98")]:
            # Integer mills, independent of the simulator's decimal and sorting logic.
            first, second = (-100020, -100011) if side == "BUY" else (98990, 98999)
            for demand in range(1, 13):
                with self.subTest(side=side, demand=demand):
                    choices = [(a+b, a*first+b*second) for a in range(5) for b in range(7) if a+b <= demand]
                    units, cash_mills = max(choices)
                    result = self.route(side=side, limit_usd=limit, quantity=demand)
                    self.assertEqual(result["metrics"]["proposed_units"], units)
                    self.assertEqual(Decimal(result["metrics"]["modeled_cash_change_usd"])*1000, cash_mills)

    def test_observed_claim_cannot_supply_a_missing_simulated_book(self):
        self.book("a")
        self.book("b", classification="HISTORICAL")
        self.assertIsNone(self.route())

    def test_outage_charges_only_comparable_units_and_replays_original_books(self):
        self.book("a", ask_size=10, bid_size=10)
        self.book("b", ask_size=8, bid_size=8)
        policy = {"retained_depth_bps": 7500, "parent_cap_per_venue_bps": 6000}
        for side, limit in (("BUY", "102"), ("SELL", "98")):
            route = self.route(side=side, limit_usd=limit, stress=policy)
            stress = route["stress"]
            self.assertEqual(stress["venue_cap_units"], 7)
            self.assertEqual(stress["worst_proposed_units"], 6)
            base = stress["all_venues"]
            self.assertEqual([leg["units"] for leg in base["legs"]], [6, 6])
            self.assertEqual(Decimal(base["matched_disadvantage_usd"]), Decimal("0.038"))
            outages = {r["unavailable_source"]: r for r in stress["outages"]}
            self.assertEqual(Decimal(outages["b"]["matched_disadvantage_usd"]), Decimal("0.133"))
            self.assertEqual(Decimal(outages["a"]["matched_disadvantage_usd"]), 0)
            for missing, row in outages.items():
                self.assertEqual(row["residual_units"] + row["proposed_units"], 12)
                self.assertNotIn(missing, [leg["source"] for leg in row["legs"]])
                self.assertIsNone(row["unmatched_opportunity_cost_usd"])
            self.assertEqual(stress["orders_submitted"], 0)
        self.book("a", knowledge=LATE, bid=97)
        replayed = MicrostructureWorkspace(self.root).replay({"report_id": route["report_id"]}).to_dict()
        self.assertEqual(replayed["data"], route)
        self.assertFalse((self.root / "execution-engine/oms.sqlite").exists())

    def test_no_matched_quantity_has_unknown_cost_and_no_synthetic_fallback(self):
        self.book("a")
        self.book("b")
        policy = {"retained_depth_bps": 1, "parent_cap_per_venue_bps": 10000}
        stress = self.route(stress=policy)["stress"]
        self.assertEqual(stress["worst_proposed_units"], 0)
        self.assertIsNone(stress["all_venues"]["matched_disadvantage_usd"])
        stale = self.route(as_of=LATE, max_quote_age_ns=1, stress=policy)["stress"]
        self.assertEqual(stale["outages"], [])
        self.assertIsNone(stale["worst_proposed_units"])
        for invalid in (True, "100", 1.0, 10001, -1):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                self.route(stress={**policy, "parent_cap_per_venue_bps": invalid})
        with self.assertRaises(ValueError):
            self.route(stress={**policy, "submit": True})
