"""Bounded standalone XBRL instance extraction; declarations are not verified facts.

No taxonomy/schema fetching, inline XBRL, dimensions, tuples, fractions or unit
division. XML entities/DTDs reject before parsing. Original element byte ranges
are retained; none of this establishes issuer identity or filing authenticity.
"""
from __future__ import annotations

import calendar
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from typing import Any
from xml.parsers import expat

from gig.financial_intelligence.research import IMPLEMENTATION, load
from gig.financial_intelligence.store import FinancialCorpus, digest
from gig.timestamps import aware_timestamp

PROTOCOL = "gig.xbrl-instance-declarations.v1"
X = "http://www.xbrl.org/2003/instance}"
NIL = "http://www.w3.org/2001/XMLSchema-instance}nil"
LINK = "http://www.xbrl.org/2003/linkbase}schemaRef"


@dataclass
class _Node:
    name: str
    attrs: dict[str, str]
    start: int
    namespaces: dict[str, str]
    opening_end: int = 0
    end: int = 0
    text: str = ""
    children: list[_Node] = field(default_factory=list)


def _tree(raw: bytes) -> _Node:
    if not 1 <= len(raw) <= 32768 or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("bounded XBRL without DTDs or entities required")
    raw.decode("utf-8", errors="strict")
    encoding = re.search(rb"<\?xml\b[^?]*\bencoding\s*=\s*['\"]([^'\"]+)['\"]", raw, re.I)
    if encoding and encoding[1].upper() not in {b"UTF-8", b"UTF8"}:
        raise ValueError("XBRL source must declare UTF-8")
    parser = expat.ParserCreate(namespace_separator="}")
    stack: list[_Node] = []
    roots: list[_Node] = []
    pending: dict[str, str] = {}
    count = 0
    def opening_end(at):
        quote = None
        for index in range(at, len(raw)):
            byte = raw[index]
            if quote is not None:
                if byte == quote:
                    quote = None
            elif byte in (34, 39):
                quote = byte
            elif byte == 62:
                return index+1
        raise ValueError("incomplete XBRL opening tag")
    def namespace(prefix, uri):
        if len(pending) >= 32:
            raise ValueError("XBRL namespace budget exceeded")
        pending[prefix or ""] = uri or ""
    def start(name, attrs):
        nonlocal count
        count += 1
        if count > 1024 or len(stack) >= 16 or len(attrs) > 16:
            raise ValueError("XBRL structure budget exceeded")
        inherited = stack[-1].namespaces if stack else {}
        namespaces = {**inherited, **pending}
        pending.clear()
        if len(namespaces) > 32:
            raise ValueError("XBRL namespace budget exceeded")
        node = _Node(name, attrs, parser.CurrentByteIndex, namespaces)
        node.opening_end = opening_end(node.start)
        (stack[-1].children if stack else roots).append(node)
        stack.append(node)
    def end(name):
        node = stack.pop()
        at = parser.CurrentByteIndex
        # Expat points at the closing '<', or after '/>' for an empty element.
        node.end = node.opening_end if raw[node.opening_end-2:node.opening_end] == b"/>" else raw.index(b">", at)+1
    def text(body):
        if stack:
            stack[-1].text += body
    parser.StartNamespaceDeclHandler = namespace
    parser.StartElementHandler, parser.EndElementHandler, parser.CharacterDataHandler = start, end, text
    try:
        parser.Parse(raw, True)
    except expat.ExpatError as exc:
        raise ValueError("invalid standalone XBRL XML") from exc
    if len(roots) != 1 or roots[0].name != X+"xbrl":
        raise ValueError("standalone XBRL instance root required")
    return roots[0]


def _one(node: _Node, name: str) -> _Node:
    matches = [child for child in node.children if child.name == X+name]
    if len(matches) != 1:
        raise ValueError("one declared XBRL "+name+" required")
    return matches[0]


def _date(node: _Node) -> str:
    value = node.text.strip()
    if node.children or date.fromisoformat(value).isoformat() != value:
        raise ValueError("XBRL periods require exact calendar dates")
    return value


def _context(node: _Node) -> dict[str, Any]:
    entity, period = _one(node, "entity"), _one(node, "period")
    identifier = _one(entity, "identifier")
    if (len(node.children) != 2 or len(entity.children) != 1 or identifier.children
            or not identifier.text.strip() or not identifier.attrs.get("scheme")):
        raise ValueError("dimensions, segments and incomplete entities are unsupported")
    instant = [child for child in period.children if child.name == X+"instant"]
    if instant and len(period.children) == 1:
        dates = {"kind": "INSTANT", "instant": _date(instant[0])}
    elif not instant and len(period.children) == 2:
        beginning, ending = _date(_one(period, "startDate")), _date(_one(period, "endDate"))
        if beginning > ending:
            raise ValueError("XBRL duration is reversed")
        dates = {"kind": "DURATION", "start_date": beginning, "end_date": ending}
    else:
        raise ValueError("unsupported XBRL period")
    return {"declared_entity": identifier.text.strip(), "declared_scheme": identifier.attrs["scheme"],
            "entity_identity_state": "UNVERIFIED_DECLARATION", "period": dates}


