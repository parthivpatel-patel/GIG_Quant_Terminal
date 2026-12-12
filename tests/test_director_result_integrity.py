"""Allowlisted studies must bind their configuration, verdict, role evidence and non-trading boundary."""
import hashlib
import json
from copy import deepcopy
from unittest.mock import patch

from gig.research.experiment import config_hash
from gig.research_org import director, scheduler
from gig.research_org.cross_positioning import OBJECTIVE, run_cross_positioning
from gig.research_org.ledger import ResearchLedger
from gig.research_org.service import ResearchWorker
from gig.research_org.template_catalog import investigations


def test_every_real_template_validates_both_digests_and_rejects_metric_drift():
    for template in investigations():
        digest, report = scheduler.RUNNERS[template.runner]()
        source = director.dataset_readiness(template.dataset_id)
        assert director._verified_report(template, source, digest, report), template.runner
        assert not director._verified_report(template, source, "0" * 16, report)
        report["metrics"]["tampered"] = 1
        assert not director._verified_report(template, source, digest, report)


def test_rehash_cannot_override_research_scope_or_skeptic():
    template = next(t for t in investigations() if t.objective_id == OBJECTIVE)
    source = director.dataset_readiness(template.dataset_id)
    _, original = run_cross_positioning()
    for update in ({"orders_submitted": False}, {"models_promoted": 1}, {"experiment_version": True},
                   {"trading_approved": True}, {"verdict": "POSITIVE"}, {"strategy": "not-registered"},
                   {"point_in_time_backtest_eligible": True}, {"total_return": 0},
                   {"classification": "SYNTHETIC"}, {"allocation_eligibility": "AVAILABLE"},
                   {"skeptic": {"verdict": "NEGATIVE", "checks": {"test": 1}}}, {"role_outputs": {}},
                   {"configuration": {**original["configuration"], "source_sha256": "1" * 64}}):
        report = deepcopy(original)
        del report["result_hash"]
        report.update(update)
        report["result_hash"] = hashlib.sha256(json.dumps(report, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        assert not director._verified_report(template, source, config_hash(report["configuration"]), report), update
    report = deepcopy(original)
    report["metrics"]["corrupt"] = float("nan")
    assert not director._verified_report(template, source, config_hash(report["configuration"]), report)


def test_wrong_ledger_key_fails_once_and_does_not_poison_saved_memory(tmp_path):
    ledger = ResearchLedger(tmp_path)
    worker = ResearchWorker(ledger)
    worker.start(.05)
    worker.wait(20)
    assert ledger.count() == 3
    director.approve(ledger, OBJECTIVE)
    director.propose(ledger)
    key, report = run_cross_positioning()
    with patch.dict(scheduler.RUNNERS, {"cross_positioning": lambda: ("0"*16, report)}):
        result = scheduler.tick(ledger)
    assert result["tick"]["action"] == "failed"
    reopened = ResearchLedger(tmp_path)
    assert reopened.count() == 3 and reopened.find(key) is None and reopened.find("0"*16) is None
    job = reopened.jobs()[-1]
    assert job["status"] == "FAILED" and job["attempts"] == 1


def test_conflicting_results_never_replace_an_earlier_negative_finding(tmp_path):
    import pytest

    from gig.research_org.ledger import ResultConflict

    ledger = ResearchLedger(tmp_path)
    key, report = run_cross_positioning()
    assert ledger.record_cycle(key, report) == (report, False)
    assert ResearchLedger(tmp_path).record_cycle(key, report) == (report, True)
    snapshot = ledger.status()
    for change in ({"verdict": "POSITIVE"}, {"orders_submitted": False}, {"hypothesis_id": "other"}):
        with pytest.raises(ResultConflict):
            ledger.record_cycle(key, {**report, **change})
    assert ResearchLedger(tmp_path).status() == snapshot
