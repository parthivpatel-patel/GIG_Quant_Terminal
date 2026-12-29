"""Lot accounting, fund NAV, performance measurement and attribution.

Money is exact: amounts arrive as decimal strings, arithmetic uses fractions,
and rounding happens only where a statement would round, with the difference
reported. These are calculations on supplied records, not books of record.
"""
from __future__ import annotations

import math
import re
from datetime import date
from fractions import Fraction
from typing import Any

from scipy.optimize import brentq

from gig import checks

_DECIMAL = re.compile(r"-?(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,12})?")
LOT_METHODS = ("FIFO", "LIFO", "HIFO", "AVERAGE")


def _amount(value: Any, name: str, *, low: int | None = None, positive: bool = False) -> Fraction:
    if not isinstance(value, str) or not _DECIMAL.fullmatch(value):
        raise ValueError(f"{name} must be a decimal string with at most 18 whole and 12 fractional digits")
    result = Fraction(value)
    if (positive and result <= 0) or (low is not None and result < low):
        raise ValueError(f"{name} is outside its supported range")
    return result


def _text(value: Fraction, places: int = 12) -> str:
    """Decimal text rounded half to even; exact whenever the value fits in ``places``."""
    scaled = value*10**places
    whole = round(scaled)
    sign, digits = "-" if whole < 0 else "", str(abs(whole)).rjust(places+1, "0")
    text = digits if not places else digits[:-places]+"."+digits[-places:]
    return sign+(text.rstrip("0").rstrip(".") if places else text)


def _rounded(value: Fraction, places: int) -> Fraction:
    return Fraction(round(value*10**places), 10**places)


def _day(value: Any, name: str) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"{name} must be an ISO date")
    return date.fromisoformat(value)


def _records(value: Any, name: str, low: int, high: int) -> list[dict]:
    if not isinstance(value, list) or not low <= len(value) <= high or any(not isinstance(row, dict) for row in value):
        raise ValueError(f"{name} must list {low} to {high} records")
    return value