def _unit(node: _Node) -> str:
    measure = _one(node, "measure")
    if len(node.children) != 1 or measure.children:
        raise ValueError("compound XBRL units are unsupported")
    parts = measure.text.strip().split(":")
    prefix, local = (parts[0], parts[1]) if len(parts) == 2 else ("", parts[0])
    if len(parts) > 2 or not re.fullmatch(r"[A-Za-z_][\w.-]*", local) or prefix not in measure.namespaces:
        raise ValueError("XBRL unit QName is unresolved")
    return "{"+measure.namespaces[prefix]+"}"+local


def instance(corpus: FinancialCorpus, document_id: str) -> dict[str, Any]:
    document = corpus.document(document_id)
    metadata = document["metadata"]
    raw = corpus.original_bytes(document_id)
    root = _tree(raw)
    def citation(node):
        quoted = raw[node.start:node.end]
        return {"document_id": metadata["document_id"], "raw_sha256": metadata["raw_sha256"],
                "source_start": node.start, "source_end": node.end, "source_excerpt": quoted.decode("utf-8"),
                "quoted_bytes_sha256": hashlib.sha256(quoted).hexdigest(),
                "binding_scope": "ORIGINAL_XML_ELEMENT_NOT_SAVED_QUERY"}
    contexts: dict[str, dict[str, Any]] = {}
    units: dict[str, dict[str, Any]] = {}
    for name, target, parser in (("context", contexts, _context), ("unit", units, _unit)):
        for node in [n for n in root.children if n.name == X+name]:
            identity = node.attrs.get("id")
            if not identity or identity in target or len(target) >= 16:
                raise ValueError("bounded distinct XBRL context/unit IDs required")
            target[identity] = {"declaration": parser(node), "citation": citation(node)}
    rows: list[dict[str, Any]] = []
    unsupported: list[dict[str, Any]] = []
    seen: dict[tuple[str, str, str], Decimal | None] = {}
    for node in root.children:
        if node.name in {X+"context", X+"unit", LINK}:
            continue
        if len(rows)+len(unsupported) >= 128:
            raise ValueError("XBRL fact budget exceeded")
        if node.children or "}" not in node.name or not node.attrs.get("contextRef"):
            raise ValueError("XBRL tuples and unbound facts are unsupported")
        if set(node.attrs)-{"contextRef", "unitRef", "decimals", "precision", "id", NIL}:
            raise ValueError("unsupported XBRL fact attributes")
        context_id, unit_id = node.attrs["contextRef"], node.attrs.get("unitRef", "")
        if context_id not in contexts or (unit_id and unit_id not in units):
            raise ValueError("XBRL fact has an unknown context or unit")
        if not unit_id:
            unsupported.append({"concept": node.name, "state": "UNAVAILABLE_NONNUMERIC_OR_UNIT_MISSING", "citation": citation(node)})
            continue
        nil = node.attrs.get(NIL, "false")
        if nil not in {"true", "false", "1", "0"}:
            raise ValueError("invalid XBRL nil declaration")
        text = node.text.strip()
        value = None
        if nil in {"true", "1"}:
            if text:
                raise ValueError("nil XBRL fact cannot contain a value")
        else:
            if len(text) > 64 or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", text):
                raise ValueError("bounded exact XBRL decimal required")
            number = Decimal(text)
            exponent = number.as_tuple().exponent
            if len(number.as_tuple().digits) > 34 or not isinstance(exponent, int) or exponent < -18:
                raise ValueError("XBRL decimal precision is unsupported")
            value = format(number, "f")
        accuracy = node.attrs.get("decimals")
        if "precision" in node.attrs or (accuracy is not None and accuracy != "INF" and
                (not re.fullmatch(r"-?[0-9]{1,2}", accuracy) or not -18 <= int(accuracy) <= 18)):
            raise ValueError("unsupported XBRL declared accuracy")
        key = (node.name, context_id, unit_id)
        numeric = None if value is None else Decimal(value)
        duplicate = "NOT_DUPLICATED" if key not in seen else (
            "DUPLICATE_SAME_VALUE" if seen[key] == numeric else "CONFLICTING_DECLARED_VALUES")
        seen.setdefault(key, numeric)
        rows.append({"concept": node.name, "context_id": context_id, "unit_id": unit_id,
                     "decimal_value": value, "raw_value": text, "declared_decimals": accuracy,
                     "value_state": "UNAVAILABLE_DECLARED_NIL" if value is None else "DECLARED_NOT_VERIFIED",
                     "accuracy_state": "UNKNOWN" if accuracy is None else "DECLARED_NOT_VERIFIED",
                     "duplicate_state": duplicate, "citation": citation(node)})
    body = {"implementation": IMPLEMENTATION, "operation": "xbrl-instance", "parser_protocol": PROTOCOL,
            "document_id": metadata["document_id"], "as_of": metadata["known_at"], "known_at": metadata["known_at"],
            "classification": metadata["classification"], "raw_sha256": metadata["raw_sha256"],
            "source": {key: metadata[key] for key in ("source_url", "license", "license_note", "publication_time",
                                                     "publication_state", "source_acquired_at", "known_at", "normalization")},
            "contexts": contexts, "units": units, "rows": rows, "unsupported_facts": unsupported,
            "numeric_values_state": "AVAILABLE" if any(row["decimal_value"] is not None for row in rows)
                                    else "UNAVAILABLE_NO_DECLARED_NUMERIC_VALUES",
            "schema_references_not_fetched": sum(n.name == LINK for n in root.children),
            "schema_validation_state": "UNAVAILABLE_NOT_PERFORMED", "content_truth_state": "UNKNOWN",
            "issuer_identity_state": "UNKNOWN", "source_authenticity_state": "UNKNOWN", "trading_approved": False,
            "generative_state": "UNAVAILABLE", "certified": False,
            "limitations": ["Extracts literal standalone XBRL declarations, not verified issuer facts or validated accounting",
                            "No taxonomy/schema fetching or validation, inline XBRL, dimensions, tuples, fractions or compound units",
                            "Context reporting periods do not establish publication or historical information availability",
                            "Duplicate diagnostics compare same-ID-bound literal numeric values, not XBRL rounding-interval consistency",
                            "Element byte binding is not a saved-query citation audit or source authenticity"]}
    return {**body, "record_id": digest(body)}


