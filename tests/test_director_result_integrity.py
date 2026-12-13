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


def test_regenerated_hash_does_not_attest_false_scores_or_forged_configuration():
    template = next(t for t in investigations() if t.objective_id == OBJECTIVE)
    source = director.dataset_readiness(template.dataset_id)
    _, original = run_cross_positioning()
    for path, value in [
            (("metrics", "model_mean_score"), 0.), (("configuration", "purge_weeks"), 0),
            (("metrics", "bootstrap_interval_95"), [0., 0.]),
            (("metrics", "prediction_rows", 0, "matches"), True),
            (("metrics", "prediction_rows", 0, "outcome_rise"), 2),
            (("metrics", "prediction_rows", 0, "probability"), None),
            (("metrics", "prediction_rows", 0, "brier"), 0.),
            (("dataset", "sources", 0, "attribution"), "unverified")]:
        report = deepcopy(original)
        del report["result_hash"]
        target = report
        for part in path[:-1]:
            target = target[part]
        target[path[-1]] = value
        report["result_hash"] = hashlib.sha256(json.dumps(report, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        assert not director._verified_report(template, source, config_hash(report["configuration"]), report), path


def test_claim_is_bound_before_runner_and_again_inside_the_commit(tmp_path):
    import sqlite3

    import pytest

    from gig.research_org.backlog import SEED
    from gig.research_org.ledger import ResultConflict

    first, other = SEED
    ledger = ResearchLedger(tmp_path)
    ledger.ensure_job({**first, "hypothesis_id": other["hypothesis_id"]})
    with patch.dict(scheduler.RUNNERS, {"lagged_sign": lambda: pytest.fail("misbound claim ran")}):
        assert scheduler.tick(ledger)["tick"]["action"] == "failed"
    assert not ledger.count()
    fresh = ResearchLedger(tmp_path/"second")
    assert fresh.acquire_lease("reader", 30)
    claim = fresh.recover_and_claim(SEED, lease_owner="reader")
    key, report = scheduler.RUNNERS["lagged_sign"]()
    with sqlite3.connect(fresh.path) as db:
        db.execute("UPDATE jobs SET hypothesis_id=? WHERE job_id=?", (other["hypothesis_id"], first["job_id"]))
    with pytest.raises(ResultConflict, match="hypothesis"):
        fresh.finish_claim(claim["job_id"], key, report, actor=first["runner"],
                           lease_owner="reader", attempt=claim["attempts"])
    assert fresh.count() == 0 and fresh.jobs()[0]["status"] == "RUNNING"


def test_seed_scope_never_accepts_trade_authority_or_relabeling(tmp_path):
    from gig.research_org.backlog import APPROVED

    ledger = ResearchLedger(tmp_path)
    for job in APPROVED:
        digest, report = scheduler.RUNNERS[job["runner"]]()
        assert director.admit_result(ledger, job["job_id"], report, digest=digest)
        for change in ({"orders_submitted": True}, {"models_promoted": 1}, {"trading_authorized": True},
                       {"classification": "REAL"}, {"hypothesis_id": "wrong"}, {"economic_claim": "PROFIT"}):
            assert not director.admit_result(ledger, job["job_id"], {**report, **change}, digest=digest)
        assert not director.admit_result(ledger, "unregistered", report, digest=digest)


def test_rehashed_historical_scores_must_replay_from_each_local_source():
    for template in investigations():
        key, report = scheduler.RUNNERS[template.runner]()
        source = director.dataset_readiness(template.dataset_id)
        assert director._verified_report(template, source, key, json.loads(json.dumps(report)))
        report["metrics"]["hits" if template.runner == "treasury_reversal" else "model_mean_score"] = 99
        del report["result_hash"]
        separators = None if template.runner == "treasury_reversal" else (",", ":")
        report["result_hash"] = hashlib.sha256(json.dumps(report, sort_keys=True, separators=separators).encode()).hexdigest()
        with patch.dict(scheduler.RUNNERS, {template.runner: lambda pair=(key, report): pair}):
            assert not director._verified_report(template, source, key, report), template.runner


def test_provenance_rewrite_or_source_loss_cannot_replace_observed_result(tmp_path):
    from gig.research_org.backlog import CANDIDATE

    ledger = ResearchLedger(tmp_path)
    key, report = scheduler.RUNNERS["treasury_yield"]()
    report["hits"] -= 1
    assert not director.admit_result(ledger, CANDIDATE["job_id"], report, digest=key)
    template = next(t for t in investigations() if t.runner == "wti_direction")
    key, report = scheduler.RUNNERS[template.runner]()
    source = director.dataset_readiness(template.dataset_id)
    with patch("gig.research_org.energy_experiment.run_energy_direction", side_effect=OSError):
        assert not director._verified_report(template, source, key, report)
    report["dataset"]["publication_time"] = "2023-01-01"
    del report["result_hash"]
    report["result_hash"] = director._report_hash(report)
    assert not director._verified_report(template, source, key, report)
