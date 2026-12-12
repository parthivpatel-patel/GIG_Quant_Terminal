"""Fixed-unit exit decisions survive revisions to the denominator of a later return."""
from decimal import Decimal, localcontext

import pandas as pd
import pytest

from gig.data.validated import PointInTimeStore, admit_bars
from gig.research.exit_paths import close_path
from gig.research.path_costs import path_costs
from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.research_strategy import ResearchStrategyWorkspace
from test_persisted_flow_http import seed_flow


def _path(side, closes, steps, raw=True):
    dates = pd.date_range("2026-01-01", periods=len(steps), tz="UTC")
    row = {"instrument_id": "US:A", "side": side, "reference_price": "100", "price_asof": "2025-12-31T00:00:00Z"}
    with localcontext() as ctx:
        ctx.prec = 3
        return close_path(row, pd.Series(steps, index=dates), pd.Series(closes, index=dates),
                          raw=raw, horizon=len(steps), stop=Decimal(".10"), take=Decimal(".10"))


@pytest.mark.parametrize("side,mark,outcome", [
    ("buy", 90, "STOP_LOSS"), ("sell", 90, "TAKE_PROFIT"),
    ("buy", 110, "TAKE_PROFIT"), ("sell", 110, "STOP_LOSS"),
    ("buy", 90.000000001, "HORIZON"), ("sell", 109.999999999, "HORIZON"),
])
def test_exact_first_touch_even_when_later_report_rebases_the_previous_bar(side, mark, outcome):
    result = _path(side, [105, mark], [.05, .00001])
    assert result["outcome"] == outcome
    assert result["bars_observed"] == 2
    assert result["best_close_return"] == max(0, .05 if side == "buy" else -.05, result["path_return"])
    assert result["worst_close_return"] == min(0, .05 if side == "buy" else -.05, result["path_return"])


def test_adjustments_keep_return_chain_gaps_and_stop_at_first_touch():
    adjusted = _path("buy", [50, 55, 1], [0, .1, -.99], raw=False)
    assert adjusted["outcome"] == "TAKE_PROFIT" and adjusted["hit_bar"] == 2
    assert adjusted["exit_mark"] is None and adjusted["worst_close_return"] == 0
    incomplete = _path("sell", [101, 102, 150], [.01, None, .5])
    assert incomplete["outcome"] == "PARTIAL_PATH" and incomplete["bars_observed"] == 1
    assert incomplete["path_return"] == -.01


def test_persisted_late_entry_correction_does_not_rewrite_exits_or_two_sided_costs(tmp_path):
    request = seed_flow(tmp_path)
    stamp = pd.Timestamp(request["as_of"]) - pd.Timedelta(days=8)
    now = stamp.isoformat()
    panels = PersistedDatasetWorkspace(tmp_path)
    initial = panels.build({**request, "end": now, "as_of": now}).to_dict()["data"]
    final = panels.build(request).to_dict()["data"]
    ws = ResearchStrategyWorkspace(tmp_path)
    screen = ws.screens.discover({"dataset_id": initial["dataset_id"], "now": now, "mode": "momentum",
                                  "momentum_lookback": 10, "buy_threshold": 0, "sell_threshold": -.00001}).to_dict()["data"]
    book = ws.size({"screen_id": screen["screen_id"], "now": now, "lot_size": 1,
                    "portfolio_notional": "100000", "max_name_notional": "8000"}).to_dict()["data"]
    args = {"size_id": book["size_id"], "horizon_bars": 3, "now": request["as_of"],
            "take_profit_pct": ".10", "stop_loss_pct": ".10"}
    before = ws.exit_eval({**args, "outcome_dataset_id": final["dataset_id"]}).to_dict()["data"]
    symbol = book["rows"][0]["instrument_id"]
    correction = {"instrument_id": symbol, "open": 500., "high": 500., "low": 500., "close": 500.,
                  "volume": 1111, "timestamp": now, "available_at": (stamp + pd.Timedelta(hours=1)).isoformat()}
    PointInTimeStore(tmp_path / "bars.sqlite").ingest(admit_bars([correction], source=request["source"],
        classification="SYNTHETIC", corporate_action_policy="RAW", currency="USD"))
    updated = panels.build(request).to_dict()["data"]
    assert updated["dataset_id"] != final["dataset_id"]
    first = next(r for r in panels.load(updated["dataset_id"])["panel_rows"]
                 if r["instrument_id"] == symbol and pd.Timestamp(r["timestamp"]) > stamp)
    assert first["return_1"] < -.5
    restarted = ResearchStrategyWorkspace(tmp_path)
    after = restarted.exit_eval({**args, "outcome_dataset_id": updated["dataset_id"]}).to_dict()["data"]
    assert after["rows"] == before["rows"] and after["exit_eval_id"] != before["exit_eval_id"]
    assert all(row["outcome"] == "HORIZON" for row in after["rows"])
    assert path_costs(book, before, [0, 10]) == path_costs(book, after, [0, 10])
    assert restarted.replay_exit_eval({"exit_eval_id": before["exit_eval_id"]}).to_dict()["data"] == before
    params = {"size_id": book["size_id"], "now": request["as_of"], "n_factors": 1,
              "min_obs": 40, "lookback": 40, "horizon_bars": 3}
    left, right = [restarted.factor_attribution({
        **params, "outcome_dataset_id": panel["dataset_id"]
    }).to_dict()["data"] for panel in (final, updated)]
    assert left["path"] == right["path"] and len(right["path"]) == 3
    gross = Decimal(path_costs(book, after, [0])["gross_change"])
    totals = right["metrics"]
    assert totals["cumulative_total"] == pytest.approx(float(gross / Decimal("100000")), abs=1e-14)
    assert totals["cumulative_systematic"] + totals["cumulative_specific"] == pytest.approx(totals["cumulative_total"])
    for row in book["rows"]:
        signed = Decimal(row["quantity"]) * Decimal(row["reference_price"]) * (1 if row["side"] == "buy" else -1)
        assert right["weights"][row["instrument_id"]] == float(signed / Decimal("100000"))
    assert restarted.replay_factor_attribution({"attribution_id": right["attribution_id"]}).to_dict()["data"] == right


@pytest.mark.parametrize("field,value", [
    ("horizon_bars", True), ("n_factors", 1.8), ("min_obs", "40"),
    ("lookback", 45.5), ("shrinkage", False), ("annualization", 252.5),
])
def test_attribution_rejects_coerced_parameters_before_access(tmp_path, field, value):
    with pytest.raises(ValueError, match=field):
        ResearchStrategyWorkspace(tmp_path).factor_attribution({
            "size_id": "0" * 64, "horizon_bars": 3, "now": "2026-01-01T00:00:00Z", field: value,
        })
