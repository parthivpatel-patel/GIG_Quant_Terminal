"""Point-in-time, cited supply relationship claims from authored disclosures."""
from __future__ import annotations

import hashlib
import re

from gig.financial_intelligence.ingest import NORMALIZATION as HTML
from gig.financial_intelligence.nlp_v2 import VALID_SYMBOL
from gig.financial_intelligence.research import IMPLEMENTATION
from gig.financial_intelligence.store import FinancialCorpus, digest
from gig.timestamps import aware_timestamp

_SYMBOL = r"(?:NYSE|NASDAQ):[ \t]*" + VALID_SYMBOL.pattern
_CLAIM = re.compile(
    rf"(?P<left>{_SYMBOL})\s+"
    r"(?P<relation>supplies|does not supply|may supply|buys from|does not buy from|may buy from|"
    r"is a supplier to|is a customer of)\s+"
    rf"(?P<right>{_SYMBOL})\.?"
)


def _parse(text):
    match = _CLAIM.fullmatch(text.strip())
    if not match:
        return None
    supplier, customer = (re.sub(r"[ \t]", "", match[k]) for k in ("left", "right"))
    if supplier == customer:
        return None
    relation = match["relation"]
    if relation.endswith(("from", "customer of")):
        supplier, customer = customer, supplier
    status = "DENIED" if relation.startswith("does not") else "POSSIBLE" if relation.startswith("may") else "ASSERTED"
    return supplier, customer, status


def supply_claims(corpus: FinancialCorpus, document_ids, as_of, *, replay=False):
    """Compare explicit directed wording, retaining adverse evidence and uncertainty."""
    if (not isinstance(document_ids, list) or not 1 <= len(document_ids) <= 16
            or not all(isinstance(i, str) for i in document_ids) or len(set(document_ids)) != len(document_ids)):
        raise ValueError("one to sixteen distinct document IDs required")
    cutoff = aware_timestamp(as_of)
    # A subsequent admission can fall inside an earlier request's future cutoff.
    # Replay checks immutable pinned inputs without selecting new revisions.
    if not replay and not set(document_ids).issubset(corpus._visible_ids(cutoff)):
        raise ValueError("only active source revisions at the knowledge cutoff are eligible")
    groups: dict[tuple[str, str], list[dict]] = {}
    inspected = matched = 0
    for identity in sorted(document_ids):
        doc = corpus.document(identity)
        metadata = doc["metadata"]
        if (metadata["classification"] != "SYNTHETIC" or metadata["namespace"] != "CALLER_AUTHORED"
                or metadata["normalization"] not in ("EXACT_UTF8_LINES", HTML)
                or aware_timestamp(metadata["known_at"]) > cutoff):
            raise ValueError("authored text and HTML declarations required")
        for passage in doc["passages"]:
            inspected += 1
            parsed = _parse(passage["text"])
            if parsed is None:
                continue
            matched += 1
            if matched > 64:
                raise ValueError("review at most 64 explicit relationship claims per report")
            supplier, customer, status = parsed
            citation = {k: passage[k] for k in ("document_id", "passage_id", "source_url", "source_start",
                                                "source_end", "raw_sha256", "known_at", "text")}
            citation["excerpt_sha256"] = hashlib.sha256(passage["source_excerpt"].encode("utf-8")).hexdigest()
            groups.setdefault((supplier, customer), []).append({"wording": status, "citation": citation})
    rows = []
    for (supplier, customer), evidence in sorted(groups.items()):
        labels = {claim["wording"] for claim in evidence}
        if {"DENIED", "ASSERTED"} <= labels:
            state = "CONFLICTING"
        elif len(labels) > 1:
            state = "MIXED"
        else:
            state = next(iter(labels))
        rows.append({"supplier_mention": supplier, "customer_mention": customer, "wording_state": state,
                     "evidence": evidence, "relationship_truth": "UNKNOWN"})
    body = {"implementation": IMPLEMENTATION, "operation": "supply-claims", "profile": "qualified-supply-claims-v1",
            "as_of": cutoff.isoformat(), "document_ids": sorted(document_ids), "rows": rows,
            "coverage": "EXPLICIT_FULL_BLOCK_DECLARATIONS_ONLY", "classification": "SYNTHETIC",
            "claim_state": "AVAILABLE" if rows else "NO_SUPPORTED_DECLARATIONS",
            "metrics": {"passages_reviewed": inspected, "matched_claims": matched, "directed_pairs": len(rows),
                        "conflicting_pairs": sum(row["wording_state"] == "CONFLICTING" for row in rows)},
            "issuer_identity_state": "UNKNOWN", "content_truth_state": "UNKNOWN", "trading_approved": False}
    return {**body, "record_id": digest(body)}


