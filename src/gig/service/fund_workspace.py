"""Research funds kept as an append-only record: entries, official NAVs with the prices they used, and statement checks.

An official NAV freezes its period. Nothing dated on or before it can be added or removed, and the stored closes it
used are kept with it, so a bar revised later cannot change it. A later correction is a new entry with a later date.
This keeps simulated books. It is not a book of record, and no order or payment is prepared.
"""
from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from gig.data.validated import CLASSIFICATIONS
from gig.portfolio.fund_accounting import _text, fund_returns
from gig.portfolio.fund_book import NotValued, admit_entry, admit_terms, rebuild, reconcile, report
from gig.research.persisted_data import DatasetUnavailable, _read_bars, admit_request, digest
from gig.service.contracts import Contract, State
from gig.service.event_ledger import EventLedger
from gig.service.serialization import dumps, loads, public_error
from gig.service.workspace import _fields
from gig.timestamps import aware_timestamp

IMPLEMENTATION = "gig.fund-books.v1"
MAX_FUNDS, MAX_ENTRIES, MAX_BATCH, SHOWN = 16, 5000, 500, 200
LIMITS = ("SIMULATED_BOOKS_NOT_A_BOOK_OF_RECORD. ONE_SHARE_CLASS_WITHOUT_EQUALIZATION. FEES_CHARGED_AT_EACH_OFFICIAL_NAV. "
          "FINANCING_ACCRUES_ON_THE_LAST_PRICED_BALANCE_OVER_360_DAYS. TAX_AND_SETTLEMENT_LAG_NOT_MODELED")


def _name(value: Any) -> str:
    if not isinstance(value, str) or value != value.strip() or not 0 < len(value) <= 64 or not value.isprintable():
        raise ValueError("a name must be printable text of 1 to 64 characters without spaces at either end")
    return value


