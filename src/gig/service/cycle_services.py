"""Lazy local integrations; HTTP input cannot choose files, accounts, or URLs."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from gig.service.contracts import Contract, State
from gig.service.serialization import public_error
from gig.service.workspace import TerminalWorkspace, _fields


class CycleServices:
    def __init__(self, workspace: TerminalWorkspace, *, finbert_dir: Path | None = None) -> None:
        self.workspace = workspace
        self.finbert_dir = finbert_dir

    def _provider(self):
        from gig.data.ingestion import ProviderWorkspace

        return ProviderWorkspace(self.workspace.base_dir)

    def _sequence(self):
        from gig.service.sequence_workspace import SequenceWorkspace

        return SequenceWorkspace(self.workspace._path("sequence"))

    def _sentiment(self):
        from gig.service.sentiment_workspace import SentimentWorkspace

        return SentimentWorkspace(self.workspace.base_dir, self.finbert_dir)

    def _execution(self):
        from gig.service.execution_workspace import ExecutionWorkspace

        return ExecutionWorkspace(self.workspace._path("execution-engine"))

    def ingest(self, payload: dict[str, Any]) -> Contract:
        return self._provider().ingest(payload)

    def universe(self, payload: dict[str, Any]) -> Contract:
        return self._provider().universe(payload)

    def train_sequence(self, payload: dict[str, Any]) -> Contract:
        return self._sequence().train(payload)

    def predict_sequence(self, payload: dict[str, Any]) -> Contract:
        return self._sequence().predict(payload)

    def analyze_finbert(self, payload: dict[str, Any]) -> Contract:
        if self.finbert_dir is None:
            raise ImportError("A verified local sentiment checkpoint has not been configured")
        return self._sentiment().analyze(payload)

    def execution(self, payload: dict[str, Any]) -> Contract:
        return self._execution().run(payload)

    def _datasets(self):
        from gig.service.dataset_workspace import PersistedDatasetWorkspace
        return PersistedDatasetWorkspace(self.workspace.base_dir)

    def _research(self):
        from gig.service.persisted_research import PersistedResearchWorkspace
        return PersistedResearchWorkspace(self.workspace.base_dir)

    def _allocation(self):
        from gig.service.allocation_workspace import ResearchAllocationWorkspace
        return ResearchAllocationWorkspace(self.workspace.base_dir)

    def _accounting(self):
        from gig.service.portfolio_workspace import PortfolioWorkspace
        return PortfolioWorkspace(self.workspace.base_dir)

    def financial_intelligence(self, payload: dict[str, Any]) -> Contract:
        from gig.service.financial_workspace import FinancialIntelligenceWorkspace
        return FinancialIntelligenceWorkspace(self.workspace.base_dir).run(payload)

    def calculator_journal(self, payload: dict[str, Any]) -> Contract:
        from gig.service.calculator_journal import CalculatorJournalWorkspace
        return CalculatorJournalWorkspace(self.workspace.base_dir).run(payload)

    def alpha_team(self, payload: dict[str, Any]) -> Contract:
        from gig.service.alpha_team_workspace import AlphaTeamWorkspace
        return AlphaTeamWorkspace(self.workspace.base_dir).run(payload)

    def execution_desk(self, payload: dict[str, Any]) -> Contract:
        from gig.service.execution_desk_workspace import ExecutionDeskWorkspace
        return ExecutionDeskWorkspace(self.workspace.base_dir).run(payload)

    def pairs_desk(self, payload: dict[str, Any]) -> Contract:
        from gig.service.pairs_desk_workspace import PairsDeskWorkspace
        return PairsDeskWorkspace(self.workspace.base_dir).run(payload)

    def models_desk(self, payload: dict[str, Any]) -> Contract:
        from gig.service.models_desk_workspace import ModelsDeskWorkspace
        return ModelsDeskWorkspace(self.workspace.base_dir).run(payload)

    def news_desk(self, payload: dict[str, Any]) -> Contract:
        from gig.service.news_desk_workspace import NewsDeskWorkspace
        return NewsDeskWorkspace(self.workspace.base_dir).run(payload)

    def markets_desk(self, payload: dict[str, Any]) -> Contract:
        from gig.service.markets_desk_workspace import MarketsDeskWorkspace
        return MarketsDeskWorkspace(self.workspace.base_dir).run(payload)

    def research_desk(self, payload: dict[str, Any]) -> Contract:
        from gig.service.research_desk_workspace import ResearchDeskWorkspace
        return ResearchDeskWorkspace(self.workspace.base_dir).run(payload)

    def operations_desk(self, payload: dict[str, Any]) -> Contract:
        from gig.service.operations_desk_workspace import OperationsDeskWorkspace
        return OperationsDeskWorkspace(self.workspace.base_dir).run(payload)

    def command_desk(self, payload: dict[str, Any]) -> Contract:
        from gig.service.command_desk_workspace import CommandDeskWorkspace
        return CommandDeskWorkspace(self.workspace.base_dir).run(payload)

    def scores_desk(self, payload: dict[str, Any]) -> Contract:
        from gig.service.scores_desk_workspace import ScoresDeskWorkspace
        return ScoresDeskWorkspace(self.workspace.base_dir).run(payload)

    def fund(self, payload: dict[str, Any]) -> Contract:
        from gig.service.fund_workspace import FundWorkspace
        return FundWorkspace(self.workspace.base_dir).run(payload)

    def options_desk(self, payload: dict[str, Any]) -> Contract:
        from gig.service.options_desk_workspace import OptionsDeskWorkspace
        return OptionsDeskWorkspace(self.workspace.base_dir).run(payload)

    def book_risk(self, payload: dict[str, Any]) -> Contract:
        from gig.service.book_risk_workspace import BookRiskWorkspace
        return BookRiskWorkspace(self.workspace.base_dir).run(payload)

    def stored_data(self, payload: dict[str, Any]) -> Contract:
        """List what the local archive holds, so that a form can offer it instead of asking for names."""
        from gig.research.persisted_data import stored_catalog
        _fields(payload, {"operation"}, {"operation"})
        if payload["operation"] != "list":
            raise ValueError("stored data operation must be list")
        return Contract.admit(State.AVAILABLE, stored_catalog(self.workspace.base_dir), source="local-archive", classification="SNAPSHOT",
                              scope="workspace.stored-data", readiness="RESEARCH_ONLY", evidence_state="OBSERVED_LOCAL_STATE")

    def research_dataset(self, payload: dict[str, Any]) -> Contract:
        return self._datasets().build(payload)

    def research_model(self, payload: dict[str, Any]) -> Contract:
        return self._research().run(payload)

    def research_predict(self, payload: dict[str, Any]) -> Contract:
        return self._research().predict(payload)

    def research_allocate(self, payload: dict[str, Any]) -> Contract:
        return self._allocation().build(payload)

    def research_prepare(self, payload: dict[str, Any]) -> Contract:
        return self._allocation().prepare(payload)

    def portfolio_accounting(self, payload: dict[str, Any]) -> Contract:
        from gig.service.risk_coordination import reconcile_with_risk_controls
        return reconcile_with_risk_controls(self.workspace.base_dir, payload)

    def _depth(self):
        from gig.service.depth_workspace import DepthWorkspace
        return DepthWorkspace(self.workspace.base_dir)

    def admit_depth(self, payload: dict[str, Any]) -> Contract:
        return self._depth().ingest(payload)

    def _pairs(self):
        from gig.service.pairs_workspace import PairsResearchWorkspace
        return PairsResearchWorkspace(self.workspace.base_dir)

    def pairs_research(self, payload: dict[str, Any]) -> Contract:
        return self._pairs().run(payload)

    def pairs_replay(self, payload: dict[str, Any]) -> Contract:
        return self._pairs().replay(payload)

    def _options(self):
        from gig.service.options_workspace import OptionsWorkspace
        return OptionsWorkspace(self.workspace.base_dir)

    def options_admit(self, payload: dict[str, Any]) -> Contract:
        return self._options().ingest(payload)

    def options_research(self, payload: dict[str, Any]) -> Contract:
        return self._options().run(payload)

    def options_replay(self, payload: dict[str, Any]) -> Contract:
        return self._options().replay(payload)

    def _signals(self):
        from gig.service.signal_workspace import SignalWorkspace
        return SignalWorkspace(self.workspace.base_dir)

    def research_signals(self, payload: dict[str, Any]) -> Contract:
        if isinstance(payload, dict) and payload.get("operation") == "from-dataset":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._signals().run_from_dataset(body)
        if isinstance(payload, dict) and payload.get("operation") == "from-pairs":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._signals().run_from_pairs(body)
        return self._signals().run(payload)

    def signals_replay(self, payload: dict[str, Any]) -> Contract:
        return self._signals().replay(payload)

    def _screens(self):
        from gig.service.research_screen import ResearchScreenWorkspace
        return ResearchScreenWorkspace(self.workspace.base_dir)

    def research_screen(self, payload: dict[str, Any]) -> Contract:
        if isinstance(payload, dict) and payload.get("operation") in {"from-runs", "from-dataset", "from-pairs"}:
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().discover(body)
        if isinstance(payload, dict) and payload.get("operation") == "link-options":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().link_options(body)
        if isinstance(payload, dict) and payload.get("operation") == "scan-options":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().scan_options(body)
        if isinstance(payload, dict) and payload.get("operation") == "options-basket":
            return self._screens().allocate_option_structures({k: v for k, v in payload.items() if k != "operation"})
        if isinstance(payload, dict) and payload.get("operation") == "options-structures":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().discover_option_structures(body)
        if isinstance(payload, dict) and payload.get("operation") == "monitor":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().monitor(body)
        if isinstance(payload, dict) and payload.get("operation") == "enrich-mentions":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().enrich_mentions(body)
        if isinstance(payload, dict) and payload.get("operation") == "monitor-replay":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().replay_monitor(body)
        if isinstance(payload, dict) and payload.get("operation") == "link-options-replay":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().replay_options_link(body)
        if isinstance(payload, dict) and payload.get("operation") == "scan-options-replay":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().replay_options_scan(body)
        if isinstance(payload, dict) and payload.get("operation") == "options-structures-replay":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().replay_option_structures(body)
        if isinstance(payload, dict) and payload.get("operation") == "enrich-mentions-replay":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().replay_enrichment(body)
        if isinstance(payload, dict) and payload.get("operation") == "annotate-fi-findings":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().annotate_fi_findings(body)
        if isinstance(payload, dict) and payload.get("operation") == "annotate-fi-findings-replay":
            body = {key: value for key, value in payload.items() if key != "operation"}
            return self._screens().replay_fi_findings(body)
        return self._screens().run(payload)

    def screen_replay(self, payload: dict[str, Any]) -> Contract:
        return self._screens().replay(payload)

    def _strategies(self):
        from gig.service.research_strategy import ResearchStrategyWorkspace
        return ResearchStrategyWorkspace(self.workspace.base_dir)

    def research_strategy(self, payload: dict[str, Any]) -> Contract:
        if not isinstance(payload, dict):
            raise ValueError("research strategy request must be an object")
        operation = payload.get("operation", "simulate")
        body = {key: value for key, value in payload.items() if key != "operation"}
        if operation == "replay":
            return self._strategies().replay(body)
        if operation == "size":
            return self._strategies().size(body)
        if operation == "size-from-rebalance":
            return self._strategies().size_from_rebalance(body)
        if operation == "size-replay":
            return self._strategies().replay_size(body)
        if operation == "cycle":
            return self._strategies().cycle(body)
        if operation == "cycle-replay":
            return self._strategies().replay_cycle(body)
        if operation == "watch":
            return self._strategies().watch(body)
        if operation == "watch-replay":
            return self._strategies().replay_watch(body)
        if operation == "exit-eval":
            return self._strategies().exit_eval(body)
        if operation == "exit-eval-replay":
            return self._strategies().replay_exit_eval(body)
        if operation == "feedback":
            return self._strategies().feedback(body)
        if operation == "feedback-replay":
            return self._strategies().replay_feedback(body)
        if operation == "invalidate":
            return self._strategies().invalidate(body)
        if operation == "invalidate-replay":
            return self._strategies().replay_invalidation(body)
        if operation == "schedule":
            return self._strategies().schedule(body)
        if operation == "schedule-recovery":
            return self._strategies().schedule_recovery(body)
        if operation == "compare-outcomes":
            return self._strategies().compare_outcomes(body)
        if operation == "compare-outcomes-replay":
            return self._strategies().replay_comparison(body)
        if operation == "schedule-outcome-replay":
            return self._strategies().replay_schedule_outcome(body)
        if operation == "schedule-outcome":
            return self._strategies().schedule_outcome(body)
        if operation == "schedule-tick":
            return self._strategies().tick_schedule(body)
        if operation == "due-schedules":
            return self._strategies().due_schedules(body)
        if operation == "tick-due":
            return self._strategies().tick_due_schedules(body)
        if operation == "estimate-cost":
            return self._strategies().estimate_cost(body)
        if operation == "estimate-cost-replay":
            return self._strategies().replay_cost(body)
        if operation == "cost-rebalance":
            return self._strategies().cost_rebalance(body)
        if operation == "cost-rebalance-replay":
            return self._strategies().replay_rebalance(body)
        if operation == "factor-exposure":
            return self._strategies().factor_exposure(body)
        if operation == "factor-exposure-replay":
            return self._strategies().replay_factor_exposure(body)
        if operation == "factor-rebalance":
            return self._strategies().factor_rebalance(body)
        if operation == "factor-rebalance-replay":
            return self._strategies().replay_factor_rebalance(body)
        if operation == "factor-attribution":
            return self._strategies().factor_attribution(body)
        if operation == "factor-attribution-replay":
            return self._strategies().replay_factor_attribution(body)
        if operation != "simulate":
            raise ValueError(
                "research strategy operation must be simulate, size, size-from-rebalance, "
                "size-replay, cycle, cycle-replay, watch, watch-replay, exit-eval, "
                "exit-eval-replay, feedback, feedback-replay, invalidate, invalidate-replay, "
                "schedule, schedule-tick, schedule-outcome, due-schedules, tick-due, estimate-cost, "
                "estimate-cost-replay, cost-rebalance, cost-rebalance-replay, factor-exposure, "
                "factor-exposure-replay, factor-rebalance, factor-rebalance-replay, "
                "factor-attribution, factor-attribution-replay, or replay")
        return self._strategies().run(body)

    def _overlay(self):
        from gig.service.overlay_workspace import OptionsOverlayWorkspace
        return OptionsOverlayWorkspace(self.workspace.base_dir)

    def options_overlay(self, payload: dict[str, Any]) -> Contract:
        return self._overlay().run(payload)

    def overlay_replay(self, payload: dict[str, Any]) -> Contract:
        return self._overlay().replay(payload)

    def _funded(self):
        from gig.service.funded_workspace import FundedWorkspace
        return FundedWorkspace(self.workspace.base_dir)

    def funded_account(self, payload: dict[str, Any]) -> Contract:
        return self._funded().run(payload)

    def _economics(self):
        from gig.service.economic_workspace import EconomicResearchWorkspace
        return EconomicResearchWorkspace(self.workspace.base_dir)

    def economic_research(self, payload: dict[str, Any]) -> Contract:
        return self._economics().run(payload)

    def economic_replay(self, payload: dict[str, Any]) -> Contract:
        return self._economics().replay(payload)

    def _microstructure(self):
        from gig.service.microstructure_workspace import MicrostructureWorkspace
        return MicrostructureWorkspace(self.workspace.base_dir)

    def microstructure_admit(self, payload: dict[str, Any]) -> Contract:
        return self._microstructure().ingest(payload)

    def microstructure_research(self, payload: dict[str, Any]) -> Contract:
        return self._microstructure().run(payload)

    def microstructure_replay(self, payload: dict[str, Any]) -> Contract:
        return self._microstructure().replay(payload)

    def _funded_risk(self):
        from gig.service.funded_risk_workspace import FundedRiskWorkspace
        return FundedRiskWorkspace(self.workspace.base_dir)

    def funded_risk(self, payload: dict[str, Any]) -> Contract:
        return self._funded_risk().run(payload)

    def funded_delta_bands(self, payload: dict[str, Any]) -> Contract:
        return self._funded_risk().delta_bands(payload)

    def funded_loss_screen(self, payload: dict[str, Any]) -> Contract:
        return self._funded_risk().screen_losses(payload)

    def funded_risk_replay(self, payload: dict[str, Any]) -> Contract:
        return self._funded_risk().replay(payload)

    def _lifecycle(self):
        from gig.service.lifecycle_workspace import FundedLifecycleWorkspace
        return FundedLifecycleWorkspace(self.workspace.base_dir)

    def funded_lifecycle(self, payload: dict[str, Any]) -> Contract:
        return self._lifecycle().run(payload)

    def _statements(self):
        from gig.service.statement_workspace import StatementWorkspace
        return StatementWorkspace(self.workspace.base_dir)

    def statement_admit(self, payload: dict[str, Any]) -> Contract:
        return self._statements().ingest(payload)

    def statement_reconcile(self, payload: dict[str, Any]) -> Contract:
        return self._statements().run(payload)

    def statement_replay(self, payload: dict[str, Any]) -> Contract:
        return self._statements().replay(payload)

    def _observed(self):
        from gig.service.observed_workspace import ObservedWorkspace
        return ObservedWorkspace(self.workspace.base_dir)

    def observed_reference(self, payload: dict[str, Any]) -> Contract:
        return self._observed().run(payload)

    def _equity(self):
        from gig.service.equity_workspace import ObservedEquityWorkspace
        return ObservedEquityWorkspace(self.workspace.base_dir)

    def equity_reference(self, payload: dict[str, Any]) -> Contract:
        return self._equity().run(payload)

    def section(self, engine: str, section: str, as_of: Any, maximum: float | None,
                *, universe_id: str | None = None, instrument_id: str | None = None) -> Contract:
        result = None
        if engine == "sequence":
            result = self._sequence().section(section, as_of, maximum)
        elif engine == "finbert":
            if self.finbert_dir is not None:
                result = self._sentiment().section(section, as_of, maximum)
        elif engine == "provider":
            if section == "operations":
                result = self._provider().status()
            elif section == "markets":
                result = self._provider().rates(as_of, max_age_seconds=maximum)
            elif section == "research" and universe_id is not None:
                result = self._provider().universe_snapshot(universe_id, as_of)
        elif engine == "execution-engine":
            result = self._execution().section(section, as_of, maximum)
        elif engine == "persisted":
            if section in {"markets", "operations"}:
                result = self._datasets().section(section, as_of, maximum)
            else:
                result = self._research().section(section, as_of, maximum)
                if result is None and section == "research":
                    result = self._datasets().section(section, as_of, maximum)
        elif engine == "allocation":
            result = self._allocation().section(section, as_of, maximum)
        elif engine == "accounting":
            result = self._accounting().section(section, as_of, maximum)
        elif engine == "depth":
            result = self._depth().section(section, as_of, maximum, instrument_id=instrument_id)
        elif engine == "pairs":
            result = self._pairs().section(section, as_of, maximum)
        elif engine == "options-research":
            result = self._options().section(section, as_of, maximum)
        elif engine == "signals-research":
            result = self._signals().section(section, as_of, maximum)
        elif engine == "options-overlay":
            result = self._overlay().section(section, as_of, maximum)
        elif engine == "funded-account":
            result = self._funded().section(section, as_of, maximum)
        elif engine == "economic-research":
            result = self._economics().section(section, as_of, maximum)
        elif engine == "microstructure-research":
            result = self._microstructure().section(section, as_of, maximum)
        elif engine == "funded-risk":
            result = self._funded_risk().section(section, as_of, maximum)
        elif engine == "funded-lifecycle":
            result = self._lifecycle().section(section, as_of, maximum)
        elif engine == "independent-statement":
            result = self._statements().section(section, as_of, maximum)
        elif engine == "observed-reference":
            result = self._observed().section(section, as_of, maximum)
        elif engine == "observed-equity":
            result = self._equity().section(section, as_of, maximum)
        if result is not None:
            return result
        return Contract.admit(State.UNAVAILABLE, None, source=f"local-{engine}",
                              classification="UNAVAILABLE", scope=f"terminal.{section}",
                              error=public_error("DATA_UNAVAILABLE"))
