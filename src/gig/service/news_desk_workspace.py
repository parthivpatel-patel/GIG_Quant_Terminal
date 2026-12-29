"""A desk for cited financial documents: admit text, search, answer, and check a citation.

Retrieval and the company brief are the existing financial-document actions. Nothing here treats a citation as truth.
"""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from gig.financial_intelligence.store import FinancialCorpus
from gig.service.contracts import Contract, State
from gig.service.financial_workspace import FinancialIntelligenceWorkspace
from gig.service.serialization import public_error
from gig.service.workspace import TerminalWorkspace, _fields
from gig.timestamps import aware_timestamp

LIMITS = ("CITATIONS_ARE_BYTE_MATCHES_NOT_FINANCIAL_TRUTH. ANSWERS_ARE_EXTRACTED_PASSAGES. "
          "AUTHORED_TEXT_IS_NOT_A_VERIFIED_SOURCE")


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class NewsDeskWorkspace:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.corpus = FinancialCorpus(TerminalWorkspace(self.directory)._path("financial-intelligence"))
        self.finance = FinancialIntelligenceWorkspace(self.directory)

    def run(self, payload: dict[str, Any]) -> Contract:
        operations = {"list": self._list, "admit": self._admit, "reference": self._reference, "search": self._search,
                      "verify": self._verify, "brief": self._brief}
        operation = payload.get("operation") if isinstance(payload, dict) else None
        if not isinstance(operation, str) or operation not in operations:
            raise ValueError(f"news desk operation must be one of {', '.join(operations)}")
        try:
            data = operations[operation](payload)
        except FileNotFoundError:
            return self._contract(None, State.UNAVAILABLE)
        return self._contract({"assumption_limits": LIMITS, **data, "operation": "news-desk-"+operation, "trading_approved": False,
                               "classification": data.get("classification", "SYNTHETIC")}, State.AVAILABLE)

    @staticmethod
    def _contract(data: dict[str, Any] | None, state: State) -> Contract:
        return Contract.admit(state, data, source="gig-financial-document-research",
                              classification=(data or {}).get("classification", "UNAVAILABLE") if data else "UNAVAILABLE",
                              scope="workspace.news-desk", readiness="RESEARCH_ONLY",
                              evidence_state="HASH_VERIFIED_SOURCE_CITATIONS_NOT_FINANCIAL_ADVICE",
                              error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    def _documents(self) -> list[dict[str, Any]]:
        rows = []
        for identity in self.corpus._visible_ids(aware_timestamp(_now())):
            metadata = self.corpus.document(identity)["metadata"]
            rows.append({"document_id": identity, "title": metadata["title"], "known_at": metadata["known_at"],
                         "classification": metadata["classification"], "source_url": metadata["source_url"],
                         "passages": len(metadata["passage_hashes"])})
        rows.sort(key=lambda row: row["known_at"], reverse=True)
        return rows

    def _list(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        return {"documents": self._documents()}

    def _call(self, payload: dict[str, Any]) -> dict[str, Any]:
        found = self.finance.run(payload).to_dict()
        if found["state"] != "AVAILABLE" or not found["data"]:
            return {"refused": "No document is available for that request."}
        return found["data"]

    def _admit(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "source_id", "title", "text"}, {"operation", "source_id", "title", "text"})
        try:
            found = self._call({"operation": "admit-authored", "source_id": fields["source_id"], "title": fields["title"],
                                "text": fields["text"], "license": "GIG-AUTHORED"})
        except ValueError as problem:
            return {"document": None, "refused": str(problem)}
        if found.get("refused"):
            return {"document": None, "refused": found["refused"]}
        return {"document": {"document_id": found["document_id"], "title": fields["title"]}, "refused": None}

    def _reference(self, payload: dict[str, Any]) -> dict[str, Any]:
        _fields(payload, {"operation"}, {"operation"})
        try:
            found = self._call({"operation": "ingest-reference"})
        except ValueError as problem:
            return {"document": None, "refused": str(problem)}
        if found.get("refused"):
            return {"document": None, "refused": found["refused"]}
        return {"document": {"document_id": found["document_id"], "title": found["title"]}, "refused": None}

    def _search(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "query", "as_of", "answer"}, {"operation", "query"})
        as_of = fields.get("as_of") or _now()
        answer = fields.get("answer", False)
        if type(answer) is not bool:
            raise ValueError("answer must be true or false")
        try:
            found = self._call({"operation": "answer" if answer else "search", "query": fields["query"], "as_of": as_of, "limit": 8})
        except ValueError as problem:
            return {"rows": [], "refused": str(problem)}
        if found.get("refused"):
            return {"rows": [], "refused": found["refused"]}
        rows = [{"text": row["text"], "score": row["score"], "passage_id": row["passage_id"], "document_id": row["document_id"],
                 "source_url": row["source_url"]} for row in found["rows"]]
        return {"query": found["query"], "as_of": found["as_of"], "snapshot_id": found["snapshot_id"], "rows": rows,
                "answer": found.get("answer"), "answer_kind": found.get("answer_kind"), "classification": found["classification"],
                "refused": None}

    def _verify(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "snapshot_id", "passage_id"}, {"operation", "snapshot_id", "passage_id"})
        try:
            found = self._call({"operation": "verify-citation", "snapshot_id": fields["snapshot_id"], "passage_id": fields["passage_id"]})
        except (ValueError, FileNotFoundError) as problem:
            return {"verified": None, "refused": str(problem) if isinstance(problem, ValueError) else "That citation is no longer saved."}
        if found.get("refused"):
            return {"verified": None, "refused": found["refused"]}
        return {"verified": {"passage_id": found["passage_id"], "source_excerpt": found["source_excerpt"],
                             "direct_text_byte_match": found["direct_text_byte_match"],
                             "content_truth_state": found["content_truth_state"], "source_url": found["source_url"]},
                "refused": None}

    def _brief(self, payload: dict[str, Any]) -> dict[str, Any]:
        fields = _fields(payload, {"operation", "company", "document_ids", "as_of"}, {"operation", "company", "document_ids"})
        as_of = fields.get("as_of") or _now()
        try:
            found = self._call({"operation": "company-brief", "company": fields["company"], "document_ids": fields["document_ids"],
                                "as_of": as_of})
        except ValueError as problem:
            return {"brief": None, "refused": str(problem)}
        if found.get("refused"):
            return {"brief": None, "refused": found["refused"]}
        history = []
        for item in found["history"]:
            latest = item["values"][-1] if item["values"] else None
            if latest:
                history.append({"metric": item["metric"], "period": latest["period"], "value": latest["value"]})
        return {"brief": {"company": found["company"], "brief_state": found["brief_state"],
                          "label_found": found["label_found_in_documents"], "history": history[:12],
                          "flags": [row["flag"] if isinstance(row, dict) else row for row in found["flags"]],
                          "questions": found["suggested_questions"], "record_id": found["record_id"]},
                "classification": found["classification"], "refused": None}
