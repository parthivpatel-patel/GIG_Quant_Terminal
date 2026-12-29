"""Saved books and their risk checks against stored bars.

A book is a list of whole-share holdings with cash and limits. Saving it again adds
a revision. A check reads the bars known at its cutoff, measures the latest revision
and records the outcome, so a loss can be followed over time and reproduced later.

Nothing here trades. A suggested cut only says which holdings would be smaller.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from gig import checks
from gig.data.validated import CLASSIFICATIONS
from gig.research.persisted_data import (
    MAX_REVIEW_PANEL,
    DatasetUnavailable,
    bar_return_panel,
    digest,
    fixed_path,
)
from gig.risk.book import book_risk
from gig.service.contracts import Contract, State
from gig.service.event_ledger import EventLedger
from gig.service.serialization import dumps, public_error
from gig.service.workspace import _fields
from gig.timestamps import aware_timestamp

IMPLEMENTATION = "gig.book-risk.v1"
MAX_BOOKS = 32
MAX_HOLDINGS = 32
MAX_DATES = 1000
ADJUSTMENTS = ("RAW", "SPLIT_ADJUSTED", "TOTAL_RETURN_ADJUSTED")
SETTINGS = {"confidence": .975, "half_life": 30., "participation": .1, "loss_limit": None, "max_name": None, "max_gross": None, "max_exit_days": None}
SUMMARY = ("verdict", "over", "book_value", "expected_shortfall", "shortfall_share", "total_exposure", "days_to_sell", "measure")


def _name(value: Any, bound: int = 128) -> str:
    if not isinstance(value, str) or value != value.strip() or not 0 < len(value) <= bound or not value.isprintable():
        raise ValueError(f"a name must be printable text of 1 to {bound} characters without spaces at either end")
    return value


def admit_book(value: Any) -> dict[str, Any]:
    """Check a book's shape and fill in its settings. Whether it can be measured depends on the stored bars."""
    keys = {"source", "classification", "currency", "adjustment", "holdings"}
    book = _fields(value, keys | {"cash", "history_days", "settings"}, keys)
    if book["classification"] not in CLASSIFICATIONS or book["adjustment"] not in ADJUSTMENTS:
        raise ValueError("unsupported data class or price adjustment")
    holdings = book["holdings"]
    if not isinstance(holdings, list) or not 1 <= len(holdings) <= MAX_HOLDINGS:
        raise ValueError(f"a book holds 1 to {MAX_HOLDINGS} names")
    held = []
    for row in holdings:
        _fields(row, {"instrument_id", "shares"}, {"instrument_id", "shares"})
        shares = checks.integer(row["shares"], "shares", -10**12, 10**12)
        if shares == 0:
            raise ValueError("a holding needs shares other than zero")
        held.append({"instrument_id": _name(row["instrument_id"]), "shares": shares})
    if len({row["instrument_id"] for row in held}) != len(held):
        raise ValueError("a name may be held once")
    given = _fields(book.get("settings", {}), set(SETTINGS), set())
    settings = {key: None if (chosen := given.get(key, default)) is None and default is None else checks.number(chosen, key) for key, default in SETTINGS.items()}
    return {"source": _name(book["source"], 512), "classification": book["classification"], "currency": _name(book["currency"], 3).upper(),
            "adjustment": book["adjustment"], "holdings": sorted(held, key=lambda row: row["instrument_id"]),
            "cash": checks.number(book.get("cash", 0.), "cash", low=-1e15, high=1e15),
            "history_days": checks.integer(book.get("history_days", 730), "history_days", 150, 3600), "settings": settings}


