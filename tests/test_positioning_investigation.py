"""CFTC positioning runs retain provenance, timing, original scores and approval."""
from __future__ import annotations

from copy import deepcopy
from fractions import Fraction
from unittest.mock import patch

import pytest

from gig.data import equity_positioning
from gig.research_org import director
from gig.research_org.ledger import ResearchLedger
from gig.research_org.positioning_experiment import (
    HYPOTHESIS_ID,
    OBJECTIVE_ID,
    challenge,
    evaluate,
    run_positioning,
)
from gig.research_org.scheduler import tick
from gig.research_org.template_catalog import dataset_readiness, find_template


def test_held_out_score_against_exact_rational_reference():
    config, report = run_positioning()
    assert (config, report) == run_positioning()
    _, rows = equity_positioning.load_equity_positions()
    metrics = report["metrics"]
    expected = [Fraction(next(c["long"] for c in row["categories"] if c["id"] == "asset_manager"),
                         row["open_interest"]) for row in rows]
    assert metrics["validation_weeks"] == len(metrics["prediction_rows"]) == 36
    assert metrics["prediction_rows"][0]["prediction"] == float(expected[15])
    assert metrics["prediction_rows"][0]["baseline_prediction"] == float(sorted(expected[:15])[7])
    assert metrics["model_mean_score"] == pytest.approx(.02147737446678111)
    assert metrics["baseline_mean_score"] == pytest.approx(.04155081640384302)
    assert metrics["bootstrap_interval_95"] == pytest.approx([-.02928454983637054, -.011473955854372025])
    assert metrics["mean_paired_loss_difference"] < 0
    assert report["verdict"] == "INCONCLUSIVE" and report["economic_claim"] == "NONE"
    assert all(report["skeptic"]["checks"].values()) and report["total_return"] is None
    assert report["revision_knowledge_time"] == report["historical_publication_time"] == "UNKNOWN"
    assert report["dataset"]["sha256"] == equity_positioning.RAW_SHA256
    assert report["dataset"]["metadata_sha256"] == equity_positioning.PROVENANCE_SHA256
    assert report["allocation_eligibility"] == "UNAVAILABLE" and not report["point_in_time_backtest_eligible"]


@pytest.mark.parametrize("field,value", [("actual", 0), ("prediction", True), ("model_score", 1),
                                          ("training_end", "2099-01-01"), ("report_id", "foreign")])
def test_skeptic_rejects_mutated_evidence(field, value):
    _, rows = equity_positioning.load_equity_positions()
    metrics = evaluate(rows)
    metrics["prediction_rows"][0][field] = value
    assert challenge(rows, metrics)["verdict"].startswith("REJECTED")


def test_purge_and_future_revisions_do_not_enter_earlier_forecasts():
    _, rows = equity_positioning.load_equity_positions()
    original = evaluate(rows)["prediction_rows"]
    revised = deepcopy(rows)
    for k in (15, 41):
        row = revised[k]
        next(c for c in row["categories"] if c["id"] == "asset_manager")["long"] = 1
    new = evaluate(revised)["prediction_rows"]
    assert new[0]["baseline_prediction"] == original[0]["baseline_prediction"]
    assert new[0]["prediction"] != original[0]["prediction"]
    assert new[1:12] == original[1:12]
    assert new[24]["prediction"] == original[24]["prediction"]
    assert all(r["training_end"] < r["feature_date"] < r["target_date"] for r in new)


@pytest.mark.parametrize("kind", ["missing", "market", "boolean", "zero_interest", "bad_count", "duplicate_category"])
def test_incomplete_or_invalid_observations_are_rejected(kind):
    _, rows = equity_positioning.load_equity_positions()
    if kind == "missing":
        del rows[4]
    elif kind == "market":
        rows[3]["report_id"] = "230124099741F"
    elif kind == "boolean":
        rows[3]["open_interest"] = True
    elif kind == "zero_interest":
        rows[3]["open_interest"] = 0
    else:
        category = next(c for c in rows[3]["categories"] if c["id"] == "asset_manager")
        if kind == "bad_count":
            category["long"] = rows[3]["open_interest"] + 1
        else:
            rows[3]["categories"].append(category)
    with pytest.raises(ValueError):
        evaluate(rows)


def test_approval_admission_ledger_deduplication_and_replay(tmp_path):
    original = ResearchLedger(tmp_path)
    template = find_template(OBJECTIVE_ID)
    assert director.propose(original) == "not-approved"
    with patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("unexpected provider call")):
        director.approve(original, OBJECTIVE_ID)
        assert director.propose(original) == "added"
        for _ in range(3):  # The two existing seed jobs retain their earlier queue positions.
            result = tick(original)
            if result["tick"]["job_id"] == template.job_id:
                break
        assert result["tick"]["job_id"] == template.job_id and result["tick"]["action"] == "ran"
        assert result["last"]["hypothesis_id"] == HYPOTHESIS_ID
        restarted = ResearchLedger(tmp_path)
        config, expected = run_positioning()
        assert restarted.find(config)["report"] == expected and restarted.find_hypothesis(HYPOTHESIS_ID)
        assert director.propose(restarted) == "exhausted"
        assert len([job for job in restarted.jobs() if job["job_id"] == template.job_id]) == 1


def test_rejected_fixture_cannot_enter_approved_queue(tmp_path):
    source = tmp_path / "altered-source"
    source.write_bytes(b"[]")
    ledger = ResearchLedger(tmp_path / "state")
    with patch.object(equity_positioning, "FIXTURE", source):
        director.approve(ledger, OBJECTIVE_ID)
        assert dataset_readiness(equity_positioning.DATASET_ID)["state"] == "UNAVAILABLE"
        assert director.propose(ledger) == "blocked-dataset"
        assert not ledger.jobs() and not ledger.count()
