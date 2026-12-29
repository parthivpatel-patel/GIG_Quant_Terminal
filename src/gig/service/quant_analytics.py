"""Registry of stateless quantitative research calculators.

One declaration per analysis drives the HTTP contract, the generated
workbench option and its example. Calculators only transform the request:
they read no account, place no order and persist nothing.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from gig.data import bars
from gig.execution import adaptive, schedule
from gig.microstructure import liquidity, order_replay, profile, spreads
from gig.microstructure.order_flow import authored_flow, match
from gig.options import books, exotics
from gig.options import models as option_models
from gig.portfolio import allocation, construction, dynamic, fund_accounting, rebalance
from gig.research import (
    bootstrap,
    cross_section,
    event_driven,
    macro,
    model_search,
    online,
    overfitting,
    volatility_strategies,
)
from gig.risk import analytics as risk_analytics
from gig.risk import institutional, stress, var_models
from gig.risk.book import book_risk


@dataclass(frozen=True)
class Analysis:
    key: str
    label: str
    function: Callable[..., dict]
    required: tuple[str, ...]
    optional: tuple[str, ...]
    headline: tuple[tuple[str, str], ...]
    scope: str
    example: dict[str, Any]


RESEARCH_ONLY = " Research estimate on the inputs you supply; no order, allocation or trading approval."
_COV = [[.04, .018, .006, .002], [.018, .0625, .01, .004], [.006, .01, .0225, .003], [.002, .004, .003, .01]]
_RETURNS = [[.012, .008, -.004, .001], [-.02, -.031, .006, .002], [.007, .011, .002, -.001], [.015, .02, -.003, .0],
            [-.009, -.012, .008, .003], [.003, .001, .001, .002], [-.026, -.04, .011, .001], [.018, .022, -.006, -.002],
            [.004, .009, .0, .001], [-.011, -.006, .004, .002], [.021, .027, -.008, .0], [-.005, -.013, .003, .001],
            [.009, .004, .002, -.001], [-.016, -.022, .007, .003], [.011, .017, -.002, .0], [.002, -.003, .001, .001],
            [-.03, -.045, .012, .002], [.014, .019, -.005, -.001], [.006, .01, -.001, .001], [-.008, -.004, .005, .002]]
_SERIES = [row[0] for row in _RETURNS]+[.005, -.013, .008, -.021, .01, .003, -.007, .016, -.002, .004, -.035, .012]
_SMILE_K = [-.4, -.3, -.2, -.1, 0., .1, .2, .3, .4]
_SMILE_W = [.0854, .0721, .0592, .0472, .0378, .0338, .0352, .0392, .0441]
_LOCAL_VOL_K = [-.4, -.2, 0., .2, .4]
_LOCAL_VOL_EXPIRIES = [.25, .5, 1.]
_LOCAL_VOL_VARIANCE = [[.04*expiry for _ in _LOCAL_VOL_K] for expiry in _LOCAL_VOL_EXPIRIES]
_SABR_FORWARD, _SABR_TTM, _SABR_BETA = 100., .75, .6
_SABR_STRIKES = [75., 85., 90., 95., 100., 105., 110., 120., 130.]
# GIG-authored Hagan synthetic slice, fixed as input data so generated assets
# do not depend on platform/library last-bit differences. Not observed quotes.
_SABR_VOLS = [.08285466391622676, .06210181870307818, .052183554059475605,
              .042808216276399635, .03537961901289974, .033741892061686395,
              .037439733297025844, .047935864430108506, .057930054941382085]
# Black-Scholes values at 25% volatility, spot 100, rate 3%, six months: a synthetic strip.
_STRIKES = [60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160]
_PUTS = [.0057, .094, .644, 2.4509, 6.2715, 12.2609, 19.9803, 28.7972, 38.1977, 47.8689, 57.6531]
_CALLS = [40.8989, 31.1362, 21.8351, 13.7908, 7.7603, 3.8986, 1.7669, .7326, .282, .1021, .0352]
_TRADES = [{"timestamp_ns": 1_000_000_000*t, "price": p, "size": s}
           for t, p, s in ((1, 100., 200), (2, 100.02, 100), (4, 99.98, 300), (61, 100.05, 150), (63, 100.1, 250),
                           (118, 100.08, 100), (125, 100.2, 400), (190, 100.15, 200))]
_BARS = [{"timestamp_ns": 86_400_000_000_000*d, "open": o, "high": h, "low": low, "close": c, "volume": v}
         for d, o, h, low, c, v in ((1, 100, 101, 99.5, 100.5, 1000), (2, 100.5, 102, 100, 101.5, 1200),
                                    (3, 101.5, 101.8, 100.9, 101, 900), (4, 101, 103, 100.8, 102.6, 1500),
                                    (5, 102.6, 102.9, 99, 99.4, 0), (8, 99.4, 100.2, 104, 100, 1100))]
# Fixed synthetic daily returns with power-law tails, for the tail example only.
_RANKS = [((i*37) % 251+.5)/251 for i in range(251)]
_TAIL = [round(.02*((1-u)**-.25-u**-.25), 6) for u in _RANKS]
# Fixed synthetic trades: signs, sizes and prices built from known permanent and transitory costs.
_SIGNS = [1 if (i*i*7+i*3) % 11 < 5 else -1 for i in range(80)]
_SIZES = [100*(1+(i*13) % 7) for i in range(80)]
_PRINTS = [round(50+.004*sum(_SIGNS[:i+1])+.006*_SIGNS[i]+.001*((i*29) % 5-2), 4) for i in range(80)]
_ORDERS = [.002*(1+(i*17) % 40) for i in range(40)]
_ORDER_IMPACT = [round(.02*.9*v**.55*(1+.3*((i*7) % 5-2)/2), 6) for i, v in enumerate(_ORDERS)]
_FORECASTS = [round(.01*((i*31) % 17-8)/8, 5) for i in range(160)]
_OUTCOMES = [round(f+.02*((i*53) % 37-18)/18*(1+(i > 90)), 5) for i, f in enumerate(_FORECASTS)]
# Fixed synthetic daily returns with slow volatility waves, for the volatility comparison only.
_WAVES = [round(.012*(1+.5*(((i//40) % 3)-1))*((i*37) % 23-11)/7, 6) for i in range(420)]


def _noise(seed: int, count: int) -> list[float]:
    """Fixed pseudo-random numbers in (-1, 1) for examples only."""
    values = []
    for _ in range(count):
        seed = (seed*48271) % 2147483647
        values.append(round(2*seed/2147483647-1, 6))
    return values


def _event_panel() -> dict[str, Any]:
    """Fixed synthetic names with a jump and a five-day drift in the direction of each surprise."""
    noise = [_noise(11+2*k, 260) for k in range(6)]
    rows = [[.01*noise[0][t]*(.6+.2*k)+.008*noise[k][t] for k in range(6)] for t in range(260)]
    events: list[dict[str, Any]] = []
    for i in range(29):
        side = -1 if (i*i+i//3) % 2 else 1
        events.append({"period": 45+7*i, "asset": (i*5) % 6, "surprise": side*(1+(i*3) % 4)/2})
        for day in range(6):
            rows[45+7*i+day][(i*5) % 6] += side*(.004 if day else .02)
    return {"returns": [[round(x, 6) for x in row] for row in rows], "events": events}


def _basket_panel() -> list[list[float]]:
    """Fixed synthetic names, the third held near the average of the first two."""
    a, b, c, gap, rows = _noise(13, 420), _noise(17, 420), _noise(19, 420), 0., []
    for t in range(420):
        before, gap = gap, .85*gap+.008*c[t]
        rows.append([round(.01*a[t], 6), round(.01*b[t], 6), round(.005*a[t]+.005*b[t]+gap-before, 6)])
    return rows


def _lead_pair() -> dict[str, Any]:
    """One fixed synthetic path seen at uneven times, the second series two seconds late."""
    steps, own, path, other = _noise(23, 1300), _noise(29, 1300), [0.], [0.]
    for t in range(1300):
        path.append(path[-1]+.0004*steps[t])
        other.append(other[-1]+.0001*own[t])
    first, second = [t for t in range(10, 1300) if t*t % 7 in (1, 2)], [t for t in range(10, 1300) if t*t % 11 in (3, 5)]
    return {"first_times": first, "first_prices": [round(100*math.exp(path[t]), 5) for t in first],
            "second_times": second, "second_prices": [round(50*math.exp(path[t-2]+other[t]), 5) for t in second]}


def _member_panel() -> list[list[float]]:
    """Fixed synthetic index members that share one market move."""
    market, own = _noise(31, 300), [_noise(37+2*k, 300) for k in range(5)]
    return [[round((.008+.001*k)*market[t]+(.012+.002*k)*own[k][t], 6) for k in range(5)] for t in range(300)]


def _volatility_waves(count: int = 700) -> dict[str, Any]:
    """Fixed synthetic returns with slow swings in volatility, and quotes a little above the volatility then in force."""
    noise = _noise(41, count)
    level = [.014+.008*(((t//35)*5) % 7-3)/3 for t in range(count)]
    return {"returns": [round(level[t]*noise[t], 6) for t in range(count)],
            "implied": [round(level[t]*.5774*15.875*(1.12+.05*(((t//21)*3) % 5-2)/2), 6) for t in range(count)]}


def _futures_curve(count: int = 500) -> dict[str, Any]:
    """Fixed synthetic volatility index with two futures that sit above it when it is calm."""
    noise, spot, rows = _noise(43, count), 17., []
    for t in range(count):
        spot = max(9., spot+.05*(17-spot)+1.4*noise[t])
        days = 21-t % 21
        front, second = (spot+(18.5-spot)*d/(d+25)+.035*d for d in (days, days+21))
        rows.append((round(spot, 4), round(front, 4), round(second, 4), days))
    spots, fronts, seconds, left = (list(column) for column in zip(*rows, strict=True))
    return {"spot": spots, "front": fronts, "second": seconds, "days_to_expiry": left}


def _smile_quotes() -> list[dict[str, Any]]:
    """Two fixed synthetic smiles. One quote on each is moved away from its neighbours."""
    strikes, slices = [round(-.3+.05*i, 2) for i in range(13)], []
    for ttm, base, odd, shift in ((.25, .2, 4, .015), (.5, .21, 8, -.012)):
        middle = [base-.12*k+.35*k*k+(shift if i == odd else .0004*((i*7) % 5-2)) for i, k in enumerate(strikes)]
        slices.append({"ttm": ttm, "log_moneyness": strikes, "bid_volatilities": [round(v-.002, 6) for v in middle],
                       "ask_volatilities": [round(v+.002, 6) for v in middle]})
    return slices


def _held_book() -> dict[str, Any]:
    """Synthetic returns of six held names that share one driver, two of them held short. The fourth trades thinly."""
    shocks, returns = _noise(47, 7*260), []
    for t in range(260):
        common, *own = shocks[7*t:7*t+7]
        returns.append([round(.008*(.6+.15*k)*common+.011*own[k], 6) for k in range(6)])
    return {"returns": returns, "shares": [4000, 2500, -3000, 1500, 5200, -900], "prices": [52.4, 118.1, 47.25, 203.6, 31.9, 88.0],
            "dollar_volumes": [2.4e7, 6.1e7, 1.8e7, 4e5, 9e6, 3.3e7], "names": [f"SYN{k}" for k in range(401, 407)], "cash": 250_000,
            "loss_limit": 15_000, "max_name": .3, "max_gross": 1.2, "max_exit_days": 5}


def _reversal_panel(periods: int = 260, names: int = 12) -> list[list[float]]:
    """Synthetic returns in which part of each name's last five days is given back."""
    shocks = _noise(11, periods*names)
    panel: list[list[float]] = []
    for t in range(periods):
        past = [math.fsum(row[j] for row in panel[-5:]) for j in range(names)]
        panel.append([round(.012*shocks[t*names+j]-.12*past[j], 6) for j in range(names)])
    return panel