def _saved_instance(corpus: FinancialCorpus, record_id: str) -> dict[str, Any]:
    saved = load(corpus, record_id)
    if saved.get("operation") != "xbrl-instance":
        raise ValueError("a saved XBRL instance record is required")
    if instance(corpus, saved.get("document_id", ""))["record_id"] != saved["record_id"]:
        raise ValueError("saved XBRL parent differs from its original declarations")
    return saved


FactIdentity = tuple[str, str, str, tuple[tuple[str, str], ...], str]


def _fact_groups(report: dict[str, Any]) -> dict[FactIdentity, list[dict[str, Any]]]:
    groups: dict[FactIdentity, list[dict[str, Any]]] = {}
    for row in report["rows"]:
        context = report["contexts"][row["context_id"]]["declaration"]
        period = tuple(sorted(context["period"].items()))
        key = (row["concept"], context["declared_scheme"], context["declared_entity"],
               period, report["units"][row["unit_id"]]["declaration"])
        groups.setdefault(key, []).append(row)
    return groups


def _literal_change(concept, scheme, unit, left, right):
    # All callers use a 53-digit context for the bounded 34-digit operands.
    delta = None
    if not left or not right:
        state = "UNAVAILABLE_NO_MATCHING_DECLARATION"
    elif not all(re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]*:[^\s]+", name)
                 for name in (concept.partition("}")[0], scheme, unit.removeprefix("{").partition("}")[0])):
        state = "UNAVAILABLE_NON_ABSOLUTE_IDENTITY_NAMESPACE"
    elif len(left) != 1 or len(right) != 1:
        state = "UNAVAILABLE_AMBIGUOUS_DECLARATIONS"
    elif left[0]["decimal_value"] is None or right[0]["decimal_value"] is None:
        state = "UNAVAILABLE_DECLARED_NIL"
    else:
        delta = format(Decimal(right[0]["decimal_value"]) - Decimal(left[0]["decimal_value"]), "f")
        state = "AVAILABLE"
    return delta, state


def compare_instances(corpus: FinancialCorpus, base_record_id: str, comparison_record_id: str) -> dict[str, Any]:
    """Subtract unique, like-for-like literal declarations from two pinned XBRL records."""
    before = _saved_instance(corpus, base_record_id)
    if base_record_id == comparison_record_id:
        raise ValueError("two distinct saved XBRL instance records are required")
    after = _saved_instance(corpus, comparison_record_id)
    base, comparison = _fact_groups(before), _fact_groups(after)
    rows = []
    comparable = 0
    # Each operand has at most 34 integer digits and 18 fractional places.
    # One more integer digit accommodates opposite signs, independent of caller context.
    with localcontext(Context(prec=53)):
        for key in sorted(base.keys() | comparison.keys()):
            concept, scheme, entity, period, unit = key
            left, right = base.get(key, []), comparison.get(key, [])
            delta, state = _literal_change(concept, scheme, unit, left, right)
            comparable += delta is not None
            rows.append({"concept": concept, "declared_scheme": scheme, "declared_entity": entity,
                         "period": dict(period), "unit": unit, "base": left, "comparison": right,
                         "delta": delta, "delta_state": state})
    sources = [{key: report[key] for key in ("record_id", "document_id", "classification", "known_at", "raw_sha256", "source")}
               for report in (before, after)]
    body = {"implementation": IMPLEMENTATION, "operation": "xbrl-compare",
            "comparison_protocol": "gig.xbrl-like-for-like.v1", "base_record_id": base_record_id,
            "comparison_record_id": comparison_record_id, "sources": sources,
            "as_of": max((s["known_at"] for s in sources), key=aware_timestamp),
            "classification": "SYNTHETIC" if any(s["classification"] == "SYNTHETIC" for s in sources) else "HISTORICAL",
            "rows": rows, "comparable_count": comparable, "unavailable_count": len(rows) - comparable,
            "comparison_state": "AVAILABLE" if comparable else "UNAVAILABLE_NO_COMPARABLE_DECLARATIONS",
            "issuer_identity_state": "UNKNOWN", "source_authenticity_state": "UNKNOWN", "content_truth_state": "UNKNOWN",
            "economic_significance_state": "UNKNOWN", "generative_state": "UNAVAILABLE", "certified": False,
            "trading_approved": False,
            "limitations": ["Delta subtracts the base literal from the comparison literal for the same declared period.",
                            "Entity identity, taxonomy correspondence, source authenticity and restatement status are unverified.",
                            "Declared decimals describe source accuracy. Differences in reported literals do not establish significance.",
                            "Input order is selected by the caller. Local acquisition sets availability; reporting dates are descriptive."]}
    return {**body, "record_id": digest(body)}


