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
from gig.research.model_search import discover_factors, recipe_signals
from gig.research_org import alpha_team
from gig.service.alpha_team_workspace import AlphaTeamLedger, AlphaTeamWorkspace, main, standing
from gig.service.calculator_figures import WORKFLOW_FIGURES

SOURCE, NAMES = "authored-alpha-team", [f"US:N{i:02}" for i in range(12)]
BEGIN = datetime(2024, 1, 2, 21, tzinfo=UTC)
SETTINGS = {"windows": [5, 10], "max_selected": 2}


def stamp(day):
    return (BEGIN+timedelta(days=day)).isoformat()


def market(effect, days, *, seed=3, turns_at=None):
    """Closes and volumes in which each name gives back a share of its last five returns, and does the opposite from ``turns_at``."""
    rng = np.random.default_rng(seed)
    moves = rng.normal(0, .01, (days, len(NAMES)))
    for t in range(6, days):
        moves[t] -= (effect if turns_at is None or t < turns_at else -.1)*moves[t-5:t].sum(axis=0)
    return 50*np.exp(np.cumsum(moves, axis=0)), rng.integers(1_000_000, 2_000_000, moves.shape)


def panel_of(closes, volumes, first, last):
    returns = closes[1:]/closes[:-1]-1
    keep = slice(first, last)
    return {"instruments": NAMES, "returns": returns[keep].tolist(), "volumes": volumes[1:][keep].astype(float).tolist(),
            "timestamps": [stamp(day+1) for day in range(len(returns))][keep], "dropped_dates": 0, "excluded_members": [],
            "average_dollar_volume": (closes*volumes)[-20:].mean(axis=0).tolist()}


