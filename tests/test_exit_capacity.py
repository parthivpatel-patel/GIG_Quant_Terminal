"""A close that triggers a decision cannot supply its own exit volume."""

import pytest

from gig.risk.exit_capacity import assess_exits, exit_limits


def stamp(day):
    return f"2026-03-{day:02}T09:00:00+00:00"


@pytest.fixture
def sample():
    rows = [{"instrument_id": "ABC", "timestamp": stamp(i), "event_timestamp": stamp(i),
             "available_at": stamp(i), "raw_close": "5.15", "source_sha256": "a"*64,
             "universe_sha256": "b"*64, "volume": str(v)} for i, v in enumerate([999999, 999, 1001, 0, 999999], 1)]
    panel = {"dataset_id": "later", "panel_rows": rows,
             "diagnostics": {"event_grid_observations": 5, "decision_after_research_cutoff": 0}}
    outcome = {"outcome_id": "saved", "as_of": stamp(5), "outcome_dataset_id": "later", "size_id": "book",
               "mark_method": "FROZEN_RAW_ENTRY_V2", "rows": [{"instrument_id": "ABC", "side": "sell",
               "last_observed_at": stamp(1), "exit_mark": "5.15", "outcome": "STOP_LOSS"}]}
    book = {"size_id": "book", "request": {"lot_size": 5},
            "rows": [{"instrument_id": "ABC", "quantity": "10", "side": "sell"}]}
    return panel, outcome, book, {"bars": 3, "volume_retained_bps": 5000, "participation_bps": 100}


def test_floor_each_bar_and_never_count_trigger_or_volume_after_window(sample):
    result = assess_exits(*sample)
    assert result["state"] == "BREACH"
    row = result["rows"][0]
    assert row["supported_units"] == "5" and row["tested_bars"] == 3
    sample[0]["panel_rows"][0]["volume"] = "0"
    sample[0]["panel_rows"][-1]["volume"] = "1"
    assert assess_exits(*sample) == result
    sample[0]["panel_rows"][1]["volume"] = "1000"
    passed = assess_exits(*sample)
    assert passed["state"] == "WITHIN_LIMIT" and passed["rows"][0]["first_sufficient_bar"] == 2
    assert passed["rows"][0]["bars_sha256"] != row["bars_sha256"]
    assert not any(passed[k] for k in ("exit_price_verified", "executable_liquidity_observed", "trading_approved"))


@pytest.mark.parametrize("change", [{"volume": None}, {"available_at": stamp(4)}, {"event_timestamp": stamp(1)},
                                    {"instrument_id": "OTHER"}, {"source_sha256": "invalid"}])
def test_unknown_bar_never_backfills_from_large_later_volume(sample, change):
    sample[0]["panel_rows"][2].update(change)
    result = assess_exits(*sample)
    assert result["state"] == "UNKNOWN" and result["rows"][0]["supported_units"] is None


def test_gap_even_in_whole_grid_or_partial_close_withholds_result(sample):
    rows = sample[0]["panel_rows"]
    gap = rows.pop(1)
    assert assess_exits(*sample)["state"] == "UNKNOWN"
    rows.insert(1, gap)
    sample[1]["rows"][0]["outcome"] = "PARTIAL_PATH"
    assert assess_exits(*sample)["rows"][0]["trigger"] is None


def test_malformed_or_ambiguous_evidence_rejected(sample):
    for key, value in (("bars", True), ("bars", 21), ("volume_retained_bps", 10001), ("participation_bps", 0)):
        with pytest.raises(ValueError):
            exit_limits({**sample[3], key: value})
    sample[0]["panel_rows"].append(sample[0]["panel_rows"][0])
    with pytest.raises(ValueError, match="duplicate"):
        assess_exits(*sample)
