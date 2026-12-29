"""A desk for the stored bar archive: what is saved, the latest close, and one name's path.

Bars are admitted through the existing archive. Nothing here fetches a market or sends an order.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from gig.data.validated import CLASSIFICATIONS
from gig.research.persisted_data import named_bars, stored_catalog
from gig.service.contracts import Contract, State
from gig.service.serialization import public_error
from gig.service.workspace import TerminalWorkspace, _fields
from gig.timestamps import aware_timestamp

LIMITS = ("STORED_BARS_ONLY. A_CLOSE_IS_THE_NEWEST_RAW_BAR_KNOWN_NOW. NOTHING_IS_FETCHED")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
CURRENCY = re.compile(r"[A-Z]{3}\Z")


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class MarketsDeskWorkspace:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.workspace = TerminalWorkspace(self.directory)

    def run(self, payload: dict[str, Any]) -> Contract:
        operations = {"list": self._list, "show": self._show, "admit": self._admit}
        operation = payload.get("operation") if isinstance(payload, dict) else None
        if not isinstance(operation, str) or operation not in operations:
            raise ValueError(f"markets desk operation must be one of {', '.join(operations)}")
        try:
            data = operations[operation](payload)
        except FileNotFoundError:
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({"assumption_limits": LIMITS, **data, "operation": "markets-desk-"+operation, "trading_approved": False,
                               "classification": data.get("classification", "SYNTHETIC")}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="stored-bar-archive",
                              classification=(data or {}).get("classification", "UNAVAILABLE") if data else "UNAVAILABLE",
                              scope="workspace.markets-desk", readiness="RESEARCH_ONLY", evidence_state="OBSERVED_LOCAL_STATE",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _list(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        catalog = stored_catalog(self.directory)
        bars = [{"source": row["source"], "classification": row["classification"], "currency": row["currency"], "rows": row["rows"],
                 "first": row["first"], "last": row["last"], "names": len(row["names"]), "readable": row["readable"]}
                for row in catalog["bars"]]
        return {"bars": bars, "universes": catalog["universes"]}

    def _source(self, fields: dict[str, Any]) -> dict[str, Any] | None:
        for row in stored_catalog(self.directory)["bars"]:
            if (row["source"], row["classification"], row["currency"]) == (fields["source"], fields["classification"], fields["currency"]):
                return row
        return None

    def _show(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "source", "classification", "currency", "instrument"},
                         {"operation", "source", "classification", "currency"})
        found = self._source(fields)
        if found is None:
            return {"quotes": [], "path": [], "refused": "Those bars are no longer stored."}
        if not found["readable"]:
            return {"quotes": [], "path": [], "refused": "This source is too large to read here."}
        names = [row["instrument_id"] for row in found["names"]][:32]
        start = aware_timestamp(found["first"])-timedelta(days=1)
        moment = max(aware_timestamp(_now()), aware_timestamp(found["last"])+timedelta(days=1))
        bars = named_bars(self.directory, source=fields["source"], classification=fields["classification"], currency=fields["currency"],
                          names=names, start=start.isoformat(), moment=moment.isoformat(), end=found["last"])
        quotes = []
        for name in names:
            days = bars.get(name) or {}
            if not days:
                continue
            day, row = next(reversed(days.items()))
            quotes.append({"instrument": name, "date": day, "close": row["close"], "volume": int(row["volume"])})
        chosen = fields.get("instrument") or (quotes[0]["instrument"] if quotes else None)
        path = []
        if isinstance(chosen, str) and chosen in bars:
            path = [{"date": day, "close": row["close"]} for day, row in bars[chosen].items()]
        elif chosen:
            return {"quotes": quotes, "path": [], "instrument": chosen, "classification": fields["classification"],
                    "refused": "That name has no stored close in this source."}
        return {"quotes": quotes, "path": path, "instrument": chosen, "source": fields["source"],
                "classification": fields["classification"], "currency": fields["currency"], "refused": None}

    def _admit(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "source", "classification", "currency", "lines"},
                         {"operation", "source", "classification", "currency", "lines"})
        if fields["classification"] not in CLASSIFICATIONS or not isinstance(fields["currency"], str) or CURRENCY.fullmatch(fields["currency"]) is None:
            return {"saved": None, "refused": "Use a data class the archive accepts and a three-letter currency."}
        if not isinstance(fields["source"], str) or not fields["source"].strip() or not isinstance(fields["lines"], str):
            raise ValueError("a source and the bar lines are required")
        rows = []
        for raw in fields["lines"].splitlines():
            line = raw.strip()
            if not line:
                continue
            parts = [part.strip() for part in line.split(",")]
            if len(parts) != 3 or DAY.fullmatch(parts[1]) is None:
                return {"saved": None, "refused": "Each line is a name, a date and a close."}
            try:
                close = float(parts[2])
            except ValueError:
                return {"saved": None, "refused": "Each close must be a number."}
            if not close > 0:
                return {"saved": None, "refused": "Each close must be above zero."}
            stamp = parts[1]+"T20:00:00Z"
            rows.append({"instrument_id": parts[0], "timestamp": stamp, "available_at": stamp, "open": close, "high": close,
                         "low": close, "close": close, "volume": 1})
        if not rows:
            return {"saved": None, "refused": "Enter at least one bar."}
        try:
            found = self.workspace.ingest_bars({"source": fields["source"].strip(), "classification": fields["classification"],
                                                "corporate_action_policy": "RAW", "currency": fields["currency"], "rows": rows}).to_dict()
        except ValueError as problem:
            return {"saved": None, "refused": str(problem)}
        if found["state"] != "AVAILABLE":
            return {"saved": None, "refused": "Those bars were not saved."}
        return {"saved": len(rows), "refused": None}
