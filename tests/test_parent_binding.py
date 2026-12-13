"""Director follow-ups are conditional on immutable negative evidence."""
import json
import sqlite3
from contextlib import closing
from unittest.mock import patch

import pytest

from gig.research_org import director, scheduler
from gig.research_org.ledger import ResearchLedger
from gig.research_org.treasury_experiment import run_treasury


@pytest.fixture
def planned(tmp_path):
    ledger = ResearchLedger(tmp_path)
    digest, report = run_treasury()
    ledger.append(digest, report, "fixture")
    director.approve(ledger, director.OBJECTIVE_ID)
    assert director.propose(ledger) == "added"
    assert director.admit_claim(ledger, director.FOLLOWUP_JOB["job_id"])
    return ledger


@pytest.mark.parametrize("sql", [
    "UPDATE runs SET config_hash='forged'",
    "UPDATE runs SET run_id='forged'",
    "UPDATE runs SET finished_at='2190-01-01T00:00:00+00:00'",
    "UPDATE runs SET finished_at='2020-01-01'",
    "DELETE FROM runs",
    "UPDATE director_investigations SET objective_id='unrelated'",
    "UPDATE director_investigations SET parent_hypothesis_id='unrelated'",
    "UPDATE director_investigations SET reason='{}'",
    "UPDATE director_investigations SET reason=json_remove(reason,'$.selection_identity')",
    "UPDATE director_investigations SET reason=json_remove(reason,'$.memory_evidence')",
    "UPDATE director_investigations SET reason=json_set(reason,'$.method_version',2)",
])
def test_changed_prerequisite_blocks_restarted_claim(planned, tmp_path, sql):
    with closing(sqlite3.connect(planned.path)) as db, db:
        db.execute(sql)
    assert not director.admit_claim(ResearchLedger(tmp_path), director.FOLLOWUP_JOB["job_id"])


def test_rehashed_still_negative_parent_must_reproduce_actual_fixture(planned):
    with closing(sqlite3.connect(planned.path)) as db, db:
        report = json.loads(db.execute("SELECT payload FROM runs").fetchone()[0])
        report["hits"] -= 1
        db.execute("UPDATE runs SET payload=?", (json.dumps(report),))
        db.execute("UPDATE director_investigations SET reason=json_set(reason,'$.memory_evidence[0].report_hash',?)",
                   (director._report_hash(report),))
    assert not director.admit_claim(planned, director.FOLLOWUP_JOB["job_id"])


@pytest.mark.parametrize("sql", [
    "UPDATE runs SET payload=json_set(payload,'$.hits',104) WHERE hypothesis_id=?",
    "UPDATE director_objectives SET state='REVOKED' WHERE objective_id=?",
    "UPDATE director_investigations SET reason='Original plaintext plan' WHERE parent_hypothesis_id=?",
])
def test_concurrent_edit_after_result_admission_rolls_back_child(tmp_path, sql):
    ledger = ResearchLedger(tmp_path)
    director.approve(ledger, director.OBJECTIVE_ID)
    for _ in range(3):
        scheduler.propose_candidate(ledger)
        assert scheduler.tick(ledger)["tick"]["action"] == "ran"
    assert director.propose(ledger) == "added"
    original = ledger.finish_claim

    def inject(*args, **kwargs):
        with closing(sqlite3.connect(ledger.path)) as db, db:
            key = director.OBJECTIVE_ID if "director_objectives" in sql else director.PARENT
            assert db.execute(sql, (key,)).rowcount == 1
        return original(*args, **kwargs)

    with patch.object(ledger, "finish_claim", side_effect=inject):
        assert scheduler.tick(ledger)["tick"]["action"] == "failed"
    reopened = ResearchLedger(tmp_path)
    assert reopened.count() == 3 and not reopened.find_hypothesis(director.FOLLOWUP_ID)
    assert reopened.jobs()[-1]["status"] == "FAILED"
