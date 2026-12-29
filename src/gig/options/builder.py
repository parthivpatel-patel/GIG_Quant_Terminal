"""Read one stored chain, price a structure of whole contracts on it, and search it for a structure that fits a view.

Contracts are European. Each keeps its own quoted volatility when prices or dates are changed.
Buying pays the ask and selling receives the bid; values after that use the middle of the quote.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.stats import norm

from gig import checks
from gig.options.analytics import black_scholes, implied_volatility
from gig.options.books import option_structure
from gig.options.models import higher_order_greeks
from gig.timestamps import aware_timestamp

DAY = 86_400_000_000_000
MAX_LEGS = 8
MAX_CONTRACTS = 10_000
PRICE_MOVES = (-.2, -.1, -.05, 0., .05, .1, .2)
VOLATILITY_MOVES = (-.1, -.05, 0., .05, .1)
LIMITS = ("EUROPEAN_EXERCISE. EACH_CONTRACT_KEEPS_ITS_QUOTED_VOLATILITY. CHANCES_COME_FROM_OPTION_PRICES_AND_ARE_NOT_FORECASTS. "
          "FINANCING_MARGIN_AND_DEPTH_BEYOND_THE_QUOTE_NOT_MODELED")


def _value(spot: np.ndarray, contract: dict[str, Any], rate: float, volatility: float, ttm: float) -> np.ndarray:
    sign, strike = (1. if contract["right"] == "CALL" else -1.), contract["strike"]
    if ttm <= 0:
        return np.maximum(sign*(spot-strike), 0.)
    carry, discount, root = math.exp(-contract["dividend_yield"]*ttm), math.exp(-rate*ttm), volatility*math.sqrt(ttm)
    with np.errstate(divide="ignore"):
        d1 = (np.log(spot/strike)+(rate-contract["dividend_yield"])*ttm)/root+root/2
    return sign*(spot*carry*norm.cdf(sign*d1)-strike*discount*norm.cdf(sign*(d1-root)))


def read_chain(document: dict[str, Any], rate: float) -> dict[str, Any]:
    """Implied volatility and Greeks for every quote. Each expiry's dividend yield follows from its own call and put prices."""
    rate = checks.number(rate, "rate", low=-.2, high=1.)
    spot, now = document["spot"], aware_timestamp(document["event_at"]).value
    groups: dict[str, list[dict[str, Any]]] = {}
    for quote in document["quotes"]:
        groups.setdefault(quote["expiry"], []).append(quote)
    expiries, contracts = [], []
    for expiry, quotes in sorted(groups.items(), key=lambda item: aware_timestamp(item[0]).value):
        days = (aware_timestamp(expiry).value-now)/DAY
        ttm = days/365
        middle = {(q["right"], q["strike"]): (q["bid"]+q["ask"])/2 for q in quotes if q["ask"] > 0}
        pairs = sorted((abs(call-middle["PUT", strike]), strike+math.exp(rate*ttm)*(call-middle["PUT", strike]))
                       for (right, strike), call in middle.items() if right == "CALL" and ("PUT", strike) in middle)
        forward = float(np.median([level for _, level in pairs[:3]])) if pairs else 0.
        dividend = rate-math.log(forward/spot)/ttm if forward > 0 else math.inf
        implied = abs(dividend) <= 1
        if not implied:
            dividend, forward = 0., spot*math.exp(rate*ttm)
        rows = []
        for quote in quotes:
            row = {**quote, "ttm": ttm, "days": days, "dividend_yield": dividend, "middle": (quote["bid"]+quote["ask"])/2, "implied_volatility": None,
                   "delta": None, "state": "NO_VOLATILITY"}
            try:
                volatility = implied_volatility(row["middle"], spot, quote["strike"], rate, dividend, ttm, quote["right"] == "CALL") if quote["ask"] > 0 else 0.
                if volatility > 0:
                    delta = black_scholes(spot, quote["strike"], rate, dividend, volatility, ttm, quote["right"] == "CALL")["delta"]
                    row.update(implied_volatility=volatility, delta=delta, state="AVAILABLE")
            except ValueError:
                pass
            rows.append(row)
        contracts += rows
        # The out-of-the-money side of each strike carries the cleaner volatility.
        smile = sorted((math.log(r["strike"]/forward), r["implied_volatility"]) for r in rows
                       if r["implied_volatility"] and (r["strike"] >= forward) == (r["right"] == "CALL"))
        expiries.append({"expiry": expiry, "days": days, "ttm": ttm, "forward": forward, "dividend_yield": dividend,
                         "dividend_source": "CALL_AND_PUT_PRICES" if implied else "ASSUMED_ZERO",
                         "middle_volatility": float(np.interp(0., [k for k, _ in smile], [v for _, v in smile])) if smile else None, "contracts": len(rows)})
    return {"spot": spot, "rate": rate, "observed_at": document["event_at"], "expiries": expiries, "contracts": contracts}


