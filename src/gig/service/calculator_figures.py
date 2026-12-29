"""How each calculator's result is drawn in the terminal.

A figure names keys that exist in the result, or in the submitted inputs when
prefixed with ``inputs.``. ``rows`` is a list of records or a mapping; without
it every key is a top-level list. Calculators without an entry return only
single figures, which the summary already shows.
"""
from __future__ import annotations

from typing import Any


def _figure(shape: str, title: str, x: str | None, y: tuple[tuple[str, str], ...], *, x_label: str = "", y_label: str = "",
            rows: str | None = None, percent: bool = False, x_percent: bool = False, split: str | None = None, first: int | None = None) -> dict[str, Any]:
    figure = {"shape": shape, "title": title, "x": x, "y": [list(pair) for pair in y], "x_label": x_label, "y_label": y_label,
              "rows": rows, "percent": percent, "x_percent": x_percent, "split": split, "first": first}
    return {key: value for key, value in figure.items() if value is not None and value is not False and value != ""}


def _weights(title: str = "Weight by asset", *more: tuple[str, str]) -> dict[str, Any]:
    return _figure("bar", title, None, (("weights", "Weight"), *more), y_label="Weight", percent=True)


_LOSS_BY_NAME = _figure("bar", "Loss on the worst days by position", "name", (("loss_contribution", "Loss"),), rows="by_position", y_label="Loss")
_FIGURES: dict[str, dict[str, Any]] = {
    "ledoit-wolf": _figure("correlation", "Correlations implied by the shrunk covariance", None, (("covariance", "Correlation"),)),
    "hierarchical-risk-parity": _weights("Weight and share of risk", ("risk_contributions", "Risk contribution")),
    "minimum-cvar": _weights(),
    "efficient-frontier": _figure("line", "Efficient frontier", "volatility", (("expected_return", "Expected return"),), rows="points",
                                  x_label="Volatility", y_label="Expected return", percent=True, x_percent=True),
    "factor-neutral": _weights(),
    "parametric-var": _figure("bar", "Contribution to value at risk", None, (("component_var", "Value at risk"), (
        "component_expected_shortfall", "Expected shortfall")), y_label="Loss"),
    "historical-var-components": _figure("bar", "Contribution to expected shortfall", None, (("component_expected_shortfall", "Expected shortfall"),),
                                         y_label="Loss"),
    "monte-carlo-var": _figure("bar", "Contribution to expected shortfall", None, (("component_expected_shortfall", "Expected shortfall"),),
                               y_label="Loss"),
    "almgren-chriss": _figure("line", "Shares left to trade", None, (("holdings", "Holdings"),), x_label="After interval", y_label="Shares",
                              first=0),
    "participation-schedule": _figure("bar", "Shares per interval", None, (("slices", "Shares"),), x_label="Interval", y_label="Shares"),
    "shortfall-simulation": _figure("bar", "Simulated shortfall by quantile", "key", (("value", "Shortfall"),), rows="quantiles",
                                    x_label="Quantile", y_label="Cost"),
    "american-option": _figure("line", "Early exercise boundary", "time", (("critical_price", "Critical price"),), rows="exercise_boundary",
                               x_label="Time in years", y_label="Underlying price"),
    "svi-smile": _figure("line", "Observed and fitted total variance", "inputs.log_moneyness", (
        ("inputs.total_variance", "Observed"), ("fitted_total_variance", "Fitted")), x_label="Log moneyness", y_label="Total variance"),
    "sabr-smile": _figure("line", "Observed and fitted implied volatility", "inputs.strikes", (
        ("inputs.implied_volatilities", "Observed"), ("fitted_implied_volatilities", "Fitted")), x_label="Strike", y_label="Implied volatility",
        percent=True),
    "dupire-local-vol": _figure("line", "Local volatility by expiry", "log_forward_moneyness", (("local_volatility", "Local volatility"),),
                                rows="points", split="ttm", x_label="Log forward moneyness", y_label="Local volatility", percent=True),
    "fama-macbeth": _figure("bar", "Premium by term", "term", (("premium", "Premium"),), rows="premia", y_label="Premium", percent=True),
    "trade-bars": _figure("line", "Close and volume-weighted price by bar", None, (("close", "Close"), ("vwap", "Volume-weighted price")),
                          rows="bars", x_label="Bar", y_label="Price"),
    "heston-calibration": _figure("line", "Observed and fitted call prices", "strike", (("observed_price", "Observed"), ("fitted_price", "Fitted")),
                                  rows="quote_fits", split="ttm", x_label="Strike", y_label="Price"),
    "option-strategy": _figure("line", "Profit at expiry", "underlying", (("profit", "Profit"),), rows="profile",
                               x_label="Underlying price", y_label="Profit"),
    "conditional-stress": _figure("bar", "Loss contribution by asset", None, (("contributions", "Contribution"),), y_label="Return", percent=True),
    "cost-aware-rebalance": _weights("Weight and trade by asset", ("trades", "Trade")),
    "maximum-diversification": _weights(),
    "tracking-portfolio": _weights("Weight and active weight", ("active_weights", "Active weight")),
    "risk-parity": _weights("Weight and share of risk", ("risk_fractions", "Risk share")),
    "black-litterman": _figure("bar", "Expected excess return", None, (("equilibrium_prior", "Before views"), ("expected_excess_returns", "After views")),
                               y_label="Expected return", percent=True),
    "fractional-kelly": _weights(),
    "drawdown": _figure("line", "Drawdown", None, (("drawdowns", "Drawdown"),), x_label="Period", y_label="Below peak", percent=True),
    "multi-period-allocation": _figure("line", "Planned exposure by period", "period", (("gross", "Gross"), ("net", "Net"), ("turnover", "Turnover")),
                                       rows="path", x_label="Period", y_label="Share of capital", percent=True),
    "market-neutral": _weights("Weight and share of risk", ("risk_contributions", "Risk contribution")),
    "robust-allocation": _weights("Robust and plain weights", ("nominal_weights", "Without robustness")),
    "hedge-overlay": _figure("bar", "Exposure left after the hedge", None, (("residual_exposures", "Exposure"),), y_label="Exposure"),
    "strategy-capital": _figure("bar", "Capital and share of capacity used", None, (("capital_shares", "Share of capital"), ("capacity_used", "Capacity used")),
                                percent=True),
    "reverse-stress": _figure("bar", "Most plausible loss scenario", None, (("asset_moves", "Asset move"),), y_label="Return", percent=True),
    "counterparty-exposure": _figure("bar", "Exposure by counterparty", "counterparty", (
        ("current_exposure", "Current"), ("expected_positive_exposure", "Expected"), ("peak_potential_exposure", "Peak")), rows="counterparties",
        y_label="Exposure"),
    "scenario-margin": _figure("bar", "Margin by underlying", "underlying", (("scan_loss", "Worst scenario loss"), ("margin", "Margin")),
                               rows="underlyings", y_label="Amount"),
    "queue-fill": _figure("line", "Fill probability by queue position", "queue_ahead", (("fill_probability", "Fill probability"),),
                          rows="by_queue_position", x_label="Shares ahead", y_label="Probability", percent=True),
    "transient-impact": _figure("line", "Shares left to trade", "times", (("remaining", "Remaining"),), x_label="Time", y_label="Shares"),
    "venue-split": _figure("bar", "Resting and expected filled shares", "name", (("resting_shares", "Resting"), ("expected_fill", "Expected fill")),
                           rows="venues", y_label="Shares"),
    "online-weights": _figure("paths", "Model weight over time", None, (("weight_path", "Model"),), x_label="Step", y_label="Weight", percent=True),
    "ssvi-surface": _figure("line", "At-the-money volatility by expiry", "ttm", (("atm_volatility", "At-the-money volatility"),), rows="slices",
                            x_label="Years to expiry", y_label="Volatility", percent=True),
    "greek-hedge": _figure("bar", "Contracts to trade", "name", (("contracts", "Contracts"),), rows="contracts", y_label="Contracts"),
    "volatility-premium": _figure("line", "Implied against forecast volatility", "days", (
        ("implied_volatility", "Implied"), ("forecast_volatility", "Forecast")), rows="terms", x_label="Days", y_label="Volatility", percent=True),
    "delta-hedge-simulation": _figure("bar", "Simulated hedging profit by quantile", "key", (("value", "Profit"),), rows="quantiles",
                                      x_label="Quantile", y_label="Profit"),
    "expiry-plan": _figure("bar", "Chance of settling near each strike", "strike", (("probability_near_strike", "Probability"),), rows="pins",
                           x_label="Strike", y_label="Probability", percent=True),
    "fund-nav": _figure("bar", "Profit by source", "key", (("value", "Profit"),), rows="profit", y_label="Amount"),
    "performance-attribution": _figure("bar", "Active return by segment", "segment", (
        ("allocation", "Allocation"), ("selection", "Selection"), ("interaction", "Interaction")), rows="segments", y_label="Active return", percent=True),
    "yield-curve": _figure("line", "Fitted curve", "tenor", (("zero_rate", "Zero rate"), ("instantaneous_forward", "Forward rate")), rows="curve",
                           x_label="Years", y_label="Rate", percent=True),
    "policy-expectations": _figure("bar", "Cumulative change priced by meeting", "date", (("cumulative_change_bps", "Change"),), rows="meetings",
                                   y_label="Basis points"),
    "event-probability": _figure("bar", "Pooled probability by outcome", "key", (("value", "Probability"),), rows="probabilities",
                                 y_label="Probability", percent=True),
    "factor-discovery": _figure("bar", "Rank correlation while searching and later", "factor", (("search_ic", "Search dates"), ("holdout_ic", "Later dates")),
                                rows="factors", y_label="Rank correlation"),
    "model-tuning": _figure("bar", "Later loss by fold, first test period shown", "first_test_period", (
        ("later_loss", "Tuned"), ("default_loss", "Default settings"), ("average_loss", "Training average")), rows="folds",
        x_label="First test period", y_label="Squared error"),
    "feature-contribution": _figure("bar", "Share of later-date fit", "feature", (("contribution", "Shared"), ("alone", "On its own")), rows="features",
                                    y_label="R-squared"),
    "retraining-policy": _figure("bar", "Loss above the best policy", "history+refit_every", (("excess_loss", "Extra loss"),), rows="policies",
                                 x_label="History kept, refit interval", y_label="Squared error"),
    "feature-drift": _figure("bar", "Distance from the past", "feature", (("distance", "Latest stretch"), ("usual_distance", "Usual stretch")),
                             rows="features", y_label="Distance"),
    "event-study-panel": _figure("line", "Average abnormal return and the range chance alone gives", "offset", (
        ("cumulative", "Average"), ("chance_low", "Chance, low"), ("chance_high", "Chance, high")), rows="path",
        x_label="Periods from the event", y_label="Cumulative return", percent=True),
    "event-drift": _figure("line", "Value of one unit on later events after costs", "period", (("value", "Value"),), rows="book",
                           x_label="Period", y_label="Value"),
    "cointegrated-basket": _figure("line", "Basket distance from its mean on later dates", "period", (("z", "Deviations"), ("position", "Position")), rows="path",
                                   x_label="Period", y_label="Standard deviations"),
    "volume-profile": _figure("bar", "Volume at each price", "price", (("volume", "Volume"),), rows="levels", x_label="Price", y_label="Volume"),
    "order-replay": _figure("bar", "Orders filled in full, by queue length when joining", "group", (("fill_rate", "Filled in full"),), rows="by_queue",
                            y_label="Share of orders", percent=True),
    "lead-lag": _figure("line", "Correlation by time shift", "lag", (("correlation", "Correlation"),), rows="curve",
                        x_label="Lag, positive when the first series leads", y_label="Correlation"),
    "dispersion-trade": _figure("line", "Correlation among members and the level implied today", "period", (
        ("correlation", "Realized"), ("implied", "Implied today")), rows="history", x_label="Period", y_label="Correlation"),
    "volatility-target": _figure("line", "Value of one unit on later dates", "period", (
        ("value", "Volatility target"), ("constant_value", "Constant share")), rows="path", x_label="Period", y_label="Value"),
    "term-structure-carry": _figure("line", "Value of one unit on later dates after costs", "period", (("value", "Value"),), rows="path",
                                    x_label="Period", y_label="Value"),
    "variance-carry": _figure("line", "Quoted and later realized volatility", "period", (
        ("implied", "Quoted"), ("realized", "Realized"), ("forecast", "Forecast")), rows="path", x_label="Period", y_label="Volatility", percent=True),
    "book-risk": _LOSS_BY_NAME,
    "smile-outliers": _figure("line", "Quotes and the smile fitted without them", "log_moneyness", (
        ("bid", "Bid"), ("ask", "Ask"), ("fitted", "Fitted")), rows="smile", x_label="Log forward moneyness", y_label="Volatility", percent=True),
}

