"""Option structures priced on stored chains, saved with their entry quotes and marked on later chains.

A mark closes every leg on paper at the quote it would get: longs at the bid, shorts at the ask.
A leg that has expired settles at the underlying's price in the first chain stored within a day of expiry.
Nothing here trades, and no exercise or assignment instruction is prepared.
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from gig import checks
from gig.options.builder import LIMITS, evaluate, greeks, read_chain, search
from gig.service.contracts import Contract, State
from gig.service.event_ledger import EventLedger
from gig.service.options_workspace import OptionsWorkspace
from gig.service.serialization import dumps, public_error
from gig.service.workspace import _fields
from gig.timestamps import aware_timestamp

IMPLEMENTATION = "gig.options-desk.v1"
MAX_OPEN = 64
TERMS = {"snapshot_id", "rate", "legs", "shares", "fee"}
MARKED = ("state", "reasons", "exit_profit", "middle_profit", "spot", "days_to_next_expiry")


class NotMarked(ValueError):
    """A later chain exists but cannot price every leg."""


def standing(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Every open structure with its entry and the marks recorded since."""
    found: dict[str, dict[str, Any]] = {}
    for event in events:
        if event["event"] == "open":
            found[event["name"]] = {**{key: event[key] for key in ("name", "terms", "entry", "underlying", "review")}, "saved_at": event["at"], "marks": []}
        elif event["event"] == "mark":
            found[event["name"]]["marks"].append({key: event[key] for key in ("at", "snapshot_id", "observed_at", "mark")})
        else:
            found.pop(event["name"])
    return found