class AlphaTeamMathTests(unittest.TestCase):
    def test_saved_recipes_reproduce_the_search_signals_and_use_no_later_data(self):
        closes, volumes = market(.15, 300)
        returns = closes[1:]/closes[:-1]-1
        found = discover_factors(returns, volumes=volumes[1:], windows=[5, 10], replications=200)
        recipes = [row["recipe"] for row in found["factors"]]
        signals = recipe_signals(recipes, returns, volumes[1:].astype(float), [5, 10])
        split = found["holdout_start"]
        self.assertEqual(found["holdout_periods"], len(returns)-1-split)
        for row, signal in zip(found["factors"], signals, strict=True):
            later = alpha_team._correlations(signal[split-10:-1], returns[split+1:])
            self.assertAlmostEqual(float(later.mean()), row["holdout_ic"], places=12)
        cut = recipe_signals(recipes, returns[:200], volumes[1:201].astype(float), [5, 10])
        np.testing.assert_array_equal(cut, signals[:, :190])
        barred = [row["factor"] for row in found["factors"]]
        again = discover_factors(returns, volumes=volumes[1:], windows=[5, 10], replications=200, exclude=barred)
        self.assertFalse(set(barred) & {row["factor"] for row in again["factors"]})

    def test_noise_is_not_proposed_and_a_planted_effect_is(self):
        settings = alpha_team.settings_from(SETTINGS)
        for seed in range(6):
            closes, volumes = market(0., 401, seed=seed)
            with self.subTest(seed=seed):
                found = alpha_team.study(panel_of(closes, volumes, 0, 400), settings, earlier_studies=0, refuted=[])
                self.assertNotEqual(found["verdict"], "PROPOSED")
                self.assertEqual(found["positions"], [])
        closes, volumes = market(.15, 401)
        found = alpha_team.study(panel_of(closes, volumes, 0, 400), settings, earlier_studies=0, refuted=[])
        self.assertEqual(found["verdict"], "PROPOSED")
        weights = np.array([row["weight"] for row in found["positions"]])
        self.assertAlmostEqual(weights.sum(), 0., places=7)
        self.assertLessEqual(np.abs(weights).sum(), 1+1e-7)
        self.assertLessEqual(np.abs(weights).max(), .25+1e-7)
        self.assertFalse(found["trading_approved"])
        self.assertEqual([row["role"] for row in found["findings"]],
                         ["Data steward", "Factor researcher", "Skeptic", "Portfolio researcher", "Risk officer", "Execution researcher", "Director"])

    def test_risk_and_execution_limits_shrink_the_book(self):
        closes, volumes = market(.15, 401)
        panel = panel_of(closes, volumes, 0, 400)
        tight = alpha_team.study(panel, alpha_team.settings_from({**SETTINGS, "shortfall_limit": .001}), earlier_studies=0, refuted=[])
        numbers = {row["role"]: row for row in tight["findings"]}
        self.assertEqual(numbers["Risk officer"]["state"], "REDUCED")
        self.assertAlmostEqual(numbers["Risk officer"]["numbers"]["daily_shortfall"], .001, places=12)
        large = alpha_team.study(panel, alpha_team.settings_from({**SETTINGS, "notional": 1e12}), earlier_studies=0, refuted=[])
        self.assertAlmostEqual(max(row["share_of_daily_volume"] for row in large["positions"]), .05, places=9)
        idle = alpha_team.study({**panel, "average_dollar_volume": [0.]*12}, alpha_team.settings_from(SETTINGS), earlier_studies=0, refuted=[])
        self.assertEqual((idle["verdict"], idle["positions"]), ("NOT_TRADABLE", []))
        costly = alpha_team.study(panel, alpha_team.settings_from({**SETTINGS, "cost_bps": 500}), earlier_studies=0, refuted=[])
        self.assertEqual(costly["verdict"], "SKEPTIC_REJECTED")

    def test_repeated_studies_of_the_same_dates_need_stronger_evidence(self):
        levels = [alpha_team.required_level(k) for k in range(1, 2000)]
        self.assertLess(sum(levels), .05)
        self.assertEqual(levels, sorted(levels, reverse=True))
        closes, volumes = market(.15, 401)
        spent = alpha_team.study(panel_of(closes, volumes, 0, 400), alpha_team.settings_from(SETTINGS), earlier_studies=50, refuted=[])
        self.assertEqual((spent["verdict"], spent["factors"]), ("EVIDENCE_BUDGET_SPENT", []))
        self.assertNotIn("holdout", spent)

    def test_running_evidence_rarely_passes_its_threshold_when_nothing_works(self):
        rng, crossed = np.random.default_rng(1), 0
        for _ in range(1000):
            path = alpha_team._wager(np.clip(rng.normal(0, .3, 250), -1, 1), .05, .3)
            crossed += path.max() >= np.log(alpha_team.EVIDENCE_NEEDED)
        self.assertLessEqual(crossed, 50)
        self.assertGreater(alpha_team._wager(rng.normal(.12, .3, 250), .05, .3).max(), np.log(20))

    def test_settings_are_bounded(self):
        for change in ({"holdout": True}, {"windows": []}, {"windows": [5, "10"]}, {"horizon": 0}, {"broker": 1}, {"max_participation": .9}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                alpha_team.settings_from(change)


class AlphaTeamWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.workspace = AlphaTeamWorkspace(self.root)
        UniverseStore(self.root/"universe.sqlite").ingest({
            "universe_id": "authored-team", "source": SOURCE, "effective_at": stamp(-1), "available_at": stamp(-1),
            "members": [{"instrument_id": n, "symbol": n[3:], "calendar": "XNYS", "currency": "USD"} for n in NAMES]})

    def ingest(self, closes, volumes, first, last, *, skip=()):
        rows = [{"instrument_id": name, "timestamp": stamp(day), "available_at": stamp(day), **dict.fromkeys(("open", "high", "low", "close"),
                 float(closes[day, k])), "volume": int(volumes[day, k])} for day in range(first, last) for k, name in enumerate(NAMES) if name not in skip]
        PointInTimeStore(self.root/"bars.sqlite").ingest(admit_bars(rows, source=SOURCE, classification="SYNTHETIC", corporate_action_policy="RAW",
                                                                   currency="USD"))

    def call(self, operation, **fields):
        return self.workspace.run({"operation": operation, **fields}).to_dict()["data"]

    def study(self, last, first=0, **settings):
        return self.call("study", request={"source": SOURCE, "classification": "SYNTHETIC", "currency": "USD", "universe_id": "authored-team",
                         "start": stamp(first), "end": stamp(last), "as_of": stamp(last), "adjustment": "RAW"}, settings={**SETTINGS, **settings})

    def test_a_working_signal_is_confirmed_promoted_and_rolled_back_when_it_stops(self):
        closes, volumes = market(.15, 760, turns_at=520)
        self.ingest(closes, volumes, 0, 401)
        found = self.study(400)
        identity = found["study_id"]
        self.assertEqual((found["state"], found["attempt"], found["dataset_classification"]), ("WAITING_FOR_APPROVAL", 1, "SYNTHETIC"))
        self.assertLess(found["typical_dates_to_confirm"], found["typical_dates_to_notice_failure"])
        self.assertTrue(self.study(400)["already_saved"])
        shown = self.call("show", study_id=identity)
        self.assertEqual({key: value for key, value in shown.items() if key != "operation"}, {key: value for key, value in found.items() if key != "operation"})
        self.assertEqual(self.call("list")["events"], 1)
        for operation in ("review", "promote", "rollback", "book"):
            with self.subTest(operation=operation), self.assertRaisesRegex(ValueError, "WAITING_FOR_APPROVAL"):
                self.call(operation, study_id=identity)
        self.assertEqual(self.call("approve", study_id=identity, note="track it")["state"], "TRACKING")
        waiting = self.call("review", study_id=identity, as_of=stamp(400))
        self.assertEqual((waiting["result"], waiting["new_dates"]), ("WAITING", 0))
        with self.assertRaisesRegex(ValueError, "TRACKING"):
            self.call("promote", study_id=identity)

        self.ingest(closes, volumes, 401, 520)
        early = self.call("review", study_id=identity, as_of=stamp(401))
        self.assertEqual((early["state"], early["new_dates"]), ("TRACKING", 1))
        good = self.call("review", study_id=identity, as_of=stamp(519))
        for shown in (found, good):
            figure = WORKFLOW_FIGURES[shown["operation"]]
            self.assertTrue(all(isinstance(row[figure["y"][0][0]], float) for row in shown[figure["rows"]]))
        self.assertEqual((good["state"], good["new_dates"], good["last_date"]), ("CONFIRMED", 119, stamp(519)))
        self.assertEqual(good["dates_known_before_approval"], 119)
        events = self.call("list")["events"]
        self.call("review", study_id=identity, as_of=stamp(519))
        self.assertEqual(self.call("list")["events"], events)
        promoted = self.call("promote", study_id=identity)
        self.assertEqual((promoted["state"], promoted["trading_approved"]), ("PROMOTED", False))
        self.assertEqual(self.call("list")["current"], [identity])
        book = self.call("book", study_id=identity, as_of=stamp(519))
        self.assertEqual((book["verdict"], book["as_of_bar"], len(book["positions"])), ("PROPOSED", stamp(519), 12))
        self.assertNotEqual([row["weight"] for row in book["positions"]], [row["weight"] for row in found["positions"]])

        self.ingest(closes, volumes, 520, 760)
        after = self.call("review-all", as_of=stamp(759))
        self.assertEqual([(row["previous_state"], row["state"]) for row in after["reviews"]], [("PROMOTED", "ROLLED_BACK")])
        self.assertEqual(self.call("list")["current"], [])
        with self.assertRaisesRegex(ValueError, "ROLLED_BACK"):
            self.call("promote", study_id=identity)
        self.assertEqual(self.call("review-all", as_of=stamp(759))["reviews"], [])
        later = self.study(759, first=350)
        self.assertTrue({row["factor"] for row in found["survivors"]} <= set(later["refuted_factors_skipped"]))
        self.assertEqual(later["attempt"], 1)
        replayed = self.call("replay", study_id=identity)
        self.assertEqual((replayed["replay_state"], replayed["state"]), ("REPRODUCED_FROM_PINNED_INPUTS", "ROLLED_BACK"))
        self.assertEqual(replayed["positions"], found["positions"])

    def test_simulated_trading_is_saved_carried_forward_and_guards_promotion(self):
        closes, volumes = market(.15, 560)
        self.ingest(closes, volumes, 0, 401)
        found = self.study(400)
        identity = found["study_id"]
        with self.assertRaisesRegex(ValueError, "WAITING_FOR_APPROVAL"):
            self.call("simulate", study_id=identity)
        self.call("approve", study_id=identity)
        waiting = self.call("simulate", study_id=identity, as_of=stamp(400))
        self.assertEqual((waiting["state"], waiting["days"], self.call("list")["events"]), ("WAITING", 0, 2))
        self.ingest(closes, volumes, 401, 500)
        self.assertEqual(self.call("review", study_id=identity, as_of=stamp(499))["state"], "CONFIRMED")
        dear = self.call("simulate", study_id=identity, as_of=stamp(499), terms={"spread_bps": 300})
        self.assertIn(dear["state"], ("STOPPED_AT_LOSS_LIMIT", "COSTS_TOOK_THE_PROFIT"))
        with self.assertRaisesRegex(ValueError, dear["state"]):
            self.call("promote", study_id=identity)
        fair = self.call("simulate", study_id=identity, as_of=stamp(499))
        self.assertEqual((fair["state"], fair["days"], fair["days_known_before_approval"], fair["trading_approved"]), ("RUNNING", 99, 99, False))
        figure = WORKFLOW_FIGURES[fair["operation"]]
        self.assertTrue(all(isinstance(row[key], float) for row in fair[figure["rows"]] for key, _ in figure["y"]))
        events = self.call("list")["events"]
        self.call("simulate", study_id=identity, as_of=stamp(499))
        listed = self.call("list")
        self.assertEqual((listed["events"], listed["studies"][0]["simulated"]), (events, "RUNNING"))
        self.assertEqual(self.call("promote", study_id=identity)["state"], "PROMOTED")

        self.ingest(closes, volumes, 500, 520)
        row = self.call("review-all", as_of=stamp(519))["reviews"][0]
        self.assertEqual((row["state"], row["simulated"]), ("PROMOTED", "RUNNING"))
        saved = self.call("replay", study_id=identity)
        self.assertEqual(saved["last_simulation"]["last_date"], stamp(519))
        self.assertEqual(row["simulated_profit"], saved["last_simulation"]["profit"])
        # Bars that arrive later, or revise earlier ones, do not disturb the replay.
        self.ingest(closes, volumes, 520, 530)
        self.assertEqual(self.call("replay", study_id=identity)["last_simulation"], saved["last_simulation"])

    def test_studies_that_reuse_later_dates_are_counted_and_failed_factors_skipped(self):
        closes, volumes = market(0., 401, seed=5)
        self.ingest(closes, volumes, 0, 401)
        first, second = self.study(400), self.study(400, seed=1)
        self.assertEqual((first["state"], first["verdict"]), ("CLOSED", "NO_FACTOR_HELD_UP"))
        self.assertEqual((first["attempt"], second["attempt"]), (1, 2))
        self.assertLess(second["required_level"], first["required_level"])
        tried = {row["factor"] for row in first["factors"]}
        self.assertEqual(set(second["refuted_factors_skipped"]), tried)
        self.assertFalse(tried & {row["factor"] for row in second["factors"]})
        with self.assertRaisesRegex(ValueError, "CLOSED"):
            self.call("approve", study_id=first["study_id"])

    def test_a_name_that_stops_trading_leaves_the_result_open(self):
        closes, volumes = market(.15, 500)
        self.ingest(closes, volumes, 0, 401)
        identity = self.study(400)["study_id"]
        self.call("approve", study_id=identity)
        self.ingest(closes, volumes, 401, 500, skip=(NAMES[0],))
        found = self.call("review", study_id=identity, as_of=stamp(499))
        self.assertEqual((found["state"], found["result"], found["new_dates"], found["dropped_dates"]), ("TRACKING", "WAITING", 0, 99))

    def test_scheduled_reviews_report_what_they_could_not_review(self):
        closes, volumes = market(.15, 460)
        self.ingest(closes, volumes, 0, 401)
        identity = self.study(400)["study_id"]
        self.call("approve", study_id=identity)
        self.ingest(closes, volumes, 401, 460)
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(main(["--state-dir", str(self.root), "--as-of", stamp(459)]), 0)
        self.assertEqual(json.loads(printed.getvalue())["reviews"][0]["new_dates"], 59)
        (self.root/"bars.sqlite").unlink()
        with contextlib.redirect_stdout(io.StringIO()) as failed:
            self.assertEqual(main(["--state-dir", str(self.root), "--as-of", stamp(459)]), 1)
        self.assertEqual(json.loads(failed.getvalue())["reviews"][0]["result"], "NOT_REVIEWED")

    def test_the_ledger_refuses_changes_and_stale_writers(self):
        closes, volumes = market(0., 401, seed=5)
        self.ingest(closes, volumes, 0, 401)
        self.study(400)
        ledger = AlphaTeamLedger(self.root)
        with self.assertRaisesRegex(ValueError, "saved first"):
            ledger.append({"event": "approve", "study_id": "x"}, after="")
        with contextlib.closing(sqlite3.connect(ledger.path)) as db:
            for statement in ("DELETE FROM events", "UPDATE events SET body='{}'"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(statement)
            db.execute("DROP TRIGGER events_fixed")
            db.execute("UPDATE events SET body=replace(body,'CLOSED','OPENED')||' '")
            db.commit()
        with self.assertRaisesRegex(ValueError, "integrity"):
            self.call("list")

    def test_reading_creates_nothing_and_unknown_requests_are_refused(self):
        self.assertEqual(self.call("list")["studies"], [])
        self.assertEqual(self.workspace.run({"operation": "replay", "study_id": "0"*64}).to_dict()["state"], "UNAVAILABLE")
        self.assertFalse((self.root/"alpha-team").exists())
        for payload in ({"operation": "trade"}, {"operation": ["list"]}, {"operation": "list", "extra": 1}, {}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.workspace.run(payload)

    def test_a_failed_promotion_restores_the_one_it_replaced(self):
        request = {"source": SOURCE, "universe_id": "u"}
        events = [{"event": "study", "event_id": key, "at": "t", "request": request, "result": {"verdict": "PROPOSED"}} for key in ("a", "b")]
        for key in ("a", "b"):
            events += [{"event": "approve", "study_id": key, "at": "t"},
                       {"event": "review", "study_id": key, "review": {"state": "CONFIRMED", "last_date": "d"}}, {"event": "promote", "study_id": key}]
        self.assertEqual({key: row["state"] for key, row in standing(events).items()}, {"a": "SUPERSEDED", "b": "PROMOTED"})
        failed = [*events, {"event": "review", "study_id": "b", "review": {"state": "FAILED", "last_date": "e"}}]
        self.assertEqual({key: row["state"] for key, row in standing(failed).items()}, {"a": "PROMOTED", "b": "ROLLED_BACK"})
        self.assertEqual({key: row["state"] for key, row in standing([*failed, {"event": "rollback", "study_id": "a"}]).items()},
                         {"a": "ROLLED_BACK", "b": "ROLLED_BACK"})


if __name__ == "__main__":
    unittest.main()
