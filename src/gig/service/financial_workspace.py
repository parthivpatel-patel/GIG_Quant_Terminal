"""Fixed-path financial document actions; no HTTP source URL or credential input."""
from __future__ import annotations

from pathlib import Path

from gig.financial_intelligence import documents, research
from gig.financial_intelligence.citations import verify_citation
from gig.financial_intelligence.ocr import ocr_document
from gig.financial_intelligence.pdf_text import pdf_document
from gig.financial_intelligence.positioning import wti_document
from gig.financial_intelligence.reference import treasury_document
from gig.financial_intelligence.store import FinancialCorpus
from gig.research_org.director import approved_objective
from gig.research_org.ledger import ResearchLedger
from gig.service.contracts import Contract, State
from gig.service.serialization import public_error
from gig.service.workspace import TerminalWorkspace, _fields

RESEARCH = {
    "peer-comparison": ({"companies", "period", "as_of"}, set(), "Peer comparison from cited statements; labels, not verified issuers"),
    "company-brief": ({"company", "document_ids", "as_of"}, {"symbol"}, "Cited company brief; parsed mentions, not verified facts"),
    "xbrl-trailing-ratio": ({"instance_id", "annual_id", "prior_id", "current_id", "numerator", "denominator",
                             "unit", "as_of"}, set(), "Annual to trailing margin"),
    "xbrl-trailing-flow": ({"instance_id", "annual_id", "prior_id", "current_id", "concept", "unit", "as_of"},
                           set(), "Trailing twelve months from declared flows"),
    "xbrl-quarter-check": ({"instance_id", "prior_id", "cumulative_id", "concept", "unit", "as_of"}, set(),
                           "Implied quarter and separately declared monetary flow"),
    "xbrl-balance-bridge": ({"instance_id", "duration_id", "balance", "movements", "unit", "as_of"}, set(),
                            "Opening and closing XBRL declarations with signed movements"),
    "xbrl-period-change": ({"base_record_id", "comparison_record_id", "base_context_id", "comparison_context_id", "as_of"}, {"ratio"}, "Adjacent-period XBRL declaration changes"),
    "xbrl-compare": ({"base_record_id", "comparison_record_id"}, set(), "Same-period XBRL declaration differences"),
    "xbrl-instance": ({"document_id"}, set(), "Standalone XBRL declarations; not verified financial facts"),
    "statements": ({"document_id"}, set(), "Cited statement line items; parsed mentions, not verified facts"),
    "synthesize": ({"query", "as_of"}, {"per_document", "expand"}, "Extractive multi-document digest with citations"),
    "watch-create": ({"query", "as_of"}, {"limit", "expand", "retrieval_mode", "latent_dimensions"},
                     "Saved research watch; checked only on explicit request"),
    "watch-history": ({"check_ids"}, set(), "Passage changes between saved watch checks"),
    "watch-check": ({"watch_id", "as_of"}, set(), "Explicit watch check against its saved baseline"),
    "investigate": ({"title", "questions", "as_of"}, {"director_objective_id"},
                    "Cited investigation report; extractive findings only"),
    "transcript": ({"document_id"}, {"nlp_profile"}, "Cited transcript structure; speaker labels and cue words, not interpretation"),
    "guidance-history": ({"document_id", "as_of"}, set(), "Management guidance revision history"),
    "guidance-change": ({"base_document_id", "revised_document_id", "as_of"}, set(),
                        "Cited annual guidance ranges in authored transcript revisions"),
    "compare": ({"base_document_id", "revised_document_id"}, set(),
                "Cited document comparison; text differences, not verified restatements"),
    "mention-diff": ({"base_document_id", "revised_document_id"}, {"nlp_profile"},
                     "Cited mention differences; parsed text, not verified restatements"),
    "dependency-stress": ({"path_record_id", "removed_mentions"}, set(),
                          "Cited dependency routes under a hypothetical node removal"),
    "dependency-changes": ({"base_record_id", "comparison_record_id"}, set(),
                           "Wording and route changes between two saved dependency studies"),
    "dependency-paths": ({"document_ids", "as_of", "focus", "direction", "max_hops"}, set(),
                         "Cited paths through unopposed supply declarations"),
    "supply-claims": ({"document_ids", "as_of"}, set(), "Cited supply relationship claims"),
    "entity-graph": ({"document_ids"}, {"nlp_profile"},
                     "Lexical entity co-mention graph; not issuer resolution or supply-chain truth"),
    "investigation-source-review": ({"record_id"}, set(), "Saved investigation source-grounding review; byte bindings, not truth"),
    "research-replay": ({"record_id"}, set(), "Saved financial research record replay"),
}


