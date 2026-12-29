"""A desk for saved CPU models: train on a dataset, read later-date scores, and replay the run.

The fit itself is the existing persisted research workspace. Nothing here approves a trade.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from gig.ml.bounded import FAMILIES
from gig.research.model_pipeline import KINDS, configuration
from gig.research.persisted_data import fixed_path
from gig.service.contracts import Contract, State
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.pairs_desk_workspace import PairsDeskWorkspace
from gig.service.persisted_research import PersistedResearchWorkspace
from gig.service.serialization import public_error
from gig.service.workspace import _fields
from gig.timestamps import aware_timestamp

LIMITS = ("PURGED_WALK_FORWARD_RESEARCH_NOT_A_PUBLISHED_MODEL. LATER_DATE_SCORES_ARE_NOT_A_TRADING_SIGNAL. "
          "UNCERTAINTY_IS_NOT_CALIBRATED")
SETTINGS = ("min_train", "test_size", "embargo", "seed")


class ModelsDeskWorkspace:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def run(self, payload: dict[str, Any]) -> Contract:
        operations = {"list": self._list, "prepare": self._prepare, "train": self._train, "show": self._show,
                      "score": self._score, "replay": self._replay}
        operation = payload.get("operation") if isinstance(payload, dict) else None
        if not isinstance(operation, str) or operation not in operations:
            raise ValueError(f"models desk operation must be one of {', '.join(operations)}")
        try:
            data = operations[operation](payload)
        except FileNotFoundError:
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({"assumption_limits": LIMITS, **data, "operation": "models-desk-"+operation, "trading_approved": False,
                               "classification": "MODEL_ESTIMATE"}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="persisted-cpu-models", classification="MODEL_ESTIMATE" if data else "UNAVAILABLE",
                              scope="workspace.models-desk", readiness="RESEARCH_ONLY", evidence_state="RESEARCH_OUTPUT",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _datasets(self) -> list[dict[str, Any]]:
        return PairsDeskWorkspace(self.directory)._datasets()

    def _runs(self) -> list[dict[str, Any]]:
        path = fixed_path(self.directory, "persisted-research/research.sqlite")
        if not path.is_file():
            return []
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as connection:
            entries = connection.execute("SELECT run_id,as_of FROM runs ORDER BY as_of DESC LIMIT 200").fetchall()
        workspace, rows = PersistedResearchWorkspace(self.directory), []
        for identity, as_of in entries:
            body = workspace.load(identity)
            rows.append({"run_id": identity, "dataset_id": body["dataset_id"], "as_of": as_of, "source": body["source"],
                         "model": body["model"], "folds": body["metrics"]["fold_count"], "scores": body["metrics"]["oos_count"],
                         "mse": body["metrics"]["mse"]})
        return rows

    def _models(self) -> list[dict[str, Any]]:
        rows = []
        for name in sorted(KINDS):
            family = FAMILIES.get(name)
            rows.append({"model": name, "kind": KINDS[name], "available": True if family is None else family.available()})
        return rows

    def _list(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        catalog = PairsDeskWorkspace(self.directory)._list({"operation": "list"})
        return {"datasets": self._datasets(), "runs": self._runs(), "models": self._models(), "bars": catalog["bars"]}

    def _prepare(self, payload: dict[str, Any]) -> dict[str, Any]:
        return PairsDeskWorkspace(self.directory)._prepare({**payload, "operation": "prepare"})

    def _shown(self, body: dict[str, Any]) -> dict[str, Any]:
        by_stamp: dict[str, list[dict[str, Any]]] = {}
        for row in body["rows"]:
            by_stamp.setdefault(row["timestamp"], []).append(row)
        path = []
        for stamp in sorted(by_stamp, key=aware_timestamp):
            rows = by_stamp[stamp]
            path.append({"date": stamp[:10],
                         "prediction": sum(float(row["prediction"]) for row in rows)/len(rows),
                         "target": sum(float(row["target"]) for row in rows)/len(rows)})
        return {"run_id": body["run_id"], "dataset_id": body["dataset_id"], "source": body["source"], "as_of": body["as_of"],
                "model": body["model"], "kind": body["prediction_kind"], "configuration": body["configuration"],
                "metrics": body["metrics"], "folds": [{"fold": row["fold"], "instrument": row.get("instrument_id", "*"),
                                                       "train": row.get("train_count"), "test": row.get("test_count"),
                                                       "start": row.get("test_start"), "end": row.get("test_end")}
                                                      for row in body["folds"]],
                "latest": [{"instrument": row["instrument_id"], "date": row["timestamp"][:10], "prediction": row["prediction"],
                            "target": row["target"]} for row in body["latest_scores"]],
                "path": path}

    def _train(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "dataset_id", "model", *SETTINGS}, {"operation", "dataset_id", "model"})
        request = {key: fields[key] for key in fields if key != "operation"}
        try:
            configuration(request)
            found = PersistedResearchWorkspace(self.directory).run(request).to_dict()
        except ValueError as problem:
            return {"run": None, "refused": str(problem)}
        if found["state"] != State.AVAILABLE or found["data"] is None:
            return {"run": None, "refused": "that dataset is no longer saved"}
        return {**self._shown(PersistedResearchWorkspace(self.directory).load(found["data"]["run_id"])), "refused": None}

    def _show(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "run_id"}, {"operation", "run_id"})
        return self._shown(PersistedResearchWorkspace(self.directory).load(fields["run_id"]))

    def _score(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "run_id", "dataset_id"}, {"operation", "run_id"})
        workspace = PersistedResearchWorkspace(self.directory)
        saved = workspace.load(fields["run_id"])
        dataset_id = fields.get("dataset_id") or saved["dataset_id"]
        found = workspace.predict({"run_id": saved["run_id"], "dataset_id": dataset_id}).to_dict()
        if found["state"] != State.AVAILABLE or found["data"] is None:
            return {**self._shown(saved), "scored": None, "refused": "those saved scores are no longer available"}
        rows = found["data"]["rows"]
        return {**self._shown(saved), "scored": {"dataset_id": dataset_id, "predictions": found["data"]["metrics"]["predictions"],
                                                 "latest": [{"instrument": row["instrument_id"], "date": row["timestamp"][:10],
                                                             "prediction": row["prediction"]} for row in rows[-8:]]},
                "refused": None}

    def _replay(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "run_id"}, {"operation", "run_id"})
        workspace = PersistedResearchWorkspace(self.directory)
        saved = workspace.load(fields["run_id"])
        again = workspace.run({**saved["configuration"], "dataset_id": saved["dataset_id"]}).to_dict()
        if again["state"] != State.AVAILABLE or again["data"] is None or again["data"]["run_id"] != saved["run_id"]:
            raise ValueError("model run replay changed")
        PersistedDatasetWorkspace(self.directory).load(saved["dataset_id"])
        return {**self._shown(saved), "replay_state": "REPRODUCED_FROM_SAVED_DATASET"}