class OptionsDeskWorkspace:
    def __init__(self, directory: Path):
        self.chains, self.ledger = OptionsWorkspace(directory), EventLedger(directory, "options-desk", IMPLEMENTATION)

    def run(self, payload: dict[str, Any]) -> Contract:
        operations = {"chains": self._chains, "chain": self._chain, "price": self._price, "find": self._find, "save": self._save, "list": self._list,
                      "show": self._show, "mark": self._mark, "mark-all": self._mark_all, "replay": self._replay, "close": self._close}
        operation = payload.get("operation") if isinstance(payload, dict) else None
        if not isinstance(operation, str) or operation not in operations:
            raise ValueError(f"options desk operation must be one of {', '.join(operations)}")
        try:
            data = operations[operation](payload)
        except FileNotFoundError:
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({"assumption_limits": LIMITS, **data, "operation": "options-desk-"+operation, "trading_approved": False,
                               "classification": "MODEL_ESTIMATE"}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="stored-option-chains", classification="MODEL_ESTIMATE" if data else "UNAVAILABLE",
                              scope="workspace.options-desk", readiness="RESEARCH_ONLY", evidence_state="RESEARCH_OUTPUT",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _index(self, **chosen: str) -> list[dict[str, Any]]:
        """Stored chains, oldest first. A later revision of the same observation follows the earlier one."""
        path = self.chains._path("options.sqlite")
        if not path.is_file():
            return []
        where = " AND ".join(f"{key}=?" for key in chosen) or "1=1"
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
            rows = db.execute(f"SELECT digest,source,classification,underlying,event,known FROM snapshots WHERE {where} LIMIT 1001", tuple(chosen.values())).fetchall()
        named = [dict(zip(("snapshot_id", "source", "classification", "underlying", "observed_at", "known_at"), row, strict=True)) for row in rows]
        return sorted(named, key=lambda row: (aware_timestamp(row["observed_at"]), aware_timestamp(row["known_at"])))

    def _read(self, identity: Any, rate: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        document = self.chains._snapshot(identity)
        return document, read_chain(document, rate)

    def _terms(self, fields: dict[str, Any]) -> dict[str, Any]:
        return {"snapshot_id": fields["snapshot_id"], "rate": checks.number(fields.get("rate", 0.), "rate", low=-.2, high=1.), "legs": fields["legs"],
                "shares": checks.integer(fields.get("shares", 0), "shares", -10**9, 10**9), "fee": checks.number(fields.get("fee", 0.), "fee", low=0., high=1e4)}

    @staticmethod
    def _about(document: dict[str, Any]) -> dict[str, Any]:
        return {"snapshot_id": document["snapshot_id"], "source": document["source"], "dataset_classification": document["classification"],
                "underlying": document["underlying_id"], "observed_at": document["event_at"], "spot": document["spot"], "currency": document["currency"]}

    def _chains(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        return {"chains": self._index()[::-1]}

    def _chain(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "snapshot_id", "rate"}, {"operation", "snapshot_id"})
        document, chain = self._read(fields["snapshot_id"], fields.get("rate", 0.))
        return {**self._about(document), **chain}

    def _price(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", *TERMS}, {"operation", "snapshot_id", "legs"})
        terms = self._terms(fields)
        document, chain = self._read(terms["snapshot_id"], terms["rate"])
        return {**self._about(document), "rate": terms["rate"], **evaluate(chain, terms["legs"], shares=terms["shares"], fee=terms["fee"])}

    def _find(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Search one expiry for the structure that suits a view, then price it the same way as one built by hand."""
        options = {"move", "volatility", "max_contracts", "max_legs", "fee"}
        fields = _fields(payload, {"operation", "snapshot_id", "rate", "expiry", "max_loss", *options}, {"operation", "snapshot_id", "expiry", "max_loss"})
        document, chain = self._read(fields["snapshot_id"], fields.get("rate", 0.))
        found = search(chain, fields["expiry"], max_loss=checks.number(fields["max_loss"], "max_loss", positive=True, high=1e12),
                       **{key: fields[key] for key in options if key in fields})
        priced = evaluate(chain, found["legs"], fee=fields.get("fee", 0.)) if found["legs"] else {}
        return {**self._about(document), "rate": chain["rate"], "search": found, **priced}

    def _save(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name", "loss_limit", "exit_days", *TERMS}, {"operation", "name", "snapshot_id", "legs"})
        name, terms = fields["name"], self._terms(fields)
        if not isinstance(name, str) or name != name.strip() or not 0 < len(name) <= 64 or not name.isprintable():
            raise ValueError("a name must be printable text of 1 to 64 characters without spaces at either end")
        review = {"loss_limit": None if fields.get("loss_limit") is None else checks.number(fields["loss_limit"], "loss_limit", positive=True, high=1e12),
                  "exit_days": checks.number(fields.get("exit_days", 7.), "exit_days", low=0., high=3650.)}
        document, chain = self._read(terms["snapshot_id"], terms["rate"])
        entry = evaluate(chain, terms["legs"], shares=terms["shares"], fee=terms["fee"])
        events = self.ledger.events()
        held = standing(events)
        if name in held or len(held) >= MAX_OPEN:
            raise ValueError("this name is in use, or too many structures are open; close one first")
        saved = self.ledger.append({"event": "open", "name": name, "terms": terms, "review": review, "underlying": self._about(document), "entry": entry},
                                   after=events[-1]["event_id"] if events else "")
        return self._saved(standing([*events, saved])[name])

    @staticmethod
    def _saved(row: dict[str, Any]) -> dict[str, Any]:
        history = [{"marked_at": item["at"], "observed_at": item["observed_at"], "snapshot_id": item["snapshot_id"], **{key: item["mark"][key] for key in MARKED}}
                   for item in row["marks"]]
        return {**row["underlying"], "name": row["name"], "saved_at": row["saved_at"], "terms": row["terms"], "review": row["review"], "entry": row["entry"],
                "history": history[-250:], "mark": row["marks"][-1]["mark"] if row["marks"] else None}

    def _open(self, name: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        events = self.ledger.events()
        held = standing(events)
        if not isinstance(name, str) or name not in held:
            raise FileNotFoundError("saved structure unavailable")
        return events, held[name]

    def _list(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        rows = []
        for name, row in sorted(standing(self.ledger.events()).items()):
            mark = row["marks"][-1] if row["marks"] else None
            rows.append({"name": name, "underlying": row["underlying"]["underlying"], "legs": len(row["entry"]["legs"]), "entry_cost": row["entry"]["entry_cost"],
                         "currency": row["underlying"]["currency"], "observed_at": mark["observed_at"] if mark else row["underlying"]["observed_at"],
                         "first_expiry": row["entry"]["first_expiry"], "state": mark["mark"]["state"] if mark else "NOT_MARKED",
                         "exit_profit": mark["mark"]["exit_profit"] if mark else None})
        return {"structures": rows, "to_review": sum(row["state"] == "REVIEW" for row in rows)}

    def _show(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name"}, {"operation", "name"})
        return self._saved(self._open(fields["name"])[1])

    def _settled(self, about: dict[str, Any], expiry: str, moment: datetime) -> float | None:
        """The underlying's price in the first stored chain within a day after expiry."""
        ends = aware_timestamp(expiry)
        for row in self._index(source=about["source"], classification=about["dataset_classification"], underlying=about["underlying"]):
            if ends <= aware_timestamp(row["observed_at"]) <= ends+timedelta(days=1) and aware_timestamp(row["known_at"]) <= moment:
                return float(self.chains._snapshot(row["snapshot_id"])["spot"])
        return None

    def _measure(self, row: dict[str, Any], identity: str, moment: datetime) -> tuple[dict[str, Any], dict[str, Any]]:
        document, chain = self._read(identity, row["terms"]["rate"])
        entry, now = row["entry"], aware_timestamp(document["event_at"])
        quotes = {item["contract_id"]: item for item in chain["contracts"]}
        legs: list[dict[str, Any]] = []
        live: list[tuple[dict[str, Any], int]] = []
        exit_cash = middle_cash = 0.
        for leg in entry["legs"]:
            size, quote = leg["contracts"]*leg["multiplier"], quotes.get(leg["contract_id"])
            if aware_timestamp(leg["expiry"]) <= now:
                settled = self._settled(row["underlying"], leg["expiry"], moment)
                if settled is None:
                    raise NotMarked("a leg has expired and no chain is stored within a day after its expiry")
                sign = 1 if leg["right"] == "CALL" else -1
                price = middle = max(sign*(settled-leg["strike"]), 0.)
                state = "SETTLED"
            elif quote is None or quote["ask"] <= 0:
                raise NotMarked("the later chain has no usable quote for one of the legs")
            else:
                price, middle, state = (quote["bid"] if leg["contracts"] > 0 else quote["ask"]), quote["middle"], "OPEN"
                live.append((quote, leg["contracts"]))
            exit_cash += size*price
            middle_cash += size*middle
            legs.append({"contract_id": leg["contract_id"], "contracts": leg["contracts"], "entry_price": leg["price"], "price": price, "state": state,
                         "implied_volatility": quote["implied_volatility"] if quote and state == "OPEN" else None, "profit": size*(price-leg["price"])})
        shares, spot = entry["shares"], document["spot"]
        closing_fees = row["terms"]["fee"]*sum(abs(count) for _, count in live)
        exit_profit, middle_profit = exit_cash+shares*spot-entry["entry_cost"]-closing_fees, middle_cash+shares*spot-entry["entry_cost"]
        days = (now-aware_timestamp(row["underlying"]["observed_at"])).total_seconds()/86400
        left = [quote["days"] for quote, _ in live]
        measured = bool(live) and all(quote["state"] == "AVAILABLE" for quote, _ in live)
        reasons = []
        if row["review"]["loss_limit"] is not None and exit_profit < -row["review"]["loss_limit"]:
            reasons.append("LOSS_LIMIT")
        if left and min(left) <= row["review"]["exit_days"]:
            reasons.append("EXPIRY_NEAR")
        if live and len(live) < len(legs):
            reasons.append("A_LEG_HAS_EXPIRED")
        explained = None
        if measured and len(live) == len(legs):
            volatility_part = math.fsum(100*(later["implied_volatility"]-leg["implied_volatility"])*leg["vega_per_point"] for (later, _), leg in zip(live, entry["legs"], strict=True))
            start, step = entry["greeks"], spot-row["underlying"]["spot"]
            parts = {"price": start["delta"]*step+start["gamma"]*step*step/2, "time": start["theta_per_day"]*days, "volatility": volatility_part,
                     "entry_costs": -entry["cost_of_crossing"]-entry["fees"]}
            explained = [{"part": key.upper(), "profit": value} for key, value in parts.items()]
            explained.append({"part": "NOT_EXPLAINED", "profit": middle_profit-math.fsum(parts.values())})
        left_over = greeks(chain, live, shares) if measured else None
        return document, {"state": "EXPIRED" if not live else "REVIEW" if reasons else "HOLD", "reasons": reasons, "exit_profit": exit_profit,
                          "middle_profit": middle_profit, "spot": spot, "days_held": days, "days_to_next_expiry": min(left) if left else None, "legs": legs,
                          "explained": explained, "greeks": left_over, "shares_to_hedge": -round(left_over["delta"]) if left_over else None}

    def _score(self, name: Any, as_of: Any) -> dict[str, Any]:
        events, row = self._open(name)
        about, moment = row["underlying"], aware_timestamp(datetime.now(UTC) if as_of is None else as_of)
        start = aware_timestamp(about["observed_at"])
        later = [item for item in self._index(source=about["source"], classification=about["dataset_classification"], underlying=about["underlying"])
                 if aware_timestamp(item["observed_at"]) > start and aware_timestamp(item["known_at"]) <= moment]
        if not later:
            raise FileNotFoundError("no later chain is stored for this underlying")
        document, mark = self._measure(row, later[-1]["snapshot_id"], moment)
        last = row["marks"][-1] if row["marks"] else None
        if last is None or last["snapshot_id"] != document["snapshot_id"] or dumps(last["mark"]) != dumps(mark):
            saved = self.ledger.append({"event": "mark", "name": row["name"], "snapshot_id": document["snapshot_id"], "observed_at": document["event_at"],
                                        "cutoff": moment.isoformat(), "mark": mark}, after=events[-1]["event_id"])
            row = standing([*events, saved])[row["name"]]
        return self._saved(row)

    def _mark(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name", "as_of"}, {"operation", "name"})
        try:
            return self._score(fields["name"], fields.get("as_of"))
        except NotMarked as problem:
            return {**self._saved(self._open(fields["name"])[1]), "not_marked": str(problem)}

    def _mark_all(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Mark every open structure. One that cannot be priced is reported and does not stop the rest."""
        fields = _fields(payload, {"operation", "as_of"}, {"operation"})
        rows: list[dict[str, Any]] = []
        for name in sorted(standing(self.ledger.events())):
            try:
                found = self._score(name, fields.get("as_of"))
                rows.append({"name": name, "observed_at": found["history"][-1]["observed_at"], **{key: found["mark"][key] for key in MARKED}, "reason": None})
            except (ValueError, FileNotFoundError) as problem:
                rows.append({"name": name, "observed_at": None, **dict.fromkeys(MARKED), "state": "NOT_MARKED", "reason": str(problem)[:300]})
        return {"structures": rows, "to_review": sum(row["state"] == "REVIEW" for row in rows), "not_marked": sum(row["state"] == "NOT_MARKED" for row in rows)}

    def _replay(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Price the entry and the latest mark again from their stored chains."""
        fields = _fields(payload, {"operation", "name"}, {"operation", "name"})
        events, row = self._open(fields["name"])
        terms = row["terms"]
        _, chain = self._read(terms["snapshot_id"], terms["rate"])
        same = dumps(evaluate(chain, terms["legs"], shares=terms["shares"], fee=terms["fee"])) == dumps(row["entry"])
        if row["marks"]:
            last = next(event for event in reversed(events) if event["event"] == "mark" and event["name"] == row["name"])
            same = same and dumps(self._measure(row, last["snapshot_id"], aware_timestamp(last["cutoff"]))[1]) == dumps(last["mark"])
        if not same:
            raise ValueError("options desk replay changed")
        return {**self._saved(row), "replay_state": "REPRODUCED_FROM_STORED_CHAINS"}

    def _close(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "name"}, {"operation", "name"})
        events, row = self._open(fields["name"])
        self.ledger.append({"event": "close", "name": row["name"]}, after=events[-1]["event_id"])
        return {"name": row["name"], "closed": True}


def main(argv: list[str] | None = None) -> int:
    """Mark every open structure once and exit, for use from any scheduler. The exit code is 1 if one needs review or could not be marked."""
    parser = argparse.ArgumentParser(prog="python -m gig.service.options_desk_workspace", description=main.__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--as-of", help="data cutoff with a timezone; the default is now")
    options = parser.parse_args(argv)
    payload = {"operation": "mark-all", **({"as_of": options.as_of} if options.as_of else {})}
    data = OptionsDeskWorkspace(options.state_dir).run(payload).to_dict()["data"]
    print(json.dumps(data, sort_keys=True))
    return 1 if data["not_marked"] or data["to_review"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
