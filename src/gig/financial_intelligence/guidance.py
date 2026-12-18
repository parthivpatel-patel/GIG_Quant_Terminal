"""Cited changes in explicitly stated annual percentage ranges in authored call revisions."""
from __future__ import annotations

import hashlib
import re
from decimal import Decimal, localcontext
from typing import Any

from gig.financial_intelligence.documents import LABEL
from gig.financial_intelligence.research import IMPLEMENTATION
from gig.financial_intelligence.store import FinancialCorpus, digest
from gig.timestamps import aware_timestamp

_ROLE = re.compile(r"(?:chief (?:executive|financial|operating) officer|CEO|CFO|COO|president)", re.I)
_PERCENT = r"[-+]?[0-9]{1,3}(?:\.[0-9]{1,6})?%"
_DECLARATION = re.compile(
    r"We (?P<verb>expect|forecast|project) full[- ]year (?P<year>20[0-9]{2}) "
    r"(?P<metric>revenue growth|sales growth|operating margin|gross margin) of "
    r"(?P<qualifier>approximately |roughly |around )?"
    rf"(?P<low>{_PERCENT}) (?:to|through) (?P<high>{_PERCENT})[.]?", re.I)
Index = dict[tuple[str, str], list[dict[str, Any]]]


def _extract(corpus: FinancialCorpus, document: dict) -> Index:
    raw = corpus.original_bytes(document["metadata"]["document_id"])
    claims: Index = {}
    count = 0
    for passage in document["passages"]:
        label = LABEL.fullmatch(passage["text"])
        if not label or not _ROLE.fullmatch((label["role"] or "").strip()):
            continue
        # Never borrow a role from an earlier turn. Require a complete sentence
        # so that negatives, conditions, quotes and questions do not become assertions.
        body = label["rest"]
        starts = [0, *(m.end() for m in re.finditer(r"[.!?]\s+", body))]
        for i, start in enumerate(starts):
            literal = body[start:starts[i+1] if i+1 < len(starts) else None].rstrip()
            parsed = _DECLARATION.fullmatch(literal)
            if not parsed:
                continue
            count += 1
            if count > 32:
                raise ValueError("guidance declaration bound exceeded")
            low, high = (Decimal(parsed[k][:-1]) for k in ("low", "high"))
            prefix = passage["text"][:label.start("rest")+start]
            offset = passage["source_start"] + len(prefix.encode())
            quote = literal.encode()
            if raw[offset:offset+len(quote)] != quote:
                raise ValueError("guidance citation differs from original bytes")
            key = parsed["year"], parsed["metric"].lower()
            claims.setdefault(key, []).append({
                "speaker_label": label["name"], "role_label": label["role"], "text": literal,
                "low_pct": str(low), "high_pct": str(high), "ordered": low <= high,
                "qualifier": (parsed["qualifier"] or "").strip() or None,
                "citation": {**{k: passage[k] for k in ("document_id", "passage_id", "raw_sha256", "source_url", "known_at")},
                             "source_start": offset, "source_end": offset + len(quote),
                             "excerpt_sha256": hashlib.sha256(quote).hexdigest()}})
    return claims


def guidance_changes(corpus: FinancialCorpus, base: str, revised: str, as_of: str, *, replay=False) -> dict:
    earlier, later = corpus.document(base), corpus.document(revised)
    old, new = earlier["metadata"], later["metadata"]
    cutoff = aware_timestamp(as_of)
    if (old["source_url"] != new["source_url"]
            or not aware_timestamp(old["known_at"]) < aware_timestamp(new["known_at"]) <= cutoff
            or any(m["namespace"] != "CALLER_AUTHORED" or m["classification"] != "SYNTHETIC"
                   or m["normalization"] != "EXACT_UTF8_LINES" for m in (old, new))):
        raise ValueError("chronological authored text revisions of the same source required")
    visible = corpus._visible_ids(cutoff)
    if not replay and revised not in visible:
        raise ValueError("comparison requires the active revision at the selected cutoff")
    left, right = _extract(corpus, earlier), _extract(corpus, later)
    rows: list[dict[str, Any]] = []
    for key in sorted(left.keys() | right.keys()):
        a, b = left.get(key, []), right.get(key, [])
        row: dict[str, Any] = {"full_year_label": key[0], "metric": key[1], "earlier": a, "later": b,
                               "midpoint_change_pp": None, "width_change_pp": None}
        if len(a) > 1 or len(b) > 1:
            row["state"] = "AMBIGUOUS"
        elif any(not x["ordered"] for x in a+b):
            row["state"] = "INVALID_RANGE"
        elif not a or not b:
            row["state"] = "UNMATCHED"
        else:
            with localcontext() as context:
                context.prec = 32
                al, ah, bl, bh = (Decimal(item[k]) for item in (a[0], b[0]) for k in ("low_pct", "high_pct"))
                row.update(state="COMPARABLE", midpoint_change_pp=str(((bl+bh)-(al+ah))/2),
                           width_change_pp=str((bh-bl)-(ah-al)), intervals_overlap=max(al, bl) <= min(ah, bh))
        rows.append(row)
    report = {"operation": "guidance-change", "profile": "authored-annual-percentage-ranges-v1",
              "implementation": IMPLEMENTATION, "classification": "SYNTHETIC", "as_of": cutoff.isoformat(),
              "base_document_id": base, "revised_document_id": revised, "known_at": [old["known_at"], new["known_at"]],
              "rows": rows, "metrics": {"comparable": sum(x["state"] == "COMPARABLE" for x in rows),
                                       "year_metric_pairs": len(rows)},
              "range_evidence": "AVAILABLE" if rows else "NO_SUPPORTED_DECLARATIONS",
              "trading_approved": False, "issuer_identity_state": "UNKNOWN", "content_truth_state": "UNKNOWN",
              "publication_state": "UNKNOWN", "scope": "Explicit speaker labels and full-year wording only. "
              "Differences are percentage points between authored statements. No realized outcomes or market event time."}
    return {**report, "record_id": digest(report)}


