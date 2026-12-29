"""Ledger for the alpha research team: every study, decision and review, in order.

Events are only ever added, and each one carries the hash of the one before.
A study can be replayed from its pinned panel. States follow from the events:
a proposal waits for approval, is tracked on dates after its decision, and can
be promoted only by an explicit request after those dates confirm it. A failed
review rolls it back at once and restores the promoted study it replaced.

A tracked study can also be traded in simulation. One whose latest simulation hit
its loss limit, or lost its profit to costs, cannot be promoted.

Promotion marks which research signal is current. It never prepares or sends an order.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import zlib
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from gig.research.model_search import holdout_split
from gig.research.persisted_data import DatasetUnavailable, bar_return_panel, digest
from gig.research_org import alpha_team, alpha_trading
from gig.service.contracts import Contract, State
from gig.service.serialization import dumps, loads, public_error
from gig.service.workspace import TerminalWorkspace, _fields
from gig.timestamps import aware_timestamp

IMPLEMENTATION = "gig.alpha-team.v1"
MAX_STUDIES = 128
MAX_EVENTS = 5000
BLOCKS_PROMOTION = ("STOPPED_AT_LOSS_LIMIT", "COSTS_TOOK_THE_PROFIT")
WATCHED = ("TRACKING", "CONFIRMED", "PROMOTED", "SUPERSEDED")
LIMITS = ("REVIEWS_USE_THE_LATEST_BAR_REVISIONS_KNOWN_AT_THEIR_CUTOFF. FILLS_AT_THE_CLOSE_WITH_A_FIXED_COST. BORROW_AND_FINANCING_NOT_MODELED. "
          "DATES_ALREADY_KNOWN_WHEN_APPROVED_ARE_COUNTED_SEPARATELY")
SCHEMA = """
CREATE TABLE IF NOT EXISTS panels(id TEXT PRIMARY KEY, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, previous TEXT NOT NULL, body TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS events_kept BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'events are never removed'); END;
CREATE TRIGGER IF NOT EXISTS events_fixed BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'events are never changed'); END;
"""


class AlphaTeamLedger:
    def __init__(self, directory: Path):
        self.path = TerminalWorkspace(directory)._path("alpha-team")/"ledger.sqlite"

    def events(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro", uri=True)) as db:
            rows = db.execute("SELECT seq,id,previous,body FROM events ORDER BY seq").fetchall()
        found, previous = [], ""
        for place, (seq, identity, before, body) in enumerate(rows, 1):
            if seq != place or before != previous or hashlib.sha256((before+body).encode()).hexdigest() != identity:
                raise ValueError("alpha team ledger integrity failed")
            found.append({**loads(body), "event_id": identity})
            previous = identity
        return found

    def append(self, event: dict[str, Any], *, after: str, panel: dict[str, Any] | None = None) -> dict[str, Any]:
        """Add one event, unless something else was saved since the caller read the ledger."""
        body = dumps({"implementation": IMPLEMENTATION, "at": datetime.now(UTC).isoformat(), **event})
        identity = hashlib.sha256((after+body).encode()).hexdigest()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            try:
                last = db.execute("SELECT seq,id FROM events ORDER BY seq DESC LIMIT 1").fetchone() or (0, "")
                if last[1] != after:
                    raise ValueError("another change was saved first; run this again")
                if last[0] >= MAX_EVENTS:
                    raise ValueError("alpha team ledger capacity exhausted")
                if panel is not None:
                    db.execute("INSERT OR IGNORE INTO panels VALUES(?,?)", (event["panel_sha256"], zlib.compress(dumps(panel).encode())))
                db.execute("INSERT INTO events VALUES(?,?,?,?)", (last[0]+1, identity, after, body))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
        return {**loads(body), "event_id": identity}

    def panel(self, identity: str) -> dict[str, Any]:
        with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro", uri=True)) as db:
            row = db.execute("SELECT body FROM panels WHERE id=?", (identity,)).fetchone()
        if row is None:
            raise ValueError("alpha team panel is missing")
        value = loads(zlib.decompress(row[0]).decode())
        if digest(value) != identity:
            raise ValueError("alpha team panel integrity failed")
        return value


def standing(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Work out where every study stands. The newest surviving promotion in a universe is the current signal."""
    studies: dict[str, dict[str, Any]] = {}
    promoted: dict[tuple[str, str], list[str]] = {}
    for event in events:
        kind = event["event"]
        if kind == "study":
            studies[event["event_id"]] = {**event, "study_id": event["event_id"], "approved_at": None, "watch_from": None, "last_review": None, "last_simulation": None,
                                          "state": "WAITING_FOR_APPROVAL" if event["result"]["verdict"] == "PROPOSED" else "CLOSED"}
            continue
        row = studies[event["study_id"]]
        line = promoted.setdefault((row["request"]["source"], row["request"]["universe_id"]), [])
        if kind == "approve":
            row["state"], row["approved_at"] = "TRACKING", event["at"]
        elif kind == "reject":
            row["state"] = "REJECTED"
        elif kind == "review":
            row["last_review"] = event["review"]
            if event["review"]["state"] == "CONFIRMED" and row["state"] == "TRACKING":
                row["state"], row["watch_from"] = "CONFIRMED", event["review"]["last_date"]
        elif kind == "simulation":
            row["last_simulation"] = {**event["simulation"], "request": event["request"], "panel_sha256": event["panel_sha256"]}
        elif kind == "promote":
            line.append(event["study_id"])
        if kind == "rollback" or (kind == "review" and event["review"]["state"] == "FAILED"):
            row["state"] = "ROLLED_BACK"
            if event["study_id"] in line:
                line.remove(event["study_id"])
        for place, identity in enumerate(line):
            studies[identity]["state"] = "PROMOTED" if place == len(line)-1 else "SUPERSEDED"
    return studies


