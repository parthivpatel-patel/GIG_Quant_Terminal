"""Reference-date reporting of a reconciled USD simulation. No cash conversion."""
from __future__ import annotations

import csv
import hashlib
import io
import re
from decimal import Decimal
from fractions import Fraction

from gig.data.public_reference import CURRENCIES, PROVIDER, reference_csv
from gig.timestamps import aware_timestamp


def _amount(value: Fraction):
    # Integer tie-to-even rounding. Exact fractions support reconciliation
    # even when individual display amounts do not round additively.
    minor = round(value * 1000000)
    return {"numerator": str(value.numerator), "denominator": str(value.denominator),
            "display": ("-" if minor < 0 else "") + f"{abs(minor)//1000000}.{abs(minor)%1000000:06d}"}


def _bridge(period, end: Fraction, local: Fraction):
    """Independent balance and earnings views of USD change, each at one closing rate."""
    balances = {key: Fraction(period[key]) * end for key in
                ("cash_change", "market_value_change", "dividend_receivable_change")}
    groups = []
    net = dividends = Fraction(0)
    seen = set()
    for row in period["underlying_contributions"]:
        key = row["underlying_id"]
        if key in seen:
            raise ValueError("duplicate underlying attribution")
        seen.add(key)
        components = {field: Fraction(row[field]) * end for field in
                      ("realized_gross_change", "unrealized_change", "dividend_income_change", "fees_incurred")}
        subtotal = (components["realized_gross_change"] + components["unrealized_change"]
                    + components["dividend_income_change"] - components["fees_incurred"])
        if subtotal != Fraction(row["net_pnl_change"]) * end:
            raise ValueError("translated underlying does not reconcile")
        net += subtotal
        dividends += components["dividend_income_change"]
        groups.append({"underlying_id": key, "instruments": row["instruments"],
                       "dividend_event_ids": row["dividend_event_ids"], "net_pnl_change": _amount(subtotal),
                       **{name: _amount(value) for name, value in components.items()}})
    if net != local or sum(balances.values()) != local or dividends != Fraction(period["dividend_income_change"]) * end:
        raise ValueError("translated balances and earnings do not reconcile")
    return {"balance_movements": {key: _amount(value) for key, value in balances.items()},
            "earnings_by_underlying": groups,
            "basis": "Two views of the same USD change at the closing rate. Fees are deductions. "
                     "FX on opening NAV is separate. Display rounding can differ from exact totals."}


def translate_period(period, reference, raw, currency, cutoff):
    if not isinstance(currency, str) or currency not in (CURRENCIES - {"USD"}) | {"EUR"}:
        raise ValueError("supported non-USD reporting currency required")
    if period["currency"] != "USD" or reference["provider"] != PROVIDER:
        raise ValueError("a USD period and an admitted reference snapshot are required")
    if aware_timestamp(reference["acquired_at"]) > cutoff or aware_timestamp(period["as_of"]) > cutoff:
        return None
    if hashlib.sha256(raw).hexdigest() != reference["raw_sha256"]:
        raise ValueError("reference bytes do not match snapshot")
    historical = reference["classification"] == "HISTORICAL"
    data = reference_csv(raw) if historical else raw
    if hashlib.sha256(data).hexdigest() != reference["csv_sha256"]:
        raise ValueError("reference CSV differs from the saved source")
    dates = [aware_timestamp(period[field]).date().isoformat() for field in ("opening_as_of", "as_of")]
    if dates[0] == dates[1]:
        raise ValueError("daily reference translation requires distinct UTC dates")
    columns = ["USD"] + ([] if currency == "EUR" else [currency])
    index = {(r["observation_date"], r["quote_currency"]): r for r in reference["rows"]}
    selected = {}
    for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
        day = row["Date"]
        if day not in dates:
            continue
        if day in selected:
            raise ValueError("duplicate reference day")
        values = {}
        for name in columns:
            saved = index.get((day, name))
            if not saved or saved["value"] is None or aware_timestamp(saved["knowledge_at"]) > cutoff:
                return None
            value = (row.get(name) or "").strip()
            if (not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,18})?", value)
                    or Decimal(value) <= 0 or float(value) != saved["value"]):
                raise ValueError("invalid original reference rate")
            values[name] = value
        selected[day] = values
    if set(selected) != set(dates):
        return None

    def rate(day):
        row = selected[day]
        return Fraction(row.get(currency, "1")) / Fraction(row["USD"])

    start, end = map(rate, dates)
    opening, closing = Fraction(period["opening_nav"]), Fraction(period["closing_nav"])
    change = closing * end - opening * start
    local = Fraction(period["nav_change"]) * end
    translation = opening * (end - start)
    if local + translation != change:
        raise ValueError("translation does not reconcile to the saved period")
    bridge = {}
    if period.get("group_by") == "UNDERLYING":
        bridge = {"closing_rate_bridge": _bridge(period, end, local)}
    return {**bridge, "version": "usd-period-translation-v1", "currency": currency, "period_id": period["period_id"],
            "opening_snapshot_id": period["opening_snapshot_id"], "closing_snapshot_id": period["closing_snapshot_id"],
            "reference_id": reference["snapshot_id"], "reference_classification": reference["classification"],
            "attribution": reference["attribution"] if historical else "Authored synthetic reference fixture",
            "source_url": reference["source_url"], "reference_sha256": reference["raw_sha256"],
            "reference_acquired_at": reference["acquired_at"], "observation_time": "UNKNOWN",
            "historical_publication_time": "UNKNOWN", "endpoint_rates_per_eur": selected,
            "opening_translated": _amount(opening * start), "closing_translated": _amount(closing * end),
            "change_translated": _amount(change), "usd_change_at_closing_rate": _amount(local),
            "currency_effect_on_opening": _amount(translation),
            "scope": "Retrospective UTC date match. No intraday rate, executable conversion, settlement or foreign cash balance.",
            "trading_approved": False, "fully_funded_certified": False, "cash_converted": False}
