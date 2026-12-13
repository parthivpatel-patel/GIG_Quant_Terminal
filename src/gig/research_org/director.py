"""Durable approval and bounded, evidence-aware planning over finite templates.

No generated code, credentials, network acquisition or trading. One approval
permits at most one investigation at the registered dataset/method version.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from gig.research.experiment import config_hash
from gig.research_org.ledger import ResearchLedger, plan_snapshot
from gig.research_org.roles import ROLES
from gig.research_org.template_catalog import (
    TEMPLATES,
    ResearchTemplate,
    dataset_readiness,
    find_template,
    investigations,
    selection_identity,
)

# Public compatibility identifiers for the first approved Director objective.
OBJECTIVE_ID = TEMPLATES[0].objective_id
FOLLOWUP_ID = TEMPLATES[0].hypothesis_id
FOLLOWUP_JOB = TEMPLATES[0].job()
QUESTION = TEMPLATES[0].question
DATASET_ID = TEMPLATES[0].dataset_id
PARENT = TEMPLATES[0].parent


def approve(ledger: ResearchLedger, objective_id: str, *, revoked: bool = False) -> dict[str, Any]:
    template = find_template(objective_id)
    now = datetime.now(UTC).isoformat()
    with ledger._lock, closing(ledger._connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO director_objectives VALUES (?, ?, ?) ON CONFLICT(objective_id) "
            "DO UPDATE SET state=excluded.state, updated_at=excluded.updated_at",
            (objective_id, "REVOKED" if revoked else "APPROVED", now))
        if revoked:
            db.execute("UPDATE jobs SET status='CANCELLED',updated_at=? WHERE job_id=? AND status IN ('QUEUED','RUNNING')",
                       (now, template.job_id))
        db.execute("INSERT INTO audit(at,actor,action,detail) VALUES (?,?,?,?)",
                   (now, "director", "revoke" if revoked else "approve", objective_id))
    return status(ledger)


def approved_objective(ledger: ResearchLedger, objective_id: str) -> dict[str, str] | None:
    """Return a read-only approval reference for a registered, currently approved objective."""
    if not isinstance(objective_id, str):
        raise ValueError("registered Director objective identity required")
    find_template(objective_id)
    db = ledger._read()
    if db is None:
        return None
    try:
        try:
            row = db.execute(
                "SELECT state, updated_at FROM director_objectives WHERE objective_id=?",
                (objective_id,),
            ).fetchone()
        except sqlite3.OperationalError:
            return None
    finally:
        db.close()
    if row is None or row["state"] != "APPROVED":
        return None
    return {"objective_id": objective_id, "approved_at": row["updated_at"]}


def _rows(ledger: ResearchLedger) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    db = ledger._read()
    if db is None:
        return [], [], []
    try:
        try:
            objectives = [dict(row) for row in db.execute("SELECT * FROM director_objectives")]
            plans = [dict(row) for row in db.execute("SELECT * FROM director_investigations ORDER BY priority DESC, hypothesis_id")]
        except sqlite3.OperationalError:
            objectives, plans = [], []
        reports = [json.loads(row[0]) for row in db.execute("SELECT payload FROM runs ORDER BY finished_at, run_id")]
        return objectives, plans, reports
    finally:
        db.close()


def _dependency(template: ResearchTemplate, reports: list[dict[str, Any]]) -> tuple[str, str]:
    if template.parent is None:
        return "READY", "Admitted dataset and code-registered exploratory method; no parent result required."
    parent = next((r for r in reports if r["hypothesis_id"] == template.parent), None)
    if parent is None:
        return "WAITING_PARENT", "Waiting for the registered parent investigation."
    if parent.get("verdict") not in {"INCONCLUSIVE", "NEGATIVE"}:
        return "BLOCKED_PARENT", "The registered negative/inconclusive parent condition is not met."
    hits, pairs = parent.get("hits"), parent.get("pairs")
    if (isinstance(hits, bool) or isinstance(pairs, bool) or not isinstance(hits, int)
            or not isinstance(pairs, int) or not 0 <= hits < pairs / 2
            or parent.get("classification") != "HISTORICAL"):
        return "BLOCKED_PARENT", "The parent does not contain the registered negative directional evidence."
    return "READY", "Negative persistence evidence warrants a purged reversal challenge, not a profitability claim."


def _plan_detail(raw: str) -> dict[str, Any]:
    try:
        decoded = json.loads(raw)
        if isinstance(decoded, dict) and isinstance(decoded.get("reason"), str):
            return decoded
    except (TypeError, ValueError):
        pass
    return {"reason": raw, "selection_identity": None, "dataset_sha256": None}


def selection(template: ResearchTemplate, reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Transparent bounded research-memory ranking, never a performance optimizer.

    Novel datasets and registered falsification are prioritized. Repeated work
    on a dataset loses novelty; no p-value or profitable-result preference.
    Only saved reports are evidence; pending/running work does not count.
    """
    related = [r for r in reports if isinstance(r.get("dataset"), dict)
               and r["dataset"].get("id") == template.dataset_id]
    parent = next((r for r in reports if r.get("hypothesis_id") == template.parent), None)
    parts = {"base": template.priority, "unanswered_dataset": 20 if not related else 0,
             "negative_challenge": 15 if parent and _dependency(template, reports)[0] == "READY" else 0,
             "unresolved_review": -min(30, 10 * len(related)),
             "cost_penalty": -2 * template.estimated_cost_units}
    score = sum(parts.values())
    memory = [{"hypothesis_id": r["hypothesis_id"], "verdict": r.get("verdict", "UNKNOWN"),
               "report_hash": _report_hash(r)} for r in reports
              if r in related or r is parent]
    return {"selection_score": score, "selection_components": parts, "memory_evidence": memory,
            "selection_reason": "Declared importance + dataset novelty + registered falsification - repeated-dataset saturation - estimated compute. Saved outcomes are retained regardless of sign."}


