/* Calculator figures and value tables. Only numbers from the backend result or
 * the submitted inputs are drawn. Missing values leave a gap. */
"use strict";
(() => {
  // BEGIN GENERATED CALCULATOR FIGURES
  const calculatorFigures = {
    "ledoit-wolf": {"shape": "correlation", "title": "Correlations implied by the shrunk covariance", "y": [["covariance", "Correlation"]]},
    "hierarchical-risk-parity": {"shape": "bar", "title": "Weight and share of risk", "y": [["weights", "Weight"], ["risk_contributions", "Risk contribution"]], "y_label": "Weight", "percent": true},
    "minimum-cvar": {"shape": "bar", "title": "Weight by asset", "y": [["weights", "Weight"]], "y_label": "Weight", "percent": true},
    "efficient-frontier": {"shape": "line", "title": "Efficient frontier", "x": "volatility", "y": [["expected_return", "Expected return"]], "x_label": "Volatility", "y_label": "Expected return", "rows": "points", "percent": true, "x_percent": true},
    "factor-neutral": {"shape": "bar", "title": "Weight by asset", "y": [["weights", "Weight"]], "y_label": "Weight", "percent": true},
    "parametric-var": {"shape": "bar", "title": "Contribution to value at risk", "y": [["component_var", "Value at risk"], ["component_expected_shortfall", "Expected shortfall"]], "y_label": "Loss"},
    "historical-var-components": {"shape": "bar", "title": "Contribution to expected shortfall", "y": [["component_expected_shortfall", "Expected shortfall"]], "y_label": "Loss"},
    "monte-carlo-var": {"shape": "bar", "title": "Contribution to expected shortfall", "y": [["component_expected_shortfall", "Expected shortfall"]], "y_label": "Loss"},
    "almgren-chriss": {"shape": "line", "title": "Shares left to trade", "y": [["holdings", "Holdings"]], "x_label": "After interval", "y_label": "Shares", "first": 0},
    "participation-schedule": {"shape": "bar", "title": "Shares per interval", "y": [["slices", "Shares"]], "x_label": "Interval", "y_label": "Shares"},
    "shortfall-simulation": {"shape": "bar", "title": "Simulated shortfall by quantile", "x": "key", "y": [["value", "Shortfall"]], "x_label": "Quantile", "y_label": "Cost", "rows": "quantiles"},
    "american-option": {"shape": "line", "title": "Early exercise boundary", "x": "time", "y": [["critical_price", "Critical price"]], "x_label": "Time in years", "y_label": "Underlying price", "rows": "exercise_boundary"},
    "svi-smile": {"shape": "line", "title": "Observed and fitted total variance", "x": "inputs.log_moneyness", "y": [["inputs.total_variance", "Observed"], ["fitted_total_variance", "Fitted"]], "x_label": "Log moneyness", "y_label": "Total variance"},
    "sabr-smile": {"shape": "line", "title": "Observed and fitted implied volatility", "x": "inputs.strikes", "y": [["inputs.implied_volatilities", "Observed"], ["fitted_implied_volatilities", "Fitted"]], "x_label": "Strike", "y_label": "Implied volatility", "percent": true},
    "dupire-local-vol": {"shape": "line", "title": "Local volatility by expiry", "x": "log_forward_moneyness", "y": [["local_volatility", "Local volatility"]], "x_label": "Log forward moneyness", "y_label": "Local volatility", "rows": "points", "percent": true, "split": "ttm"},
    "fama-macbeth": {"shape": "bar", "title": "Premium by term", "x": "term", "y": [["premium", "Premium"]], "y_label": "Premium", "rows": "premia", "percent": true},
    "trade-bars": {"shape": "line", "title": "Close and volume-weighted price by bar", "y": [["close", "Close"], ["vwap", "Volume-weighted price"]], "x_label": "Bar", "y_label": "Price", "rows": "bars"},
    "heston-calibration": {"shape": "line", "title": "Observed and fitted call prices", "x": "strike", "y": [["observed_price", "Observed"], ["fitted_price", "Fitted"]], "x_label": "Strike", "y_label": "Price", "rows": "quote_fits", "split": "ttm"},
    "option-strategy": {"shape": "line", "title": "Profit at expiry", "x": "underlying", "y": [["profit", "Profit"]], "x_label": "Underlying price", "y_label": "Profit", "rows": "profile"},
    "conditional-stress": {"shape": "bar", "title": "Loss contribution by asset", "y": [["contributions", "Contribution"]], "y_label": "Return", "percent": true},
    "cost-aware-rebalance": {"shape": "bar", "title": "Weight and trade by asset", "y": [["weights", "Weight"], ["trades", "Trade"]], "y_label": "Weight", "percent": true},
    "maximum-diversification": {"shape": "bar", "title": "Weight by asset", "y": [["weights", "Weight"]], "y_label": "Weight", "percent": true},
    "tracking-portfolio": {"shape": "bar", "title": "Weight and active weight", "y": [["weights", "Weight"], ["active_weights", "Active weight"]], "y_label": "Weight", "percent": true},
    "risk-parity": {"shape": "bar", "title": "Weight and share of risk", "y": [["weights", "Weight"], ["risk_fractions", "Risk share"]], "y_label": "Weight", "percent": true},
    "black-litterman": {"shape": "bar", "title": "Expected excess return", "y": [["equilibrium_prior", "Before views"], ["expected_excess_returns", "After views"]], "y_label": "Expected return", "percent": true},
    "fractional-kelly": {"shape": "bar", "title": "Weight by asset", "y": [["weights", "Weight"]], "y_label": "Weight", "percent": true},
    "drawdown": {"shape": "line", "title": "Drawdown", "y": [["drawdowns", "Drawdown"]], "x_label": "Period", "y_label": "Below peak", "percent": true},
    "multi-period-allocation": {"shape": "line", "title": "Planned exposure by period", "x": "period", "y": [["gross", "Gross"], ["net", "Net"], ["turnover", "Turnover"]], "x_label": "Period", "y_label": "Share of capital", "rows": "path", "percent": true},
    "market-neutral": {"shape": "bar", "title": "Weight and share of risk", "y": [["weights", "Weight"], ["risk_contributions", "Risk contribution"]], "y_label": "Weight", "percent": true},
    "robust-allocation": {"shape": "bar", "title": "Robust and plain weights", "y": [["weights", "Weight"], ["nominal_weights", "Without robustness"]], "y_label": "Weight", "percent": true},
    "hedge-overlay": {"shape": "bar", "title": "Exposure left after the hedge", "y": [["residual_exposures", "Exposure"]], "y_label": "Exposure"},
    "strategy-capital": {"shape": "bar", "title": "Capital and share of capacity used", "y": [["capital_shares", "Share of capital"], ["capacity_used", "Capacity used"]], "percent": true},
    "reverse-stress": {"shape": "bar", "title": "Most plausible loss scenario", "y": [["asset_moves", "Asset move"]], "y_label": "Return", "percent": true},
    "counterparty-exposure": {"shape": "bar", "title": "Exposure by counterparty", "x": "counterparty", "y": [["current_exposure", "Current"], ["expected_positive_exposure", "Expected"], ["peak_potential_exposure", "Peak"]], "y_label": "Exposure", "rows": "counterparties"},
    "scenario-margin": {"shape": "bar", "title": "Margin by underlying", "x": "underlying", "y": [["scan_loss", "Worst scenario loss"], ["margin", "Margin"]], "y_label": "Amount", "rows": "underlyings"},
    "queue-fill": {"shape": "line", "title": "Fill probability by queue position", "x": "queue_ahead", "y": [["fill_probability", "Fill probability"]], "x_label": "Shares ahead", "y_label": "Probability", "rows": "by_queue_position", "percent": true},
    "transient-impact": {"shape": "line", "title": "Shares left to trade", "x": "times", "y": [["remaining", "Remaining"]], "x_label": "Time", "y_label": "Shares"},
    "venue-split": {"shape": "bar", "title": "Resting and expected filled shares", "x": "name", "y": [["resting_shares", "Resting"], ["expected_fill", "Expected fill"]], "y_label": "Shares", "rows": "venues"},
    "online-weights": {"shape": "paths", "title": "Model weight over time", "y": [["weight_path", "Model"]], "x_label": "Step", "y_label": "Weight", "percent": true},
    "ssvi-surface": {"shape": "line", "title": "At-the-money volatility by expiry", "x": "ttm", "y": [["atm_volatility", "At-the-money volatility"]], "x_label": "Years to expiry", "y_label": "Volatility", "rows": "slices", "percent": true},
    "greek-hedge": {"shape": "bar", "title": "Contracts to trade", "x": "name", "y": [["contracts", "Contracts"]], "y_label": "Contracts", "rows": "contracts"},
    "volatility-premium": {"shape": "line", "title": "Implied against forecast volatility", "x": "days", "y": [["implied_volatility", "Implied"], ["forecast_volatility", "Forecast"]], "x_label": "Days", "y_label": "Volatility", "rows": "terms", "percent": true},
    "delta-hedge-simulation": {"shape": "bar", "title": "Simulated hedging profit by quantile", "x": "key", "y": [["value", "Profit"]], "x_label": "Quantile", "y_label": "Profit", "rows": "quantiles"},
    "expiry-plan": {"shape": "bar", "title": "Chance of settling near each strike", "x": "strike", "y": [["probability_near_strike", "Probability"]], "x_label": "Strike", "y_label": "Probability", "rows": "pins", "percent": true},
    "fund-nav": {"shape": "bar", "title": "Profit by source", "x": "key", "y": [["value", "Profit"]], "y_label": "Amount", "rows": "profit"},
    "performance-attribution": {"shape": "bar", "title": "Active return by segment", "x": "segment", "y": [["allocation", "Allocation"], ["selection", "Selection"], ["interaction", "Interaction"]], "y_label": "Active return", "rows": "segments", "percent": true},
    "yield-curve": {"shape": "line", "title": "Fitted curve", "x": "tenor", "y": [["zero_rate", "Zero rate"], ["instantaneous_forward", "Forward rate"]], "x_label": "Years", "y_label": "Rate", "rows": "curve", "percent": true},
    "policy-expectations": {"shape": "bar", "title": "Cumulative change priced by meeting", "x": "date", "y": [["cumulative_change_bps", "Change"]], "y_label": "Basis points", "rows": "meetings"},
    "event-probability": {"shape": "bar", "title": "Pooled probability by outcome", "x": "key", "y": [["value", "Probability"]], "y_label": "Probability", "rows": "probabilities", "percent": true},
    "factor-discovery": {"shape": "bar", "title": "Rank correlation while searching and later", "x": "factor", "y": [["search_ic", "Search dates"], ["holdout_ic", "Later dates"]], "y_label": "Rank correlation", "rows": "factors"},
    "model-tuning": {"shape": "bar", "title": "Later loss by fold, first test period shown", "x": "first_test_period", "y": [["later_loss", "Tuned"], ["default_loss", "Default settings"], ["average_loss", "Training average"]], "x_label": "First test period", "y_label": "Squared error", "rows": "folds"},
    "feature-contribution": {"shape": "bar", "title": "Share of later-date fit", "x": "feature", "y": [["contribution", "Shared"], ["alone", "On its own"]], "y_label": "R-squared", "rows": "features"},
    "retraining-policy": {"shape": "bar", "title": "Loss above the best policy", "x": "history+refit_every", "y": [["excess_loss", "Extra loss"]], "x_label": "History kept, refit interval", "y_label": "Squared error", "rows": "policies"},
    "feature-drift": {"shape": "bar", "title": "Distance from the past", "x": "feature", "y": [["distance", "Latest stretch"], ["usual_distance", "Usual stretch"]], "y_label": "Distance", "rows": "features"},
    "event-study-panel": {"shape": "line", "title": "Average abnormal return and the range chance alone gives", "x": "offset", "y": [["cumulative", "Average"], ["chance_low", "Chance, low"], ["chance_high", "Chance, high"]], "x_label": "Periods from the event", "y_label": "Cumulative return", "rows": "path", "percent": true},
    "event-drift": {"shape": "line", "title": "Value of one unit on later events after costs", "x": "period", "y": [["value", "Value"]], "x_label": "Period", "y_label": "Value", "rows": "book"},
    "cointegrated-basket": {"shape": "line", "title": "Basket distance from its mean on later dates", "x": "period", "y": [["z", "Deviations"], ["position", "Position"]], "x_label": "Period", "y_label": "Standard deviations", "rows": "path"},
    "volume-profile": {"shape": "bar", "title": "Volume at each price", "x": "price", "y": [["volume", "Volume"]], "x_label": "Price", "y_label": "Volume", "rows": "levels"},
    "order-replay": {"shape": "bar", "title": "Orders filled in full, by queue length when joining", "x": "group", "y": [["fill_rate", "Filled in full"]], "y_label": "Share of orders", "rows": "by_queue", "percent": true},
    "lead-lag": {"shape": "line", "title": "Correlation by time shift", "x": "lag", "y": [["correlation", "Correlation"]], "x_label": "Lag, positive when the first series leads", "y_label": "Correlation", "rows": "curve"},
    "dispersion-trade": {"shape": "line", "title": "Correlation among members and the level implied today", "x": "period", "y": [["correlation", "Realized"], ["implied", "Implied today"]], "x_label": "Period", "y_label": "Correlation", "rows": "history"},
    "volatility-target": {"shape": "line", "title": "Value of one unit on later dates", "x": "period", "y": [["value", "Volatility target"], ["constant_value", "Constant share"]], "x_label": "Period", "y_label": "Value", "rows": "path"},
    "term-structure-carry": {"shape": "line", "title": "Value of one unit on later dates after costs", "x": "period", "y": [["value", "Value"]], "x_label": "Period", "y_label": "Value", "rows": "path"},
    "variance-carry": {"shape": "line", "title": "Quoted and later realized volatility", "x": "period", "y": [["implied", "Quoted"], ["realized", "Realized"], ["forecast", "Forecast"]], "x_label": "Period", "y_label": "Volatility", "rows": "path", "percent": true},
    "book-risk": {"shape": "bar", "title": "Loss on the worst days by position", "x": "name", "y": [["loss_contribution", "Loss"]], "y_label": "Loss", "rows": "by_position"},
    "smile-outliers": {"shape": "line", "title": "Quotes and the smile fitted without them", "x": "log_moneyness", "y": [["bid", "Bid"], ["ask", "Ask"], ["fitted", "Fitted"]], "x_label": "Log forward moneyness", "y_label": "Volatility", "rows": "smile", "percent": true},
    "execution-remaining": {"shape": "line", "title": "Share of the program left to trade", "x": "day", "y": [["chosen", "Chosen"], ["fastest", "Fastest allowed"], ["even", "Even"]], "x_label": "Day", "y_label": "Share left", "rows": "remaining", "percent": true},
    "execution-causes": {"shape": "bar", "title": "Where the shortfall came from", "x": "cause", "y": [["amount", "Cost"]], "y_label": "Cost", "rows": "causes"},
    "pairs-desk-value": {"shape": "line", "title": "Value of one unit after costs", "y": [["value", "After costs"]], "x_label": "Later date", "y_label": "Value", "rows": "path"},
    "pairs-desk-z": {"shape": "line", "title": "Average spread deviation", "y": [["z", "Deviation"]], "x_label": "Later date", "y_label": "Deviations", "rows": "path"},
    "models-desk-path": {"shape": "line", "title": "Later-date score and the return that followed", "y": [["prediction", "Score"], ["target", "Later return"]], "x_label": "Later date", "y_label": "Return", "rows": "path"},
    "markets-desk-close": {"shape": "line", "title": "Stored close", "y": [["close", "Close"]], "x_label": "Day", "y_label": "Close", "rows": "path"},
    "research-desk-weights": {"shape": "bar", "title": "Research weight by name", "x": "instrument", "y": [["weight", "Weight"]], "x_label": "Name", "y_label": "Weight", "rows": "ranking"},
    "scores-desk-ranks": {"shape": "bar", "title": "Research score by name", "x": "instrument", "y": [["score", "Score"]], "x_label": "Name", "y_label": "Score", "rows": "scores"},
    "fund-unit-price": {"shape": "line", "title": "Value of one unit", "y": [["unit_price", "Unit value"]], "x_label": "Priced day", "y_label": "Unit value", "rows": "path"},
    "fund-profit": {"shape": "bar", "title": "Profit by source", "x": "source", "y": [["profit", "Profit"]], "y_label": "Profit", "rows": "profit_by_source"},
    "options-desk-price": {"shape": "line", "title": "Profit by underlying price", "x": "price", "y": [["today", "Today"], ["halfway", "Halfway to the first expiry"], ["first_expiry", "At the first expiry"]], "x_label": "Underlying price", "y_label": "Profit", "rows": "path"},
    "options-desk-history": {"shape": "line", "title": "Profit if closed at each mark", "y": [["exit_profit", "Profit"]], "x_label": "Mark", "y_label": "Profit", "rows": "history"},
    "book-risk-check": {"shape": "bar", "title": "Loss on the worst days by position", "x": "name", "y": [["loss_contribution", "Loss"]], "y_label": "Loss", "rows": "by_position"},
    "book-risk-replay": {"shape": "bar", "title": "Loss on the worst days by position", "x": "name", "y": [["loss_contribution", "Loss"]], "y_label": "Loss", "rows": "by_position"},
    "book-risk-history": {"shape": "line", "title": "Average loss on the worst days at each check", "y": [["shortfall_share", "Share of book value"]], "x_label": "Check", "y_label": "Share of book value", "rows": "history", "percent": true},
    "alpha-team-study": {"shape": "bar", "title": "Research weight by name", "x": "instrument", "y": [["weight", "Weight"]], "y_label": "Weight", "rows": "positions", "percent": true},
    "alpha-team-show": {"shape": "bar", "title": "Research weight by name", "x": "instrument", "y": [["weight", "Weight"]], "y_label": "Weight", "rows": "positions", "percent": true},
    "alpha-team-replay": {"shape": "bar", "title": "Research weight by name", "x": "instrument", "y": [["weight", "Weight"]], "y_label": "Weight", "rows": "positions", "percent": true},
    "alpha-team-book": {"shape": "bar", "title": "Research weight by name", "x": "instrument", "y": [["weight", "Weight"]], "y_label": "Weight", "rows": "positions", "percent": true},
    "alpha-team-review": {"shape": "line", "title": "Value of one unit in the tracked book after costs", "y": [["net_wealth", "Value"]], "x_label": "Dates since the decision", "y_label": "Value", "rows": "path"},
    "alpha-team-simulate": {"shape": "line", "title": "Simulated account value", "y": [["value", "After costs"], ["without_costs", "Free and instant trading"]], "x_label": "Bars since the decision", "y_label": "Value", "rows": "path"},
  };
  // END GENERATED CALCULATOR FIGURES
  const SVG = "http://www.w3.org/2000/svg";
  const WIDTH = 680, HEIGHT = 300, LEFT = 74, RIGHT = 16, TOP = 14, BOTTOM = 58;
  const MAX_SERIES = 8, MAX_BARS = 40, MAX_TABLE_ROWS = 200;
  const isRecord = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const mark = (tag, attributes, text) => {
    const node = document.createElementNS(SVG, tag);
    Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const words = (key) => String(key).replace(/_/g, " ").replace(/^./, (letter) => letter.toUpperCase());
  const numeric = (value) => {
    if (typeof value === "number") return Number.isFinite(value) ? value : null;
    return typeof value === "string" && /^-?\d+(\.\d+)?([eE][-+]?\d+)?$/.test(value) ? Number(value) : null;
  };
  const show = (value, percent = false) => {
    if (value === null || value === undefined) return "—";
    const scaled = percent ? value * 100 : value, size = Math.abs(scaled);
    const text = size !== 0 && size < 1e-3 ? scaled.toExponential(1)
      : scaled.toLocaleString("en-US", { maximumFractionDigits: size >= 1000 ? 0 : size >= 10 ? 2 : 4 });
    return percent ? text + "%" : text;
  };
  const look = (key, result, inputs) => key.startsWith("inputs.") ? (inputs || {})[key.slice(7)] : result[key];

  function read(spec, result, inputs, names) {
    const labels = [];
    let series = [], xs = null;
    if (spec.shape === "paths") {
      const matrix = result[spec.y[0][0]];
      if (!Array.isArray(matrix) || !Array.isArray(matrix[0])) return null;
      series = matrix[0].map((_, column) => ({ label: names && names.length === matrix[0].length ? names[column] : `${spec.y[0][1]} ${column + 1}`, values: matrix.map((row) => numeric(row[column])) }));
      return { labels: matrix.map((_, index) => String(index)), xs: matrix.map((_, index) => index), series: series.slice(0, MAX_SERIES), hidden: Math.max(0, series.length - MAX_SERIES) };
    }
    let rows = null;
    if (spec.rows) {
      rows = result[spec.rows];
      if (isRecord(rows)) rows = Object.entries(rows).map(([key, value]) => ({ key: words(key), value }));
      if (!Array.isArray(rows) || !rows.length) return null;
      const name = (row) => (spec.x || "").split("+").map((key) => typeof row[key] === "number" ? show(row[key]) : row[key] ?? "never").join(", ");
      rows.forEach((row, index) => labels.push(spec.x ? name(row) : String(index + 1)));
      if (spec.shape === "line") xs = spec.x ? rows.map((row) => numeric(row[spec.x])) : rows.map((_, index) => index + 1);
      if (spec.split) {
        const groups = [...new Set(rows.map((row) => row[spec.split]))];
        for (const group of groups) for (const [key, label] of spec.y)
          series.push({ label: `${label}, ${words(spec.split) === "Ttm" ? show(group) + " years" : group}`, values: rows.map((row) => row[spec.split] === group ? numeric(row[key]) : null) });
      } else series = spec.y.map(([key, label]) => ({ label, values: rows.map((row) => numeric(row[key])) }));
    } else {
      const lists = spec.y.map(([key, label]) => [label, look(key, result, inputs)]).filter(([, list]) => Array.isArray(list) && list.length);
      if (!lists.length) return null;
      const count = lists[0][1].length;
      const x = spec.x ? look(spec.x, result, inputs) : null;
      if (spec.x && (!Array.isArray(x) || x.length !== count)) return null;
      series = lists.filter(([, list]) => list.length === count).map(([label, list]) => ({ label, values: list.map(numeric) }));
      for (let index = 0; index < count; index++) labels.push(x ? show(numeric(x[index]), spec.x_percent) : names && names.length === count ? String(names[index]) : String(index + 1));
      if (spec.shape === "line") xs = x ? x.map(numeric) : labels.map((_, index) => index + (spec.first ?? 1));
    }
    const hidden = Math.max(0, series.length - MAX_SERIES);
    series = series.slice(0, MAX_SERIES);
    if (spec.shape === "bar" && labels.length > MAX_BARS) {
      return { labels: labels.slice(0, MAX_BARS), xs, series: series.map((item) => ({ ...item, values: item.values.slice(0, MAX_BARS) })), hidden, cut: labels.length - MAX_BARS };
    }
    return { labels, xs, series, hidden };
  }

  function ticks(low, high) {
    if (!(high > low)) { const pad = Math.abs(low) * .1 || 1; low -= pad; high += pad; }
    const raw = (high - low) / 4, power = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].find((factor) => factor * power >= raw * .999) * power;
    const first = Math.floor(low / step + 1e-9), last = Math.ceil(high / step - 1e-9);
    return Array.from({ length: last - first + 1 }, (_, index) => (first + index) * step);
  }

  function plot(spec, data) {
    const values = data.series.flatMap((item) => item.values).filter((value) => value !== null);
    if (!values.length) return null;
    const bars = spec.shape === "bar";
    const marks = ticks(Math.min(...values, ...(bars ? [0] : [])), Math.max(...values, ...(bars ? [0] : [])));
    const low = marks[0], high = marks[marks.length - 1];
    const y = (value) => TOP + (high - value) / (high - low) * (HEIGHT - TOP - BOTTOM);
    const inner = WIDTH - LEFT - RIGHT;
    const svg = mark("svg", { viewBox: `0 0 ${WIDTH} ${HEIGHT}`, role: "img", class: "figure-plot", "aria-label": `${spec.title}. ${data.series.map((item) => item.label).join(", ")}. The exact values follow in the table.` });
    marks.forEach((tick) => {
      svg.append(mark("line", { x1: LEFT, x2: WIDTH - RIGHT, y1: y(tick), y2: y(tick), class: tick === 0 ? "figure-zero" : "figure-grid" }),
        mark("text", { x: LEFT - 8, y: y(tick) + 4, "text-anchor": "end", class: "figure-tick" }, show(Number(tick.toPrecision(10)), spec.percent)));
    });
    const centres = [];
    if (bars) {
      const slot = inner / data.labels.length, wide = Math.min(46, slot * .76 / data.series.length);
      const every = Math.ceil(data.labels.length / Math.max(1, Math.floor(inner / 78)));
      const room = Math.max(6, Math.floor(slot * every / 6.6));
      data.labels.forEach((label, index) => {
        const centre = LEFT + slot * (index + .5);
        centres.push(centre);
        data.series.forEach((item, position) => {
          const value = item.values[index];
          if (value === null) return;
          const left = centre + (position - data.series.length / 2) * wide;
          svg.append(mark("rect", { x: left + 1, width: Math.max(1, wide - 2), y: Math.min(y(0), y(value)), height: Math.max(.5, Math.abs(y(value) - y(0))), class: `figure-bar figure-s${position}` }));
        });
        if (index % every === 0) svg.append(mark("text", { x: centre, y: HEIGHT - BOTTOM + 18, "text-anchor": "middle", class: "figure-tick" }, label.length > room ? label.slice(0, room - 1) + "…" : label));
      });
    } else {
      const xs = data.xs.filter((value) => value !== null);
      const start = Math.min(...xs), end = Math.max(...xs);
      const x = (value) => end > start ? LEFT + (value - start) / (end - start) * inner : LEFT + inner / 2;
      ticks(start, end).filter((tick) => tick >= start - 1e-12 && tick <= end + 1e-12).forEach((tick) => svg.append(
        mark("text", { x: x(tick), y: HEIGHT - BOTTOM + 18, "text-anchor": "middle", class: "figure-tick" }, show(Number(tick.toPrecision(10)), spec.x_percent))));
      data.xs.forEach((value) => centres.push(value === null ? null : x(value)));
      data.series.forEach((item, position) => {
        const order = data.xs.map((value, index) => index).filter((index) => data.xs[index] !== null && item.values[index] !== null).sort((a, b) => data.xs[a] - data.xs[b]);
        if (order.length > 1) svg.append(mark("polyline", { points: order.map((index) => `${x(data.xs[index])},${y(item.values[index])}`).join(" "), class: `figure-line figure-s${position}` }));
        if (order.length <= 40) order.forEach((index) => svg.append(mark("circle", { cx: x(data.xs[index]), cy: y(item.values[index]), r: 3, class: `figure-dot figure-s${position}` })));
      });
    }
    if (spec.x_label) svg.append(mark("text", { x: LEFT + inner / 2, y: HEIGHT - 14, "text-anchor": "middle", class: "figure-axis" }, spec.x_label));
    if (spec.y_label) svg.append(mark("text", { x: 14, y: TOP + (HEIGHT - TOP - BOTTOM) / 2, "text-anchor": "middle", class: "figure-axis", transform: `rotate(-90 14 ${TOP + (HEIGHT - TOP - BOTTOM) / 2})` }, spec.y_label));
    const cursor = mark("line", { x1: 0, x2: 0, y1: TOP, y2: HEIGHT - BOTTOM, class: "figure-cursor hidden" });
    svg.append(cursor);
    return { svg, centres, cursor };
  }

  function correlation(spec, result, names) {
    const matrix = result[spec.y[0][0]];
    if (!Array.isArray(matrix) || matrix.length < 2 || matrix.length > 40) return null;
    const count = matrix.length, name = (index) => names && names.length === count ? String(names[index]) : `Asset ${index + 1}`;
    const table = el("table", "figure-matrix"), head = el("tr"), body = el("tbody");
    head.append(el("td"), ...matrix.map((_, index) => { const cell = el("th", "", name(index)); cell.setAttribute("scope", "col"); return cell; }));
    matrix.forEach((row, i) => {
      const line = el("tr"), first = el("th", "", name(i));
      first.setAttribute("scope", "row");
      line.append(first, ...row.map((value, j) => {
        const scale = Math.sqrt(matrix[i][i] * matrix[j][j]), rho = scale > 0 ? value / scale : null;
        const cell = el("td", rho === null ? "" : `figure-heat ${rho < 0 ? "negative" : "positive"} level-${Math.min(4, Math.floor(Math.abs(rho) * 5))}`, rho === null ? "—" : rho.toFixed(2));
        return cell;
      }));
      body.append(line);
    });
    const caption = el("caption", "", spec.title), top = el("thead");
    top.append(head);
    table.append(caption, top, body);
    return table;
  }

  function tables(result, names) {
    const found = [];
    for (const [key, value] of Object.entries(result)) {
      if (key === "headline" || !Array.isArray(value) || !value.length || !value.every(isRecord)) continue;
      const columns = [...new Set(value.flatMap((row) => Object.keys(row)))].filter((column) => value.every((row) => !Array.isArray(row[column]) && !isRecord(row[column])));
      if (columns.length) found.push([words(key), columns, value.map((row) => columns.map((column) => row[column]))]);
    }
    const lists = Object.entries(result).filter(([key, value]) => key !== "headline" && Array.isArray(value) && value.length > 1 && value.every((item) => item === null || ["number", "boolean", "string"].includes(typeof item)));
    for (const count of new Set(lists.map(([, value]) => value.length))) {
      const group = lists.filter(([, value]) => value.length === count), named = names && names.length === count;
      found.push([named ? "By name" : "By position", [named ? "name" : "position", ...group.map(([key]) => key)],
        Array.from({ length: count }, (_, index) => [named ? names[index] : index + 1, ...group.map(([, value]) => value[index])])]);
    }
    return found.map(([title, columns, rows]) => {
      const details = el("details", "figure-table"), wrap = el("div", "figure-table-scroll"), table = el("table"), head = el("tr"), top = el("thead"), body = el("tbody");
      details.append(el("summary", "", `${title}, ${rows.length} ${rows.length === 1 ? "row" : "rows"}${rows.length > MAX_TABLE_ROWS ? `, first ${MAX_TABLE_ROWS} shown` : ""}`));
      columns.forEach((column) => { const cell = el("th", "", words(column)); cell.setAttribute("scope", "col"); head.append(cell); });
      rows.slice(0, MAX_TABLE_ROWS).forEach((row) => {
        const line = el("tr");
        row.forEach((value) => line.append(el("td", typeof value === "number" ? "number" : "", typeof value === "number" ? show(value) : typeof value === "boolean" ? (value ? "Yes" : "No") : value === null || value === undefined ? "—" : String(value))));
        body.append(line);
      });
      top.append(head); table.append(top, body);
      wrap.setAttribute("tabindex", "0"); wrap.setAttribute("role", "region"); wrap.setAttribute("aria-label", title + " values");
      wrap.append(table); details.append(wrap);
      return details;
    });
  }

  function draw(kind, result, inputs, names) {
    if (!isRecord(result)) return [];
    const spec = Object.hasOwn(calculatorFigures, kind) ? calculatorFigures[kind] : null, output = [];
    if (spec && spec.shape === "correlation") {
      const matrix = correlation(spec, result, names);
      if (matrix) { const wrap = el("div", "figure-table-scroll"); wrap.setAttribute("tabindex", "0"); wrap.setAttribute("role", "region"); wrap.setAttribute("aria-label", spec.title); wrap.append(matrix); output.push(wrap); }
    } else if (spec) {
      const data = read(spec, result, inputs, names), drawn = data && plot(spec, data);
      if (drawn) {
        const figure = el("figure", "calculator-figure"), legend = el("ul", "figure-legend"), readout = el("p", "figure-readout", "Move over the figure, or focus it and use the arrow keys, to read exact values.");
        figure.append(el("figcaption", "", spec.title));
        data.series.forEach((item, position) => legend.append(el("li", `figure-key figure-s${position}`, item.label)));
        if (data.series.length > 1) figure.append(legend);
        figure.append(drawn.svg, readout);
        if (data.hidden) figure.append(el("p", "muted", `${data.hidden} more series are not drawn.`));
        if (data.cut) figure.append(el("p", "muted", `${data.cut} more bars are not drawn. The table holds them all.`));
        let at = -1;
        const point = (index) => {
          const known = drawn.centres.map((value, i) => i).filter((i) => drawn.centres[i] !== null);
          if (!known.length) return;
          at = known.includes(index) ? index : known[0];
          drawn.cursor.setAttribute("x1", drawn.centres[at]); drawn.cursor.setAttribute("x2", drawn.centres[at]);
          drawn.cursor.setAttribute("class", "figure-cursor");
          const here = data.xs ? show(data.xs[at], spec.x_percent) : data.labels[at];
          readout.textContent = `${spec.x_label ? spec.x_label + " " : ""}${here}: ` + data.series.filter((item) => item.values[at] !== null).map((item) => `${item.label} ${show(item.values[at], spec.percent)}`).join(" · ");
        };
        drawn.svg.addEventListener("pointermove", (event) => {
          const box = drawn.svg.getBoundingClientRect(), place = (event.clientX - box.left) / box.width * WIDTH;
          let best = -1;
          drawn.centres.forEach((centre, index) => { if (centre !== null && (best < 0 || Math.abs(centre - place) < Math.abs(drawn.centres[best] - place))) best = index; });
          point(best);
        });
        drawn.svg.setAttribute("tabindex", "0");
        drawn.svg.addEventListener("keydown", (event) => {
          if (!["ArrowRight", "ArrowLeft"].includes(event.key)) return;
          event.preventDefault();
          const known = drawn.centres.map((value, i) => i).filter((i) => drawn.centres[i] !== null).sort((a, b) => drawn.centres[a] - drawn.centres[b]);
          const now = known.indexOf(at);
          point(known[now < 0 ? 0 : Math.max(0, Math.min(known.length - 1, now + (event.key === "ArrowRight" ? 1 : -1)))]);
        });
        output.push(figure);
      }
    }
    return [...output, ...tables(result, names)];
  }
  window.GigFigures = Object.freeze({ draw });
})();
