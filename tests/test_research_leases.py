"""Cross-caller research lease fencing, atomic commits and crash recovery."""
from __future__ import annotations

import multiprocessing
import sqlite3
import threading
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from unittest.mock import patch

from gig.research_org.backlog import SEED
from gig.research_org.ledger import LeaseLost, ResearchLedger
from gig.research_org.scheduler import tick
from gig.research_org.service import ResearchWorker


def _process_tick(directory: str, output: object) -> None:
    result = tick(ResearchLedger(Path(directory)))
    output.put(result["tick"])


def _report() -> dict:
    return {"hypothesis_id": SEED[0]["hypothesis_id"], "verdict": "INCONCLUSIVE",
            "classification": "SYNTHETIC", "economic_claim": "NONE"}


class _LeaseClock:
    """Test-only logical lease time; actual scheduler heartbeats still run."""
    def __init__(self):
        self.value = datetime.now(UTC)
        self.lock = threading.Lock()

    def now(self, tz):
        with self.lock:
            return self.value.astimezone(tz)

    def advance(self, seconds):
        with self.lock:
            self.value += timedelta(seconds=seconds)
            return self.value


class ResearchLeaseTests(unittest.TestCase):
    def test_invalid_lease_bounds_do_not_create_a_ledger(self) -> None:
        with TemporaryDirectory() as directory:
            ledger = ResearchLedger(Path(directory))
            for value in (0, -1, float("nan"), float("inf"), True, "30", 3600.001, 10**1000):
                with self.subTest(seconds=value), self.assertRaises(ValueError):
                    ledger.acquire_lease("owner", value)
                self.assertFalse(ledger.path.exists())

    def test_manual_tick_does_not_enable_restart_autostart(self) -> None:
        with TemporaryDirectory() as directory:
            ledger = ResearchLedger(Path(directory))
            self.assertEqual(tick(ledger)["tick"]["action"], "ran")
            self.assertEqual(ledger.scheduler_state()["desired"], "STOPPED")
            worker = ResearchWorker(ResearchLedger(Path(directory)))
            self.assertFalse(worker.recover()["alive"])
            self.assertEqual(ledger.count(), 1)

    def test_live_claim_cannot_be_reset_by_another_caller(self) -> None:
        with TemporaryDirectory() as directory:
            first, second = ResearchLedger(Path(directory)), ResearchLedger(Path(directory))
            self.assertTrue(first.acquire_lease("first", 2))
            first.recover_and_claim(SEED, lease_owner="first")
            self.assertIsNone(second.recover_and_claim(SEED))
            self.assertEqual(tick(second)["tick"]["action"], "busy")
            self.assertEqual(first.jobs()[0]["attempts"], 1)
            self.assertEqual(first.jobs()[0]["status"], "RUNNING")
            with self.assertRaises(LeaseLost):
                second.complete_job(SEED[0]["job_id"], "QUEUED", None)

    def test_separate_process_obeys_live_lease(self) -> None:
        with TemporaryDirectory() as directory:
            ledger = ResearchLedger(Path(directory))
            ledger.acquire_lease("parent", 30)
            context = multiprocessing.get_context("spawn")
            output = context.Queue()
            process = context.Process(target=_process_tick, args=(directory, output))
            process.start()
            process.join(15)
            if process.is_alive():
                process.terminate()
                process.join()
                self.fail("child research process did not finish")
            self.assertEqual(process.exitcode, 0)
            self.assertEqual(output.get(timeout=2)["action"], "busy")
            self.assertEqual(ledger.count(), 0)
            output.close()

    def test_long_runner_renews_and_concurrent_tick_does_not_duplicate(self) -> None:
        with TemporaryDirectory() as directory:
            ledger = ResearchLedger(Path(directory))
            entered, release = threading.Event(), threading.Event()
            outcomes = []
            clock, renewals = _LeaseClock(), Queue()
            real_renew = ledger.renew_lease

            def observed_renew(owner, seconds):
                result = real_renew(owner, seconds)
                if result:
                    renewals.put(ledger.scheduler_state()["lease_until"])
                return result

            def bounded_runner():
                entered.set()
                if not release.wait(10):
                    raise RuntimeError("test runner timeout")
                return "test-hash", _report()

            with (patch("gig.research_org.ledger.datetime", clock),
                  patch.object(ledger, "renew_lease", side_effect=observed_renew),
                  patch.dict("gig.research_org.scheduler.RUNNERS", {"lagged_sign": bounded_runner})):
                initial = clock.now(UTC)
                first = threading.Thread(target=lambda: outcomes.append(tick(ledger, lease_seconds=0.09)))
                first.start()
                try:
                    self.assertTrue(entered.wait(5))
                    # Advance the lease clock only after each real heartbeat
                    # acknowledges renewal. CI thread scheduling is not a clock.
                    for _ in range(3):
                        target = clock.advance(0.06)
                        while renewals.get(timeout=5) < (target + timedelta(seconds=0.09)).isoformat():
                            pass
                    self.assertGreater(clock.now(UTC), initial + timedelta(seconds=0.09))
                    self.assertEqual(tick(ResearchLedger(Path(directory)))["tick"]["action"], "busy")
                    self.assertEqual(ledger.count(), 0)
                    self.assertEqual(ledger.jobs()[0]["attempts"], 1)
                finally:
                    release.set()
                    first.join(10)
                self.assertFalse(first.is_alive())
                self.assertEqual(outcomes[0]["tick"]["action"], "ran")
                self.assertEqual(ledger.count(), 1)

    def test_shutdown_timeout_keeps_live_job_lease_until_runner_finishes(self) -> None:
        with TemporaryDirectory() as directory:
            ledger = ResearchLedger(Path(directory))
            entered, release = threading.Event(), threading.Event()
            clock, renewals = _LeaseClock(), Queue()
            real_renew = ledger.renew_lease

            def observed_renew(owner, seconds):
                result = real_renew(owner, seconds)
                if result:
                    renewals.put(ledger.scheduler_state()["lease_until"])
                return result

            def bounded_runner():
                entered.set()
                if not release.wait(10):
                    raise RuntimeError("test runner timeout")
                return "test-hash", _report()

            worker = ResearchWorker(ledger, lease_seconds=0.09)
            with (patch("gig.research_org.ledger.datetime", clock),
                  patch.object(ledger, "renew_lease", side_effect=observed_renew),
                  patch.dict("gig.research_org.scheduler.RUNNERS", {"lagged_sign": bounded_runner})):
                worker.start(0.05)
                try:
                    self.assertTrue(entered.wait(5))
                    worker.shutdown(timeout=0.001)
                    for _ in range(3):
                        target = clock.advance(0.06)
                        while renewals.get(timeout=5) < (target + timedelta(seconds=0.09)).isoformat():
                            pass
                    self.assertTrue(worker.snapshot()["alive"])
                    self.assertTrue(ResearchLedger(Path(directory)).lease_blocks(None))
                    self.assertEqual(tick(ResearchLedger(Path(directory)))["tick"]["action"], "busy")
                finally:
                    release.set()
                    worker.wait(10)
                self.assertEqual(ledger.count(), 1)
                self.assertFalse(worker.snapshot()["alive"])
                self.assertFalse(ledger.lease_blocks(None))

    def test_missed_heartbeat_at_exact_expiry_cannot_revive_or_commit(self) -> None:
        with TemporaryDirectory() as directory:
            ledger = ResearchLedger(Path(directory))
            clock = _LeaseClock()
            with patch("gig.research_org.ledger.datetime", clock):
                self.assertTrue(ledger.acquire_lease("old", 0.09))
                old = ledger.recover_and_claim(SEED, lease_owner="old")
                clock.advance(0.09)
                self.assertFalse(ledger.renew_lease("old", 0.09))
                self.assertFalse(ledger.lease_blocks(None))
                self.assertTrue(ledger.acquire_lease("new", 30))
                current = ledger.recover_and_claim(SEED, lease_owner="new")
                self.assertEqual(current["attempts"], old["attempts"] + 1)
                with self.assertRaises(LeaseLost):
                    ledger.finish_claim(old["job_id"], "stale", _report(), actor="test",
                                        lease_owner="old", attempt=old["attempts"])
                self.assertEqual(ledger.count(), 0)
                ledger.finish_claim(current["job_id"], "current", _report(), actor="test",
                                    lease_owner="new", attempt=current["attempts"])
                self.assertEqual(ledger.count(), 1)

    def test_expired_and_replaced_owner_cannot_commit_or_change_job(self) -> None:
        with TemporaryDirectory() as directory:
            ledger = ResearchLedger(Path(directory))
            ledger.acquire_lease("old", 30)
            old = ledger.recover_and_claim(SEED, lease_owner="old")
            ledger.expire_lease()
            self.assertFalse(ledger.renew_lease("old", 30))
            ledger.acquire_lease("new", 30)
            current = ledger.recover_and_claim(SEED, lease_owner="new")
            self.assertEqual(current["attempts"], old["attempts"] + 1)
            with self.assertRaises(LeaseLost):
                ledger.finish_claim(old["job_id"], "stale", _report(), actor="test",
                                    lease_owner="old", attempt=old["attempts"])
            with self.assertRaises(LeaseLost):
                ledger.complete_job(old["job_id"], "FAILED", "stale", lease_owner="old", attempt=old["attempts"])
            self.assertEqual(ledger.count(), 0)
            ledger.finish_claim(current["job_id"], "current", _report(), actor="test",
                                lease_owner="new", attempt=current["attempts"])
            self.assertEqual(ledger.count(), 1)
            self.assertEqual(ledger.jobs()[0]["status"], "DONE")
            with self.assertRaises(LeaseLost):
                ledger.finish_claim(current["job_id"], "current", _report(), actor="test",
                                    lease_owner="new", attempt=current["attempts"])
            self.assertEqual(ledger.count(), 1)

    def test_waiting_for_sqlite_lock_cannot_revive_an_expired_lease(self) -> None:
        with TemporaryDirectory() as directory:
            ledger = ResearchLedger(Path(directory))
            ledger.acquire_lease("owner", 0.08)
            outcome = []
            writer = sqlite3.connect(ledger.path)
            writer.execute("BEGIN IMMEDIATE")
            thread = threading.Thread(target=lambda: outcome.append(ledger.renew_lease("owner", 0.08)))
            thread.start()
            try:
                time.sleep(0.2)
            finally:
                writer.rollback()
                writer.close()
                thread.join(3)
            self.assertFalse(thread.is_alive())
            self.assertEqual(outcome, [False])

    def test_report_and_job_completion_roll_back_together_then_recover(self) -> None:
        with TemporaryDirectory() as directory:
            ledger = ResearchLedger(Path(directory))
            ledger.acquire_lease("owner", 30)
            claim = ledger.recover_and_claim(SEED, lease_owner="owner")
            with sqlite3.connect(ledger.path) as db:
                db.execute("CREATE TRIGGER inject_failure BEFORE UPDATE OF status ON jobs "
                           "WHEN NEW.status='DONE' BEGIN SELECT RAISE(ABORT, 'injected'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                ledger.finish_claim(claim["job_id"], "test", _report(), actor="test",
                                    lease_owner="owner", attempt=claim["attempts"])
            self.assertEqual(ledger.count(), 0)
            self.assertEqual(ledger.jobs()[0]["status"], "RUNNING")
            with sqlite3.connect(ledger.path) as db:
                db.execute("DROP TRIGGER inject_failure")
            ledger.release_lease("owner")
            restored = tick(ResearchLedger(Path(directory)))
            self.assertEqual(restored["tick"]["action"], "ran")
            self.assertEqual(restored["run_count"], 1)
            self.assertEqual(ledger.jobs()[0]["attempts"], 2)

    def test_expired_claims_do_not_reset_retry_budget(self) -> None:
        with TemporaryDirectory() as directory:
            ledger = ResearchLedger(Path(directory))
            for attempt in range(1, 4):
                owner = f"owner-{attempt}"
                ledger.acquire_lease(owner, 30)
                claim = ledger.recover_and_claim(SEED, lease_owner=owner)
                self.assertEqual(claim["attempts"], attempt)
                ledger.expire_lease()
            restored = tick(ResearchLedger(Path(directory)))
            self.assertNotEqual(restored["tick"]["job_id"], SEED[0]["job_id"])
            first = ledger.jobs()[0]
            self.assertEqual(first["status"], "FAILED")
            self.assertEqual(first["attempts"], 3)


