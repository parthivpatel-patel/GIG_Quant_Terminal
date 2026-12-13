"""Cash marks must not round across the declared risk limit."""
from decimal import localcontext

import pytest

from gig.execution.oms import OfflineOMS
from gig.service.funded_risk_workspace import FundedRiskWorkspace
from test_exact_liquidity import setup_book
from test_funded_accounting import NOW, reserve_request
from test_funded_risk import risk_request


def marked(root, price, *, held=True):
    book = setup_book(root, held=held)
    request = risk_request([], metadata={"A": {"sector": "Industry", "factors": {"beta": -.5}}},
                           metadata_source_identity="authored", metadata_available_at=NOW.isoformat())
    request["marks"]["A"]["price"] = price
    request["limits"].update(max_name_notional=100000, max_gross_notional=100000,
                             max_abs_delta_notional=100000, max_sector_gross_notional=100000,
                             max_abs_factor_exposure={"beta": 50000})
    book.run({"operation": "mark", "now": NOW.isoformat(), "marks": request["marks"], "max_age_seconds": 60})
    return book, request


@pytest.mark.parametrize("price,breach", [("99999.999999999999", False), ("100000", False),
                                          ("100000.000000000001", True)])
def test_gross_underlying_sector_and_factor_boundaries(tmp_path, price, breach):
    book, request = marked(tmp_path, price)
    with localcontext() as ctx:
        ctx.prec = 7
        result = FundedRiskWorkspace(tmp_path).run(request).to_dict()
    assert result["state"] == ("ERROR" if breach else "AVAILABLE")
    risk = FundedRiskWorkspace(tmp_path)
    key = result["provenance"]["model_identity"]
    document = risk.load(key)
    assert set(document["violations"]) == ({"max_name_notional", "max_gross_notional", "max_abs_delta_notional",
                                            "sector:Industry", "factor:beta"} if breach else set())
    assert risk.replay({"report_id": key}).to_dict() == result
    with OfflineOMS(book._path("oms.sqlite")) as oms:
        assert bool(oms.kill_switch) == breach


def test_unsent_candidate_never_passes_a_rounded_mark(tmp_path):
    book, request = marked(tmp_path, "100000.000000000001", held=False)
    assert FundedRiskWorkspace(tmp_path).run(request).to_dict()["state"] == "AVAILABLE"
    with pytest.raises(ValueError, match="model-risk budgets"):
        book.run(reserve_request("edge", "A", quantity="1", limit_price="100", fee_budget="0"))
    with OfflineOMS(book._path("oms.sqlite")) as oms:
        assert not oms.kill_switch
        assert not oms.connection.execute("SELECT 1 FROM orders").fetchone()
