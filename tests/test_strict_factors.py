"""A missing decision or name must not slide the momentum window backwards."""
from unittest.mock import patch

import pandas as pd
import pytest

import test_persisted_flow_http as flow
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.research_screen import ResearchScreenWorkspace
from test_persisted_data import fixture_bars


def setup(root, bars):
    with patch.object(flow, "fixture_bars", return_value=bars):
        request = flow.seed_flow(root)
    dataset = PersistedDatasetWorkspace(root).build(request).to_dict()["data"]
    return ResearchScreenWorkspace(root), {"dataset_id": dataset["dataset_id"], "mode": "momentum",
                                           "now": request["as_of"], "momentum_lookback": 10}


@pytest.mark.parametrize("index", [-2, -8, -20])
def test_no_ranking_through_unknown_or_delayed_returns(tmp_path, index):
    bars = fixture_bars()
    bars.pop(index)
    ws, query = setup(tmp_path, bars)
    result = ws.discover(query).to_dict()
    assert result["state"] == "UNKNOWN" and result["data"] is None
    assert not ws._path("screens.sqlite").exists()
    assert not ws.signals._path("signals.sqlite").exists()


def test_no_future_dataset_or_boolean_weights(tmp_path):
    ws, query = setup(tmp_path, fixture_bars())
    too_early = (pd.Timestamp(query["now"]) - pd.Timedelta(1, unit="ns")).isoformat()
    assert ws.discover({**query, "now": too_early}).to_dict()["state"] == "UNKNOWN"
    for change in ({"momentum_weight": True, "reversion_weight": False}, {"momentum_weight": float("nan")}):
        with pytest.raises(ValueError):
            ws.discover({**query, "mode": "blend", **change})


def test_old_gaps_outside_lookback_do_not_shift_later_rankings(tmp_path):
    bars = fixture_bars()
    bars.pop(9)
    ws, query = setup(tmp_path, bars)
    saved = ws.discover(query).to_dict()["data"]
    full, other = setup(tmp_path/"clean", fixture_bars())
    reference = full.discover(other).to_dict()["data"]
    assert saved["rows"] == reference["rows"]
    assert ws.load(saved["screen_id"])["rows"] == saved["rows"]


def test_entirely_unobserved_member_cannot_disappear_from_screen(tmp_path, monkeypatch):
    import test_persisted_data as fixtures

    missing = {"instrument_id": "US:XYZ", "symbol": "XYZ", "calendar": "XNYS", "currency": "USD"}
    bars = fixture_bars()
    monkeypatch.setattr(fixtures, "INSTRUMENTS", [*fixtures.INSTRUMENTS, missing])
    ws, query = setup(tmp_path, bars)
    panel = PersistedDatasetWorkspace(tmp_path).load(query["dataset_id"])
    assert panel["diagnostics"]["missing_or_late_current_bars"] == 80
    assert ws.discover(query).to_dict()["state"] == "UNKNOWN"


def test_single_nanosecond_and_disagreeing_membership_fail_closed(tmp_path):
    from gig.research.factor_screen import FactorWindowUnavailable, return_panel

    ws, query = setup(tmp_path, fixture_bars())
    rows = PersistedDatasetWorkspace(tmp_path).load(query["dataset_id"])["panel_rows"]
    last = rows[-1]
    late = (pd.Timestamp(last["timestamp"]) + pd.Timedelta(1, unit="ns")).isoformat()
    for update in ({"available_at": late}, {"universe_sha256": "0"*64}, {"return_1": None}):
        with pytest.raises(FactorWindowUnavailable):
            return_panel([*rows[:-1], {**last, **update}], now=query["now"], required=10)
