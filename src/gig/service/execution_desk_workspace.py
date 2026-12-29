"""Simulated execution programs: orders planned on stored bars, filled on the bars that follow, and posted to a simulated fund.

Each day's fills are recorded with the bars they used, so a bar revised later cannot change them. Nothing here reaches a broker.
"""
from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from gig.data.validated import CLASSIFICATIONS
from gig.execution.program import LIMITS, MAX_ORDERS, STYLES, orders_from, plan, terms_from, work
from gig.portfolio.fund_book import currency
from gig.research.persisted_data import digest, named_bars, newest_bar
from gig.service.contracts import Contract, State
from gig.service.event_ledger import EventLedger
from gig.service.serialization import dumps, public_error
from gig.service.workspace import _fields
from gig.timestamps import aware_timestamp

IMPLEMENTATION = "gig.execution-programs.v1"
MAX_KEPT, HISTORY_DAYS, PATIENCE = 32, 260, 5
SOURCE = {"source", "classification", "currency"}


class NotPlanned(ValueError):
    """Stored bars cannot support a plan or a draft."""


def standing(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Every program with the bars it has worked and the fills already posted."""
    found: dict[str, dict[str, Any]] = {}
    for event in events:
        kind, name = event["event"], event["name"]
        if kind == "program":
            found[name] = {**{key: event[key] for key in ("name", "market", "decision", "plan")}, "id": event["event_id"], "started_at": event["at"], "panels": [], "fills": [], "results": None, "posted": 0, "posts": [], "canceled": False}
        elif kind == "days":
            found[name]["panels"].append(event["panel_sha256"])
            found[name]["fills"] += event["fills"]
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


def is_open(row: dict[str, Any]) -> bool:
    """Whether later days still matter. The other two schedules run on after the chosen one is filled, so that all three can be compared."""
    results = row["results"]
    return not row["canceled"] and (results is None or (results["CHOSEN"]["days"] < row["plan"]["terms"]["days"] and not all(found["complete"] for found in results.values())))


def _results(planned: dict[str, Any], used: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The outcome of each schedule on these days, and the fills of the chosen one."""
    found = {style: work(planned, style, used) for style in STYLES}
    fills = found["CHOSEN"].pop("fills")
    return {style: result if style == "CHOSEN" else {key: result[key] for key in ("shortfall", "costs", "filled_share", "complete")} for style, result in found.items()}, fills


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

    def _bars(self, market: dict[str, Any], names: list[str], start: date, moment: datetime, end: date | None = None) -> dict[str, dict[str, dict[str, Any]]]:
        return named_bars(self.directory, **market, names=names, start=datetime.combine(start, time(), UTC), moment=moment, end=None if end is None else datetime.combine(end, time.max, UTC))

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
        if len(orders) > MAX_ORDERS:
            return {"orders": [], "market": market, "reason": f"This needs {len(orders)} orders and a program takes {MAX_ORDERS}."}
        return {"orders": orders, "market": market, "reason": None if orders else "The fund already holds the target."}

    def _planned(self, fields: dict[str, Any]) -> tuple[dict[str, str], str, dict[str, Any]]:
        market = {key: fields[key] for key in SOURCE}
        if not isinstance(market["source"], str) or not 0 < len(market["source"]) <= 512 or market["classification"] not in CLASSIFICATIONS:
            raise ValueError("a program needs a stored source and its data class")
        currency(market["currency"])
        orders, terms = orders_from(fields["orders"]), terms_from(fields.get("terms"))
        names = [row["instrument_id"] for row in orders]
        moment = aware_timestamp(datetime.now(UTC) if fields.get("as_of") is None else fields["as_of"])
        last = newest_bar(self.directory, **market, names=names, moment=moment)
        if last is None:
            raise NotPlanned("no bars are stored for these names at the cutoff")
        rows = self._bars(market, names, last.date()-timedelta(days=HISTORY_DAYS), moment)
        missing = [name for name in names if name not in rows]
        if missing:
            raise NotPlanned(f"no stored bars for {', '.join(missing[:10])}")
        shared = sorted(set.intersection(*(set(days) for days in rows.values())))
        newest = max(max(days) for days in rows.values())
        if len(shared) < 21:
            raise NotPlanned(f"the names share {len(shared)} recent stored dates and a plan needs 21")
        if shared[-1] != newest:
            raise NotPlanned(f"some names have no bar on {newest}, the newest stored date")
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
        if name in programs or len(programs) >= MAX_KEPT:
            raise ValueError("this name is in use, or too many programs are kept; remove one first")
        try:
            market, decision, planned = self._planned(fields)
        except NotPlanned as problem:
            return {"plan": None, "refused": str(problem)}
        saved = self.ledger.append({"event": "program", "name": name, "market": market, "decision": decision, "plan": planned}, after=events[-1]["event_id"] if events else "")
        return {**self._shown(standing([*events, saved])[name]), "refused": None}

    # Working

    def _worked(self, row: dict[str, Any]) -> list[dict[str, Any]]:
        return [day for identity in row["panels"] for day in self.ledger.panel(identity)["days"]]

    def _progress(self, name: Any, as_of: Any) -> tuple[dict[str, Any], int]:
        """Work every complete day since the last one. A day waits for each unfinished name, but no longer than five days."""
        events, row = self._held(name)
        if not is_open(row):
            return row, 0
        moment = aware_timestamp(datetime.now(UTC) if as_of is None else as_of)
        used = self._worked(row)
        before, days = len(used), int(row["plan"]["terms"]["days"])
        start = date.fromisoformat(used[-1]["date"] if used else row["decision"])+timedelta(days=1)
        names = [item["instrument_id"] for item in row["plan"]["orders"]]
        # Read a bounded stretch first; an archive with a longer hole in it is read to the cutoff.
        bars = self._bars(row["market"], names, start, moment, start+timedelta(days=30+10*(days-before))) or self._bars(row["market"], names, start, moment)
        grid = sorted({day for its in bars.values() for day in its})
        results, fills = _results(row["plan"], used)
        for day in grid:
            if len(used) >= days or all(found["complete"] for found in results.values()):
                break
            late = [item["instrument_id"] for item in results["CHOSEN"]["orders"] if item["left"] and max(bars.get(item["instrument_id"], {}), default="") < day]
            if late and (moment.date()-date.fromisoformat(day)).days <= PATIENCE:
                break
            used.append({"date": day, "bars": {item: {key: float(bars[item][day][key]) for key in ("open", "high", "low", "close", "volume")} for item in names if day in bars.get(item, {})}})
            results, fills = _results(row["plan"], used)
        if len(used) == before:
            return row, 0
        panel = {"days": used[before:]}
        saved = self.ledger.append({"event": "days", "name": row["name"], "as_of": moment.isoformat(), "panel_sha256": digest(panel), "fills": fills[len(row["fills"]):], "results": results},
                                   after=events[-1]["event_id"], panel=panel)
        return standing([*events, saved])[row["name"]], len(used)-before

    def _shown(self, row: dict[str, Any]) -> dict[str, Any]:
        results, planned = row["results"], row["plan"]
        chosen = results["CHOSEN"] if results else None
        expected = next(item for item in planned["styles"] if item["style"] == "CHOSEN")
        styles = [{"style": item["style"], "expected_cost": item["expected_cost"], "risk": item["risk"], "shortfall": results[item["style"]]["shortfall"] if results else None,
                   "costs": results[item["style"]]["costs"] if results else None, "filled_share": results[item["style"]]["filled_share"] if results else 0.} for item in planned["styles"]]
        return {"name": row["name"], "state": state_of(row), "started_at": row["started_at"], "market": row["market"], "decision": row["decision"], "plan": planned, "result": chosen,
                "surprise": (chosen["shortfall"]-expected["expected_cost"])/expected["risk"] if chosen and expected["risk"] > 0 else None, "comparison": styles,
                "to_post": len(row["fills"])-row["posted"], "fills": row["fills"], "open": is_open(row), "posts": row["posts"]}

    def _list(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        rows = []
        for name, row in sorted(standing(self.ledger.events()).items()):
            result = row["results"]["CHOSEN"] if row["results"] else None
            rows.append({"name": name, "state": state_of(row), "orders": len(row["plan"]["orders"]), "value": row["plan"]["total_value"], "currency": row["market"]["currency"], "decision": row["decision"],
                         "filled_share": result["filled_share"] if result else 0., "shortfall_bps": result["shortfall_bps"] if result else None, "days": result["days"] if result else 0,
                         "of_days": row["plan"]["terms"]["days"], "to_post": len(row["fills"])-row["posted"], "open": is_open(row)})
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
            if not is_open(before):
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
        if used and dumps(list(_results(row["plan"], used))) != dumps([row["results"], row["fills"]]):
            raise ValueError("execution program replay changed")
        return {**self._shown(row), "replay_state": "REPRODUCED_FROM_SAVED_BARS" if used else "NOTHING_FILLED_YET"}

    # After the fills

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Record the fills not yet posted as trades of a simulated fund, with their costs as the fee."""
        from gig.service.fund_workspace import FundWorkspace
        from gig.service.fund_workspace import standing as standing_funds

        fields = _fields(payload, {"operation", "name", "fund", "strategy"}, {"operation", "name", "fund", "strategy"})
        events, row = self._held(fields["name"])
        funds = FundWorkspace(self.directory)

        def note(through: int, fund: str, strategy: str) -> None:
            events.append(self.ledger.append({"event": "posted", "name": fields["name"], "fund": fund, "strategy": strategy, "fills": through-row["posted"], "through": through}, after=events[-1]["event_id"]))

        # A post interrupted after the fund was written is known to the fund, so the same fills are never booked twice.
        for name, held in standing_funds(funds.ledger.events()).items():
            known = held["posted"].get(row["id"])
            if known and known["through"] > row["posted"]:
                note(known["through"], name, known["strategy"])
                row = standing(events)[fields["name"]]
        fills = row["fills"][row["posted"]:]
        if not fills:
            return {**self._shown(row), "refused": "every fill so far has been posted" if row["posted"] else "nothing has been filled yet"}
        trades = [{"kind": "TRADE", "date": fill["date"], "strategy": fields["strategy"], "instrument_id": fill["instrument_id"], "currency": row["market"]["currency"],
                   "quantity": str(fill["shares"]), "price": format(Decimal(str(round(fill["price"], 6))), "f"), "fee": format(Decimal(str(round(fill["cost"], 2))), "f")} for fill in fills]
        found = funds._record({"operation": "record", "name": fields["fund"], "entries": trades}, program={"id": row["id"], "through": len(row["fills"]), "strategy": fields["strategy"]})
        if found["refused"]:
            return {**self._shown(row), "refused": found["refused"]}
        note(len(row["fills"]), fields["fund"], fields["strategy"])
        return {**self._shown(standing(events)[row["name"]]), "refused": None}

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
