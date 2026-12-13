"""Read-only reporting on two pinned snapshots and one admitted FX vintage."""
from fractions import Fraction

import pytest

from gig.service.funded_workspace import FundedWorkspace
from gig.service.observed_workspace import ObservedWorkspace
from test_funded_accounting import EXPIRY, NOW, seed_funded


def setup_period(root, csv="Date,USD,GBP\n2026-11-02,1.25,0.70\n2026-11-03,1.00,0.80\n"):
    book = seed_funded(root)
    start, end = [book.run({"operation": "state", "now": at.isoformat()}).to_dict()["data"]["snapshot_id"]
                  for at in (NOW, EXPIRY)]
    ref = ObservedWorkspace(root).run({"operation": "admit", "provider": "ECB_REFERENCE_FX",
        "currencies": ["USD", "GBP"], "start": "2026-11-02", "end": "2026-11-03",
        "acquired_at": "2026-11-03T18:00:00Z", "csv_text": csv}).to_dict()["data"]
    return {"operation": "period-translation", "opening_snapshot_id": start, "closing_snapshot_id": end,
            "reference_id": ref["snapshot_id"], "currency": "EUR", "now": ref["acquired_at"]}


def test_reporting_is_read_only_and_replays(tmp_path):
    request = setup_period(tmp_path)
    def run(**changes):
        return FundedWorkspace(tmp_path).run({**request, **changes}).to_dict()
    report = run()
    assert report == run()
    data = report["data"]
    assert data["opening_translated"]["display"] == "800.000000"
    assert data["closing_translated"]["display"] == "1000.000000"
    assert data["currency_effect_on_opening"]["display"] == "200.000000"
    assert data["usd_change_at_closing_rate"]["display"] == "0.000000"
    assert not data["cash_converted"] and not data["fully_funded_certified"] and not data["trading_approved"]
    assert data["reference_classification"] == "SYNTHETIC" and data["source_url"] is None
    cross = run(currency="GBP")["data"]
    assert cross["opening_translated"]["display"] == "560.000000"
    assert cross["change_translated"]["display"] == "240.000000"
    assert run(currency="JPY")["state"] == "UNAVAILABLE"
    assert run(now="2026-11-03T17:59:59.999999Z")["state"] == "UNAVAILABLE"
    assert run(reference_id="0"*64)["state"] == "UNAVAILABLE"
    with pytest.raises(ValueError):
        run(currency="USD")
    with pytest.raises(ValueError):
        run(cash_converted=True)
    assert FundedWorkspace(tmp_path).run({"operation": "state", "now": EXPIRY.isoformat()}).to_dict()["data"]["snapshot_id"] == request["closing_snapshot_id"]


def test_missing_rate_and_altered_vintage(tmp_path):
    request = setup_period(tmp_path, "Date,USD,GBP\n2026-11-02,1.25,0.70\n2026-11-03,N/A,0.80\n")
    assert FundedWorkspace(tmp_path).run(request).to_dict()["state"] == "UNAVAILABLE"
    source = ObservedWorkspace(tmp_path)
    digest = source.snapshot(request["reference_id"])["raw_sha256"]
    source._path("raw/"+digest+".bin").write_bytes(b"altered")
    with pytest.raises(ValueError, match="integrity"):
        FundedWorkspace(tmp_path).run(request)


def test_decimal_wire_precision(tmp_path):
    request = setup_period(tmp_path, "Date,USD,GBP\n2026-11-02,1.000000000000000001,0.7\n2026-11-03,1.3,0.8\n")
    report = FundedWorkspace(tmp_path).run(request).to_dict()["data"]
    def exact(key):
        amount = report[key]
        return Fraction(int(amount["numerator"]), int(amount["denominator"]))
    assert exact("opening_translated") == 1000 / Fraction("1.000000000000000001")
    assert exact("change_translated") == exact("closing_translated") - exact("opening_translated")


def test_closing_bridge_refuses_unreconciled_periods(tmp_path):
    from gig.portfolio.translation import _bridge

    request = setup_period(tmp_path)
    book = FundedWorkspace(tmp_path)
    assert "closing_rate_bridge" not in book.run(request).to_dict()["data"]
    with pytest.raises(ValueError, match="unsupported translation grouping"):
        book.run({**request, "group_by": "PORTFOLIO"})
    period = book.run({**request, "group_by": "UNDERLYING"}).to_dict()["data"]
    assert period["closing_rate_bridge"]["earnings_by_underlying"] == []
    row = {"underlying_id": "A", "instruments": ["A"], "net_pnl_change": "4", "dividend_event_ids": [],
           "realized_gross_change": "1", "unrealized_change": "2", "dividend_income_change": "2", "fees_incurred": "1"}
    raw = {"cash_change": "2", "market_value_change": "2", "dividend_receivable_change": "0",
           "underlying_contributions": [row], "dividend_income_change": "2"}
    bridge = _bridge(raw, Fraction(1, 3), Fraction(4, 3))
    assert bridge["earnings_by_underlying"][0]["net_pnl_change"]["numerator"] == "4"
    for change in ({"cash_change": "3"}, {"dividend_income_change": "3"},
                   {"underlying_contributions": [row, row]}, {"underlying_contributions": [{**row, "fees_incurred": "2"}]}):
        with pytest.raises(ValueError):
            _bridge({**raw, **change}, Fraction(1, 3), Fraction(4, 3))