def _calendar_span(context):
    period = context["declaration"]["period"]
    if period["kind"] != "DURATION":
        raise ValueError("calendar-period comparison requires duration contexts")
    start, end = date.fromisoformat(period["start_date"]), date.fromisoformat(period["end_date"])
    if start.day != 1 or end.day != calendar.monthrange(end.year, end.month)[1]:
        raise ValueError("comparison requires complete calendar months")
    return start, end, 12 * (end.year - start.year) + end.month - start.month + 1


def _ratio_change(rows: list[dict[str, Any]], selection: dict[str, str]) -> dict[str, Any]:
    """Signed numerator, strictly positive denominator, fully qualified identities."""
    names = ("numerator", "denominator")
    if (not isinstance(selection, dict) or set(selection) != {*names, "unit"}
            or any(not isinstance(v, str) or not 1 <= len(v) <= 512 or v.strip() != v for v in selection.values())
            or selection["numerator"] == selection["denominator"]):
        raise ValueError("select distinct XBRL ratio concepts and one common unit")
    result: dict[str, Any] = {
        "method": "declared-ratio-bounds-v1", "state": "UNAVAILABLE", "direction": "UNKNOWN",
        "operand_rows": {}, "change_bps": None,
        "scope": "Analyst-selected declarations. Closed half-unit rounding bounds assume nearest rounding. "
                 "No taxonomy validation, financial truth or statistical confidence implied."}
    for key in names:
        matches = [i for i, row in enumerate(rows)
                   if row["concept"] == selection[key] and row["unit"] == selection["unit"]]
        if len(matches) != 1:
            return {**result, "reason": "NO_MATCHING_CONCEPT_AND_UNIT"}
        result["operand_rows"][key] = matches[0]
        operand = rows[matches[0]]
        if operand["delta_state"] != "AVAILABLE":
            return {**result, "reason": operand["delta_state"]}

    def wire(value: Fraction) -> dict[str, str]:
        return {"numerator": str(value.numerator), "denominator": str(value.denominator)}

    ranges = []
    for period in ("base", "comparison"):
        bounds = []
        for key in names:
            fact = rows[result["operand_rows"][key]][period][0]
            accuracy = fact["declared_decimals"]
            if accuracy is None:
                return {**result, "reason": "UNKNOWN_DECLARED_DECIMALS"}
            center = Fraction(fact["decimal_value"])
            half = Fraction(0) if accuracy == "INF" else Fraction(10) ** (-int(accuracy)) / 2
            bounds.append((center - half, center, center + half))
        num, den = bounds
        if den[0] <= 0:
            return {**result, "reason": "DENOMINATOR_NOT_STRICTLY_POSITIVE"}
        corners = [n/d for n in (num[0], num[2]) for d in (den[0], den[2])]
        ranges.append((min(corners), num[1]/den[1], max(corners)))
    base, comparison = ranges
    delta = tuple((comparison[i] - base[2-i])*10000 for i in range(3))
    direction = ("INCREASE" if delta[0] > 0 else "DECREASE" if delta[2] < 0 else
                 "UNCHANGED" if delta[0] == delta[2] == 0 else "INDETERMINATE")
    for label, interval in zip(("base", "comparison", "change_bps"), (base, comparison, delta), strict=True):
        result[label] = {key: wire(value) for key, value in zip(("low", "literal", "high"), interval, strict=True)}
    return {**result, "state": "AVAILABLE", "direction": direction}


