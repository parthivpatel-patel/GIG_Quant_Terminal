/* Fund desk: a simulated fund's entries, valuation, official NAVs and statement checks, inside Portfolio.
 * Amounts stay text until they are shown. Nothing here can prepare or send an order or a payment. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("fund-desk");
  if (!root) return;
  const { el, words, day, known, number, percent, stateClass, select, input, field, facts, table } = window.GigDesk;
  const LINES = { price_gains: "Price moves", currency_gains: "Currency moves", income: "Dividends and coupons", trading_fees: "Trading fees", other_cash: "Other cash", financing: "Interest and stock borrowing", management_fees: "Management fees", performance_fees: "Performance fees" };
  const LIMITS = { max_gross: "Total exposure", max_net: "Net exposure", max_name: "Largest name" };
  const NAME = ["instrument_id", "Name"], STRATEGY = ["strategy", "Strategy"], CURRENCY = ["currency", "Currency"];
  const KINDS = {
    TRADE: ["Trade", [STRATEGY, NAME, CURRENCY, ["quantity", "Quantity, negative if sold"], ["price", "Price"], ["fee", "Fee"], ["multiplier", "Units per contract"], ["style", "Paid", [["CASH", "In full, like a share or option"], ["FUTURE", "By daily gains, like a future"]]]]],
    CONTRIBUTE: ["Contribution", [["investor", "Investor"], ["amount", "Amount in the fund's currency"]]], REDEEM: ["Redemption", [["investor", "Investor"], ["units", "Units, or ALL"]]],
    INCOME: ["Dividend or coupon", [NAME, ["per_share", "Amount per share"]]], SPLIT: ["Split", [NAME, ["ratio", "New shares per old share"]]],
    CASH: ["Other cash", [STRATEGY, CURRENCY, ["amount", "Amount, negative if paid"], ["reason", "Reason", ["INTEREST", "BORROW_FEE", "EXPENSE", "TAX", "OTHER"].map((value) => [value, words(value)])]]],
    CONVERT: ["Currency conversion", [["sell_currency", "Currency sold"], ["sold", "Amount sold"], ["buy_currency", "Currency bought"], ["bought", "Amount bought"]]],
    RATE: ["Exchange rate", [CURRENCY, ["rate", "Value of one unit in the fund's currency"]]], PRICE: ["Price by hand", [NAME, ["price", "Price"]]] };
  const TERMS = [["management_fee", "Management fee, % a year"], ["performance_fee", "Performance fee, % of gains above the last peak"], ["hurdle", "Hurdle before a performance fee, % a year"], ["debit_rate", "Interest paid on borrowed cash, %"], ["credit_rate", "Interest earned on cash, %"], ["borrow_rate", "Cost of borrowing shares, %"]];
  const BOUNDS = [["max_gross", "Total exposure, % of NAV"], ["max_net", "Net exposure, % of NAV"], ["max_name", "Largest name, % of NAV"], ["margin_long", "Margin on long positions, %"], ["margin_short", "Margin on short positions, %"]];
  const state = { rows: [], bars: [], chosen: null, detail: null, statement: null, busy: "", message: "", failed: false, asking: "", loaded: false };
  const opening = () => ({ name: "", base: "USD", stored: "", open: false });
  let fresh = opening();
  const draft = { kind: "CONTRIBUTE", date: new Date().toISOString().slice(0, 10), strategy: "Core" }, USUAL = { fee: "0", multiplier: "1", style: "CASH", reason: "INTEREST", units: "ALL" }, view = { date: "", paste: "", pasting: false, positions: "", cash: "", checking: false };

  /* Names carry over between kinds of entry; amounts, currencies and choices belong to their own kind. */
  const slot = (key) => ["strategy", "instrument_id", "investor"].includes(key) ? key : `${draft.kind}.${key}`;
  const forget = () => Object.keys(draft).filter((key) => key.includes(".")).forEach((key) => { delete draft[key]; });
  const button = (label, action, className = "button secondary", id = "") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy); if (id) node.id = id;
    node.addEventListener("click", action);
    return node;
  };
  const visible = () => location.hash.slice(1) === "portfolio";
  const call = (body) => window.GigDesk.call("fund", body, "This fund is no longer open.", "The request was refused. Check the name, the currency and the terms; a name can be used once.");
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; state.asking = ""; render();
  }
  async function refresh() {
    state.rows = (await call({ operation: "list" })).funds; state.loaded = true;
    if (!state.rows.some((row) => row.name === state.chosen)) { state.chosen = null; state.detail = null; }
  }
  const value = async () => { state.detail = await call({ operation: "value", name: state.chosen, ...(view.date ? { date: view.date } : {}) }); };
  const load = () => work("Loading funds", async () => { await refresh(); state.bars = (await window.GigDesk.catalog()).bars.filter((row) => row.readable); if (state.chosen) await value(); });
  const choose = (name) => work("Valuing the fund", async () => { state.chosen = name; state.detail = null; state.statement = null; view.date = ""; forget(); await value(); });
  const sources = () => { const seen = new Map(); state.bars.forEach((row) => { const key = JSON.stringify([row.source, row.classification]); seen.set(key, [...(seen.get(key) ?? []), row.currency]); }); return [...seen].map(([key, currencies]) => [key, `${JSON.parse(key)[0]} · ${words(JSON.parse(key)[1])} · ${currencies.join(", ")}`]); };
  const plain = (text) => text.replace(/[,\s]/g, "");
  const share = (text) => String(Number((Number(plain(text)) / 100).toFixed(10)));
  const create = () => work("Opening the fund", async () => {
    const terms = { base_currency: fresh.base.toUpperCase() }, name = fresh.name.trim(), stored = fresh.stored ? JSON.parse(fresh.stored) : null;
    [...TERMS, ...BOUNDS].forEach(([key]) => { if (fresh[key]) terms[key] = share(fresh[key]); });
    const found = await call({ operation: "open", name, terms, ...(stored ? { source: stored[0], classification: stored[1] } : {}) });
    fresh = opening(); state.statement = null; view.date = ""; forget(); draft.kind = "CONTRIBUTE";
    await refresh(); state.chosen = name; state.detail = found;
    return `${name} is open. Record a contribution, then make the first NAV official.`;
  });
  const refused = (found) => { if (found.refused) throw new Error(`Nothing was changed: ${found.refused}.`); };
  const record = (entries, label) => work(label, async () => {
    const found = await call({ operation: "record", name: state.chosen, entries }); refused(found);
    await refresh(); await value(); view.paste = "";
    return `Recorded ${found.recorded === 1 ? "one entry" : `${found.recorded} entries`}.`;
  });
  const remove = (entry) => work("Removing the entry", async () => { refused(await call({ operation: "void", name: state.chosen, entry_ids: [entry.entry_id] })); await refresh(); await value(); return "The entry is removed. Its record is kept."; });
  const strike = (date) => work("Making the NAV official", async () => {
    const found = await call({ operation: "strike", name: state.chosen, date }); refused(found);
    await refresh(); view.date = ""; await value();
    return `The NAV of ${date} is official: ${number(Number(found.struck.nav), 2)}, or ${number(Number(found.struck.unit_price), 4)} a unit.`;
  });
  const replay = () => work("Checking official NAVs", async () => {
    const found = await call({ operation: "replay", name: state.chosen });
    if (!found.revised_prices.length) return `${found.reproduced} official NAVs reproduce exactly, and no price used in the last one has been revised.`;
    return `${found.reproduced} official NAVs reproduce exactly. Prices revised since ${found.last_date} would change it by ${number(Number(found.effect), 2)}: ${found.revised_prices.map((row) => `${row.instrument_id} was ${row.used}, now ${row.now}`).join("; ")}.`;
  });
  const lines = (text, first, second) => text.split("\n").map((line) => line.trim()).filter(Boolean).map((line) => { const at = line.indexOf(","); if (at < 1) throw new Error(`"${line}" needs a name, a comma and an amount.`); return { [first]: line.slice(0, at).trim(), [second]: plain(line.slice(at + 1)) }; });
  const check = () => work("Comparing with the statement", async () => {
    const statement = { positions: lines(view.positions, "instrument_id", "quantity"), cash: lines(view.cash, "currency", "amount") };
    const found = await call({ operation: "reconcile", name: state.chosen, statement, ...(view.date ? { date: view.date } : {}) }); refused(found);
    state.statement = found.statement; await refresh(); await value();
    return found.statement.state === "MATCHED" ? `All ${found.statement.matched} lines match.` : `${found.statement.breaks.length} of ${found.statement.breaks.length + found.statement.matched} lines differ.`;
  });
  function pasted(text) {
    const rows = text.split("\n").map((line) => line.trim()).filter(Boolean).map((line) => line.split(",").map((cell) => cell.trim()));
    if (rows.length < 2 || !rows[0].includes("kind") || !rows[0].includes("date")) throw new Error("The first line names the columns, including kind and date.");
    return rows.slice(1).map((cells, place) => { if (cells.length > rows[0].length) throw new Error(`Line ${place + 2} has more cells than the first line. Write amounts without commas.`); return Object.fromEntries(rows[0].map((key, at) => [key, cells[at] ?? ""]).filter(([, cell]) => cell !== "")); });
  }

  const block = (heading, ...content) => { const node = el("div", "desk-block"); node.append(el("h4", null, heading), ...content); return node; };
  const drawn = (kind, data) => window.GigFigures ? window.GigFigures.draw(kind, data, {}, null).filter((node) => node.matches("figure")) : [];
  const amount = (text, digits = 0) => text === null || text === undefined ? "—" : number(Number(text), digits);
  const bind = (id, label, control, owner, key, required = true) => { const cell = field(id, label, control); control.required = required; control.value = owner[key] ?? ""; const keep = () => { owner[key] = control.value; }; control.addEventListener("input", keep); control.addEventListener("change", keep); return cell; };
  const decimal = () => input("text", { inputMode: "decimal", autocomplete: "off", maxLength: 40 });

  function creator() {
    const box = el("details", "desk-new"), form = el("form", "desk-form"), choices = sources(); box.open = fresh.open; box.addEventListener("toggle", () => { fresh.open = box.open; });
    const percents = (legend, rows) => { const group = el("fieldset"), grid = el("div", "desk-limits"); rows.forEach(([key, label]) => grid.append(bind(`fund-${key}`, label, input("number", { min: 0, step: "any" }), fresh, key, false))); group.append(el("legend", null, legend), grid); return group; };
    const code = input("text", { minLength: 3, maxLength: 3, pattern: "[A-Za-z]{3}" });
    form.append(bind("fund-name", "Fund name", input("text", { maxLength: 64 }), fresh, "name"), bind("fund-base", "Currency", code, fresh, "base"), bind("fund-stored", "Prices from stored bars", select([["", "None, I will enter prices"], ...choices]), fresh, "stored", false),
      percents("Fees and financing. Leave one empty for zero", TERMS), percents("Limits and margin. Leave one empty to skip it", BOUNDS));
    const submit = el("button", "button primary", "Open fund"); submit.type = "submit"; submit.id = "fund-create"; submit.disabled = Boolean(state.busy); const row = el("div", "desk-actions"); row.append(submit); form.append(row);
    form.addEventListener("submit", (event) => { event.preventDefault(); create(); });
    box.append(el("summary", null, "New fund"), form);
    return box;
  }
  function funds() {
    const wrap = table("Funds", ["Fund", "Statement", "Last official NAV", "Unit price", "Dated"], state.rows.map((row) => ["", "", row.last_nav ? `${amount(row.last_nav)} ${row.base_currency}` : "None yet", amount(row.unit_price, 4), day(row.last_date)]));
    wrap.querySelectorAll("tbody tr").forEach((line, place) => {
      const item = state.rows[place], node = button(item.name, () => choose(item.name), "desk-open"); node.setAttribute("aria-pressed", String(item.name === state.chosen)); line.className = item.name === state.chosen ? "desk-chosen" : "";
      line.children[0].append(node, el("p", "desk-factors", `${item.entries} ${item.entries === 1 ? "entry" : "entries"}, ${item.official_navs} official ${item.official_navs === 1 ? "NAV" : "NAVs"}`));
      line.children[1].append(el("span", `desk-state ${stateClass(item.statement)}`, words(item.statement)));
    });
    return wrap;
  }

  function recorder() {
    const group = el("div", "desk-block"), form = el("form", "desk-form"), kind = select(Object.entries(KINDS).map(([key, [label]]) => [key, label])), names = el("datalist"); names.id = "fund-names";
    const source = state.detail.fund.source; [...new Set(state.bars.filter((row) => row.source === source).flatMap((row) => row.names.map((item) => item.instrument_id)))].forEach((name) => { const option = el("option"); option.value = name; names.append(option); });
    form.append(names, field("fund-kind", "Entry", kind), bind("fund-date", "Date", input("date"), draft, "date")); kind.value = draft.kind; kind.addEventListener("change", () => { draft.kind = kind.value; render(); });
    const fields = KINDS[draft.kind][1];
    fields.forEach(([key, label, options]) => { const label_ = ["strategy", "instrument_id", "investor"].includes(key), control = options ? select(options) : /currency/.test(key) ? input("text", { minLength: 3, maxLength: 3, pattern: "[A-Za-z]{3}" }) : label_ ? input("text", { maxLength: 128, autocomplete: "off" }) : decimal(); if (key === "instrument_id") control.setAttribute("list", "fund-names"); draft[slot(key)] ??= key === "currency" && draft.kind !== "RATE" ? state.detail.fund.terms.base_currency : USUAL[key] ?? ""; form.append(bind(`fund-entry-${key}`, label, control, draft, slot(key))); });
    const submit = el("button", "button primary", "Record entry"); submit.type = "submit"; submit.id = "fund-record"; submit.disabled = Boolean(state.busy); form.append(submit);
    form.addEventListener("submit", (event) => { event.preventDefault(); record([Object.fromEntries([["kind", draft.kind], ["date", draft.date], ...fields.map(([key, , options]) => { const text = draft[slot(key)].trim(); return [key, options || ["strategy", "instrument_id", "investor"].includes(key) ? text : /currency/.test(key) || key === "units" ? text.toUpperCase() : plain(text)]; })])], "Recording the entry"); });
    const many = el("details"), area = el("textarea"), send = button("Record all lines", () => { try { record(pasted(view.paste), "Recording the lines"); } catch (problem) { state.failed = true; state.message = problem.message; render(); } }, "button secondary", "fund-paste-send"); many.open = view.pasting; many.addEventListener("toggle", () => { view.pasting = many.open; }); area.rows = 5; area.spellcheck = false;
    area.placeholder = "kind,date,strategy,instrument_id,currency,quantity,price,fee\nTRADE,2026-03-02,Core,ABC,USD,100,25.40,1";
    many.append(el("summary", null, "Paste several"), bind("fund-paste", "Comma-separated lines. The first names the columns", area, view, "paste", false), send); many.className = "desk-paste";
    group.append(el("h4", null, "Record an entry"), form, many);
    return group;
  }
  const describe = (row) => KINDS[row.kind][1].filter(([key]) => !(key === "multiplier" && row[key] === "1") && !(key === "style" && row[key] === "CASH") && !(key === "fee" && row[key] === "0")).map(([key]) => key === "style" ? "future" : key === "fee" ? `fee ${row[key]}` : key === "multiplier" ? `× ${row[key]}` : key === "price" && row.kind === "TRADE" ? `at ${row[key]}` : key === "reason" ? words(row[key]).toLowerCase() : row[key]).join(" ");
  function entries(data) {
    const wrap = table("Entries", ["Date", "Entry", "Detail", "State"], data.entries.map((row) => [row.date, KINDS[row.kind][0], describe(row), row.closed ? "Closed" : ""])); wrap.classList.add("desk-chain", "desk-entries");
    wrap.querySelectorAll("tbody tr").forEach((line, place) => { const row = data.entries[place]; if (row.closed) return; const node = button("Remove", () => remove(row), "desk-add"); node.setAttribute("aria-label", `Remove ${KINDS[row.kind][0].toLowerCase()} of ${row.date}: ${describe(row)}`); line.children[3].append(node); });
    return block(`Entries${data.entry_count > data.entries.length ? `, the newest ${data.entries.length} of ${data.entry_count}` : ""}`, wrap);
  }
  function statement() {
    const box = el("details", "desk-paste"), positions = el("textarea"), cash = el("textarea"), grid = el("div", "desk-blocks"), found = state.statement ?? state.detail.checks[0]?.result; positions.rows = 4; cash.rows = 4; positions.placeholder = "ABC, 100"; cash.placeholder = "USD, 25000.00"; box.open = view.checking; box.addEventListener("toggle", () => { view.checking = box.open; });
    grid.append(bind("fund-statement-positions", "Positions on the statement: name, quantity", positions, view, "positions", false), bind("fund-statement-cash", "Cash on the statement: currency, amount", cash, view, "cash", false));
    box.append(el("summary", null, "Compare with a broker or custodian statement"), grid, button("Compare", check, "button secondary", "fund-compare"));
    if (found) box.append(el("p", "desk-note", found.breaks.length ? `Last comparison, books of ${found.date}: ${found.matched} lines matched and ${found.breaks.length} did not.` : `Last comparison, books of ${found.date}: all ${found.matched} lines matched.`));
    if (found?.breaks.length) box.append(table("Statement differences", ["Line", "Books", "Statement", "Difference", "Worth", "Reason"], found.breaks.map((row) => [`${row.name} ${row.kind.toLowerCase()}`, amount(row.books, 2), amount(row.statement, 2), amount(row.difference, 2), amount(row.value, 2), words(row.state)])));
    return box;
  }

  function summary(data) {
    const now = data.valuation, terms = data.fund.terms, over = now.limits.filter((row) => row.state === "OVER").map((row) => LIMITS[row.limit].toLowerCase());
    if (!now.official.length) return `No NAV is official yet. Making ${now.date} official issues units at ${amount(terms.initial_price, 4)} each for ${now.waiting.length === 1 ? "one waiting order" : `${now.waiting.length} waiting orders`}.`;
    const worth = `On ${now.date} the fund is worth ${amount(now.nav, 2)} ${now.base_currency}, ${amount(now.unit_price, 4)} a unit`, change = Number(now.unit_price) / Number(terms.initial_price) - 1;
    const warnings = [...(over.length ? [`over its limit on ${over.join(" and ")}`] : []), ...(now.margin?.state === "CALL" ? [`short of margin by ${amount(String(-Number(now.margin.excess)))}`] : [])];
    return `${worth}, ${percent(Math.abs(change))} ${change < 0 ? "below" : "above"} its first price.${warnings.length ? ` It is ${warnings.join(", and ")}.` : ""}`;
  }
  function valued(data) {
    const now = data.valuation, parts = [el("p", "desk-verdict-line", summary(data))], blocks = el("div", "desk-blocks"), last = now.official.at(-1), old = now.positions.filter((row) => row.priced_on && row.priced_on < now.date);
    if (now.waiting.length && last) parts.push(el("p", "desk-note", `${now.waiting.length === 1 ? "One order waits" : `${now.waiting.length} orders wait`} for the next official NAV and ${now.waiting.length === 1 ? "is" : "are"} not in this value.`));
    if (old.length) parts.push(el("p", "desk-note desk-problem", `Older prices are used for ${old.map((row) => `${row.instrument_id} (${row.priced_on})`).join(", ")}.`));
    if (!last) return parts;
    parts.push(facts([["Long", amount(now.long)], ["Short", amount(now.short)], ["Units", amount(now.units, 2)], ["Profit so far", amount(String(Object.values(now.profit).reduce((sum, text) => sum + Number(text), 0)))], ["Return between official NAVs", percent(data.performance?.time_weighted_return)],
      ...(data.performance?.days >= 365 ? [["Return on investors' money, a year", percent(data.performance.annual_money_weighted_return)]] : []), ...(now.margin ? [["Margin needed", amount(now.margin.required)], ["Left over", amount(now.margin.excess)]] : [])]));
    if (now.path.length > 1) blocks.append(...drawn("fund-unit-price", now));
    blocks.append(...drawn("fund-profit", now));
    if (now.positions.length) blocks.append(block("Positions", table("Positions", ["Name", "Quantity", "Price", "Exposure", "Of NAV", "Profit", "From currency"], now.positions.map((row) => [`${row.instrument_id}, ${row.strategy}`, amount(row.quantity, 4), row.price === null ? "—" : `${amount(row.price, 4)} ${row.currency}`, amount(row.exposure), percent(row.exposure_share), amount(row.profit), amount(row.currency_part)]))));
    if (now.strategies.length) blocks.append(block("Strategies", table("Strategies", ["Strategy", "Profit", "Long", "Short", "Positions"], now.strategies.map((row) => [row.strategy, amount(row.profit), amount(row.long), amount(row.short), number(row.positions)]))));
    if (now.limits.some((row) => row.state !== "NOT_SET")) blocks.append(block("Limits", table("Limits", ["Measure", "Now", "Limit", "State"], now.limits.map((row) => [LIMITS[row.limit], percent(row.value), known(row.bound) ? percent(row.bound) : "None", row.state === "NOT_SET" ? "—" : words(row.state)]))));
    blocks.append(block("Cash", table("Cash", ["Currency", "Amount", `In ${now.base_currency}`], now.cash.map((row) => [row.currency, amount(row.amount, 2), amount(row.value, 2)]))),
      block("Investors", table("Investors", ["Investor", "Units", "Value", "Share"], now.investors.map((row) => [row.investor, amount(row.units, 4), amount(row.value, 2), percent(row.share)]))),
      block("Official NAVs", table("Official NAVs", ["Date", "NAV", "Unit price", "Management fee", "Performance fee", "Paid in", "Paid out"], now.official.slice(-60).reverse().map((row) => [row.date, amount(row.nav, 2), amount(row.unit_price, 4), amount(row.management_fee, 2), amount(row.performance_fee, 2), amount(row.contributed, 2), amount(row.redeemed, 2)]))));
    parts.push(blocks);
    return parts;
  }
  function detail() {
    const box = el("section", "desk-detail"), data = state.detail; box.setAttribute("aria-label", "Selected fund");
    if (!state.chosen) { box.append(el("p", "desk-note", "Open a fund to value it, record entries and make NAVs official.")); return box; }
    box.append(el("h3", null, state.chosen));
    if (!data) return box;
    const row = el("div", "desk-actions"), now = data.valuation, last = now?.official.at(-1)?.date ?? "";
    if (state.asking) {
      const closing = state.asking === "close";
      row.append(el("p", "desk-note", closing ? "The fund leaves the list. Its record is kept." : `Entries dated ${now.date} or earlier can no longer be added or removed, and the prices used are kept with the NAV.`),
        button(closing ? "Confirm: close this fund" : `Confirm: make ${now.date} official`, () => closing ? work("Closing the fund", async () => { const name = state.chosen; await call({ operation: "close", name }); await refresh(); return `${name} is closed. Its record is kept.`; }) : strike(now.date), "button primary", "fund-confirm"), button("Cancel", () => { state.asking = ""; render(); }));
    } else {
      const ask = (what) => () => { state.asking = what; render(); $("fund-confirm").focus(); }, official = button("Make this NAV official", ask("strike"), "button secondary", "fund-strike"), again = button("Check official NAVs", replay, "button secondary", "fund-replay");
      official.disabled = official.disabled || !now || now.date <= last; again.disabled = again.disabled || !last;
      const date = bind("fund-value-date", "Value on (empty for the newest)", input("date"), view, "date", false); date.className = "desk-inline";
      row.append(date, button("Value", () => work("Valuing the fund", value), "button secondary", "fund-value"), official, again, button("Close fund", ask("close"), "button secondary", "fund-close"));
    }
    box.append(row, ...(now ? valued(data) : [el("p", "desk-verdict-line", data.entry_count ? `The fund cannot be valued: ${data.not_valued}.` : "Record a contribution to start.")]), recorder());
    if (data.entries.length) box.append(entries(data));
    if (last) box.append(statement());
    return box;
  }

  function render() {
    const opened = root.querySelector("details.desk-new");
    if (opened) fresh.open = opened.open;
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "", head = el("div", "panel-header"), title = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "Fund desk"); heading.id = "fund-desk-title";
    title.append(el("p", "panel-kicker", "RECORD, VALUE, RECONCILE"), heading); tools.append(button("Refresh", load, "button secondary", "fund-refresh")); head.append(title, tools);
    const total = (key) => state.loaded ? state.rows.reduce((sum, row) => sum + key(row), 0) : "—";
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const body = el("div", "desk-body"); if (state.rows.length) body.append(funds(), detail()); else body.append(el("p", "desk-note", state.loaded ? "No funds are open yet." : ""));
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, facts([["Open funds", total(() => 1)], ["Official NAVs", total((row) => row.official_navs)], ["Statements that differ", total((row) => Number(row.statement === "BREAKS"))]], "desk-counts"), creator(), status, body,
      el("p", "desk-note", "Simulated books, not a book of record. One share class; fees are charged at each official NAV. Taxes and settlement delays are not modeled. No order or payment is prepared or sent."));
    if (held && $(held)) $(held).focus({ preventScroll: true });
  }

  window.addEventListener("hashchange", () => { render(); if (visible() && !state.loaded) load(); });
  render();
  if (visible()) load();
})();
