"""Company briefs and peer comparisons built only from cited statement mentions.

Company names are caller labels, never resolved issuers. A value that differs
between documents is reported and kept out of every calculation.
"""
from __future__ import annotations

import re
from decimal import Decimal, localcontext
from typing import Any

from gig.financial_intelligence import documents as document_rules
from gig.financial_intelligence.guidance import _extract
from gig.financial_intelligence.relationships import supply_claims
from gig.financial_intelligence.research import IMPLEMENTATION, _text, statements
from gig.financial_intelligence.store import FinancialCorpus, digest
from gig.timestamps import aware_timestamp

MAX_COMPANIES, MAX_DOCUMENTS, MAX_EVENTS, MAX_QUESTIONS = 12, 16, 40, 8
PERIOD = re.compile(r"(?:FY|H[12]|Q[1-4])(?:19|20)[0-9]{2}")
AMOUNTS = ("revenue", "gross_profit", "operating_income", "net_income", "operating_cash_flow", "free_cash_flow", "total_assets", "cash")
# name, numerator, denominator, fiscal years only (a balance is not comparable with a part-year flow)
RATIOS = (("gross_margin", "gross_profit", "revenue", False), ("operating_margin", "operating_income", "revenue", False),
          ("net_margin", "net_income", "revenue", False), ("free_cash_flow_margin", "free_cash_flow", "revenue", False),
          ("liabilities_to_equity", "total_liabilities", "shareholders_equity", False),
          ("asset_turnover", "revenue", "total_assets", True), ("return_on_equity", "net_income", "shareholders_equity", True))
GROWTH = ("revenue", "operating_income", "net_income")
GUIDED = {"revenue growth": "revenue_growth", "sales growth": "revenue_growth", "operating margin": "operating_margin",
          "gross margin": "gross_margin"}
LIMITS = ["Company names are caller labels; no issuer is identified or verified",
          "Values are parsed text mentions with citations, not audited or verified facts",
          "Fiscal periods with the same label can end on different dates, and accounting policies can differ",
          "Balance-sheet ratios use the period-end balance, not an average",
          "Flags and questions follow fixed arithmetic rules; no language model wrote or interpreted any text"]


def _ids(corpus: FinancialCorpus, value: Any, cutoff, replay: bool) -> list[str]:
    if (not isinstance(value, list) or not 1 <= len(value) <= MAX_DOCUMENTS or any(not isinstance(i, str) for i in value)
            or len(set(value)) != len(value)):
        raise ValueError("one to sixteen distinct document IDs required")
    if not replay and not set(value) <= set(corpus._visible_ids(cutoff)):
        raise ValueError("only active document revisions at the knowledge cutoff are eligible")
    return value


def _label(value: Any) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 96 or value != value.strip():
        raise ValueError("a company label of 1 to 96 characters is required")
    return value


def _merge(corpus: FinancialCorpus, ids: list[str], cutoff) -> dict[str, Any]:
    """Collect every line-item mention and decide which values documents agree on."""
    mentions: dict[tuple[str, str], list[dict[str, Any]]] = {}
    sources, inconsistent = [], []
    for identity in ids:
        report = statements(corpus, identity)
        if aware_timestamp(report["as_of"]) > cutoff:
            raise ValueError("future financial evidence cannot enter a comparison")
        sources.append({"document_id": identity, "title": report["document_title"], "known_at": report["as_of"],
                        "statement_record_id": report["record_id"], "statement_state": report["statement_state"],
                        "classification": report["classification"]})
        inconsistent += [{**c, "document_id": identity} for c in report["consistency_checks"] if c["state"] == "INCONSISTENT"]
        for fact in report["facts"]:
            mentions.setdefault((fact["item"], fact["period"]), []).append(fact)
    values, disputed = {}, []
    for key, facts in mentions.items():
        if any("selection_state" in f for f in facts) or len({(Decimal(f["decimal_value"]), f["unit"]) for f in facts}) > 1:
            disputed.append({"item": key[0], "period": key[1], "mentions": [
                {"decimal_value": f["decimal_value"], "unit": f["unit"], "citation": f["citation"]} for f in facts]})
        else:
            values[key] = {"value": Decimal(facts[0]["decimal_value"]), "unit": facts[0]["unit"],
                           "citations": [f["citation"] for f in facts]}
    _derive(values)
    return {"values": values, "disputed": sorted(disputed, key=lambda d: (d["period"], d["item"])), "sources": sources,
            "inconsistent": inconsistent}


