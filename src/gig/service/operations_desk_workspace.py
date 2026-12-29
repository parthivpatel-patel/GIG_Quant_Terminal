"""A desk for local operating status: dependencies, broker gate, archive counts and alerts.

The report is the existing startup check plus the stored archive. Nothing here enables a broker or sends an order.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from gig.ops.maintenance import startup_report
from gig.ops.status import ops_snapshot
from gig.research.persisted_data import stored_catalog
from gig.service.contracts import Contract, State
from gig.service.serialization import public_error
from gig.service.workspace import _fields

LIMITS = ("LOCAL_DIAGNOSTICS_ONLY. REPORT_AVAILABILITY_IS_NOT_SERVICE_READINESS. BROKER_CONNECTIVITY_STAYS_DISABLED")


class OperationsDeskWorkspace:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def run(self, payload: dict[str, Any]) -> Contract:
        if not isinstance(payload, dict) or payload.get("operation") != "list":
            raise ValueError("operations desk operation must be list")
        _fields(payload, {"operation"}, {"operation"})
        try:
            data = self._list()
        except FileNotFoundError:
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({"assumption_limits": LIMITS, **data, "operation": "operations-desk-list", "trading_approved": False,
                               "classification": "SNAPSHOT"}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="local-process-diagnostics", classification="SNAPSHOT" if data else "UNAVAILABLE",
                              scope="workspace.operations-desk", readiness="RESEARCH_ONLY", evidence_state="OBSERVED_LOCAL_STATE",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _list(self) -> dict[str, Any]:
        report = startup_report()
        catalog = stored_catalog(self.directory)
        snapshot = ops_snapshot()
        kill = snapshot.get("kill_switch") or {}
        alerts = [{"level": row.get("level"), "code": row.get("code"), "detail": row.get("detail")}
                  for row in snapshot.get("alerts") or [] if isinstance(row, dict)]
        freshness = snapshot.get("freshness") or {}
        heartbeat = snapshot.get("heartbeat") or {}
        return {
            "report_state": report["state"],
            "python": report["python"],
            "architecture": report["architecture"],
            "broker_connectivity_disabled": report["broker_connectivity_disabled"],
            "trading_authorized": False,
            "data_readiness": report["data_readiness"],
            "dependencies": [{"name": name, "available": bool(available)} for name, available in report["dependencies"].items()],
            "sources": len(catalog["bars"]),
            "universes": len(catalog["universes"]),
            "kill_switch_engaged": bool(kill.get("engaged")),
            "kill_switch_reason": kill.get("reason") or "",
            "freshness": freshness.get("label") or "unknown",
            "heartbeat": heartbeat.get("detail") or "paper loop not started in this process",
            "alerts": alerts,
            "level": snapshot.get("level") or "unknown",
        }