def lot_accounting(events, *, method="FIFO", mark=None) -> dict:
    """Realized and unrealized profit of one long position, split into price and currency parts.

    ``BUY`` and ``SELL`` carry quantity, price, fee and ``fx`` (base currency per
    local unit). ``SPLIT`` multiplies shares by ``ratio``. ``DIVIDEND`` pays a
    local amount per share held. Fees join cost on purchase and reduce proceeds
    on sale. Sales beyond the position are refused.
    """
    rows = _records(events, "events", 1, 5000)
    if method not in LOT_METHODS:
        raise ValueError(f"method must be one of {', '.join(LOT_METHODS)}")
    shape = {"BUY": {"kind", "date", "quantity", "price", "fee", "fx"}, "SELL": {"kind", "date", "quantity", "price", "fee", "fx"},
             "SPLIT": {"kind", "date", "ratio"}, "DIVIDEND": {"kind", "date", "amount_per_share", "fx"}}
    lots: list[dict[str, Any]] = []
    realized, previous = [], None
    price_gain = currency_gain = income = Fraction()
    invested = proceeds = Fraction()
    for row in rows:
        kind = row.get("kind")
        if not isinstance(kind, str) or kind not in shape or set(row) != shape[kind]:
            raise ValueError("each event needs a supported kind and exactly its fields")
        when = _day(row["date"], "date")
        if previous is not None and when < previous:
            raise ValueError("events must be in date order")
        previous = when
        held = sum((lot["quantity"] for lot in lots), Fraction())
        if kind == "SPLIT":
            ratio = _amount(row["ratio"], "ratio", positive=True)
            for lot in lots:
                lot["quantity"] *= ratio
                lot["cost"] /= ratio
            continue
        fx = _amount(row["fx"], "fx", positive=True)
        if kind == "DIVIDEND":
            income += held*_amount(row["amount_per_share"], "amount_per_share", low=0)*fx
            continue
        quantity = _amount(row["quantity"], "quantity", positive=True)
        price, fee = _amount(row["price"], "price", low=0), _amount(row["fee"], "fee", low=0)
        if kind == "BUY":
            cost = price+fee/quantity
            invested += quantity*cost*fx
            lots.append({"opened": row["date"], "quantity": quantity, "cost": cost, "fx": fx})
            if method == "AVERAGE" and len(lots) > 1:
                total = sum((lot["quantity"] for lot in lots), Fraction())
                local = sum((lot["quantity"]*lot["cost"] for lot in lots), Fraction())
                base = sum((lot["quantity"]*lot["cost"]*lot["fx"] for lot in lots), Fraction())
                lots = [{"opened": lots[0]["opened"], "quantity": total, "cost": local/total, "fx": base/local if local else fx}]
            continue
        if quantity > held:
            raise ValueError("a sale exceeds the position held")
        net = price-fee/quantity
        proceeds += quantity*net*fx
        order = {"FIFO": lots, "AVERAGE": lots, "LIFO": lots[::-1],
                 "HIFO": sorted(lots, key=lambda lot: -lot["cost"]*lot["fx"])}[method]
        left = quantity
        for lot in list(order):
            used = min(left, lot["quantity"])
            if not used:
                continue
            by_price, by_currency = used*(net-lot["cost"])*fx, used*lot["cost"]*(fx-lot["fx"])
            price_gain += by_price
            currency_gain += by_currency
            realized.append({"sold": row["date"], "opened": lot["opened"], "quantity": _text(used),
                             "holding_days": (when-_day(lot["opened"], "opened")).days, "price_gain": _text(by_price),
                             "currency_gain": _text(by_currency), "gain": _text(by_price+by_currency)})
            lot["quantity"] -= used
            left -= used
        lots = [lot for lot in lots if lot["quantity"]]
    remaining = sum((lot["quantity"] for lot in lots), Fraction())
    basis = sum((lot["quantity"]*lot["cost"]*lot["fx"] for lot in lots), Fraction())
    result = {"method": f"EXACT_LOT_ACCOUNTING_{method}", "events": len(rows), "quantity": _text(remaining), "cost_basis": _text(basis),
              "realized_gain": _text(price_gain+currency_gain), "realized_price_gain": _text(price_gain),
              "realized_currency_gain": _text(currency_gain), "dividend_income": _text(income), "realized_lots": realized[-500:],
              "open_lots": [{"opened": lot["opened"], "quantity": _text(lot["quantity"]), "unit_cost": _text(lot["cost"]),
                             "fx": _text(lot["fx"])} for lot in lots],
              "unrealized_gain": None, "market_value": None, "total_gain": None,
              "assumption_limits": "ONE_LONG_POSITION_NO_WASH_SALE_WITHHOLDING_OR_TAX_ADVICE", "classification": "MODEL_ESTIMATE"}
    if mark is not None:
        if not isinstance(mark, dict) or set(mark) != {"price", "fx"}:
            raise ValueError("mark needs exactly price and fx")
        price, fx = _amount(mark["price"], "mark price", low=0), _amount(mark["fx"], "mark fx", positive=True)
        value = remaining*price*fx
        currency = sum((lot["quantity"]*lot["cost"]*(fx-lot["fx"]) for lot in lots), Fraction())
        total = price_gain+currency_gain+income+value-basis
        if total != value+proceeds+income-invested:
            raise ArithmeticError("lot accounting does not reconcile to cash flows")
        result.update({"market_value": _text(value), "unrealized_gain": _text(value-basis),
                       "unrealized_price_gain": _text(value-basis-currency), "unrealized_currency_gain": _text(currency),
                       "total_gain": _text(total), "reconciliation": "TOTAL_GAIN_EQUALS_VALUE_PLUS_CASH_FLOWS"})
    return result


