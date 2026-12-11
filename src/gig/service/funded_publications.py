"""Transactional selection of the last published funded snapshot at each simulation clock."""
from __future__ import annotations

import sqlite3

from gig.timestamps import aware_timestamp


def record_publication(db: sqlite3.Connection, kind: str, stamp: str, identity: str) -> None:
    if not db.in_transaction:
        raise RuntimeError("funded publication requires an active account transaction")
    db.execute("CREATE TABLE IF NOT EXISTS funded_publications(kind TEXT NOT NULL, as_of TEXT NOT NULL, "
               "identity TEXT NOT NULL, PRIMARY KEY(kind, as_of))")
    db.execute("INSERT INTO funded_publications VALUES(?,?,?) ON CONFLICT(kind,as_of) "
               "DO UPDATE SET identity=excluded.identity", (kind, stamp, identity))


def latest_publications(db: sqlite3.Connection, kind: str) -> dict[int, str]:
    query = {"account": "SELECT rowid,snapshot_id,as_of FROM funded_snapshots ORDER BY rowid LIMIT 1001",
             "risk": "SELECT rowid,report_id,as_of FROM funded_risk_reports ORDER BY rowid LIMIT 1001"}[kind]
    # Read index and pointers in one SQLite view, also for read-only terminal requests.
    with_cursor = db.execute("SELECT 1 FROM sqlite_master WHERE name='funded_publications'").fetchone()
    if with_cursor:
        # The immutable index still supplies the fallback for pre-upgrade clocks.
        query = ("WITH idx AS (" + query + "), cursor AS "
                 "(SELECT identity,as_of FROM funded_publications WHERE kind=? LIMIT 1001) "
                 "SELECT 0, * FROM idx UNION ALL SELECT 1,0,identity,as_of FROM cursor ORDER BY 1,2")
        rows = db.execute(query, (kind,)).fetchall()
    else:
        rows = [(0, sequence, identity, stamp) for sequence, identity, stamp in db.execute(query)]
    indexed: dict[str, int] = {}
    latest: dict[int, str] = {}
    for cursor, _, identity, stamp in rows:
        instant = aware_timestamp(stamp).value
        if cursor:
            if identity not in indexed:
                raise FileNotFoundError("funded publication has no indexed snapshot")
            if indexed[identity] != instant:
                raise ValueError("funded publication differs from immutable index")
        else:
            indexed[identity] = instant
            if len(indexed) > 1000:
                raise ValueError("funded publication read bound exceeded")
        latest[instant] = identity
    return latest
