"""Simulated execution programs: orders planned on stored bars, filled on the bars that follow, and posted to a simulated fund.

Each day's fills are recorded with the bars they used, so a bar revised later cannot change them. Nothing here reaches a broker.
"""
from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from gig.data.validated import CLASSIFICATIONS
from gig.execution.program import LIMITS, STYLES, orders_from, plan, terms_from, work
from gig.portfolio.fund_book import currency
from gig.research.persisted_data import digest, named_bars
from gig.service.contracts import Contract, State
from gig.service.event_ledger import EventLedger
from gig.service.serialization import dumps, public_error
from gig.service.workspace import _fields
from gig.timestamps import aware_timestamp

IMPLEMENTATION = "gig.execution-programs.v1"
MAX_OPEN, HISTORY_DAYS, PATIENCE = 32, 260, 5
SOURCE = {"source", "classification", "currency"}


class NotPlanned(ValueError):
    """Stored bars cannot support a plan or a draft."""


def standing(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Every program with the bars it has worked and the fills already posted."""
    found: dict[str, dict[str, Any]] = {}
    for event in events:
        kind, name = event["event"], event["name"]
        if kind == "program":
            found[name] = {**{key: event[key] for key in ("name", "market", "decision", "plan")}, "started_at": event["at"], "days": [], "results": None, "posted": 0, "posts": [], "canceled": False}
        elif kind == "day":
            found[name]["days"].append(event["panel_sha256"])
            found[name]["results"] = event["results"]
        elif kind == "posted":
            found[name]["posted"] = event["through"]
            found[name]["posts"].append({key: event[key] for key in ("at", "fund", "strategy", "fills")})
        elif kind == "cancel":
            found[name]["canceled"] = True
        else:
            found.pop(name)
    return found


def state_of(row: dict[str, Any]) -> str:
    result = row["results"]["CHOSEN"] if row["results"] else None
    if result and result["complete"]:
        return "FILLED"
    if row["canceled"]:
        return "CANCELED"
    if result and result["days"] >= row["plan"]["terms"]["days"]:
        return "PARTLY_FILLED"
    return "WORKING" if result else "WAITING"


class ExecutionDeskWorkspace:
    def __init__(self, directory: Path):
        self.directory, self.ledger = Path(directory), EventLedger(directory, "execution-desk", IMPLEMENTATION)

    def run(self, payload: dict[str, Any]) -> Contract:
        operations = {"list": self._list, "draft": self._draft, "plan": self._plan, "start": self._start, "show": self._show, "advance": self._advance,
                      "advance-all": self._advance_all, "replay": self._replay, "post": self._post, "cancel": self._cancel, "remove": self._remove}
        operation = payload.get("operation") if isinstance(payload, dict) else None
        if not isinstance(operation, str) or operation not in operations:
            raise ValueError(f"execution operation must be one of {', '.join(operations)}")
        try:
            data = operations[operation](payload)
        except FileNotFoundError:
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({"assumption_limits": LIMITS, **data, "operation": "execution-desk-"+operation, "trading_approved": False,
                               "classification": "MODEL_ESTIMATE"}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="simulated-execution-programs", classification="MODEL_ESTIMATE" if data else "UNAVAILABLE",
                              scope="workspace.execution-desk", readiness="RESEARCH_ONLY", evidence_state="RESEARCH_OUTPUT",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _held(self, name: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        events = self.ledger.events()
        programs = standing(events)
        if not isinstance(name, str) or name not in programs:
            raise FileNotFoundError("saved program unavailable")
        return events, programs[name]

    def _bars(self, market: dict[str, str], names: list[str], start: date, moment: datetime) -> dict[str, dict[str, dict[str, Any]]]:
        return named_bars(self.directory, **market, names=names, start=datetime(start.year, start.month, start.day, tzinfo=UTC), moment=moment)

    # Planning

    def _draft(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Orders that would take a fund, or nothing at all, to a saved book or to a tracked signal's current weights."""
        from gig.service.book_risk_workspace import BookRiskWorkspace
        from gig.service.fund_workspace import FundWorkspace

        fields = _fields(payload, {"operation", "book", "study_id", "capital", "fund", "strategy", "as_of"}, {"operation"})
        clock = {"as_of": fields["as_of"]} if "as_of" in fields else {}
        if ("book" in fields) == ("study_id" in fields) or ("study_id" in fields) != ("capital" in fields):
            raise ValueError("a draft needs a saved book, or a study and its capital")
        books = BookRiskWorkspace(self.directory)
        if "book" in fields:
            target = books._open(fields["book"])[1]["book"]
        else:
            sized = books._from_signal({"operation": "from-signal", "study_id": fields["study_id"], "capital": fields["capital"], **clock})
            if sized["draft"] is None:
                return {"orders": [], "market": None, "reason": sized["reason"]}
            target = sized["draft"]
        market = {key: target[key] for key in SOURCE}
        wanted: dict[str, int] = {row["instrument_id"]: row["shares"] for row in target["holdings"]}
        held: dict[str, Decimal] = {}
        if "fund" in fields:
            fund = FundWorkspace(self.directory)._valued(FundWorkspace(self.directory)._held(fields["fund"])[1], None, fields.get("as_of"))
            if fund["valuation"] is None:
                return {"orders": [], "market": market, "reason": f"The fund cannot be valued: {fund['not_valued']}."}
            for row in fund["valuation"]["positions"]:
                if row["style"] == "CASH" and row["currency"] == market["currency"] and fields.get("strategy") in (None, row["strategy"]):
                    held[row["instrument_id"]] = held.get(row["instrument_id"], Decimal(0))+Decimal(row["quantity"])
        gaps = {name: wanted.get(name, 0)-int(held.get(name, 0)) for name in sorted({*wanted, *held})}
        orders = [{"instrument_id": name, "shares": gap} for name, gap in gaps.items() if gap]
        return {"orders": orders, "market": market, "reason": None if orders else "The fund already holds the target."}

    def _planned(self, fields: dict[str, Any]) -> tuple[dict[str, str], str, dict[str, Any]]:
        market = {key: fields[key] for key in SOURCE}
        if not isinstance(market["source"], str) or not 0 < len(market["source"]) <= 512 or market["classification"] not in CLASSIFICATIONS:
            raise ValueError("a program needs a stored source and its data class")
        currency(market["currency"])
        orders, terms = orders_from(fields["orders"]), terms_from(fields.get("terms"))
        names = [row["instrument_id"] for row in orders]
        moment = aware_timestamp(datetime.now(UTC) if fields.get("as_of") is None else fields["as_of"])
        rows = self._bars(market, names, date(1990, 1, 1) if moment.year < 2000 else moment.date()-timedelta(days=3600), moment)
        missing = [name for name in names if name not in rows]
        if missing:
            raise NotPlanned(f"no stored bars for {', '.join(missing[:10])}")
        shared = sorted(set.intersection(*(set(days) for days in rows.values())))
        newest = max(max(days) for days in rows.values())
        if len(shared) < 21:
            raise NotPlanned(f"the names share {len(shared)} stored dates and a plan needs 21")
        if shared[-1] != newest:
            raise NotPlanned(f"some names have no bar on {newest}, the newest stored date")
        shared = [day for day in shared if day >= (date.fromisoformat(newest)-timedelta(days=HISTORY_DAYS)).isoformat()]
        if len(shared) < 21:
            raise NotPlanned(f"the names share {len(shared)} recent stored dates and a plan needs 21")
        history = {name: {"closes": [rows[name][day]["close"] for day in shared], "volumes": [float(rows[name][day]["volume"]) for day in shared]} for name in names}
        try:
            return market, newest, plan(orders, history, terms)
        except ValueError as problem:
            raise NotPlanned(str(problem)) from None

    def _plan(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "orders", "terms", "as_of", *SOURCE}, {"operation", "orders", *SOURCE})
        try:
            market, decision, planned = self._planned(fields)
        except NotPlanned as problem:
            return {"plan": None, "refused": str(problem)}
        return {"plan": planned, "market": market, "decision": decision, "refused": None}

    def _start(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name", "orders", "terms", "as_of", *SOURCE}, {"operation", "name", "orders", *SOURCE})
        name = fields["name"]
        if not isinstance(name, str) or name != name.strip() or not 0 < len(name) <= 64 or not name.isprintable():
            raise ValueError("a name must be printable text of 1 to 64 characters without spaces at either end")
        events = self.ledger.events()
        programs = standing(events)
        if name in programs or len(programs) >= MAX_OPEN:
            raise ValueError("this name is in use, or too many programs are kept; remove one first")
        try:
            market, decision, planned = self._planned(fields)
        except NotPlanned as problem:
            return {"plan": None, "refused": str(problem)}
        saved = self.ledger.append({"event": "program", "name": name, "market": market, "decision": decision, "plan": planned}, after=events[-1]["event_id"] if events else "")
        return {**self._shown(standing([*events, saved])[name]), "refused": None}

    # Working

    def _worked(self, row: dict[str, Any]) -> list[dict[str, Any]]:
        return [self.ledger.panel(identity) for identity in row["days"]]

    def _progress(self, name: Any, as_of: Any) -> tuple[dict[str, Any], int]:
        """Work every complete day since the last one. A day waits for each unfinished name, but no longer than five days."""
        events, row = self._held(name)
        if state_of(row) not in {"WAITING", "WORKING"}:
            return row, 0
        moment = aware_timestamp(datetime.now(UTC) if as_of is None else as_of)
        used = self._worked(row)
        last = used[-1]["date"] if used else row["decision"]
        names = [item["instrument_id"] for item in row["plan"]["orders"]]
        bars = self._bars(row["market"], names, date.fromisoformat(last)+timedelta(days=1), moment)
        grid = sorted({day for days in bars.values() for day in days})
        before, added = len(used), 0
        for day in grid:
            if len(used) >= row["plan"]["terms"]["days"]:
                break
            finished = {item["instrument_id"] for item in row["results"]["CHOSEN"]["orders"] if not item["left"]} if row["results"] else set()
            late = [item for item in names if item not in finished and max(bars.get(item, {}), default="") < day]
            if late and (date.fromisoformat(grid[-1])-date.fromisoformat(day)).days <= PATIENCE:
                break
            panel = {"date": day, "bars": {item: {**{key: bars[item][day][key] for key in ("open", "high", "low", "close")}, "volume": float(bars[item][day]["volume"])}
                                           for item in names if day in bars.get(item, {})}}
            used.append(panel)
            results = {style: work(row["plan"], style, used) for style in STYLES}
            saved = self.ledger.append({"event": "day", "name": row["name"], "date": day, "as_of": moment.isoformat(), "panel_sha256": digest(panel), "results": results},
                                       after=events[-1]["event_id"], panel=panel)
            events.append(saved)
            row = standing(events)[row["name"]]
            added = len(used)-before
            if state_of(row) == "FILLED":
                break
        return row, added

    def _shown(self, row: dict[str, Any]) -> dict[str, Any]:
        results, planned = row["results"], row["plan"]
        chosen = results["CHOSEN"] if results else None
        expected = next(item for item in planned["styles"] if item["style"] == "CHOSEN")
        styles = [{"style": item["style"], "expected_cost": item["expected_cost"], "risk": item["risk"], "shortfall": results[item["style"]]["shortfall"] if results else None,
                   "costs": results[item["style"]]["costs"] if results else None, "filled_share": results[item["style"]]["filled_share"] if results else 0.} for item in planned["styles"]]
        return {"name": row["name"], "state": state_of(row), "started_at": row["started_at"], "market": row["market"], "decision": row["decision"], "plan": planned, "result": chosen,
                "surprise": (chosen["shortfall"]-expected["expected_cost"])/expected["risk"] if chosen and expected["risk"] > 0 else None, "comparison": styles,
                "to_post": len(chosen["fills"])-row["posted"] if chosen else 0, "posts": row["posts"]}

    def _list(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        rows = []
        for name, row in sorted(standing(self.ledger.events()).items()):
            result = row["results"]["CHOSEN"] if row["results"] else None
            rows.append({"name": name, "state": state_of(row), "orders": len(row["plan"]["orders"]), "value": row["plan"]["total_value"], "currency": row["market"]["currency"], "decision": row["decision"],
                         "filled_share": result["filled_share"] if result else 0., "shortfall_bps": result["shortfall_bps"] if result else None, "days": result["days"] if result else 0,
                         "of_days": row["plan"]["terms"]["days"], "to_post": len(result["fills"])-row["posted"] if result else 0})
        return {"programs": rows}

    def _show(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._shown(self._held(_fields(payload, {"operation", "name"}, {"operation", "name"})["name"])[1])

    def _advance(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name", "as_of"}, {"operation", "name"})
        row, added = self._progress(fields["name"], fields.get("as_of"))
        return {**self._shown(row), "days_added": added}

    def _advance_all(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Advance every open program. One that fails is reported and does not stop the rest."""
        fields = _fields(payload, {"operation", "as_of"}, {"operation"})
        rows: list[dict[str, Any]] = []
        for name, before in sorted(standing(self.ledger.events()).items()):
            if state_of(before) not in {"WAITING", "WORKING"}:
                continue
            try:
                row, added = self._progress(name, fields.get("as_of"))
                rows.append({"name": name, "state": state_of(row), "days_added": added, "reason": None})
            except ValueError as problem:
                rows.append({"name": name, "state": "NOT_ADVANCED", "days_added": 0, "reason": str(problem)[:300]})
        return {"programs": rows, "need_attention": sum(row["state"] in {"NOT_ADVANCED", "PARTLY_FILLED"} for row in rows)}

    def _replay(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Fill the saved schedules again from the saved bars."""
        _, row = self._held(_fields(payload, {"operation", "name"}, {"operation", "name"})["name"])
        used = self._worked(row)
        if used and dumps({style: work(row["plan"], style, used) for style in STYLES}) != dumps(row["results"]):
            raise ValueError("execution program replay changed")
        return {**self._shown(row), "replay_state": "REPRODUCED_FROM_SAVED_BARS" if used else "NOTHING_FILLED_YET"}

    # After the fills

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Record the fills not yet posted as trades of a simulated fund, with their costs as the fee."""
        from gig.service.fund_workspace import FundWorkspace

        fields = _fields(payload, {"operation", "name", "fund", "strategy"}, {"operation", "name", "fund", "strategy"})
        events, row = self._held(fields["name"])
        fills = row["results"]["CHOSEN"]["fills"][row["posted"]:] if row["results"] else []
        if not fills:
            return {**self._shown(row), "refused": "every fill has been posted already" if row["posted"] else "nothing has been filled yet"}
        funds = FundWorkspace(self.directory)
        fund = funds._held(fields["fund"])[1]
        trades = [{"kind": "TRADE", "date": fill["date"], "strategy": fields["strategy"], "instrument_id": fill["instrument_id"], "currency": row["market"]["currency"], "style": "CASH", "multiplier": "1",
                   "quantity": str(fill["shares"]), "price": format(Decimal(str(round(fill["price"], 6))), "f"), "fee": format(Decimal(str(round(fill["cost"], 2))), "f")} for fill in fills]
        # A post interrupted after the fund was written must not book the same fills twice.
        known = [{key: item[key] for key in trades[0]} for item in fund["entries"] if item["kind"] == "TRADE"]
        new = [trade for trade in trades if trade not in known]
        if new:
            found = funds._record({"operation": "record", "name": fields["fund"], "entries": new})
            if found["refused"]:
                return {**self._shown(row), "refused": found["refused"]}
        saved = self.ledger.append({"event": "posted", "name": row["name"], "fund": fields["fund"], "strategy": fields["strategy"], "fills": len(fills), "through": row["posted"]+len(fills)},
                                   after=events[-1]["event_id"])
        return {**self._shown(standing([*events, saved])[row["name"]]), "refused": None}

    def _cancel(self, payload: dict[str, Any]) -> dict[str, Any]:
        events, row = self._held(_fields(payload, {"operation", "name"}, {"operation", "name"})["name"])
        if state_of(row) not in {"WAITING", "WORKING"}:
            raise ValueError("this program is not open")
        saved = self.ledger.append({"event": "cancel", "name": row["name"]}, after=events[-1]["event_id"])
        return self._shown(standing([*events, saved])[row["name"]])

    def _remove(self, payload: dict[str, Any]) -> dict[str, Any]:
        events, row = self._held(_fields(payload, {"operation", "name"}, {"operation", "name"})["name"])
        if state_of(row) in {"WAITING", "WORKING"}:
            raise ValueError("cancel this program first")
        self.ledger.append({"event": "remove", "name": row["name"]}, after=events[-1]["event_id"])
        return {"name": row["name"], "removed": True}


def main(argv: list[str] | None = None) -> int:
    """Advance every open program once and exit, for use from any scheduler. The exit code is 1 if one ended partly filled or could not be advanced."""
    parser = argparse.ArgumentParser(prog="python -m gig.service.execution_desk_workspace", description=main.__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--as-of", help="data cutoff with a timezone; the default is now")
    options = parser.parse_args(argv)
    payload = {"operation": "advance-all", **({"as_of": options.as_of} if options.as_of else {})}
    data = ExecutionDeskWorkspace(options.state_dir).run(payload).to_dict()["data"]
    print(json.dumps(data, sort_keys=True))
    return int(bool(data["need_attention"]))


if __name__ == "__main__":
    raise SystemExit(main())