def fund_nav(opening_nav, opening_units, days, profit, *, high_water_mark, management_fee_rate="0", performance_fee_rate="0",
             hurdle_rate="0", subscriptions="0", redemptions="0", day_count=365) -> dict:
    """Roll a fund's NAV through one period, with fees and flows dealt at the closing unit price.

    The management fee accrues on opening NAV. The performance fee applies to the
    gain per unit above the high-water mark grown at the hurdle. Money rounds to
    cents and units to six places; the residual left by rounding is reported.
    """
    nav, units = _amount(opening_nav, "opening_nav", positive=True), _amount(opening_units, "opening_units", positive=True)
    period, basis = checks.integer(days, "days", 1, 366), checks.integer(day_count, "day_count", 360, 366)
    parts = {"realized", "unrealized", "income", "financing", "expenses"}
    if not isinstance(profit, dict) or set(profit) != parts:
        raise ValueError(f"profit needs exactly: {', '.join(sorted(parts))}")
    lines = {name: _amount(profit[name], name) for name in sorted(parts)}
    if lines["expenses"] > 0:
        raise ValueError("expenses must be zero or negative")
    mark = _amount(high_water_mark, "high_water_mark", positive=True)
    rates = [_amount(v, n, low=0) for v, n in ((management_fee_rate, "management_fee_rate"),
                                               (performance_fee_rate, "performance_fee_rate"), (hurdle_rate, "hurdle_rate"))]
    if max(rates) >= 1:
        raise ValueError("fee and hurdle rates are decimals below one")
    management, performance, hurdle = rates
    gross = sum(lines.values(), Fraction())
    management_fee = _rounded(nav*management*period/basis, 2)
    before = nav+gross-management_fee
    if before <= 0:
        raise ValueError("the fund has no positive net asset value before performance fees")
    threshold = mark*(1+hurdle*period/basis)
    excess = max(before/units-threshold, Fraction())
    performance_fee = _rounded(excess*units*performance, 2)
    after = before-performance_fee
    price = _rounded(after/units, 6)
    arrive, leave = _amount(subscriptions, "subscriptions", low=0), _amount(redemptions, "redemptions", low=0)
    issued, cancelled = _rounded(arrive/price, 6), _rounded(leave/price, 6)
    if cancelled > units:
        raise ValueError("redemptions exceed the units outstanding")
    closing, total = after+arrive-leave, units+issued-cancelled
    if closing != nav+gross-management_fee-performance_fee+arrive-leave:
        raise ArithmeticError("the NAV roll does not reconcile")
    return {"method": "UNITIZED_NAV_ROLL_WITH_HIGH_WATER_MARK", "days": period,
            "opening_nav": _text(nav), "profit": {name: _text(value) for name, value in lines.items()}, "gross_profit": _text(gross),
            "management_fee": _text(management_fee), "performance_fee": _text(performance_fee),
            "nav_before_flows": _text(after), "unit_price": _text(price), "opening_unit_price": _text(nav/units),
            "units_issued": _text(issued), "units_cancelled": _text(cancelled), "closing_units": _text(total),
            "closing_nav": _text(closing), "hurdle_unit_price": _text(threshold),
            "new_high_water_mark": _text(max(mark, price)), "performance_fee_charged": performance_fee > 0,
            "gross_return": float(gross/nav), "net_return": float(after/nav-1),
            "unit_rounding_residual": _text(closing-total*price),
            "assumption_limits": "ONE_SHARE_CLASS_NO_EQUALIZATION_FLOWS_DEALT_AFTER_FEES", "classification": "MODEL_ESTIMATE"}


def fund_returns(valuations, *, flows=None) -> dict:
    """Time-weighted, money-weighted and modified Dietz returns from dated values and flows.

    Each valuation is taken before that day's flow. The time-weighted return
    needs a valuation on every flow date and is withheld when one is missing.
    """
    rows = _records(valuations, "valuations", 2, 2000)
    values: dict[date, Fraction] = {}
    for row in rows:
        if set(row) != {"date", "value"} or _day(row["date"], "date") in values:
            raise ValueError("valuations need one date and value each, without repeats")
        values[_day(row["date"], "date")] = _amount(row["value"], "value", low=0)
    days = sorted(values)
    start, end = days[0], days[-1]
    if values[start] <= 0:
        raise ValueError("the first valuation must be positive")
    moves: dict[date, Fraction] = {}
    for row in _records(flows, "flows", 0, 2000) if flows is not None else []:
        if set(row) != {"date", "amount"}:
            raise ValueError("flows need exactly date and amount")
        when = _day(row["date"], "date")
        if not start <= when < end:
            raise ValueError("flows must fall on or after the first valuation and before the last")
        moves[when] = moves.get(when, Fraction())+_amount(row["amount"], "amount")
    span = (end-start).days
    linked: Fraction | None = Fraction(1)
    periods = []
    missing = sorted(d.isoformat() for d in moves if d not in values)
    for first, second in zip(days, days[1:], strict=False):
        base = values[first]+moves.get(first, Fraction())
        if base <= 0 or missing:
            linked = None
            break
        growth = values[second]/base
        periods.append({"from": first.isoformat(), "to": second.isoformat(), "return": float(growth-1)})
        assert linked is not None
        linked *= growth
    net = sum(moves.values(), Fraction())
    weighted = values[start]+sum((amount*Fraction((end-when).days, span) for when, amount in moves.items()), Fraction())
    gain = values[end]-values[start]-net
    streams = [(0, -float(values[start]))]+[((when-start).days, -float(amount)) for when, amount in moves.items()]+[(span, float(values[end]))]

    def present(rate: float) -> float:
        return math.fsum(amount*math.exp(-rate*day/365.25) for day, amount in streams)

    money, state = None, "NOT_FOUND"
    grid = [i/20 for i in range(-120, 121)]
    signs = [(a, b) for a, b in zip(grid, grid[1:], strict=False) if present(a)*present(b) < 0]
    if len(signs) == 1:
        money, state = math.expm1(brentq(present, *signs[0], xtol=1e-14)), "UNIQUE"
    elif len(signs) > 1:
        state = "MULTIPLE_SOLUTIONS"
    twr = None if linked is None else float(linked-1)
    return {"method": "TIME_AND_MONEY_WEIGHTED_RETURNS", "days": span, "net_flow": _text(net), "gain": _text(gain),
            "time_weighted_return": twr,
            "annualized_time_weighted_return": None if twr is None or span < 365 or twr <= -1 else (1+twr)**(365.25/span)-1,
            "time_weighted_state": "AVAILABLE" if twr is not None else "MISSING_FLOW_DATE_VALUATION" if missing else "NONPOSITIVE_BASE",
            "flow_dates_without_valuation": missing, "modified_dietz_return": float(gain/weighted) if weighted > 0 else None,
            "annual_money_weighted_return": money, "money_weighted_state": state, "periods": periods[-500:],
            "assumption_limits": "FLOWS_AT_START_OF_DAY_AFTER_VALUATION_NOT_A_GIPS_COMPLIANCE_CLAIM",
            "classification": "MODEL_ESTIMATE"}


