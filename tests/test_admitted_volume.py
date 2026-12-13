"""One saved source window across sizing, modeled costs and participation."""
from decimal import Decimal
from fractions import Fraction

import pytest

import test_persisted_flow_http as flow
import test_screen_expiry_fence as screens
from gig.research.entry_capacity import VolumeWindow
from gig.service.calculator_journal import CalculatorJournalWorkspace
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.research_strategy import ResearchStrategyWorkspace
from test_persisted_data import fixture_bars


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    def build(zeros):
        bars = fixture_bars()
        for r in bars[-2 * zeros:]:
            r["volume"] = 0
        monkeypatch.setattr(flow, "fixture_bars", lambda: bars)
        ws, now, screen, params = screens.setup.__wrapped__(tmp_path)
        payload = dict(screen_id=screen["screen_id"], now=now.isoformat(), portfolio_notional="100000",
                       max_name_notional="20000", lot_size=1, max_age_seconds=params["max_age_seconds"])
        return ws, payload, PersistedDatasetWorkspace(tmp_path).load(screen["dataset_id"])
    return build


def test_observed_zeros_remain_in_all_three_immutable_windows(tmp_path, seeded):
    ws, request, dataset = seeded(2)
    sized = ws.size({**request, "adv_lookback_bars": 5, "max_adv_participation": ".1"}).to_dict()["data"]
    cost = ws.estimate_cost(dict(now=request["now"], size_id=sized["size_id"], adv_lookback_bars=5)).to_dict()["data"]
    for row in sized["rows"]:
        name = row["instrument_id"]
        recent = [r for r in dataset["panel_rows"] if r["instrument_id"] == name][-5:]
        expected = sum(Fraction(str(r["raw_close"])) * int(r["volume"]) for r in recent) / 5
        assert Fraction(row["adv_dollar"]) == expected
        assert Fraction(row["adv_cap"]) <= expected / 10
        estimate = next(r for r in cost["rows"] if r["instrument_id"] == name)
        assert estimate["adv_dollar"] == row["adv_dollar"]
        journal = CalculatorJournalWorkspace(tmp_path)
        calc = journal.run(dict(operation="from-size", kind="participation-schedule",
                                size_id=sized["size_id"], instrument_id=name, adv_lookback_bars=5,
                                inputs={"max_participation": .1})).to_dict()["data"]
        assert calc["source"]["volume_window"] == row["volume_window"] == estimate["volume_window"]
        assert row["volume_window"]["zero_volume_bars"] == 2
        assert calc["result"]["slices"][-2:] == [0, 0]
        assert not calc["trading_approved"]
        assert CalculatorJournalWorkspace(tmp_path).journal.replay(calc["record_id"])["result"] == calc["result"]
    assert ResearchStrategyWorkspace(tmp_path).load_cost(cost["cost_id"])["rows"] == cost["rows"]


def test_stopped_volume_is_distinct_from_an_incomplete_window(seeded):
    ws, request, dataset = seeded(5)
    raw = ws.size(request).to_dict()["data"]
    attempt = ws.size({**request, "adv_lookback_bars": 5, "max_adv_participation": ".1"}).to_dict()
    assert attempt["state"] == "UNAVAILABLE" and attempt["provenance"]["evidence_state"] == "ZERO_WINDOW_VOLUME"
    cost = dict(now=request["now"], size_id=raw["size_id"], adv_lookback_bars=5)
    assert ws.estimate_cost(cost).to_dict()["provenance"]["evidence_state"] == "ZERO_WINDOW_VOLUME"
    # A zero delta incurs no estimated costs even if there is no liquidity.
    equal = ws.estimate_cost({**cost, "previous_size_id": raw["size_id"]}).to_dict()
    assert Decimal(equal["data"]["metrics"]["total_estimated_cost"]) == 0
    missing = dataset["panel_rows"].pop(-4)
    assert VolumeWindow(dataset, request["now"], 5).measure(missing["instrument_id"]) is None


def test_volume_window_refuses_late_knowledge_duplicate_or_unbound_evidence(seeded):
    _, request, dataset = seeded(1)
    rows = dataset["panel_rows"]
    last = rows[-1]
    name = last["instrument_id"]
    for update in ({"available_at": "2031-02-20T00:00:00Z"}, {"volume": True},
                   {"source_sha256": "x"}, {"raw_close": "nan"}):
        rows[-1] = {**last, **update}
        assert VolumeWindow(dataset, request["now"], 5).measure(name) is None
    rows[-1] = last
    rows.append(last)
    with pytest.raises(ValueError, match="duplicate"):
        VolumeWindow(dataset, request["now"], 5)