def compare_periods(corpus: FinancialCorpus, base_record_id: str, comparison_record_id: str,
                    base_context_id: str, comparison_context_id: str, as_of: str, *, ratio: dict[str, str] | None = None) -> dict[str, Any]:
    """Compare consecutive declared durations known by the caller's cutoff."""
    cutoff = aware_timestamp(as_of)
    before = _saved_instance(corpus, base_record_id)
    after = before if comparison_record_id == base_record_id else _saved_instance(corpus, comparison_record_id)
    if any(aware_timestamp(report["known_at"]) > cutoff for report in (before, after)):
        raise ValueError("XBRL declaration was unknown at the requested cutoff")
    selected = []
    groups = []
    for report, context_id in ((before, base_context_id), (after, comparison_context_id)):
        if not isinstance(context_id, str) or context_id not in report["contexts"]:
            raise ValueError("select a declared XBRL context in each record")
        context = report["contexts"][context_id]
        selected.append(context)
        target = context["declaration"]
        # Equivalent context and unit aliases must remain in duplicate detection.
        groups.append({(concept, unit): rows for (concept, scheme, entity, period, unit), rows
                       in _fact_groups(report).items() if scheme == target["declared_scheme"]
                       and entity == target["declared_entity"] and dict(period) == target["period"]})
    first, second = (c["declaration"] for c in selected)
    if any(first[key] != second[key] for key in ("declared_scheme", "declared_entity")):
        raise ValueError("period comparisons require the same declared entity and scheme")
    _, end, months = _calendar_span(selected[0])
    next_start, next_end, next_months = _calendar_span(selected[1])
    if any(period_end >= aware_timestamp(report["known_at"]).date()
           for period_end, report in ((end, before), (next_end, after))):
        raise ValueError("a duration must end before its declaration first became known locally, by UTC date")
    if (next_start - end).days != 1 or months != next_months:
        raise ValueError("select adjacent completed durations with the same number of calendar months")
    rows = []
    with localcontext(Context(prec=53)):
        for concept, unit in sorted(groups[0].keys() | groups[1].keys()):
            left, right = (group.get((concept, unit), []) for group in groups)
            delta, state = _literal_change(concept, first["declared_scheme"], unit, left, right)
            rate = None
            rate_state = state
            if delta is not None:
                base = Decimal(left[0]["decimal_value"])
                if base > 0:
                    growth = Fraction(Decimal(delta)) / Fraction(base)
                    rate = {"numerator": str(growth.numerator), "denominator": str(growth.denominator)}
                    rate_state = "AVAILABLE"
                else:
                    rate_state = "UNAVAILABLE_NONPOSITIVE_BASE"
            rows.append({"concept": concept, "unit": unit, "base": left, "comparison": right, "delta": delta,
                         "delta_state": state, "relative_change": rate, "relative_change_state": rate_state})
    count = sum(row["delta"] is not None for row in rows)
    body = {"implementation": IMPLEMENTATION, "operation": "xbrl-period-change",
            "comparison_protocol": "gig.xbrl-adjacent-calendar-periods.v1", "as_of": cutoff.isoformat(),
            "base_record_id": base_record_id, "comparison_record_id": comparison_record_id,
            "base_context_id": base_context_id, "comparison_context_id": comparison_context_id,
            "contexts": selected, "calendar_months": months, "rows": rows, "comparable_count": count,
            "comparison_state": "AVAILABLE" if count else "UNAVAILABLE_NO_COMPARABLE_DECLARATIONS",
            "sources": [{k: r[k] for k in ("record_id", "document_id", "raw_sha256", "known_at", "classification")}
                        for r in (before, after)],
            "classification": "SYNTHETIC" if any(r["classification"] == "SYNTHETIC" for r in (before, after)) else "HISTORICAL",
            "issuer_identity_state": "UNKNOWN", "financial_truth_state": "UNKNOWN", "filed_at": None,
            "economic_significance_state": "UNKNOWN", "trading_approved": False, "certified": False,
            "limitations": ["Calendar duration and literal changes use submitted declarations. Fiscal comparability, source accuracy, filing time and issuer authenticity remain unverified."]}
    if ratio is not None:
        body.update(ratio=ratio, ratio_change=_ratio_change(rows, ratio))
    return {**body, "record_id": digest(body)}


