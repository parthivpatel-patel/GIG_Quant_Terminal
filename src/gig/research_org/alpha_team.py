"""Seven specialist roles that search for, challenge and size one long-short factor book.

Each role is a fixed calculation that hands its numbers to the next. No language
model runs, no order is prepared, and nothing starts without a request. Earlier
studies of the same names count against the evidence a new one must show, and
factors that already failed are not proposed again.

Results after approval are judged with betting e-values, which stay valid
however often a proposal is reviewed.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.stats import spearmanr

from gig import checks
from gig.portfolio.construction import ledoit_wolf
from gig.portfolio.dynamic import market_neutral
from gig.research.model_search import discover_factors, recipe_signals

FAMILY_LEVEL = .05
REPLICATIONS = 5000
EVIDENCE_NEEDED = 20.
DEFAULTS: dict[str, Any] = {
    "windows": [5, 10, 20], "horizon": 1, "holdout": .4, "max_selected": 3, "cost_bps": 5., "max_gross": 1., "max_name": .25,
    "risk_aversion": 5., "shortfall_limit": .02, "drawdown_limit": .1, "notional": 1_000_000., "max_participation": .05, "seed": 0}


def settings_from(payload: Any) -> dict[str, Any]:
    if payload is None:
        payload = {}
    if not isinstance(payload, dict) or set(payload)-set(DEFAULTS):
        raise ValueError(f"settings may only set {', '.join(DEFAULTS)}")
    value = {**DEFAULTS, **payload}
    if not isinstance(value["windows"], list) or not 1 <= len(value["windows"]) <= 6:
        raise ValueError("windows must list 1 to 6 lengths")
    number = checks.number
    return {"windows": sorted({checks.integer(w, "windows", 3, 250) for w in value["windows"]}),
            "horizon": checks.integer(value["horizon"], "horizon", 1, 21), "holdout": number(value["holdout"], "holdout", low=.2, high=.6),
            "max_selected": checks.integer(value["max_selected"], "max_selected", 1, 10),
            "cost_bps": number(value["cost_bps"], "cost_bps", low=0., high=500.),
            "max_gross": number(value["max_gross"], "max_gross", positive=True, high=4.),
            "max_name": number(value["max_name"], "max_name", positive=True, high=1.),
            "risk_aversion": number(value["risk_aversion"], "risk_aversion", positive=True, high=1e4),
            "shortfall_limit": number(value["shortfall_limit"], "shortfall_limit", positive=True, high=1.),
            "drawdown_limit": number(value["drawdown_limit"], "drawdown_limit", positive=True, high=1.),
            "notional": number(value["notional"], "notional", positive=True, high=1e12),
            "max_participation": number(value["max_participation"], "max_participation", positive=True, high=.5),
            "seed": checks.integer(value["seed"], "seed", 0, 2**32-1)}


def required_level(attempt: int) -> float:
    """Share of the family error rate given to the k-th study. The shares add up to the family rate."""
    return FAMILY_LEVEL*6/(math.pi*attempt)**2


def _finding(role: str, state: str, summary: str, **numbers: Any) -> dict[str, Any]:
    return {"role": role, "state": state, "summary": summary, "numbers": numbers}


def _forward(returns: np.ndarray, horizon: int) -> np.ndarray:
    """Row t holds the compounded return from t+1 to t+horizon."""
    growth = np.vstack([np.ones(returns.shape[1]), np.cumprod(1+returns, axis=0)])
    return growth[1+horizon:]/growth[1:-horizon]-1


def _correlations(signal: np.ndarray, outcome: np.ndarray) -> np.ndarray:
    values = [spearmanr(a, b).statistic if np.ptp(a) and np.ptp(b) else 0. for a, b in zip(signal, outcome, strict=True)]
    return np.array(values, dtype=float)


def _book(signal: np.ndarray) -> np.ndarray:
    """Equal long and short fifths, half the capital on each side."""
    size = max(1, signal.shape[1]//5)
    order = np.argsort(np.argsort(signal, axis=1, kind="stable"), axis=1, kind="stable")
    return .5*((order >= signal.shape[1]-size).astype(float)-(order < size))/size


def _net_returns(signal: np.ndarray, outcome: np.ndarray, horizon: int, cost_bps: float) -> np.ndarray:
    book = _book(signal)[::horizon]
    traded = np.abs(np.diff(np.vstack([np.zeros(book.shape[1]), book]), axis=0)).sum(axis=1)
    return (book*outcome[::horizon]).sum(axis=1)-traded*cost_bps/1e4


def challenge(recipe: dict[str, Any], returns: np.ndarray, volumes: np.ndarray, settings: dict[str, Any], start: int) -> list[dict[str, Any]]:
    """The Skeptic recomputes the later evidence with its own code and tries to break it."""
    ahead, first = settings["horizon"], max(settings["windows"])
    signal = recipe_signals([recipe], returns, volumes, settings["windows"])[0]
    outcome = _forward(returns, ahead)
    stop = len(returns)-ahead
    later, future = signal[start-first:stop-first], outcome[start:stop]
    ic = _correlations(later, future)
    half = len(ic)//2
    delayed = _correlations(signal[start-1-first:stop-1-first], future)
    without = []
    for name in range(returns.shape[1]):
        kept = np.arange(returns.shape[1]) != name
        without.append(float(_correlations(later[:, kept], future[:, kept]).mean()))
    net = _net_returns(later, future, ahead, settings["cost_bps"])
    probes = np.linspace(start, len(returns)-2, 4).astype(int)
    causal = all(np.array_equal(recipe_signals([recipe], returns[:t+1], volumes[:t+1], settings["windows"])[0][-1], signal[t-first]) for t in probes)
    return [{"check": "Uses no later data", "value": float(causal), "passed": bool(causal)},
            {"check": "Weaker half of later dates", "value": float(min(ic[:half].mean(), ic[half:].mean())),
             "passed": bool(min(ic[:half].mean(), ic[half:].mean()) > 0)},
            {"check": "One day late", "value": float(delayed.mean()), "passed": bool(delayed.mean() > 0)},
            {"check": "Without its best name", "value": min(without), "passed": bool(min(without) > 0)},
            {"check": "Mean return after costs", "value": float(net.mean()), "passed": bool(net.mean() > 0)}]


def combined_signal(recipes: list[dict[str, Any]], returns: np.ndarray, volumes: np.ndarray, windows: list[int]) -> np.ndarray:
    return recipe_signals(recipes, returns, volumes, windows).mean(axis=0)


def size_book(survivors: list[dict[str, Any]], skill: float, panel: dict[str, Any], settings: dict[str, Any],
              findings: list[dict[str, Any]], *, current: list[float] | None = None) -> tuple[list[dict[str, Any]], str, str]:
    """Portfolio, risk and execution roles for the latest date. Returns positions, or none with the reason.

    ``current`` holds the weights already owned, so that only changes pay costs.
    """
    returns, volumes, names = np.array(panel["returns"]), np.array(panel["volumes"]), panel["instruments"]
    ahead = settings["horizon"]
    signal = combined_signal([row["recipe"] for row in survivors], returns, volumes, settings["windows"])[-1]
    spread = float(signal.std())
    if spread <= 0:
        return [], "NO_POSITION", "The surviving factors give every name the same score today."
    recent = returns[-250:]
    covariance = ahead*np.array(ledoit_wolf(recent)["covariance"])
    alpha = skill*np.sqrt(np.diag(covariance))*(signal-signal.mean())/spread
    built = market_neutral(alpha.tolist(), covariance.tolist(), linear_costs=[settings["cost_bps"]/1e4]*len(names), current_weights=current, max_gross=settings["max_gross"],
                           max_name=settings["max_name"], risk_aversion=settings["risk_aversion"])
    weights = np.array(built["weights"])
    findings.append(_finding("Portfolio researcher", "PASSED" if np.any(weights) else "STOPPED",
                             f"{built['longs']} longs and {built['shorts']} shorts, dollar neutral." if np.any(weights) else "Costs exceed the expected return of every trade.",
                             gross=built["gross"], net=built["net"], expected_return=built["expected_return"], expected_cost=built["expected_cost"]))
    if not np.any(weights):
        return [], "NOT_WORTH_ITS_COSTS", "The best book after costs is empty."

    past = np.sort(returns @ weights)
    shortfall = max(0., -float(past[:max(1, math.ceil(.025*len(past)))].mean()))
    scale = min(1., settings["shortfall_limit"]/shortfall) if shortfall > 0 else 1.
    weights = weights*scale
    findings.append(_finding("Risk officer", "PASSED" if scale == 1 else "REDUCED",
                             "Daily expected shortfall is inside the limit." if scale == 1 else f"The book was cut to {scale:.0%} to meet the shortfall limit.",
                             daily_shortfall=shortfall*scale, limit=settings["shortfall_limit"], worst_day=float(past[0])*scale, scale=scale))
    volume = np.array(panel["average_dollar_volume"])
    allowed = settings["max_participation"]*volume
    with np.errstate(divide="ignore"):
        capacity = float(np.min(np.where(weights != 0, allowed/np.maximum(np.abs(weights), 1e-300), np.inf)))
    notional = min(settings["notional"], capacity)
    if notional <= 0:
        findings.append(_finding("Execution researcher", "STOPPED", "A name in the book has no traded volume.", capacity=capacity))
        return [], "NOT_TRADABLE", "The book needs a name with no recent volume."
    findings.append(_finding("Execution researcher", "PASSED" if notional == settings["notional"] else "REDUCED",
                             f"One day's trading supports {capacity:,.0f} at the participation limit.", capacity=capacity, notional=notional,
                             requested=settings["notional"]))
    positions = [{"instrument": name, "score": float(s), "weight": float(w), "notional": float(w*notional), "share_of_daily_volume":
                          float(abs(w)*notional/v) if v > 0 else None} for name, s, w, v in zip(names, signal, weights, volume, strict=True)]
    return positions, "PROPOSED", "Ready for a person to approve tracking. Nothing is traded."


def study(panel: dict[str, Any], settings: dict[str, Any], *, earlier_studies: int, refuted: list[str]) -> dict[str, Any]:
    """Run the roles in order. A role that finds nothing usable ends the study."""
    returns, volumes = np.array(panel["returns"]), np.array(panel["volumes"])
    names, attempt = panel["instruments"], 1+checks.integer(earlier_studies, "earlier_studies", 0, 10_000)
    level = required_level(attempt)
    findings = [_finding("Data steward", "PASSED", f"{len(names)} names on {len(returns)} shared dates.", names=len(names), dates=len(returns),
                         dropped_dates=panel["dropped_dates"], excluded_members=len(panel["excluded_members"]))]
    body: dict[str, Any] = {"settings": settings, "attempt": attempt, "required_level": level, "refuted_factors_skipped": refuted,
                            "findings": findings, "challenges": [], "factors": [], "positions": [], "trading_approved": False,
                            "classification": "MODEL_ESTIMATE"}

    def finish(verdict: str, reason: str) -> dict[str, Any]:
        findings.append(_finding("Director", verdict, reason))
        return {**body, "verdict": verdict, "reason": reason}

    if level*(1+REPLICATIONS) < 1:
        return finish("EVIDENCE_BUDGET_SPENT", f"These later dates were already used by {attempt-1} studies. Wait for new dates.")
    found = discover_factors(returns, volumes=volumes, replications=REPLICATIONS, exclude=refuted,
                             **{k: settings[k] for k in ("windows", "horizon", "holdout", "max_selected", "seed")})
    body["factors"] = found["factors"]
    body["holdout"] = {"first": panel["timestamps"][found["holdout_start"]], "last": panel["timestamps"][-1], "dates": found["holdout_periods"]}
    held = [row for row in found["factors"] if row["holdout_adjusted_p"] <= level]
    findings.append(_finding("Factor researcher", "PASSED" if held else "STOPPED",
                             f"{len(held)} of {len(found['factors'])} selected factors held up on later dates, from {found['candidates']} candidates.",
                             candidates=found["candidates"], selected=len(found["factors"]), held_up=len(held), best_later_ic=found["best_holdout_ic"]))
    if not held:
        return finish("NO_FACTOR_HELD_UP", f"No factor reached the required level of {level:.2g} on later dates.")
    survivors = []
    for row in held:
        tests = challenge(row["recipe"], returns, volumes, settings, found["holdout_start"])
        body["challenges"].extend({"factor": row["factor"], **test} for test in tests)
        if all(test["passed"] for test in tests):
            survivors.append(row)
    findings.append(_finding("Skeptic", "PASSED" if survivors else "STOPPED", f"{len(survivors)} of {len(held)} factors survived every challenge.",
                             challenged=len(held), survived=len(survivors)))
    if not survivors:
        return finish("SKEPTIC_REJECTED", "Every factor failed at least one challenge.")
    body["survivors"] = [{k: row[k] for k in ("factor", "direction", "holdout_ic", "holdout_adjusted_p", "recipe")} for row in survivors]

    # Half the later correlation is kept, because the best of several factors is flattered by selection.
    body["expected_ic"] = .5*float(np.mean([row["holdout_ic"] for row in survivors]))
    body["positions"], verdict, reason = size_book(body["survivors"], body["expected_ic"], panel, settings, findings)
    if body["positions"]:
        # The first row a later review needs, so that every window is full on the decision date.
        body["decision_at"], body["review_from"] = panel["timestamps"][-1], panel["timestamps"][-2-max(settings["windows"])]
        # Average growth of a well-chosen bet is half the squared ratio of edge to noise.
        wait = 2*math.log(EVIDENCE_NEEDED)*settings["horizon"]/((len(names)-1)*body["expected_ic"]**2)
        body["typical_dates_to_confirm"], body["typical_dates_to_notice_failure"] = math.ceil(wait), math.ceil(4*wait)
    return finish(verdict, reason)


def _wager(values: np.ndarray, centre: float, spread: float) -> np.ndarray:
    """Running evidence against a mean of zero or less, for values no lower than about -1.

    Each stake uses only earlier values, so the product is a fair bet when the
    mean is zero and grows only when it is positive.
    """
    evidence, total, square, count, path = 0., centre*10, (spread**2+centre**2)*10, 10., []
    for value in values:
        mean = total/count
        stake = min(max(mean/max(square/count, 1e-12), 0.), .5)
        evidence += math.log1p(stake*value)
        path.append(evidence)
        total, square, count = total+value, square+value*value, count+1
    return np.array(path)


def review(proposal: dict[str, Any], panel: dict[str, Any], *, watch_from: str | None = None) -> dict[str, Any]:
    """Score an approved proposal only on outcomes after its decision date.

    Once confirmed, the case against it restarts at ``watch_from``, so an early
    good run cannot hide a later decay.
    """
    settings, names = proposal["settings"], panel["instruments"]
    returns, volumes, stamps = np.array(panel["returns"]), np.array(panel["volumes"]), panel["timestamps"]
    if names != [row["instrument"] for row in proposal["positions"]]:
        raise ValueError("review needs the same names as the proposal")
    if proposal["decision_at"] not in stamps:
        raise ValueError("review window must include the decision date")
    start, ahead, first = stamps.index(proposal["decision_at"]), settings["horizon"], max(settings["windows"])
    stop = len(returns)-ahead
    if stop <= start:
        gaps = panel["dropped_dates"]
        return {"state": "WAITING", "new_dates": 0, "dropped_dates": gaps, "reason": "No outcome has completed since the decision." if not gaps else
                f"No date since the decision has a bar for every name. {gaps} dates were dropped."}
    signal = combined_signal([row["recipe"] for row in proposal["survivors"]], returns, volumes, settings["windows"])[start-first:stop-first]
    future = _forward(returns, ahead)[start:stop]
    # Overlapping outcomes are not separate bets, so only every horizon-th date counts.
    ic = _correlations(signal, future)[::ahead]
    net = _net_returns(signal, future, ahead, settings["cost_bps"])
    noise, target = 1/math.sqrt(len(names)-1), proposal["expected_ic"]
    working = _wager(ic, target, noise)
    decided = stamps[start:stop:ahead]
    watched = ic[sum(watch_from is not None and stamp < watch_from for stamp in decided):]
    failing = _wager(.5*target-watched, .5*target, noise)
    wealth = np.cumprod(1+net)
    fall = float((1-wealth/np.maximum.accumulate(np.maximum(wealth, 1.))).max())
    proof, doubt = (float(math.exp(min(path.max(initial=0.), 700.))) for path in (working, failing))
    if fall >= settings["drawdown_limit"]:
        state, reason = "FAILED", f"The tracked book fell {fall:.1%}, past its limit."
    elif doubt >= EVIDENCE_NEEDED:
        state, reason = "FAILED", "Later correlations are below half of what was expected."
    elif proof >= EVIDENCE_NEEDED:
        state, reason = "CONFIRMED", "Later correlations are above zero beyond chance."
    else:
        state, reason = "UNDECIDED", "More dates are needed."
    return {"state": state, "reason": reason, "new_dates": len(ic), "last_date": stamps[stop-1+ahead], "mean_ic": float(ic.mean()),
            "expected_ic": target, "evidence_it_works": proof, "evidence_it_fails": doubt, "evidence_needed": EVIDENCE_NEEDED,
            "net_return": float(wealth[-1]-1), "largest_fall": fall, "dropped_dates": panel["dropped_dates"],
            "path": [{"date": decided[i], "cumulative_ic": float(total), "net_wealth": float(value)}
                     for i, (total, value) in list(enumerate(zip(np.cumsum(ic), wealth, strict=True)))[-250:]]}
