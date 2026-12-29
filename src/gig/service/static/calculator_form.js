/* A form over the workbench request. The JSON text stays the request that is
 * sent: the form reads it, and each valid edit writes it back. */
(() => {
  "use strict";
  // BEGIN GENERATED CALCULATOR INPUTS
  const calculatorInputs = {
    "minimum-cvar": {"optional": {"confidence": 0.95, "max_weight": 1.0, "minimum_return": null}},
    "efficient-frontier": {"optional": {"points": 11, "max_weight": 1.0}},
    "factor-neutral": {"optional": {"factor_targets": null, "max_weight": 1.0}},
    "parametric-var": {"optional": {"mean": null, "confidence": 0.99, "horizon": 1.0}},
    "cornish-fisher-var": {"optional": {"confidence": 0.99}},
    "historical-var-components": {"optional": {"confidence": 0.99}},
    "monte-carlo-var": {"optional": {"mean": null, "confidence": 0.99, "horizon": 1.0, "paths": 20000, "seed": 0, "degrees_of_freedom": null}},
    "var-backtest": {"optional": {"confidence": 0.99}},
    "almgren-chriss": {"optional": {"permanent_impact": 0.0, "fixed_cost": 0.0, "risk_aversion": 0.0, "frontier": null}},
    "participation-schedule": {"optional": {"max_participation": 0.1}},
    "shortfall-simulation": {"optional": {"permanent_impact": 0.0, "fixed_cost": 0.0, "paths": 10000, "seed": 0}},
    "american-option": {"optional": {"rate": 0.0, "div": 0.0, "vol": 0.2, "ttm": 1.0, "call": true, "steps": 200}},
    "option-greeks-advanced": {"optional": {"rate": 0.0, "div": 0.0, "vol": 0.2, "ttm": 1.0, "call": true}},
    "sabr-smile": {"optional": {"beta": 0.5}},
    "backtest-overfitting": {"optional": {"partitions": 8}},
    "track-record-length": {"optional": {"benchmark": 0.0, "skew": 0.0, "kurtosis": 3.0, "confidence": 0.95}},
    "fama-macbeth": {"optional": {"lags": null}},
    "trade-bars": {"choices": {"kind": ["TIME", "TICK", "VOLUME", "DOLLAR"]}},
    "bar-quality": {"optional": {"outlier_threshold": 8.0, "stale_run": 5, "gap_multiple": 4.0}},
    "heston-option": {"optional": {"rate": 0.0, "div": 0.0, "ttm": 1.0, "call": true}},
    "heston-calibration": {"optional": {"rate": 0.0, "div": 0.0, "include_work_diagnostics": false}},
    "barrier-option": {"optional": {"rate": 0.0, "div": 0.0, "vol": 0.2, "ttm": 1.0, "call": true, "monitoring_dates": null}, "choices": {"direction": ["DOWN", "UP"], "knock": ["OUT", "IN"]}},
    "option-strategy": {"optional": {"multiplier": 1.0}, "choices": {"legs.kind": ["CALL", "PUT", "UNDERLYING"]}},
    "liquidity-var": {"optional": {"max_participation": 0.2, "spread": 0.0, "spread_volatility": 0.0, "spread_multiplier": 3.0, "confidence": 0.99}},
    "cost-aware-rebalance": {"optional": {"max_weight": 1.0, "max_turnover": null}},
    "maximum-diversification": {"optional": {"max_weight": 1.0}},
    "tracking-portfolio": {"optional": {"excluded": null, "max_weight": 1.0, "expected_returns": null, "minimum_active_return": null}},
    "stationary-bootstrap": {"optional": {"replications": 1000, "seed": 0, "confidence": 0.95}},
    "risk-parity": {"optional": {"budgets": null, "max_weight": 1.0}},
    "black-litterman": {"optional": {"risk_aversion": 2.5, "tau": 0.05, "view_covariance": null}},
    "fractional-kelly": {"optional": {"fraction": 0.25, "max_gross": 1.0, "max_name": 0.25, "allow_short": false}},
    "multi-period-allocation": {"optional": {"current_weights": null, "half_life": null, "risk_aversion": 5.0, "lower_bounds": null, "upper_bounds": null, "max_gross": 1.0, "max_net": 1.0}},
    "market-neutral": {"optional": {"factor_exposures": null, "linear_costs": null, "current_weights": null, "lower_bounds": null, "upper_bounds": null, "max_gross": 1.0, "max_name": 0.25, "net_exposure": 0.0, "risk_aversion": 5.0}},
    "robust-allocation": {"optional": {"confidence": 0.9, "risk_aversion": 5.0, "max_weight": 1.0}},
    "hedge-overlay": {"optional": {"hedge_costs": null, "max_units": null, "risk_aversion": null}},
    "strategy-capital": {"optional": {"max_capital": null, "risk_aversion": 2.0}},
    "pareto-tail": {"optional": {"threshold_quantile": 0.9, "confidence": 0.99}},
    "reverse-stress": {"optional": {"gamma": null}},
    "counterparty-exposure": {"optional": {"steps": 12, "recovery": 0.4, "discount_rate": 0.0, "confidence": 0.95}},
    "scenario-margin": {"optional": {"price_scan": 0.15, "volatility_scan": 0.1, "short_option_minimum": 0.01, "rate": 0.0}, "choices": {"positions.kind": ["CALL", "PUT", "UNDERLYING"]}},
    "margin-call": {"optional": {"cash": 0.0, "shocks": null}},
    "queue-fill": {"optional": {"opposite_market_order_rate": null, "opposite_cancel_rate_per_order": null, "limit_order_rate": 0.0, "mean_patience": null, "half_spread": null, "fee_to_take": 0.0, "rebate_to_make": 0.0, "adverse_selection": 0.0}},
    "spread-components": {"optional": {"sizes": null}},
    "hidden-liquidity": {"optional": {"confidence": 0.95}},
    "impact-curve": {"optional": {"confidence": 0.95}},
    "transient-impact": {"optional": {"kernel": "EXPONENTIAL", "permanent_impact": 0.0}, "choices": {"kernel": ["EXPONENTIAL", "POWER"]}},
    "execution-learning": {"optional": {"risk_aversion": 0.0, "initial_regime": 0, "episodes": 20000, "seed": 0}},
    "online-weights": {"optional": {"switch_rate": 0.0, "learning_rate": null, "max_weight": 1.0}},
    "adaptive-intervals": {"optional": {"coverage": 0.9, "window": 100, "step_size": 0.01}},
    "policy-evaluation": {"optional": {"action_values": null, "logged_action_values": null, "confidence": 0.95, "max_importance": null}},
    "option-structure": {"optional": {"probabilities": null, "max_contracts": 10, "max_legs": 4, "fee": 0.0, "multiplier": 100.0}, "choices": {"quotes.kind": ["CALL", "PUT"]}},
    "volatility-premium": {"optional": {"annualization": 252}},
    "delta-hedge-simulation": {"optional": {"rate": 0.0, "drift": 0.0, "call": true, "quantity": -1.0, "rebalances": 21, "cost_bps": 0.0, "delta_band": 0.0, "hedge_volatility": null, "paths": 20000, "seed": 0}},
    "expiry-plan": {"optional": {"shares": 0.0, "cash": 0.0, "rate": 0.0, "pin_band": 0.01, "multiplier": 100.0}, "choices": {"positions.kind": ["CALL", "PUT"]}},
    "lot-accounting": {"optional": {"method": "FIFO", "mark": null}, "choices": {"method": ["FIFO", "LIFO", "HIFO", "AVERAGE"]}},
    "fund-nav": {"optional": {"management_fee_rate": "0", "performance_fee_rate": "0", "hurdle_rate": "0", "subscriptions": "0", "redemptions": "0", "day_count": 365}},
    "fund-returns": {"optional": {"flows": null}},
    "yield-curve": {"optional": {"model": "NELSON_SIEGEL"}, "choices": {"model": ["NELSON_SIEGEL", "SVENSSON"]}},
    "policy-expectations": {"optional": {"move_size": 0.0025}, "choices": {"meetings.contract": ["MEETING_MONTH", "NEXT_MONTH"]}},
    "event-probability": {"optional": {"history": null, "extremize": 1.0}},
    "factor-discovery": {"optional": {"volumes": null, "windows": null, "horizon": 1, "holdout": 0.4, "max_selected": 5, "correlation_limit": 0.7, "replications": 1000, "seed": 0, "exclude": null}},
    "model-tuning": {"optional": {"model": "RIDGE", "periods": null, "names": null, "horizon": 1, "trials": 16, "outer_folds": 4, "inner_folds": 3, "seed": 0}, "choices": {"model": ["RIDGE", "ELASTIC_NET", "RANDOM_FOREST", "GRADIENT_BOOSTING"]}},
    "feature-contribution": {"optional": {"periods": null, "names": null, "horizon": 1, "folds": 4, "alpha": 1.0}},
    "retraining-policy": {"optional": {"periods": null, "names": null, "horizon": 1, "windows": null, "intervals": null, "alpha": 1.0, "refit_cost": 0.0, "replications": 1000, "seed": 0}},
    "feature-drift": {"optional": {"periods": null, "names": null}},
    "event-study-panel": {"optional": {"market": null, "before": 5, "after": 10, "estimation": 60, "replications": 1000, "seed": 0}},
    "event-drift": {"optional": {"market": null, "holds": null, "delay": 1, "estimation": 60, "cost_bps": 5.0, "holdout": 0.4, "replications": 1000, "seed": 0}},
    "cointegrated-basket": {"optional": {"holdout": 0.4, "entry": 2.0, "leave": 0.5, "stop": 4.0, "cost_bps": 5.0, "max_half_life": 60.0, "simulations": 1000, "seed": 0}},
    "volume-profile": {"optional": {"value_share": 0.7}},
    "order-replay": {"optional": {"warmup": 0, "levels": 5}},
    "lead-lag": {"optional": {"replications": 500, "seed": 0}},
    "dispersion-trade": {"optional": {"horizon": 21, "vega": 1.0, "cost_points": 0.005, "annualization": 252}},
    "volatility-target": {"optional": {"target": 0.1, "half_lives": null, "max_exposure": 2.0, "band": 0.1, "cost_bps": 2.0, "holdout": 0.4, "replications": 1000, "seed": 0, "annualization": 252}},
    "term-structure-carry": {"optional": {"thresholds": null, "cost_points": 0.05, "spike": 1.0, "loss_limit": 0.1, "holdout": 0.4, "replications": 1000, "seed": 0, "annualization": 252}},
    "variance-carry": {"optional": {"days": 21, "margins": null, "cost_points": 0.005, "stress_multiple": 3.0, "loss_limit": 0.1, "holdout": 0.4, "replications": 1000, "seed": 0, "annualization": 252}},
    "smile-outliers": {"optional": {"tolerance": 2.0, "minimum_edge": 0.0025}},
    "book-risk": {"optional": {"names": null, "dates": null, "cash": 0.0, "confidence": 0.975, "half_life": 30.0, "participation": 0.1, "loss_limit": null, "max_name": null, "max_gross": null, "max_exit_days": null}},
  };
  // END GENERATED CALCULATOR INPUTS
  const $ = (id) => document.getElementById(id);
  const host = $("calculator-form"), editor = $("analytics-input"), picker = $("analytics-kind");
  if (!host || !editor || !picker) return;
  const LARGEST = 1_500_000, TABLE_ROWS = 40;
  const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
  const scalar = (value) => value === null || typeof value !== "object";
  const scalars = (value) => Array.isArray(value) && value.every(scalar);
  let request = null, invalid = new Map();

  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = String(text);
    return node;
  };
  const words = (name) => name.replace(/_/g, " ").replace(/^./, (letter) => letter.toUpperCase());

  /* Reading and writing cells. A cell keeps the kind of value it replaces. */
  const numeric = /^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i;
  const show = (value) => value === null ? "null" : String(value);
  function cell(text, like, where) {
    const value = text.trim();
    if (typeof like === "string") return like.length > 120 || /\n/.test(like) || like !== like.trim() ? text : value;
    if (value === "null") return null;
    if (typeof like === "boolean") { if (value === "true" || value === "false") return value === "true"; throw new Error(`${where} must be true or false.`); }
    const plain = /^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$/.test(value) ? value.replace(/,/g, "") : value;
    if (numeric.test(plain) && Number.isFinite(Number(plain))) return Number(plain);
    throw new Error(value ? `${where} is not a number: ${value.slice(0, 24)}` : `${where} is empty.`);
  }
  const lines = (text) => text.split(/\r?\n/).filter((line) => line.trim());
  function split(line) {
    const mark = line.includes("\t") ? "\t" : line.includes(";") ? ";" : line.includes(",") ? "," : null;
    return (mark ? line.split(mark) : line.trim().split(/\s+/)).map((part) => part.trim().replace(/^"(.*)"$/, "$1"));
  }
  const template = (values) => values.find((value) => value !== null && value !== undefined) ?? 0;

  /* Each shape turns a value into text or controls, and back. */
  const shapeOf = (value) => {
    if (scalar(value)) return typeof value === "string" && value.includes("\r") ? "json" : "scalar";
    if (scalars(value)) return value.some((item) => typeof item === "string" && (/[\r\n]/.test(item) || item !== item.trim() || !item)) ? "json" : "vector";
    if (Array.isArray(value) && value.length && value.every((row) => scalars(row) && row.length)) return value.some((row) => row.some((item) => typeof item === "boolean" || (typeof item === "string" && (/[,;\s"]/.test(item) || !item || numeric.test(item))))) ? "json" : "grid";
    if (Array.isArray(value) && value.length && value.every((row) => isObject(row) && Object.keys(row).length && Object.values(row).every((item) => scalar(item) || (scalars(item) && item.length && item.every((part) => typeof part === "number"))))) {
      return value.length <= TABLE_ROWS && value.every((row) => Object.values(row).every((item) => !(typeof item === "string" && (item.length > 80 || /[\r\n]/.test(item) || item !== item.trim())))) ? "table" : "json";
    }
    if (isObject(value) && Object.keys(value).length && Object.values(value).every(scalar)) return "group";
    return "json";
  };
  const vectorText = (value) => value.map(show).join(value.some((item) => typeof item === "string") ? "\n" : ", ");
  function vectorValue(text, like) {
    if (!like.length) return text.split(/[\s,;]+/).filter(Boolean).map((part) => numeric.test(part) ? Number(part) : part);
    const strings = like.some((item) => typeof item === "string"), parts = strings ? lines(text) : text.split(/[\s,;]+/).filter(Boolean);
    return parts.map((part, index) => cell(part, strings && like.every((item) => typeof item === "string") ? "" : template(like), `Value ${index + 1}`));
  }
  const gridText = (value) => value.map((row) => row.map(show).join(", ")).join("\n");
  function gridValue(text, like) {
    const texts = like.some((row) => row.some((item) => typeof item === "string"));
    return lines(text).map((line, r) => split(line).map((part, c) => {
      if (texts && part !== "null" && !numeric.test(part)) return part;
      return cell(part, 0, `Row ${r + 1}, column ${c + 1}`);
    }));
  }
  /* A value typed for a setting whose kind is not known in advance. */
  function freeValue(text) {
    const value = text.trim(), rows = lines(value);
    if (!value) return undefined;
    if (/^[[{"]/.test(value) || ["true", "false", "null"].includes(value)) { try { return JSON.parse(value); } catch { throw new Error("This is not valid JSON."); } }
    if (rows.length > 1 && rows.some((row) => split(row).length > 1)) return gridValue(value, [[0]]);
    const parts = value.split(/[\s,;]+/).filter(Boolean);
    if (parts.every((part) => numeric.test(part))) return parts.length > 1 || /[,;]/.test(value) ? parts.map(Number) : Number(parts[0]);
    return value;
  }

  /* Numbers from a file. A heading row and a first column of labels are left out. */
  function fileText(text, shape) {
    let rows = lines(text).map(split);
    const number = (part) => numeric.test(part), notes = [];
    if (rows.length > 1 && rows[0].some((part) => !number(part)) && rows[1].some(number)) { rows = rows.slice(1); notes.push("heading row"); }
    if (rows.length && rows[0].length > 1 && rows.every((row) => !number(row[0]))) { rows = rows.map((row) => row.slice(1)); notes.push("first column"); }
    if (shape === "vector" && rows.length > 1 && rows.some((row) => row.length !== 1)) throw new Error("This input takes one column of numbers. The file has more.");
    return { text: rows.map((row) => row.join(", ")).join("\n"), note: notes.length ? `Left out the ${notes.join(" and the ")}.` : "" };
  }

  function writeBack() {
    editor.value = JSON.stringify(request, null, 2);
  }
  function settle(id, note, problem) {
    if (problem) invalid.set(id, problem); else invalid.delete(id);
    note.textContent = problem || ""; note.classList.toggle("form-problem", Boolean(problem));
    const status = $("calculator-form-status");
    if (status) status.textContent = invalid.size ? `Correct ${invalid.size === 1 ? "one input" : `${invalid.size} inputs`} before running.` : "";
  }

  let serial = 0;
  function choice(options, value) {
    const node = el("select");
    [...new Set([...options, value])].forEach((option) => { const item = el("option", "", /^[A-Z]IFO$/.test(option) ? option : words(String(option).toLowerCase())); item.value = String(option); node.append(item); });
    node.value = String(value);
    return node;
  }
  function control(value, options) {
    if (typeof value === "boolean") return choice(["true", "false"], value);
    if (options) return choice(options, value);
    const node = el(typeof value === "string" && (value.length > 120 || value.includes("\n")) ? "textarea" : "input");
    if (node.tagName === "INPUT") { node.type = "text"; if (typeof value !== "string") node.inputMode = "decimal"; } else node.rows = 4;
    node.value = show(value); node.spellcheck = false; node.autocomplete = "off";
    return node;
  }
  /* One labelled control. `read` turns its text into a value and `store` keeps it. */
  function field(label, node, read, store, { wide = false, extra = null, remove = null } = {}) {
    const id = `form-field-${++serial}`, box = el("div", wide ? "form-field form-wide" : "form-field"), title = el("label", "", label), note = el("p", "form-note");
    node.id = id; title.htmlFor = id; note.id = `${id}-note`; node.setAttribute("aria-describedby", note.id);
    const update = () => {
      let problem = "";
      try { store(read(node.value)); } catch (error) { problem = error.message; }
      node.setAttribute("aria-invalid", String(Boolean(problem)));
      settle(id, note, problem);
      if (!problem) { writeBack(); if (extra?.size) extra.size(); }
    };
    node.addEventListener("input", update); if (node.tagName === "SELECT") node.addEventListener("change", update);
    const head = el("div", "form-head"); head.append(title);
    if (extra) head.append(...extra.nodes({ id, node, note, update }));
    if (remove) { const drop = el("button", "text-button", "Remove"); drop.type = "button"; drop.setAttribute("aria-label", `Remove ${label.toLowerCase()}`); drop.addEventListener("click", remove); head.append(drop); }
    box.append(head, node, note);
    return box;
  }
  function loader(shape) {
    return ({ node, note, update }) => {
      const label = el("label", "form-file", "Load CSV"), input = el("input", "sr-only"); input.type = "file"; input.accept = ".csv,.tsv,.txt";
      input.addEventListener("change", async () => {
        const file = input.files[0]; if (!file) return;
        try {
          if (file.size > LARGEST) throw new Error("This file is larger than 1.5 MB.");
          const loaded = fileText(await file.text(), shape); node.value = loaded.text; update();
          if (loaded.note && !note.textContent) note.textContent = loaded.note;
        } catch (error) { note.textContent = error.message; note.classList.add("form-problem"); }
        input.value = "";
      });
      label.append(input); return label;
    };
  }

  function table(key, options) {
    const box = el("fieldset", "form-field form-wide form-table"), scroll = el("div", "form-scroll"), legend = el("legend", "", words(key));
    scroll.tabIndex = 0; scroll.setAttribute("role", "region"); scroll.setAttribute("aria-label", `${words(key)}, editable rows`);
    const draw = () => {
      const rows = request[key], columns = [...new Set(rows.flatMap((row) => Object.keys(row)))], node = el("table"), head = el("tr"), body = el("tbody"), note = el("p", "form-note");
      const like = Object.fromEntries(columns.map((column) => [column, rows.map((row) => row[column]).find((item) => item !== undefined && item !== null) ?? null]));
      const whole = Object.fromEntries(columns.map((column) => [column, rows.every((row) => column in row)]));
      columns.forEach((column) => { const title = el("th", "", words(column)); title.scope = "col"; head.append(title); });
      const last = el("th"); last.scope = "col"; last.append(el("span", "sr-only", "Row actions")); head.append(last);
      rows.forEach((row, index) => {
        const line = el("tr");
        columns.forEach((column) => {
          const list = Array.isArray(like[column]), present = column in row, own = row[column], kind = like[column];
          const input = control(present && !list ? row[column] : list ? (present ? row[column].map(show).join(" ") : "") : typeof kind === "boolean" ? kind : "", options?.[`${key}.${column}`]);
          const required = whole[column];
          if (!present) input.value = "";
          const id = `form-cell-${++serial}`, where = `${words(column)}, row ${index + 1}`; input.id = id; input.setAttribute("aria-label", where);
          const change = () => {
            let problem = "";
            try {
              if (input.value.trim()) row[column] = list ? input.value.split(/[\s,;]+/).filter(Boolean).map((part) => cell(part, 0, where)) : cell(input.value, present ? own ?? kind : kind, where);
              else if (!required) delete row[column];
              else if (typeof own === "string") row[column] = "";
              else throw new Error(`${where} is empty.`);
            } catch (error) { problem = error.message; }
            input.setAttribute("aria-invalid", String(Boolean(problem))); settle(id, note, problem); if (!problem) writeBack();
          };
          input.addEventListener("input", change); if (input.tagName === "SELECT") input.addEventListener("change", change);
          const place = el("td", list ? "form-list" : ""); place.append(input); line.append(place);
        });
        const drop = el("button", "text-button", "Remove"); drop.type = "button"; drop.disabled = rows.length === 1; drop.setAttribute("aria-label", `Remove row ${index + 1} of ${words(key).toLowerCase()}`);
        drop.addEventListener("click", () => { rows.splice(index, 1); writeBack(); render(); });
        const place = el("td"); place.append(drop); line.append(place); body.append(line);
      });
      const top = el("thead"); top.append(head); node.append(top, body);
      const add = el("button", "text-button", "Add a row"); add.type = "button"; add.disabled = rows.length >= TABLE_ROWS;
      add.addEventListener("click", () => { rows.push(structuredClone(rows[rows.length - 1])); writeBack(); render(); });
      scroll.append(node); box.append(legend, scroll, note, add);
    };
    draw();
    return box;
  }

  function build(key, options, remove) {
    const value = request[key], store = (next) => { request[key] = next; }, shape = shapeOf(value);
    if (shape === "scalar") return field(words(key), control(value, options?.[key]), (text) => value === null ? freeValue(text) ?? null : cell(text, value, words(key)), store, { wide: typeof value === "string" && value.length > 40, remove });
    if (shape === "table") return table(key, options);
    if (shape === "group") {
      const box = el("fieldset", "form-field form-wide form-group"), inner = el("div", "form-fields");
      box.append(el("legend", "", words(key)));
      Object.keys(value).forEach((name) => inner.append(field(words(name), control(value[name]), (text) => cell(text, value[name] ?? 0, words(name)), (next) => { value[name] = next; })));
      box.append(inner); return box;
    }
    const node = el("textarea"); node.spellcheck = false; node.wrap = shape === "vector" ? "soft" : "off";
    const size = el("span", "form-size"), measure = () => { const now = request[key]; size.textContent = shape === "grid" ? `${now.length} rows × ${Math.max(...now.map((row) => row.length))} columns` : shape === "vector" ? `${now.length} values` : ""; };
    const [text, read] = shape === "vector" ? [vectorText(value), (raw) => vectorValue(raw, value)] : shape === "grid" ? [gridText(value), (raw) => { const next = gridValue(raw, value); if (!next.length) throw new Error("At least one row is needed."); return next; }]
      : [JSON.stringify(value, null, 1), (raw) => { try { return JSON.parse(raw); } catch { throw new Error("This is not valid JSON."); } }];
    node.value = text; node.rows = shape === "vector" ? Math.min(5, 2 + Math.floor(text.length / 160)) : Math.min(7, 2 + lines(text).length);
    measure();
    const numbers = shape === "grid" ? value.every((row) => row.every((item) => typeof item !== "string")) : shape === "vector" && value.length > 0 && value.every((item) => typeof item !== "string");
    return field(words(key), node, read, store, { wide: true, remove, extra: { size: measure, nodes: (parts) => [size, ...(numbers ? [loader(shape)(parts)] : [])] } });
  }

  function optionalPicker(known) {
    const missing = Object.keys(known).filter((name) => !(name in request));
    if (!missing.length) return null;
    const box = el("div", "form-field form-wide form-optional"), label = el("label", "", "Add an optional setting"), node = el("select"); node.id = "form-optional"; label.htmlFor = node.id;
    const first = el("option", "", "Choose a setting"); first.value = ""; node.append(first);
    missing.forEach((name) => { const value = known[name], item = el("option", "", value === null ? words(name) : `${words(name)}, normally ${Array.isArray(value) ? value.join(", ") : words(String(value).toLowerCase())}`); item.value = name; node.append(item); });
    node.addEventListener("change", () => {
      const name = node.value; if (!name) return;
      if (known[name] !== null) { request[name] = structuredClone(known[name]); writeBack(); render(name); return; }
      const free = el("textarea"); free.rows = 2; free.spellcheck = false;
      const entry = field(words(name), free, (text) => { const value = freeValue(text); if (value === undefined) throw new Error("Enter a value, or remove this setting."); return value; }, (value) => { request[name] = value; },
        { wide: true, remove: () => { delete request[name]; writeBack(); render(); } });
      box.before(entry); node.querySelector(`option[value="${name}"]`).remove(); node.value = ""; free.focus();
    });
    box.append(label, node);
    return box;
  }

  function render(focus = "") {
    invalid = new Map(); serial = 0;
    if (!request) return;
    const known = calculatorInputs[picker.value] || {}, fields = el("div", "form-fields"), optional = known.optional || {};
    const status = el("p", "form-note form-problem"); status.id = "calculator-form-status"; status.setAttribute("role", "status");
    Object.keys(request).forEach((key) => {
      const box = build(key, known.choices, key in optional ? () => { delete request[key]; writeBack(); render(); } : null);
      fields.append(box);
      if (key === focus) queueMicrotask(() => box.querySelector("input,select,textarea")?.focus());
    });
    const more = optionalPicker(optional); if (more) fields.append(more);
    host.replaceChildren(fields, status);
  }
  function message(text) { request = null; invalid = new Map(); host.replaceChildren(el("p", "form-note", text)); }
  function sync() {
    const text = editor.value;
    if (text.length > LARGEST) { message("This request is too large for the form. Edit the JSON below."); return; }
    if (/(^|[\s[:,])-?\d{16,}/.test(text.replace(/"(?:[^"\\]|\\.)*"/g, '""'))) { message("This request holds numbers too long for the form to keep exactly. Edit the JSON below."); return; }
    let parsed;
    try { parsed = JSON.parse(text); } catch { message("The JSON below is not complete. The form returns once it is."); return; }
    if (!isObject(parsed)) { message("The request must be a JSON object."); return; }
    request = parsed; render();
  }
  /* What the form would send if every control were read again. */
  function reread() {
    const before = JSON.stringify(request);
    host.querySelectorAll("input:not([type=file]),textarea,select:not(#form-optional)").forEach((node) => node.dispatchEvent(new Event("input")));
    return { same: JSON.stringify(request) === before && !invalid.size, problems: [...invalid.values()] };
  }

  /* The JSON still holds the last valid value, so running now would not use what is on screen. */
  document.addEventListener("click", (event) => {
    if (!invalid.size || !event.target.closest?.("#run-analysis")) return;
    event.preventDefault(); event.stopImmediatePropagation(); $([...invalid.keys()][0])?.focus();
  }, true);
  editor.addEventListener("input", sync);
  window.GigCalculatorForm = { sync, reread };
  if (editor.value) sync();
})();