_BOOK = _figure("bar", "Research weight by name", "instrument", (("weight", "Weight"),), rows="positions", y_label="Weight", percent=True)
# Results of the desks, keyed by the operation they carry.
WORKFLOW_FIGURES: dict[str, dict[str, Any]] = {
    "execution-remaining": _figure("line", "Share of the program left to trade", "day", (("chosen", "Chosen"), ("fastest", "Fastest allowed"), ("even", "Even")), rows="remaining",
                                   x_label="Day", y_label="Share left", percent=True),
    "execution-causes": _figure("bar", "Where the shortfall came from", "cause", (("amount", "Cost"),), rows="causes", y_label="Cost"),
    "pairs-desk-value": _figure("line", "Value of one unit after costs", None, (("value", "After costs"),), rows="path",
                                x_label="Later date", y_label="Value"),
    "pairs-desk-z": _figure("line", "Average spread deviation", None, (("z", "Deviation"),), rows="path",
                            x_label="Later date", y_label="Deviations"),
    "models-desk-path": _figure("line", "Later-date score and the return that followed", None, (("prediction", "Score"), ("target", "Later return")),
                                rows="path", x_label="Later date", y_label="Return"),
    "markets-desk-close": _figure("line", "Stored close", None, (("close", "Close"),), rows="path", x_label="Day", y_label="Close"),
    "research-desk-weights": _figure("bar", "Research weight by name", "instrument", (("weight", "Weight"),), rows="ranking",
                                     x_label="Name", y_label="Weight"),
    "scores-desk-ranks": _figure("bar", "Research score by name", "instrument", (("score", "Score"),), rows="scores",
                                 x_label="Name", y_label="Score"),
    "fund-unit-price": _figure("line", "Value of one unit", None, (("unit_price", "Unit value"),), rows="path", x_label="Priced day", y_label="Unit value"),
    "fund-profit": _figure("bar", "Profit by source", "source", (("profit", "Profit"),), rows="profit_by_source", y_label="Profit"),
    "options-desk-price": _figure("line", "Profit by underlying price", "price", (
        ("today", "Today"), ("halfway", "Halfway to the first expiry"), ("first_expiry", "At the first expiry")), rows="path", x_label="Underlying price", y_label="Profit"),
    "options-desk-history": _figure("line", "Profit if closed at each mark", None, (("exit_profit", "Profit"),), rows="history", x_label="Mark", y_label="Profit"),
    "book-risk-check": _LOSS_BY_NAME, "book-risk-replay": _LOSS_BY_NAME,
    "book-risk-history": _figure("line", "Average loss on the worst days at each check", None, (("shortfall_share", "Share of book value"),), rows="history",
                                 x_label="Check", y_label="Share of book value", percent=True),
    "alpha-team-study": _BOOK, "alpha-team-show": _BOOK, "alpha-team-replay": _BOOK, "alpha-team-book": _BOOK,
    "alpha-team-review": _figure("line", "Value of one unit in the tracked book after costs", None, (("net_wealth", "Value"),), rows="path",
                                 x_label="Dates since the decision", y_label="Value"),
    "alpha-team-simulate": _figure("line", "Simulated account value", None, (("value", "After costs"), ("without_costs", "Free and instant trading")),
                                   rows="path", x_label="Bars since the decision", y_label="Value"),
}


def figures() -> dict[str, dict[str, Any]]:
    return _FIGURES