if __name__ == "__main__":
    unittest.main()


def _synchronize_writers(ledger, gate):
    connect = ledger._connect

    def synchronized_connect():
        db = connect()
        gate.wait()
        return db

    return patch.object(ledger, "_connect", synchronized_connect)


def test_manual_cycles_share_atomic_deduplication_and_budget(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from gig.research_org.cycle import run_cycle

    first, second = ResearchLedger(tmp_path), ResearchLedger(tmp_path)
    first._connect().close()
    # Each process has its own instance lock. Align independent connections
    # before either write so a read performed outside the transaction is stale.
    gate = threading.Barrier(2, timeout=10)
    with (_synchronize_writers(first, gate), _synchronize_writers(second, gate),
          patch("gig.research_org.ledger.MAX_RUNS", 1), ThreadPoolExecutor(2) as pool):
        results = list(pool.map(run_cycle, (first, second)))
    assert sorted(r["deduplicated"] for r in results) == [False, True]
    assert results[0]["last"] == results[1]["last"]
    restarted = ResearchLedger(tmp_path)
    assert restarted.count() == 1
    assert sorted(row["action"] for row in restarted.status()["audit"]) == ["deduplicate", "run"]


def test_concurrent_distinct_appends_cannot_exceed_run_budget(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    ResearchLedger(tmp_path)._connect().close()
    gate = threading.Barrier(2, timeout=10)

    def append(identity):
        ledger = ResearchLedger(tmp_path)
        with _synchronize_writers(ledger, gate):
            try:
                return ledger.append(identity, _report(), actor="test")
            except RuntimeError as exc:
                assert str(exc) == "research-org run budget is exhausted"
                return "budget"

    with patch("gig.research_org.ledger.MAX_RUNS", 1), ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(append, ("first", "second")))
    assert outcomes.count("budget") == 1
    restarted = ResearchLedger(tmp_path)
    assert restarted.count() == 1
    assert len(restarted.status()["audit"]) == 1


def test_manual_cycle_rolls_back_run_if_audit_fails(tmp_path):
    from contextlib import closing

    import pytest

    from gig.research_org.cycle import run_cycle

    ledger = ResearchLedger(tmp_path)
    with closing(ledger._connect()) as db, db:
        db.execute("CREATE TRIGGER fail_manual_audit BEFORE INSERT ON audit "
                   "BEGIN SELECT RAISE(ABORT, 'injected audit failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match="injected audit failure"):
        run_cycle(ledger)
    assert ResearchLedger(tmp_path).count() == 0
    with closing(ledger._connect()) as db, db:
        db.execute("DROP TRIGGER fail_manual_audit")
    assert not run_cycle(ResearchLedger(tmp_path))["deduplicated"]
    assert ledger.count() == 1
