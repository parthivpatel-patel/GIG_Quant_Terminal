"""Content-addressed journal for the stateless research calculators.

Saving is explicit. The record is the calculator kind and the exact inputs.
Replay runs the calculator again and refuses the record if the result differs.
A saved dataset can supply one series; the extracted numbers are pinned in the
record. Nothing here reads an account, a feed, or an order.
"""
from __future__ import annotations

import hashlib
import math
import sqlite3
from bisect import bisect_left
from contextlib import closing
from pathlib import Path
from typing import Any

from gig.checks import integer, number
from gig.microstructure.engine_book import compare_books
from gig.research.entry_capacity import VolumeWindow
from gig.research.persisted_data import DatasetUnavailable, bar_return_panel
from gig.service.contracts import Contract, State
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.quant_analytics import ANALYSES, run
from gig.service.serialization import MAX_EXACT_INTEGER, dumps, loads, public_error
from gig.service.workspace import TerminalWorkspace, _fields
from gig.timestamps import aware_timestamp

IMPLEMENTATION = "gig.calculator-journal.v1"
MAX_RECORDS = 128
# The argument is filled from the dataset. The allowed fields are the only
# panel columns that may be copied, and they are not imputed.
# argument, allowed panel fields, and whether one column or an aligned matrix is copied.
DATASET_BINDINGS = {
    "cornish-fisher-var": ("returns", frozenset({"return_1"}), "series"),
    "stationary-bootstrap": ("series", frozenset({"return_1", "close"}), "series"),
    "roll-spread": ("prices", frozenset({"close"}), "series"),
    "ledoit-wolf": ("returns", frozenset({"return_1"}), "panel"),
    "minimum-cvar": ("scenarios", frozenset({"return_1"}), "panel"),
    "pareto-tail": ("returns", frozenset({"return_1"}), "series"),
    "volatility-premium": ("returns", frozenset({"return_1"}), "series"),
    "factor-discovery": ("returns", frozenset({"return_1"}), "panel"),
    "event-study-panel": ("returns", frozenset({"return_1"}), "panel"),
    "event-drift": ("returns", frozenset({"return_1"}), "panel"),
    "cointegrated-basket": ("returns", frozenset({"return_1"}), "panel"),
    "dispersion-trade": ("returns", frozenset({"return_1"}), "panel"),
    "volatility-target": ("returns", frozenset({"return_1"}), "series"),
    "model-tuning": ("features", frozenset({"features"}), "examples"),
    "feature-contribution": ("features", frozenset({"features"}), "examples"),
    "retraining-policy": ("features", frozenset({"features"}), "examples"),
    "feature-drift": ("features", frozenset({"features"}), "examples"),
}
# Arguments that a set of dated training examples fills besides ``features``.
EXAMPLE_ARGUMENTS = ("features", "target", "periods", "names", "horizon")
COVARIANCE_BINDINGS = frozenset({"hierarchical-risk-parity", "maximum-diversification", "factor-neutral"})
SIZE_BINDINGS = frozenset({
    "historical-var-components", "liquidity-var", "almgren-chriss", "participation-schedule",
    "shortfall-simulation",
})
# Optimizers that take the screen's signed research weights, scaled by the caller, as expected returns.
SCREEN_ALPHA_BINDINGS = frozenset({"market-neutral", "multi-period-allocation", "robust-allocation"})
SCREEN_BINDINGS = frozenset({"black-litterman", "risk-parity", "hierarchical-risk-parity"}) | SCREEN_ALPHA_BINDINGS
SIZE_WEIGHT_KINDS = frozenset({"risk-parity", "hierarchical-risk-parity", "maximum-diversification"}) | SCREEN_ALPHA_BINDINGS
OPTIONS_BINDINGS = frozenset({"svi-smile", "sabr-smile", "option-greeks-advanced", "heston-calibration", "dupire-local-vol",
                              "ssvi-surface"})