def _legs(chain: dict[str, Any], legs: Any) -> list[tuple[dict[str, Any], int]]:
    if not isinstance(legs, list) or not 1 <= len(legs) <= MAX_LEGS:
        raise ValueError(f"a structure has 1 to {MAX_LEGS} legs")
    known = {row["contract_id"]: row for row in chain["contracts"]}
    found = []
    for leg in legs:
        if not isinstance(leg, dict) or set(leg) != {"contract_id", "contracts"} or not isinstance(leg["contract_id"], str) or leg["contract_id"] not in known:
            raise ValueError("each leg needs a contract_id from this chain and a number of contracts")
        count, row = checks.integer(leg["contracts"], "contracts", -MAX_CONTRACTS, MAX_CONTRACTS), known[leg["contract_id"]]
        if count == 0 or row["state"] != "AVAILABLE" or (count < 0 and row["bid"] <= 0):
            raise ValueError("a leg needs contracts other than zero, a usable volatility, and a bid if it is sold")
        found.append((row, count))
    if len({row["contract_id"] for row, _ in found}) != len(found):
        raise ValueError("a contract may appear once")
    return found


def greeks(chain: dict[str, Any], held: list[tuple[dict[str, Any], int]], shares: float) -> dict[str, float]:
    """Totals for the whole structure: shares of delta, and value per volatility point and per day."""
    total = {"delta": float(shares), "gamma": 0., "vega_per_point": 0., "theta_per_day": 0., "vanna_per_point": 0., "volga_per_point": 0.}
    for row, count in held:
        size, terms = count*row["multiplier"], (chain["spot"], row["strike"], chain["rate"], row["dividend_yield"], row["implied_volatility"], row["ttm"], row["right"] == "CALL")
        plain, higher = black_scholes(*terms), higher_order_greeks(*terms)
        for name, value in (("delta", plain["delta"]), ("gamma", plain["gamma"]), ("vega_per_point", plain["vega"]), ("theta_per_day", plain["theta"]),
                            ("vanna_per_point", higher["vanna"]/100), ("volga_per_point", higher["volga"]/1e4)):
            total[name] += size*float(value)
    return total


