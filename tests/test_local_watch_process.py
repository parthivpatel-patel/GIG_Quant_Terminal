"""Named, bounded watch dispatch across restarts and racing explicit callers."""
from unittest.mock import patch

import pandas as pd
import pytest

from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.research_strategy import ResearchStrategyWorkspace
from gig.service.signal_workspace import SignalWorkspace
from gig.service.watch_worker import run_watch
from test_persisted_flow_http import seed_flow


class Clock:
    def __init__(self, now):
        self.now = pd.Timestamp(now)
        self.seconds = 0.

    def wait(self, seconds):
        self.seconds += seconds
        self.now += pd.Timedelta(seconds=seconds)

    def args(self):
        return {"clock": lambda: self.now.isoformat(), "elapsed": lambda: self.seconds, "sleep": self.wait,
                "max_seconds": 130, "max_ticks": 3, "max_signal_age_seconds": 180}


def _fixture(root):
    request = seed_flow(root)
    data = PersistedDatasetWorkspace(root).build(request).to_dict()["data"]
    clock = Clock(request["as_of"])
    signals = [SignalWorkspace(root).run_from_dataset({
        "dataset_id": data["dataset_id"], "mode": strategy,
        "now": (clock.now + pd.Timedelta(seconds=i*60)).isoformat(),
    }).to_dict()["data"]["signal_id"] for i, strategy in enumerate(("momentum", "mean_reversion"))]
    ws = ResearchStrategyWorkspace(root)
    plan = ws.schedule({"action": "watch", "now": clock.now.isoformat(), "cadence_seconds": 60, "max_ticks": 4,
                        "request": {"signal_ids": signals, "portfolio_notional": "100000",
                                    "max_name_notional": "8000", "lot_size": 1, "buy_threshold": 0.,
                                    "sell_threshold": -.01}}).to_dict()["data"]
    return clock, ws, plan["schedule_id"], signals


def test_wait_dispatch_and_exhaustion_never_prepare_orders(tmp_path):
    clock, ws, identity, ids = _fixture(tmp_path)
    with patch.object(ResearchStrategyWorkspace, "cycle", side_effect=AssertionError("cycle forbidden")):
        result = run_watch(tmp_path, identity, **clock.args())
        assert result["status"] == "PINNED_INPUTS_EXHAUSTED"
        assert [t["signal_id"] for t in result["ticks"]] == ids
        assert clock.seconds == 60 and result["orders_submitted"] == 0
        assert run_watch(tmp_path, identity, **clock.args())["ticks"] == []
    state = ws.schedule_recovery({"schedule_id": identity}).to_dict()["data"]
    assert state["committed_ticks"] == 2 and state["last_watch"]["signal_id"] == ids[-1]
    assert not (tmp_path / "execution-engine" / "oms.sqlite").exists()


def test_clock_budget_staleness_and_restart_fence(tmp_path):
    clock, ws, identity, _ = _fixture(tmp_path)
    first = run_watch(tmp_path, identity, **{**clock.args(), "max_ticks": 1})
    assert first["status"] == "SESSION_TICK_BUDGET"
    short = run_watch(tmp_path, identity, **{**clock.args(), "max_seconds": 60})
    assert short["status"] == "NEXT_DUE_OUTSIDE_BUDGET"
    clock.wait(60)
    competing = ws.tick_schedule({"schedule_id": identity, "now": clock.now.isoformat()}, _watch_after=0).to_dict()
    assert competing["state"] == "UNKNOWN" and competing["provenance"]["evidence_state"] == "WATCH_PROGRESS_CHANGED"
    clock.wait(121)
    assert run_watch(tmp_path, identity, **clock.args())["status"] == "STALE_SIGNAL"
    assert ws.load_schedule_state(identity)["ticks_completed"] == 1


def test_local_watch_never_resumes_an_uncertain_effect(tmp_path):
    clock, ws, identity, _ = _fixture(tmp_path)
    with patch.object(ResearchStrategyWorkspace, "watch", side_effect=OSError("interrupted")), pytest.raises(OSError):
        run_watch(tmp_path, identity, **clock.args())
    with patch.object(ResearchStrategyWorkspace, "watch", side_effect=AssertionError("repeat")):
        assert run_watch(tmp_path, identity, **clock.args())["status"] == "INSPECTION_REQUIRED"
    assert ws.load_schedule_state(identity)["ticks_completed"] == 0


def test_cycle_and_fractional_limits_blocked_before_dispatch(tmp_path):
    ws = ResearchStrategyWorkspace(tmp_path)
    clock = Clock("2026-03-01T00:00:00Z")
    cycle = ws.schedule({"action": "cycle", "now": clock.now.isoformat(), "request": {"fill": True},
                         "cadence_seconds": 60}).to_dict()["data"]["schedule_id"]
    for change in ({}, {"max_ticks": True}, {"max_seconds": 1.5}, {"max_signal_age_seconds": 0}):
        with pytest.raises(ValueError):
            run_watch(tmp_path, cycle, **{**clock.args(), **change})
    assert not ws._path("schedules/" + cycle + ".sqlite").exists()


def test_no_extra_dispatch_after_a_regressed_clock_or_exhausted_deadline(tmp_path):
    clock, ws, identity, _ = _fixture(tmp_path)
    result = run_watch(tmp_path, identity, **{**clock.args(), "sleep": lambda _: clock.wait(-1)})
    assert result["status"] == "CLOCK_REGRESSION" and len(result["ticks"]) == 1
    stalled = run_watch(tmp_path, identity, **{**clock.args(), "sleep": lambda _: None})
    assert stalled["status"] == "CLOCK_REGRESSION" and not stalled["ticks"]
    result = run_watch(tmp_path, identity, **{**clock.args(), "sleep": lambda _: clock.wait(500)})
    assert result["status"] == "TIME_BUDGET" and not result["ticks"]
    assert ws.load_schedule_state(identity)["ticks_completed"] == 1