def balance_bridge(corpus: FinancialCorpus, instance_id: str, duration_id: str,
                   balance: str, movements: dict, unit: str, as_of: str) -> dict[str, Any]:
    """Check a caller-selected opening + signed duration facts = closing identity."""
    report = _saved_instance(corpus, instance_id)
    cutoff = aware_timestamp(as_of)
    if aware_timestamp(report["known_at"]) > cutoff:
        raise ValueError("instance unknown at the selected cutoff")
    if not isinstance(duration_id, str) or duration_id not in report["contexts"]:
        raise ValueError("choose a declared duration")
    context = report["contexts"][duration_id]["declaration"]
    period = context["period"]
    if period["kind"] != "DURATION" or date.fromisoformat(period["end_date"]) >= aware_timestamp(report["known_at"]).date():
        raise ValueError("a completed duration is required")
    if (not isinstance(movements, dict) or not 1 <= len(movements) <= 12
            or any(type(v) is not int or v not in (-1, 1) for v in movements.values())
            or not isinstance(balance, str) or balance in movements):
        raise ValueError("select a balance and one to twelve distinct signed movement concepts")
    scheme = context["declared_scheme"]
    if (not isinstance(unit, str) or not re.fullmatch(r"\{http://www\.xbrl\.org/2003/iso4217\}[A-Z]{3}", unit)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]*:[^\s]+", scheme)
            or any(not isinstance(k, str) or len(k) > 512 or not re.fullmatch(
                r"[A-Za-z][A-Za-z0-9+.-]*:[^\s}]+\}[^\s}]+", k) for k in [balance, *movements])):
        raise ValueError("absolute concept, entity scheme and monetary unit required")
    start = date.fromisoformat(period["start_date"])
    if start == date.min:
        raise ValueError("opening date is outside the supported calendar")
    opening = date.fromordinal(start.toordinal()-1).isoformat()
    groups = _fact_groups(report)
    def lookup(concept, selected):
        return groups.get((concept, scheme, context["declared_entity"], tuple(sorted(selected.items())), unit), [])

    legs = [("OPENING", balance, 1, {"kind": "INSTANT", "instant": opening}),
            *(("MOVEMENT", key, sign, period) for key, sign in sorted(movements.items())),
            ("CLOSING", balance, -1, {"kind": "INSTANT", "instant": period["end_date"]})]
    rows = []
    residual = radius = Decimal(0)
    precise = True
    complete = True
    with localcontext(Context(prec=64)):
        for role, concept, sign, selected in legs:
            found = lookup(concept, selected)
            if len(found) != 1:
                state = "AMBIGUOUS" if found else "MISSING"
            elif found[0]["decimal_value"] is None:
                state = "NIL"
            else:
                state = "DECLARED"
                residual += sign * Decimal(found[0]["decimal_value"])
                accuracy = found[0]["declared_decimals"]
                if accuracy is None:
                    precise = False
                elif accuracy != "INF":
                    radius += Decimal("0.5").scaleb(-int(accuracy))
            complete &= state == "DECLARED"
            rows.append({"role": role, "coefficient": sign, "concept": concept, "period": selected,
                         "state": state, "declarations": found})
        interval = None
        status = "INCOMPLETE" if not complete else "UNKNOWN_PRECISION"
        if complete and precise:
            interval = [format(residual-radius, "f"), format(residual+radius, "f")]
            status = ("EXACT_DECLARATIONS" if residual == radius == 0 else
                      "CONSISTENT_WITH_ROUNDING" if abs(residual) <= radius else "DISCREPANCY")
    contexts = {r["context_id"] for row in rows for r in row["declarations"]}
    units = {r["unit_id"] for row in rows for r in row["declarations"]}
    body = {"operation": "xbrl-balance-bridge", "implementation": IMPLEMENTATION, "profile": "signed-movements-v1",
            "instance_id": instance_id, "duration_id": duration_id, "balance": balance,
            "movements": movements, "unit": unit, "as_of": cutoff.isoformat(), "known_at": report["known_at"],
            "classification": report["classification"], "rows": rows, "bridge_state": status,
            "residual": format(residual, "f") if complete else None, "rounding_interval": interval,
            "contexts": {k: report["contexts"][k] for k in sorted(contexts | {duration_id})},
            "units": {k: report["units"][k] for k in sorted(units)},
            "source_authenticity_state": "UNKNOWN", "issuer_identity_state": "UNKNOWN",
            "content_truth_state": "UNKNOWN", "trading_approved": False, "certified": False,
            "scope": "Opening plus caller-signed movements less closing. Closed half-unit rounding intervals. "
                     "The identity, completeness of movements and financial truth are unverified."}
    return {**body, "record_id": digest(body)}


def quarter_check(corpus: FinancialCorpus, instance_id: str, prior_id: str, cumulative_id: str,
                  concept: str, unit: str, as_of: str) -> dict[str, Any]:
    """Reconcile a selected additive flow within a single standalone instance."""
    report = _saved_instance(corpus, instance_id)
    cutoff = aware_timestamp(as_of)
    known = aware_timestamp(report["known_at"])
    if known > cutoff:
        raise ValueError("instance unavailable at cutoff")
    if (not isinstance(concept, str) or len(concept) > 512
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]*:[^\s}]+\}[^\s}]+", concept)
            or not isinstance(unit, str)
            or not re.fullmatch(r"\{http://www\.xbrl\.org/2003/iso4217\}[A-Z]{3}", unit)):
        raise ValueError("absolute concept and monetary unit required")
    if any(not isinstance(k, str) or k not in report["contexts"] for k in (prior_id, cumulative_id)):
        raise ValueError("two known cumulative contexts required")
    prior, cumulative = (report["contexts"][k] for k in (prior_id, cumulative_id))
    start, end, months = _calendar_span(prior)
    base, last, span = _calendar_span(cumulative)
    if start != base or months not in (3, 6, 9) or span != months + 3 or last >= known.date():
        raise ValueError("completed cumulative periods must share a start and differ by one quarter")
    old, new = prior["declaration"], cumulative["declaration"]
    if (any(old[k] != new[k] for k in ("declared_scheme", "declared_entity"))
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]*:[^\s]+", old["declared_scheme"])):
        raise ValueError("same entity and absolute scheme required")
    quarter = {"kind": "DURATION", "start_date": date.fromordinal(end.toordinal()+1).isoformat(),
               "end_date": last.isoformat()}
    groups = _fact_groups(report)
    rows: list[dict[str, Any]] = []
    values: list[Decimal] = []
    radii: list[Decimal] = []
    implied = interval = residual = None
    state = "INCOMPLETE_CUMULATIVES"
    with localcontext(Context(prec=80)):
        for role, period in (("CUMULATIVE", new["period"]), ("PRIOR", old["period"]), ("QUARTER", quarter)):
            key = (concept, old["declared_scheme"], old["declared_entity"], tuple(sorted(period.items())), unit)
            facts = groups.get(key, [])
            if len(facts) != 1:
                status = "AMBIGUOUS" if facts else "MISSING"
            elif facts[0]["decimal_value"] is None:
                status = "NIL"
            else:
                status = "DECLARED"
                values.append(Decimal(facts[0]["decimal_value"]))
                accuracy = facts[0]["declared_decimals"]
                if accuracy is not None:
                    radii.append(Decimal(0) if accuracy == "INF" else Decimal("0.5").scaleb(-int(accuracy)))
            rows.append({"role": role, "period": period, "state": status, "declarations": facts})
            if role == "PRIOR" and len(values) == 2:
                implied = format(values[0]-values[1], "f")
                state = "NO_UNIQUE_QUARTER"
                if len(radii) == 2:
                    width = radii[0]+radii[1]
                    interval = [format(Decimal(implied)+sign*width, "f") for sign in (-1, 1)]
        if len(values) == 3:
            gap = values[0]-values[1]-values[2]
            residual = format(gap, "f")
            state = "UNKNOWN_PRECISION"
            if len(radii) == 3:
                radius = sum(radii, Decimal(0))
                state = ("EXACT_DECLARATIONS" if gap == radius == 0 else
                         "CONSISTENT_WITH_ROUNDING" if abs(gap) <= radius else "DISCREPANCY")
    facts_used = [f for row in rows for f in row["declarations"]]
    contexts = {f["context_id"] for f in facts_used} | {prior_id, cumulative_id}
    units = {f["unit_id"] for f in facts_used}
    body = {"operation": "xbrl-quarter-check", "implementation": IMPLEMENTATION,
            "profile": "additive-quarter-v1", "instance_id": instance_id, "prior_id": prior_id,
            "cumulative_id": cumulative_id, "concept": concept, "unit": unit, "as_of": cutoff.isoformat(),
            "known_at": report["known_at"], "classification": report["classification"], "rows": rows,
            "quarter": quarter, "implied": implied, "implied_interval": interval,
            "residual": residual, "comparison_state": state, "source_authenticity_state": "UNKNOWN",
            "contexts": {k: report["contexts"][k] for k in sorted(contexts)},
            "units": {k: report["units"][k] for k in sorted(units)},
            "issuer_identity_state": "UNKNOWN", "content_truth_state": "UNKNOWN", "trading_approved": False,
            "scope": "Cumulative less prior, assuming a caller-selected additive flow. Closed half-unit rounding "
                     "intervals. Taxonomy, additivity, fiscal labels and source authenticity remain unverified."}
    return {**body, "record_id": digest(body)}


