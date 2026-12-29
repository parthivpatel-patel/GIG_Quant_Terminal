"""A desk for the Command Center: what each research desk has already saved.

Counts come from the existing desk lists. Nothing here starts a study or sends an order.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from gig.service.alpha_team_workspace import AlphaTeamWorkspace
from gig.service.book_risk_workspace import BookRiskWorkspace
from gig.service.contracts import Contract, State
from gig.service.execution_desk_workspace import ExecutionDeskWorkspace
from gig.service.fund_workspace import FundWorkspace
from gig.service.markets_desk_workspace import MarketsDeskWorkspace
from gig.service.models_desk_workspace import ModelsDeskWorkspace
from gig.service.news_desk_workspace import NewsDeskWorkspace
from gig.service.operations_desk_workspace import OperationsDeskWorkspace
from gig.service.options_desk_workspace import OptionsDeskWorkspace
from gig.service.pairs_desk_workspace import PairsDeskWorkspace
from gig.service.research_desk_workspace import ResearchDeskWorkspace
from gig.service.scores_desk_workspace import ScoresDeskWorkspace
from gig.service.serialization import public_error
from gig.service.workspace import _fields

LIMITS = ("SAVED_COUNTS_ONLY. A_COUNT_IS_NOT_A_TRADING_APPROVAL. BROKER_CONNECTIVITY_STAYS_DISABLED")


class CommandDeskWorkspace:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def run(self, payload: dict[str, Any]) -> Contract:
        if not isinstance(payload, dict) or payload.get("operation") != "list":
            raise ValueError("command desk operation must be list")
        _fields(payload, {"operation"}, {"operation"})
        try:
            data = self._list()
        except FileNotFoundError:
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({"assumption_limits": LIMITS, **data, "operation": "command-desk-list", "trading_approved": False,
                               "classification": "SNAPSHOT"}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="local-saved-research", classification="SNAPSHOT" if data else "UNAVAILABLE",
                              scope="workspace.command-desk", readiness="RESEARCH_ONLY", evidence_state="OBSERVED_LOCAL_STATE",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _data(self, workspace: Any) -> dict[str, Any]:
        found = workspace.run({"operation": "list"}).to_dict()
        if found["state"] != "AVAILABLE" or not found["data"]:
            raise FileNotFoundError("saved research is unavailable")
        return found["data"]

    def _list(self) -> dict[str, Any]:
        markets = self._data(MarketsDeskWorkspace(self.directory))
        pairs = self._data(PairsDeskWorkspace(self.directory))
        models = self._data(ModelsDeskWorkspace(self.directory))
        scores = self._data(ScoresDeskWorkspace(self.directory))
        research = self._data(ResearchDeskWorkspace(self.directory))
        news = self._data(NewsDeskWorkspace(self.directory))
        alpha = self._data(AlphaTeamWorkspace(self.directory))
        books = self._data(BookRiskWorkspace(self.directory))
        options = self._data(OptionsDeskWorkspace(self.directory))
        funds = self._data(FundWorkspace(self.directory))
        programs = self._data(ExecutionDeskWorkspace(self.directory))
        operations = self._data(OperationsDeskWorkspace(self.directory))
        rows = [
            self._row("Markets", "markets", len(markets["bars"]), markets["bars"][0]["source"] if markets["bars"] else None),
            self._row("Statistical arbitrage", "stat-arb", len(pairs["runs"]), pairs["runs"][0]["source"] if pairs["runs"] else None),
            self._row("Models", "models", len(models["runs"]), models["runs"][0]["model"] if models["runs"] else None),
            self._row("Scores", "signals", len(scores["scores"]), scores["scores"][0]["source"] if scores["scores"] else None),
            self._row("Research", "research", len(research["screens"]), research["screens"][0]["source"] if research["screens"] else None),
            self._row("News", "news", len(news["documents"]), news["documents"][0]["title"] if news["documents"] else None),
            self._row("Alpha team", "signals", len(alpha["studies"]), alpha["studies"][0]["study_id"] if alpha["studies"] else None),
            self._row("Book risk", "risk", len(books["books"]), books["books"][0]["name"] if books["books"] else None),
            self._row("Options", "options", len(options["structures"]), options["structures"][0]["name"] if options["structures"] else None),
            self._row("Fund", "portfolio", len(funds["funds"]), funds["funds"][0]["name"] if funds["funds"] else None),
            self._row("Execution", "execution", len(programs["programs"]), programs["programs"][0]["name"] if programs["programs"] else None),
        ]
        return {
            "desks": rows,
            "saved": sum(row["saved"] for row in rows),
            "sources": len(markets["bars"]),
            "screens": len(research["screens"]),
            "models": len(models["runs"]),
            "broker_connectivity_disabled": operations["broker_connectivity_disabled"],
            "report_state": operations["report_state"],
        }

    @staticmethod
    def _row(desk: str, section: str, saved: int, latest: str | None) -> dict[str, Any]:
        return {"desk": desk, "section": section, "saved": saved, "latest": latest or "None saved"}
