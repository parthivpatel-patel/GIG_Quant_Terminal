"""Read-only observed positioning snapshot; no order or provider connection."""
from __future__ import annotations

from collections import deque
from contextlib import suppress
from statistics import StatisticsError, correlation
from typing import Any

from gig.data.cftc_positions import (
    CATEGORIES,
    CONTRACT_CODE,
    MARKET,
    UNITS,
    analyze,
    canonical_date,
    load_positions,
)
from gig.data.equity_positioning import load_equity_positions
from gig.research.model_pipeline import identity
from gig.service.contracts import Contract, State
from gig.timestamps import aware_timestamp


def positioning_contract(report_through: str | None = None, as_of: str | None = None) -> Contract:
    if report_through is not None:
        canonical_date(report_through)
    cutoff = aware_timestamp(as_of) if as_of is not None else None
    try:
        source, observations = load_positions()
    except (OSError, ValueError, KeyError, TypeError):
        return Contract.admit(State.UNAVAILABLE, None, source="CFTC", classification="UNAVAILABLE", scope="market-flow-positioning",
                              evidence_state="DATASET_UNAVAILABLE_OR_REJECTED", readiness="RESEARCH_ONLY")
    if cutoff is not None and cutoff < aware_timestamp(source["acquired_at"]):
        return Contract.admit(State.UNAVAILABLE, None, classification="UNAVAILABLE", source="CFTC",
                              scope="market-flow-positioning", evidence_state="SOURCE_NOT_KNOWN_AT_CUTOFF", readiness="RESEARCH_ONLY")
    rows = analyze(observations, report_through)
    if not rows:
        return Contract.admit(State.UNAVAILABLE, None, source="CFTC", classification="UNAVAILABLE", scope="market-flow-positioning",
                              evidence_state="NO_REPORTS_IN_SELECTED_OBSERVATION_WINDOW", readiness="RESEARCH_ONLY")
    data: dict[str, Any] = {
        "title": "CFTC weekly Euro FX positioning", "state": "AVAILABLE", "classification": "HISTORICAL",
        "source": source, "instrument": {"contract_market_code": CONTRACT_CODE, "market_name": MARKET, "contract_units": UNITS},
        "freshness": {"state": "STALE", "latest_report_date": rows[-1]["report_date"],
                      "scope": "Fixed 2023 historical sample; not current position coverage", "observation_precision": "DATE_ONLY"},
        "rows": rows, "categories": [item[0] for item in CATEGORIES],
        "summary": {"observations": len(rows), "first_report_date": rows[0]["report_date"], "last_report_date": rows[-1]["report_date"]},
        "report_through": report_through, "historical_knowledge_eligible": False,
        "publication_time": "UNKNOWN", "revision_knowledge_time": source["acquired_at"],
        "orders_submitted": 0, "execution_enabled": False,
        "notes": ["CFTC published aggregate futures positions; not individual trades, options prints, dealer gamma or dark-pool flow.",
                  "Changes in net contracts are descriptive position changes, not inferred fund flows or buy/sell transactions.",
                  "Percentiles compare strictly earlier report observations; at least eight are required. They are not approved signals.",
                  "Report dates are date-only observation labels. Historical publication/revision vintages are unavailable; no point-in-time trading eligibility.",
                  "The envelope is an available historical research snapshot. Nested freshness is STALE for current-market use; no live feed is claimed."],
    }
    return Contract.admit(State.AVAILABLE, data, source="CFTC official TFF report", classification="HISTORICAL",
                          as_of=source["acquired_at"], scope="market-flow-positioning",
                          source_identity=source["raw_sha256"], instrument_identity="CFTC:099741:TFF:FUTURES_ONLY",
                          evidence_state="OFFICIAL_HISTORICAL_AGGREGATE_POSITIONS", readiness="RESEARCH_ONLY")