def trailing_flow(corpus: FinancialCorpus, instance_id: str, annual_id: str, prior_id: str, current_id: str,
                  concept: str, unit: str, as_of: str) -> dict[str, Any]:
    """Bridge annual and two matched partial periods in one original XML vintage."""
    report = _saved_instance(corpus, instance_id)
    cutoff = aware_timestamp(as_of)
    known = aware_timestamp(report["known_at"])
    if known > cutoff:
        raise ValueError("instance unavailable at cutoff")
    if (not isinstance(concept, str) or len(concept) > 512
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]*:[^\s}]+\}[^\s}]+", concept)
            or not isinstance(unit, str)
            or not re.fullmatch(r"\{http://www\.xbrl\.org/2003/iso4217\}[A-Z]{3}", unit)):
        raise ValueError("absolute concept and monetary unit required")
    ids = (annual_id, prior_id, current_id)
    if any(not isinstance(k, str) or k not in report["contexts"] for k in ids):
        raise ValueError("three known duration contexts required")
    annual, prior, current = (report["contexts"][k] for k in ids)
    start, end, span = _calendar_span(annual)
    old_start, old_end, old_span = _calendar_span(prior)
    new_start, new_end, new_span = _calendar_span(current)
    if (span != 12 or start != old_start or new_start.toordinal() != end.toordinal()+1
            or old_span not in (3, 6, 9) or old_span != new_span or new_end >= known.date()):
        raise ValueError("completed annual and aligned prior and current calendar flows required")
    owner = annual["declaration"]
    if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]*:[^\s]+", owner["declared_scheme"])
            or any(ctx["declaration"][k] != owner[k] for ctx in (prior, current)
                   for k in ("declared_scheme", "declared_entity"))):
        raise ValueError("same entity and absolute scheme required")
    groups = _fact_groups(report)
    rows = []
    total = width = Decimal(0)
    complete = accurate = True
    with localcontext(Context(prec=100)):
        for role, key, sign in (("ANNUAL", annual_id, 1), ("PRIOR", prior_id, -1), ("CURRENT", current_id, 1)):
            period = report["contexts"][key]["declaration"]["period"]
            match = (concept, owner["declared_scheme"], owner["declared_entity"], tuple(sorted(period.items())), unit)
            facts = groups.get(match, [])
            if len(facts) != 1 or facts[0]["decimal_value"] is None:
                complete = False
                state = "MISSING" if not facts else "NIL" if len(facts) == 1 else "AMBIGUOUS"
            else:
                state = "DECLARED"
                total += sign * Decimal(facts[0]["decimal_value"])
                precision = facts[0]["declared_decimals"]
                if precision is None:
                    accurate = False
                elif precision != "INF":
                    width += Decimal("0.5").scaleb(-int(precision))
            rows.append({"role": role, "coefficient": sign, "period": period, "state": state, "declarations": facts})
        interval = [format(total+sign*width, "f") for sign in (-1, 1)] if complete and accurate else None
    facts_used = [f for row in rows for f in row["declarations"]]
    context_ids = set(ids) | {f["context_id"] for f in facts_used}
    body = {"operation": "xbrl-trailing-flow", "implementation": IMPLEMENTATION, "profile": "single-vintage-ttm-v1",
            "instance_id": instance_id, "annual_id": annual_id, "prior_id": prior_id, "current_id": current_id,
            "concept": concept, "unit": unit, "classification": report["classification"], "as_of": cutoff.isoformat(),
            "known_at": report["known_at"], "start_date": date.fromordinal(old_end.toordinal()+1).isoformat(),
            "end_date": new_end.isoformat(), "flow_state": "AVAILABLE" if complete else "UNAVAILABLE",
            "amount": format(total, "f") if complete else None, "rounding_interval": interval, "rows": rows,
            "contexts": {k: report["contexts"][k] for k in sorted(context_ids)},
            "units": {k: report["units"][k] for k in sorted({f["unit_id"] for f in facts_used})},
            "issuer_identity_state": "UNKNOWN", "content_truth_state": "UNKNOWN",
            "source_authenticity_state": "UNKNOWN", "trading_approved": False,
            "scope": "Annual minus prior partial period plus current partial period. Assumes an additive flow and "
                     "nearest rounding. Taxonomy, accounting consistency, publication time and financial truth unverified."}
    return {**body, "record_id": digest(body)}


