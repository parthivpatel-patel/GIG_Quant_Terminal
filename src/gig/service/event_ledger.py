"""An append-only file of events in which each one carries the hash of the one before."""
from __future__ import annotations

import hashlib
import sqlite3
import zlib
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from gig.research.persisted_data import digest
from gig.service.serialization import dumps, loads
from gig.service.workspace import TerminalWorkspace

MAX_EVENTS = 5000
SCHEMA = """
CREATE TABLE IF NOT EXISTS panels(id TEXT PRIMARY KEY, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, previous TEXT NOT NULL, body TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS events_kept BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'events are never removed'); END;
CREATE TRIGGER IF NOT EXISTS events_fixed BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'events are never changed'); END;
"""


class EventLedger:
    def __init__(self, directory: Path, name: str, implementation: str):
        self.name, self.implementation = name.replace("-", " "), implementation
        self.path = TerminalWorkspace(directory)._path(name)/"ledger.sqlite"

    def events(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro", uri=True)) as db:
            rows = db.execute("SELECT seq,id,previous,body FROM events ORDER BY seq").fetchall()
        found, previous = [], ""
        for place, (seq, identity, before, body) in enumerate(rows, 1):
            if seq != place or before != previous or hashlib.sha256((before+body).encode()).hexdigest() != identity:
                raise ValueError(f"{self.name} ledger integrity failed")
            found.append({**loads(body), "event_id": identity})
            previous = identity
        return found

    def append(self, event: dict[str, Any], *, after: str, panel: dict[str, Any] | None = None) -> dict[str, Any]:
        """Add one event, unless something else was saved since the caller read the ledger."""
        body = dumps({"implementation": self.implementation, "at": datetime.now(UTC).isoformat(), **event})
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
                    raise ValueError(f"{self.name} ledger capacity exhausted")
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
            raise ValueError(f"{self.name} panel is missing")
        value = loads(zlib.decompress(row[0]).decode())
        if digest(value) != identity:
            raise ValueError(f"{self.name} panel integrity failed")
        return value
