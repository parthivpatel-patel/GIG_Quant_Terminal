"""Held-out direction probability, independent scores and WTI study admission."""

from __future__ import annotations

from copy import deepcopy

from gig.data.energy_positioning import FIXTURE, load_energy_positions
from gig.research_org import director
from gig.research_org.energy_experiment import (
    DATASET,
    HYPOTHESIS,
    OBJECTIVE,
    _scores,
    challenge,
    run_energy_direction,
)
from gig.research_org.ledger import ResearchLedger
from gig.research_org.service import ResearchWorker


def test_negative_result_and_exact_reproduction():
    key, r = run_energy_direction()
    assert (key, r) == run_energy_direction()
    assert r["verdict"] == "NEGATIVE"
    m = r["metrics"]
    assert m["validation_weeks"] == 36
    assert m["model_mean_score"] > m["baseline_mean_score"]
    assert m["bootstrap_interval_95"][0] < 0 < m["bootstrap_interval_95"][1]
    assert all(r["skeptic"]["checks"].values())
    bad = deepcopy(m["prediction_rows"])
    bad[0]["feature_date"] = bad[0]["target_date"]
    bad[-1]["probability"] = 0.01
    checks = challenge(bad, FIXTURE.read_bytes())
    assert not checks["purged_report_clocks"] and not checks["independent_rational_scores"]
    assert not all(challenge(m["prediction_rows"], b"altered source").values())
    assert r["point_in_time_backtest_eligible"] is False and r["total_return"] is None


def test_last_observation_cannot_change_any_fitted_or_lagged_forecast():
    _, rows = load_energy_positions()
    original = _scores(rows)
    modified = deepcopy(rows)
    modified[-1]["categories"][2]["net"] = -modified[-1]["open_interest"]
    changed = _scores(modified)
    assert changed[:-1] == original[:-1]
    assert changed[-1]["outcome_rise"] != original[-1]["outcome_rise"]
    for key in ("probability", "baseline_probability", "training_end", "feature_date"):
        assert changed[-1][key] == original[-1][key]


def test_director_executes_only_after_approval_and_reopens_without_duplication(tmp_path):
    ledger = ResearchLedger(tmp_path)
    worker = ResearchWorker(ledger)
    worker.start(0.05)
    worker.wait(20)
    assert not ledger.find_hypothesis(HYPOTHESIS)
    objective = next(
        r for r in director.status(ledger)["objectives"] if r["objective_id"] == OBJECTIVE
    )
    assert objective["status"] == "NOT_APPROVED" and objective["dataset_id"] == DATASET
    director.approve(ledger, OBJECTIVE)
    worker.resume(0.05)
    worker.wait(20)
    digest, expected = run_energy_direction()
    record = ledger.find(digest)
    assert record is not None and record["report"]["result_hash"] == expected["result_hash"]
    restarted = ResearchLedger(tmp_path)
    again = ResearchWorker(restarted)
    again.start(0.05)
    again.wait(20)
    assert restarted.find(digest) == record
    assert restarted.count() == ledger.count() == 4