class AlphaTeamWorkspace:
    def __init__(self, directory: Path):
        self.directory, self.ledger = directory, AlphaTeamLedger(directory)

    def run(self, payload: dict[str, Any]) -> Contract:
        operations = {"study": self._study, "list": self._list, "review": self._review, "review-all": self._review_all, "book": self._book, "simulate": self._simulate, "show": self._show,
                      "replay": self._replay, **dict.fromkeys(("approve", "reject", "promote", "rollback"), self._decide)}
        operation = payload.get("operation") if isinstance(payload, dict) else None
        if not isinstance(operation, str) or operation not in operations:
            raise ValueError(f"alpha team operation must be one of {', '.join(operations)}")
        try:
            data = operations[operation](payload)
        except (DatasetUnavailable, FileNotFoundError):
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({"assumption_limits": LIMITS, **data, "operation": "alpha-team-"+operation, "trading_approved": False,
                               "classification": "MODEL_ESTIMATE"}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="alpha-research-team", classification="MODEL_ESTIMATE" if data else "UNAVAILABLE",
                              scope="workspace.alpha-team", readiness="RESEARCH_ONLY", evidence_state="RESEARCH_OUTPUT",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _open(self, identity: Any) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any]]:
        events = self.ledger.events()
        studies = standing(events)
        if not isinstance(identity, str) or identity not in studies:
            raise FileNotFoundError("alpha team study unavailable")
        return events, studies, studies[identity]

    @staticmethod
    def _shown(row: dict[str, Any]) -> dict[str, Any]:
        return {"study_id": row["study_id"], "state": row["state"], "saved_at": row["at"], "instruments": row["instruments"],
                "request": row["request"], "panel_sha256": row["panel_sha256"], "dataset_classification": row["request"]["classification"],
                "last_review": row["last_review"], "last_simulation": row["last_simulation"], **row["result"]}

    def _study(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "request", "settings"}, {"operation", "request"})
        settings = alpha_team.settings_from(fields.get("settings"))
        panel = bar_return_panel(self.directory, fields["request"])
        events = self.ledger.events()
        studies, identity, source = standing(events), digest(panel), panel["request"]["source"]
        for row in studies.values():
            if row["panel_sha256"] == identity and row["result"]["settings"] == settings:
                return {**self._shown(row), "already_saved": True}
        if len(studies) >= MAX_STUDIES:
            raise ValueError("alpha team study capacity exhausted")
        split = holdout_split(len(panel["returns"]), settings["windows"], settings["horizon"], settings["holdout"])
        first, last = panel["timestamps"][split], panel["timestamps"][-1]
        same = [row for row in studies.values() if row["request"]["source"] == source]
        overlapping = [row for row in same if "holdout" in row["result"]
                       and row["result"]["holdout"]["first"] <= last and first <= row["result"]["holdout"]["last"]]
        refuted = {factor["factor"] for row in overlapping if row["result"]["settings"]["horizon"] == settings["horizon"]
                   for factor in row["result"]["factors"] if factor["factor"] not in {kept["factor"] for kept in row["result"].get("survivors", [])}}
        refuted |= {factor["factor"] for row in same if row["state"] == "ROLLED_BACK" and row["result"]["settings"]["horizon"] == settings["horizon"]
                    for factor in row["result"]["survivors"]}
        result = alpha_team.study(panel, settings, earlier_studies=len(overlapping), refuted=sorted(refuted)[:256])
        saved = self.ledger.append({"event": "study", "request": panel["request"], "instruments": panel["instruments"], "panel_sha256": identity,
                                    "result": result}, after=events[-1]["event_id"] if events else "", panel=panel)
        return self._shown(standing([*events, saved])[saved["event_id"]])

    def _show(self, payload: dict[str, Any]) -> dict[str, Any]:
        """The saved study as it stands. Nothing is recomputed."""
        fields = _fields(payload, {"operation", "study_id"}, {"operation", "study_id"})
        return self._shown(self._open(fields["study_id"])[2])

    def _list(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        events = self.ledger.events()
        rows = [{"study_id": row["study_id"], "state": row["state"], "saved_at": row["at"], "universe": row["request"]["universe_id"],
                 "data_ends": row["request"]["end"], "names": len(row["instruments"]), "verdict": row["result"]["verdict"],
                 "factors": ", ".join(item["factor"] for item in row["result"].get("survivors", [])) or None,
                 "reviewed_through": (row["last_review"] or {}).get("last_date"), "simulated": (row["last_simulation"] or {}).get("state"),
                 "simulated_profit": (row["last_simulation"] or {}).get("profit")} for row in standing(events).values()]
        return {"studies": rows[::-1], "current": [row["study_id"] for row in rows if row["state"] == "PROMOTED"], "events": len(events),
                "waiting_for_approval": sum(row["state"] == "WAITING_FOR_APPROVAL" for row in rows)}

    def _decide(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "study_id", "note"}, {"operation", "study_id"})
        note, action = fields.get("note", ""), fields["operation"]
        if not isinstance(note, str) or len(note) > 500:
            raise ValueError("note must be text of at most 500 characters")
        events, before, row = self._open(fields["study_id"])
        allowed = {"approve": ("WAITING_FOR_APPROVAL",), "reject": ("WAITING_FOR_APPROVAL",), "promote": ("CONFIRMED",), "rollback": WATCHED}[action]
        if row["state"] not in allowed:
            raise ValueError(f"a study in state {row['state']} cannot take this decision")
        if action == "promote" and row["last_simulation"] and row["last_simulation"]["state"] in BLOCKS_PROMOTION:
            raise ValueError(f"its latest simulated trading ended as {row['last_simulation']['state']}; simulate it on other terms or later dates first")
        saved = self.ledger.append({"event": action, "study_id": row["study_id"], "note": note}, after=events[-1]["event_id"])
        now = standing([*events, saved])
        return {"study_id": row["study_id"], "decision": action, "previous_state": row["state"], "state": now[row["study_id"]]["state"],
                "event_id": saved["event_id"], "restored_study": self._restored(before, now)}

    @staticmethod
    def _restored(before: dict[str, dict[str, Any]], now: dict[str, dict[str, Any]]) -> str | None:
        return next((key for key, row in now.items() if row["state"] == "PROMOTED" and before[key]["state"] == "SUPERSEDED"), None)

    def _later_panel(self, row: dict[str, Any], as_of: Any) -> dict[str, Any]:
        moment = aware_timestamp(datetime.now(UTC) if as_of is None else as_of).isoformat()
        return bar_return_panel(self.directory, {**row["request"], "start": row["result"]["review_from"], "end": moment, "as_of": moment},
                                members=row["instruments"])

    def _score(self, identity: Any, as_of: Any) -> dict[str, Any]:
        events, before, row = self._open(identity)
        if row["state"] not in WATCHED:
            raise ValueError(f"a study in state {row['state']} is not reviewed")
        panel = self._later_panel(row, as_of)
        found = alpha_team.review(row["result"], panel, watch_from=row["watch_from"])
        path, approved = found.pop("path", []), aware_timestamp(row["approved_at"])
        scored = panel["timestamps"][panel["timestamps"].index(row["result"]["decision_at"])::row["result"]["settings"]["horizon"]]
        found["dates_known_before_approval"] = sum(aware_timestamp(stamp) < approved for stamp in scored[:found["new_dates"]])
        now, earlier = before, row["last_review"]
        # Repeating a review without new dates changes nothing, so it is not saved again.
        if found["new_dates"] and (earlier is None or earlier["last_date"] < found["last_date"]):
            saved = self.ledger.append({"event": "review", "study_id": row["study_id"], "review": found}, after=events[-1]["event_id"])
            now = standing([*events, saved])
        return {"study_id": row["study_id"], "previous_state": row["state"], "state": now[row["study_id"]]["state"], "result": found["state"],
                **{key: value for key, value in found.items() if key != "state"}, "path": path, "restored_study": self._restored(before, now)}

    def _review(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "study_id", "as_of"}, {"operation", "study_id"})
        return self._score(fields["study_id"], fields.get("as_of"))

    def _simulate(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "study_id", "terms", "as_of"}, {"operation", "study_id"})
        return self._trade(fields["study_id"], alpha_trading.terms_from(fields.get("terms")), fields.get("as_of"))

    def _trade(self, identity: Any, terms: dict[str, float], as_of: Any) -> dict[str, Any]:
        """Trade a tracked study in simulation from its decision to the latest stored bar."""
        events, _, row = self._open(identity)
        if row["state"] not in WATCHED:
            raise ValueError(f"a study in state {row['state']} is not traded in simulation")
        moment = aware_timestamp(datetime.now(UTC) if as_of is None else as_of).isoformat()
        known = self.ledger.panel(row["panel_sha256"])["timestamps"]
        # Enough earlier bars for the covariance and the longest factor window on the decision date.
        first = known[max(0, len(known)-252-max(row["result"]["settings"]["windows"]))]
        request = {**row["request"], "start": first, "end": moment, "as_of": moment}
        panel = bar_return_panel(self.directory, request, members=row["instruments"], prices=True)
        found = alpha_trading.trade(row["result"], panel, terms)
        shown = {"study_id": row["study_id"], "study_state": row["state"], **found}
        if not found["days"]:
            return shown
        approved, last = aware_timestamp(row["approved_at"]), row["last_simulation"]
        shown["days_known_before_approval"] = sum(aware_timestamp(line["date"]) < approved for line in found["path"][1:])
        # Repeating a simulation on the same terms and bars changes nothing, so it is not saved again.
        if last is None or (last["terms"], last["last_date"], last["ending_value"]) != (terms, found["last_date"], found["ending_value"]):
            kept = {key: value for key, value in found.items() if key not in ("path", "blotter", "holdings", "assumption_limits")}
            self.ledger.append({"event": "simulation", "study_id": row["study_id"], "request": request, "panel_sha256": digest(panel), "simulation": kept},
                               after=events[-1]["event_id"])
        return shown

    def _review_all(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Review every tracked study, and carry forward those already traded in simulation.

        One that cannot be reviewed is reported and does not stop the rest.
        """
        fields = _fields(payload, {"operation", "as_of"}, {"operation"})
        rows: list[dict[str, Any]] = []
        for identity, row in standing(self.ledger.events()).items():
            if row["state"] not in WATCHED:
                continue
            try:
                found = self._score(identity, fields.get("as_of"))
                rows.append({key: found.get(key) for key in ("study_id", "previous_state", "state", "result", "reason", "new_dates", "mean_ic", "net_return",
                                                             "restored_study")})
                if row["last_simulation"] and found["state"] in WATCHED:
                    traded = self._trade(identity, row["last_simulation"]["terms"], fields.get("as_of"))
                    rows[-1].update(simulated=traded["state"], simulated_profit=traded.get("profit"))
            except (ValueError, FileNotFoundError) as problem:
                if rows and rows[-1]["study_id"] == identity:
                    rows[-1].update(simulated="NOT_SIMULATED", reason=str(problem)[:300])
                    continue
                rows.append({"study_id": identity, "previous_state": row["state"], "state": row["state"], "result": "NOT_REVIEWED", "reason": str(problem)[:300],
                             "new_dates": None, "mean_ic": None, "net_return": None, "restored_study": None})
        return {"reviews": rows, "reviewed": sum(row["result"] != "NOT_REVIEWED" for row in rows),
                "not_reviewed": sum(row["result"] == "NOT_REVIEWED" for row in rows)}

    def _book(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Size the saved factors again on the latest stored bars. Nothing is refitted or saved."""
        fields = _fields(payload, {"operation", "study_id", "as_of"}, {"operation", "study_id"})
        _, _, row = self._open(fields["study_id"])
        if row["state"] not in WATCHED:
            raise ValueError(f"a study in state {row['state']} has no current book")
        result = row["result"]
        findings: list[dict[str, Any]] = []
        panel = self._later_panel(row, fields.get("as_of"))
        if len(panel["returns"]) < 60:
            # Shortly after a decision the review window is too short for a covariance, so the study's own window is read again.
            moment = panel["request"]["as_of"]
            panel = bar_return_panel(self.directory, {**row["request"], "end": moment, "as_of": moment}, members=row["instruments"])
        positions, verdict, reason = alpha_team.size_book(result["survivors"], result["expected_ic"], panel, result["settings"], findings)
        return {"study_id": row["study_id"], "state": row["state"], "verdict": verdict, "reason": "Current research weights. Nothing is traded."
                if positions else reason, "as_of_bar": panel["timestamps"][-1], "findings": findings, "positions": positions}

    def _replay(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "study_id"}, {"operation", "study_id"})
        _, _, row = self._open(fields["study_id"])
        saved = row["result"]
        again = alpha_team.study(self.ledger.panel(row["panel_sha256"]), saved["settings"], earlier_studies=saved["attempt"]-1,
                                 refuted=saved["refuted_factors_skipped"])
        if dumps(again) != dumps(saved):
            raise ValueError("alpha team replay changed")
        traded = row["last_simulation"]
        if traded is not None:
            # The archive keeps every revision, so the same cutoff must return the same bars.
            bars = bar_return_panel(self.directory, traded["request"], members=row["instruments"], prices=True)
            once_more = alpha_trading.trade(saved, bars, traded["terms"])
            if digest(bars) != traded["panel_sha256"] or any(
                    dumps(once_more[key]) != dumps(value) for key, value in traded.items() if key not in ("request", "panel_sha256")):
                raise ValueError("alpha team simulation replay changed")
        return {**self._shown(row), "replay_state": "REPRODUCED_FROM_PINNED_INPUTS"}


def main(argv: list[str] | None = None) -> int:
    """Review every tracked study once and exit, for use from any scheduler."""
    parser = argparse.ArgumentParser(prog="python -m gig.service.alpha_team_workspace", description=main.__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--as-of", help="data cutoff with a timezone; the default is now")
    options = parser.parse_args(argv)
    payload = {"operation": "review-all", **({"as_of": options.as_of} if options.as_of else {})}
    data = AlphaTeamWorkspace(options.state_dir).run(payload).to_dict()["data"]
    print(json.dumps(data, sort_keys=True))
    return 1 if data["not_reviewed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