# calculator -> (argument that receives the signed weights, inputs the caller must still supply)
SIZE_RECORD_BINDINGS = {
    "conditional-stress": ("weights", ("shocked_assets", "shocks")),
    "reverse-stress": ("weights", ("target_loss",)),
    "hedge-overlay": ("exposures", ("hedge_exposures",)),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS records(
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    body TEXT NOT NULL
)
"""


def _identity(value: str) -> str:
    if not isinstance(value, str) or len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
        raise ValueError("calculator record identity must be a lowercase SHA-256")
    return value


def bound_scale(fields: dict[str, Any]) -> float:
    return number(fields.get("alpha_scale", 1.0), "alpha_scale", positive=True, high=1e3)


def panel_series(rows: Any, instrument_id: str, field: str) -> tuple[list[float], int]:
    """Copy one instrument column in stored order. Only a leading return warmup may be absent."""
    if not isinstance(instrument_id, str) or not instrument_id or len(instrument_id) > 64:
        raise ValueError("instrument identity must be a short string")
    if field not in {"return_1", "close"}:
        raise ValueError("dataset field must be return_1 or close")
    if not isinstance(rows, list):
        raise ValueError("dataset panel is unavailable")
    selected = [row for row in rows if isinstance(row, dict) and row.get("instrument_id") == instrument_id]
    if not selected:
        raise ValueError("dataset has no panel rows for that instrument")
    missing: list[int] = []
    values: list[float] = []
    for index, row in enumerate(selected):
        value = row.get(field)
        if value is None:
            missing.append(index)
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            raise ValueError("dataset field is not a finite number")
        values.append(float(value))
    if field == "return_1":
        if missing != list(range(len(missing))):
            raise ValueError("return_1 gap is not a leading warmup")
    elif missing:
        raise ValueError("close series has a missing observation")
    if len(values) < 2:
        raise ValueError("dataset series is too short")
    return values, len(missing)


def aligned_returns(rows: Any, instrument_ids: Any, field: str) -> tuple[list[list[float]], int]:
    """Keep timestamps where every requested instrument has a finite return. Do not fill the rest."""
    if field != "return_1":
        raise ValueError("aligned returns use return_1")
    if not isinstance(instrument_ids, list) or not 2 <= len(instrument_ids) <= 64:
        raise ValueError("aligned returns need 2 to 64 distinct instruments")
    if any(not isinstance(item, str) or not item or len(item) > 64 for item in instrument_ids):
        raise ValueError("instrument identity must be a short string")
    if len(set(instrument_ids)) != len(instrument_ids):
        raise ValueError("aligned returns need distinct instruments")
    if not isinstance(rows, list):
        raise ValueError("dataset panel is unavailable")
    order: list[str] = []
    seen: dict[str, dict[str, Any]] = {}
    requested = set(instrument_ids)
    for row in rows:
        if not isinstance(row, dict) or row.get("instrument_id") not in requested:
            continue
        stamp = row.get("timestamp")
        if not isinstance(stamp, str):
            raise ValueError("dataset timestamp is unavailable")
        if stamp not in seen:
            seen[stamp] = {}
            order.append(stamp)
        if row["instrument_id"] in seen[stamp]:
            raise ValueError("dataset repeats an instrument at one timestamp")
        seen[stamp][row["instrument_id"]] = row.get(field)
    matrix: list[list[float]] = []
    skipped = 0
    for stamp in order:
        cells = [seen[stamp].get(ident) for ident in instrument_ids]
        if all(value is None for value in cells):
            skipped += 1
            continue
        if any(value is None for value in cells):
            raise ValueError("aligned return panel has a partial observation")
        numbers: list[float] = []
        for value in cells:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise ValueError("dataset field is not a finite number")
            numbers.append(float(value))
        matrix.append(numbers)
    if len(matrix) < 2:
        raise ValueError("dataset series is too short")
    return matrix, skipped


def dated_examples(document: dict[str, Any], instrument_ids: Any) -> dict[str, Any]:
    """Training examples of the chosen names in date order, with outcomes still open at the cutoff left out."""
    if (not isinstance(instrument_ids, list) or not 1 <= len(instrument_ids) <= 64 or len(set(map(str, instrument_ids))) != len(instrument_ids)
            or any(not isinstance(item, str) for item in instrument_ids)):
        raise ValueError("examples need 1 to 64 distinct instruments")
    cutoff = aware_timestamp(document["as_of"])
    rows = [row for row in document["rows"] if row["instrument_id"] in instrument_ids and aware_timestamp(row["label_end"]) <= cutoff]
    if {row["instrument_id"] for row in rows} != set(instrument_ids):
        raise ValueError("dataset has no finished examples for one of the instruments")
    names = sorted(rows[0]["features"])
    stamps = {stamp: i for i, stamp in enumerate(sorted({row["timestamp"] for row in rows}, key=aware_timestamp))}
    rows.sort(key=lambda row: (stamps[row["timestamp"]], row["instrument_id"]))
    return {"features": [[row["features"][name] for name in names] for row in rows], "target": [row["target"] for row in rows],
            "periods": [stamps[row["timestamp"]] for row in rows], "names": names, "horizon": document["request"]["horizon"]}


def dated_events(panel: dict[str, Any], events: Any) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Place each event on the first bar at or after it, so an event after the close belongs to the next bar.

    Events for other instruments, outside the window, or on a dropped date are left out and counted.
    """
    if not isinstance(events, list) or not 1 <= len(events) <= 1000:
        raise ValueError("events must list 1 to 1000 records")
    kept = [(aware_timestamp(stamp), place) for place, stamp in enumerate(panel["timestamps"])]
    grid: list[tuple[Any, int | None]] = sorted([*kept, *((aware_timestamp(stamp), None) for stamp in panel["dropped_timestamps"])], key=lambda row: row[0])
    opens = aware_timestamp(panel["request"]["start"])
    found: list[dict[str, Any]] = []
    left_out = {"other_instrument": 0, "outside_window": 0, "on_dropped_date": 0}
    for event in events:
        if not isinstance(event, dict) or not {"instrument_id", "timestamp"} <= set(event) <= {"instrument_id", "timestamp", "surprise"}:
            raise ValueError("each stored-bar event needs instrument_id and timestamp, with surprise optional")
        at = aware_timestamp(event["timestamp"])
        if event["instrument_id"] not in panel["instruments"]:
            left_out["other_instrument"] += 1
            continue
        place = bisect_left(grid, at, key=lambda row: row[0])
        if at <= opens or place == len(grid):
            left_out["outside_window"] += 1
            continue
        period = grid[place][1]
        if period is None:
            left_out["on_dropped_date"] += 1
            continue
        found.append({"period": period, "asset": panel["instruments"].index(event["instrument_id"]),
                      **({"surprise": event["surprise"]} if "surprise" in event else {})})
    return found, left_out


def _saved_panel_betas(parent: dict[str, Any], dataset: dict[str, Any], instruments: list[str],
                       decision_at: Any) -> tuple[list[list[float]], dict[str, Any]]:
    """OLS slopes to the equal-weight return of this exact panel, with an intercept."""
    cutoff = aware_timestamp(dataset["as_of"])
    decision = aware_timestamp(decision_at)
    if decision < cutoff:
        raise ValueError("decision precedes the saved dataset cutoff")
    provenance = parent["source"]
    if (provenance.get("extraction") != "ALIGNED_RETURN_PANEL_NO_IMPUTATION"
            or provenance.get("field") != "return_1" or provenance.get("argument") != "returns"
            or provenance.get("dataset_classification") != dataset["classification"]):
        raise ValueError("saved factor binding requires the original admitted return panel")
    panel = dataset["panel_rows"]
    matrix, skipped = aligned_returns(panel, instruments, "return_1")
    if (matrix != parent["inputs"].get("returns") or skipped != provenance.get("skipped_all_missing_timestamps")
            or len(matrix) != provenance.get("observations") or len(matrix) < 20):
        raise ValueError("at least twenty complete returns matching the saved covariance inputs are required")
    selected_symbols = set(instruments)
    stamps = []
    for row in panel:
        if row["instrument_id"] in selected_symbols and row["return_1"] is not None:
            stamp = aware_timestamp(row["timestamp"])
            if not aware_timestamp(row["available_at"]) <= stamp <= cutoff:
                raise ValueError("return panel contains knowledge beyond its decision clock")
            stamps.append(stamp)
    benchmark = [math.fsum(row) / len(row) for row in matrix]
    average = math.fsum(benchmark) / len(benchmark)
    centered = [value - average for value in benchmark]
    dispersion = max(abs(value) for value in centered)
    if dispersion <= 8 * math.ulp(max(abs(value) for row in matrix for value in row)):
        raise ValueError("equal-weight reference return has insufficient numerical variation")
    unit = [value / dispersion for value in centered]
    norm = math.fsum(value * value for value in unit)
    exposures = []
    for column in zip(*matrix, strict=True):
        mean = math.fsum(column) / len(column)
        slope = math.fsum((value - mean) * ref for value, ref in zip(column, unit, strict=True)) / norm / dispersion
        exposures.append([slope])
    model = {"method": "OLS_WITH_INTERCEPT_EQUAL_WEIGHT_PANEL_RETURN_V1",
             "dataset_id": dataset["dataset_id"], "covariance_record_id": parent["record_id"],
             "instruments": instruments, "instrument_betas": [item[0] for item in exposures],
             "first_return_at": min(stamps).isoformat(), "last_return_at": max(stamps).isoformat(),
             "observations": len(matrix), "skipped_all_missing_timestamps": skipped}
    return exposures, {"factor_exposure_origin": "MODEL_ESTIMATE_FROM_PINNED_PANEL_RETURNS",
                       "decision_at": decision.isoformat(), "factor_knowledge_at": cutoff.isoformat(),
                       "factor_knowledge_basis": "DECLARED_DATASET_AS_OF_NOT_INDEPENDENT_PUBLICATION_TIME",
                       "factor_model_identity": hashlib.sha256(dumps(model).encode()).hexdigest(),
                       "factor_model": model, "historical_publication_time": "UNKNOWN",
                       "proxy_scope": "EQUAL_WEIGHT_SELECTED_INSTRUMENTS_ONLY",
                       "uncertainty_state": "NOT_CALIBRATED", "economically_validated": False}


def _journal_calculation(kind, inputs):
    if kind == "engine-book-comparison":
        return compare_books(inputs)
    if kind not in ANALYSES:
        raise ValueError("unsupported calculator")
    return run(kind, inputs)


class CalculatorJournal:
    def __init__(self, directory: Path):
        self.path = TerminalWorkspace(directory)._path("calculator-journal")/"journal.sqlite"

    def _connect(self, *, write: bool = False) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA synchronous=FULL")
        if write:
            db.execute("PRAGMA journal_mode=DELETE")
            db.executescript(SCHEMA)
        return db

    def save(self, kind: str, inputs: dict[str, Any], *, source: dict[str, Any] | None = None) -> dict[str, Any]:
        if not isinstance(inputs, dict):
            raise ValueError("calculator inputs must be an object")
        if source is not None and not isinstance(source, dict):
            raise ValueError("calculator source must be an object")
        result = _journal_calculation(kind, inputs)
        body = {"implementation": IMPLEMENTATION, "operation": "calculator", "kind": kind, "inputs": inputs,
                "result": result, "classification": "SNAPSHOT" if kind == "engine-book-comparison" else "MODEL_ESTIMATE", "trading_approved": False,
                "generative_state": "UNAVAILABLE", "persistence": "LOCAL_CONTENT_ADDRESSED_RECORD"}
        if source is not None:
            body["source"] = source
        wire = dumps(body)
        identity = hashlib.sha256(wire.encode()).hexdigest()
        with closing(self._connect(write=True)) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                stored = db.execute("SELECT body FROM records WHERE id=?", (identity,)).fetchone()
                if stored is None:
                    count = db.execute("SELECT COUNT(*) FROM records").fetchone()[0]
                    if count >= MAX_RECORDS:
                        raise ValueError("calculator journal capacity exhausted")
                    db.execute("INSERT INTO records VALUES(?,?,?)", (identity, kind, wire))
                elif stored[0] != wire:
                    raise ValueError("calculator record conflicts with immutable content")
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
        return {**body, "record_id": identity}

    def replay(self, record_id: str) -> dict[str, Any]:
        identity = _identity(record_id)
        if not self.path.exists():
            raise FileNotFoundError("calculator record unavailable")
        try:
            with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro", uri=True)) as db:
                row = db.execute("SELECT body FROM records WHERE id=?", (identity,)).fetchone()
        except sqlite3.OperationalError:
            row = None
        if row is None:
            raise FileNotFoundError("calculator record unavailable")
        body = loads(row[0])
        if dumps(body) != row[0] or hashlib.sha256(row[0].encode()).hexdigest() != identity \
                or body.get("implementation") != IMPLEMENTATION:
            raise ValueError("calculator record integrity failed")
        inputs = body["inputs"]
        if body["kind"] == "participation-schedule":
            # Only decode canonical large volume integers in verified stored
            # inputs. Tagged JSON objects are never accepted on submission.
            volumes = []
            for value in inputs["volumes"]:
                if isinstance(value, dict):
                    if (set(value) != {"$integer"} or not isinstance(value["$integer"], str)
                            or not 1 <= len(value["$integer"]) <= 20
                            or not value["$integer"].isascii() or not value["$integer"].isdecimal()):
                        raise ValueError("invalid volume encoding")
                    number = int(value["$integer"])
                    if number <= MAX_EXACT_INTEGER or str(number) != value["$integer"]:
                        raise ValueError("noncanonical volume encoding")
                    value = number
                volumes.append(value)
            inputs = {**inputs, "volumes": volumes}
        again = _journal_calculation(body["kind"], inputs)
        if dumps(again) != dumps(body["result"]):
            raise ValueError("calculator replay changed")
        return {**body, "record_id": identity, "replay_state": "REPRODUCED_FROM_PINNED_INPUTS"}


class CalculatorJournalWorkspace:
    def __init__(self, directory: Path):
        self.directory = directory
        self.journal = CalculatorJournal(directory)

    @staticmethod
    def _contract(data, *, state=State.AVAILABLE):
        return Contract.admit(state, data, source="user-supplied-research-inputs",
                              classification=data.get("classification", "MODEL_ESTIMATE") if data else "UNAVAILABLE",
                              scope="workspace.calculator-journal", readiness="RESEARCH_ONLY",
                              evidence_state="RESEARCH_OUTPUT",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def run(self, payload: dict[str, Any]) -> Contract:
        if not isinstance(payload, dict) or payload.get("operation") not in (
                "save", "replay", "from-dataset", "from-record", "from-size", "from-screen",
                "from-options", "from-size-record", "from-signal", "from-bars"):
            raise ValueError(
                "calculator journal operation must be save, replay, from-dataset, from-record, "
                "from-size, from-screen, from-options, from-size-record, from-signal or from-bars")
        try:
            if payload["operation"] == "save":
                fields = _fields(payload, {"operation", "kind", "inputs"}, {"operation", "kind", "inputs"})
                if not isinstance(fields["kind"], str):
                    raise ValueError("calculator kind must be a string")
                return self._contract(self.journal.save(fields["kind"], fields["inputs"]))
            if payload["operation"] == "from-dataset":
                return self._contract(self._from_dataset(payload))
            if payload["operation"] == "from-record":
                return self._contract(self._from_record(payload))
            if payload["operation"] == "from-size":
                return self._contract(self._from_size(payload))
            if payload["operation"] == "from-screen":
                return self._contract(self._from_screen(payload))
            if payload["operation"] == "from-options":
                return self._contract(self._from_options(payload))
            if payload["operation"] == "from-size-record":
                return self._contract(self._from_size_record(payload))
            if payload["operation"] == "from-bars":
                return self._contract(self._from_bars(payload))
            if payload["operation"] == "from-signal":
                return self._contract(self._from_signal(payload))
            fields = _fields(payload, {"operation", "record_id"}, {"operation", "record_id"})
            return self._contract(self.journal.replay(fields["record_id"]))
        except (FileNotFoundError, DatasetUnavailable):
            return self._contract(None, state=State.UNAVAILABLE)

    def _from_dataset(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "dataset_id", "kind", "instrument_id", "instruments", "field", "inputs"},
                         {"operation", "dataset_id", "kind", "field", "inputs"})
        kind = fields["kind"]
        if not isinstance(kind, str) or kind not in DATASET_BINDINGS:
            raise ValueError("calculator cannot be bound to a saved dataset")
        if kind == "factor-discovery":
            raise ValueError("a saved dataset is too short for factor discovery; use from-bars")
        argument, allowed_fields, mode = DATASET_BINDINGS[kind]
        if fields["field"] not in allowed_fields:
            raise ValueError("dataset field is not valid for that calculator")
        inputs = fields["inputs"]
        if not isinstance(inputs, dict) or argument in inputs:
            raise ValueError("calculator inputs must leave the dataset argument unbound")
        has_one = "instrument_id" in fields
        has_many = "instruments" in fields
        if mode == "series" and (not has_one or has_many):
            raise ValueError("this calculator binds one instrument_id")
        if mode in ("panel", "examples") and (not has_many or has_one):
            raise ValueError("this calculator binds an instruments list")
        document = PersistedDatasetWorkspace(self.directory).load(fields["dataset_id"])
        if mode == "series":
            series, skipped = panel_series(document["panel_rows"], fields["instrument_id"], fields["field"])
            source = {"dataset_id": document["dataset_id"], "dataset_classification": document["classification"],
                      "instrument_id": fields["instrument_id"], "field": fields["field"], "argument": argument,
                      "observations": len(series), "leading_missing_observations": skipped,
                      "extraction": "PANEL_ROWS_IN_STORED_ORDER_NO_IMPUTATION"}
            return self.journal.save(kind, {**inputs, argument: series}, source=source)
        if mode == "examples":
            accepted = ANALYSES[kind].required+ANALYSES[kind].optional
            bound = {k: v for k, v in dated_examples(document, fields["instruments"]).items() if k in accepted}
            if set(inputs) & set(EXAMPLE_ARGUMENTS):
                raise ValueError("calculator inputs must leave the dataset arguments unbound")
            source = {"dataset_id": document["dataset_id"], "dataset_classification": document["classification"],
                      "instruments": list(fields["instruments"]), "field": fields["field"], "arguments": sorted(bound),
                      "observations": len(bound["features"]), "periods": bound["periods"][-1]+1,
                      "extraction": "FINISHED_DATED_EXAMPLES_NO_IMPUTATION"}
            return self.journal.save(kind, {**inputs, **bound}, source=source)
        matrix, skipped = aligned_returns(document["panel_rows"], fields["instruments"], fields["field"])
        source = {"dataset_id": document["dataset_id"], "dataset_classification": document["classification"],
                  "instruments": list(fields["instruments"]), "field": fields["field"], "argument": argument,
                  "observations": len(matrix), "assets": len(fields["instruments"]),
                  "skipped_all_missing_timestamps": skipped,
                  "extraction": "ALIGNED_RETURN_PANEL_NO_IMPUTATION"}
        return self.journal.save(kind, {**inputs, argument: matrix}, source=source)

    def _from_bars(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "kind", "request", "inputs", "instruments"}, {"operation", "kind", "request", "inputs"})
        kind, inputs = fields["kind"], fields["inputs"]
        if not isinstance(kind, str) or DATASET_BINDINGS.get(kind, ("", (), ""))[2] != "panel":
            raise ValueError("calculator cannot be bound to a stored bar panel")
        argument = DATASET_BINDINGS[kind][0]
        if not isinstance(inputs, dict) or {argument, "volumes"} & set(inputs):
            raise ValueError("calculator inputs must leave the panel arguments unbound")
        panel = bar_return_panel(self.directory, fields["request"])
        if "instruments" in fields:
            chosen = fields["instruments"]
            if (not isinstance(chosen, list) or len(chosen) < 2 or any(name not in panel["instruments"] for name in chosen)
                    or len(set(chosen)) != len(chosen)):
                raise ValueError("instruments must be two or more distinct names available in the stored panel")
            columns = [panel["instruments"].index(name) for name in chosen]
            panel = {**panel, "instruments": chosen, **{key: [[row[k] for k in columns] for row in panel[key]] for key in ("returns", "volumes")}}
        bound = {argument: panel["returns"]}
        left_out: dict[str, int] | None = None
        if kind in ("event-study-panel", "event-drift"):
            bound["events"], left_out = dated_events(panel, inputs.get("events"))
        if kind == "factor-discovery":
            bound["volumes"] = panel["volumes"]
        source = {**{k: panel[k] for k in ("request", "instruments", "excluded_members", "dropped_dates", "universe_sha256", "source_snapshot_sha256")},
                  "dataset_classification": panel["request"]["classification"], "field": "return_1", "argument": argument,
                  "observations": len(panel["returns"]), "first": panel["timestamps"][0], "last": panel["timestamps"][-1],
                  "membership": "UNIVERSE_KNOWN_AT_START", "revisions": "LATEST_KNOWN_AT_CUTOFF",
                  "extraction": "ALIGNED_BAR_ARCHIVE_NO_IMPUTATION"}
        if left_out is not None:
            source["events_left_out"] = left_out
        return self.journal.save(kind, {**inputs, **bound}, source=source)

    def _from_record(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "record_id", "kind", "inputs", "factor_exposures_by_instrument",
                                   "factor_source", "decision_at"},
                         {"operation", "record_id", "kind", "inputs"})
        kind = fields["kind"]
        if not isinstance(kind, str) or kind not in COVARIANCE_BINDINGS:
            raise ValueError("calculator cannot bind a saved covariance")
        inputs = fields["inputs"]
        if not isinstance(inputs, dict) or "covariance" in inputs:
            raise ValueError("calculator inputs must leave the covariance unbound")
        parent = self.journal.replay(fields["record_id"])
        if parent["kind"] != "ledoit-wolf" or "covariance" not in parent["result"]:
            raise ValueError("covariance must come from a saved Ledoit-Wolf record")
        covariance = parent["result"]["covariance"]
        source = {"parent_record_id": parent["record_id"], "parent_kind": "ledoit-wolf",
                  "argument": "covariance", "extraction": "PINNED_LEDOIT_WOLF_COVARIANCE"}
        parent_source = parent.get("source")
        if isinstance(parent_source, dict):
            for key in ("dataset_id", "dataset_classification", "instruments"):
                if key in parent_source:
                    source[key] = parent_source[key]
        if kind == "factor-neutral":
            instruments = source.get("instruments")
            exposures = fields.get("factor_exposures_by_instrument")
            if (not source.get("dataset_id") or not isinstance(instruments, list)
                    or not 2 <= len(instruments) <= 64 or len(instruments) != len(covariance)
                    or any(not isinstance(item, str) for item in instruments)
                    or len(set(instruments)) != len(instruments)):
                raise ValueError("factor allocation requires instrument-identified persisted-data covariance")
            if "factor_exposures" in inputs:
                raise ValueError("factor exposures cannot override the bound source")
            if "factor_source" in fields:
                if ("factor_exposures_by_instrument" in fields or "decision_at" not in fields
                        or fields["factor_source"] != "SAVED_PANEL_EQUAL_WEIGHT_BETA"):
                    raise ValueError("choose one exposure source and supply the decision clock")
                dataset = PersistedDatasetWorkspace(self.directory).load(source["dataset_id"])
                factor_rows, evidence = _saved_panel_betas(parent, dataset, instruments, fields["decision_at"])
                source.update(evidence)
            else:
                if "decision_at" in fields or not isinstance(exposures, dict) or set(exposures) != set(instruments):
                    raise ValueError("factor exposures must name every covariance instrument exactly once; anonymous rows are refused")
                factor_rows = [exposures[item] for item in instruments]
                source.update(factor_exposure_origin="CALLER_ASSUMPTIONS_NOT_OBSERVATIONS",
                              factor_knowledge_at="UNKNOWN", factor_model_identity="UNKNOWN")
            inputs = {**inputs, "factor_exposures": factor_rows}
            source["exposure_alignment"] = "EXACT_INSTRUMENT_IDENTITIES_IN_PINNED_COVARIANCE_ORDER"
        elif {"factor_exposures_by_instrument", "factor_source", "decision_at"}.intersection(fields):
            raise ValueError("factor exposure settings are valid only for factor-neutral allocation")
        return self.journal.save(kind, {**inputs, "covariance": covariance}, source=source)

    def _from_size(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Bind research position sizes into risk or execution calculators.

        ``historical-var-components`` uses signed size weights over the aligned
        return panel. ``liquidity-var``, ``almgren-chriss``,
        ``participation-schedule``, and ``shortfall-simulation`` bind the
        largest absolute name using panel ADV/volume and return volatility.
        No order path.
        """
        fields = _fields(payload, {"operation", "size_id", "kind", "field", "inputs",
                                   "adv_lookback_bars", "instrument_id"},
                         {"operation", "size_id", "kind", "inputs"})
        kind = fields["kind"]
        if not isinstance(kind, str) or kind not in SIZE_BINDINGS:
            raise ValueError("calculator cannot be bound to research position sizes")
        inputs = fields["inputs"]
        if not isinstance(inputs, dict):
            raise ValueError("calculator inputs must be an object")
        from gig.service.research_strategy import ResearchStrategyWorkspace
        sized = ResearchStrategyWorkspace(self.directory).load_size(fields["size_id"])
        dataset = PersistedDatasetWorkspace(self.directory).load(sized["dataset_id"])
        if kind == "historical-var-components":
            if fields.get("field", "return_1") != "return_1":
                raise ValueError("dataset field is not valid for size-bound risk")
            if "asset_returns" in inputs or "weights" in inputs:
                raise ValueError("calculator inputs must leave asset_returns and weights unbound")
            instruments = [row["instrument_id"] for row in sized["rows"]]
            portfolio = float(sized["request"]["portfolio_notional"])
            if portfolio <= 0:
                raise ValueError("portfolio notional must be positive")
            weights = []
            for row in sized["rows"]:
                notional = float(row["target_notional"])
                signed = notional if row["side"] == "buy" else -notional
                weights.append(signed / portfolio)
            matrix, skipped = aligned_returns(dataset["panel_rows"], instruments, "return_1")
            if len(matrix) < 20:
                raise ValueError("aligned return panel is too short for size-bound risk")
            source = {
                "size_id": sized["size_id"], "dataset_id": dataset["dataset_id"],
                "dataset_classification": dataset["classification"],
                "screen_id": sized["screen_id"], "instruments": instruments,
                "field": "return_1", "observations": len(matrix),
                "assets": len(instruments), "skipped_all_missing_timestamps": skipped,
                "extraction": "RESEARCH_SIZE_WEIGHTS_ALIGNED_RETURN_PANEL_NO_IMPUTATION",
                "trading_approved": False,
            }
            return self.journal.save(kind, {**inputs, "asset_returns": matrix, "weights": weights},
                                     source=source)
        lookback = integer(fields.get("adv_lookback_bars", 20), "adv_lookback_bars", 5, 252)
        rows = list(sized["rows"])
        if "instrument_id" in fields:
            rows = [row for row in rows if row["instrument_id"] == fields["instrument_id"]]
            if not rows:
                raise ValueError("instrument_id is not present in the research size")
        selected = max(rows, key=lambda row: float(row["target_notional"]))
        notional = float(selected["target_notional"])
        price = float(selected["reference_price"])
        if notional <= 0 or price <= 0:
            raise ValueError("selected size row must have positive notional and price")
        shares = notional / price
        panel_rows = dataset["panel_rows"]
        if not isinstance(panel_rows, list):
            raise ValueError("dataset panel is unavailable")
        measured = VolumeWindow(dataset, sized["as_of"], lookback).measure(selected["instrument_id"])
        if measured is None or measured[0] <= 0:
            raise ValueError("size binding requires complete volume evidence with a positive total")
        amount, volumes, evidence = measured
        adv = float(amount)
        returns: list[float] = []

        def _finite(value: Any) -> float | None:
            if isinstance(value, bool):
                return None
            if isinstance(value, (int, float)):
                number = float(value)
            elif isinstance(value, str):
                try:
                    number = float(value)
                except ValueError:
                    return None
            else:
                return None
            return number if math.isfinite(number) else None

        for row in panel_rows:
            if not isinstance(row, dict) or row.get("instrument_id") != selected["instrument_id"]:
                continue
            if aware_timestamp(row["timestamp"]) <= aware_timestamp(sized["as_of"]):
                ret = _finite(row.get("return_1"))
                if ret is not None:
                    returns.append(ret)
        if len(returns) < 20:
            raise ValueError("selected instrument lacks enough panel history for size binding")
        mean_ret = sum(returns) / len(returns)
        variance = sum((value - mean_ret) ** 2 for value in returns) / (len(returns) - 1)
        volatility = math.sqrt(max(variance, 0.0))
        if volatility <= 0:
            raise ValueError("return volatility must be positive")
        if kind == "liquidity-var":
            if any(key in inputs for key in
                   ("position_value", "volatility", "average_daily_value")):
                raise ValueError(
                    "calculator inputs must leave position_value, volatility and "
                    "average_daily_value unbound")
            bound = {
                "position_value": notional,
                "volatility": volatility,
                "average_daily_value": adv,
                **inputs,
            }
            extraction = "RESEARCH_SIZE_LARGEST_NAME_LIQUIDITY_VAR"
        elif kind == "participation-schedule":
            if any(key in inputs for key in ("shares", "volumes")):
                raise ValueError("calculator inputs must leave shares and volumes unbound")
            whole_shares = int(selected["quantity"])
            if whole_shares < 1:
                raise ValueError("participation schedule needs a positive whole-share quantity")
            volume_forecast = volumes
            if not volume_forecast:
                raise ValueError("participation schedule needs a volume forecast")
            bound = {
                "shares": whole_shares,
                "volumes": volume_forecast,
                **inputs,
            }
            extraction = "RESEARCH_SIZE_LARGEST_NAME_PARTICIPATION_SCHEDULE"
        elif kind == "shortfall-simulation":
            if any(key in inputs for key in ("trades", "volatility")):
                raise ValueError("calculator inputs must leave trades and volatility unbound")
            intervals = inputs.get("intervals", 5)
            if isinstance(intervals, bool) or not isinstance(intervals, int) or not 1 <= intervals <= 64:
                raise ValueError("shortfall-simulation binding needs intervals in [1, 64]")
            whole_shares = int(selected["quantity"])
            if whole_shares < intervals:
                raise ValueError("shortfall-simulation needs quantity at least equal to intervals")
            base, rem = divmod(whole_shares, intervals)
            trades = [base + (1 if index < rem else 0) for index in range(intervals)]
            bound = {
                "trades": trades,
                "volatility": volatility * price,
                **{key: value for key, value in inputs.items() if key != "intervals"},
            }
            if "interval" not in bound or "temporary_impact" not in bound:
                raise ValueError("shortfall-simulation binding requires interval and temporary_impact")
            extraction = "RESEARCH_SIZE_LARGEST_NAME_SHORTFALL_SIMULATION"
        else:
            if any(key in inputs for key in ("shares", "volatility")):
                raise ValueError("calculator inputs must leave shares and volatility unbound")
            if "temporary_impact" not in inputs or "horizon" not in inputs or "intervals" not in inputs:
                raise ValueError("almgren-chriss binding requires horizon, intervals and temporary_impact")
            bound = {
                "shares": shares,
                "volatility": volatility * price,
                **inputs,
            }
            extraction = "RESEARCH_SIZE_LARGEST_NAME_ALMGREN_CHRISS"
        source = {
            "size_id": sized["size_id"], "dataset_id": dataset["dataset_id"],
            "dataset_classification": dataset["classification"],
            "screen_id": sized["screen_id"],
            "instrument_id": selected["instrument_id"],
            "adv_lookback_bars": lookback,
            "volume_window": evidence,
            "observations": len(returns),
            "extraction": extraction,
            "trading_approved": False,
        }
        return self.journal.save(kind, bound, source=source)

    @staticmethod
    def _trailing_vol_regime(panel_rows: Any, instruments: list[str],
                             short_bars: int, long_bars: int) -> dict[str, Any]:
        """Descriptive trailing-vol regime from an aligned return panel.

        ``regime_scale`` is ``long_vol / short_vol`` clipped to ``[0.1, 10]``.
        Values above one mean the recent window is quieter than the long window.
        Per-name scales use the same ratio on each instrument return series.
        This is not an HMM and does not approve trading.
        """
        if not 5 <= short_bars < long_bars <= 252:
            raise ValueError("regime windows must satisfy 5 <= short < long <= 252")
        matrix, _skipped = aligned_returns(panel_rows, instruments, "return_1")
        if len(matrix) < long_bars:
            raise ValueError("aligned return panel is shorter than the long regime window")
        import numpy as np
        panel = np.asarray(matrix, dtype=float)
        equal = panel.mean(axis=1)
        short_vol = float(np.std(equal[-short_bars:], ddof=1))
        long_vol = float(np.std(equal[-long_bars:], ddof=1))
        if not (short_vol == short_vol and long_vol == long_vol) or long_vol <= 0:
            raise ValueError("regime volatilities are not finite and positive")
        portfolio_scale = min(max((long_vol / short_vol) if short_vol > 0 else 1.0, 0.1), 10.0)
        name_scales: list[float] = []
        for column in range(panel.shape[1]):
            series = panel[:, column]
            name_short = float(np.std(series[-short_bars:], ddof=1))
            name_long = float(np.std(series[-long_bars:], ddof=1))
            if not (name_short == name_short and name_long == name_long) or name_long <= 0:
                name_scales.append(1.0)
                continue
            name_scales.append(min(max((name_long / name_short) if name_short > 0 else 1.0, 0.1), 10.0))
        return {
            "short_bars": short_bars,
            "long_bars": long_bars,
            "short_vol": short_vol,
            "long_vol": long_vol,
            "regime_scale": portfolio_scale,
            "name_scales": name_scales,
            "observations": len(matrix),
            "method": "DESCRIPTIVE_TRAILING_VOLATILITY_NOT_HMM",
        }

    @staticmethod
    def _screen_alphas(kind: str, inputs: dict[str, Any], fields: dict[str, Any], parent_source: dict[str, Any],
                       by_name: dict[str, Any], instruments: list[str],
                       covariance: list[list[float]]) -> tuple[dict[str, Any], list[str]]:
        """Signed expected returns with stance-consistent bounds in covariance order."""
        reserved = {"expected_returns", "covariance", "lower_bounds", "upper_bounds", "observations"}
        if reserved & set(inputs):
            raise ValueError("calculator inputs must leave expected_returns, covariance, bounds and observations unbound")
        scale = bound_scale(fields)

        def weight(name: str) -> float:
            row = by_name[name]
            return 0.0 if row.get("stance") == "RESEARCH_HOLD" else float(row.get("research_weight", 0))

        if kind == "robust-allocation":
            keep = [i for i, name in enumerate(instruments) if weight(name) > 0]
            if len(keep) < 2:
                raise ValueError("robust long-only allocation needs at least two research buys")
            return ({"covariance": [[covariance[i][j] for j in keep] for i in keep],
                     "expected_returns": [scale * weight(instruments[i]) for i in keep],
                     "observations": parent_source["observations"]}, [instruments[i] for i in keep])
        alphas = [weight(name) for name in instruments]
        if not any(alphas):
            raise ValueError("screen has no actionable research weights")
        cap = number(inputs.get("max_name", 1.0), "max_name", positive=True, high=10.0)
        return ({"expected_returns": [scale * value for value in alphas],
                 "lower_bounds": [-cap if value < 0 else 0.0 for value in alphas],
                 "upper_bounds": [cap if value > 0 else 0.0 for value in alphas]}, instruments)

    def _from_screen(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Bind a research screen and Ledoit-Wolf covariance into allocation research.

        Black-Litterman views are absolute unit views on actionable names using
        research_weight as the uncalibrated view return. Risk parity starts from
        equal risk budgets; optional trailing-vol windows reweight those budgets
        and scale Black-Litterman view returns. Hierarchical risk parity uses the
        pinned covariance only. The expected-return optimizers use alpha_scale
        times research_weight and never cross a name's screen stance, so sizing
        keeps their signs. No path approves trading.
        """
        fields = _fields(payload, {"operation", "screen_id", "record_id", "kind", "inputs",
                                   "regime_short_bars", "regime_long_bars", "alpha_scale"},
                         {"operation", "screen_id", "record_id", "kind", "inputs"})
        if ("regime_short_bars" in fields) != ("regime_long_bars" in fields):
            raise ValueError("regime_short_bars and regime_long_bars must be provided together")
        kind = fields["kind"]
        if not isinstance(kind, str) or kind not in SCREEN_BINDINGS:
            raise ValueError("calculator cannot be bound to a research screen")
        if kind in SCREEN_ALPHA_BINDINGS and "regime_short_bars" in fields:
            raise ValueError("regime windows apply to risk parity and Black-Litterman only")
        if kind not in SCREEN_ALPHA_BINDINGS and "alpha_scale" in fields:
            raise ValueError("alpha_scale applies to the expected-return optimizers only")
        inputs = fields["inputs"]
        if not isinstance(inputs, dict):
            raise ValueError("calculator inputs must be an object")
        parent = self.journal.replay(fields["record_id"])
        if parent["kind"] != "ledoit-wolf" or "covariance" not in parent["result"]:
            raise ValueError("covariance must come from a saved Ledoit-Wolf record")
        parent_source = parent.get("source")
        if not isinstance(parent_source, dict) or "instruments" not in parent_source:
            raise ValueError("Ledoit-Wolf record must pin its instrument order")
        instruments = list(parent_source["instruments"])
        covariance = parent["result"]["covariance"]
        if len(covariance) != len(instruments):
            raise ValueError("covariance dimension does not match pinned instruments")
        from gig.service.research_screen import ResearchScreenWorkspace
        screen = ResearchScreenWorkspace(self.directory).load(fields["screen_id"])
        if screen.get("dataset_id") != parent_source.get("dataset_id"):
            raise ValueError("screen and covariance must share one dataset identity")
        by_name = {row["instrument_id"]: row for row in screen["rows"]}
        if any(name not in by_name for name in instruments):
            raise ValueError("covariance instruments must appear on the research screen")
        count = len(instruments)
        market_weights = [1.0 / count] * count
        regime: dict[str, Any] | None = None
        if "regime_short_bars" in fields:
            dataset = PersistedDatasetWorkspace(self.directory).load(screen["dataset_id"])
            regime = self._trailing_vol_regime(
                dataset["panel_rows"], instruments,
                int(fields["regime_short_bars"]), int(fields["regime_long_bars"]))
        bound: dict[str, Any] = {"covariance": covariance}
        if kind == "risk-parity":
            if any(key in inputs for key in ("covariance", "budgets")):
                raise ValueError("calculator inputs must leave covariance and budgets unbound")
            budgets = list(market_weights)
            if regime is not None:
                tilted = [base * scale for base, scale
                          in zip(budgets, regime["name_scales"], strict=True)]
                total = sum(tilted)
                if total <= 0:
                    raise ValueError("regime-tilted risk budgets must stay positive")
                budgets = [value / total for value in tilted]
            bound["budgets"] = budgets
            bound.update(inputs)
        elif kind in SCREEN_ALPHA_BINDINGS:
            alpha, instruments = self._screen_alphas(kind, inputs, fields, parent_source, by_name, instruments, covariance)
            bound.update(alpha)
            # Multi-period planning has no name limit of its own; max_name only sets its bounds.
            bound.update({key: value for key, value in inputs.items()
                          if key != "max_name" or kind == "market-neutral"})
        elif kind == "hierarchical-risk-parity":
            if "covariance" in inputs:
                raise ValueError("calculator inputs must leave covariance unbound")
            bound.update(inputs)
        else:
            if any(key in inputs for key in
                   ("covariance", "market_weights", "views", "view_returns")):
                raise ValueError(
                    "calculator inputs must leave covariance, market_weights, views and "
                    "view_returns unbound")
            views: list[list[float]] = []
            view_returns: list[float] = []
            view_scale = float(regime["regime_scale"]) if regime is not None else 1.0
            for index, name in enumerate(instruments):
                row = by_name[name]
                if row.get("stance") == "RESEARCH_HOLD" or float(row.get("research_weight", 0)) == 0.0:
                    continue
                vector = [0.0] * count
                vector[index] = 1.0
                views.append(vector)
                view_returns.append(float(row["research_weight"]) * view_scale)
            if not views:
                raise ValueError("screen has no actionable research views for Black-Litterman")
            bound.update({
                "market_weights": market_weights,
                "views": views,
                "view_returns": view_returns,
                **inputs,
            })
        extraction = ("RESEARCH_SCREEN_REGIME_TILTED_LEDOIT_WOLF_COVARIANCE"
                      if regime is not None else
                      "RESEARCH_SCREEN_SCALED_WEIGHTS_AS_ALPHA_PINNED_LEDOIT_WOLF_COVARIANCE"
                      if kind in SCREEN_ALPHA_BINDINGS else
                      "RESEARCH_SCREEN_VIEWS_PINNED_LEDOIT_WOLF_COVARIANCE")
        source = {
            "screen_id": screen["screen_id"],
            "parent_record_id": parent["record_id"],
            "parent_kind": "ledoit-wolf",
            "dataset_id": screen["dataset_id"],
            "dataset_classification": parent_source.get("dataset_classification",
                                                       screen.get("input_classification")),
            "instruments": instruments,
            "argument": "covariance",
            "extraction": extraction,
            "trading_approved": False,
            "view_count": len(bound.get("views", [])),
        }
        if kind in SCREEN_ALPHA_BINDINGS:
            source["alpha_scale"] = bound_scale(fields)
            source["alpha_calibration"] = "UNCALIBRATED_RESEARCH_WEIGHTS"
        if regime is not None:
            source["regime"] = {
                "short_bars": regime["short_bars"],
                "long_bars": regime["long_bars"],
                "short_vol": regime["short_vol"],
                "long_vol": regime["long_vol"],
                "regime_scale": regime["regime_scale"],
                "name_scales": regime["name_scales"],
                "observations": regime["observations"],
                "method": regime["method"],
            }
        return self.journal.save(kind, bound, source=source)

    def _from_options(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Bind a saved options research run into SVI/SABR, Greeks or Heston calibration.

        SVI uses admitted CALL rows with finite IV and log-forward moneyness;
        total variance is ``iv**2 * ttm``. Greeks bind one admitted contract's
        inverted IV. Heston uses explicitly selected admitted European quote
        midpoints across maturities. Research-only; no OPRA or trading path.
        """
        fields = _fields(payload, {"operation", "options_run_id", "kind", "expiry", "contract_id", "contract_ids", "inputs"},
                         {"operation", "options_run_id", "kind", "inputs"})
        kind = fields["kind"]
        if not isinstance(kind, str) or kind not in OPTIONS_BINDINGS:
            raise ValueError("calculator cannot be bound to a saved options run")
        inputs = fields["inputs"]
        if not isinstance(inputs, dict):
            raise ValueError("calculator inputs must be an object")
        from gig.service.options_workspace import OptionsWorkspace
        options = OptionsWorkspace(self.directory).load(fields["options_run_id"])
        if kind == "dupire-local-vol":
            if inputs or any(key in fields for key in ("expiry", "contract_id", "contract_ids")):
                raise ValueError("Dupire binds the complete admitted CALL grid; axis overrides and subsets are refused")
            calls = [row for row in options.get("rows", []) if row.get("right") == "CALL"]
            if not 15 <= len(calls) <= 4096:
                raise ValueError("Dupire needs a complete grid of at least 3 expiries and 5 log-moneyness points")
            grid: dict[float, dict[float, dict[str, Any]]] = {}
            for row in calls:
                if (row.get("state") != "AVAILABLE" or row.get("style") != "EUROPEAN"
                        or row.get("implied_volatility") is None or row.get("log_forward_moneyness") is None):
                    raise ValueError("Dupire requires every CALL in the run to have admitted European IV")
                time, coordinate = float(row["ttm"]), float(row["log_forward_moneyness"])
                cell = grid.setdefault(time, {})
                if coordinate in cell:
                    raise ValueError("ambiguous duplicate Dupire grid coordinate")
                cell[coordinate] = row
            times = sorted(grid)
            coordinates = sorted(grid[times[0]])
            if (not 3 <= len(times) <= 64 or not 5 <= len(coordinates) <= 64
                    or any(set(grid[t]) != set(coordinates) for t in times)):
                raise ValueError("Dupire needs an exact rectangular log-forward grid; no interpolation or strike rounding")
            variance = [[float(grid[t][k]["implied_volatility"])**2*t for k in coordinates] for t in times]
            grid_contract_ids = [[grid[t][k]["contract_id"] for k in coordinates] for t in times]
            source = {
                "options_run_id": options["run_id"], "underlying_id": options["underlying_id"],
                "options_input_classification": options["input_classification"],
                "source_snapshot_id": options["source_snapshot_id"], "grid_contract_ids": grid_contract_ids,
                "argument": "expiries/log_moneyness/total_variance",
                "extraction": "EXACT_ADMITTED_CALL_IV_GRID_NO_INTERPOLATION",
                "total_variance_classification": "MODEL_ESTIMATE_FROM_MIDPOINT_IV",
                "local_volatility_observed": False, "trading_approved": False,
            }
            return self.journal.save(kind, {"expiries": times, "log_moneyness": coordinates,
                                            "total_variance": variance}, source=source)
        if kind == "ssvi-surface":
            if inputs or any(key in fields for key in ("expiry", "contract_id", "contract_ids")):
                raise ValueError("the surface binds every admitted CALL; overrides and subsets are refused")
            by_time: dict[float, dict[float, dict[str, Any]]] = {}
            calls = [row for row in options.get("rows", []) if row.get("right") == "CALL"]
            admitted = [row for row in calls if row.get("state") == "AVAILABLE" and row.get("style") == "EUROPEAN"
                        and row.get("implied_volatility") is not None and row.get("log_forward_moneyness") is not None]
            for row in admitted:
                cell = by_time.setdefault(float(row["ttm"]), {})
                if float(row["log_forward_moneyness"]) in cell:
                    raise ValueError("options run repeats a CALL at one expiry and strike")
                cell[float(row["log_forward_moneyness"])] = row
            usable = {t: cell for t, cell in by_time.items() if len(cell) >= 3}
            if len(usable) < 2:
                raise ValueError("the surface needs at least two expiries with three admitted CALL volatilities each")
            slices = [{"ttm": t, "log_moneyness": sorted(usable[t]),
                       "total_variance": [float(usable[t][k]["implied_volatility"])**2*t for k in sorted(usable[t])]}
                      for t in sorted(usable)]
            used = sum(len(cell) for cell in usable.values())
            source = {
                "options_run_id": options["run_id"], "underlying_id": options["underlying_id"],
                "options_input_classification": options["input_classification"],
                "source_snapshot_id": options["source_snapshot_id"],
                "contract_ids": [[usable[t][k]["contract_id"] for k in sorted(usable[t])] for t in sorted(usable)],
                "calls_in_run": len(calls), "calls_used": used, "calls_left_out": len(calls)-used,
                "argument": "slices", "extraction": "ADMITTED_CALL_IV_ALL_EXPIRIES_WITH_THREE_STRIKES",
                "trading_approved": False, "options_trading_approved": False,
            }
            return self.journal.save(kind, {"slices": slices}, source=source)
        if kind == "heston-calibration":
            if any(key in inputs for key in ("spot", "rate", "div", "quotes")):
                raise ValueError("calculator inputs must leave spot, rate, div and quotes unbound")
            if "expiry" in fields or "contract_id" in fields:
                raise ValueError("Heston calibration binds contract_ids, not one expiry or contract")
            contract_ids = fields.get("contract_ids")
            if not isinstance(contract_ids, list) or not 8 <= len(contract_ids) <= 24 \
                    or any(not isinstance(item, str) or not item or len(item) > 128 for item in contract_ids) \
                    or len(set(contract_ids)) != len(contract_ids):
                raise ValueError("Heston calibration needs 8 to 24 distinct contract_ids")
            by_id = {row.get("contract_id"): row for row in options.get("rows", []) if isinstance(row, dict)}
            selected_contracts = []
            for contract_id in contract_ids:
                row = by_id.get(contract_id)
                if row is None:
                    raise ValueError("options run does not contain every selected contract")
                if row.get("state") != "AVAILABLE" or row.get("style") != "EUROPEAN" \
                        or row.get("midpoint") is None or row.get("ttm") is None:
                    raise ValueError("Heston calibration needs admitted European quote midpoints")
                selected_contracts.append(row)
            bound = {
                "spot": float(options["spot"]),
                "rate": float((options.get("request") or {}).get("rate", 0.0)),
                "div": float((options.get("request") or {}).get("dividend_yield", 0.0)),
                "quotes": [
                    {"strike": float(row["strike"]), "ttm": float(row["ttm"]),
                     "call": row.get("right") == "CALL", "price": float(row["midpoint"])}
                    for row in selected_contracts
                ],
                **inputs,
            }
            source = {
                "options_run_id": options["run_id"],
                "underlying_id": options["underlying_id"],
                "options_input_classification": options["input_classification"],
                "source_snapshot_id": options["source_snapshot_id"],
                "contract_ids": contract_ids,
                "argument": "spot/rate/div/quotes",
                "extraction": "ADMITTED_EUROPEAN_OPTION_MIDPOINTS_HESTON",
                "trading_approved": False,
                "options_trading_approved": False,
            }
            return self.journal.save(kind, bound, source=source)
        if kind == "option-greeks-advanced":
            if any(key in inputs for key in ("spot", "strike", "vol", "ttm", "call", "rate", "div")):
                raise ValueError(
                    "calculator inputs must leave spot, strike, vol, ttm, call, rate and div unbound")
            contract_id = fields.get("contract_id")
            rows = [
                row for row in options.get("rows", [])
                if row.get("state") == "AVAILABLE" and row.get("implied_volatility") is not None
                and row.get("ttm") is not None and float(row["ttm"]) > 0
                and row.get("strike") is not None
            ]
            if contract_id is not None:
                rows = [row for row in rows if row.get("contract_id") == contract_id]
            if not rows:
                raise ValueError("options run has no admitted contract for higher-order Greeks")
            selected = min(rows, key=lambda row: abs(float(row.get("log_forward_moneyness") or 0.0)))
            request = options.get("request") or {}
            bound = {
                "spot": float(options["spot"]),
                "strike": float(selected["strike"]),
                "rate": float(request.get("rate", 0.0)),
                "div": float(request.get("dividend_yield", 0.0)),
                "vol": float(selected["implied_volatility"]),
                "ttm": float(selected["ttm"]),
                "call": selected.get("right") == "CALL",
                **inputs,
            }
            source = {
                "options_run_id": options["run_id"],
                "underlying_id": options["underlying_id"],
                "contract_id": selected["contract_id"],
                "expiry": selected.get("expiry"),
                "argument": "spot/strike/vol/ttm",
                "extraction": "ADMITTED_OPTION_IV_HIGHER_ORDER_GREEKS",
                "trading_approved": False,
                "options_trading_approved": False,
            }
            return self.journal.save(kind, bound, source=source)
        if kind == "sabr-smile":
            if any(key in inputs for key in ("forward", "strikes", "implied_volatilities", "ttm")):
                raise ValueError(
                    "calculator inputs must leave forward, strikes, implied_volatilities and ttm unbound")
            rows = [row for row in options.get("rows", [])
                    if row.get("right") == "CALL" and row.get("state") == "AVAILABLE"
                    and row.get("implied_volatility") is not None
                    and row.get("strike") is not None and row.get("ttm") is not None
                    and float(row["ttm"]) > 0]
            if "expiry" in fields:
                expiry = fields["expiry"]
                rows = [row for row in rows if row.get("expiry") == expiry]
            else:
                expiries = sorted({row["expiry"] for row in rows})
                if not expiries:
                    raise ValueError("options run has no admitted CALL smile for SABR")
                expiry = expiries[0]
                rows = [row for row in rows if row.get("expiry") == expiry]
            ordered = sorted(rows, key=lambda row: float(row["strike"]))
            if len(ordered) < 3:
                raise ValueError("SABR binding needs at least three admitted CALL quotes on one expiry")
            strikes = [float(row["strike"]) for row in ordered]
            if len(set(strikes)) != len(strikes):
                raise ValueError("options smile has duplicate strikes on the selected expiry")
            ttm = float(ordered[0]["ttm"])
            if any(not math.isclose(float(row["ttm"]), ttm, rel_tol=0., abs_tol=1e-12)
                   for row in ordered):
                raise ValueError("SABR binding needs one common time to expiry")
            request = options.get("request") or {}
            rate = float(request.get("rate", 0.))
            div = float(request.get("dividend_yield", 0.))
            forward = float(options["spot"])*math.exp((rate-div)*ttm)
            bound = {
                "forward": forward,
                "strikes": strikes,
                "implied_volatilities": [float(row["implied_volatility"]) for row in ordered],
                "ttm": ttm,
                **inputs,
            }
            source = {
                "options_run_id": options["run_id"],
                "underlying_id": options["underlying_id"],
                "expiry": expiry,
                "quotes": len(ordered),
                "argument": "forward/strikes/implied_volatilities/ttm",
                "extraction": "ADMITTED_CALL_IV_SABR_ONE_EXPIRY",
                "trading_approved": False,
                "options_trading_approved": False,
            }
            return self.journal.save(kind, bound, source=source)
        if any(key in inputs for key in ("log_moneyness", "total_variance")):
            raise ValueError("calculator inputs must leave log_moneyness and total_variance unbound")
        rows = [row for row in options.get("rows", [])
                if row.get("right") == "CALL" and row.get("state") == "AVAILABLE"
                and row.get("implied_volatility") is not None
                and row.get("log_forward_moneyness") is not None
                and row.get("ttm") is not None and float(row["ttm"]) > 0]
        if "expiry" in fields:
            expiry = fields["expiry"]
            rows = [row for row in rows if row.get("expiry") == expiry]
        else:
            expiries = sorted({row["expiry"] for row in rows})
            if not expiries:
                raise ValueError("options run has no admitted CALL smile for SVI")
            expiry = expiries[0]
            rows = [row for row in rows if row.get("expiry") == expiry]
        ordered = sorted(rows, key=lambda row: float(row["log_forward_moneyness"]))
        if len(ordered) < 5:
            raise ValueError("SVI binding needs at least five admitted CALL quotes on one expiry")
        log_moneyness = [float(row["log_forward_moneyness"]) for row in ordered]
        if len(set(log_moneyness)) != len(log_moneyness):
            raise ValueError("options smile has duplicate log-moneyness on the selected expiry")
        total_variance = [
            float(row["implied_volatility"]) ** 2 * float(row["ttm"]) for row in ordered
        ]
        source = {
            "options_run_id": options["run_id"],
            "underlying_id": options["underlying_id"],
            "expiry": expiry,
            "quotes": len(ordered),
            "argument": "log_moneyness/total_variance",
            "extraction": "ADMITTED_CALL_IV_TOTAL_VARIANCE_ONE_EXPIRY",
            "trading_approved": False,
            "options_trading_approved": False,
        }
        return self.journal.save(kind, {**inputs, "log_moneyness": log_moneyness,
                                        "total_variance": total_variance}, source=source)

    def _from_signal(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Bind a saved multi-model signal's out-of-sample rank ICs into online model weighting.

        A model's loss on a date is ``(1-IC)/2``. Only dates every model scored
        are used; the signal already admits outcomes known before its decision.
        """
        fields = _fields(payload, {"operation", "signal_id", "kind", "inputs"}, {"operation", "signal_id", "kind", "inputs"})
        if fields["kind"] != "online-weights":
            raise ValueError("calculator cannot be bound to a saved signal")
        inputs = fields["inputs"]
        if not isinstance(inputs, dict) or {"losses", "loss_bound"} & set(inputs):
            raise ValueError("calculator inputs must leave losses and loss_bound unbound")
        from gig.service.signal_workspace import SignalWorkspace
        signal = SignalWorkspace(self.directory).load(fields["signal_id"])
        models = [row for row in signal["diagnostics"] if "run_id" in row and row.get("dates")]
        if len(models) < 2:
            raise ValueError("online weighting needs a saved signal with at least two scored model runs")
        history = [{point["timestamp"]: float(point["ic"]) for point in row["dates"]} for row in models]
        common = sorted(set.intersection(*(set(item) for item in history)), key=aware_timestamp)
        if len(common) < 10:
            raise ValueError("online weighting needs at least ten dates scored by every model")
        losses = [[min(max((1-item[stamp])/2, 0.0), 1.0) for item in history] for stamp in common]
        source = {"signal_id": signal["signal_id"], "dataset_id": signal["dataset_id"],
                  "dataset_classification": signal["input_classification"],
                  "models": [row["model"] for row in models], "run_ids": [row["run_id"] for row in models],
                  "observations": len(common), "skipped_unmatched_dates": len(set.union(*(set(i) for i in history)))-len(common),
                  "first_date": common[0], "last_date": common[-1],
                  "loss": "ONE_MINUS_RANK_IC_OVER_TWO",
                  "label_delay": "WITHIN_HISTORY_WEIGHTS_IGNORE_FORWARD_LABEL_DELAY_FINAL_WEIGHTS_DO_NOT",
                  "extraction": "SAVED_SIGNAL_COMMON_DATE_OOS_RANK_IC", "trading_approved": False}
        return self.journal.save("online-weights", {**inputs, "losses": losses, "loss_bound": 1.0}, source=source)

    def _from_size_record(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Bind research sizes and a Ledoit-Wolf covariance into stress and hedging research.

        Weights follow signed size notionals over portfolio notional. Covariance
        stays pinned from the parent record. Caller supplies the scenario or hedges.
        """
        fields = _fields(payload, {"operation", "size_id", "record_id", "kind", "inputs"},
                         {"operation", "size_id", "record_id", "kind", "inputs"})
        kind = fields["kind"]
        if not isinstance(kind, str) or kind not in SIZE_RECORD_BINDINGS:
            raise ValueError("calculator cannot bind research sizes with a covariance record")
        inputs = fields["inputs"]
        argument, needed = SIZE_RECORD_BINDINGS[kind]
        if not isinstance(inputs, dict) or any(key in inputs for key in (argument, "covariance")):
            raise ValueError(f"calculator inputs must leave {argument} and covariance unbound")
        if any(key not in inputs for key in needed):
            raise ValueError(f"{kind} requires {' and '.join(needed)}")
        from gig.service.research_strategy import ResearchStrategyWorkspace
        sized = ResearchStrategyWorkspace(self.directory).load_size(fields["size_id"])
        parent = self.journal.replay(fields["record_id"])
        if parent["kind"] != "ledoit-wolf" or "covariance" not in parent["result"]:
            raise ValueError("covariance must come from a saved Ledoit-Wolf record")
        parent_source = parent.get("source")
        if not isinstance(parent_source, dict) or "instruments" not in parent_source:
            raise ValueError("Ledoit-Wolf record must pin its instrument order")
        instruments = list(parent_source["instruments"])
        size_weights = {
            row["instrument_id"]: (
                float(row["target_notional"]) / float(sized["request"]["portfolio_notional"])
                if row["side"] == "buy"
                else -float(row["target_notional"]) / float(sized["request"]["portfolio_notional"])
            )
            for row in sized["rows"]
        }
        if any(name not in size_weights for name in instruments):
            raise ValueError("covariance instruments must appear in the research size")
        if sized["dataset_id"] != parent_source.get("dataset_id"):
            raise ValueError("size and covariance must share one dataset identity")
        weights = [size_weights[name] for name in instruments]
        covariance = parent["result"]["covariance"]
        if len(covariance) != len(instruments):
            raise ValueError("covariance dimension does not match pinned instruments")
        source = {
            "size_id": sized["size_id"],
            "screen_id": sized["screen_id"],
            "parent_record_id": parent["record_id"],
            "parent_kind": "ledoit-wolf",
            "dataset_id": sized["dataset_id"],
            "dataset_classification": parent_source.get("dataset_classification",
                                                       sized.get("input_classification")),
            "instruments": instruments,
            "argument": f"{argument}/covariance",
            "extraction": "RESEARCH_SIZE_WEIGHTS_PINNED_LEDOIT_WOLF_COVARIANCE",
            "trading_approved": False,
        }
        return self.journal.save(kind, {**inputs, argument: weights, "covariance": covariance},
                                 source=source)