def dependency_paths(corpus: FinancialCorpus, document_ids, as_of, focus, direction, max_hops, *, replay=False):
    """Bounded shortest paths over unopposed assertions in the selected disclosures.

    Each reachable mention gets one deterministic witness path, plus an exact
    count of equal-length alternatives. No inferred direct edges are added.
    """
    if not isinstance(focus, str) or not re.fullmatch(_SYMBOL, focus) or any(c.isspace() for c in focus):
        raise ValueError("a canonical exchange-qualified focal mention is required")
    if direction not in ("UPSTREAM", "DOWNSTREAM") or type(max_hops) is not int or not 1 <= max_hops <= 4:
        raise ValueError("select upstream or downstream and one to four hops")
    claims = supply_claims(corpus, document_ids, as_of, replay=replay)
    witnesses, blocked = _trace(claims, focus, direction, max_hops, frozenset())
    body = {**claims, "operation": "dependency-paths", "profile": "directed-supply-witness-v1",
            "focus": focus, "direction": direction, "max_hops": max_hops,
            "metrics": {**claims["metrics"], "reachable_mentions": len(witnesses),
                        "excluded_pairs": len(blocked)},
            "excluded_claim_indices": blocked, "witnesses": witnesses,
            "path_state": "AVAILABLE" if witnesses else "NO_UNOPPOSED_PATH",
            "scope": "Selected authored disclosures only. Unopposed wording establishes neither dependency nor financial exposure."}
    del body["record_id"]
    return {**body, "record_id": digest(body)}


def compare_dependencies(corpus: FinancialCorpus, base_record_id: str, comparison_record_id: str) -> dict:
    """Compare two pinned path studies over the same logical sources and traversal policy."""
    from gig.financial_intelligence import research

    def study(identity):
        # Check type before replay, preventing nested comparison graphs.
        if research.load(corpus, identity)["operation"] != "dependency-paths":
            raise ValueError("two saved dependency path reports required")
        report = research.replay(corpus, identity)
        by_source = {}
        for key in report["document_ids"]:
            source = corpus.document(key)["metadata"]
            url = source["source_url"]
            if url in by_source:
                raise ValueError("ambiguous logical disclosure")
            by_source[url] = {"document_id": key, "known_at": source["known_at"], "raw_sha256": source["raw_sha256"]}
        return report, by_source

    earlier, old = study(base_record_id)
    later, new = study(comparison_record_id)
    boundary = aware_timestamp(earlier["as_of"])
    if aware_timestamp(later["as_of"]) <= boundary:
        raise ValueError("increasing report cutoffs required")
    if old.keys() != new.keys() or any(earlier[k] != later[k] for k in ("focus", "direction", "max_hops", "profile")):
        raise ValueError("match the selected disclosures and traversal policy")
    revisions = []
    for url in sorted(old):
        if old[url] == new[url]:
            continue
        if aware_timestamp(new[url]["known_at"]) <= boundary:
            raise ValueError("later disclosure was already known at the first cutoff")
        revisions.append({"source_url": url, "before": old[url], "after": new[url]})

    def edges(report):
        return {(r["supplier_mention"], r["customer_mention"]): r for r in report["rows"]}

    before, after = edges(earlier), edges(later)
    changes = []
    for pair in sorted(before.keys() | after.keys()):
        left, right = before.get(pair), after.get(pair)
        a = left["wording_state"] if left else "NOT_MENTIONED"
        b = right["wording_state"] if right else "NOT_MENTIONED"
        if a != b:
            changes.append({"supplier_mention": pair[0], "customer_mention": pair[1],
                            "before": a, "after": b, "before_evidence": left["evidence"] if left else [],
                            "after_evidence": right["evidence"] if right else []})

    def routes(report):
        return {w["mention"]: {"path": w["path"], "shortest_path_count": w["shortest_path_count"],
                               "claim_indices": w["claim_indices"]} for w in report["witnesses"]}

    prior, current = routes(earlier), routes(later)
    paths = []
    for mention in sorted(prior.keys() | current.keys()):
        if mention not in prior:
            status = "NEW_PATH"
        elif mention not in current:
            status = "PATH_LOST"
        elif prior[mention]["path"] != current[mention]["path"]:
            status = "WITNESS_CHANGED"
        elif prior[mention]["shortest_path_count"] != current[mention]["shortest_path_count"]:
            status = "ALTERNATIVE_COUNT_CHANGED"
        else:
            continue
        paths.append({"mention": mention, "change": status, "before": prior.get(mention), "after": current.get(mention)})
    body = {"implementation": IMPLEMENTATION, "operation": "dependency-changes", "profile": "paired-source-paths-v1",
            "base_record_id": base_record_id, "comparison_record_id": comparison_record_id,
            "base_as_of": earlier["as_of"], "as_of": later["as_of"], "revisions": revisions,
            "focus": earlier["focus"], "direction": earlier["direction"], "max_hops": earlier["max_hops"],
            "wording_changes": changes, "path_changes": paths,
            "metrics": {"revised_documents": len(revisions), "wording_changes": len(changes), "path_changes": len(paths)},
            "classification": "SYNTHETIC", "relationship_truth": "UNKNOWN", "economic_exposure": "UNKNOWN",
            "trading_approved": False, "scope": "Only changes in selected authored wording and shortest witnesses. "
            "An absent statement does not establish denial or termination of a relationship."}
    return {**body, "record_id": digest(body)}