def evaluate(chain: dict[str, Any], legs: Any, *, shares: int = 0, fee: float = 0.) -> dict[str, Any]:
    """Cost, Greeks, profit by price on three dates, the extremes at the first expiry and a table of price and volatility moves."""
    held = _legs(chain, legs)
    shares, fee = checks.integer(shares, "shares", -10**9, 10**9), checks.number(fee, "fee", low=0., high=1e4)
    spot, rate = chain["spot"], chain["rate"]
    first = min(row["ttm"] for row, _ in held)
    expiry = next(row for row in chain["expiries"] if row["ttm"] == first)
    single = all(row["ttm"] == first for row, _ in held)
    entry = [{"contract_id": row["contract_id"], "right": row["right"], "strike": row["strike"], "expiry": row["expiry"], "multiplier": row["multiplier"],
              "contracts": count, "price": row["ask"] if count > 0 else row["bid"], "implied_volatility": row["implied_volatility"],
              "vega_per_point": greeks(chain, [(row, count)], 0.)["vega_per_point"],
              "cost": count*row["multiplier"]*(row["ask"] if count > 0 else row["bid"])} for row, count in held]
    fees = fee*sum(abs(count) for _, count in held)
    paid = math.fsum(row["cost"] for row in entry)+shares*spot+fees

    def profit(prices: np.ndarray, elapsed: float, volatility_move: float = 0.) -> np.ndarray:
        value = shares*prices-paid
        for row, count in held:
            value = value+count*row["multiplier"]*_value(prices, row, rate, max(row["implied_volatility"]+volatility_move, 1e-3), row["ttm"]-elapsed)
        return value

    width = (expiry["middle_volatility"] or held[0][0]["implied_volatility"])*math.sqrt(first)
    knots = np.array(sorted({0., *(row["strike"] for row, _ in held)}))
    if not single:
        knots = np.unique(np.concatenate([knots, np.linspace(0., expiry["forward"]*math.exp(8*max(width, .05)), 8001)]))
    ends = profit(knots, first)
    # Net shares when every call is exercised. Dividends on later calls tilt this slightly; that shows only far beyond the prices searched.
    slope = shares+sum(count*row["multiplier"] for row, count in held if row["right"] == "CALL")
    crossings = [float(k) for k, value in zip(knots, ends, strict=True) if value == 0 and k > 0]
    crossings += [float(knots[i]-ends[i]*(knots[i+1]-knots[i])/(ends[i+1]-ends[i])) for i in range(len(knots)-1) if ends[i]*ends[i+1] < 0]
    if ends[-1]*slope < 0:
        crossings.append(float(knots[-1]-ends[-1]/slope))
    draws = expiry["forward"]*np.exp(-width**2/2+width*norm.ppf((np.arange(4000)+.5)/4000))
    outcome = profit(draws, first)
    reach = max(.1, 3*width)
    axis = np.unique(np.concatenate([np.linspace(spot*math.exp(-reach), spot*math.exp(reach), 81), [spot], [k for k in knots if single and abs(math.log(max(k, 1e-12)/spot)) <= reach]]))
    curves = [profit(axis, elapsed) for elapsed in (0., first/2, first)]
    totals = greeks(chain, held, shares)
    return {"legs": entry, "shares": shares, "entry_cost": paid, "entry_direction": "PAID" if paid > 0 else "RECEIVED" if paid < 0 else "ZERO", "fees": fees,
            "cost_of_crossing": math.fsum(abs(count)*row["multiplier"]*(row["ask"]-row["bid"])/2 for row, count in held),
            "greeks": totals, "shares_to_hedge": -round(totals["delta"]),
            "first_expiry": expiry["expiry"], "days_to_first_expiry": expiry["days"], "one_expiry": single,
            "max_profit": None if slope > 0 else float(ends.max()), "max_profit_state": "UNLIMITED" if slope > 0 else "LIMITED",
            "max_loss": None if slope < 0 else float(max(0., -ends.min())), "max_loss_state": "UNLIMITED" if slope < 0 else "LIMITED",
            "extremes": "EXACT_AT_EXPIRY" if single else "SEARCHED_AT_THE_FIRST_EXPIRY_UP_TO_8_STANDARD_DEVIATIONS", "breakevens": sorted(set(crossings)),
            "chance_of_profit": float((outcome > 0).mean()), "expected_profit": float(outcome.mean()), "distribution_volatility": width/math.sqrt(first),
            "path": [{"price": float(s), "today": float(a), "halfway": float(b), "first_expiry": float(c)} for s, a, b, c in zip(axis, *curves, strict=True)],
            "volatility_moves": list(VOLATILITY_MOVES),
            "moves": [{"price_move": move, "price": spot*(1+move), "profit": [float(profit(np.array([spot*(1+move)]), 0., change)[0]) for change in VOLATILITY_MOVES]}
                      for move in PRICE_MOVES]}


def search(chain: dict[str, Any], expiry: Any, *, move: float = 0., volatility: float | None = None, max_loss: float, max_contracts: int = 10, max_legs: int = 4,
           fee: float = 0.) -> dict[str, Any]:
    """The structure with the highest expected profit if the price ends lognormally around your move with your volatility, and a loss that can never exceed the limit."""
    row = next((item for item in chain["expiries"] if item["expiry"] == expiry), None)
    if row is None:
        raise ValueError("choose an expiry from this chain")
    move = checks.number(move, "move", low=-.9, high=5.)
    level = row["middle_volatility"] if volatility is None else checks.number(volatility, "volatility", positive=True, high=5.)
    if level is None:
        raise ValueError("this expiry has no usable volatility; state your own")
    usable = [c for c in chain["contracts"] if c["expiry"] == expiry and c["state"] == "AVAILABLE" and c["bid"] > 0]
    if len({c["multiplier"] for c in usable}) != 1:
        raise ValueError("the search needs contracts of one size with a bid")
    usable = sorted(usable, key=lambda c: (abs(math.log(c["strike"]/row["forward"])), c["contract_id"]))[:64]
    width = level*math.sqrt(row["ttm"])
    prices = chain["spot"]*(1+move)*np.exp(-width**2/2+width*norm.ppf((np.arange(400)+.5)/400))
    found = option_structure([{"kind": c["right"], "strike": c["strike"], "bid": c["bid"], "ask": c["ask"]} for c in usable], prices.tolist(), max_loss=max_loss,
                             max_contracts=max_contracts, max_legs=max_legs, fee=fee, multiplier=usable[0]["multiplier"])
    names = {(c["right"], c["strike"]): c["contract_id"] for c in usable}
    return {"state": "FOUND" if found["legs"] else "NOTHING_WORTH_ITS_COST", "optimality": found["optimality"], "view_move": move, "view_volatility": level,
            "legs": [{"contract_id": names[leg["kind"], leg["strike"]], "contracts": leg["quantity"]} for leg in found["legs"]],
            "view_expected_profit": found["expected_profit"], "view_chance_of_profit": found["probability_of_profit"]}