def guidance_history(corpus: FinancialCorpus, document_id: str, as_of: str, *, replay=False) -> dict:
    """Trace every locally admitted revision of one authored source through the pinned version."""
    cutoff = aware_timestamp(as_of)
    documents = corpus.revisions_through(document_id, cutoff, replay=replay)
    if len(documents) < 2:
        raise ValueError("guidance history requires at least two distinct local revisions")
    revisions, claims = [], []
    for identity in documents:
        document = corpus.document(identity)
        m = document["metadata"]
        if (m["namespace"] != "CALLER_AUTHORED" or m["classification"] != "SYNTHETIC"
                or m["normalization"] != "EXACT_UTF8_LINES"):
            raise ValueError("guidance history requires authored synthetic text")
        revisions.append({"document_id": identity, "known_at": m["known_at"], "raw_sha256": m["raw_sha256"]})
        claims.append(_extract(corpus, document))
    keys = sorted(set().union(*(values.keys() for values in claims)))
    if len(keys)*len(claims) > 512:
        raise ValueError("guidance history exceeds the bounded result size")
    rows = []
    with localcontext() as context:
        context.prec = 32
        for year, metric in keys:
            events = []
            direction = 0
            reversals = 0
            total = Decimal(0)
            last = first = None
            for revision, extracted in zip(revisions, claims, strict=True):
                items = extracted.get((year, metric), [])
                state = ("NOT_FOUND" if not items else "AMBIGUOUS" if len(items) > 1 else
                         "INVALID_RANGE" if not items[0]["ordered"] else "DECLARED")
                midpoint = step = None
                if state == "DECLARED":
                    midpoint = (Decimal(items[0]["low_pct"])+Decimal(items[0]["high_pct"]))/2
                    if first is None:
                        first = midpoint
                    if last is not None:
                        step = midpoint-last
                        total += abs(step)
                        if step:
                            sign = 1 if step > 0 else -1
                            reversals += int(direction == -sign)
                            direction = sign
                else:
                    direction = 0
                last = midpoint
                events.append({**revision, "state": state, "declarations": items,
                               "midpoint_pct": None if midpoint is None else str(midpoint),
                               "change_pp": None if step is None else str(step)})
            complete = all(item["state"] == "DECLARED" for item in events)
            rows.append({"metric": metric, "full_year_label": year, "events": events,
                         "state": "COMPLETE" if complete else "INCOMPLETE",
                         "net_change_pp": str(last-first) if complete and first is not None and last is not None else None,
                         "absolute_change_pp": str(total) if complete else None,
                         "reversals": reversals if complete else None})
    body = {"operation": "guidance-history", "implementation": IMPLEMENTATION, "profile": "guidance-path-v1",
            "document_id": document_id, "as_of": cutoff.isoformat(), "revisions": revisions, "rows": rows,
            "classification": "SYNTHETIC", "range_evidence": "AVAILABLE" if rows else "NO_SUPPORTED_DECLARATIONS",
            "publication_state": "UNKNOWN", "issuer_identity_state": "UNKNOWN", "content_truth_state": "UNKNOWN",
            "trading_approved": False,
            "scope": "Distinct locally admitted revisions only. Midpoints describe stated percentage ranges. "
                     "Missing wording does not establish withdrawal. No verified release clock or realized outcome."}
    return {**body, "record_id": digest(body)}