def _margin_change(numer: dict, denom: dict) -> dict:
    """Compare TTM and annual margins without counting the annual term twice."""
    from itertools import product

    unknown = {"state": "UNKNOWN", "direction": "UNKNOWN", "annual_fraction": None,
               "trailing_fraction": None, "change_bps": None, "change_bounds_bps": None}
    if any(flow["flow_state"] != "AVAILABLE" for flow in (numer, denom)):
        return {**unknown, "state": "UNAVAILABLE", "reason": "INCOMPLETE_OR_AMBIGUOUS_FLOW"}
    if any(flow["rounding_interval"] is None for flow in (numer, denom)):
        return {**unknown, "reason": "MISSING_DECLARED_PRECISION"}

    def terms(flow):
        facts = [row["declarations"][0] for row in flow["rows"]]
        values = [Fraction(f["decimal_value"]) for f in facts]
        radii = [Fraction(0) if f["declared_decimals"] == "INF" else
                 Fraction(10)**-int(f["declared_decimals"])/2 for f in facts]
        annual, prior, current = values
        replacement = current-prior
        width = radii[1]+radii[2]
        return (annual, (annual-radii[0], annual+radii[0]), (replacement-width, replacement+width))

    a, ai, ni = terms(numer)
    b, bi, di = terms(denom)
    if min(bi[0], bi[0]+di[0]) <= 0:
        return {**unknown, "state": "UNAVAILABLE", "reason": "DENOMINATOR_NOT_STRICTLY_POSITIVE"}
    baseline, trailing = a/b, Fraction(numer["amount"])/Fraction(denom["amount"])
    # (a+n)/(b+d) - a/b = (n*b-a*d)/(b*(b+d)). The numerator is
    # multi-affine, so its exact extrema occur at interval vertices.
    cross = [n*y-x*d for x, y, n, d in product(ai, bi, ni, di)]
    low, high = min(cross), max(cross)
    direction = ("INCREASE" if low > 0 else "DECREASE" if high < 0 else
                 "UNCHANGED" if low == high == 0 else "INDETERMINATE")
    products = [bi[i]*(bi[i]+di[i]) for i in (0, 1)]
    enclosure = [10000*z/p for z, p in product((low, high), products)]
    return {"state": "AVAILABLE", "direction": direction, "annual_fraction": str(baseline),
            "trailing_fraction": str(trailing), "change_bps": str(10000*(trailing-baseline)),
            "change_bounds_bps": [str(min(enclosure)), str(max(enclosure))]}


def trailing_ratio(corpus: FinancialCorpus, instance_id: str, annual_id: str, prior_id: str, current_id: str,
                   numerator: str, denominator: str, unit: str, as_of: str) -> dict[str, Any]:
    """Analyst-selected monetary ratio change in a single original-byte XML vintage."""
    if numerator == denominator:
        raise ValueError("trailing ratio requires distinct concepts")
    top, bottom = [trailing_flow(corpus, instance_id, annual_id, prior_id, current_id, name, unit, as_of)
                   for name in (numerator, denominator)]
    shared = ("instance_id", "annual_id", "prior_id", "current_id", "unit", "classification", "as_of",
              "known_at", "start_date", "end_date", "issuer_identity_state", "content_truth_state",
              "source_authenticity_state", "trading_approved")
    if any(top[k] != bottom[k] for k in shared):
        raise ValueError("trailing ratio source mismatch")
    body = {**{k: top[k] for k in shared}, "operation": "xbrl-trailing-ratio", "implementation": IMPLEMENTATION,
            "profile": "annual-to-trailing-margin-v1", "numerator": numerator, "denominator": denominator,
            "comparison": _margin_change(top, bottom),
            "rows": [{**row, "concept": flow["concept"]} for flow in (top, bottom) for row in flow["rows"]],
            "contexts": {**top["contexts"], **bottom["contexts"]}, "units": {**top["units"], **bottom["units"]},
            "scope": "Two selected additive monetary flows. Annual and trailing periods overlap. Direction accounts "
                     "for shared declarations. Bounds conservatively propagate nearest rounding. Taxonomy, "
                     "issuer identity, additivity, authenticity and financial truth remain unverified."}
    return {**body, "record_id": digest(body)}