def _trace(claims: dict, focus: str, direction: str, max_hops: int, removed: frozenset[str]) -> tuple[list[dict], list[int]]:
    graph: dict[str, list[tuple[str, int]]] = {}
    blocked = []
    for index, row in enumerate(claims["rows"]):
        if row["wording_state"] != "ASSERTED":
            blocked.append(index)
            continue
        start, end = row["supplier_mention"], row["customer_mention"]
        if direction == "UPSTREAM":
            start, end = end, start
        if start not in removed and end not in removed:
            graph.setdefault(start, []).append((end, index))

    frontier: dict[str, tuple[list[str], list[int], int]] = {focus: ([focus], [], 1)}
    seen = {focus}
    witnesses = []
    for hops in range(1, max_hops + 1):
        following: dict[str, tuple[list[str], list[int], int]] = {}
        for node, (path, edges, count) in sorted(frontier.items()):
            for neighbor, index in graph.get(node, []):
                if neighbor in seen:
                    continue
                prior = following.get(neighbor)
                witness = (path + [neighbor], edges + [index])
                if prior is not None:
                    witness = min(witness, (prior[0], prior[1]))
                following[neighbor] = (*witness, count + (prior[2] if prior else 0))
        for neighbor, (path, edges, count) in sorted(following.items()):
            citations = [e["citation"] for i in edges for e in claims["rows"][i]["evidence"]]
            witnesses.append({"mention": neighbor, "hops": hops, "path": path, "claim_indices": edges,
                              "shortest_path_count": count, "relationship_truth": "UNKNOWN",
                              "latest_cited_knowledge": max((c["known_at"] for c in citations), key=aware_timestamp)})
        seen.update(following)
        frontier = following
        if not frontier:
            break
    return witnesses, blocked


def dependency_stress(corpus: FinancialCorpus, path_record_id: str, removed_mentions: list[str]) -> dict:
    """Exclude cited nodes and recompute paths over all selected unopposed assertions."""
    from gig.financial_intelligence import research

    if (not isinstance(removed_mentions, list) or not 1 <= len(removed_mentions) <= 4
            or not all(isinstance(item, str) for item in removed_mentions)
            or len(set(removed_mentions)) != len(removed_mentions)):
        raise ValueError("select one to four distinct reachable mentions")
    if research.load(corpus, path_record_id)["operation"] != "dependency-paths":
        raise ValueError("a saved dependency path study is required")
    original = research.replay(corpus, path_record_id)
    prior = {item["mention"]: item for item in original["witnesses"]}
    removed = frozenset(removed_mentions)
    if not removed.issubset(prior):
        raise ValueError("only previously reachable mentions can be removed")
    after, _ = _trace(original, original["focus"], original["direction"], original["max_hops"], removed)
    remaining = {item["mention"]: item for item in after}
    rows = []
    counts = dict.fromkeys(("REMOVED", "NO_PATH_WITHIN_BOUND", "LONGER_PATH", "FEWER_SHORTEST_PATHS", "UNCHANGED"), 0)
    for name, previous in sorted(prior.items()):
        current = remaining.get(name)
        if name in removed:
            change = "REMOVED"
        elif current is None:
            change = "NO_PATH_WITHIN_BOUND"
        elif current["hops"] > previous["hops"]:
            change = "LONGER_PATH"
        elif current["shortest_path_count"] < previous["shortest_path_count"]:
            change = "FEWER_SHORTEST_PATHS"
        else:
            change = "UNCHANGED"
        counts[change] += 1
        rows.append({"mention": name, "effect": change, "before": previous, "after": current})
    body = {**original, "operation": "dependency-stress", "profile": "cited-node-removal-v1",
            "path_record_id": path_record_id, "removed_mentions": sorted(removed),
            "effects": rows, "effect_counts": counts, "financial_impact": "UNKNOWN",
            "scope": "Authored wording only. Losing a cited route within the hop limit does not establish a supply disruption."}
    del body["record_id"]
    body["original_witnesses"] = body.pop("witnesses")
    body["original_path_state"] = body.pop("path_state")
    body["original_metrics"] = body.pop("metrics")
    body["metrics"] = {"reachable_before": len(prior), "reachable_after": len(remaining),
                       "removed": len(removed), "indirect_losses": counts["NO_PATH_WITHIN_BOUND"]}
    return {**body, "record_id": digest(body)}
