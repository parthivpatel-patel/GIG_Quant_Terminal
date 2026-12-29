"""Saved books: revisions, checks from stored bars, replay, the scheduled check and the catalog of stored data."""
from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from gig.data.ingestion import PointInTimeStore, UniverseStore
from gig.data.validated import admit_bars
from gig.research.persisted_data import stored_catalog
from gig.service.book_risk_workspace import BookRiskWorkspace, main
from gig.service.calculator_figures import WORKFLOW_FIGURES
from gig.service.cycle_services import CycleServices
from gig.service.workspace import TerminalWorkspace

SOURCE, NAMES = "authored-books", [f"US:B{i}" for i in range(5)]
BEGIN = datetime(2024, 1, 2, 21, tzinfo=UTC)


def stamp(day):
    return (BEGIN+timedelta(days=day)).isoformat()


def closes(days, seed=5):
    rng = np.random.default_rng(seed)
    return 80*np.exp(np.cumsum(rng.normal(0, .008, (days, 1))+rng.normal(0, .01, (days, len(NAMES))), axis=0))


class BookRiskWorkspaceTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.prices = closes(420)
        self.admit(0, 300)
        self.desk = BookRiskWorkspace(self.root)
        self.book = {"source": SOURCE, "classification": "SYNTHETIC", "currency": "USD", "adjustment": "RAW", "cash": 100_000.,
                     "holdings": [{"instrument_id": NAMES[0], "shares": 1500}, {"instrument_id": NAMES[3], "shares": -600}, {"instrument_id": NAMES[1], "shares": 900}]}

    def admit(self, first, last, names=NAMES):
        rows = [{"instrument_id": name, "timestamp": stamp(day), "available_at": stamp(day), "volume": 500_000,
                 **dict.fromkeys(("open", "high", "low", "close"), float(self.prices[day, NAMES.index(name)]))} for day in range(first, last) for name in names]
        store = PointInTimeStore(self.root/"bars.sqlite")
        for place in range(0, len(rows), 1000):
            store.ingest(admit_bars(rows[place:place+1000], source=SOURCE, classification="SYNTHETIC", corporate_action_policy="RAW", currency="USD"))

    def call(self, operation, **fields):
        return self.desk.run({"operation": operation, **fields}).to_dict()

    def data(self, operation, **fields):
        found = self.call(operation, **fields)
        self.assertEqual(found["state"], "AVAILABLE")
        self.assertFalse(found["data"]["trading_approved"])
        return found["data"]

    def test_a_check_matches_the_stored_bars_and_ends_where_they_end(self):
        saved = self.data("save", name="Core", book=self.book)
        self.assertEqual((saved["revision"], saved["history"]), (1, []))
        found = self.data("check", name="Core")
        self.assertEqual(found["last_bar"], stamp(299))
        self.assertEqual((found["dates"], found["dates_left_out"], found["later_dates_left_out"]), (299, 0, 0))
        held = {row["instrument_id"]: row["shares"] for row in self.book["holdings"]}
        worth = 100_000+sum(count*self.prices[299, NAMES.index(name)] for name, count in held.items())
        self.assertAlmostEqual(found["book_value"], worth, places=6)
        profit = sum(count*self.prices[299, NAMES.index(name)]*(self.prices[1:300, NAMES.index(name)]/self.prices[:299, NAMES.index(name)]-1) for name, count in held.items())
        history = next(row for row in found["measures"] if row["measure"] == "HISTORY")
        tail = np.sort(-profit)[::-1]
        size = .025*299
        self.assertAlmostEqual(history["expected_shortfall"], float((tail[:7].sum()+(size-7)*tail[7])/size), places=6)
        self.assertEqual(found["verdict"], "NO_LIMITS_GIVEN")
        self.assertEqual({row["name"] for row in found[WORKFLOW_FIGURES[found["operation"]]["rows"]]}, set(held))

    def test_identical_bars_are_recorded_once_and_new_bars_add_a_check(self):
        self.data("save", name="Core", book=self.book)
        self.data("check", name="Core")
        self.assertEqual(len(self.data("check", name="Core")["history"]), 1)
        self.admit(300, 340)
        later = self.data("check", name="Core")
        self.assertEqual([row["last_bar"] for row in later["history"]], [stamp(299), stamp(339)])
        self.assertEqual(self.data("replay", name="Core")["replay_state"], "REPRODUCED_FROM_STORED_BARS")

    def test_a_cutoff_uses_only_bars_known_then(self):
        self.data("save", name="Core", book=self.book)
        self.assertEqual(self.data("check", name="Core", as_of=stamp(250))["last_bar"], stamp(250))

    def test_the_suggested_cut_saved_as_a_revision_is_inside_the_limits(self):
        self.data("save", name="Core", book=self.book)
        loss = self.data("check", name="Core")["expected_shortfall"]
        limited = {**self.book, "settings": {"loss_limit": .5*loss, "max_name": .5, "max_exit_days": 3}}
        self.assertEqual(self.data("save", name="Core", book=limited)["revision"], 2)
        self.assertEqual(self.data("list")["books"][0]["state"], "NOT_CHECKED")
        found = self.data("check", name="Core")
        self.assertEqual(found["verdict"], "OVER_LIMITS")
        self.assertEqual(self.data("list")["over_limits"], 1)
        after = {row["name"]: row["shares_after"] for row in found["cut"]}
        prices = {row["name"]: row["price"] for row in found["by_position"]}
        held = [(row["instrument_id"], row["shares"], after.get(row["instrument_id"], row["shares"])) for row in limited["holdings"]]
        smaller = {**limited, "holdings": [{"instrument_id": name, "shares": new} for name, _, new in held if new],
                   "cash": limited["cash"]+sum((old-new)*prices[name] for name, old, new in held)}
        self.data("save", name="Core", book=smaller)
        self.assertEqual(self.data("check", name="Core")["verdict"], "INSIDE_LIMITS")

    def test_a_single_holding_can_be_measured(self):
        self.data("save", name="One", book={**self.book, "holdings": self.book["holdings"][:1]})
        self.assertEqual(len(self.data("check", name="One")["by_position"]), 1)

    def test_a_name_that_stopped_trading_is_reported_as_old_prices(self):
        self.data("save", name="Core", book=self.book)
        self.admit(300, 310, names=NAMES[1:])
        found = self.data("check", name="Core")
        self.assertEqual((found["last_bar"], found["later_dates_left_out"]), (stamp(299), 10))

    def test_a_book_without_bars_is_unavailable_and_not_saved(self):
        missing = {**self.book, "holdings": [{"instrument_id": "US:NOPE", "shares": 5}]}
        self.assertEqual(self.call("save", name="Core", book=missing)["state"], "UNAVAILABLE")
        mixed = {**self.book, "holdings": [*self.book["holdings"], {"instrument_id": "US:NOPE", "shares": 5}]}
        self.assertEqual(self.call("save", name="Core", book=mixed)["state"], "UNAVAILABLE")
        self.assertEqual(self.data("list")["books"], [])

    def test_it_refuses_malformed_books(self):
        holding = self.book["holdings"][0]
        for change in ({"holdings": []}, {"holdings": [holding, holding]}, {"holdings": [{**holding, "shares": 0}]}, {"holdings": [{**holding, "shares": 1.5}]},
                       {"settings": {"loss_limit": -1}}, {"settings": {"unknown": 1}}, {"settings": {"confidence": None}}, {"cash": -1e9}, {"adjustment": "NONE"}, {"history_days": 10}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.call("save", name="Core", book={**self.book, **change})
        for name in ("", " Core", "x"*65, "a\nb"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.call("save", name=name, book=self.book)
        self.assertEqual(self.data("list")["books"], [])

    def test_closing_removes_a_book_but_never_its_events(self):
        self.data("save", name="Core", book=self.book)
        self.data("close", name="Core")
        self.assertEqual(self.call("show", name="Core")["state"], "UNAVAILABLE")
        self.assertEqual(self.data("save", name="Core", book=self.book)["revision"], 1)
        with contextlib.closing(sqlite3.connect(self.desk.ledger.path)) as db, self.assertRaises(sqlite3.DatabaseError):
            db.execute("DELETE FROM events")

    def test_the_scheduled_check_reports_every_book_and_signals_a_breach(self):
        self.data("save", name="Calm", book=self.book)
        run = io.StringIO()
        with contextlib.redirect_stdout(run):
            self.assertEqual(main(["--state-dir", str(self.root)]), 0)
        self.assertEqual(json.loads(run.getvalue())["books"][0]["verdict"], "NO_LIMITS_GIVEN")
        self.data("save", name="Hot", book={**self.book, "settings": {"loss_limit": 1.}})
        run = io.StringIO()
        with contextlib.redirect_stdout(run):
            self.assertEqual(main(["--state-dir", str(self.root)]), 1)
        found = json.loads(run.getvalue())
        self.assertEqual((len(found["books"]), found["over_limits"], found["not_measured"]), (2, 1, 0))
        early = self.data("check-all", as_of=stamp(40))
        self.assertEqual((early["not_measured"], early["books"][0]["verdict"]), (2, "NOT_MEASURED"))

    def test_the_catalog_lists_sources_names_dates_and_universes(self):
        UniverseStore(self.root/"universe.sqlite").ingest({
            "universe_id": SOURCE, "source": SOURCE, "effective_at": stamp(-1), "available_at": stamp(-1),
            "members": [{"instrument_id": name, "symbol": name[3:], "calendar": "XNYS", "currency": "USD"} for name in NAMES]})
        found = CycleServices(TerminalWorkspace(self.root)).stored_data({"operation": "list"}).to_dict()["data"]
        self.assertEqual(found, stored_catalog(self.root))
        source = found["bars"][0]
        self.assertEqual((source["source"], source["first"], source["last"], source["readable"]), (SOURCE, stamp(0), stamp(299), True))
        self.assertEqual([row["instrument_id"] for row in source["names"]], NAMES)
        self.assertEqual((found["universes"][0]["universe_id"], found["universes"][0]["members"]), (SOURCE, NAMES))
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(stored_catalog(Path(empty)), {"bars": [], "universes": []})


if __name__ == "__main__":
    unittest.main()
