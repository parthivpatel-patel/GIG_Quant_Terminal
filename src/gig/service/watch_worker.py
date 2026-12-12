"""Explicit local caller for a single immutable saved watch. Never starts on import."""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from gig.checks import integer
from gig.research.model_pipeline import sha256
from gig.service.research_strategy import ResearchStrategyWorkspace
from gig.timestamps import aware_timestamp


def _utc():
    return datetime.now(UTC).isoformat()


def run_watch(root: Path, schedule_id: str, *, max_ticks: int, max_seconds: int,
              max_signal_age_seconds: int, clock=_utc, elapsed=time.monotonic, sleep=time.sleep):
    """Wait for successive admitted signals. Deadlines bound dispatch, never interrupt a commit."""
    identity = sha256(schedule_id)
    maximum = integer(max_ticks, "max_ticks", 1, 32)
    deadline = elapsed() + integer(max_seconds, "max_seconds", 1, 86400)
    age_ns = integer(max_signal_age_seconds, "max_signal_age_seconds", 1, 2592000) * 1_000_000_000
    workspace = ResearchStrategyWorkspace(root)
    fixed = workspace.load_schedule(identity)
    if fixed["action"] != "watch":
        raise ValueError("the local worker accepts only a named watch schedule")
    ids = fixed["request"].get("signal_ids")
    if not isinstance(ids, list) or not 2 <= len(ids) <= 32:
        raise ValueError("two to thirty-two pinned signal IDs required")
    series: list[tuple[pd.Timestamp, pd.Timestamp, str]] = []
    panel = None
    for value in ids:
        signal = workspace.screens.signals.load(sha256(value))
        if panel is not None and panel != signal["dataset_id"]:
            raise ValueError("watch signals must share one saved dataset")
        panel = signal["dataset_id"]
        available = aware_timestamp(signal["as_of"])
        observed = aware_timestamp(signal["signal_as_of"])
        if observed > available or (series and (available <= series[-1][0] or observed < series[-1][1])):
            raise ValueError("watch evidence must advance in availability without reversing the signal clock")
        series.append((available, observed, value))
    completed: list[dict[str, object]] = []

    def finish(reason):
        return {"schedule_id": identity, "status": reason, "ticks": completed,
                "source": "PINNED_LOCAL_SIGNALS_ONLY", "broker_connected": False,
                "trading_approved": False, "orders_submitted": 0}

    previous_clock = None
    waited = False
    while len(completed) < maximum:
        if elapsed() >= deadline:
            return finish("TIME_BUDGET")
        now = aware_timestamp(clock())
        if previous_clock is not None and (now < previous_clock or (waited and now == previous_clock)):
            return finish("CLOCK_REGRESSION")
        previous_clock = now
        waited = False
        inspection = workspace.schedule_recovery({"schedule_id": identity}).to_dict()
        if inspection["state"] != "AVAILABLE":
            return finish("PROGRESS_UNKNOWN")
        state = inspection["data"]
        if state["recovery_status"] != "NO_PENDING_MARKER":
            return finish("INSPECTION_REQUIRED")
        if state["schedule_state"] != "OPEN":
            return finish(state["schedule_state"])
        prior = -1
        if state["last_committed_tick_id"]:
            prior = ids.index(state["last_watch"]["signal_id"])
        if prior + 1 == len(series):
            return finish("PINNED_INPUTS_EXHAUSTED")
        due = max(aware_timestamp(state["next_due"]), series[prior+1][0])
        if now < due:
            remaining = deadline - elapsed()
            wait = (due.value - now.value) / 1e9
            if wait >= remaining:
                return finish("NEXT_DUE_OUTSIDE_BUDGET")
            waited = True
            sleep(min(60., wait))
            continue
        available, observed, signal_id = max(item for item in series if item[0] <= now)
        if now.value - observed.value > age_ns:
            return finish("STALE_SIGNAL")
        if elapsed() >= deadline:
            return finish("TIME_BUDGET")
        result = workspace.tick_schedule({"schedule_id": identity, "now": now.isoformat()},
                                         _watch_after=state["committed_ticks"]).to_dict()
        if result["state"] != "AVAILABLE":
            return finish(result["provenance"].get("evidence_state") or result["state"])
        saved = result["data"]
        completed.append({"tick_id": saved["tick_id"], "tick_index": saved["tick_index"], "signal_id": signal_id,
                          "signal_as_of": observed.isoformat(), "available_at": available.isoformat(),
                          "watch_id": saved["watch_id"], "as_of": now.isoformat()})
    return finish("SESSION_TICK_BUDGET")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--schedule-id", required=True)
    for name in ("max-ticks", "max-seconds", "max-signal-age-seconds"):
        parser.add_argument("--" + name, type=int, required=True)
    args = parser.parse_args()
    try:
        result = run_watch(args.state_dir, args.schedule_id, max_ticks=args.max_ticks, max_seconds=args.max_seconds,
                           max_signal_age_seconds=args.max_signal_age_seconds)
    except (OSError, ValueError, ArithmeticError, sqlite3.DatabaseError):
        parser.exit(2, "Watch stopped. Check the selected schedule, evidence, budgets and recovery state.\n")
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] in {"PINNED_INPUTS_EXHAUSTED", "SESSION_TICK_BUDGET", "TIME_BUDGET",
                                      "BUDGET_EXHAUSTED", "NEXT_DUE_OUTSIDE_BUDGET"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
