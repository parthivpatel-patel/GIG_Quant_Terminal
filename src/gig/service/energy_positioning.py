"""Read-only historical WTI positioning from disaggregated futures-only reports."""
from __future__ import annotations

from gig.data.cftc_positions import WTI, WTI_CATEGORIES, analyze, canonical_date
from gig.data.energy_positioning import load_energy_positions
from gig.service.contracts import Contract, State
from gig.timestamps import aware_timestamp


def energy_positioning_contract(report_through: str | None = None, as_of: str | None = None) -> Contract:
    if report_through is not None:
        canonical_date(report_through)
    cutoff = aware_timestamp(as_of) if as_of is not None else None
    attribution = {"scope": "market-flow-energy-positioning", "source": "CFTC disaggregated futures only",
                   "readiness": "RESEARCH_ONLY"}
    try:
        source, observations = load_energy_positions()
    except (OSError, ValueError, KeyError, TypeError):
        return Contract.admit(State.UNAVAILABLE, None, classification="UNAVAILABLE",
                              evidence_state="SOURCE_EVIDENCE_UNAVAILABLE", **attribution)
    if cutoff is not None and cutoff < aware_timestamp(source["acquired_at"]):
        return Contract.admit(State.UNAVAILABLE, None, classification="UNAVAILABLE",
                              evidence_state="SOURCE_NOT_KNOWN_AT_CUTOFF", **attribution)
    rows = analyze(observations, report_through, identity=WTI)
    if not rows:
        return Contract.admit(State.UNAVAILABLE, None, classification="UNAVAILABLE",
                              evidence_state="NO_REPORTS_IN_SELECTED_WINDOW", **attribution)
    data = {"title": "Weekly WTI futures positioning", "classification": "HISTORICAL", "rows": rows,
            "source": source, "instrument": {"contract_market_code": WTI.code, "market_name": WTI.market,
                                             "contract_units": WTI.units, "asset_class": "ENERGY_FUTURES"},
            "categories": [c[0] for c in WTI_CATEGORIES],
            "freshness": {"state": "STALE", "latest_report_date": rows[-1]["report_date"], "observation_precision": "DATE_ONLY"},
            "report_through": report_through, "historical_knowledge_eligible": False, "execution_enabled": False,
            "notes": ["Positions count futures contracts. Physical inventories, cash flows and trades are unavailable.",
                      "Percentiles compare net contracts with earlier reports in this sample. Original release and revision times are unknown."]}
    return Contract.admit(State.AVAILABLE, data, classification="HISTORICAL", as_of=source["acquired_at"],
                          source_identity=source["raw_sha256"], instrument_identity="CFTC:067651:DISAGG:FUTURES_ONLY",
                          evidence_state="OFFICIAL_HISTORICAL_AGGREGATE_POSITIONS", **attribution)