def _derive(values: dict[tuple[str, str], dict[str, Any]]) -> None:
    """Add ratios, free cash flow and like-for-like growth wherever both inputs are agreed and share a unit."""
    def add(name: str, period: str, value: Decimal, unit: str, *inputs: dict[str, Any]) -> None:
        values[name, period] = {"value": value, "unit": unit, "citations": [c for i in inputs for c in i["citations"]]}

    def divide(top: Decimal, bottom: Decimal) -> Decimal:
        with localcontext() as context:
            context.prec = 40
            return (top/bottom).quantize(Decimal("0.000001"))

    for period in sorted({p for _, p in values}):
        cash, spend = values.get(("operating_cash_flow", period)), values.get(("capital_expenditures", period))
        if cash and spend and cash["unit"] == spend["unit"]:
            add("free_cash_flow", period, cash["value"]-abs(spend["value"]), cash["unit"], cash, spend)
        for name, top, bottom, yearly in RATIOS:
            a, b = values.get((top, period)), values.get((bottom, period))
            if a and b and a["unit"] == b["unit"] and b["value"] > 0 and (period.startswith("FY") or not yearly):
                add(name, period, divide(a["value"], b["value"]), "RATIO", a, b)
        for item in GROWTH:
            now, before = values.get((item, period)), values.get((item, f"{period[:-4]}{int(period[-4:])-1}"))
            if now and before and now["unit"] == before["unit"] and before["value"] > 0:
                add(item+"_growth", period, divide(now["value"]-before["value"], before["value"]), "RATIO", now, before)


def _shown(entry: dict[str, Any]) -> dict[str, Any]:
    return {**entry, "value": _text(entry["value"])}


def _common(cutoff, merged: list[dict[str, Any]]) -> dict[str, Any]:
    return {"implementation": IMPLEMENTATION, "as_of": cutoff.isoformat(),
            "classification": "SYNTHETIC" if any(s["classification"] == "SYNTHETIC" for m in merged for s in m["sources"]) else "HISTORICAL",
            "issuer_identity_state": "UNKNOWN", "content_truth_state": "UNKNOWN", "generative_state": "UNAVAILABLE",
            "trading_approved": False, "limitations": LIMITS}


def peer_comparison(corpus: FinancialCorpus, companies, period, as_of, *, replay=False) -> dict[str, Any]:
    """Rank caller-labelled companies on each metric for one shared fiscal period label."""
    if (not isinstance(companies, list) or not 2 <= len(companies) <= MAX_COMPANIES
            or any(not isinstance(c, dict) or set(c) != {"company", "document_ids"} for c in companies)):
        raise ValueError("two to twelve companies, each with exactly company and document_ids, are required")
    if not isinstance(period, str) or not PERIOD.fullmatch(period):
        raise ValueError("period must look like FY2024, H12024 or Q32024")
    cutoff = aware_timestamp(as_of)
    names = [_label(c["company"]) for c in companies]
    if len({n.casefold() for n in names}) != len(names):
        raise ValueError("company labels must be distinct")
    used: list[str] = []
    for c in companies:
        used += _ids(corpus, c["document_ids"], cutoff, replay)
    if len(set(used)) != len(used):
        raise ValueError("a document can describe only one company")
    merged = [_merge(corpus, c["document_ids"], cutoff) for c in companies]
    rows = []
    for metric in [*(r[0] for r in RATIOS), *(g+"_growth" for g in GROWTH), *AMOUNTS]:
        found = [(name, m["values"][metric, period]) for name, m in zip(names, merged, strict=True) if (metric, period) in m["values"]]
        if not found:
            continue
        units = {entry["unit"] for _, entry in found}
        state = ("TOO_FEW_VALUES" if len(found) < 2 else "UNITS_DIFFER" if len(units) > 1 else
                 "UNIT_NOT_STATED" if next(iter(units)).startswith("UNSPECIFIED") else "COMPARABLE")
        row: dict[str, Any] = {"metric": metric, "state": state, "missing": [n for n in names if n not in {f[0] for f in found}],
                               "values": [{"company": name, **_shown(entry)} for name, entry in found], "median": None, "spread": None}
        if state == "COMPARABLE":
            ordered = sorted((entry["value"] for _, entry in found), reverse=True)
            middle = len(ordered)//2
            median = ordered[middle] if len(ordered) % 2 else (ordered[middle-1]+ordered[middle])/2
            row.update(median=_text(median), spread=_text(ordered[0]-ordered[-1]))
            for shown, (_, entry) in zip(row["values"], found, strict=True):
                shown.update(rank=1+sum(v > entry["value"] for v in ordered), difference_from_median=_text(entry["value"]-median))
            row["values"].sort(key=lambda v: (v["rank"], v["company"]))
        rows.append(row)
    body = {**_common(cutoff, merged), "operation": "peer-comparison", "period": period, "companies": [
        {"company": name, "document_ids": c["document_ids"], "sources": m["sources"], "disputed_values": m["disputed"],
         "inconsistent_checks": m["inconsistent"], "label_found_in_documents": _mentioned(corpus, name, c["document_ids"])}
        for name, c, m in zip(names, companies, merged, strict=True)],
        "rows": rows, "comparison_state": "AVAILABLE" if any(r["state"] == "COMPARABLE" for r in rows) else "NOTHING_COMPARABLE",
        "metrics": {"compared": sum(r["state"] == "COMPARABLE" for r in rows), "companies": len(names),
                    "disputed_values": sum(len(m["disputed"]) for m in merged)},
        "rank_meaning": "ONE_IS_HIGHEST_VALUE_NOT_BEST"}
    return {**body, "record_id": digest(body)}


