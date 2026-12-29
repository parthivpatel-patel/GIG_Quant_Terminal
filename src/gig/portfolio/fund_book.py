"""A fund's books rebuilt from dated entries: positions by strategy, cash by currency, profit by source, and unitized NAV.

Money is exact. Entries arrive as decimal strings and arithmetic uses fractions; rounding happens only where
a statement would round (accruals, fees and redemptions to cents, units and unit prices to six places).
Every valuation proves that NAV equals investor flows plus the profit lines, or fails.
"""
from __future__ import annotations

from bisect import bisect_right
from datetime import date
from fractions import Fraction
from typing import Any

from gig import checks
from gig.portfolio.fund_accounting import _amount, _day, _rounded, _text

SHAPES = {
    "CONTRIBUTE": {"investor", "amount"}, "REDEEM": {"investor", "units"},
    "TRADE": {"strategy", "instrument_id", "currency", "style", "multiplier", "quantity", "price", "fee"},
    "INCOME": {"instrument_id", "per_share"}, "SPLIT": {"instrument_id", "ratio"},
    "CASH": {"strategy", "currency", "amount", "reason"}, "CONVERT": {"sell_currency", "sold", "buy_currency", "bought"},
    "RATE": {"currency", "rate"}, "PRICE": {"instrument_id", "price"},
}
STYLES = ("CASH", "FUTURE")
REASONS = ("INTEREST", "BORROW_FEE", "EXPENSE", "TAX", "OTHER")
LOT_ORDERS = ("FIFO", "LIFO", "HIFO")
# Prices and rates come first, then what holders of the morning's position receive, then the day's dealing.
_ORDER = {"RATE": 0, "PRICE": 0, "SPLIT": 1, "INCOME": 2}
RATES = {"management_fee": "0", "performance_fee": "0", "hurdle": "0", "debit_rate": "0", "credit_rate": "0", "borrow_rate": "0"}
LIMITS = ("max_gross", "max_net", "max_name", "margin_long", "margin_short")
LINES = ("price_gains", "currency_gains", "income", "trading_fees", "other_cash", "financing", "management_fees", "performance_fees")
ZERO = Fraction()


class NotValued(ValueError):
    """The books cannot be valued on the date asked for."""


def admit_terms(value: Any) -> dict[str, Any]:
    """Fill in and check a fund's terms. Rates are annual decimals; limits and margin rates are shares of NAV or value."""
    allowed = {"base_currency", "initial_price", "lot_order", "stale_days", *RATES, *LIMITS}
    if not isinstance(value, dict) or not {"base_currency"} <= set(value) <= allowed:
        raise ValueError("fund terms need a base_currency and only supported fields")
    terms: dict[str, Any] = {"base_currency": currency(value["base_currency"]), "initial_price": value.get("initial_price", "100"), "lot_order": value.get("lot_order", "FIFO"),
                             "stale_days": checks.integer(value.get("stale_days", 5), "stale_days", 0, 31)}
    _amount(terms["initial_price"], "initial_price", positive=True)
    if terms["lot_order"] not in LOT_ORDERS:
        raise ValueError(f"lot_order must be one of {', '.join(LOT_ORDERS)}")
    for key, default in RATES.items():
        terms[key] = value.get(key, default)
        if _amount(terms[key], key, low=0) >= 1:
            raise ValueError("rates are annual decimals below one")
    for key in LIMITS:
        terms[key] = value.get(key)
        if terms[key] is not None:
            _amount(terms[key], key, positive=True)
    return terms


