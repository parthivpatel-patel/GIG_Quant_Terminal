"""Risk admission, scenario matching and reserve costs use the same signed loss."""
from decimal import localcontext
from fractions import Fraction

import pytest

from gig.execution.oms import OfflineOMS
from gig.service.funded_risk_workspace import FundedRiskWorkspace
from test_exact_notionals import marked
from test_funded_accounting import reserve_request


@pytest.mark.parametrize("price", ["99999.999999999999", "100000", "100000.000000000001"])
def test_loss_target_and_mandate_on_opposite_sides_of_float_boundary(tmp_path, price):
    book, request = marked(tmp_path, price)
    for k in ("max_gross_notional", "max_name_notional", "max_abs_delta_notional", "max_sector_gross_notional"):
        request["limits"][k] = 1e6
    request["limits"]["max_abs_factor_exposure"]["beta"] = 1e6
    request["limits"]["max_scenario_loss"] = 10000
    risk = FundedRiskWorkspace(tmp_path)
    loss = Fraction(price)/10
    result = risk.run(request).to_dict()
    assert result["state"] == ("ERROR" if loss > 10000 else "AVAILABLE")
    key = result["provenance"]["model_identity"]
    query = dict(report_id=key, loss_target_usd=10000, attribute_scenario="down",
                 reverse_stress={"scenario": "down", "steps": 10})
    screen = risk.screen_losses(query).to_dict()["data"]
    assert screen["current_matches"] == screen["working_matches"] == int(loss >= 10000)
    assert screen["reverse_stress"]["first_held_fraction"] == (1 if loss >= 10000 else None)
    assert risk.load(key)["violations"] == (["max_scenario_loss"] if loss > 10000 else [])
    with localcontext() as ctx:
        ctx.prec = 4
        assert FundedRiskWorkspace(tmp_path).screen_losses(query).to_dict()["data"] == screen
    with OfflineOMS(book._path("oms.sqlite")) as oms:
        assert bool(oms.kill_switch) == (loss > 10000)


def test_candidate_concession_cannot_round_away(tmp_path):
    book, request = marked(tmp_path, "1000", held=False)
    request["scenarios"] = [dict(name="flat", spot_shocks={"A": 0., "B": 0.}, vol_shocks={}, elapsed_days=0)]
    request["limits"]["max_scenario_loss"] = .01
    assert FundedRiskWorkspace(tmp_path).run(request).to_dict()["state"] == "AVAILABLE"
    with pytest.raises(ValueError, match="model-risk budgets"):
        book.run(reserve_request("edge", "A", quantity="1", limit_price="1000.010000000001", fee_budget="0"))
    with OfflineOMS(book._path("oms.sqlite")) as oms:
        assert not oms.connection.execute("SELECT 1 FROM orders").fetchone()
        assert not oms.kill_switch
    book.run(reserve_request("equal", "A", quantity="1", limit_price="1000.01", fee_budget="0"))
    risk = FundedRiskWorkspace(tmp_path)
    saved = risk.run(request).to_dict()
    assert saved["state"] == "AVAILABLE"
    query = dict(report_id=saved["data"]["report_id"], loss_target_usd=.01, attribute_scenario="flat")
    screened = risk.screen_losses(query).to_dict()["data"]
    assert screened["working_matches"] == 1 and screened["attribution"]["totals"]["limit_cost"] == .01


def test_reverse_grid_uses_exact_fraction_of_declared_shock(tmp_path):
    _, request = marked(tmp_path, "100")
    ws = FundedRiskWorkspace(tmp_path)
    report_id = ws.run(request).to_dict()["data"]["report_id"]
    result = ws.screen_losses(dict(report_id=report_id, loss_target_usd=7,
                                    reverse_stress={"scenario": "down", "steps": 10})).to_dict()["data"]
    path = result["reverse_stress"]
    assert path["first_held_fraction"] == path["first_working_fraction"] == .7
    assert path["points"][7]["current_loss_usd"] == 7