def performance_attribution(periods) -> dict:
    """Brinson-Fachler allocation, selection and interaction, linked across periods by Carino's method."""
    rows = _records(periods, "periods", 1, 120)
    fields = {"segment", "portfolio_weight", "benchmark_weight", "portfolio_return", "benchmark_return"}
    detail: list[tuple[float, float, dict[str, tuple[float, float, float]]]] = []
    names: list[str] | None = None
    for segments in rows:
        if set(segments) != {"segments"}:
            raise ValueError("each period needs exactly segments")
        parsed = {}
        for row in _records(segments["segments"], "segments", 1, 64):
            if set(row) != fields or not isinstance(row["segment"], str) or not 1 <= len(row["segment"]) <= 64 or row["segment"] in parsed:
                raise ValueError(f"segments need distinct names and exactly: {', '.join(sorted(fields))}")
            weights = [checks.number(row[key], key, low=-10., high=10.) for key in ("portfolio_weight", "benchmark_weight")]
            returns = [checks.number(row[key], key, low=-1., high=100.) for key in ("portfolio_return", "benchmark_return")]
            parsed[row["segment"]] = (*weights, *returns)
        if names is None:
            names = sorted(parsed)
        if sorted(parsed) != names:
            raise ValueError("every period must use the same segments")
        if any(abs(math.fsum(item[i] for item in parsed.values())-1) > 1e-9 for i in (0, 1)):
            raise ValueError("portfolio and benchmark weights must each sum to one; include cash as a segment")
        held = math.fsum(w*r for w, _, r, _ in parsed.values())
        index = math.fsum(b*q for _, b, _, q in parsed.values())
        detail.append((held, index, {name: ((w-b)*(q-index), b*(r-q), (w-b)*(r-q)) for name, (w, b, r, q) in parsed.items()}))
    assert names is not None
    total, base = math.prod(1+row[0] for row in detail)-1, math.prod(1+row[1] for row in detail)-1
    if min(min(row[0], row[1]) for row in detail) <= -1:
        raise ValueError("a period return of -100 percent cannot be linked")

    def coefficient(a: float, b: float) -> float:
        return (math.log1p(a)-math.log1p(b))/(a-b) if abs(a-b) > 1e-12 else 1/(1+a)

    whole = coefficient(total, base)
    linked = {name: [math.fsum(coefficient(held, index)/whole*effects[name][i] for held, index, effects in detail)
                     for i in range(3)] for name in names}
    sums = [math.fsum(values[i] for values in linked.values()) for i in range(3)]
    return {"method": "BRINSON_FACHLER_CARINO_LINKED", "periods": len(detail), "portfolio_return": total, "benchmark_return": base,
            "active_return": total-base, "allocation": sums[0], "selection": sums[1], "interaction": sums[2],
            "unexplained": total-base-math.fsum(sums),
            "segments": [{"segment": name, "allocation": v[0], "selection": v[1], "interaction": v[2], "total": math.fsum(v)}
                         for name, v in linked.items()],
            "by_period": [{"period": i+1, "portfolio_return": held, "benchmark_return": index, "active_return": held-index}
                          for i, (held, index, _) in enumerate(detail)],
            "assumption_limits": "BEGINNING_WEIGHTS_BUY_AND_HOLD_WITHIN_PERIOD_CURRENCY_AND_COST_NOT_SEPARATED",
            "classification": "MODEL_ESTIMATE"}
