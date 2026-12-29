"""A desk for research screens: a saved dataset becomes ranked buy, hold and sell labels.

The screen itself is the existing research-screen action. Nothing here approves a trade.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from gig.research.persisted_data import fixed_path
from gig.service.contracts import Contract, State
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.pairs_desk_workspace import PairsDeskWorkspace
from gig.service.research_screen import ResearchScreenWorkspace
from gig.service.serialization import public_error
from gig.service.workspace import _fields

LIMITS = ("RESEARCH_LABELS_ONLY. A_SCREEN_DOES_NOT_APPROVE_A_TRADE. RANKS_USE_THE_SAVED_DATASET")
MODES = ("momentum", "mean_reversion", "blend", "market_neutral_momentum")
SETTINGS = ("momentum_lookback", "reversion_lookback", "buy_threshold", "sell_threshold")


class ResearchDeskWorkspace:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.screens = ResearchScreenWorkspace(self.directory)

    def run(self, payload: dict[str, Any]) -> Contract:
        operations = {"list": self._list, "prepare": self._prepare, "screen": self._screen, "show": self._show, "replay": self._replay}
        operation = payload.get("operation") if isinstance(payload, dict) else None
        if not isinstance(operation, str) or operation not in operations:
            raise ValueError(f"research desk operation must be one of {', '.join(operations)}")
        try:
            data = operations[operation](payload)
        except FileNotFoundError:
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({"assumption_limits": LIMITS, **data, "operation": "research-desk-"+operation, "trading_approved": False,
                               "classification": "MODEL_ESTIMATE"}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="persisted-research-screen", classification="MODEL_ESTIMATE" if data else "UNAVAILABLE",
                              scope="workspace.research-desk", readiness="RESEARCH_ONLY", evidence_state="RESEARCH_OUTPUT",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _screens(self) -> list[dict[str, Any]]:
        path = fixed_path(self.directory, "research-screens/screens.sqlite")
        if not path.is_file():
            return []
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as connection:
            entries = connection.execute("SELECT identity,as_of FROM screens ORDER BY as_of DESC LIMIT 200").fetchall()
        rows = []
        for identity, as_of in entries:
            body = self.screens.load(identity)
            rows.append({"screen_id": identity, "as_of": as_of, "source": body["source"], "dataset_id": body["dataset_id"],
                         "buys": body["metrics"]["research_buys"], "sells": body["metrics"]["research_sells"],
                         "holds": body["metrics"]["research_holds"], "ranked": body["metrics"]["ranked_opportunities"]})
        return rows

    def _list(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        catalog = PairsDeskWorkspace(self.directory)._list({"operation": "list"})
        return {"datasets": PairsDeskWorkspace(self.directory)._datasets(), "screens": self._screens(), "bars": catalog["bars"],
                "modes": list(MODES)}

    def _prepare(self, payload: dict[str, Any]) -> dict[str, Any]:
        return PairsDeskWorkspace(self.directory)._prepare({**payload, "operation": "prepare"})

    def _shown(self, body: dict[str, Any]) -> dict[str, Any]:
        ranking = [{"instrument": row["instrument_id"], "rank": row["opportunity_rank"], "stance": row["stance"],
                    "weight": row["research_weight"], "confidence": row["confidence"]} for row in body["opportunity_ranking"]]
        labels = [{"instrument": row["instrument_id"], "stance": row["stance"], "weight": row["research_weight"],
                   "rank": row.get("opportunity_rank")} for row in body["rows"]]
        return {"screen_id": body["screen_id"], "dataset_id": body["dataset_id"], "source": body["source"], "as_of": body["as_of"],
                "metrics": body["metrics"], "ranking": ranking, "labels": labels,
                "mode": (body.get("discovery") or {}).get("mode")}

    def _screen(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "dataset_id", "mode", *SETTINGS}, {"operation", "dataset_id", "mode"})
        if fields["mode"] not in MODES:
            return {"screen": None, "refused": "Choose momentum, mean reversion, a blend, or market-neutral momentum."}
        try:
            dataset = PersistedDatasetWorkspace(self.directory).load(fields["dataset_id"])
        except FileNotFoundError:
            return {"screen": None, "refused": "That dataset is no longer saved."}
        request = {"dataset_id": fields["dataset_id"], "now": dataset["as_of"], "mode": fields["mode"]}
        for key in SETTINGS:
            if key in fields:
                request[key] = fields[key]
        try:
            found = self.screens.discover(request).to_dict()
        except ValueError as problem:
            return {"screen": None, "refused": str(problem)}
        if found["state"] != "AVAILABLE" or not found["data"]:
            return {"screen": None, "refused": "This dataset cannot make a screen for that mode and window."}
        return {**self._shown(found["data"]), "refused": None}

    def _show(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "screen_id"}, {"operation", "screen_id"})
        return self._shown(self.screens.load(fields["screen_id"]))

    def _replay(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "screen_id"}, {"operation", "screen_id"})
        saved = self.screens.load(fields["screen_id"])
        again = self.screens.replay({"screen_id": fields["screen_id"]}).to_dict()
        if again["state"] != "AVAILABLE" or not again["data"] or again["data"]["screen_id"] != saved["screen_id"]:
            raise ValueError("research screen replay changed")
        return {**self._shown(saved), "replay_state": "REPRODUCED_FROM_SAVED_SCREEN"}
