"""A desk for research scores: factor ranks from a dataset, and model scores weighted by prior rank correlation.

The scores themselves are the existing research-signals actions. Nothing here approves a trade.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from gig.research.persisted_data import fixed_path
from gig.service.contracts import Contract, State
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.models_desk_workspace import ModelsDeskWorkspace
from gig.service.pairs_desk_workspace import PairsDeskWorkspace
from gig.service.persisted_research import PersistedResearchWorkspace
from gig.service.serialization import public_error
from gig.service.signal_workspace import SignalWorkspace
from gig.service.workspace import _fields
from gig.timestamps import aware_timestamp

LIMITS = ("RESEARCH_SCORES_ONLY. A_SCORE_DOES_NOT_APPROVE_A_TRADE. PRIOR_RANK_CORRELATION_IS_NOT_CALIBRATED")
MODES = ("momentum", "mean_reversion", "blend", "market_neutral_momentum")
FACTOR = ("momentum_lookback", "reversion_lookback")
ENSEMBLE = ("lookback", "min_ic_observations")


class ScoresDeskWorkspace:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.signals = SignalWorkspace(self.directory)

    def run(self, payload: dict[str, Any]) -> Contract:
        operations = {"list": self._list, "prepare": self._prepare, "factor": self._factor, "ensemble": self._ensemble,
                      "show": self._show, "replay": self._replay}
        operation = payload.get("operation") if isinstance(payload, dict) else None
        if not isinstance(operation, str) or operation not in operations:
            raise ValueError(f"scores desk operation must be one of {', '.join(operations)}")
        try:
            data = operations[operation](payload)
        except FileNotFoundError:
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({"assumption_limits": LIMITS, **data, "operation": "scores-desk-"+operation,
                               "trading_approved": False, "classification": "MODEL_ESTIMATE"}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="persisted-research-signals",
                              classification="MODEL_ESTIMATE" if data else "UNAVAILABLE",
                              scope="workspace.scores-desk", readiness="RESEARCH_ONLY", evidence_state="RESEARCH_OUTPUT",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _scores(self) -> list[dict[str, Any]]:
        path = fixed_path(self.directory, "research-signals/signals.sqlite")
        if not path.is_file():
            return []
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as connection:
            entries = connection.execute("SELECT identity,as_of FROM signals ORDER BY as_of DESC LIMIT 200").fetchall()
        rows = []
        for identity, as_of in entries:
            body = self.signals.load(identity)
            rows.append({"signal_id": identity, "as_of": as_of, "source": body["source"],
                         "kind": "factor" if body.get("schema_version") == "cs-factor-rank-v1" else "ensemble",
                         "mode": (body.get("request") or {}).get("mode"), "scoring_state": body["scoring_state"],
                         "instruments": body["metrics"]["instruments"]})
        return rows

    def _list(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        catalog = PairsDeskWorkspace(self.directory)._list({"operation": "list"})
        models = ModelsDeskWorkspace(self.directory)._list({"operation": "list"})
        return {"datasets": PairsDeskWorkspace(self.directory)._datasets(), "runs": models["runs"],
                "scores": self._scores(), "bars": catalog["bars"], "modes": list(MODES)}

    def _prepare(self, payload: dict[str, Any]) -> dict[str, Any]:
        return PairsDeskWorkspace(self.directory)._prepare({**payload, "operation": "prepare"})

    def _shown(self, body: dict[str, Any]) -> dict[str, Any]:
        request = body.get("request") or {}
        models = [{"run_id": row["run_id"], "model": row["model"], "mean_ic": row.get("mean_oos_rank_ic"),
                   "ic_ir": row.get("ic_ir"), "ic_tstat": row.get("ic_tstat_nw"), "observations": row.get("observations"),
                   "weight": row.get("adaptive_weight")} for row in body.get("diagnostics") or [] if "run_id" in row]
        return {"signal_id": body["signal_id"], "dataset_id": body["dataset_id"], "source": body["source"],
                "as_of": body["as_of"], "kind": "factor" if body.get("schema_version") == "cs-factor-rank-v1" else "ensemble",
                "mode": request.get("mode"), "scoring_state": body["scoring_state"],
                "usable_for_portfolio": body["usable_for_portfolio"], "metrics": body["metrics"],
                "scores": [{"instrument": row["instrument_id"], "score": row["prediction"]} for row in body["rows"]],
                "models": models}

    def _factor(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "dataset_id", "mode", *FACTOR}, {"operation", "dataset_id", "mode"})
        if fields["mode"] not in MODES:
            return {"score": None, "refused": "Choose momentum, mean reversion, a blend, or market-neutral momentum."}
        try:
            dataset = PersistedDatasetWorkspace(self.directory).load(fields["dataset_id"])
        except FileNotFoundError:
            return {"score": None, "refused": "That dataset is no longer saved."}
        request = {"dataset_id": fields["dataset_id"], "now": dataset["as_of"], "mode": fields["mode"]}
        for key in FACTOR:
            if key in fields:
                request[key] = fields[key]
        try:
            found = self.signals.run_from_dataset(request).to_dict()
        except ValueError as problem:
            return {"score": None, "refused": str(problem)}
        if found["state"] != "AVAILABLE" or not found["data"]:
            return {"score": None, "refused": "This dataset cannot make factor scores for that mode and window."}
        return {**self._shown(found["data"]), "refused": None}

    def _ensemble(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "run_ids", *ENSEMBLE}, {"operation", "run_ids"})
        ids = fields["run_ids"]
        if not isinstance(ids, list) or not 1 <= len(ids) <= 8 or any(not isinstance(item, str) for item in ids):
            return {"score": None, "refused": "Choose one to eight saved model runs."}
        runs = []
        for identity in ids:
            try:
                runs.append(PersistedResearchWorkspace(self.directory).load(identity))
            except FileNotFoundError:
                return {"score": None, "refused": "One of those model runs is no longer saved."}
        if len({row["dataset_id"] for row in runs}) != 1:
            return {"score": None, "refused": "Those model runs do not share one saved dataset."}
        now = max((row["as_of"] for row in runs), key=aware_timestamp)
        request = {"run_ids": ids, "now": now}
        for key in ENSEMBLE:
            if key in fields:
                request[key] = fields[key]
        try:
            found = self.signals.run(request).to_dict()
        except ValueError as problem:
            return {"score": None, "refused": str(problem)}
        if found["state"] != "AVAILABLE" or not found["data"]:
            return {"score": None, "refused": "Those model runs cannot be scored at this time."}
        return {**self._shown(found["data"]), "refused": None}

    def _show(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "signal_id"}, {"operation", "signal_id"})
        return self._shown(self.signals.load(fields["signal_id"]))

    def _replay(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "signal_id"}, {"operation", "signal_id"})
        saved = self.signals.load(fields["signal_id"])
        again = self.signals.replay({"signal_id": fields["signal_id"]}).to_dict()
        if again["state"] != "AVAILABLE" or not again["data"] or again["data"]["signal_id"] != saved["signal_id"]:
            raise ValueError("research score replay changed")
        return {**self._shown(saved), "replay_state": "REPRODUCED_FROM_SAVED_SCORE"}