class FinancialIntelligenceWorkspace:
    def __init__(self, directory: Path):
        self.workspace = TerminalWorkspace(directory)
        self.corpus = FinancialCorpus(self.workspace._path("financial-intelligence"))
        self.director_ledger = ResearchLedger(self.workspace._path("research-org"))

    @staticmethod
    def _contract(data, *, state=State.AVAILABLE, as_of=None):
        return Contract.admit(state, data, source="gig-financial-document-research",
            classification=data.get("classification", "HISTORICAL") if data else "UNAVAILABLE",
            as_of=as_of, scope="workspace.financial-intelligence", readiness="RESEARCH_ONLY",
            evidence_state="HASH_VERIFIED_SOURCE_CITATIONS_NOT_FINANCIAL_ADVICE",
            error=public_error("DATA_UNAVAILABLE") if state == State.UNAVAILABLE else None)

    @staticmethod
    def _title(data):
        if data.get("retrieval_mode", "bm25") in {"latent", "hybrid"}:
            return "Cited financial-document corpus-local LSA research"
        if data.get("extract_facts", False):
            return "Cited financial-document lexical research and mention rules"
        return "Cited financial-document lexical research"

    def run(self, payload):
        if not isinstance(payload, dict) or not isinstance(payload.get("operation"), str):
            raise ValueError("explicit financial operation required")
        operation = payload["operation"]
        if operation in {"ingest-reference", "ingest-wti-reference"}:
            _fields(payload, {"operation"}, {"operation"})
            wti = operation == "ingest-wti-reference"
            metadata = self.corpus.admit(*(wti_document() if wti else treasury_document()))
            return self._contract({"title": "Admitted CFTC WTI positioning" if wti else "Admitted permitted Treasury document", "metadata": metadata,
                "classification": metadata["classification"], "document_id": metadata["document_id"],
                "monitoring_state": "NOT_RUNNING", "trading_approved": False}, as_of=metadata["known_at"])
        if operation == "admit-authored":
            _fields(payload, {"operation", "source_id", "title", "text", "license"},
                    {"operation", "source_id", "title", "text", "license"})
            metadata = self.corpus.admit_authored({k: v for k, v in payload.items() if k != "operation"})
            return self._contract({"title": "Admitted authored document; source authenticity unverified",
                "metadata": metadata, "classification": "SYNTHETIC", "document_id": metadata["document_id"],
                "trading_approved": False}, as_of=metadata["known_at"])
        if operation == "admit-scan":
            fields = {"operation", "source_id", "title", "png_base64", "license"}
            _fields(payload, fields, fields)
            try:
                document = ocr_document({k: v for k, v in payload.items() if k != "operation"})
            except FileNotFoundError:
                return self._contract(None, state=State.UNAVAILABLE)
            metadata = self.corpus.admit(*document)
            return self._contract({"title": "Indexed authored scan OCR", "metadata": metadata,
                "classification": metadata["classification"], "document_id": metadata["document_id"],
                "ocr_verified_by_human": False, "trading_approved": False}, as_of=metadata["known_at"])
        if operation == "admit-pdf":
            fields = {"operation", "source_id", "title", "pdf_base64", "license"}
            _fields(payload, fields, fields)
            metadata = self.corpus.admit(*pdf_document({k: v for k, v in payload.items() if k != "operation"}))
            return self._contract({"title": "Indexed authored PDF text layer", "metadata": metadata,
                "classification": metadata["classification"], "document_id": metadata["document_id"],
                "page_count": metadata["page_count"], "trading_approved": False}, as_of=metadata["known_at"])
        if operation == "admit-html":
            fields = {"operation", "source_id", "title", "html", "license"}
            _fields(payload, fields, fields)
            metadata = self.corpus.admit_html({k: v for k, v in payload.items() if k != "operation"})
            return self._contract({"title": "Admitted authored HTML document; source authenticity unverified",
                "metadata": metadata, "classification": "SYNTHETIC", "document_id": metadata["document_id"],
                "passage_count": len(metadata["passage_hashes"]), "trading_approved": False}, as_of=metadata["known_at"])
        if operation in RESEARCH:
            return self._research(operation, payload)
        if operation in {"search", "answer"}:
            _fields(payload, {"operation", "query", "as_of", "limit", "expand", "retrieval_mode", "latent_dimensions", "extract_facts", "nlp_profile"}, {"operation", "query", "as_of"})
            data = self.corpus.search(payload["query"], payload["as_of"], limit=payload.get("limit", 5),
                expand=payload.get("expand", False), answer=operation == "answer",
                retrieval_mode=payload.get("retrieval_mode", "bm25"), latent_dimensions=payload.get("latent_dimensions", 16),
                extract_facts=payload.get("extract_facts", False), nlp_profile=payload.get("nlp_profile", "v1"))
            if data is None:
                return self._contract(None, state=State.UNAVAILABLE, as_of=payload["as_of"])
            return self._contract({"title": self._title(data), **data}, as_of=data["as_of"])
        if operation == "verify-citation":
            _fields(payload, {"operation", "snapshot_id", "passage_id"}, {"operation", "snapshot_id", "passage_id"})
            try:
                data = verify_citation(self.corpus, payload["snapshot_id"], payload["passage_id"])
            except FileNotFoundError:
                return self._contract(None, state=State.UNAVAILABLE)
            return self._contract({"title": "Saved citation byte verification; financial truth UNKNOWN", **data}, as_of=data["as_of"])
        if operation == "replay":
            _fields(payload, {"operation", "snapshot_id"}, {"operation", "snapshot_id"})
            try:
                data = self.corpus.replay(payload["snapshot_id"])
            except FileNotFoundError:
                return self._contract(None, state=State.UNAVAILABLE)
            return self._contract({"title": self._title(data), **data}, as_of=data["as_of"])
        raise ValueError("unsupported financial research operation")


    def _research(self, operation, payload):
        required, optional, title = RESEARCH[operation]
        _fields(payload, {"operation", *required, *optional}, {"operation", *required})
        options = {k: payload[k] for k in optional if k in payload}
        try:
            if operation == "peer-comparison":
                from gig.financial_intelligence.companies import peer_comparison

                data = peer_comparison(self.corpus, payload["companies"], payload["period"], payload["as_of"])
            elif operation == "company-brief":
                from gig.financial_intelligence.companies import company_brief

                data = company_brief(self.corpus, payload["company"], payload["document_ids"], payload["as_of"], **options)
            elif operation == "statements":
                data = research.statements(self.corpus, payload["document_id"])
            elif operation == "xbrl-instance":
                from gig.financial_intelligence.xbrl import instance

                data = instance(self.corpus, payload["document_id"])
            elif operation == "xbrl-trailing-ratio":
                from gig.financial_intelligence.xbrl import trailing_ratio

                data = trailing_ratio(self.corpus, **{key: payload[key] for key in required})
            elif operation == "xbrl-trailing-flow":
                from gig.financial_intelligence.xbrl import trailing_flow

                data = trailing_flow(self.corpus, **{key: payload[key] for key in required})
            elif operation == "xbrl-quarter-check":
                from gig.financial_intelligence.xbrl import quarter_check

                data = quarter_check(self.corpus, payload["instance_id"], payload["prior_id"], payload["cumulative_id"],
                                     payload["concept"], payload["unit"], payload["as_of"])
            elif operation == "xbrl-balance-bridge":
                from gig.financial_intelligence.xbrl import balance_bridge

                data = balance_bridge(self.corpus, payload["instance_id"], payload["duration_id"], payload["balance"],
                                      payload["movements"], payload["unit"], payload["as_of"])
            elif operation == "xbrl-period-change":
                from gig.financial_intelligence.xbrl import compare_periods

                if "ratio" in options and not isinstance(options["ratio"], dict):
                    raise ValueError("an XBRL ratio selection object is required")
                data = compare_periods(self.corpus, payload["base_record_id"], payload["comparison_record_id"],
                                       payload["base_context_id"], payload["comparison_context_id"], payload["as_of"], **options)
            elif operation == "xbrl-compare":
                from gig.financial_intelligence.xbrl import compare_instances

                data = compare_instances(self.corpus, payload["base_record_id"], payload["comparison_record_id"])
            elif operation == "transcript":
                data = documents.transcript(self.corpus, payload["document_id"], profile=options.get("nlp_profile", "v1"))
            elif operation == "guidance-history":
                from gig.financial_intelligence.guidance import guidance_history

                data = guidance_history(self.corpus, payload["document_id"], payload["as_of"])
            elif operation == "guidance-change":
                from gig.financial_intelligence.guidance import guidance_changes

                data = guidance_changes(self.corpus, payload["base_document_id"], payload["revised_document_id"], payload["as_of"])
            elif operation == "compare":
                data = documents.compare(self.corpus, payload["base_document_id"], payload["revised_document_id"])
            elif operation == "mention-diff":
                data = documents.mention_diff(self.corpus, payload["base_document_id"], payload["revised_document_id"],
                                              profile=options.get("nlp_profile", "v1"))
            elif operation == "dependency-stress":
                from gig.financial_intelligence.relationships import dependency_stress

                data = dependency_stress(self.corpus, payload["path_record_id"], payload["removed_mentions"])
            elif operation == "dependency-changes":
                from gig.financial_intelligence.relationships import compare_dependencies

                data = compare_dependencies(self.corpus, payload["base_record_id"], payload["comparison_record_id"])
            elif operation == "dependency-paths":
                from gig.financial_intelligence.relationships import dependency_paths

                data = dependency_paths(self.corpus, payload["document_ids"], payload["as_of"], payload["focus"],
                                        payload["direction"], payload["max_hops"])
            elif operation == "supply-claims":
                from gig.financial_intelligence.relationships import supply_claims

                data = supply_claims(self.corpus, payload["document_ids"], payload["as_of"])
            elif operation == "entity-graph":
                data = documents.entity_graph(self.corpus, payload["document_ids"],
                                              profile=options.get("nlp_profile", "v1"))
            elif operation == "synthesize":
                data = research.multi_document_digest(self.corpus, payload["query"], payload["as_of"], **options)
            elif operation == "watch-create":
                data = research.watch_create(self.corpus, payload["query"], payload["as_of"], **options)
            elif operation == "watch-history":
                data = research.watch_history(self.corpus, payload["check_ids"])
            elif operation == "watch-check":
                data = research.watch_check(self.corpus, research.replay(self.corpus, payload["watch_id"]), payload["as_of"])
            elif operation == "investigation-source-review":
                data = research.review_investigation(self.corpus, payload["record_id"])
            elif operation == "investigate":
                binding = None
                if "director_objective_id" in options:
                    binding = approved_objective(self.director_ledger, options["director_objective_id"])
                    if binding is None:
                        raise ValueError("financial investigation requires a currently approved Director objective")
                data = research.investigate(self.corpus, payload["title"], payload["questions"], payload["as_of"],
                                            director_binding=binding)
            else:
                data = research.replay(self.corpus, payload["record_id"])
        except FileNotFoundError:
            return self._contract(None, state=State.UNAVAILABLE)
        if data is None:
            return self._contract(None, state=State.UNAVAILABLE, as_of=payload.get("as_of"))
        if operation != "research-replay":
            research.save(self.corpus, data)
        return self._contract({"title": title, **data}, as_of=data["as_of"])