def currency(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 3 or not value.isascii() or not value.isalpha() or not value.isupper():
        raise ValueError("a currency is three capital letters")
    return value


def _label(value: Any, name: str) -> str:
    if not isinstance(value, str) or value != value.strip() or not 0 < len(value) <= 128 or not value.isprintable():
        raise ValueError(f"{name} must be printable text of 1 to 128 characters without spaces at either end")
    return value


def admit_entry(value: Any) -> dict[str, Any]:
    """One entry with its defaults filled in. Whether it fits the books is decided when they are rebuilt."""
    if not isinstance(value, dict) or not isinstance(value.get("kind"), str) or value["kind"] not in SHAPES:
        raise ValueError(f"an entry's kind is one of {', '.join(SHAPES)}")
    row = {**({"style": "CASH", "multiplier": "1", "fee": "0"} if value["kind"] == "TRADE" else {}), **value}
    if set(row) != {"kind", "date", *SHAPES[row["kind"]]}:
        raise ValueError(f"a {row['kind']} entry needs a date and: {', '.join(sorted(SHAPES[row['kind']]))}")
    _day(row["date"], "date")
    for key in ("investor", "strategy", "instrument_id"):
        if key in row:
            _label(row[key], key)
    for key in ("currency", "sell_currency", "buy_currency"):
        if key in row:
            currency(row[key])
    for key in ("amount", "multiplier", "price", "ratio", "rate", "sold", "bought", "fee", "quantity", "per_share"):
        if key in row:
            signed = key in {"quantity", "per_share"} or (key == "price" and row.get("style") == "FUTURE") or (key == "amount" and row["kind"] == "CASH")
            number = _amount(row[key], key, low=0 if key in {"fee", "price"} and not signed else None, positive=not signed and key not in {"fee", "price"})
            if signed and number == 0 and key != "price":
                raise ValueError(f"{key} cannot be zero")
    if row["kind"] == "REDEEM" and row["units"] != "ALL":
        _amount(row["units"], "units", positive=True)
    if row.get("style", "CASH") not in STYLES or row.get("reason", "OTHER") not in REASONS:
        raise ValueError("unsupported trade style or cash reason")
    if row["kind"] == "CONVERT" and row["sell_currency"] == row["buy_currency"]:
        raise ValueError("a conversion needs two currencies")
    return row


class _Series:
    """The last value on or before a date."""

    def __init__(self) -> None:
        self.days: list[date] = []
        self.values: list[Fraction] = []

    def add(self, day: date, value: Fraction) -> None:
        place = bisect_right(self.days, day)
        if place and self.days[place-1] == day:
            self.values[place-1] = value
        else:
            self.days.insert(place, day)
            self.values.insert(place, value)

    def at(self, day: date, stale: int) -> tuple[Fraction, date] | None:
        place = bisect_right(self.days, day)
        return (self.values[place-1], self.days[place-1]) if place and (day-self.days[place-1]).days <= stale else None


class FundBook:
    def __init__(self, terms: dict[str, Any], closes: dict[str, dict[str, str]]):
        self.terms, self.base, self.stale = terms, terms["base_currency"], terms["stale_days"]
        self.rate = {key: Fraction(terms[key]) for key in RATES}
        self.prices: dict[str, _Series] = {}
        for name, rows in closes.items():
            for day, price in sorted(rows.items()):
                self.prices.setdefault(name, _Series()).add(date.fromisoformat(day), Fraction(price))
        self.rates: dict[str, _Series] = {}
        self.about: dict[str, tuple[str, str, Fraction]] = {}
        self.lots: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.earned: dict[tuple[str, str], dict[str, Fraction]] = {}
        self.cash: dict[str, Fraction] = {self.base: ZERO}
        self.booked, self.flows, self.dealt = ZERO, ZERO, ZERO
        self.lines = dict.fromkeys(LINES, ZERO)
        self.other: dict[str, Fraction] = {}
        self.pending: list[dict[str, Any]] = []
        self.holders: dict[str, Fraction] = {}
        self.units, self.mark = ZERO, Fraction(terms["initial_price"])
        self.balance: tuple[Fraction, Fraction] | None = None
        self.accrued_to: date | None = None
        self.struck: list[dict[str, Any]] = []

    # Movements

    def fx(self, code: str, day: date) -> Fraction:
        if code == self.base:
            return Fraction(1)
        found = self.rates[code].at(day, self.stale) if code in self.rates else None
        if found is None:
            raise NotValued(f"no {code} exchange rate within {self.stale} days before {day}")
        return found[0]

    def _move(self, code: str, amount: Fraction, day: date) -> Fraction:
        value = amount*self.fx(code, day)
        self.cash[code] = self.cash.get(code, ZERO)+amount
        self.booked += value
        return value

    def _earn(self, key: tuple[str, str], line: str, value: Fraction) -> None:
        self.earned.setdefault(key, dict.fromkeys(("realized_price", "realized_currency", "income", "fees"), ZERO))[line] += value

    def apply(self, row: dict[str, Any], day: date) -> None:
        kind = row["kind"]
        if kind == "RATE":
            if row["currency"] == self.base:
                raise ValueError("the base currency needs no exchange rate")
            self.rates.setdefault(row["currency"], _Series()).add(day, Fraction(row["rate"]))
        elif kind == "PRICE":
            self.prices.setdefault(row["instrument_id"], _Series()).add(day, Fraction(row["price"]))
        elif kind in {"CONTRIBUTE", "REDEEM"}:
            self.pending.append(row)
        elif not self.units:
            raise ValueError("strike a first NAV with a contribution before recording anything else")
        elif kind == "TRADE":
            self._trade(row, day)
        elif kind == "CASH":
            value = self._move(row["currency"], Fraction(row["amount"]), day)
            self.other[row["strategy"]] = self.other.get(row["strategy"], ZERO)+value
            self.lines["other_cash"] += value
        elif kind == "CONVERT":
            self.dealt += self._move(row["sell_currency"], -Fraction(row["sold"]), day)+self._move(row["buy_currency"], Fraction(row["bought"]), day)
        else:
            held = [(key, lots) for key, lots in self.lots.items() if key[1] == row["instrument_id"]]
            if not held:
                raise ValueError(f"{row['instrument_id']} is not held on {day}")
            code, _, multiplier = self.about[row["instrument_id"]]
            earlier = self.prices[row["instrument_id"]].at(day, self.stale) if row["instrument_id"] in self.prices else None
            if kind == "SPLIT" and earlier and earlier[1] < day:
                # A price from before the split stands in until the first one after it.
                self.prices[row["instrument_id"]].add(day, earlier[0]/Fraction(row["ratio"]))
            for key, lots in held:
                if kind == "SPLIT":
                    ratio = Fraction(row["ratio"])
                    for lot in lots:
                        lot["quantity"], lot["price"] = lot["quantity"]*ratio, lot["price"]/ratio
                    continue
                value = self._move(code, sum((lot["quantity"] for lot in lots), ZERO)*multiplier*Fraction(row["per_share"]), day)
                self._earn(key, "income", value)
                self.lines["income"] += value

    def _trade(self, row: dict[str, Any], day: date) -> None:
        name, key = row["instrument_id"], (row["strategy"], row["instrument_id"])
        about = (row["currency"], row["style"], Fraction(row["multiplier"]))
        if self.about.setdefault(name, about) != about:
            raise ValueError(f"{name} was first traded with another currency, style or multiplier")
        code, style, multiplier = about
        quantity, price, rate = Fraction(row["quantity"]), Fraction(row["price"]), self.fx(row["currency"], day)
        fee = self._move(code, -Fraction(row["fee"]), day)
        self._earn(key, "fees", fee)
        self.lines["trading_fees"] += fee
        if style == "CASH":
            self._move(code, -quantity*price*multiplier, day)
        lots = self.lots.setdefault(key, [])
        order = {"FIFO": lots, "LIFO": lots[::-1], "HIFO": sorted(lots, key=lambda lot: -lot["price"]*lot["fx"]*(1 if lot["quantity"] > 0 else -1))}[self.terms["lot_order"]]
        left = quantity
        for lot in list(order):
            if left*lot["quantity"] >= 0:
                break
            closed = lot["quantity"] if abs(lot["quantity"]) <= abs(left) else -left
            local = closed*multiplier*(price-lot["price"])
            self._earn(key, "realized_price", local*rate)
            if style == "CASH":
                self._earn(key, "realized_currency", closed*multiplier*lot["price"]*(rate-lot["fx"]))
            else:
                self._move(code, local, day)
            lot["quantity"] -= closed
            left += closed
        self.lots[key] = [lot for lot in lots if lot["quantity"]]
        if left:
            self.lots[key].append({"opened": day.isoformat(), "quantity": left, "price": price, "fx": rate})
        if not self.lots[key]:
            del self.lots[key]

    def accrue(self, day: date) -> None:
        """Interest on cash and borrowed shares since the last priced day, on that day's balances, over 360 days."""
        if self.balance is None or self.accrued_to is None or day <= self.accrued_to:
            return
        cash, short = self.balance
        rate = cash*self.rate["credit_rate" if cash > 0 else "debit_rate"]-short*self.rate["borrow_rate"]
        value = _rounded(rate*(day-self.accrued_to).days/360, 2)
        if value:
            self._move(self.base, value, day)
            self.lines["financing"] += value
        self.accrued_to = day

    # Valuation

    def value(self, day: date) -> dict[str, Any]:
        """Price everything on a date and prove the result against the profit lines."""
        rows: list[dict[str, Any]] = []
        missing: list[str] = []
        for (strategy, name), lots in sorted(self.lots.items()):
            code, style, multiplier = self.about[name]
            found = self.prices[name].at(day, self.stale) if name in self.prices else None
            if found is None:
                missing.append(name)
                continue
            (price, seen), rate = found, self.fx(code, day)
            quantity = sum((lot["quantity"] for lot in lots), ZERO)
            by_price = sum((lot["quantity"]*multiplier*(price-lot["price"])*rate for lot in lots), ZERO)
            by_currency = sum((lot["quantity"]*multiplier*lot["price"]*(rate-lot["fx"]) for lot in lots), ZERO) if style == "CASH" else ZERO
            exposure = quantity*multiplier*price*rate
            rows.append({"strategy": strategy, "instrument_id": name, "currency": code, "style": style, "quantity": quantity, "price": price, "priced_on": seen.isoformat(),
                         "exposure": exposure, "value": exposure if style == "CASH" else by_price, "unrealized_price": by_price, "unrealized_currency": by_currency})
        if missing:
            raise NotValued(f"no price within {self.stale} days before {day} for {', '.join(sorted(set(missing))[:10])}")
        cash = {code: amount*self.fx(code, day) for code, amount in self.cash.items() if amount or code == self.base}
        on_cash = sum(cash.values(), ZERO)-self.booked+self.dealt
        nav = sum(cash.values(), ZERO)+sum((row["value"] for row in rows), ZERO)
        realized = [sum((row[key] for row in self.earned.values()), ZERO) for key in ("realized_price", "realized_currency")]
        lines = {**self.lines, "price_gains": realized[0]+sum((row["unrealized_price"] for row in rows), ZERO),
                 "currency_gains": realized[1]+on_cash+sum((row["unrealized_currency"] for row in rows), ZERO)}
        if nav != self.flows+sum(lines.values(), ZERO):
            raise ArithmeticError("the fund's NAV does not reconcile to its flows and profit")
        return {"date": day, "nav": nav, "positions": rows, "cash_value": cash, "lines": lines}

    def remember(self, valued: dict[str, Any]) -> None:
        shorts = sum((-row["exposure"] for row in valued["positions"] if row["exposure"] < 0 and row["style"] == "CASH"), ZERO)
        self.balance, self.accrued_to = (sum(valued["cash_value"].values(), ZERO), shorts), valued["date"]

    def strike(self, day: date) -> None:
        """An official NAV: charge fees for the period, then deal waiting contributions and redemptions at the new unit price."""
        valued = self.value(day)
        last = self.struck[-1] if self.struck else None
        before, management, performance, days = valued["nav"], ZERO, ZERO, 0
        if last is None:
            if not any(row["kind"] == "CONTRIBUTE" for row in self.pending):
                raise ValueError("the first NAV needs a contribution on or before its date")
            price = self.mark
        else:
            days = (day-_day(last["date"], "date")).days
            if days <= 0:
                raise ValueError("an official NAV must be dated after the last one")
            if not self.units:
                raise ValueError("every unit has been redeemed; close this fund and open another")
            management = _rounded(last["exact_nav"]*self.rate["management_fee"]*days/365, 2)
            hurdle = self.mark*(1+self.rate["hurdle"]*days/365)
            performance = _rounded(max((before-management)/self.units-hurdle, ZERO)*self.units*self.rate["performance_fee"], 2)
            price = _rounded((before-management-performance)/self.units, 6)
            if price <= 0:
                raise ValueError("the fund has no positive net asset value")
            for line, fee in (("management_fees", management), ("performance_fees", performance)):
                self._move(self.base, -fee, day)
                self.lines[line] -= fee
        after, arrived, left, orders = before-management-performance, ZERO, ZERO, []
        for row in self.pending:
            held = self.holders.get(row["investor"], ZERO)
            if row["kind"] == "CONTRIBUTE":
                amount = Fraction(row["amount"])
                units = _rounded(amount/price, 6)
                arrived += amount
            else:
                units = -held if row["units"] == "ALL" else -Fraction(row["units"])
                if not units or -units > held:
                    raise ValueError(f"{row['investor']} does not hold the units redeemed")
                amount = -_rounded(-units*price, 2)
                left -= amount
            self.holders[row["investor"]] = held+units
            self.units += units
            self._move(self.base, amount, day)
            self.flows += amount
            orders.append({"investor": row["investor"], "amount": _text(amount), "units": _text(units)})
        self.pending, self.mark = [], max(self.mark, price)
        self.holders = {name: units for name, units in self.holders.items() if units}
        lines = self.value(day)["lines"]
        previous = last["exact_lines"] if last else dict.fromkeys(LINES, ZERO)
        self.struck.append({"date": day.isoformat(), "days": days, "nav_before_fees": _text(before), "management_fee": _text(management), "performance_fee": _text(performance),
                            "unit_price": _text(price), "contributed": _text(arrived), "redeemed": _text(left), "nav": _text(after+arrived-left), "units": _text(self.units),
                            "high_water_mark": _text(self.mark), "orders": orders, "profit": {key: _text(lines[key]-previous[key]) for key in LINES},
                            "exact_nav": after+arrived-left, "exact_lines": lines, "nav_before_dealing": _text(after)})


def rebuild(terms: dict[str, Any], entries: list[dict[str, Any]], closes: dict[str, dict[str, str]], strikes: list[str], through: str, *, priced: bool = True) -> dict[str, Any]:
    """Run the books day by day to ``through``, striking an official NAV on each of ``strikes``.

    ``priced=False`` checks that the entries fit together without needing a price on the last day.
    """
    book, end = FundBook(terms, closes), _day(through, "date")
    official = [_day(value, "date") for value in strikes]
    if official != sorted(set(official)) or (official and official[-1] > end):
        raise ValueError("official NAV dates must rise and end by the valuation date")
    waiting = sorted((row for row in entries if _day(row["date"], "date") <= end), key=lambda row: (row["date"], _ORDER.get(row["kind"], 3)))
    traded: dict[str, date] = {}
    for row in waiting:
        if row["kind"] == "TRADE":
            traded.setdefault(row["instrument_id"], _day(row["date"], "date"))
    calendar = sorted({*official, end, *(_day(row["date"], "date") for row in waiting),
                       *(day for name, opened in traded.items() for text in closes.get(name, {}) if opened <= (day := date.fromisoformat(text)) <= end)})
    path, place, valued = [], 0, None
    for day in calendar:
        today = []
        while place < len(waiting) and waiting[place]["date"] == day.isoformat():
            today.append(waiting[place])
            place += 1
        # Rates and prices of the day are needed before interest is booked; everything else follows it.
        for row in today:
            if row["kind"] in {"RATE", "PRICE"}:
                book.apply(row, day)
        book.accrue(day)
        for row in today:
            if row["kind"] not in {"RATE", "PRICE"}:
                book.apply(row, day)
        if day in official:
            book.strike(day)
        try:
            valued = book.value(day)
        except NotValued:
            if day == end and priced:
                raise
            continue
        book.remember(valued)
        if book.units:
            path.append({"date": day.isoformat(), "nav": float(valued["nav"]), "unit_price": float(valued["nav"]/book.units), "official": day in official})
    return {"book": book, "valued": valued, "path": path}


def report(result: dict[str, Any]) -> dict[str, Any]:
    """The rebuilt books as text amounts: positions, strategies, cash, investors, limits and margin."""
    book, valued = result["book"], result["valued"]
    nav, terms = valued["nav"], book.terms
    held = {(row["strategy"], row["instrument_id"]): row for row in valued["positions"]}
    positions = []
    for key in sorted({*held, *book.earned}):
        row, past = held.get(key), book.earned.get(key, dict.fromkeys(("realized_price", "realized_currency", "income", "fees"), ZERO))
        code, style, _ = book.about[key[1]]
        open_gain = row["unrealized_price"]+row["unrealized_currency"] if row else ZERO
        realized = past["realized_price"]+past["realized_currency"]
        positions.append({"strategy": key[0], "instrument_id": key[1], "currency": code, "style": style, "quantity": _text(row["quantity"]) if row else "0",
                          "price": _text(row["price"]) if row else None, "priced_on": row["priced_on"] if row else None, "value": _text(row["value"] if row else ZERO),
                          "exposure": _text(row["exposure"] if row else ZERO), "exposure_share": float(row["exposure"]/nav) if row and nav > 0 else None if row else 0.,
                          "unrealized": _text(open_gain), "realized": _text(realized), "income": _text(past["income"]), "fees": _text(past["fees"]),
                          "currency_part": _text(past["realized_currency"]+(row["unrealized_currency"] if row else ZERO)),
                          "profit": _text(open_gain+realized+past["income"]+past["fees"]), "exact": (open_gain+realized+past["income"]+past["fees"], row["exposure"] if row else ZERO)})
    strategies = []
    for name in sorted({row["strategy"] for row in positions} | set(book.other)):
        mine = [row for row in positions if row["strategy"] == name]
        profit = sum((row["exact"][0] for row in mine), ZERO)+book.other.get(name, ZERO)
        strategies.append({"strategy": name, "profit": _text(profit), "other_cash": _text(book.other.get(name, ZERO)), "long": _text(sum((max(row["exact"][1], ZERO) for row in mine), ZERO)),
                           "short": _text(sum((min(row["exact"][1], ZERO) for row in mine), ZERO)), "positions": sum(row["quantity"] != "0" for row in mine)})
    names: dict[str, Fraction] = {}
    for row in valued["positions"]:
        names[row["instrument_id"]] = names.get(row["instrument_id"], ZERO)+row["exposure"]
    long, short = sum((max(v, ZERO) for v in names.values()), ZERO), sum((-min(v, ZERO) for v in names.values()), ZERO)
    largest = max(names.items(), key=lambda item: (abs(item[1]), item[0]), default=("", ZERO))
    measures = {"max_gross": long+short, "max_net": abs(long-short), "max_name": abs(largest[1])}
    limits = [{"limit": key, "value": float(amount/nav) if nav > 0 else None, "bound": float(Fraction(terms[key])) if terms[key] is not None else None,
               "state": "NOT_SET" if terms[key] is None else "OVER" if amount > Fraction(terms[key])*max(nav, ZERO) else "INSIDE"} for key, amount in measures.items()]
    margin = None
    if terms["margin_long"] is not None or terms["margin_short"] is not None:
        required = long*Fraction(terms["margin_long"] or "0")+short*Fraction(terms["margin_short"] or "0")
        margin = {"required": _text(required), "excess": _text(nav-required), "state": "CALL" if nav < required else "MET"}
    for row in positions:
        del row["exact"]
    return {"date": valued["date"].isoformat(), "nav": _text(nav), "units": _text(book.units), "unit_price": _text(nav/book.units, 6) if book.units else None,
            "base_currency": book.base, "positions": positions, "strategies": strategies,
            "cash": [{"currency": code, "amount": _text(book.cash[code]), "value": _text(value)} for code, value in sorted(valued["cash_value"].items())],
            "investors": [{"investor": name, "units": _text(units), "value": _text(units/book.units*nav, 2), "share": float(units/book.units)} for name, units in sorted(book.holders.items())],
            "waiting": [{key: row[key] for key in ("kind", "date", "investor", "amount", "units") if key in row} for row in book.pending],
            "profit": {key: _text(valued["lines"][key]) for key in LINES}, "profit_by_source": [{"source": key.replace("_", " ").capitalize(), "profit": float(valued["lines"][key])} for key in LINES if valued["lines"][key]],
            "flows": _text(book.flows), "largest_name": largest[0] or None,
            "long": _text(long), "short": _text(short), "limits": limits, "margin": margin, "path": result["path"],
            "official": [{key: value for key, value in row.items() if not key.startswith("exact_")} for row in book.struck]}


def reconcile(result: dict[str, Any], statement: Any, *, tolerance: str = "0.01") -> dict[str, Any]:
    """Compare the books with a custodian or broker statement: whole positions by name and cash by currency."""
    if not isinstance(statement, dict) or set(statement) != {"positions", "cash"} or not all(isinstance(statement[key], list) and len(statement[key]) <= 1000 for key in statement):
        raise ValueError("a statement lists positions and cash")
    book, valued = result["book"], result["valued"]
    given: dict[str, dict[str, Fraction]] = {"POSITION": {}, "CASH": {}}
    for kind, rows, label, amount in (("POSITION", statement["positions"], "instrument_id", "quantity"), ("CASH", statement["cash"], "currency", "amount")):
        for row in rows:
            if not isinstance(row, dict) or set(row) != {label, amount} or not isinstance(row[label], str) or row[label] in given[kind]:
                raise ValueError(f"each {kind.lower()} line needs one {label} and its {amount}")
            given[kind][_label(row[label], label)] = _amount(row[amount], amount)
    allowed = _amount(tolerance, "tolerance", low=0)
    ours: dict[str, dict[str, Fraction]] = {"POSITION": {}, "CASH": {code: amount for code, amount in book.cash.items() if amount}}
    worth: dict[str, Fraction] = {}
    for row in valued["positions"]:
        name = row["instrument_id"]
        ours["POSITION"][name] = ours["POSITION"].get(name, ZERO)+row["quantity"]
        worth[name] = row["exposure"]/row["quantity"]
    breaks, matched = [], 0
    for kind in ("POSITION", "CASH"):
        for name in sorted({*ours[kind], *given[kind]}):
            mine, theirs = ours[kind].get(name, ZERO), given[kind].get(name, ZERO)
            if abs(mine-theirs) <= (allowed if kind == "CASH" else ZERO):
                matched += 1
                continue
            unit = worth.get(name) if kind == "POSITION" else valued["cash_value"][name]/book.cash[name] if book.cash.get(name) else Fraction(1) if name == book.base else None
            breaks.append({"kind": kind, "name": name, "books": _text(mine), "statement": _text(theirs), "difference": _text(mine-theirs),
                           "value": None if unit is None else _text((mine-theirs)*unit, 2),
                           "state": "NOT_ON_STATEMENT" if name not in given[kind] else "NOT_IN_BOOKS" if name not in ours[kind] else "DIFFERENT"})
    return {"date": valued["date"].isoformat(), "state": "BREAKS" if breaks else "MATCHED", "matched": matched, "breaks": breaks}
