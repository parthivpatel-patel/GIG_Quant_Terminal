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


@pytest.mark.parametrize(("side","expected"), [("buy", "3/2"), ("sell", "-3/2")])
def test_later_close_shortfall_over_whole_lots_and_sides(sample, side, expected):
    panel, outcome, book, limits = sample
    panel["request"] = dict(currency="USD", adjustment="RAW")
    outcome["rows"][0]["side"] = book["rows"][0]["side"] = side
    rows = panel["panel_rows"]
    rows[1].update(volume=1000, raw_close="5.10")
    rows[2].update(raw_close="4.90")
    rows[3].update(volume=10000, raw_close="6.00")
    review = assess_exits(*sample, delay_review=True)
    assert review["delay_review"]["shortfall_usd_fraction"] == expected
    delay = review["rows"][0]["delay"]
    assert delay["state"] == "COMPLETE" and delay["remaining_units"] == "0"
    assert [r["applied_units"] for r in delay["slices"]] == ["5", "5"]
    assert [r["decision"] for r in delay["slices"]] == [stamp(2), stamp(3)]
    assert not review["delay_review"]["execution_observed"] and not review["exit_price_verified"]
    assert "delay_review" not in assess_exits(*sample)


def test_partial_coverage_does_not_supply_whole_book_cost(sample):
    panel, outcome, book, limits = sample
    panel["request"] = dict(currency="USD", adjustment="RAW")
    rows = panel["panel_rows"]
    rows[2]["raw_close"] = "6"
    review = assess_exits(*sample, delay_review=True)
    delay = review["rows"][0]["delay"]
    assert delay["state"] == "PARTIAL" and delay["remaining_units"] == delay["covered_units"] == "5"
    assert delay["covered_shortfall_usd_fraction"] == "17/4"
    assert review["delay_review"]["shortfall_usd"] is delay["shortfall_usd"] is None
    rows[2]["volume"] = 0
    none = assess_exits(*sample, delay_review=True)["rows"][0]["delay"]
    assert none["covered_units"] == "0" and none["covered_shortfall_usd_fraction"] is None
    rows[2]["available_at"] = stamp(4)
    missing = assess_exits(*sample, delay_review=True)
    assert missing["rows"][0]["delay"]["state"] == "UNKNOWN"
    assert missing["delay_review"]["shortfall_usd"] is None


def test_no_shared_clock_or_adjusted_exit_proxy(sample):
    panel, _, _, _ = sample
    for currency, basis in (("EUR", "RAW"), ("USD", "SPLIT")):
        panel["request"] = dict(currency=currency, adjustment=basis)
        with pytest.raises(ValueError, match="raw USD"):
            assess_exits(*sample, delay_review=True)
    panel["request"] = dict(currency="USD", adjustment="RAW")
    rows = panel["panel_rows"]
    rows[1]["event_timestamp"] = stamp(2).replace("09:", "06:")
    rows[2]["event_timestamp"] = stamp(2).replace("09:", "08:")
    review = assess_exits(*sample, delay_review=True)
    assert review["rows"][0]["delay"]["reason"] == "OVERLAPPING_DECISION_CLOCKS"
    assert review["delay_review"]["shortfall_usd"] is None