def _mentioned(corpus: FinancialCorpus, name: str, ids: list[str]) -> bool:
    documents = [corpus.document(i) for i in ids]
    return any(name.casefold() in text.casefold() for d in documents
               for text in (d["metadata"]["title"], *(p["text"] for p in d["passages"])))


def _outcomes(corpus: FinancialCorpus, ids: list[str], values: dict[tuple[str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    """Compare each stated full-year guidance range with the figure later reported for that year."""
    known = {i: corpus.document(i)["metadata"]["known_at"] for i in ids}
    rows = []
    for identity in ids:
        document = corpus.document(identity)
        if document["metadata"]["normalization"] != "EXACT_UTF8_LINES":
            continue
        for (year, metric), declarations in sorted(_extract(corpus, document).items()):
            first = declarations[0]
            row = {"document_id": identity, "year": year, "metric": metric, "low_pct": first["low_pct"], "high_pct": first["high_pct"],
                   "speaker_label": first["speaker_label"], "guidance_citation": first["citation"], "reported_pct": None,
                   "outside_by_pp": None, "report_citations": [], "guidance_admitted_first": None}
            actual = values.get((GUIDED[metric], "FY"+year))
            if len(declarations) > 1 or not first["ordered"]:
                row["state"] = "AMBIGUOUS_GUIDANCE"
            elif actual is None:
                row["state"] = "NOT_REPORTED"
            else:
                percent, low, high = actual["value"]*100, Decimal(first["low_pct"]), Decimal(first["high_pct"])
                row.update(state="BELOW_RANGE" if percent < low else "ABOVE_RANGE" if percent > high else "WITHIN_RANGE",
                           reported_pct=_text(percent), outside_by_pp=_text(max(low-percent, percent-high, Decimal(0))),
                           report_citations=actual["citations"], guidance_admitted_first=all(
                               aware_timestamp(known[identity]) < aware_timestamp(known[c["document_id"]]) for c in actual["citations"]))
            rows.append(row)
    return rows


def _flags(merged: dict[str, Any], guidance: list[dict[str, Any]], periods: list[str]) -> list[dict[str, Any]]:
    values, flags = merged["values"], []

    def flag(name: str, period: str, detail: str, *keys: tuple[str, str]) -> None:
        flags.append({"flag": name, "period": period, "detail": detail,
                      "citations": [c for key in keys for c in values[key]["citations"]]})

    for period in periods:
        prior = f"{period[:-4]}{int(period[-4:])-1}"
        income, cash = ("net_income", period), ("operating_cash_flow", period)
        if income in values and values[income]["value"] < 0:
            flag("LOSS_REPORTED", period, f"Net income is {_text(values[income]['value'])}", income)
        if income in values and cash in values and values[income]["unit"] == values[cash]["unit"] and \
                values[income]["value"] > max(values[cash]["value"], Decimal(0)):
            flag("EARNINGS_ABOVE_OPERATING_CASH_FLOW", period,
                 f"Net income {_text(values[income]['value'])} exceeds operating cash flow {_text(values[cash]['value'])}", income, cash)
        free = ("free_cash_flow", period)
        if free in values and values[free]["value"] < 0:
            flag("NEGATIVE_FREE_CASH_FLOW", period, f"Free cash flow is {_text(values[free]['value'])}", free)
        for metric, limit, name in (("gross_margin", Decimal("-0.01"), "GROSS_MARGIN_FELL"),
                                    ("operating_margin", Decimal("-0.01"), "OPERATING_MARGIN_FELL"),
                                    ("liabilities_to_equity", Decimal("0.25"), "LEVERAGE_ROSE")):
            now, before = (metric, period), (metric, prior)
            if now in values and before in values:
                change = values[now]["value"]-values[before]["value"]
                if change <= limit if limit < 0 else change >= limit:
                    flag(name, period, f"{_text(values[before]['value'])} to {_text(values[now]['value'])}", now, before)
    for check in merged["inconsistent"]:
        flags.append({"flag": "STATEMENT_DOES_NOT_ADD_UP", "period": check["period"],
                      "detail": f"{check['check']} differs by {check['difference']}", "citations": []})
    for row in guidance:
        if row["state"] == "BELOW_RANGE":
            flags.append({"flag": "REPORTED_BELOW_GUIDANCE", "period": "FY"+row["year"],
                          "detail": f"{row['metric']} {row['reported_pct']}% against {row['low_pct']}% to {row['high_pct']}%",
                          "citations": [row["guidance_citation"], *row["report_citations"]]})
    return flags


def company_brief(corpus: FinancialCorpus, company, document_ids, as_of, *, symbol=None, replay=False) -> dict[str, Any]:
    """One cited page on a company: history, guidance against results, events, supply links, flags and open questions."""
    name, cutoff = _label(company), aware_timestamp(as_of)
    ids = _ids(corpus, document_ids, cutoff, replay)
    merged = _merge(corpus, ids, cutoff)
    values = merged["values"]
    periods = sorted({p for _, p in values}, key=lambda p: (p[-4:], p[:-4]))
    history = [{"metric": metric, "values": [{"period": p, **_shown(values[metric, p])} for p in periods if (metric, p) in values]}
               for metric in dict.fromkeys(key[0] for key in values)]
    guidance = _outcomes(corpus, ids, values)
    events, annotated, passages = [], 0, 0
    for identity in ids:
        found = document_rules._annotate(corpus.document(identity), "v1")
        annotated, passages = annotated+found["passages_annotated"], passages+found["passages"]
        events += [document_rules._cited_event(e) for e in found["event_mentions"]]
    links: list[dict[str, Any]] = []
    if symbol is not None:
        claims = supply_claims(corpus, ids, as_of, replay=replay)
        links = [r for r in claims["rows"] if symbol in (r["supplier_mention"], r["customer_mention"])]
    flags = _flags(merged, guidance, periods)
    yearly = [p for p in periods if p.startswith("FY")]
    questions = [f"{d['item'].replace('_', ' ')} {d['period']}" for d in merged["disputed"]]
    questions += [f"full-year {g['year']} {g['metric']}" for g in guidance if g["state"] == "NOT_REPORTED"]
    if yearly:
        questions += [item.replace("_", " ")+" "+yearly[-1] for item in ("revenue", "operating_cash_flow", "total_liabilities", "gross_profit")
                      if (item, yearly[-1]) not in values]
    questions += [{"OPERATING_MARGIN_FELL": "operating margin decline", "GROSS_MARGIN_FELL": "gross margin decline",
                   "LEVERAGE_ROSE": "debt and total liabilities increase", "NEGATIVE_FREE_CASH_FLOW": "capital expenditures and cash flow",
                   "EARNINGS_ABOVE_OPERATING_CASH_FLOW": "receivables and working capital", "LOSS_REPORTED": "net loss reasons",
                   "REPORTED_BELOW_GUIDANCE": "guidance and outlook"}.get(f["flag"], "") for f in flags]
    body = {**_common(cutoff, [merged]), "operation": "company-brief", "company": name, "document_ids": ids, "symbol": symbol,
            "label_found_in_documents": _mentioned(corpus, name, ids), "sources": merged["sources"], "periods": periods,
            "history": history, "disputed_values": merged["disputed"], "guidance_outcomes": guidance,
            "event_mentions": events[:MAX_EVENTS], "event_mentions_found": len(events),
            "event_coverage": {"passages": passages, "passages_annotated": annotated}, "supply_links": links, "flags": flags,
            "suggested_questions": [q for q in dict.fromkeys(questions) if q][:MAX_QUESTIONS],
            "brief_state": "AVAILABLE" if values else "NO_RECOGNIZED_STATEMENT_ROWS"}
    return {**body, "record_id": digest(body)}