def co_positioning_rows(fx: list[dict[str, Any]], equity: list[dict[str, Any]],
                        report_through: str | None = None) -> list[dict[str, Any]]:
    """Compare net shares on identical report dates, using only completed one-week changes."""
    left, right = analyze(fx, report_through), analyze(equity, report_through)
    by_date = {row["report_date"]: row for row in right}
    windows: dict[str, deque[tuple[int, float, float]]] = {k: deque() for k, *_ in CATEGORIES}
    output = []
    previous_week = None
    previous: dict[str, tuple[float | None, float | None]] = {}
    for row in left:
        matched = by_date.get(row["report_date"])
        if matched is None:
            continue
        week = row["report_week"]
        if week != matched["report_week"]:
            raise ValueError("paired reporting weeks disagree")
        categories = []
        for a, b in zip(row["categories"], matched["categories"], strict=True):
            key = a["id"]
            if key != b["id"]:
                raise ValueError("paired trader categories disagree")
            fx_share, equity_share = a["net_share_of_open_interest"], b["net_share_of_open_interest"]
            old_fx, old_equity = previous.get(key, (None, None))
            window = windows[key]
            while window and window[0][0] <= week - 13:
                window.popleft()
            if (previous_week == week - 1 and old_fx is not None and old_equity is not None
                    and fx_share is not None and equity_share is not None):
                window.append((week, fx_share - old_fx, equity_share - old_equity))
            coefficient = None
            if len(window) >= 8:
                # Constant changes have undefined correlation.
                with suppress(StatisticsError):
                    coefficient = correlation([v[1] for v in window], [v[2] for v in window])
            categories.append({"id": key, "euro_fx_net_share": fx_share, "equity_index_net_share": equity_share,
                               "equity_minus_fx_percentage_points": 100*(equity_share - fx_share)
                               if equity_share is not None and fx_share is not None else None,
                               "paired_weekly_changes": len(window), "change_correlation": coefficient,
                               "correlation_state": "AVAILABLE" if coefficient is not None else "UNKNOWN"})
            previous[key] = fx_share, equity_share
        output.append({"report_date": row["report_date"], "report_week": week,
                       "euro_fx_report_id": row["report_id"], "equity_index_report_id": matched["report_id"],
                       "categories": categories})
        previous_week = week
    return output


def co_positioning_contract(report_through: str | None = None, as_of: str | None = None) -> Contract:
    if report_through is not None:
        canonical_date(report_through)
    cutoff = aware_timestamp(as_of) if as_of is not None else None
    scope = "market-flow-paired-positioning"
    try:
        fx, fx_rows = load_positions()
        equity, equity_rows = load_equity_positions()
        known = max(aware_timestamp(source["acquired_at"]) for source in (fx, equity))
        if cutoff is not None and cutoff < known:
            return Contract.admit(State.UNAVAILABLE, None, source="CFTC", classification="UNAVAILABLE",
                                  scope=scope, evidence_state="PAIRED_SOURCES_POSTDATE_REQUEST", readiness="RESEARCH_ONLY")
        rows = co_positioning_rows(fx_rows, equity_rows, report_through)
    except (OSError, ValueError, KeyError, TypeError):
        return Contract.admit(State.UNAVAILABLE, None, source="CFTC", classification="UNAVAILABLE", scope=scope,
                              evidence_state="PAIRED_SOURCES_UNAVAILABLE_OR_REJECTED", readiness="RESEARCH_ONLY")
    if not rows:
        return Contract.admit(State.UNAVAILABLE, None, source="CFTC", classification="UNAVAILABLE", scope=scope,
                              evidence_state="NO_COMMON_REPORT_DATES", readiness="RESEARCH_ONLY")
    sources = {"euro_fx": fx, "equity_index": equity}
    body = {"schema_version": "cftc-paired-net-shares-v1", "title": "Euro FX and E-mini S&P 500 positioning",
            "sources": sources, "rows": rows, "report_through": report_through, "classification": "HISTORICAL",
            "freshness": {"state": "STALE", "latest_report_date": rows[-1]["report_date"]},
            "revision_knowledge_time": known.isoformat(), "publication_time": "UNKNOWN",
            "historical_knowledge_eligible": False, "trading_approved": False, "orders_submitted": 0,
            "correlation_window_weeks": 13, "minimum_paired_changes": 8,
            "measure": "NET_CONTRACTS_DIVIDED_BY_EACH_MARKETS_OPEN_INTEREST"}
    return Contract.admit(State.AVAILABLE, body, source="CFTC TFF futures-only reports", classification="HISTORICAL",
                          as_of=known.isoformat(), scope=scope, source_identity=identity(body),
                          evidence_state="TWO_PINNED_AGGREGATE_REPORTS", readiness="RESEARCH_ONLY")