def standing(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The latest revision of every open book, with the checks made of it and of earlier revisions."""
    books: dict[str, dict[str, Any]] = {}
    for event in events:
        if event["event"] == "book":
            before = books.get(event["name"])
            books[event["name"]] = {"name": event["name"], "saved_at": event["at"], "revision": before["revision"]+1 if before else 1,
                                    "book": event["book"], "checks": before["checks"] if before else [], "checked": None}
        elif event["event"] == "check":
            row = {key: event[key] for key in ("at", "revision", "request", "bars_sha256", "last_bar", "summary")}
            books[event["name"]]["checks"].append(row)
            books[event["name"]]["checked"] = row
        else:
            books.pop(event["name"])
    return books


class BookRiskWorkspace:
    def __init__(self, directory: Path):
        self.directory, self.ledger = directory, EventLedger(directory, "book-risk", IMPLEMENTATION)

    def run(self, payload: dict[str, Any]) -> Contract:
        operations = {"list": self._list, "save": self._save, "show": self._show, "check": self._check, "check-all": self._check_all,
                      "replay": self._replay, "close": self._close, "from-signal": self._from_signal}
        operation = payload.get("operation") if isinstance(payload, dict) else None
        if not isinstance(operation, str) or operation not in operations:
            raise ValueError(f"book risk operation must be one of {', '.join(operations)}")
        try:
            data = operations[operation](payload)
        except (DatasetUnavailable, FileNotFoundError):
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({**data, "operation": "book-risk-"+operation, "trading_approved": False, "classification": "MODEL_ESTIMATE"}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="saved-research-books", classification="MODEL_ESTIMATE" if data else "UNAVAILABLE",
                              scope="workspace.book-risk", readiness="RESEARCH_ONLY", evidence_state="RESEARCH_OUTPUT",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _open(self, name: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        events = self.ledger.events()
        books = standing(events)
        if not isinstance(name, str) or name not in books:
            raise FileNotFoundError("saved book unavailable")
        return events, books[name]

    def _window(self, book: dict[str, Any], names: list[str], moment: datetime) -> dict[str, str]:
        """The dates to read, ending at the newest stored bar at the cutoff, so that an archive ending last year is measured to its own end."""
        path = fixed_path(Path(self.directory), "bars.sqlite")
        if not path.is_file():
            raise DatasetUnavailable("no admitted observations")
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
            rows = db.execute("SELECT DISTINCT event FROM bar_revisions WHERE source=? AND classification=? AND adjustment='RAW' AND currency=? "
                              f"AND instrument IN ({','.join('?'*len(names))}) ORDER BY event DESC LIMIT 4000",
                              (book["source"], book["classification"], book["currency"], *names)).fetchall()
        known = sorted(at for row in rows if (at := aware_timestamp(row[0])) <= moment)
        if not known:
            raise DatasetUnavailable("no bars are stored for these holdings at the cutoff")
        first = known[-min(len(known), MAX_DATES, MAX_REVIEW_PANEL//len(names))]
        return {"start": max(first, known[-1]-timedelta(days=book["history_days"])).isoformat(), "end": known[-1].isoformat(), "as_of": moment.isoformat()}

    def _bars(self, book: dict[str, Any], as_of: Any) -> dict[str, Any]:
        names = [row["instrument_id"] for row in book["holdings"]]
        moment = aware_timestamp(datetime.now(UTC) if as_of is None else as_of)
        return self._panel(book, names, self._window(book, names, moment))

    def _panel(self, book: dict[str, Any], names: list[str], window: dict[str, str]) -> dict[str, Any]:
        return bar_return_panel(self.directory, {**{key: book[key] for key in ("source", "classification", "currency", "adjustment")},
                                                 "universe_id": "HELD_NAMES", **window}, members=names, prices=True)

    @staticmethod
    def _measure(book: dict[str, Any], panel: dict[str, Any]) -> dict[str, Any]:
        traded = [sum(column)/len(column) for column in zip(*panel["dollar_volumes"][-20:], strict=True)]
        return book_risk(panel["returns"], [row["shares"] for row in book["holdings"]], panel["closes"][-1], traded, names=panel["instruments"],
                         dates=[stamp[:10] for stamp in panel["timestamps"]], cash=book["cash"], **book["settings"])

    @staticmethod
    def _shown(row: dict[str, Any], panel: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        later = [stamp for stamp in panel["dropped_timestamps"] if stamp > panel["timestamps"][-1]]
        return {**BookRiskWorkspace._saved(row), "request": panel["request"], "last_bar": panel["timestamps"][-1], "first_bar": panel["timestamps"][0],
                "dates": len(panel["timestamps"]), "dates_left_out": panel["dropped_dates"], "later_dates_left_out": len(later),
                "source_snapshot_sha256": panel["source_snapshot_sha256"], **result}

    @staticmethod
    def _saved(row: dict[str, Any]) -> dict[str, Any]:
        history = [{"checked_at": item["at"], "last_bar": item["last_bar"], "revision": item["revision"], **item["summary"]} for item in row["checks"][-250:]]
        return {"name": row["name"], "revision": row["revision"], "saved_at": row["saved_at"], "book": row["book"], "history": history,
                "dataset_classification": row["book"]["classification"]}

    def _list(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        rows = [{"name": row["name"], "revision": row["revision"], "saved_at": row["saved_at"], "holdings": len(row["book"]["holdings"]),
                 "currency": row["book"]["currency"], "state": row["checked"]["summary"]["verdict"] if row["checked"] else "NOT_CHECKED",
                 "last_bar": row["checked"]["last_bar"] if row["checked"] else None, **{key: row["checked"]["summary"][key] if row["checked"] else None
                                                                                       for key in ("over", "book_value", "expected_shortfall", "shortfall_share")}}
                for row in standing(self.ledger.events()).values()]
        return {"books": sorted(rows, key=lambda row: row["name"]), "over_limits": sum(row["state"] == "OVER_LIMITS" for row in rows)}

    def _save(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Save a book once its bars have been read, so that every saved book could be measured on the day it was saved."""
        fields = _fields(payload, {"operation", "name", "book"}, {"operation", "name", "book"})
        name, book = _name(fields["name"], 64), admit_book(fields["book"])
        events = self.ledger.events()
        books = standing(events)
        if name in books and dumps(books[name]["book"]) == dumps(book):
            return {**self._saved(books[name]), "already_saved": True}
        if name not in books and len(books) >= MAX_BOOKS:
            raise ValueError("saved book capacity exhausted; close one first")
        self._measure(book, self._bars(book, None))
        saved = self.ledger.append({"event": "book", "name": name, "book": book}, after=events[-1]["event_id"] if events else "")
        return self._saved(standing([*events, saved])[name])

    def _show(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name"}, {"operation", "name"})
        return self._saved(self._open(fields["name"])[1])

    def _score(self, name: Any, as_of: Any) -> dict[str, Any]:
        events, row = self._open(name)
        panel = self._bars(row["book"], as_of)
        result = self._measure(row["book"], panel)
        # The cutoff moves with the clock, so identical bars are recognized without it.
        bars = digest({key: value for key, value in panel.items() if key != "request"})
        checked = row["checked"]
        if checked is None or checked["bars_sha256"] != bars:
            saved = self.ledger.append({"event": "check", "name": row["name"], "revision": row["revision"], "request": panel["request"], "bars_sha256": bars,
                                        "last_bar": panel["timestamps"][-1], "summary": {key: result[key] for key in SUMMARY}}, after=events[-1]["event_id"])
            row = standing([*events, saved])[row["name"]]
        return self._shown(row, panel, result)

    def _check(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name", "as_of"}, {"operation", "name"})
        return self._score(fields["name"], fields.get("as_of"))

    def _check_all(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Check every saved book. One that cannot be measured is reported and does not stop the rest."""
        fields = _fields(payload, {"operation", "as_of"}, {"operation"})
        rows: list[dict[str, Any]] = []
        for name, row in sorted(standing(self.ledger.events()).items()):
            before = row["checked"]["summary"]["verdict"] if row["checked"] else "NOT_CHECKED"
            try:
                found = self._score(name, fields.get("as_of"))
                rows.append({"name": name, "previous": before, "last_bar": found["last_bar"], **{key: found[key] for key in SUMMARY}, "reason": None})
            except (ValueError, FileNotFoundError) as problem:
                rows.append({"name": name, "previous": before, "last_bar": None, **dict.fromkeys(SUMMARY), "verdict": "NOT_MEASURED", "reason": str(problem)[:300]})
        return {"books": rows, "over_limits": sum(row["verdict"] == "OVER_LIMITS" for row in rows), "not_measured": sum(row["verdict"] == "NOT_MEASURED" for row in rows)}

    def _replay(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Repeat the latest check from its own cutoff. The archive keeps every revision, so the bars must be the same."""
        fields = _fields(payload, {"operation", "name"}, {"operation", "name"})
        _, row = self._open(fields["name"])
        checked = row["checked"]
        if checked is None:
            raise ValueError("this revision has not been checked")
        book = row["book"]
        panel = self._panel(book, [item["instrument_id"] for item in book["holdings"]], {key: checked["request"][key] for key in ("start", "end", "as_of")})
        result = self._measure(book, panel)
        if digest({key: value for key, value in panel.items() if key != "request"}) != checked["bars_sha256"] or any(
                dumps(result[key]) != dumps(value) for key, value in checked["summary"].items()):
            raise ValueError("book risk replay changed")
        return {**self._shown(row, panel, result), "replay_state": "REPRODUCED_FROM_STORED_BARS"}

    def _close(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name"}, {"operation", "name"})
        events, row = self._open(fields["name"])
        self.ledger.append({"event": "close", "name": row["name"]}, after=events[-1]["event_id"])
        return {"name": row["name"], "closed": True}

    def _from_signal(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Turn a tracked study's current research weights into whole shares. The book is a draft and is not saved."""
        from gig.service.alpha_team_workspace import AlphaTeamWorkspace

        fields = _fields(payload, {"operation", "study_id", "capital", "as_of"}, {"operation", "study_id", "capital"})
        capital = checks.number(fields["capital"], "capital", low=1e3, high=1e12)
        clock = {"as_of": fields["as_of"]} if "as_of" in fields else {}
        team = AlphaTeamWorkspace(self.directory)
        sized = team._book({"operation": "book", "study_id": fields["study_id"], **clock})
        weights = {row["instrument"]: row["weight"] for row in sized["positions"]}
        if not weights:
            return {"study_id": sized["study_id"], "draft": None, "reason": sized["reason"]}
        request = team._show({"operation": "show", "study_id": fields["study_id"]})["request"]
        draft = {**{key: request[key] for key in ("source", "classification", "currency", "adjustment")}, "history_days": 730,
                 "holdings": [{"instrument_id": name} for name in weights]}
        panel = self._bars(draft, fields.get("as_of"))
        prices = dict(zip(panel["instruments"], panel["closes"][-1], strict=True))
        shares = {name: int(weight*capital/prices[name]) for name, weight in weights.items()}
        held = [{"instrument_id": name, "shares": count} for name, count in sorted(shares.items()) if count]
        if not held:
            return {"study_id": sized["study_id"], "draft": None, "reason": "This capital buys less than one share of every name."}
        return {"study_id": sized["study_id"], "reason": "Current research weights in whole shares at the latest stored close.", "last_bar": panel["timestamps"][-1],
                "draft": {**draft, "holdings": held, "cash": capital-sum(count*prices[name] for name, count in shares.items())}}


def main(argv: list[str] | None = None) -> int:
    """Check every saved book once and exit, for use from any scheduler. The exit code is 1 if a book is over a limit or could not be measured."""
    parser = argparse.ArgumentParser(prog="python -m gig.service.book_risk_workspace", description=main.__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--as-of", help="data cutoff with a timezone; the default is now")
    options = parser.parse_args(argv)
    payload = {"operation": "check-all", **({"as_of": options.as_of} if options.as_of else {})}
    data = BookRiskWorkspace(options.state_dir).run(payload).to_dict()["data"]
    print(json.dumps(data, sort_keys=True))
    return 1 if data["not_measured"] or data["over_limits"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