def standing(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Every open fund with its live entries, official NAVs and statement checks."""
    funds: dict[str, dict[str, Any]] = {}
    for event in events:
        kind, name = event["event"], event["name"]
        if kind == "fund":
            funds[name] = {"name": name, "opened_at": event["at"], "fund": event["fund"], "entries": [], "strikes": [], "checks": []}
        elif kind == "entries":
            funds[name]["entries"] += [{**row, "entry_id": f"{event['event_id'][:16]}-{place}"} for place, row in enumerate(event["rows"])]
        elif kind == "void":
            gone = set(event["entry_ids"])
            funds[name]["entries"] = [row for row in funds[name]["entries"] if row["entry_id"] not in gone]
        elif kind == "strike":
            funds[name]["strikes"].append({key: event[key] for key in ("at", "as_of", "date", "panel_sha256", "result")})
        elif kind == "statement":
            funds[name]["checks"].append({key: event[key] for key in ("at", "as_of", "result")})
        else:
            funds.pop(name)
    return funds


class FundWorkspace:
    def __init__(self, directory: Path):
        self.directory, self.ledger = Path(directory), EventLedger(directory, "fund-books", IMPLEMENTATION)

    def run(self, payload: dict[str, Any]) -> Contract:
        operations = {"list": self._list, "open": self._open_fund, "record": self._record, "void": self._void, "value": self._value, "strike": self._strike,
                      "reconcile": self._reconcile, "value-all": self._value_all, "replay": self._replay, "close": self._close}
        operation = payload.get("operation") if isinstance(payload, dict) else None
        if not isinstance(operation, str) or operation not in operations:
            raise ValueError(f"fund operation must be one of {', '.join(operations)}")
        try:
            data = operations[operation](payload)
        except FileNotFoundError:
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({"assumption_limits": LIMITS, **data, "operation": "fund-"+operation, "trading_approved": False,
                               "classification": "MODEL_ESTIMATE"}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="simulated-fund-books", classification="MODEL_ESTIMATE" if data else "UNAVAILABLE",
                              scope="workspace.fund", readiness="RESEARCH_ONLY", evidence_state="RESEARCH_OUTPUT",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _held(self, name: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        events = self.ledger.events()
        funds = standing(events)
        if not isinstance(name, str) or name not in funds:
            raise FileNotFoundError("saved fund unavailable")
        return events, funds[name]

    # Prices

    def _stored(self, fund: dict[str, Any], names: dict[str, str], start: date, moment: datetime) -> dict[str, dict[str, str]]:
        """The newest known raw close of each name on each date since ``start``."""
        found: dict[str, dict[str, tuple[Any, Any, str]]] = {}
        if fund["source"] is None:
            return {}
        for code in sorted(set(names.values())):
            wanted = sorted(name for name, its in names.items() if its == code)
            begin = datetime(start.year, start.month, start.day, tzinfo=UTC)
            if begin >= moment:
                continue
            request = admit_request({"source": fund["source"], "classification": fund["classification"], "currency": code, "universe_id": "fund", "start": begin.isoformat(),
                                     "end": moment.isoformat(), "as_of": moment.isoformat(), "decision_delay_seconds": 0, "horizon": 1, "lookback": 2, "adjustment": "RAW"})
            try:
                rows = _read_bars(self.directory.absolute(), request, names=wanted)
            except DatasetUnavailable:
                continue
            for row in rows:
                at, known = aware_timestamp(row["timestamp"]), aware_timestamp(row["available_at"])
                days = found.setdefault(row["instrument_id"], {})
                key = at.date().isoformat()
                if key not in days or (at, known) > days[key][:2]:
                    days[key] = (at, known, format(Decimal(str(row["close"])), "f"))
        return {name: {day: price for day, (_, _, price) in sorted(rows.items())} for name, rows in found.items()}

    def _frozen(self, row: dict[str, Any]) -> dict[str, dict[str, str]]:
        closes: dict[str, dict[str, str]] = {}
        for strike in row["strikes"]:
            for name, days in self.ledger.panel(strike["panel_sha256"])["closes"].items():
                closes.setdefault(name, {}).update(days)
        return closes

    def _closes(self, row: dict[str, Any], entries: list[dict[str, Any]], moment: datetime) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
        """Closes frozen by official NAVs, and stored closes for what came after the last one."""
        frozen = self._frozen(row)
        names = {item["instrument_id"]: item["currency"] for item in entries if item["kind"] == "TRADE"}
        if not names:
            return frozen, {}
        last = date.fromisoformat(row["strikes"][-1]["date"]) if row["strikes"] else None
        start = last or date.fromisoformat(min(item["date"] for item in entries))
        live = self._stored(row["fund"], names, start-timedelta(days=row["fund"]["terms"]["stale_days"]), moment)
        if last is not None:
            # A name first traded later may lean on a close from just before; one already in the closed period may not gain any.
            old = {item["instrument_id"] for item in entries if item["kind"] == "TRADE" and item["date"] <= last.isoformat()}
            live = {name: {day: price for day, price in days.items() if day > last.isoformat() or name not in old} for name, days in live.items()}
        return frozen, live

    @staticmethod
    def _merged(*sources: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
        found: dict[str, dict[str, str]] = {}
        for source in sources:
            for name, days in source.items():
                found.setdefault(name, {}).update(days)
        return found

    def _rebuilt(self, row: dict[str, Any], closes: dict[str, dict[str, str]], through: str, *, entries: list[dict[str, Any]] | None = None, strike: bool = False,
                 priced: bool = True) -> dict[str, Any]:
        dates = [item["date"] for item in row["strikes"]]+([through] if strike else [])
        result = rebuild(row["fund"]["terms"], row["entries"] if entries is None else entries, closes, dates, through, priced=priced)
        for saved, again in zip(row["strikes"], result["book"].struck, strict=False):
            if dumps(saved["result"]) != dumps({key: value for key, value in again.items() if not key.startswith("exact_")}):
                raise ArithmeticError("an official NAV no longer reproduces")
        return result

    # Operations

    def _list(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        rows = []
        for name, row in sorted(standing(self.ledger.events()).items()):
            last = row["strikes"][-1]["result"] if row["strikes"] else None
            rows.append({"name": name, "base_currency": row["fund"]["terms"]["base_currency"], "entries": len(row["entries"]), "official_navs": len(row["strikes"]),
                         "last_nav": last["nav"] if last else None, "unit_price": last["unit_price"] if last else None, "last_date": last["date"] if last else None,
                         "statement": row["checks"][-1]["result"]["state"] if row["checks"] else "NOT_CHECKED"})
        return {"funds": rows}

    def _open_fund(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name", "terms", "source", "classification"}, {"operation", "name", "terms"})
        name, source, kind = _name(fields["name"]), fields.get("source"), fields.get("classification")
        if (source is None) != (kind is None) or (source is not None and (not isinstance(source, str) or not 0 < len(source) <= 512 or kind not in CLASSIFICATIONS)):
            raise ValueError("stored prices need both a source and its data class")
        events = self.ledger.events()
        funds = standing(events)
        if name in funds or len(funds) >= MAX_FUNDS:
            raise ValueError("this name is in use, or too many funds are open; close one first")
        saved = self.ledger.append({"event": "fund", "name": name, "fund": {"terms": admit_terms(fields["terms"]), "source": source, "classification": kind}},
                                   after=events[-1]["event_id"] if events else "")
        return self._shown(standing([*events, saved])[name], None)

    def _fits(self, row: dict[str, Any], entries: list[dict[str, Any]]) -> str | None:
        """Why these entries cannot stand together, or None. Prices are not needed for that, but exchange rates are."""
        if not entries:
            return None
        through = max([item["date"] for item in entries]+[item["date"] for item in row["strikes"]])
        try:
            self._rebuilt(row, self._frozen(row), through, entries=entries, priced=False)
        except ArithmeticError:
            raise
        except ValueError as problem:
            return str(problem)
        return None

    def _record(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name", "entries"}, {"operation", "name", "entries"})
        events, row = self._held(fields["name"])
        if not isinstance(fields["entries"], list) or not 1 <= len(fields["entries"]) <= MAX_BATCH or len(row["entries"])+len(fields["entries"]) > MAX_ENTRIES:
            raise ValueError(f"record 1 to {MAX_BATCH} entries at once, and at most {MAX_ENTRIES} in a fund")
        locked, latest = row["strikes"][-1]["date"] if row["strikes"] else "", (datetime.now(UTC)+timedelta(days=1)).date().isoformat()
        rows = []
        for place, item in enumerate(fields["entries"], 1):
            try:
                found = admit_entry(item)
                if found["date"] <= locked:
                    raise ValueError(f"{found['date']} is closed by the official NAV of {locked}; date a correction after it")
                if found["date"] > latest:
                    raise ValueError(f"{found['date']} is in the future")
            except ValueError as wrong:
                return {"name": row["name"], "recorded": 0, "refused": f"entry {place}: {wrong}"}
            rows.append(found)
        problem = self._fits(row, [*row["entries"], *rows])
        if problem:
            return {"name": row["name"], "recorded": 0, "refused": problem}
        self.ledger.append({"event": "entries", "name": row["name"], "rows": rows}, after=events[-1]["event_id"])
        return {"name": row["name"], "recorded": len(rows), "refused": None}

    def _void(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name", "entry_ids"}, {"operation", "name", "entry_ids"})
        events, row = self._held(fields["name"])
        wanted = fields["entry_ids"]
        known = {item["entry_id"]: item for item in row["entries"]}
        if not isinstance(wanted, list) or not 1 <= len(wanted) <= MAX_BATCH or any(not isinstance(item, str) or item not in known for item in wanted) or len(set(wanted)) != len(wanted):
            raise ValueError("name entries of this fund to remove, once each")
        locked = row["strikes"][-1]["date"] if row["strikes"] else ""
        if any(known[item]["date"] <= locked for item in wanted):
            return {"name": row["name"], "removed": 0, "refused": f"an entry is closed by the official NAV of {locked}"}
        problem = self._fits(row, [item for item in row["entries"] if item["entry_id"] not in set(wanted)])
        if problem:
            return {"name": row["name"], "removed": 0, "refused": problem}
        self.ledger.append({"event": "void", "name": row["name"], "entry_ids": wanted}, after=events[-1]["event_id"])
        return {"name": row["name"], "removed": len(wanted), "refused": None}

    def _priced(self, row: dict[str, Any], day: Any, as_of: Any, *, strike: bool = False) -> tuple[dict[str, Any], dict[str, dict[str, str]], datetime]:
        moment = aware_timestamp(datetime.now(UTC) if as_of is None else as_of)
        if not row["entries"]:
            raise NotValued("nothing has been recorded yet")
        frozen, live = self._closes(row, row["entries"], moment)
        if day is None:
            day = max([item["date"] for item in row["entries"]]+[item["date"] for item in row["strikes"]]+[max(days) for days in live.values() if days])
        elif not isinstance(day, str) or (date.fromisoformat(day) > moment.date()+timedelta(days=1)) or (row["strikes"] and day < row["strikes"][-1]["date"]):
            raise NotValued("choose a date from the last official NAV up to the data cutoff")
        used = {name: kept for name, days in live.items() if (kept := {at: price for at, price in days.items() if at <= day})}
        return self._rebuilt(row, self._merged(frozen, used), day, strike=strike), used, moment

    def _shown(self, row: dict[str, Any], valuation: dict[str, Any] | None, reason: str | None = None) -> dict[str, Any]:
        locked = row["strikes"][-1]["date"] if row["strikes"] else ""
        performance = None
        if len(row["strikes"]) > 1:
            results = [item["result"] for item in row["strikes"]]
            flows = [{"date": item["date"], "amount": format(Decimal(item["contributed"])-Decimal(item["redeemed"]), "f")} for item in results[1:-1]
                     if Decimal(item["contributed"]) != Decimal(item["redeemed"])]
            performance = fund_returns([{"date": item["date"], "value": item["nav_before_dealing"] if place else item["nav"]} for place, item in enumerate(results)], flows=flows)
        return {"name": row["name"], "fund": row["fund"], "opened_at": row["opened_at"], "entry_count": len(row["entries"]),
                "entries": [{**item, "closed": item["date"] <= locked} for item in sorted(row["entries"], key=lambda item: item["date"])[-SHOWN:]][::-1],
                "valuation": valuation, "not_valued": reason, "performance": performance, "checks": row["checks"][-50:][::-1]}

    def _valued(self, row: dict[str, Any], day: Any, as_of: Any) -> dict[str, Any]:
        try:
            result, _, _ = self._priced(row, day, as_of)
        except NotValued as problem:
            return self._shown(row, None, str(problem))
        return self._shown(row, report(result))

    def _value(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name", "date", "as_of"}, {"operation", "name"})
        return self._valued(self._held(fields["name"])[1], fields.get("date"), fields.get("as_of"))

    def _strike(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name", "date", "as_of"}, {"operation", "name", "date"})
        events, row = self._held(fields["name"])
        if row["strikes"] and isinstance(fields["date"], str) and fields["date"] <= row["strikes"][-1]["date"]:
            return {"name": row["name"], "struck": None, "refused": f"the NAV of {row['strikes'][-1]['date']} is already official"}
        try:
            result, used, moment = self._priced(row, fields["date"], fields.get("as_of"), strike=True)
        except ArithmeticError:
            raise
        except ValueError as problem:
            return {"name": row["name"], "struck": None, "refused": str(problem)}
        official = {key: value for key, value in result["book"].struck[-1].items() if not key.startswith("exact_")}
        panel = {"closes": used}
        self.ledger.append({"event": "strike", "name": row["name"], "date": fields["date"], "as_of": moment.isoformat(), "panel_sha256": digest(panel), "result": official},
                           after=events[-1]["event_id"], panel=panel)
        return {"name": row["name"], "struck": official, "refused": None}

    def _reconcile(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name", "date", "as_of", "statement", "tolerance"}, {"operation", "name", "statement"})
        events, row = self._held(fields["name"])
        try:
            result, _, moment = self._priced(row, fields.get("date"), fields.get("as_of"))
        except NotValued as problem:
            return {"name": row["name"], "statement": None, "refused": str(problem)}
        found = reconcile(result, fields["statement"], tolerance=fields.get("tolerance", "0.01"))
        self.ledger.append({"event": "statement", "name": row["name"], "as_of": moment.isoformat(), "statement": loads(dumps(fields["statement"])), "result": found},
                           after=events[-1]["event_id"])
        return {"name": row["name"], "statement": found, "refused": None}

    def _value_all(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Value every fund at its newest date. One that cannot be valued is reported and does not stop the rest."""
        fields = _fields(payload, {"operation", "as_of"}, {"operation"})
        rows = []
        for name, row in sorted(standing(self.ledger.events()).items()):
            found = self._valued(row, None, fields.get("as_of"))
            value = found["valuation"]
            over = [item["limit"] for item in value["limits"] if item["state"] == "OVER"] if value else []
            attention = [*over, *(["MARGIN_CALL"] if value and value["margin"] and value["margin"]["state"] == "CALL" else []),
                         *(["STATEMENT_BREAKS"] if row["checks"] and row["checks"][-1]["result"]["state"] == "BREAKS" else []), *([] if value else ["NOT_VALUED"])]
            rows.append({"name": name, "date": value["date"] if value else None, "nav": value["nav"] if value else None, "unit_price": value["unit_price"] if value else None,
                         "attention": attention, "reason": found["not_valued"]})
        return {"funds": rows, "need_attention": sum(bool(row["attention"]) for row in rows)}

    def _replay(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Reproduce every official NAV from its frozen prices, and list stored closes revised since the last one."""
        fields = _fields(payload, {"operation", "name", "as_of"}, {"operation", "name"})
        _, row = self._held(fields["name"])
        if not row["strikes"]:
            return {"name": row["name"], "reproduced": 0, "revised_prices": [], "effect": None}
        last = row["strikes"][-1]["date"]
        result = self._rebuilt(row, self._frozen(row), last)
        moment = aware_timestamp(datetime.now(UTC) if fields.get("as_of") is None else fields["as_of"])
        held = {item["instrument_id"]: item for item in result["valued"]["positions"]}
        by_hand = {(item["instrument_id"], item["date"]) for item in row["entries"] if item["kind"] == "PRICE"}
        since = date.fromisoformat(last)-timedelta(days=row["fund"]["terms"]["stale_days"])
        now = self._stored(row["fund"], {name: item["currency"] for name, item in held.items()}, since, moment)
        revised, effect = [], Fraction()
        for item in result["valued"]["positions"]:
            name, seen = item["instrument_id"], item["priced_on"]
            current = now.get(name, {}).get(seen)
            if current is None or (name, seen) in by_hand or not item["price"] or Fraction(current) == item["price"]:
                continue
            change = item["exposure"]/item["price"]*(Fraction(current)-item["price"])
            effect += change
            revised.append({"strategy": item["strategy"], "instrument_id": name, "date": seen, "used": _text(item["price"]), "now": _text(Fraction(current)), "effect": _text(change, 2)})
        return {"name": row["name"], "reproduced": len(row["strikes"]), "last_date": last, "revised_prices": revised, "effect": _text(effect, 2)}

    def _close(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name"}, {"operation", "name"})
        events, row = self._held(fields["name"])
        self.ledger.append({"event": "close", "name": row["name"]}, after=events[-1]["event_id"])
        return {"name": row["name"], "closed": True}


def main(argv: list[str] | None = None) -> int:
    """Value every fund once and exit, for use from any scheduler. The exit code is 1 if one needs attention or could not be valued."""
    parser = argparse.ArgumentParser(prog="python -m gig.service.fund_workspace", description=main.__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--as-of", help="data cutoff with a timezone; the default is now")
    options = parser.parse_args(argv)
    payload = {"operation": "value-all", **({"as_of": options.as_of} if options.as_of else {})}
    data = FundWorkspace(options.state_dir).run(payload).to_dict()["data"]
    print(json.dumps(data, sort_keys=True))
    return int(bool(data["need_attention"]))


if __name__ == "__main__":
    raise SystemExit(main())