def propose(ledger: ResearchLedger) -> str:
    """Checkpoint all eligible approved investigations, in declared priority order.

    Base priorities are declared; dataset novelty and reviewed parent evidence inform selection. Rejections, exhausted
    attempts, cancellation and data revision never silently generate another run.
    """
    objectives, _, reports = _rows(ledger)
    approved = {r["objective_id"] for r in objectives if r["state"] == "APPROVED"}
    if not approved:
        return "not-approved"
    added, outcomes = 0, []
    ranked = sorted(investigations(), key=lambda row: (-selection(row, reports)["selection_score"], row.objective_id))
    for template in ranked:
        if template.objective_id not in approved:
            continue
        if any(r["hypothesis_id"] == template.hypothesis_id for r in reports):
            outcomes.append("exhausted")
            continue
        dependency, reason = _dependency(template, reports)
        if dependency != "READY":
            outcomes.append("awaiting-parent" if dependency == "WAITING_PARENT" else "unsupported-parent")
            continue
        dataset = dataset_readiness(template.dataset_id)
        identity = selection_identity(template, dataset)
        if identity is None:
            outcomes.append("blocked-dataset")
            continue
        planned = {"reason": reason, "selection_identity": identity,
                   "dataset_sha256": dataset["sha256"], "method": template.method,
                   "method_version": template.method_version, **selection(template, reports)}
        now = datetime.now(UTC).isoformat()
        with ledger._lock, closing(ledger._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            approval = db.execute("SELECT state FROM director_objectives WHERE objective_id=?", (template.objective_id,)).fetchone()
            if approval is None or approval[0] != "APPROVED":
                outcomes.append("not-approved")
                continue
            if db.execute("SELECT 1 FROM runs WHERE hypothesis_id=?", (template.hypothesis_id,)).fetchone():
                outcomes.append("exhausted")
                continue
            cursor = db.execute(
                "INSERT OR IGNORE INTO director_investigations VALUES (?,?,?,?,?,?)",
                (template.hypothesis_id, template.objective_id, template.parent or "dataset:" + template.dataset_id,
                 template.priority, json.dumps(planned, sort_keys=True, allow_nan=False), now))
            if not cursor.rowcount:
                outcomes.append("already-planned")
                continue
            db.execute("INSERT OR IGNORE INTO jobs VALUES (?,?, 'QUEUED',0,NULL,?,?)",
                       (template.job_id, template.hypothesis_id, 1000 - planned["selection_score"], now))
            db.execute("INSERT INTO audit(at,actor,action,detail) VALUES (?,?,?,?)",
                       (now, "director", "automatic-followup" if template.parent else "approved-investigation",
                        template.hypothesis_id))
            added += 1
    if added:
        return "added"
    for outcome in ("already-planned", "awaiting-parent", "unsupported-parent", "blocked-dataset", "exhausted"):
        if outcome in outcomes:
            return outcome
    return "not-approved"


def _report_hash(report: dict[str, Any]) -> str:
    encoded = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def claim_evidence(ledger: ResearchLedger, job_id: str) -> tuple[tuple[str, ...], ...] | None:
    """Capture a validated snapshot before execution for comparison at commit."""
    template = next((row for row in investigations() if row.job_id == job_id), None)
    if template is None:
        from gig.research_org.backlog import APPROVED

        return () if any(seed["job_id"] == job_id for seed in APPROVED) else None
    db = ledger._read()
    if db is None:
        return None
    with closing(db):
        evidence = plan_snapshot(db, template.hypothesis_id)
    if len(evidence) != 1:
        return None
    objective, parent, raw, created, state, _, run_id, key, payload, finished = evidence[0]
    if (state != "APPROVED" or objective != template.objective_id
            or parent != (template.parent or "dataset:" + template.dataset_id)):
        return None
    dataset = dataset_readiness(template.dataset_id)
    current = selection_identity(template, dataset)
    detail = _plan_detail(raw)
    # Legacy Treasury plans used plain text only. A damaged JSON plan must
    # never be downgraded to that schema by deleting the selection key.
    legacy = (template.objective_id == OBJECTIVE_ID and bool(raw.strip())
              and not raw.lstrip().startswith(("{", "[")) and detail["reason"] == raw)
    if current is None or (not legacy and (
            detail.get("selection_identity") != current or detail.get("dataset_sha256") != dataset["sha256"]
            or detail.get("method") != template.method or type(detail.get("method_version")) is not int
            or detail["method_version"] != template.method_version)):
        return None
    if template.parent is None:
        return evidence if payload is None else None
    if not payload or not key or run_id != key or not finished or template.parent != PARENT:
        return None
    try:
        parent_time, plan_time = datetime.fromisoformat(finished), datetime.fromisoformat(created)
        if parent_time.tzinfo is None or plan_time.tzinfo is None or parent_time > plan_time:
            return None
        record = json.loads(payload)
        if (not isinstance(record, dict) or not _source_replay("treasury_yield", key, record)
                or _dependency(template, [record])[0] != "READY"):
            return None
        expected = [{"hypothesis_id": parent, "verdict": record["verdict"], "report_hash": _report_hash(record)}]
        return evidence if legacy or detail.get("memory_evidence") == expected else None
    except (TypeError, ValueError, RecursionError):
        return None


def admit_claim(ledger: ResearchLedger, job_id: str) -> bool:
    return claim_evidence(ledger, job_id) is not None


def _source_replay(runner: str, digest: str, report: dict[str, Any]) -> bool:
    """Replay one bounded local study outside the worker dispatch table.

    This checks provenance and reproducibility. The separate Skeptic remains
    responsible for the statistical challenge, including adverse outcomes.
    """
    from gig.research_org.energy_experiment import run_energy_direction
    from gig.research_org.equity_experiments import run_equity_range, run_equity_volume
    from gig.research_org.positioning_experiment import run_positioning
    from gig.research_org.template_catalog import run_boc_volatility, run_ecb_risk
    from gig.research_org.treasury_experiment import run_treasury
    from gig.research_org.treasury_followup import run_followup

    try:
        if runner == "cross_positioning":
            from gig.research_org.cross_positioning import verify_result

            return verify_result(digest, report)
        reference = {
            "treasury_yield": run_treasury, "treasury_reversal": run_followup,
            "ecb_risk": run_ecb_risk, "boc_volatility": run_boc_volatility,
            "equity_range": run_equity_range, "equity_volume": run_equity_volume,
            "emini_long_share": run_positioning, "wti_direction": run_energy_direction,
        }[runner]
        key, expected = reference()
        return digest == key and _report_hash(expected) == _report_hash(report)
    except (ImportError, OSError, ArithmeticError, TypeError, ValueError, LookupError, RuntimeError):
        return False


def _verified_report(template: ResearchTemplate, dataset: dict[str, Any], digest: str, report: dict[str, Any]) -> bool:
    """Bind both ledger identities to the completed, non-tradable registered study."""
    if not isinstance(report, dict):
        return False
    config = report.get("configuration")
    claimed = report.get("dataset")
    skeptic = report.get("skeptic")
    roles = report.get("role_outputs")
    if not (isinstance(config, dict) and isinstance(claimed, dict)
            and isinstance(skeptic, dict) and isinstance(roles, dict)):
        return False
    checks = skeptic.get("checks")
    role = roles.get("skeptic")
    if (not isinstance(checks, dict) or not checks or not all(value is True for value in checks.values())
            or not isinstance(role, dict) or role.get("state") != "COMPLETED"
            or skeptic.get("verdict") not in ("NEGATIVE", "INCONCLUSIVE")
            or report.get("verdict") != skeptic["verdict"]):
        return False
    if (any(type(report.get(k)) is not int or report[k] != 0 for k in ("orders_submitted", "models_promoted"))
            or any(report.get(k, False) is not False for k in (
                "trading_approved", "trading_authorized", "broker_connected", "point_in_time_backtest_eligible",
                "funded_allocation_eligible"))
            or report.get("economic_claim") != "NONE" or report.get("allocation_eligibility") != "UNAVAILABLE"
            or report.get("total_return") is not None or report.get("sharpe_after_cost") is not None):
        return False
    version = config.get("method_version", config.get("version"))
    source_key = "fixture_sha256" if template.runner in ("equity_volume", "equity_range", "ecb_risk", "boc_volatility") else (
        "sha256" if template.runner == "treasury_reversal" else "source_sha256")
    if (dataset.get("state") != "AVAILABLE" or not dataset.get("sha256")
            or claimed.get("id") != template.dataset_id or config.get("dataset") != template.dataset_id
            or claimed.get("sha256") != dataset["sha256"] or config.get(source_key) != dataset["sha256"]
            or report.get("classification") != dataset.get("classification", "HISTORICAL")
            or report.get("hypothesis_id") != template.hypothesis_id or config.get("hypothesis_id") != template.hypothesis_id
            or report.get("strategy") != template.module or type(version) is not int or version != template.method_version
            or type(report.get("experiment_version")) is not int or report["experiment_version"] != version):
        return False
    try:
        # The original Treasury report used default JSON separators. Preserve
        # existing digests without accepting multiple encodings per runner.
        separators = None if template.runner == "treasury_reversal" else (",", ":")
        body = {k: v for k, v in report.items() if k != "result_hash"}
        wire = json.dumps(body, sort_keys=True, separators=separators, allow_nan=False)
        valid = (digest == config_hash(config)
                and hashlib.sha256(wire.encode()).hexdigest() == report.get("result_hash")
                and json.dumps(role.get("output"), sort_keys=True) == json.dumps(skeptic, sort_keys=True))
        return valid and (dataset.get("classification") == "SYNTHETIC"
                          or _source_replay(template.runner, digest, report))
    except (TypeError, ValueError, OverflowError, RecursionError):
        return False


def admit_result(ledger: ResearchLedger, job_id: str, report: dict[str, Any], *, digest: str | None = None) -> bool:
    """A completed run must still match the approved source and safe output scope."""
    template = next((row for row in investigations() if row.job_id == job_id), None)
    if template is None:
        from gig.research_org.backlog import APPROVED

        seed = next((job for job in APPROVED if job["job_id"] == job_id), None)
        # Seed records predate Director approval. Keep their narrower scope.
        return bool(seed is not None and isinstance(report, dict)
                    and report.get("hypothesis_id") == seed["hypothesis_id"]
                    and (seed["runner"] != "treasury_yield"
                         or (digest is not None and _source_replay(seed["runner"], digest, report)))
                    and report.get("classification") == ("HISTORICAL" if seed["runner"] == "treasury_yield" else "SYNTHETIC")
                    and report.get("economic_claim") == "NONE"
                    and all(type(report.get(k, 0)) is int and report.get(k, 0) == 0
                            for k in ("models_promoted", "orders_submitted"))
                    and all(report.get(k, False) is False for k in (
                        "trading_approved", "trading_authorized", "broker_connected",
                        "point_in_time_backtest_eligible", "funded_allocation_eligible")))
    if digest is None:
        # Existing inspection callers pass only the saved report. Derive the
        # key and require the actual stored record rather than trusting input.
        if not isinstance(report, dict) or not isinstance(report.get("configuration"), dict):
            return False
        digest = config_hash(report["configuration"])
        saved = ledger.find(digest)
        if saved is None or saved["report"] != report:
            return False
    return admit_claim(ledger, job_id) and _verified_report(
        template, dataset_readiness(template.dataset_id), digest, report)


def _roles(reports: list[dict[str, Any]], planned: bool) -> list[dict[str, Any]]:
    roles = []
    for role in ROLES:
        rid = str(role["id"])
        completed = []
        for report in reports:
            outputs = report.get("role_outputs", {})
            output = outputs.get(rid) if isinstance(outputs, dict) else None
            if not output:
                continue
            detail = output.get("output") if isinstance(output, dict) else output
            if isinstance(detail, dict):
                detail = f"Independent reference checks: {detail.get('verdict', 'UNKNOWN')}. {len(detail.get('checks', {}))} checks."
            completed.append({"hypothesis_id": report["hypothesis_id"], "detail": str(detail),
                              "state": output.get("state", "COMPLETED") if isinstance(output, dict) else "COMPLETED"})
        state = "COMPLETED" if completed else "NOT_RUN"
        detail = completed[-1]["detail"] if completed else "No completed task for an approved investigation."
        if not completed and rid in {"microstructure", "options"}:
            state = "BLOCKED_NO_DATASET"
            detail = "No approved observed prints/quotes/options dataset; no experiment or liquidity claim."
        if rid == "orchestrator":
            state = "COMPLETED" if planned else "READY"
            detail = "Ranks registered approved investigations by declared priority, verifies dataset admission and dependencies, deduplicates durable identities, and pauses on exhausted work."
        roles.append({"id": rid, "name": role["name"], "status": state, "detail": detail,
                      "workflow_count": len(completed), "workflows": completed})
    return roles


def status(ledger: ResearchLedger) -> dict[str, Any]:
    objectives, plans, reports = _rows(ledger)
    approvals = {row["objective_id"]: row["state"] for row in objectives}
    jobs = {row["hypothesis_id"]: row for row in ledger.jobs()}
    report_by_id = {row["hypothesis_id"]: row for row in reports}
    plans_by_id = {row["hypothesis_id"]: row for row in plans}
    catalog = []
    datasets: dict[str, dict[str, Any]] = {}
    for template in investigations():
        if template.dataset_id not in datasets:
            datasets[template.dataset_id] = dataset_readiness(template.dataset_id)
        dataset = datasets[template.dataset_id]
        approval = approvals.get(template.objective_id, "NOT_APPROVED")
        complete = template.hypothesis_id in report_by_id
        dependency, reason = _dependency(template, reports)
        identity = selection_identity(template, dataset)
        plan = plans_by_id.get(template.hypothesis_id)
        if dataset["state"] != "AVAILABLE":
            dependency, reason = "BLOCKED_DATASET", dataset["reason"]
        elif plan is not None:
            recorded_identity = _plan_detail(plan["reason"]).get("selection_identity")
            if recorded_identity is not None and recorded_identity != identity:
                dependency, reason = "BLOCKED_DATASET_REVISION", "Dataset/method identity differs from the durable plan; a newly reviewed version is required."
        catalog.append({
            "objective_id": template.objective_id, "hypothesis_id": template.hypothesis_id,
            "question": template.question, "status": "COMPLETED" if complete else approval,
            "approval_state": approval, "dataset_id": template.dataset_id, "dataset": dataset,
            "dataset_state": dataset["state"], "method": template.method,
            "method_version": template.method_version, "priority": template.priority,
            "family": template.family, "estimated_cost_units": template.estimated_cost_units,
            **selection(template, reports),
            "parent_hypothesis_id": template.parent, "eligibility": dependency,
            "selection_identity": identity, "job_status": jobs.get(template.hypothesis_id, {}).get("status"),
            "reason": reason + " One registered investigation per objective; approval does not start compute.",
        })
    planned_investigations = []
    for plan in plans:
        report = report_by_id.get(plan["hypothesis_id"])
        planned_investigations.append({**plan, **_plan_detail(plan["reason"]),
                               "status": jobs.get(plan["hypothesis_id"], {}).get("status", "UNKNOWN"),
                               "report_hash": _report_hash(report) if report else None})
    return {
        "policy": "BOUNDED_APPROVED_TEMPLATES", "version": 3,
        "objectives": catalog, "datasets": list(datasets.values()),
        "investigations": planned_investigations,
        "memory": [{"hypothesis_id": r["hypothesis_id"], "verdict": r["verdict"],
                    "classification": r.get("classification", "UNKNOWN"),
                    "economic_claim": r.get("economic_claim", "UNKNOWN"),
                    "dataset": r.get("dataset"), "report_hash": _report_hash(r)} for r in reports],
        "roles": _roles(reports, bool(plans)),
        "selection_policy": "Memory-informed bounded ranking; explicit per-investigation approval, source/version gates and durable deduplication. Scores are checkpointed at planning; queued jobs are never silently reordered.",
        "template_count": len(investigations()), "max_followups_per_objective": 1,
        "max_investigations_per_objective": 1, "max_attempts_per_job": 3,
        "server_required": True, "code_generation": False, "network_acquisition": False,
        "brokerage_execution": "DISABLED", "models_promoted": 0,
    }
