/* Execution desk: orders drafted from a target, planned over several days, filled on later stored bars and booked to a simulated fund.
 * It sits inside Execution. Nothing here can send an order. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("execution-desk");
  if (!root) return;
  const { el, words, day, known, number, percent, stateClass, sourceKey, sourceLabel, select, input, field, facts, table } = window.GigDesk;

  const STYLES = { CHOSEN: "Chosen", FASTEST: "Fastest allowed", EVEN: "Even" };
  const CAUSES = { market_move: "Market move", spread: "Spread", impact: "Impact", fees: "Fees", unfilled: "Not filled" };
  const TERMS = [["days", "Days to finish", { min: 1, max: 30, step: 1 }, 1], ["max_participation", "Most of a day's volume, %", { min: .1, max: 50, step: "any" }, 100], ["risk_weight", "Weight on risk, 0 for cost alone", { min: 0, max: 10, step: "any" }, 1],
    ["spread_bps", "Spread, basis points", { min: 0, max: 1000, step: "any" }, 1], ["impact", "Impact, 0.5 is usual", { min: 0, max: 10, step: "any" }, 1], ["fee_bps", "Fee, basis points", { min: 0, max: 500, step: "any" }, 1]];
  const state = { rows: [], bars: [], books: [], studies: [], funds: [], chosen: null, detail: null, preview: null, busy: "", message: "", failed: false, asking: "", loaded: false };
  const opening = () => ({ open: false, name: "", from: "OWN", book: "", study: "", capital: "1000000", fund: "", strategy: "", source: "", orders: "", cutoff: "", days: "5", max_participation: "10", risk_weight: "0.5", spread_bps: "4", impact: "0.5", fee_bps: "0.5" });
  let fresh = opening();
  const booking = { fund: "", strategy: "Core" };

  const button = (label, action, className = "button secondary", id = "") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy); if (id) node.id = id;
    node.addEventListener("click", action);
    return node;
  };
  const visible = () => location.hash.slice(1) === "execution";
  const REFUSED = "The request was refused. Check the name, the orders and the terms; a name can be used once.";
  const call = (body) => window.GigDesk.call("execution-desk", body, "This program, book or fund is no longer saved.", REFUSED);
  const other = (action, key) => window.GigDesk.call(action, { operation: "list" }, "Saved work could not be read.", "Saved work could not be read.").then((found) => found[key]);
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; state.asking = ""; render();
  }
  async function refresh() {
    state.rows = (await call({ operation: "list" })).programs; state.loaded = true;
    if (!state.rows.some((row) => row.name === state.chosen)) { state.chosen = null; state.detail = null; }
  }
  const show = async () => { state.detail = await call({ operation: "show", name: state.chosen }); };
  const load = () => work("Loading programs", async () => {
    await refresh();
    state.bars = (await window.GigDesk.catalog()).bars.filter((row) => row.readable);
    state.books = await other("book-risk", "books"); state.studies = await other("alpha-team", "studies"); state.funds = await other("fund", "funds");
    if (state.chosen) await show();
  });
  const choose = (name) => work("Opening the program", async () => { state.chosen = name; state.detail = null; await show(); });
  const cutoff = () => fresh.cutoff ? { as_of: `${fresh.cutoff}T23:59:59Z` } : {};
  const plain = (text) => text.replace(/[\s_]/g, "");

  function ordered() {
    const rows = fresh.orders.split("\n").map((line) => line.trim()).filter(Boolean).map((line) => {
      const cells = line.split(",").map((cell) => cell.trim()), shares = Number(plain(cells[1] ?? "")), limit = cells[2] ? Number(plain(cells[2])) : null;
      if (!cells[0] || cells.length > 3 || !Number.isInteger(shares) || !shares || (limit !== null && !(limit > 0))) throw new Error(`"${line}" needs a name, whole shares without thousands separators and, if you want one, a limit.`);
      return { instrument_id: cells[0], shares, ...(limit === null ? {} : { limit }) };
    });
    if (!rows.length) throw new Error("Write at least one order.");
    if (rows.length > 32) throw new Error(`A program takes 32 orders and there are ${rows.length}.`);
    const twice = rows.find((row, place) => rows.findIndex((item) => item.instrument_id === row.instrument_id) !== place);
    if (twice) throw new Error(`${twice.instrument_id} is ordered twice.`);
    return rows;
  }
  function request() {
    if (!fresh.source) throw new Error("Choose the stored bars to trade on.");
    const [source, classification, currency] = JSON.parse(fresh.source);
    return { source, classification, currency, orders: ordered(), terms: Object.fromEntries(TERMS.map(([key, , , scale]) => [key, Number((Number(fresh[key]) / scale).toFixed(10))])), ...cutoff() };
  }
  const refused = (found, prefix) => { if (found.refused) throw new Error(`${prefix}: ${found.refused}.`); };
  const draft = () => work("Drafting orders", async () => {
    if (fresh.from === "BOOK" && !fresh.book) throw new Error("Choose a saved book.");
    if (fresh.from === "STUDY" && !fresh.study) throw new Error("Choose a tracked study.");
    const found = await call({ operation: "draft", ...(fresh.from === "BOOK" ? { book: fresh.book } : { study_id: fresh.study, capital: Number(plain(fresh.capital)) }), ...(fresh.fund ? { fund: fresh.fund, ...(fresh.strategy.trim() ? { strategy: fresh.strategy.trim() } : {}) } : {}), ...cutoff() });
    if (!found.orders.length) throw new Error(found.reason);
    state.preview = null; fresh.orders = found.orders.map((row) => `${row.instrument_id}, ${row.shares}`).join("\n"); fresh.source = sourceKey(found.market);
    if (fresh.fund) { booking.fund = fresh.fund; if (fresh.strategy.trim()) booking.strategy = fresh.strategy.trim(); }
    return `${found.orders.length === 1 ? "One order" : `${found.orders.length} orders`} drafted. You can change them before planning.`;
  });
  const preview = () => work("Planning", async () => { state.preview = null; const found = await call({ operation: "plan", ...request() }); refused(found, "No plan was made"); state.preview = found; return "This is a preview. Nothing is saved until you start the program."; });
  const start = () => work("Starting the program", async () => {
    const name = fresh.name.trim(), found = await call({ operation: "start", name, ...request() }); refused(found, "Nothing was started");
    fresh = opening(); state.preview = null; await refresh(); state.chosen = name; state.detail = found;
    return `${name} is planned from ${found.decision}. Its first fills are on the next stored day.`;
  });
  const advance = () => work("Working new days", async () => {
    const found = await call({ operation: "advance", name: state.chosen }); state.detail = found; await refresh();
    return found.days_added ? `${found.days_added === 1 ? "One new day" : `${found.days_added} new days`} worked.` : "No complete new day is stored yet.";
  });
  const all = () => work("Working every program", async () => {
    const found = await call({ operation: "advance-all" }); await refresh(); if (state.chosen) await show();
    const stuck = found.programs.filter((row) => row.state === "NOT_ADVANCED");
    if (stuck.length) throw new Error(`${stuck.map((row) => `${row.name}: ${row.reason}`).join("; ")}.`);
    return `${found.programs.reduce((sum, row) => sum + row.days_added, 0)} days worked across ${found.programs.length} open programs.`;
  });
  const replay = () => work("Checking the record", async () => { state.detail = await call({ operation: "replay", name: state.chosen }); return state.detail.replay_state === "NOTHING_FILLED_YET" ? "Nothing has been filled yet." : "Every fill and cost reproduces from the bars saved with it."; });
  const post = () => work("Booking fills", async () => {
    if (!booking.fund) throw new Error("Choose a fund.");
    const waiting = state.detail.to_post, found = await call({ operation: "post", name: state.chosen, fund: booking.fund, strategy: booking.strategy.trim() }); refused(found, "Nothing was booked"); state.detail = found; await refresh();
    return `${waiting === 1 ? "One fill" : `${waiting} fills`} booked to ${booking.fund}.`;
  });
  const end = (operation) => work(operation === "cancel" ? "Canceling" : "Removing", async () => {
    const name = state.chosen, found = await call({ operation, name }); if (operation === "cancel") state.detail = found; await refresh();
    return operation === "cancel" ? `${name} is canceled. Its fills are kept.` : `${name} is off the list. Its record is kept.`;
  });

  const block = (heading, ...content) => { const node = el("div", "desk-block"); node.append(el("h4", null, heading), ...content); return node; };
  const drawn = (kind, data) => window.GigFigures ? window.GigFigures.draw(kind, data, {}, null).filter((node) => node.matches("figure")) : [];
  const bps = (value) => known(value) ? `${number(value, 1)} bps` : "—";
  const bind = (id, label, control, owner, key, required = true) => { const cell = field(id, label, control); control.required = required; control.value = owner[key] ?? ""; const keep = () => { owner[key] = control.value; }; control.addEventListener("input", keep); control.addEventListener("change", keep); return cell; };
  const group = (legend, ...content) => { const node = el("fieldset"), grid = el("div", "desk-limits"); grid.append(...content); node.append(el("legend", null, legend), grid); return node; };

  function planned(plan, decision) {
    const parts = [], blocks = el("div", "desk-blocks"), left = plan.orders.filter((row) => row.not_placed), chosen = plan.styles[0], even = plan.styles.find((row) => row.style === "EVEN");
    parts.push(el("p", "desk-verdict-line", `Decided on ${decision}. The chosen schedule expects to cost ${bps(chosen.cost_bps)} in ${chosen.days_used} ${chosen.days_used === 1 ? "day" : "days"}, with one standard deviation of ${number(chosen.risk)}. An even schedule expects ${bps(even.cost_bps)}, with ${number(even.risk)}.`));
    if (left.length) parts.push(el("p", "desk-note desk-problem", `The volume limit leaves out ${left.map((row) => `${number(row.not_placed)} of ${row.instrument_id}`).join(", ")}. Allow more days or a larger share of volume.`));
    blocks.append(...drawn("execution-remaining", plan), block("Schedules", table("Expected cost of each schedule", ["Schedule", "Expected cost", "Impact", "One standard deviation", "Days"], plan.styles.map((row) => [STYLES[row.style], `${number(row.expected_cost)} (${bps(row.cost_bps)})`, number(row.impact), number(row.risk), number(row.days_used)]))),
      block("Orders", table("Planned orders", ["Name", "Shares", "Last close", "Value", "Days of volume", "Limit"], plan.orders.map((row) => [row.instrument_id, number(row.shares), number(row.arrival, 4), number(row.value), number(row.days_of_volume, 2), row.limit === null ? "None" : number(row.limit, 4)]))));
    parts.push(blocks);
    return parts;
  }
  function creator() {
    const box = el("details", "desk-new"), form = el("form", "desk-form"), target = el("fieldset"), grid = el("div", "desk-limits"), names = ["OWN", "BOOK", "STUDY"], shown = el("div", "desk-detail desk-preview"); box.open = fresh.open; box.addEventListener("toggle", () => { if (box.isConnected) fresh.open = box.open; });
    const stale = () => { state.preview = null; shown.remove(); };
    const from = select(names.map((value) => [value, { OWN: "Orders I write", BOOK: "A saved risk book", STUDY: "A tracked signal" }[value]]));
    grid.append(bind("execution-from", "Start from", from, fresh, "from")); from.addEventListener("change", () => { fresh.from = from.value; render(); });
    if (fresh.from !== "OWN") {
      grid.append(...(fresh.from === "BOOK" ? [bind("execution-book", "Saved book", select([["", state.books.length ? "Choose a book" : "No books are saved"], ...state.books.map((row) => [row.name, `${row.name}, ${row.holdings} holdings`])]), fresh, "book", false)]
        : [bind("execution-study", "Tracked study", select([["", state.studies.length ? "Choose a study" : "No studies are saved"], ...state.studies.map((row) => [row.study_id, `${row.factors ?? "No factor"} · ${words(row.state)} · ${day(row.saved_at)}`])]), fresh, "study", false), bind("execution-capital", "Capital", input("text", { inputMode: "decimal", maxLength: 20 }), fresh, "capital", false)]),
      bind("execution-draft-fund", "Less what this fund holds", select([["", "Start from nothing"], ...state.funds.map((row) => [row.name, row.name])]), fresh, "fund", false), bind("execution-draft-strategy", "Its strategy (empty for all)", input("text", { maxLength: 128, autocomplete: "off" }), fresh, "strategy", false), button("Draft orders", draft, "button secondary", "execution-draft"));
    }
    target.append(el("legend", null, "Target"), grid);
    const choices = state.bars.map((row) => [sourceKey(row), sourceLabel(row)]); if (fresh.source && !choices.some(([key]) => key === fresh.source)) choices.push([fresh.source, JSON.parse(fresh.source)[0]]);
    const orders = el("textarea"); orders.rows = 6; orders.spellcheck = false; orders.placeholder = "ABC, 12000\nXYZ, -4000, 79.50"; const cell = bind("execution-orders", "Orders, one a line: name, shares (negative to sell), limit if any", orders, fresh, "orders", false); cell.className = "desk-lines";
    form.append(target, cell, group("Market", bind("execution-source", "Stored bars", select([["", choices.length ? "Choose stored bars" : "No bars are stored"], ...choices]), fresh, "source", false), bind("execution-cutoff", "Decide as of (empty for now)", input("date"), fresh, "cutoff", false)),
      group("Schedule and costs", ...TERMS.map(([key, label, limits]) => bind(`execution-${key}`, label, input("number", limits), fresh, key))),
      group("Start", bind("execution-name", "Program name", input("text", { maxLength: 64 }), fresh, "name")));
    const submit = el("button", "button primary", "Start program"), row = el("div", "desk-actions"); submit.type = "submit"; submit.id = "execution-start"; submit.disabled = Boolean(state.busy); row.append(button("Preview the plan", preview, "button secondary", "execution-preview"), submit); form.lastChild.lastChild.append(row);
    form.addEventListener("input", (event) => { if (event.target.id !== "execution-name") stale(); }); form.addEventListener("submit", (event) => { event.preventDefault(); start(); });
    box.append(el("summary", null, "New program"), form);
    if (state.preview) { shown.append(el("h3", null, "Preview"), ...planned(state.preview.plan, state.preview.decision)); box.append(shown); }
    return box;
  }

  function programs() {
    const wrap = table("Programs", ["Program", "State", "Value", "Filled", "Shortfall", "Days", "To book"], state.rows.map((row) => ["", "", `${number(row.value)} ${row.currency}`, percent(row.filled_share), bps(row.shortfall_bps), `${row.days} of ${row.of_days}`, number(row.to_post)]));
    wrap.querySelectorAll("tbody tr").forEach((line, place) => {
      const item = state.rows[place], node = button(item.name, () => choose(item.name), "desk-open"); node.setAttribute("aria-pressed", String(item.name === state.chosen)); line.className = item.name === state.chosen ? "desk-chosen" : "";
      line.children[0].append(node, el("p", "desk-factors", `${item.orders} ${item.orders === 1 ? "order" : "orders"}, decided ${item.decision}`)); line.children[1].append(el("span", `desk-state ${stateClass(item.state)}`, words(item.state)));
    });
    return wrap;
  }
  function verdict(data) {
    const result = data.result, cost = result.shortfall, away = data.surprise, paid = `${cost < 0 ? "gained" : "cost"} ${number(Math.abs(cost))} ${data.market.currency} (${bps(Math.abs(result.shortfall_bps))}) against the close at the decision`;
    const rest = result.complete ? "" : ` ${percent(1 - result.filled_share)} of the value is not filled.`;
    return `After ${result.days} ${result.days === 1 ? "day" : "days"} the program has ${paid}.${rest}${!data.open && known(away) ? ` That is ${number(Math.abs(away), 1)} standard deviations ${away > 0 ? "worse" : "better"} than planned.` : ""}`;
  }
  function worked(data) {
    const result = data.result, blocks = el("div", "desk-blocks"), parts = [el("p", "desk-verdict-line", verdict(data))];
    if (data.open && data.state === "FILLED") parts.push(el("p", "desk-note", "Every order is filled. The other two schedules are still followed so that all three can be compared."));
    blocks.append(...drawn("execution-causes", { causes: result.causes.map((row) => ({ ...row, cause: CAUSES[row.cause] })) }), ...drawn("execution-remaining", data.plan),
      block("What each schedule would have cost", table("Schedules compared", ["Schedule", "Expected cost", "Shortfall", "Trading costs", "Filled"], data.comparison.map((row) => [STYLES[row.style], number(row.expected_cost), number(row.shortfall), number(row.costs), percent(row.filled_share)]))),
      block("Orders", table("Orders", ["Name", "Filled", "Left", "Average price", "Against the market", "Shortfall"], result.orders.map((row) => [row.instrument_id, number(row.filled), number(row.left), number(row.average_price, 4), bps(row.against_market_bps), number(row.shortfall)]))));
    if (data.fills.length) { const fills = table("Fills", ["Date", "Name", "Shares", "Price", "Cost", "Of volume"], data.fills.slice(-200).reverse().map((row) => [row.date, row.instrument_id, number(row.shares), number(row.price, 4), number(row.cost, 2), percent(row.share_of_volume)])); fills.classList.add("desk-chain"); blocks.append(block(data.fills.length > 200 ? `Fills, the newest 200 of ${data.fills.length}` : "Fills", fills)); }
    if (data.posts.length) blocks.append(block("Booked to funds", table("Booked to funds", ["Fund", "Strategy", "Fills", "Booked"], data.posts.map((row) => [row.fund, row.strategy, number(row.fills), day(row.at)]))));
    parts.push(blocks);
    return parts;
  }
  function detail() {
    const box = el("section", "desk-detail"), data = state.detail; box.setAttribute("aria-label", "Selected program");
    if (!state.chosen) { box.append(el("p", "desk-note", "Open a program to work new days, see what it cost and book its fills.")); return box; }
    box.append(el("h3", null, state.chosen));
    if (!data) return box;
    const row = el("div", "desk-actions"), live = ["WAITING", "WORKING"].includes(data.state), closing = live ? "cancel" : "remove";
    if (state.asking) {
      row.append(el("p", "desk-note", state.asking === "cancel" ? "No further fills will be made. Fills so far are kept and can still be booked." : `The program leaves the list. Its record is kept.${data.to_post ? ` Its ${data.to_post} fills not yet booked can no longer be booked.` : ""}`),
        button(state.asking === "cancel" ? "Confirm: cancel the rest" : "Confirm: remove this program", () => end(state.asking), "button primary", "execution-confirm"), button("Keep it", () => { state.asking = ""; render(); }));
    } else {
      const next = button("Work new days", advance, "button primary", "execution-advance"), again = button("Check the record", replay, "button secondary", "execution-replay"); next.disabled = next.disabled || !data.open; again.disabled = again.disabled || !data.result;
      row.append(next, again, button(live ? "Cancel the rest" : "Remove", () => { state.asking = closing; render(); $("execution-confirm").focus(); }, "button secondary", "execution-end"));
    }
    box.append(row);
    if (data.to_post) {
      const form = el("form", "desk-form"), submit = el("button", "button secondary", data.to_post === 1 ? "Book one fill" : `Book ${data.to_post} fills`); submit.type = "submit"; submit.id = "execution-book-fills"; submit.disabled = Boolean(state.busy);
      form.append(bind("execution-fund", "Simulated fund", select([["", state.funds.length ? "Choose a fund" : "No funds are open"], ...state.funds.map((item) => [item.name, item.name])]), booking, "fund", false), bind("execution-strategy", "Strategy", input("text", { maxLength: 128, autocomplete: "off" }), booking, "strategy"), submit); form.addEventListener("submit", (event) => { event.preventDefault(); post(); }); box.append(form);
    }
    box.append(...(data.result ? worked(data) : planned(data.plan, data.decision)));
    return box;
  }

  function render() {
    const opened = root.querySelector("details.desk-new");
    if (opened) fresh.open = opened.open;
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "", head = el("div", "panel-header"), title = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "Execution desk"); heading.id = "execution-desk-title";
    const every = button("Work all programs", all, "button secondary", "execution-all"); every.disabled = every.disabled || !state.rows.some((row) => row.open);
    title.append(el("p", "panel-kicker", "PLAN, FILL, MEASURE"), heading); tools.append(every, button("Refresh", load, "button secondary", "execution-refresh")); head.append(title, tools);
    const total = (key) => state.loaded ? state.rows.reduce((sum, row) => sum + key(row), 0) : "—";
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const body = el("div", "desk-body"); if (state.rows.length) body.append(programs(), detail()); else body.append(el("p", "desk-note", state.loaded ? "No programs are saved yet." : ""));
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, facts([["Programs", total(() => 1)], ["Still working", total((row) => Number(row.open))], ["Fills to book", total((row) => row.to_post)]], "desk-counts"), creator(), status, body,
      el("p", "desk-note", "Simulated fills at the average of each day's open, high, low and close, plus the costs above. The volume limit uses the full day's volume, which is only known afterwards. A split while a program works is not handled. No order is sent."));
    if (held && $(held)) $(held).focus({ preventScroll: true });
  }

  window.addEventListener("hashchange", () => { render(); if (visible()) load(); });
  render();
  if (visible()) load();
})();
