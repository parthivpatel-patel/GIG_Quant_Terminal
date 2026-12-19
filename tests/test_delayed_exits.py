"""Counterfactual close proxies include the later turnover and exact elapsed carry."""
from fractions import Fraction

import pytest

from gig.research.delayed_exits import delayed_comparison
from gig.research.matched_costs import compare_paths
from gig.research.path_costs import path_costs
from gig.risk.exit_capacity import assess_exits


def at(day):
    return f"2026-12-{day:02}T00:00:00+00:00"


def study(carry=True):
    panel = {"dataset_id": "later", "request": {"currency": "USD", "adjustment": "RAW"},
             "diagnostics": {"event_grid_observations": 3, "decision_after_research_cutoff": 0},
             "panel_rows": [{"timestamp": at(day), "event_timestamp": at(day), "available_at": at(day),
                             "instrument_id": "A", "raw_close": str(price), "volume": str(volume),
                             "source_sha256": "a"*64, "universe_sha256": "b"*64}
                            for day, price, volume in [(2, 110, 9999), (3, 96, 40), (4, 90, 100)]]}
    outcomes, reviews = [], []
    for side in ("buy", "sell"):
        book = {"size_id": side, "dataset_id": "base", "request": {"lot_size": 1},
                "rows": [dict(instrument_id="A", side=side, reference_price="100", quantity="10")]}
        result = {"size_id": side, "dataset_id": "base", "schedule_id": side, "tick_id": side, "outcome_id": side,
                  "as_of": at(4), "decision_as_of": at(1), "input_classification": "SYNTHETIC",
                  "outcome_dataset_id": "later", "mark_method": "FROZEN_RAW_ENTRY_V2",
                  "return_basis": "SIGNED_FIXED_UNITS_FROM_ENTRY_CLOSE_EXCLUDING_COSTS", "barriers": {"horizon_bars": 1},
                  "rows": [dict(instrument_id="A", side=side, entry_mark="100", exit_mark="110",
                                last_observed_at=at(2), outcome="HORIZON", path_return=.1 if side=="buy" else -.1)]}
        rates = {"annual_long_funding_bps": 365, "annual_short_borrow_bps": 730} if carry else None
        result["cost_sensitivity"] = path_costs(book, result, [0, 100, 500], carry=rates)
        outcomes.append(result)
        reviews.append(assess_exits(panel, result, book, {"bars": 2, "participation_bps": 1000,
                                   "volume_retained_bps": 10000}, delay_review=True))
    return outcomes, {**compare_paths(*outcomes), "exit_capacity": reviews}


@pytest.mark.parametrize("carry", [False, True])
def test_reversal_after_sliced_exit_and_round_trip_charges(carry):
    results, basis = study(carry)
    view = delayed_comparison(results, basis)
    assert [s["best_after_delay"] for s in view["scenarios"]] == ["RIGHT", "RIGHT", "FLAT"]
    fee = Fraction(1924, 100)
    # Four units held two days plus six held three days at $100 per unit.
    charge = Fraction(26, 100) if carry else 0
    scenario = view["scenarios"][1]
    assert scenario["best_at_trigger"] == "LEFT" and scenario["ranking_changed"]
    assert Fraction(scenario["left_exact"]) == (-76-fee-charge)/1000
    assert Fraction(scenario["right_exact"]) == (76-fee-2*charge)/1000
    assert view["books"][0]["extra_carry_usd"] == (.16 if carry else None)
    assert not view["execution_observed"] and not view["trading_approved"]


def test_uncovered_book_and_tampered_cash_or_clocks():
    results, basis = study()
    second = basis["exit_capacity"][1]
    second["state"] = "BREACH"
    view = delayed_comparison(results, basis)
    assert view["state"] == "UNAVAILABLE" and view["scenarios"] == view["books"] == []
    second["state"] = "WITHIN_LIMIT"
    item = second["rows"][0]["delay"]["slices"][0]
    for key, replacement in [("decision", at(5)), ("known_at", at(4)), ("event_at", at(2)),
                             ("close", "80"), ("applied_units", "5")]:
        old, item[key] = item[key], replacement
        with pytest.raises(ValueError):
            delayed_comparison(results, basis)
        item[key] = old
