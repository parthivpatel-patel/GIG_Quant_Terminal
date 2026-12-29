"""A desk for pair research: a dataset from stored bars, a saved study, and the later-date path.

The study itself is the existing pair experiment. This desk only prepares the dataset, lists what is saved, and
summarizes a run. Nothing here approves a trade.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any

from gig.data.ingestion import UniverseStore
from gig.data.validated import CLASSIFICATIONS
from gig.research.persisted_data import DatasetUnavailable, fixed_path, stored_catalog
from gig.research.persisted_pairs import configuration
from gig.service.contracts import Contract, State
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.pairs_workspace import PairsResearchWorkspace
from gig.service.serialization import public_error
from gig.service.workspace import _fields
from gig.timestamps import aware_timestamp

LIMITS = ("TRAINING_ONLY_SCREENS_WITH_A_BONFERRONI_CORRECTION. LATER_DATES_ARE_SCORED_WITH_A_CAUSAL_HEDGE. "
          "FRACTIONAL_WEIGHTS_NOT_A_SHARE_LEDGER. A_UNIVERSE_PREPARED_HERE_IS_USD_AND_KNOWN_FROM_THE_FIRST_DATE")
SYMBOL = re.compile(r"[A-Z][A-Z0-9.-]{0,14}\Z")
SETTINGS = ("training_window", "test_size", "embargo", "alpha", "entry_z", "cost_bps", "borrow_bps", "max_gross",
            "process_variance", "observation_variance")


def _symbol(instrument: str) -> str:
    tail = instrument.rsplit(":", 1)[-1].upper()
    if SYMBOL.fullmatch(tail) is None:
        raise ValueError(f"{instrument} cannot be a universe member: its symbol must be 1 to 15 uppercase letters, digits, dots or hyphens")
    return tail


class PairsDeskWorkspace:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def run(self, payload: dict[str, Any]) -> Contract:
        operations = {"list": self._list, "prepare": self._prepare, "study": self._study, "show": self._show, "replay": self._replay}
        operation = payload.get("operation") if isinstance(payload, dict) else None
        if not isinstance(operation, str) or operation not in operations:
            raise ValueError(f"pairs desk operation must be one of {', '.join(operations)}")
        try:
            data = operations[operation](payload)
        except FileNotFoundError:
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({"assumption_limits": LIMITS, **data, "operation": "pairs-desk-"+operation, "trading_approved": False,
                               "classification": "MODEL_ESTIMATE"}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="persisted-pair-research", classification="MODEL_ESTIMATE" if data else "UNAVAILABLE",
                              scope="workspace.pairs-desk", readiness="RESEARCH_ONLY", evidence_state="RESEARCH_OUTPUT",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _datasets(self) -> list[dict[str, Any]]:
        index = fixed_path(self.directory, "research-datasets/datasets.sqlite")
        if not index.is_file():
            return []
        with sqlite3.connect(index.as_uri()+"?mode=ro", uri=True) as connection:
            entries = connection.execute("SELECT dataset_id,as_of FROM datasets ORDER BY as_of DESC LIMIT 200").fetchall()
        rows = []
        for identity, as_of in entries:
            document = PersistedDatasetWorkspace(self.directory).load(identity)
            names = sorted({row["instrument_id"] for row in document["panel_rows"]})
            rows.append({"dataset_id": identity, "as_of": as_of, "source": document["source"], "classification": document["classification"],
                         "currency": document["request"]["currency"], "universe_id": document["request"]["universe_id"],
                         "names": len(names), "start": document["request"]["start"], "end": document["request"]["end"],
                         "panel_rows": document["diagnostics"]["panel_rows"]})
        return rows

    def _runs(self) -> list[dict[str, Any]]:
        path = fixed_path(self.directory, "pairs-research/pairs.sqlite")
        if not path.is_file():
            return []
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as connection:
            entries = connection.execute("SELECT run_id,as_of FROM runs ORDER BY as_of DESC LIMIT 200").fetchall()
        workspace, rows = PairsResearchWorkspace(self.directory), []
        for identity, as_of in entries:
            body = workspace.load(identity)
            rows.append({"run_id": identity, "dataset_id": body["dataset_id"], "as_of": as_of, "source": body["source"],
                         "selected": body["metrics"]["selected_pair_folds"], "evaluations": body["metrics"]["evaluations"],
                         "net_return": body["metrics"]["hypothetical_compounded_net_return"], "proposals": len(body["proposals"])})
        return rows

    def _list(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        catalog = stored_catalog(self.directory)
        return {"datasets": self._datasets(), "runs": self._runs(), "bars": [row for row in catalog["bars"] if row["readable"]],
                "universes": catalog["universes"]}

    def _prepare(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Admit a USD universe of the chosen names when none is named, then save a dataset of those stored bars."""
        fields = _fields(payload, {"operation", "source", "classification", "currency", "names", "start", "end", "as_of", "universe_id"},
                         {"operation", "source", "classification", "currency", "names", "start", "end", "as_of"})
        if fields["currency"] != "USD" or fields["classification"] not in CLASSIFICATIONS:
            return {"dataset": None, "refused": "a prepared universe is USD, and the data class must be one the archive accepts"}
        names = fields["names"]
        if not isinstance(names, list) or not 2 <= len(names) <= 8 or len(set(names)) != len(names) or any(not isinstance(name, str) for name in names):
            raise ValueError("choose 2 to 8 different names")
        start, end, cutoff = (aware_timestamp(fields[key]) for key in ("start", "end", "as_of"))
        if not start < end <= cutoff:
            return {"dataset": None, "refused": "the window must start before it ends, and end by the cutoff"}
        universe = fields.get("universe_id")
        if universe is None:
            try:
                members = [{"instrument_id": name, "symbol": _symbol(name), "calendar": "XNYS", "currency": "USD"} for name in names]
            except ValueError as problem:
                return {"dataset": None, "refused": str(problem)}
            if len({row["symbol"] for row in members}) != len(members):
                return {"dataset": None, "refused": "two names share a symbol"}
            universe = "pairs-"+hashlib.sha256(",".join(sorted(names)).encode()).hexdigest()[:24]
            known = (start-timedelta(days=1)).isoformat()
            UniverseStore(fixed_path(self.directory, "universe.sqlite")).ingest(
                {"universe_id": universe, "source": "pairs-desk", "effective_at": known, "available_at": known, "members": members})
        elif not isinstance(universe, str) or not universe:
            raise ValueError("a universe id must be text")
        request = {"source": fields["source"], "classification": fields["classification"], "currency": "USD", "universe_id": universe,
                   "start": start.isoformat(), "end": end.isoformat(), "as_of": cutoff.isoformat(), "decision_delay_seconds": 0,
                   "horizon": 1, "lookback": 5, "adjustment": "RAW"}
        try:
            built = PersistedDatasetWorkspace(self.directory).build(request).to_dict()
        except DatasetUnavailable as problem:
            return {"dataset": None, "refused": str(problem)}
        except ValueError as problem:
            return {"dataset": None, "refused": str(problem)}
        if built["state"] != State.AVAILABLE or built["data"] is None:
            return {"dataset": None, "refused": "the stored bars cannot make a dataset for these names and dates"}
        document = built["data"]
        kept = {row["instrument_id"] for row in document["panel_rows"]}
        missing = [name for name in names if name not in kept]
        if missing:
            return {"dataset": None, "refused": f"the dataset left out {', '.join(missing)}"}
        return {"dataset": {"dataset_id": document["dataset_id"], "as_of": document["as_of"], "source": document["source"],
                            "names": len(kept), "panel_rows": document["diagnostics"]["panel_rows"],
                            "universe_id": universe}, "refused": None}

    def _study(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "dataset_id", *SETTINGS}, {"operation", "dataset_id"})
        request = {key: fields[key] for key in fields if key != "operation"}
        configuration(request)
        found = PairsResearchWorkspace(self.directory).run(request).to_dict()
        if found["state"] != State.AVAILABLE or found["data"] is None:
            return {"run": None, "refused": "that dataset is no longer saved"}
        return {**self._shown(PairsResearchWorkspace(self.directory).load(found["data"]["run_id"])), "refused": None}

    def _shown(self, body: dict[str, Any]) -> dict[str, Any]:
        folds = body["folds"]
        screening = folds[-1]["screening"] if folds else []
        path, wealth = [], 1.
        by_stamp: dict[str, list[dict[str, Any]]] = {}
        for row in body["rows"]:
            by_stamp.setdefault(row["timestamp"], []).append(row)
        for stamp in sorted(by_stamp, key=aware_timestamp):
            rows = by_stamp[stamp]
            nets = [row["net_return"] for row in rows]
            zeds = [row["innovation_zscore"] for row in rows if isinstance(row.get("innovation_zscore"), (int, float))]
            if any(value is None for value in nets):
                path.append({"date": stamp[:10], "value": None, "z": (sum(zeds)/len(zeds)) if zeds else None})
                continue
            wealth *= 1+sum(float(value) for value in nets)
            path.append({"date": stamp[:10], "value": wealth, "z": (sum(zeds)/len(zeds)) if zeds else None})
        return {"run_id": body["run_id"], "dataset_id": body["dataset_id"], "source": body["source"], "as_of": body["as_of"],
                "classification": body["input_classification"], "config": body["config"], "metrics": body["metrics"],
                "screening": [{"dependent": row["dependent"], "independent": row["independent"], "selected": row["selected"],
                               "reason": row.get("rejection_reason") or row.get("code"), "pvalue": row.get("bonferroni_pvalue"),
                               "half_life": row.get("half_life_steps")} for row in screening],
                "proposals": [{"dependent": row["dependent"], "independent": row["independent"], "weights": row["weights"],
                               "timestamp": row["timestamp"]} for row in body["proposals"]],
                "path": path, "folds": len(folds)}

    def _show(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "run_id"}, {"operation", "run_id"})
        return self._shown(PairsResearchWorkspace(self.directory).load(fields["run_id"]))

    def _replay(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "run_id"}, {"operation", "run_id"})
        workspace = PairsResearchWorkspace(self.directory)
        saved = workspace.load(fields["run_id"])
        again = workspace.run({**saved["config"], "dataset_id": saved["dataset_id"]}).to_dict()
        if again["state"] != State.AVAILABLE or again["data"] is None or again["data"]["run_id"] != saved["run_id"]:
            raise ValueError("pair study replay changed")
        return {**self._shown(saved), "replay_state": "REPRODUCED_FROM_SAVED_DATASET"}
