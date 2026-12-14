"""USD targets across actual snapshots of authored, simulated funded accounts."""
from datetime import timedelta
from decimal import localcontext
from fractions import Fraction

import pytest

from gig.service.funded_risk_workspace import FundedRiskWorkspace
from test_funded_accounting import NOW, funded_fill, reserve_request, seed_funded
from test_funded_risk import risk_request


def history(root, *, gap=False):
    book = seed_funded(root, "1000")
    book.run(reserve_request("stock", "A", quantity="1", limit_price="100", fee_budget="0"))
    book.run({"operation": "dispatch", "now": NOW.isoformat()})
    funded_fill(book, "stock", "fill", quantity="1", price="100", fee="0")
    ids = []
    for day in range(21):
        at = (NOW+timedelta(days=day + int(gap and day > 9))).isoformat()
        price = {5: "80", 6: "80.000000000001", 20: "80"}.get(day, "100")
        marks = {"A": {"price": price, "as_of": at}}
        snap = book.run({"operation": "mark", "now": at, "marks": marks, "max_age_seconds": 60})
        ids.append(snap.to_dict()["data"]["snapshot_id"])
    ws = FundedRiskWorkspace(root)
    risk = ws.run(risk_request([], now=at, marks=marks)).to_dict()["data"]
    return ws, {"report_id": risk["report_id"], "loss_target_usd": 20, "nav_horizon_days": 5}, ids


def test_exact_threshold_all_ties_recoveries_and_cutoff(tmp_path):
    ws, payload, ids = history(tmp_path)
    with localcontext() as ctx:
        ctx.prec = 4
        result = ws.screen_losses(payload).to_dict()
    data = result["data"]["nav_history"]
    assert data["target_hits"] == 2 and data["window_count"] == 16
    first, last = data["worst_periods"]
    assert first["from_snapshot_id"] == ids[0] and first["to_snapshot_id"] == ids[5]
    assert first["days_after_end_to_recovery"] == 2 and first["recovery_snapshot_id"] == ids[7]
    assert last["to_snapshot_id"] == ids[20] and last["recovery_state"] == "UNOBSERVED_BY_CUTOFF"
    assert last["days_after_end_to_recovery"] is None and last["recovery_snapshot_id"] is None
    near = data["windows"][1]
    assert not near["reaches_target"] and Fraction(near["loss_usd_fraction"]) < 20
    assert data["windows"][5]["recovery_state"] == "NO_ENDPOINT_LOSS"
    assert data["breach_probability"] is None and data["trading_approved"] is False
    assert data["overlap_possible"]
    day = ws.screen_losses({**payload, "nav_horizon_days": 1}).to_dict()
    assert day["provenance"]["model_identity"] != result["provenance"]["model_identity"]
    assert not day["data"]["nav_history"]["overlap_possible"]
    span = ws.screen_losses({**payload, "nav_horizon_days": 20}).to_dict()["data"]["nav_history"]
    assert span["window_count"] == span["target_hits"] == 1 and not span["overlap_possible"]
    now = (NOW + timedelta(days=21)).isoformat()
    ws.book.run({"operation": "mark", "now": now, "marks": {"A": {"price": "110", "as_of": now}},
                 "max_age_seconds": 60})
    assert FundedRiskWorkspace(tmp_path).screen_losses(payload).to_dict() == result


def test_gapped_history_never_supplies_a_zero_hit_count(tmp_path):
    ws, payload, _ = history(tmp_path, gap=True)
    data = ws.screen_losses(payload).to_dict()["data"]
    assert data["evaluated_scenarios"] == 2
    history_view = data["nav_history"]
    assert history_view["state"] == "UNAVAILABLE"
    assert history_view["reason"] == "IRREGULAR_HISTORY_OR_DIFFERENT_CAPITAL_BASE"
    assert history_view["target_hits"] is history_view["worst_loss_usd"] is history_view["windows"] is None


@pytest.mark.parametrize("days", [True, None, 1.5, 0, -1, 21, "5"])
def test_invalid_horizon_fails_before_loading_report(tmp_path, days):
    with pytest.raises(ValueError, match="horizon"):
        FundedRiskWorkspace(tmp_path).screen_losses({"report_id": "0"*64, "loss_target_usd": 1, "nav_horizon_days": days})