_FEATURES = [list(row) for row in zip(_noise(3, 240), _noise(5, 240), _noise(7, 240), strict=True)]
_TARGET = [round(.6*row[0]-.3*row[1]+.5*e, 6) for row, e in zip(_FEATURES, _noise(13, 240), strict=True)]
_FEATURE_NAMES = ["momentum", "reversal", "noise"]
_EVENTS = _event_panel()
_WAVED = _volatility_waves()


def _declare(*rows: Analysis) -> dict[str, Analysis]:
    return {row.key: row for row in rows}


ANALYSES = _declare(
    Analysis("ledoit-wolf", "Covariance shrinkage (Ledoit-Wolf)", construction.ledoit_wolf, ("returns",), (),
             (("Shrinkage intensity", "shrinkage"), ("Condition number", "condition_number")),
             "Shrink a sample covariance toward a scaled identity. 2-2,000 rows of 2-64 assets." + RESEARCH_ONLY,
             {"returns": _RETURNS}),
    Analysis("hierarchical-risk-parity", "Hierarchical risk parity", construction.hierarchical_risk_parity,
             ("covariance",), (), (("Portfolio volatility", "volatility"), ("Inverse-variance volatility", "inverse_variance_volatility")),
             "Cluster assets by correlation and split risk down the tree without inverting the covariance. "
             "2-64 assets, positive definite covariance." + RESEARCH_ONLY, {"covariance": _COV}),
    Analysis("minimum-cvar", "Minimum-CVaR allocation", construction.minimum_cvar, ("scenarios",),
             ("confidence", "max_weight", "minimum_return"),
             (("Tail loss (CVaR)", "cvar"), ("Equal-weight CVaR", "equal_weight_cvar"), ("Expected return", "expected_return")),
             "Long-only fully invested weights minimizing expected tail loss over your return scenarios. "
             "In-sample scenarios only; no out-of-sample claim." + RESEARCH_ONLY,
             {"scenarios": _RETURNS, "confidence": .9, "max_weight": .6}),
    Analysis("efficient-frontier", "Efficient frontier (long-only)", construction.efficient_frontier,
             ("expected_returns", "covariance"), ("points", "max_weight"), (("Assets", "assets"),),
             "Minimum-variance portfolios across attainable returns under a weight cap. Expected returns are "
             "your assumptions, not forecast evidence." + RESEARCH_ONLY,
             {"expected_returns": [.08, .1, .05, .03], "covariance": _COV, "points": 6, "max_weight": .7}),
    Analysis("factor-neutral", "Factor-neutral allocation", construction.factor_neutral,
             ("covariance", "factor_exposures"), ("factor_targets", "max_weight"),
             (("Portfolio volatility", "volatility"), ("Maximum factor residual", "max_absolute_factor_residual")),
             "Long-only minimum variance under exact caller-supplied factor targets. Infeasible targets are refused, "
             "not relaxed or replaced with a guessed target. The example is authored synthetic input, not market data."
             + RESEARCH_ONLY,
             {"covariance": [[.01, 0., 0.], [0., .04, 0.], [0., 0., .09]],
              "factor_exposures": [[1.], [-1.], [0.]]}),
    Analysis("parametric-var", "Parametric VaR and components", var_models.parametric, ("weights", "covariance"),
             ("mean", "confidence", "horizon"), (("Value at risk", "var"), ("Expected shortfall", "expected_shortfall")),
             "Normal value at risk and expected shortfall with per-asset components that sum to the total. "
             "Losses are positive." + RESEARCH_ONLY,
             {"weights": [400000, 300000, 200000, 100000], "covariance": [[v/252 for v in row] for row in _COV],
              "confidence": .99, "horizon": 10}),
    Analysis("cornish-fisher-var", "Cornish-Fisher VaR", var_models.cornish_fisher, ("returns",), ("confidence",),
             (("Adjusted VaR", "var"), ("Normal VaR", "normal_var"), ("Historical VaR", "historical_var")),
             "Adjust the normal quantile for skewness and kurtosis of one return series (30-5,000 values). The "
             "result states whether the expansion is still a valid quantile function." + RESEARCH_ONLY,
             {"returns": _SERIES, "confidence": .95}),
    Analysis("historical-var-components", "Scenario VaR and tail contributions", var_models.historical_components,
             ("asset_returns", "weights"), ("confidence",),
             (("Value at risk", "var"), ("Expected shortfall", "expected_shortfall"), ("Worst scenario loss", "worst_loss")),
             "Scenario value at risk and expected shortfall with each asset's exact share of the tail loss. "
             "20-5,000 scenarios." + RESEARCH_ONLY,
             {"asset_returns": _RETURNS, "weights": [.4, .3, .2, .1], "confidence": .9}),
    Analysis("monte-carlo-var", "Monte Carlo VaR", var_models.monte_carlo, ("weights", "covariance"),
             ("mean", "confidence", "horizon", "paths", "seed", "degrees_of_freedom"),
             (("Value at risk", "var"), ("Expected shortfall", "expected_shortfall")),
             "Seeded Gaussian or covariance-matched Student-t simulation. Sampling error is not estimated; rerun "
             "with other seeds." + RESEARCH_ONLY,
             {"weights": [.4, .3, .2, .1], "covariance": _COV, "confidence": .99, "paths": 20000, "seed": 7,
              "degrees_of_freedom": 5}),
    Analysis("var-backtest", "VaR exception backtest", var_models.backtest, ("returns", "var_forecasts"),
             ("confidence",),
             (("Exceptions", "exceptions"), ("Expected exceptions", "expected_exceptions"),
              ("Kupiec p-value", "kupiec_p_value"), ("Zone", "basel_style_zone")),
             "Kupiec coverage, Christoffersen independence and a Basel-style zone for forecasts made before each "
             "return. Asymptotic tests with low power in short samples." + RESEARCH_ONLY,
             {"returns": _SERIES, "var_forecasts": [.025]*len(_SERIES), "confidence": .95}),
    Analysis("almgren-chriss", "Optimal execution schedule (Almgren-Chriss)", schedule.almgren_chriss,
             ("shares", "horizon", "intervals", "volatility", "temporary_impact"),
             ("permanent_impact", "fixed_cost", "risk_aversion", "frontier"),
             (("Expected cost", "expected_cost"), ("Cost standard deviation", "cost_standard_deviation"),
              ("Even-schedule expected cost", "uniform_expected_cost")),
             "Mean-variance optimal liquidation under linear impact and an arithmetic price. Impact and volatility "
             "are your assumptions; fills are assumed certain." + RESEARCH_ONLY,
             {"shares": 1000000, "horizon": 5, "intervals": 5, "volatility": .95, "temporary_impact": 2.5e-6,
              "permanent_impact": 2.5e-7, "fixed_cost": .0625, "risk_aversion": 2e-6, "frontier": [0, 1e-6, 1e-5]}),
    Analysis("participation-schedule", "Volume participation schedule", schedule.participation_schedule,
             ("shares", "volumes"), ("max_participation",),
             (("Scheduled shares", "scheduled_shares"), ("Unfilled shares", "unfilled_shares")),
             "Whole-share slices proportional to your volume forecast, capped at a participation rate. Shares the "
             "cap cannot place are reported unfilled." + RESEARCH_ONLY,
             {"shares": 50000, "volumes": [120000, 80000, 60000, 70000, 150000], "max_participation": .1}),
    Analysis("shortfall-simulation", "Implementation shortfall simulation", schedule.simulate_shortfall,
             ("trades", "interval", "volatility", "temporary_impact"),
             ("permanent_impact", "fixed_cost", "paths", "seed"),
             (("Mean shortfall", "mean"), ("Standard error", "standard_error"), ("Analytic expected cost", "analytic_expected_cost")),
             "Seeded simulation of any schedule under the Almgren-Chriss price model, beside its analytic moments. "
             "Simulated, not observed execution." + RESEARCH_ONLY,
             {"trades": [300000, 250000, 200000, 150000, 100000], "interval": 1, "volatility": .95,
              "temporary_impact": 2.5e-6, "permanent_impact": 2.5e-7, "fixed_cost": .0625, "paths": 10000, "seed": 7}),
    Analysis("american-option", "American option (binomial tree)", option_models.american_binomial,
             ("spot", "strike"), ("rate", "div", "vol", "ttm", "call", "steps"),
             (("American value", "price"), ("Early-exercise premium", "early_exercise_premium"),
              ("European Black-Scholes value", "black_scholes_price")),
             "American and European values on one Cox-Ross-Rubinstein tree with the exercise boundary. Continuous "
             "dividend yield only." + RESEARCH_ONLY,
             {"spot": 100, "strike": 105, "rate": .05, "div": .02, "vol": .25, "ttm": .75, "call": False, "steps": 400}),
    Analysis("option-greeks-advanced", "Second-order option Greeks", option_models.higher_order_greeks,
             ("spot", "strike"), ("rate", "div", "vol", "ttm", "call"),
             (("Vanna", "vanna"), ("Volga", "volga"), ("Charm", "charm")),
             "Closed-form vanna, volga, charm, speed and zomma in raw units (per 1.00 volatility, per year)."
             + RESEARCH_ONLY, {"spot": 100, "strike": 110, "rate": .03, "div": .01, "vol": .22, "ttm": .5, "call": True}),
    Analysis("svi-smile", "SVI smile fit and arbitrage checks", option_models.fit_svi,
             ("log_moneyness", "total_variance"), (), (("Fit error (RMSE)", "root_mean_square_error"),),
             "Fit one expiry's total implied variance with raw SVI, then check the butterfly condition, wing slopes "
             "and implied density. A local fit; not an arbitrage-constrained calibration." + RESEARCH_ONLY,
             {"log_moneyness": _SMILE_K, "total_variance": _SMILE_W}),
    Analysis("dupire-local-vol", "Dupire local volatility", option_models.dupire_local_vol,
             ("expiries", "log_moneyness", "total_variance"), (),
             (("Interior grid points", "interior_points"),),
             "Derive local volatility on a supplied total-variance grid using second-order nonuniform "
             "differences. Calendar-decreasing or butterfly-negative interiors are refused; no interpolation." +
             RESEARCH_ONLY,
             {"expiries": _LOCAL_VOL_EXPIRIES, "log_moneyness": _LOCAL_VOL_K,
              "total_variance": _LOCAL_VOL_VARIANCE}),
    Analysis("sabr-smile", "SABR smile calibration", option_models.fit_sabr,
             ("forward", "strikes", "implied_volatilities", "ttm"), ("beta",),
             (("Fit error (RMSE)", "root_mean_square_error"),),
             "Fit Hagan lognormal SABR alpha/rho/nu to one caller-supplied volatility slice with beta fixed. "
             "Deterministic bounded local least squares; no market quotes or allocation approval." + RESEARCH_ONLY,
             {"forward": _SABR_FORWARD, "strikes": _SABR_STRIKES,
              "implied_volatilities": _SABR_VOLS, "ttm": _SABR_TTM, "beta": _SABR_BETA}),
    Analysis("variance-swap", "Variance swap replication", option_models.variance_swap_strike,
             ("strikes", "put_prices", "call_prices", "forward", "rate", "ttm"), (),
             (("Fair volatility", "fair_volatility"), ("Fair variance", "fair_variance")),
             "Fair variance from an out-of-the-money option strip. Edge-strike shares show how much the truncated "
             "wings matter." + RESEARCH_ONLY,
             {"strikes": _STRIKES, "put_prices": _PUTS, "call_prices": _CALLS, "forward": 101.5113, "rate": .03, "ttm": .5}),
    Analysis("backtest-overfitting", "Probability of backtest overfitting", overfitting.probability_of_backtest_overfitting,
             ("performance",), ("partitions",),
             (("Probability of backtest overfitting", "probability_of_backtest_overfitting"),
              ("Out-of-sample loss probability", "out_of_sample_loss_probability")),
             "How often the best in-sample trial lands in the bottom half out of sample, across all balanced "
             "splits. Measures selection risk among the trials you supply, not profitability." + RESEARCH_ONLY,
             {"performance": _RETURNS, "partitions": 4}),
    Analysis("track-record-length", "Minimum track record length", overfitting.minimum_track_record_length,
             ("sharpe",), ("benchmark", "skew", "kurtosis", "confidence"), (("Observations needed", "whole_observations"),),
             "Observations needed before a per-period Sharpe ratio exceeds a benchmark at a confidence. Assumes one "
             "unselected trial and stationary returns." + RESEARCH_ONLY,
             {"sharpe": .1, "benchmark": 0, "skew": -.5, "kurtosis": 5, "confidence": .95}),
    Analysis("fama-macbeth", "Fama-MacBeth regression", cross_section.fama_macbeth, ("returns", "exposures"), ("lags",),
             (("Periods", "periods"), ("Average R-squared", "average_r_squared")),
             "Period-by-period regression of returns on exposures with Newey-West standard errors on the average "
             "slopes. Balanced panel; exposures must predate each return." + RESEARCH_ONLY,
             {"returns": [row[:4] for row in _RETURNS[:8]],
              "exposures": [[[(a*7+t*3) % 5/5-.4] for a in range(4)] for t in range(8)], "lags": 1}),
    Analysis("trade-bars", "Bars from trade prints", bars.aggregate_trades, ("trades", "kind", "threshold"), (),
             (("Bars", "complete_bars"),),
             "Build time, tick, volume or dollar bars from ordered prints. Prints are never split or reordered; the "
             "last bar is marked incomplete." + RESEARCH_ONLY,
             {"trades": _TRADES, "kind": "TIME", "threshold": 60_000_000_000}),
    Analysis("bar-quality", "Bar data quality report", bars.quality_report, ("bars",),
             ("outlier_threshold", "stale_run", "gap_multiple"),
             (("Errors", "errors"), ("Warnings", "warnings"), ("Structurally usable", "structurally_usable")),
             "Flag impossible prices, inconsistent highs and lows, duplicate or out-of-order timestamps, gaps, "
             "stale closes and return outliers. Calendar-unaware; nothing is repaired." + RESEARCH_ONLY,
             {"bars": _BARS}),
    Analysis("heston-option", "Heston option", exotics.heston, ("spot", "strike", "initial_variance", "mean_reversion",
             "long_run_variance", "vol_of_variance", "correlation"), ("rate", "div", "ttm", "call"),
             (("Price", "price"), ("Implied volatility", "implied_volatility")),
             "European value under Heston (1993) dynamics by one Fourier integral, plus the Black-Scholes volatility "
             "that matches it. Parameters are yours; nothing is calibrated to a quote." + RESEARCH_ONLY,
             {"spot": 100, "strike": 100, "rate": .03, "div": .01, "ttm": .5, "call": True, "initial_variance": .04,
              "mean_reversion": 2, "long_run_variance": .04, "vol_of_variance": .3, "correlation": -.5}),
    Analysis("heston-calibration", "Heston parameter calibration", exotics.calibrate_heston, ("spot", "quotes"),
             ("rate", "div", "include_work_diagnostics"), (("RMS price error", "rms_price_error"), ("Quotes fitted", "quotes_used")),
             "Bounded five-parameter Heston price fit to one caller-supplied underlying strip spanning at least five "
             "strikes and three maturities. Pricing-work diagnostics include finite-difference Jacobian work. Example prices are synthetic model outputs, not market observations."
             + RESEARCH_ONLY,
             {"include_work_diagnostics": True, "spot": 100, "rate": .02, "div": .01, "quotes": [
                 {"strike": 80, "ttm": .25, "call": True, "price": 20.337075036806695},
                 {"strike": 90, "ttm": .25, "call": True, "price": 11.213590385630718},
                 {"strike": 100, "ttm": .25, "call": True, "price": 4.138000569448723},
                 {"strike": 110, "ttm": .25, "call": True, "price": .7574228081659198},
                 {"strike": 80, "ttm": .75, "call": True, "price": 21.84514592162691},
                 {"strike": 90, "ttm": .75, "call": True, "price": 13.863001986296998},
                 {"strike": 100, "ttm": .75, "call": True, "price": 7.503582386837117},
                 {"strike": 110, "ttm": .75, "call": True, "price": 3.3091059551594784},
                 {"strike": 120, "ttm": .75, "call": True, "price": 1.197010595120325},
                 {"strike": 90, "ttm": 1.5, "call": True, "price": 16.918171781913887},
                 {"strike": 100, "ttm": 1.5, "call": True, "price": 11.083848808409895},
                 {"strike": 110, "ttm": 1.5, "call": True, "price": 6.707560949638622},
                 {"strike": 120, "ttm": 1.5, "call": True, "price": 3.7529654156883474}]}),
    Analysis("barrier-option", "Barrier option", exotics.barrier, ("spot", "strike", "barrier_level", "direction", "knock"),
             ("rate", "div", "vol", "ttm", "call", "monitoring_dates"),
             (("Price", "price"), ("Knock-in value", "knock_in"), ("Knock-out value", "knock_out")),
             "Single-barrier European value under constant volatility, continuously monitored, or shifted for equally "
             "spaced discrete monitoring. No rebate and no smile." + RESEARCH_ONLY,
             {"spot": 100, "strike": 100, "barrier_level": 80, "rate": .03, "div": .01, "vol": .2, "ttm": .5, "call": True,
              "direction": "DOWN", "knock": "OUT", "monitoring_dates": 50}),
    Analysis("option-strategy", "Option strategy at expiry", exotics.strategy, ("legs",), ("multiplier",),
             (("Net premium", "net_premium"), ("Direction", "premium_direction"), ("Breakevens", "breakeven_count")),
             "Exact expiry profit of calls, puts and the underlying held to one date, including breakevens and whether "
             "profit or loss is bounded. No early exercise, financing or fees." + RESEARCH_ONLY,
             {"legs": [{"kind": "CALL", "strike": 100, "quantity": 1, "premium": 5},
                       {"kind": "CALL", "strike": 110, "quantity": -1, "premium": 2}], "multiplier": 100}),
    Analysis("conditional-stress", "Conditional stress propagation", stress.conditional_stress,
             ("weights", "covariance", "shocked_assets", "shocks"), (),
             (("Portfolio return", "portfolio_return"), ("Propagated return", "propagated_return")),
             "Apply stated return shocks and let the other assets follow their conditional normal mean through the "
             "covariance you supply. Stress correlations are not modelled." + RESEARCH_ONLY,
             {"weights": [.4, .3, .2, .1], "covariance": _COV, "shocked_assets": [0], "shocks": [-.2]}),
    Analysis("liquidity-var", "Liquidation-horizon value at risk", stress.liquidity_adjusted_var,
             ("position_value", "volatility", "average_daily_value"),
             ("max_participation", "spread", "spread_volatility", "spread_multiplier", "confidence"),
             (("Liquidation days", "liquidation_days"), ("Liquidity-adjusted VaR", "liquidity_adjusted_var")),
             "Normal value at risk while a position is sold in equal pieces at a participation cap, plus an exogenous "
             "half-spread cost. No price impact and no volume uncertainty." + RESEARCH_ONLY,
             {"position_value": 5000000, "volatility": .02, "average_daily_value": 2000000, "max_participation": .2,
              "spread": .001, "spread_volatility": .0004, "spread_multiplier": 3, "confidence": .99}),
    Analysis("cost-aware-rebalance", "Cost-aware rebalance", rebalance.rebalance_with_costs,
             ("current_weights", "expected_returns", "covariance", "risk_aversion", "cost"), ("max_weight", "max_turnover"),
             (("Turnover", "turnover"), ("Utility gain after cost", "utility_gain")),
             "Long-only mean-variance rebalance from current weights with proportional trading costs and an optional "
             "one-way turnover cap. Expected returns and costs are your assumptions." + RESEARCH_ONLY,
             {"current_weights": [.4, .3, .2, .1], "expected_returns": [.08, .1, .05, .03], "covariance": _COV,
              "risk_aversion": 3, "cost": .002, "max_weight": .6}),
    Analysis("maximum-diversification", "Maximum diversification", rebalance.maximum_diversification, ("covariance",),
             ("max_weight",), (("Diversification ratio", "diversification_ratio"), ("Assets held", "held_assets")),
             "Long-only weights that maximize weighted-average volatility over portfolio volatility. The covariance "
             "is your input; there is no return forecast." + RESEARCH_ONLY, {"covariance": _COV, "max_weight": .5}),
    Analysis("tracking-portfolio", "Minimum tracking error", rebalance.tracking_error_portfolio,
             ("benchmark_weights", "covariance"), ("excluded", "max_weight", "expected_returns", "minimum_active_return"),
             (("Tracking error", "tracking_error"), ("Active share", "active_share")),
             "Long-only portfolio closest to a benchmark in tracking variance, with exclusions, a weight cap and an "
             "optional active-return floor. Ex ante only." + RESEARCH_ONLY,
             {"benchmark_weights": [.4, .3, .2, .1], "covariance": _COV, "excluded": [3], "max_weight": .5}),
    Analysis("stationary-bootstrap", "Stationary bootstrap", bootstrap.stationary_bootstrap, ("series", "mean_block"),
             ("replications", "seed", "confidence"),
             (("Mean", "mean"), ("Sharpe ratio", "sharpe"), ("Mean interval contains zero", "mean_interval_contains_zero")),
             "Percentile interval for the mean and Sharpe ratio by the Politis-Romano stationary bootstrap: geometric "
             "blocks wrapped around the series you supply. A resampling, not evidence that a strategy worked."
             + RESEARCH_ONLY,
             {"series": _SERIES, "mean_block": 5, "replications": 1000, "seed": 7, "confidence": .95}),
    Analysis("roll-spread", "Roll spread", spreads.roll_spread, ("prices",), (),
             (("Spread", "spread"), ("Autocovariance", "autocovariance")),
             "Implied spread from the autocovariance of price changes (Roll 1984). A nonnegative autocovariance is "
             "reported as not identified. Prices are yours; no quote is read." + RESEARCH_ONLY,
             {"prices": [100.1174, 99.8087, 99.8919, 99.9248, 100.1427, 100.1425, 99.8113, 100.1187, 100.0383, 99.7504,
                         99.7622, 99.841, 99.8568, 100.1823, 100.1077, 100.2203, 100.1245, 100.1796, 100.1631, 100.1191,
                         99.7863, 99.7527, 100.0717, 100.0662]}),
    Analysis("corwin-schultz", "Corwin-Schultz spread", spreads.corwin_schultz, ("high", "low"), (),
             (("Spread, negatives set to zero", "mean_spread_floored_at_zero"), ("Negative windows", "negative_estimates")),
             "High-low spread for every pair of consecutive bars (Corwin and Schultz 2012). Overlapping windows are "
             "not independent samples, and a negative window is a noisy estimate, not a negative spread." + RESEARCH_ONLY,
             {"high": [100.4624, 100.5642, 100.5275, 100.405, 100.6083, 100.6549, 100.2758, 100.4447, 100.3054, 100.2029,
                       100.245, 100.7685, 100.7373, 100.4617, 100.6014, 100.2955, 100.7236, 100.5519, 100.7053, 100.3347,
                       100.362, 100.3115, 100.7052, 100.3739],
              "low": [99.4676, 99.1851, 99.2999, 99.6378, 99.6083, 99.3083, 99.6968, 99.5334, 99.1625, 99.1498, 99.5721,
                      99.7437, 99.3342, 99.4593, 99.6152, 99.5668, 99.7317, 99.4096, 99.4971, 99.3463, 99.6834, 99.3158,
                      99.4995, 99.4166]}),
    Analysis("risk-parity", "Risk parity", allocation.risk_parity, ("covariance",), ("budgets", "max_weight"),
             (("Risk-budget state", "state"), ("Volatility", "volatility")),
             "Long-only fully invested risk budgets on the covariance you supply. A binding weight cap is reported as "
             "an approximation when the budgets cannot be met." + RESEARCH_ONLY,
             {"covariance": [[.04, 0], [0, .16]]}),
    Analysis("black-litterman", "Black-Litterman posterior", allocation.black_litterman,
             ("covariance", "market_weights", "views", "view_returns"), ("risk_aversion", "tau", "view_covariance"),
             (("Posterior excess returns", "expected_excess_returns"), ("View uncertainty", "view_uncertainty_source")),
             "Gaussian Black-Litterman posterior from your covariance, long-only market weights and views. Excess "
             "returns must share one horizon. No portfolio is optimized from the posterior." + RESEARCH_ONLY,
             {"covariance": [[.04, .01], [.01, .09]], "market_weights": [.6, .4], "views": [[1, -1]],
              "view_returns": [-.034999999999999976], "risk_aversion": 2.5, "tau": .05}),
    Analysis("fractional-kelly", "Capped fractional Kelly", allocation.fractional_kelly,
             ("expected_excess", "covariance"), ("fraction", "max_gross", "max_name", "allow_short"),
             (("Gross exposure", "gross"), ("Net exposure", "net")),
             "Quarter-Kelly by default: fraction times the inverse covariance times your excess returns, then clipped "
             "by name and gross caps. Capping changes the unconstrained result. Not an order." + RESEARCH_ONLY,
             {"expected_excess": [.08, -.04], "covariance": [[.04, 0], [0, .04]], "fraction": .25, "max_name": 1}),
    Analysis("drawdown", "Compounded drawdown", risk_analytics.drawdown_report, ("returns",), (),
             (("Maximum drawdown", "max_drawdown"), ("Current drawdown", "current_drawdown")),
             "Drawdown of compounded wealth from arithmetic returns, starting from wealth one. A return below "
             "-100 percent is refused. This is path accounting, not a forecast." + RESEARCH_ONLY,
             {"returns": [.1, -.2, .05]}),
    Analysis("multi-period-allocation", "Multi-period allocation", dynamic.multi_period_allocation,
             ("expected_returns", "covariance", "linear_costs", "horizon"),
             ("current_weights", "half_life", "risk_aversion", "lower_bounds", "upper_bounds", "max_gross", "max_net"),
             (("Path utility", "utility"), ("Gain over one-period planning", "planning_gain"),
              ("Total trading cost", "total_cost"), ("First-period turnover", "first_period_turnover")),
             "Plan up to 24 periods of weights while expected returns decay, risk is penalized and every trade pays "
             "a linear cost. Horizon times assets is at most 192." + RESEARCH_ONLY,
             {"expected_returns": [.012, .009, .004, -.002], "covariance": [[v/12 for v in row] for row in _COV],
              "linear_costs": [.002, .003, .001, .001], "horizon": 6, "half_life": 3, "risk_aversion": 4,
              "current_weights": [0, .2, .3, .1], "lower_bounds": [-.3]*4, "upper_bounds": [.5]*4}),
    Analysis("market-neutral", "Long-short market-neutral allocation", dynamic.market_neutral,
             ("expected_returns", "covariance"),
             ("factor_exposures", "linear_costs", "current_weights", "lower_bounds", "upper_bounds", "max_gross",
              "max_name", "net_exposure", "risk_aversion"),
             (("Expected return", "expected_return"), ("Volatility", "volatility"), ("Gross exposure", "gross"),
              ("Neutrality error", "max_absolute_neutrality_error")),
             "Long and short weights with exact net and factor exposure under gross and name limits. Stock borrow "
             "availability and fees are not modelled." + RESEARCH_ONLY,
             {"expected_returns": [.06, -.02, .03, -.04], "covariance": _COV,
              "factor_exposures": [[1.1], [1.3], [.8], [.6]], "linear_costs": [.001]*4, "max_gross": 1.5,
              "max_name": .5, "risk_aversion": 5}),
    Analysis("robust-allocation", "Robust allocation under estimation error", dynamic.robust_allocation,
             ("expected_returns", "covariance", "observations"), ("confidence", "risk_aversion", "max_weight"),
             (("Worst-case utility", "worst_case_utility"), ("Nominal weights, worst-case utility", "nominal_worst_case_utility"),
              ("Expected return", "expected_return"), ("Volatility", "volatility")),
             "Long-only weights with the best risk-adjusted return at the worst mean inside the confidence region implied by the number of "
             "observations. Covariance error is not covered." + RESEARCH_ONLY,
             {"expected_returns": [.08, .1, .05, .03], "covariance": _COV, "observations": 60, "confidence": .9,
              "risk_aversion": 3, "max_weight": .7}),
    Analysis("hedge-overlay", "Minimum-variance hedge overlay", dynamic.hedge_overlay,
             ("exposures", "covariance", "hedge_exposures"), ("hedge_costs", "max_units", "risk_aversion"),
             (("Variance removed", "variance_removed"), ("Hedged volatility", "hedged_volatility"),
              ("Unhedged volatility", "unhedged_volatility"), ("Hedge cost", "hedge_cost")),
             "Units of each hedge that minimize residual variance, within unit limits and optionally net of cost. "
             "Exposures are linear; gamma and basis risk are outside the model." + RESEARCH_ONLY,
             {"exposures": [400000, 250000, -100000, 50000], "covariance": _COV,
              "hedge_exposures": [[25000, 25000, 0, 0], [0, 0, 10000, 10000]], "max_units": [20, 10]}),
    Analysis("strategy-capital", "Strategy capital with capacity decay", dynamic.capital_allocation,
             ("expected_returns", "covariance", "capital", "breakeven_capital"), ("max_capital", "risk_aversion"),
             (("Expected profit", "expected_profit"), ("Idle capital", "idle_capital"),
              ("Marginal value of capital", "marginal_value_of_capital"), ("Volatility", "volatility")),
             "Split capital across strategies whose return falls linearly to zero at a stated capacity. Capital may "
             "stay idle." + RESEARCH_ONLY,
             {"expected_returns": [.12, .09, .06, -.01], "covariance": _COV, "capital": 100000000,
              "breakeven_capital": [60000000, 200000000, 500000000, 100000000], "risk_aversion": 2}),
    Analysis("pareto-tail", "Extreme-value tail risk", institutional.generalized_pareto_tail, ("returns",),
             ("threshold_quantile", "confidence"),
             (("Value at risk", "var"), ("Expected shortfall", "expected_shortfall"), ("Historical VaR", "historical_var"),
              ("Tail shape", "shape")),
             "Fit a generalized Pareto tail to losses above a threshold (100-5,000 returns). Volatility clustering is "
             "not modelled, and the result says when it extrapolates past the sample." + RESEARCH_ONLY,
             {"returns": _TAIL, "threshold_quantile": .9, "confidence": .99}),
    Analysis("reverse-stress", "Reverse stress test", institutional.reverse_stress,
             ("weights", "covariance", "target_loss"), ("gamma",),
             (("Distance (standard deviations)", "mahalanobis_distance"), ("Loss reached", "achieved_loss")),
             "The most plausible joint asset move that causes a stated loss, with optional second-order exposure. "
             "Correlations may break in a real stress." + RESEARCH_ONLY,
             {"weights": [.5, .4, .3, -.2], "covariance": _COV, "target_loss": .25}),
    Analysis("counterparty-exposure", "Counterparty exposure and CVA", institutional.counterparty_exposure,
             ("netting_sets", "horizon"), ("steps", "recovery", "discount_rate", "confidence"),
             (("Current exposure", "current_exposure"), ("Sum of peak exposures", "sum_of_peak_exposures"),
              ("CVA", "cva"), ("Largest counterparty share", "largest_counterparty_share")),
             "Netted exposure, potential future exposure and unilateral CVA per counterparty. Wrong-way risk and "
             "margin calls are not modelled." + RESEARCH_ONLY,
             {"netting_sets": [{"counterparty": "DEALER-A", "trade_values": [1200000, -450000, 300000],
                                "annual_volatility": 900000, "hazard_rate": .015, "collateral": 500000, "haircut": .02},
                               {"counterparty": "DEALER-B", "trade_values": [-200000, 350000],
                                "annual_volatility": 400000, "hazard_rate": .03}], "horizon": 2, "steps": 8}),
    Analysis("scenario-margin", "Scenario portfolio margin", institutional.scenario_margin, ("positions",),
             ("price_scan", "volatility_scan", "short_option_minimum", "rate"),
             (("Margin", "margin"), ("Gross value", "gross_value"), ("Margin to gross", "margin_to_gross")),
             "Worst repriced loss over sixteen price and volatility scenarios per underlying. This is not an exchange "
             "or broker margin." + RESEARCH_ONLY,
             {"positions": [{"underlying": "SYN101", "kind": "UNDERLYING", "quantity": 500, "spot": 100},
                            {"underlying": "SYN101", "kind": "PUT", "quantity": 5, "spot": 100, "strike": 95,
                             "volatility": .28, "ttm": .25},
                            {"underlying": "SYN102", "kind": "CALL", "quantity": -3, "spot": 50, "strike": 55,
                             "volatility": .35, "ttm": .1}]}),
    Analysis("margin-call", "Margin call and liquidation", institutional.margin_call, ("assets", "loan"),
             ("cash", "shocks"),
             (("Deficit", "deficit"), ("Liquidation cost", "liquidation_cost"), ("Fastest cure (days)", "fastest_cure_days"),
              ("Uniform decline to a call", "uniform_decline_to_margin_call")),
             "Lending value after a shock, the cheapest sales that cure a deficit and the fewest days they could take. "
             "Selling has no further price impact here." + RESEARCH_ONLY,
             {"assets": [{"name": "SYN101", "value": 6000000, "haircut": .25, "daily_sale_value": 900000, "sale_cost": .002},
                         {"name": "SYN102", "value": 3000000, "haircut": .5, "daily_sale_value": 200000, "sale_cost": .01}],
              "loan": 5500000, "cash": 100000, "shocks": {"SYN101": -.1, "SYN102": -.25}}),
    Analysis("queue-fill", "Queue fill probability", liquidity.queue_fill_probability,
             ("queue_ahead", "opposite_queue", "market_order_rate", "cancel_rate_per_order"),
             ("opposite_market_order_rate", "opposite_cancel_rate_per_order", "limit_order_rate", "mean_patience",
              "half_spread", "fee_to_take", "rebate_to_make", "adverse_selection"),
             (("Fill probability", "fill_probability"), ("Price moves first", "price_moves_first_probability"),
              ("Withdrawn first", "withdrawn_probability")),
             "Chance that a resting order fills before the opposite best queue empties, from its queue position and "
             "stated order rates. With a half spread it also compares resting with trading now." + RESEARCH_ONLY,
             {"queue_ahead": 20, "opposite_queue": 15, "market_order_rate": 1.2, "cancel_rate_per_order": .05,
              "limit_order_rate": 1.5, "mean_patience": 60, "half_spread": .005, "fee_to_take": .003,
              "rebate_to_make": .002, "adverse_selection": .004}),
    Analysis("spread-components", "Adverse selection in the spread", liquidity.spread_components, ("prices", "signs"),
             ("sizes",),
             (("Adverse-selection share", "adverse_selection_share"), ("Implied half spread", "implied_half_spread"),
              ("Adverse-selection component", "adverse_selection_component")),
             "Split the traded spread into a lasting information part and a temporary part from 50-20,000 signed "
             "trades. Supplied trade signs are not verified." + RESEARCH_ONLY,
             {"prices": _PRINTS, "signs": _SIGNS, "sizes": _SIZES}),
    Analysis("hidden-liquidity", "Hidden liquidity estimate", liquidity.hidden_liquidity, ("displayed", "executed"),
             ("confidence",),
             (("Hidden volume share", "hidden_volume_share"), ("Sweeps with hidden size", "hidden_sweep_rate")),
             "Volume executed beyond the displayed size at an unchanged price. Hidden size and fast replenishment "
             "cannot be told apart." + RESEARCH_ONLY,
             {"displayed": [300, 500, 200, 400, 800, 100, 600, 300, 250, 700, 400, 350],
              "executed": [300, 900, 150, 400, 800, 400, 600, 200, 250, 1100, 400, 300]}),
    Analysis("impact-curve", "Market impact curve", liquidity.impact_curve, ("participation", "impact", "volatility"),
             ("confidence",),
             (("Exponent", "exponent"), ("Coefficient", "coefficient"), ("Impact at 1% of volume", "impact_at_one_percent"),
              ("Impact at 10% of volume", "impact_at_ten_percent")),
             "Fit order cost as a power of its share of volume and test the square-root and linear laws. Orders that "
             "were cancelled after moving the price are missing from completed-order data." + RESEARCH_ONLY,
             {"participation": _ORDERS, "impact": _ORDER_IMPACT, "volatility": [.02]*40}),
    Analysis("transient-impact", "Transient-impact execution schedule", adaptive.transient_impact_schedule,
             ("shares", "times", "impact", "decay"), ("kernel", "permanent_impact"),
             (("Expected cost", "expected_cost"), ("Even-schedule cost", "even_schedule_cost"),
              ("Saving against even", "saving_against_even"), ("First trade share", "first_trade_share")),
             "Cheapest trade sizes when each trade's impact fades at a stated rate. Price risk and fill uncertainty "
             "are outside the model." + RESEARCH_ONLY,
             {"shares": 100000, "times": [0, 1, 2, 3, 4, 5, 6], "impact": 2e-6, "decay": .4, "permanent_impact": 1e-7}),
    Analysis("venue-split", "Order split across venues", adaptive.venue_order_split,
             ("shares", "venues", "queue_outflows", "half_spread", "take_fee", "shortfall_penalty"), (),
             (("Expected cost", "expected_cost"), ("Trade-now cost", "all_immediate_cost"),
              ("Immediate shares", "immediate_shares"), ("Expected unfilled", "expected_unfilled_shares")),
             "Divide an order between trading now and resting on several venues over your queue-outflow scenarios. "
             "Nothing is routed." + RESEARCH_ONLY,
             {"shares": 1000, "venues": [{"name": "SYN-A", "queue_ahead": 500, "rebate": .002},
                                         {"name": "SYN-B", "queue_ahead": 200, "rebate": .001},
                                         {"name": "SYN-C", "queue_ahead": 900, "rebate": .0025}],
              "queue_outflows": [[900, 300, 1500], [400, 700, 1100], [1200, 500, 800], [700, 250, 2000], [1600, 900, 1200]],
              "half_spread": .005, "take_fee": .003, "shortfall_penalty": .015}),
    Analysis("execution-learning", "Execution policy learning", adaptive.learn_execution_policy,
             ("units", "steps", "regime_impact", "transition", "volatility"),
             ("risk_aversion", "initial_regime", "episodes", "seed"),
             (("Learned policy regret", "learned_regret"), ("Even-schedule regret", "even_schedule_regret"),
              ("Optimal cost", "optimal_cost"), ("State-action coverage", "state_action_coverage")),
             "Train Q-learning in a simulated liquidity-regime market and score it against the exact optimum. A learned "
             "policy is never eligible for promotion from simulation alone." + RESEARCH_ONLY,
             {"units": 10, "steps": 6, "regime_impact": [.5, 2], "transition": [[.8, .2], [.4, .6]], "volatility": .3,
              "risk_aversion": 1, "episodes": 8000, "seed": 7}),
    Analysis("online-weights", "Online model weighting", online.online_weights, ("losses", "loss_bound"),
             ("switch_rate", "learning_rate", "max_weight"),
             (("Cumulative loss", "cumulative_loss"), ("Equal-weight loss", "equal_weight_loss"),
              ("Regret to best model", "regret"), ("Effective models", "effective_models")),
             "Reweight 2-32 models after each outcome using earlier losses only, with a stated regret bound. The bound "
             "covers averaged loss, not returns." + RESEARCH_ONLY,
             {"losses": [[.2, .5, .4], [.3, .6, .4], [.1, .4, .6], [.5, .3, .4], [.6, .2, .5], [.5, .1, .4], [.4, .2, .6],
                         [.6, .1, .3], [.5, .3, .5], [.4, .2, .4]], "loss_bound": 1, "switch_rate": .05}),
    Analysis("adaptive-intervals", "Adaptive prediction intervals", online.adaptive_intervals,
             ("predictions", "outcomes"), ("coverage", "window", "step_size"),
             (("Coverage", "coverage"), ("Rolling-interval coverage", "rolling_coverage"), ("Next radius", "next_radius"),
              ("Worst block coverage", "worst_block_coverage")),
             "Prediction intervals that widen after misses and tighten after hits, using earlier errors only. Coverage "
             "holds on average over time, not for each forecast." + RESEARCH_ONLY,
             {"predictions": _FORECASTS, "outcomes": _OUTCOMES, "coverage": .9, "window": 50, "step_size": .03}),
    Analysis("policy-evaluation", "Offline policy evaluation", online.policy_evaluation,
             ("rewards", "logging_probabilities", "target_probabilities"),
             ("action_values", "logged_action_values", "confidence", "max_importance"),
             (("Estimated value", "value"), ("Logged policy value", "logging_policy_value"),
              ("Standard error", "standard_error"), ("Effective sample size", "effective_sample_size")),
             "Estimate how another decision policy would have scored from logged decisions and their probabilities. "
             "Weak overlap is flagged. It cannot support promotion by itself." + RESEARCH_ONLY,
             {"rewards": [round(.4+.3*((i*7) % 3 == 0)-.1*((i*5) % 4), 3) for i in range(60)],
              "logging_probabilities": [.5 if i % 2 else .25 for i in range(60)],
              "target_probabilities": [.7 if (i*7) % 3 == 0 else .2 for i in range(60)]}),
    Analysis("ssvi-surface", "Arbitrage-free volatility surface", books.fit_ssvi, ("slices",), (),
             (("Volatility error (RMSE)", "volatility_rmse"), ("Largest volatility error", "largest_volatility_error"),
              ("Expiries", "expiries")),
             "One surface across 2-24 expiries that cannot contain calendar or butterfly arbitrage. A close fit does "
             "not show that quotes were tradable." + RESEARCH_ONLY,
             {"slices": [{"ttm": t, "log_moneyness": [-.3, -.15, 0, .15, .3], "total_variance": w} for t, w in (
                 (.25, [.0225, .0151, .0102, .0089, .0112]), (.5, [.0372, .027, .0202, .0175, .019]),
                 (1, [.0635, .0498, .0405, .0355, .0352]))]}),
    Analysis("greek-hedge", "Whole-contract Greek hedge", books.greek_hedge, ("book", "instruments", "tolerances"), (),
             (("Hedge cost", "hedge_cost"), ("Contracts", "total_contracts")),
             "Cheapest whole contracts that bring each named Greek inside its tolerance. Greeks are local, so the hedge "
             "drifts as the market moves." + RESEARCH_ONLY,
             {"book": {"delta": -4200, "gamma": -310, "vega": -8600}, "tolerances": {"delta": 100, "gamma": 40, "vega": 500},
              "instruments": [{"name": "SHARES-100", "greeks": {"delta": 100}, "cost": 1, "max_contracts": 200},
                              {"name": "CALL-30D", "greeks": {"delta": 52, "gamma": 6.5, "vega": 11}, "cost": 4, "max_contracts": 150},
                              {"name": "CALL-180D", "greeks": {"delta": 56, "gamma": 2.4, "vega": 28}, "cost": 9, "max_contracts": 400}]}),
    Analysis("option-structure", "Option structure search", books.option_structure, ("quotes", "prices", "max_loss"),
             ("probabilities", "max_contracts", "max_legs", "fee", "multiplier"),
             (("Expected profit", "expected_profit"), ("Maximum loss", "max_loss"), ("Probability of profit", "probability_of_profit"),
              ("Net premium", "net_premium")),
             "Best whole-contract combination under your price scenarios, bought at the ask and sold at the bid. The loss "
             "limit holds at every expiry price, not only in the scenarios." + RESEARCH_ONLY,
             {"quotes": [{"kind": "PUT", "strike": 90, "bid": 1.1, "ask": 1.2}, {"kind": "PUT", "strike": 95, "bid": 2.3, "ask": 2.45},
                         {"kind": "CALL", "strike": 100, "bid": 4.4, "ask": 4.6}, {"kind": "CALL", "strike": 105, "bid": 2.2, "ask": 2.35},
                         {"kind": "CALL", "strike": 110, "bid": 1, "ask": 1.1}],
              "prices": [88, 94, 98, 101, 104, 107, 111, 118], "max_loss": 1500, "max_contracts": 5, "max_legs": 4, "fee": .65}),
    Analysis("volatility-premium", "Implied against forecast volatility", books.volatility_premium, ("returns", "implied"),
             ("annualization",),
             (("Largest premium", "largest_premium"), ("In forecast errors", "largest_premium_in_errors"),
              ("Term (days)", "largest_premium_days"), ("State", "largest_premium_state")),
             "Compare quoted volatility with a forecast tested on later dates. A term is called rich or cheap only when "
             "the gap exceeds the forecast's own error. Trading costs are excluded." + RESEARCH_ONLY,
             {"returns": _WAVES, "implied": [{"days": 5, "volatility": .3}, {"days": 21, "volatility": .27}, {"days": 42, "volatility": .2}]}),
    Analysis("delta-hedge-simulation", "Delta-hedge simulation", books.hedge_simulation,
             ("spot", "strike", "ttm", "implied_volatility", "realized_volatility"),
             ("rate", "drift", "call", "quantity", "rebalances", "cost_bps", "delta_band", "hedge_volatility", "paths", "seed"),
             (("Mean profit", "mean_profit"), ("Profit deviation", "profit_deviation"), ("Mean cost", "mean_cost"),
              ("Worst 5% average", "worst_five_percent_mean")),
             "Profit of holding one option to expiry while hedging at set intervals, with costs and an optional no-trade "
             "band. Prices have no jumps here; real ones do." + RESEARCH_ONLY,
             {"spot": 100, "strike": 100, "ttm": .25, "implied_volatility": .28, "realized_volatility": .22, "quantity": -100,
              "rebalances": 60, "cost_bps": 2, "delta_band": .02, "paths": 5000, "seed": 7}),
    Analysis("expiry-plan", "Expiry and assignment plan", books.expiry_plan, ("positions", "spot", "ttm", "volatility"),
             ("shares", "cash", "rate", "pin_band", "multiplier"),
             (("Expected shares after", "expected_shares_after"), ("Largest cash shortfall", "largest_cash_shortfall"),
              ("Chance of a shortfall", "probability_of_cash_shortfall"), ("Largest pin probability", "largest_pin_probability")),
             "Shares and cash after expiry in each price region, with the chance of finishing near a short strike. "
             "Early exercise is outside the model." + RESEARCH_ONLY,
             {"positions": [{"kind": "PUT", "strike": 95, "quantity": -10}, {"kind": "PUT", "strike": 90, "quantity": 10},
                            {"kind": "CALL", "strike": 105, "quantity": -8}],
              "spot": 99, "ttm": .02, "volatility": .3, "shares": 800, "cash": 60000}),
    Analysis("lot-accounting", "Lot and currency accounting", fund_accounting.lot_accounting, ("events",), ("method", "mark"),
             (("Total gain", "total_gain"), ("Realized gain", "realized_gain"), ("Unrealized gain", "unrealized_gain"),
              ("Realized currency gain", "realized_currency_gain")),
             "Exact realized and unrealized profit of one long position through purchases, sales, splits and dividends, "
             "with currency gains separated. This is not tax advice." + RESEARCH_ONLY,
             {"events": [{"kind": "BUY", "date": "2026-01-05", "quantity": "100", "price": "50", "fee": "5", "fx": "1.10"},
                         {"kind": "BUY", "date": "2026-03-02", "quantity": "50", "price": "62", "fee": "5", "fx": "1.08"},
                         {"kind": "SPLIT", "date": "2026-04-01", "ratio": "2"},
                         {"kind": "DIVIDEND", "date": "2026-05-15", "amount_per_share": "0.25", "fx": "1.12"},
                         {"kind": "SELL", "date": "2026-06-10", "quantity": "120", "price": "35", "fee": "6", "fx": "1.15"}],
              "method": "FIFO", "mark": {"price": "36.5", "fx": "1.14"}}),
    Analysis("fund-nav", "Fund NAV and fees", fund_accounting.fund_nav,
             ("profit", "opening_nav", "opening_units", "days", "high_water_mark"),
             ("management_fee_rate", "performance_fee_rate", "hurdle_rate", "subscriptions", "redemptions", "day_count"),
             (("Closing NAV", "closing_nav"), ("Unit price", "unit_price"), ("Management fee", "management_fee"),
              ("Performance fee", "performance_fee")),
             "Roll NAV through one period with a management fee, a performance fee above the high-water mark, and "
             "subscriptions and redemptions at the closing price. One share class without equalization." + RESEARCH_ONLY,
             {"opening_nav": "100000000", "opening_units": "1000000", "days": 31,
              "profit": {"realized": "1250000", "unrealized": "900000", "income": "80000", "financing": "-60000", "expenses": "-25000"},
              "high_water_mark": "101", "management_fee_rate": "0.02", "performance_fee_rate": "0.2",
              "subscriptions": "5000000", "redemptions": "2000000"}),
    Analysis("fund-returns", "Time- and money-weighted returns", fund_accounting.fund_returns, ("valuations",), ("flows",),
             (("Time-weighted return", "time_weighted_return"), ("Money-weighted, annual", "annual_money_weighted_return"),
              ("Modified Dietz", "modified_dietz_return"), ("Gain", "gain")),
             "Returns from dated valuations and flows. The time-weighted figure is withheld when a flow date has no "
             "valuation. This is not a GIPS compliance claim." + RESEARCH_ONLY,
             {"valuations": [{"date": "2025-12-31", "value": "1000000"}, {"date": "2026-03-31", "value": "1060000"},
                             {"date": "2026-09-30", "value": "1480000"}, {"date": "2026-12-31", "value": "1510000"}],
              "flows": [{"date": "2026-03-31", "amount": "400000"}]}),
    Analysis("performance-attribution", "Allocation and selection attribution", fund_accounting.performance_attribution,
             ("periods",), (),
             (("Active return", "active_return"), ("Allocation", "allocation"), ("Selection", "selection"),
              ("Interaction", "interaction")),
             "Explain active return by segment weights and choices within segments, linked so that periods add up. "
             "Currency and trading cost are not separated." + RESEARCH_ONLY,
             {"periods": [{"segments": [
                 {"segment": "Technology", "portfolio_weight": .5, "benchmark_weight": .4, "portfolio_return": a, "benchmark_return": .03},
                 {"segment": "Energy", "portfolio_weight": .2, "benchmark_weight": .3, "portfolio_return": .01, "benchmark_return": b},
                 {"segment": "Cash", "portfolio_weight": .3, "benchmark_weight": .3, "portfolio_return": .003, "benchmark_return": .003}]}
                 for a, b in ((.04, .015), (-.01, .02))]}),
    Analysis("yield-curve", "Yield-curve factors", macro.fit_yield_curve, ("tenors", "yields"), ("model",),
             (("Level", "level"), ("Slope", "slope"), ("Curvature", "curvature"), ("Fit error (bp)", "rmse_bps")),
             "Level, slope and curvature with forward rates from 5-64 zero rates. Par yields are not zero rates."
             + RESEARCH_ONLY,
             {"tenors": [.25, .5, 1, 2, 3, 5, 7, 10, 20, 30],
              "yields": [.0431, .0424, .0408, .0386, .0381, .0389, .0402, .0419, .0461, .0457]}),
    Analysis("policy-expectations", "Policy-rate expectations", macro.policy_expectations, ("current_rate", "meetings"),
             ("move_size",),
             (("First meeting (bp)", "first_change_bps"), ("Total priced (bp)", "total_change_bps"), ("Moves priced", "moves_priced"),
              ("Final implied rate", "final_implied_rate")),
             "Rate change priced at each central bank meeting by monthly average-rate futures. Prices include risk "
             "premia, so these are not forecasts." + RESEARCH_ONLY,
             {"current_rate": .0383, "meetings": [{"date": "2027-01-27", "price": 96.21, "contract": "NEXT_MONTH"},
                                                  {"date": "2027-03-17", "price": 96.245}, {"date": "2027-05-05", "price": 96.36}]}),
    Analysis("event-probability", "Event probability from markets", macro.event_probability, ("markets",), ("history", "extremize"),
             (("Most likely outcome", "most_likely"), ("Probability", "most_likely_probability"),
              ("Largest disagreement", "largest_disagreement"), ("Cross-market price gap", "cross_market_price_gap")),
             "Pool several prediction markets for one event and score past forecasts. Markets are assumed to resolve on "
             "the same rules; check that before comparing prices." + RESEARCH_ONLY,
             {"markets": [{"name": "SYN-MARKET-A", "weight": 250000, "quotes": {"HOLD": {"bid": .61, "ask": .63}, "CUT": {"bid": .34, "ask": .36},
                                                                               "HIKE": {"bid": .02, "ask": .04}}},
                          {"name": "SYN-MARKET-B", "weight": 90000, "quotes": {"HOLD": {"bid": .56, "ask": .6}, "CUT": {"bid": .38, "ask": .42},
                                                                              "HIKE": {"bid": .01, "ask": .03}}}]}),
    Analysis("factor-discovery", "Factor discovery", model_search.discover_factors, ("returns",),
             ("volumes", "windows", "horizon", "holdout", "max_selected", "correlation_limit", "replications", "seed", "exclude"),
             (("Factors that held up", "held_up"), ("Candidates searched", "candidates"), ("Best factor", "best_factor"),
              ("Its later rank correlation", "best_holdout_ic")),
             "Search a fixed list of price and volume factors on earlier dates and test the winners on later dates. "
             "Once you have read the later result, it is no longer untouched evidence." + RESEARCH_ONLY,
             {"returns": _reversal_panel(), "windows": [5, 10, 20], "max_selected": 3, "replications": 400, "seed": 1}),
    Analysis("model-tuning", "Nested model tuning", model_search.tune_model, ("features", "target"),
             ("model", "periods", "names", "horizon", "trials", "outer_folds", "inner_folds", "seed"),
             (("Later-date R-squared", "later_r_squared"), ("With default settings", "default_r_squared"),
              ("Effect of tuning", "tuning_state"), ("Search optimism", "search_optimism")),
             "Choose settings inside each training window only, then score them on the dates that follow. The scores "
             "describe the procedure, not a promise for the suggested settings." + RESEARCH_ONLY,
             {"features": _FEATURES, "target": _TARGET, "names": _FEATURE_NAMES, "model": "RIDGE", "trials": 12, "seed": 2}),
    Analysis("feature-contribution", "Feature contribution", model_search.feature_contribution, ("features", "target"),
             ("periods", "names", "horizon", "folds", "alpha"),
             (("Top feature", "top_feature"), ("Its share of fit", "top_contribution"), ("Later-date R-squared", "later_r_squared"),
              ("Helpful features", "helpful_features")),
             "Divide a ridge model's fit on later dates among its features exactly, by refitting every subset. This "
             "shows association, not cause." + RESEARCH_ONLY,
             {"features": _FEATURES, "target": _TARGET, "names": _FEATURE_NAMES}),
    Analysis("retraining-policy", "Retraining policy", model_search.retraining_policy, ("features", "target"),
             ("periods", "names", "horizon", "windows", "intervals", "alpha", "refit_cost", "replications", "seed"),
             (("Refit every", "suggested_refit_every"), ("History kept", "suggested_history"), ("Does refitting help", "retraining_state"),
              ("Gain over never refitting", "gain_over_never")),
             "Compare how often to refit and how much history to keep on the same later dates. The suggestion is the "
             "least refitting that is not clearly worse than the best." + RESEARCH_ONLY,
             {"features": _FEATURES, "target": [round(y if i < 120 else y-1.1*row[0], 6) for i, (y, row) in
                                                enumerate(zip(_TARGET, _FEATURES, strict=True))],
              "names": _FEATURE_NAMES, "windows": [None, 60], "intervals": [5, 20], "replications": 400}),
    Analysis("feature-drift", "Feature drift", model_search.feature_drift, ("features", "recent_periods"), ("periods", "names"),
             (("Features that drifted", "drifted"), ("Most changed", "most_changed"), ("Chance under past variation", "most_changed_chance"),
              ("State", "drift_state")),
             "Compare the latest stretch of each feature with every earlier stretch of the same length. Drift in "
             "inputs does not prove worse predictions." + RESEARCH_ONLY,
             {"features": [[a, b, round(c+(1.2 if i >= 225 else 0), 6)] for i, (a, b, c) in enumerate(_FEATURES)],
              "names": ["momentum", "reversal", "volatility"], "recent_periods": 15}),
    Analysis("event-study-panel", "Event study across names", event_driven.event_study_panel, ("returns", "events"),
             ("market", "before", "after", "estimation", "replications", "seed"),
             (("Return on the event date", "event_return"), ("Chance without a link", "event_chance"), ("Return after the event", "after_return"),
              ("Chance after the event", "after_chance")),
             "Average abnormal return around many events, signed by surprise when given. Chance comes from moving whole event "
             "dates to other dates. This shows association, not cause." + RESEARCH_ONLY,
             {**_EVENTS, "before": 3, "after": 8, "estimation": 40, "replications": 400}),
    Analysis("event-drift", "Post-event drift strategy", event_driven.event_drift, ("returns", "events"),
             ("market", "holds", "delay", "estimation", "cost_bps", "holdout", "replications", "seed"),
             (("Drift on later events", "state"), ("Chosen holding period", "chosen_hold"), ("Mean later trade after costs", "later_mean"),
              ("Chance without drift", "later_chance")),
             "Trade in the direction of each surprise with a market hedge. The holding period is chosen on earlier events and "
             "scored on later ones after costs." + RESEARCH_ONLY,
             {**_EVENTS, "holds": [1, 5, 10], "estimation": 40, "replications": 400}),
    Analysis("cointegrated-basket", "Cointegrated basket", event_driven.cointegrated_basket, ("returns",),
             ("holdout", "entry", "leave", "stop", "cost_bps", "max_half_life", "simulations", "seed"),
             (("Is the basket established", "state"), ("Chance without a link", "chance"), ("Half-life in periods", "half_life"),
              ("Later return after costs", "later_return")),
             "Fit the most mean-reverting basket of 2 to 8 names on earlier dates and trade it unchanged on later ones. "
             "Trying many baskets raises the chance of a false find." + RESEARCH_ONLY,
             {"returns": _basket_panel(), "simulations": 400}),
    Analysis("volume-profile", "Volume profile", profile.volume_profile, ("prices", "sizes", "tick"), ("value_share",),
             (("Price with most volume", "peak_price"), ("Value area low", "value_low"), ("Value area high", "value_high"),
              ("Last price", "last_price_state")),
             "Volume traded at each price and the narrowest run around the peak that holds most of it. It describes past "
             "trades and is not a forecast." + RESEARCH_ONLY,
             {"prices": _PRINTS, "sizes": _SIZES, "tick": .01}),
    Analysis("order-replay", "Order book replay", order_replay.order_replay, ("messages", "every", "horizon", "quantity"), ("warmup", "levels"),
             (("Which cost less", "verdict"), ("Ticks saved by waiting", "saving_ticks"), ("Lowest plausible saving", "saving_low"),
              ("Highest plausible saving", "saving_high"), ("Orders filled in full", "fill_rate"), ("Price move after a fill", "move_after_fill")),
             "Rebuild the book order by order and place a hypothetical buy and sell at the back of the best queues at regular times. "
             "Compares waiting, then crossing for the rest, with crossing at once. Assumes nobody reacts to the order. Fees, "
             "rebates, delays and hidden orders are left out, and crossing is priced at the best quote." + RESEARCH_ONLY,
             {"messages": match(authored_flow(700, seed=4))[0], "every": 20_000, "horizon": 15_000, "quantity": 100, "warmup": 150_000}),
    Analysis("lead-lag", "Lead and lag between two series", profile.lead_lag, ("first_times", "first_prices", "second_times", "second_prices", "lags"),
             ("replications", "seed"),
             (("Which moves first", "leader"), ("Lag with the strongest link", "best_lag"), ("Correlation there", "best_correlation"),
              ("Chance the order is random", "direction_chance")),
             "Correlate two unevenly timed price series at a range of time shifts without filling gaps. A positive lag means the "
             "first series moves first. A lead may be too short to trade." + RESEARCH_ONLY,
             {**_lead_pair(), "lags": [-6, -4, -2, 0, 2, 4, 6], "replications": 200}),
    Analysis("dispersion-trade", "Index against member volatility", volatility_strategies.dispersion_trade,
             ("returns", "weights", "implied_volatilities", "index_volatility"), ("horizon", "vega", "cost_points", "annualization"),
             (("Which side is dear", "state"), ("Implied correlation", "implied_correlation"), ("Forecast correlation", "forecast_correlation"),
              ("Gap needed after error and cost", "gap_needed")),
             "Compare the correlation implied by index and member volatility with a forecast tested on later dates, and size both sides so "
             "a proportional move in every volatility nets to zero." + RESEARCH_ONLY,
             {"returns": _member_panel(), "weights": [.3, .25, .2, .15, .1], "implied_volatilities": [.12, .14, .16, .18, .2],
              "index_volatility": .125, "horizon": 10, "cost_points": .002}),
    Analysis("volatility-target", "Volatility target", volatility_strategies.volatility_target, ("returns",),
             ("target", "half_lives", "max_exposure", "band", "cost_bps", "holdout", "replications", "seed", "annualization"),
             (("Later volatility", "later_volatility"), ("Against a constant share", "state"), ("Gain in Sharpe ratio", "sharpe_gain"),
              ("Latest exposure", "latest_exposure")),
             "Scale exposure to hold volatility near a target. The memory of the forecast is chosen on earlier dates, and later dates are "
             "compared with a constant share after costs." + RESEARCH_ONLY,
             {"returns": _WAVED["returns"], "target": .1, "replications": 400}),
    Analysis("term-structure-carry", "Volatility futures carry", volatility_strategies.term_structure_carry,
             ("spot", "front", "second", "days_to_expiry"),
             ("thresholds", "cost_points", "spike", "loss_limit", "holdout", "replications", "seed", "annualization"),
             (("Result on later dates", "state"), ("Chance without an edge", "later_chance"), ("Largest later fall", "largest_fall"),
              ("Latest signal", "latest_signal")),
             "Trade volatility-index futures against the slope of their curve, sized by a stated spike. The threshold is chosen on earlier "
             "dates and scored on later ones after costs." + RESEARCH_ONLY,
             {**_futures_curve(), "replications": 400}),
    Analysis("variance-carry", "Selling variance against a forecast", volatility_strategies.variance_carry, ("returns", "implied"),
             ("days", "margins", "cost_points", "stress_multiple", "loss_limit", "holdout", "replications", "seed", "annualization"),
             (("Result on later dates", "state"), ("Chance without an edge", "later_chance"), ("Mean of the worst tenth", "worst_tenth_mean"),
              ("Latest signal", "latest_signal")),
             "Sell variance only when the quote is dear against a forecast made from past data, in separate periods sized by a stated "
             "stress. The later record must also absorb the worst period in the history." + RESEARCH_ONLY,
             {**_WAVED, "replications": 400}),
    Analysis("smile-outliers", "Option quotes out of line", volatility_strategies.smile_outliers, ("slices",), ("tolerance", "minimum_edge"),
             (("Quotes out of line", "outliers"), ("Largest is", "best"), ("Its log moneyness", "best_log_moneyness"), ("Its edge in volatility", "best_edge")),
             "Fit each expiry without one strike at a time and flag bids above or asks below the fit. Stale quotes also look out of "
             "line." + RESEARCH_ONLY,
             {"slices": _smile_quotes()}),
    Analysis("book-risk", "Book risk and smallest cut", book_risk, ("returns", "shares", "prices", "dollar_volumes"),
             ("names", "dates", "cash", "confidence", "half_life", "participation", "loss_limit", "max_name", "max_gross", "max_exit_days"),
             (("Result", "verdict"), ("Average loss on the worst days", "expected_shortfall"), ("Share of book value", "shortfall_share"),
              ("Days to sell everything", "days_to_sell")),
             "Apply past moves to a book of whole shares, find what drives the loss and how long it takes to sell, and state the smallest "
             "reduction that meets the limits." + RESEARCH_ONLY,
             _held_book()),
)


def run(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    analysis = ANALYSES[kind]
    if set(payload)-set(analysis.required)-set(analysis.optional) or not set(analysis.required) <= set(payload):
        raise ValueError("request fields do not match the analysis contract")
    result = analysis.function(**payload)
    result["headline"] = [{"label": label, "value": result[key]} for label, key in analysis.headline]
    return result
