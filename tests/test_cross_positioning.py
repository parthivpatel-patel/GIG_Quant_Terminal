"""Cross-archive evidence, purged fit dates, independent scoring and explicit admission."""

from copy import deepcopy

import pytest

from gig.research_org import cross_positioning as study
from gig.research_org import director
from gig.research_org.ledger import ResearchLedger
from gig.research_org.service import ResearchWorker


def test_scores_rebuild_from_both_original_archives():
    key, report = study.run_cross_positioning()
    assert (key, report) == study.run_cross_positioning()
    assert [s["raw_sha256"] for s in report["dataset"]["sources"]] == [
        study.equity.RAW_SHA256, study.oil.RAW_SHA256
    ]
    assert report["dataset"]["sha256"] == study.readiness()["sha256"]
    assert report["historical_publication_time"] == report["revision_knowledge_time"] == "UNKNOWN"
    assert report["allocation_eligibility"] == "UNAVAILABLE" and report["total_return"] is None
    m = report["metrics"]
    assert m["model_mean_score"] == pytest.approx(0.2971036712481642)
    assert m["baseline_mean_score"] == pytest.approx(0.2791967837799776)
    assert m["bootstrap_interval_95"][0] < 0 < m["bootstrap_interval_95"][1]
    assert report["verdict"] == report["skeptic"]["verdict"] == "NEGATIVE"
    assert m["bonferroni_two_wti_tests_p"] == 1
    assert [f["training_pairs"] for f in m["folds"]] == [13, 25, 37]
    assert len(m["prediction_rows"]) == 36
    for row in m["prediction_rows"]:
        assert row["training_end"] < row["feature_date"] < row["target_date"]
    for field, value in (("brier", float("nan")), ("target_report_id", "0"),
                         ("training_end", ""), ("probability", 1.0), ("baseline_brier", -1)):
        corrupted = deepcopy(m["prediction_rows"])
        corrupted[12][field] = value
        assert not study.challenge(corrupted)


def test_terminal_report_changes_cannot_rewrite_forecasts():
    _, _, x, y = study._inputs()
    before = study._scores(x, y)
    for category in x[-1]["categories"]:
        category["net"] = x[-1]["open_interest"]
    assert study._scores(x, y) == before
    for category in y[-1]["categories"]:
        category["net"] = -y[-1]["open_interest"] if before[-1]["outcome_rise"] else y[-1]["open_interest"]
    after = study._scores(x, y)
    assert before[:-1] == after[:-1]
    assert before[-1]["outcome_rise"] != after[-1]["outcome_rise"]
    for field in ("matches", "probability", "baseline_probability", "driver_rise"):
        assert before[-1][field] == after[-1][field]


def test_unaligned_reports_are_unavailable(monkeypatch):
    manifest, rows = study.oil.load_energy_positions()
    rows[12]["report_date"] = rows[11]["report_date"]
    monkeypatch.setattr(study.oil, "load_energy_positions", lambda: (manifest, rows))
    assert study.readiness()["state"] == "UNAVAILABLE"
    with pytest.raises(ValueError, match="dates differ"):
        study.run_cross_positioning()


def test_distinct_approval_and_restart(tmp_path):
    ledger = ResearchLedger(tmp_path)
    worker = ResearchWorker(ledger)
    worker.start(0.05)
    worker.wait(20)
    assert not ledger.find_hypothesis(study.HYPOTHESIS)
    director.approve(ledger, study.OBJECTIVE)
    worker.resume(0.05)
    worker.wait(20)
    key, expected = study.run_cross_positioning()
    record = ledger.find(key)
    assert record["report"]["result_hash"] == expected["result_hash"]
    reopened = ResearchLedger(tmp_path)
    worker = ResearchWorker(reopened)
    worker.start(0.05)
    worker.wait(20)
    assert reopened.find(key) == record and reopened.count() == 4
