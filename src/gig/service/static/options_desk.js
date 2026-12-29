/* Options desk: build or search for a structure on a stored chain, see its profit, save it and mark it on later chains, inside Options.
 * Nothing here can prepare or send an order. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("options-desk");
  if (!root) return;
  const { el, words, day, known, number, percent, stateClass, select, input, field, facts, table } = window.GigDesk;
  const PARTS = { PRICE: "Move in the underlying", TIME: "Time passing", VOLATILITY: "Change in volatility", ENTRY_COSTS: "Paid to enter", NOT_EXPLAINED: "Not explained by these" };
  const state = { chains: [], rows: [], review: 0, chain: null, priced: null, chosen: null, detail: null, busy: "", message: "", failed: false, closing: false, loaded: false };
  const draft = { chain: "", rate: "4", expiry: "", legs: [], shares: "0", fee: "0.65", move: "5", volatility: "", max_loss: "1000", max_contracts: "10", name: "", loss_limit: "", exit_days: "7" };

  const button = (label, action, className = "button secondary") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy);
    node.addEventListener("click", action);
    return node;
  };
  const visible = () => location.hash.slice(1) === "options";
  const call = (body) => window.GigDesk.call("options-desk", body, "No later chain is stored for this structure yet.",
    "The request was refused. Check the contracts, limits and name; a name can be used once.");
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; render();
  }
  async function refresh() {
    const found = await call({ operation: "list" });
    state.rows = found.structures; state.review = found.to_review; state.loaded = true;
    if (!state.rows.some((row) => row.name === state.chosen)) { state.chosen = null; state.detail = null; }
  }
  async function open() {
    const chain = await call({ operation: "chain", snapshot_id: draft.chain, rate: Number(draft.rate) / 100 });
    state.chain = chain; state.priced = null;
    draft.legs = draft.legs.filter((leg) => contract(leg.id)?.state === "AVAILABLE");
    if (!chain.expiries.some((row) => row.expiry === draft.expiry)) draft.expiry = chain.expiries[0].expiry;
  }
  const load = () => work("Loading chains", async () => {
    await refresh();
    state.chains = (await call({ operation: "chains" })).chains;
    if (!state.chains.some((row) => row.snapshot_id === draft.chain)) draft.chain = state.chains[0]?.snapshot_id ?? "";
    if (draft.chain) await open(); else state.chain = null;
  });

  const contract = (id) => state.chain?.contracts.find((row) => row.contract_id === id);
  const title = (row) => `${number(row.strike, 4)} ${row.right.toLowerCase()}, ${day(row.expiry)}`;
  function add(id, change) {
    const leg = draft.legs.find((row) => row.id === id), count = Number(leg?.count || 0) + change;
    if (!leg) draft.legs.push({ id, count: String(change) }); else if (count) leg.count = String(count); else draft.legs = draft.legs.filter((row) => row !== leg);
    state.priced = null; render();
  }
  const structure = () => ({ snapshot_id: state.chain.snapshot_id, rate: state.chain.rate, shares: Number(draft.shares), fee: Number(draft.fee), legs: draft.legs.map((leg) => ({ contract_id: leg.id, contracts: Number(leg.count) })) });
  const price = () => work("Pricing the structure", async () => {
    const terms = structure();
    state.priced = { terms, data: await call({ operation: "price", ...terms }) };
  });
  const find = () => work("Searching this expiry", async () => {
    const body = { operation: "find", snapshot_id: state.chain.snapshot_id, rate: state.chain.rate, expiry: draft.expiry, move: Number(draft.move) / 100, max_loss: Number(draft.max_loss), max_contracts: Number(draft.max_contracts), fee: Number(draft.fee) };
    if (draft.volatility !== "") body.volatility = Number(draft.volatility) / 100;
    const data = await call(body), found = data.search;
    state.priced = null;
    if (found.state !== "FOUND") return "No structure on this expiry is worth its cost for this view.";
    draft.legs = found.legs.map((leg) => ({ id: leg.contract_id, count: String(leg.contracts) })); draft.shares = "0";
    state.priced = { terms: structure(), data };
    return `Found ${found.legs.length === 1 ? "one leg" : `${found.legs.length} legs`}. If your view is right it makes ${number(found.view_expected_profit)} ${data.currency} on average, with a profit ${percent(found.view_chance_of_profit)} of the time.`;
  });
  const save = () => work("Saving the structure", async () => {
    const name = draft.name.trim();
    const found = await call({ operation: "save", name, ...state.priced.terms, exit_days: Number(draft.exit_days), ...(draft.loss_limit === "" ? {} : { loss_limit: Number(draft.loss_limit) }) });
    await refresh(); state.chosen = name; state.detail = found; state.priced = null; draft.legs = []; draft.name = ""; draft.shares = "0";
    return `Saved ${name} at the quotes of ${day(found.observed_at)}.`;
  });
  const choose = (name) => work("Opening structure", async () => {
    state.chosen = name; state.detail = null; state.closing = false;
    state.detail = await call({ operation: "replay", name });
  });
  const mark = () => work("Marking the structure", async () => {
    const count = state.detail?.history?.length ?? 0, found = await call({ operation: "mark", name: state.chosen });
    await refresh(); state.detail = found;
    if (found.not_marked) throw new Error(`Not marked: ${found.not_marked}.`);
    return found.history.length === count ? "No newer chain is stored since the last mark." : `Marked at the quotes of ${day(found.history.at(-1).observed_at)}.`;
  });
  const markAll = () => work("Marking every structure", async () => {
    const found = await call({ operation: "mark-all" }), failed = found.structures.filter((row) => row.state === "NOT_MARKED");
    await refresh(); state.chosen = null; state.detail = null;
    return `${found.structures.length - failed.length} marked, ${found.to_review} to review.${failed.map((row) => ` ${row.name}: ${row.reason}.`).join("")}`;
  });

  const block = (heading, ...content) => { const node = el("div", "desk-block"); node.append(el("h4", null, heading), ...content); return node; };
  const drawn = (kind, data) => window.GigFigures ? window.GigFigures.draw(kind, data, {}, null).filter((node) => node.matches("figure")) : [];
  const bound = (value, status) => status === "UNLIMITED" ? "Unlimited" : number(value);
  /* A priced result belongs to the form as it was. Typing hides it without rebuilding the form under the pointer. */
  const forget = () => { state.priced = null; $("options-priced")?.replaceChildren(); };
  const bind = (id, label, control, key, { required = true, priced = true } = {}) => {
    const cell = field(id, label, control); control.required = required; control.value = draft[key];
    control.addEventListener("input", () => { draft[key] = control.value; if (priced) forget(); });
    return cell;
  };

  function quotes() {
    const rows = new Map();
    state.chain.contracts.filter((row) => row.expiry === draft.expiry).forEach((row) => rows.set(row.strike, { ...rows.get(row.strike), [row.right]: row }));
    const strikes = [...rows.keys()].sort((a, b) => a - b), side = (row) => row ? [number(row.bid, 4), number(row.ask, 4), percent(row.implied_volatility), ""] : ["—", "—", "—", ""];
    const wrap = table("Option chain", ["Strike", "Call bid", "Call ask", "Call volatility", "Add call", "Put bid", "Put ask", "Put volatility", "Add put"], strikes.map((strike) => [number(strike, 4), ...side(rows.get(strike).CALL), ...side(rows.get(strike).PUT)]));
    wrap.classList.add("desk-chain");
    wrap.querySelectorAll("tbody tr").forEach((line, place) => [["CALL", 4], ["PUT", 8]].forEach(([right, column]) => {
      const row = rows.get(strikes[place])[right];
      if (!row) return;
      [["Buy", 1, true], ["Sell", -1, row.bid > 0]].forEach(([label, change, quoted]) => {
        const node = button(label, () => add(row.contract_id, change), "desk-add"); node.id = `options-${label.toLowerCase()}-${right.toLowerCase()}-${place}`;
        node.disabled = node.disabled || row.state !== "AVAILABLE" || !quoted; node.setAttribute("aria-label", `${label} one ${title(row)}`); line.children[column].append(node);
      });
    }));
    return wrap;
  }

  function builder() {
    const box = el("div", "desk-new"), form = el("form", "desk-form");
    if (!state.chains.length) { box.append(el("p", "desk-note", state.loaded ? "No option chains are stored yet. Admit a chain in the workbench, then refresh." : "Reading stored chains.")); return box; }
    const pick = select(state.chains.map((row) => [row.snapshot_id, `${row.underlying} · ${row.observed_at.slice(0, 16).replace("T", " ")} · ${row.source} · ${words(row.classification)}`]));
    const show = button("Load chain", () => { if ($("options-chain").reportValidity() && $("options-rate").reportValidity()) work("Loading the chain", open); }); show.id = "options-load";
    form.append(bind("options-chain", "Stored chain", pick, "chain", { priced: false }), bind("options-rate", "Interest rate, % a year", input("number", { min: -20, max: 100, step: "any" }), "rate", { priced: false }), show);
    if (!state.chain) { box.append(form); return box; }
    const { chain } = state, term = chain.expiries.find((row) => row.expiry === draft.expiry);
    const expiry = select(chain.expiries.map((row) => [row.expiry, `${day(row.expiry)}, ${number(row.days)} days`])); expiry.id = "options-expiry"; expiry.value = draft.expiry;
    expiry.addEventListener("change", () => { draft.expiry = expiry.value; render(); });
    form.append(field("options-expiry", "Expiry shown", expiry), el("p", "desk-note", `${chain.underlying} at ${number(chain.spot, 4)} ${chain.currency} on ${day(chain.observed_at)}, volatility read at a rate of ${percent(chain.rate)}. This expiry: forward ${number(term.forward, 2)}, volatility near it ${percent(term.middle_volatility)}, dividend yield ${percent(term.dividend_yield)}${term.dividend_source === "ASSUMED_ZERO" ? " assumed" : ""}.`));
    const group = el("fieldset"); group.append(el("legend", null, "Quotes"), quotes()); form.append(group);

    const view = el("fieldset"), wanted = el("div", "desk-limits"), search = button("Find a structure", () => { if ([...wanted.querySelectorAll("input")].every((node) => node.reportValidity())) find(); }); search.id = "options-find";
    const optional = { priced: false, required: false };
    wanted.append(bind("options-move", `Your view: price change by ${day(draft.expiry)}, %`, input("number", { min: -90, max: 500, step: "any" }), "move", { priced: false }), bind("options-volatility", "Your volatility, % (empty uses the market's)", input("number", { min: 0.1, max: 500, step: "any" }), "volatility", optional),
      bind("options-max_loss", `Most you could lose, ${chain.currency}`, input("number", { min: 0.01, step: "any" }), "max_loss", { priced: false }), bind("options-max_contracts", "Most contracts in a leg", input("number", { min: 1, max: 1000, step: 1 }), "max_contracts", { priced: false }), search);
    view.append(el("legend", null, "Search this expiry for a view, optional"), wanted); form.append(view);

    const legs = el("fieldset"), list = el("div", "desk-holdings"); legs.append(el("legend", null, "Structure"));
    if (!draft.legs.length) legs.append(el("p", "desk-note", "Buy or sell contracts in the quotes above, or search for a view."));
    draft.legs.forEach((leg, place) => {
      const row = el("div", "desk-holding"), quote = contract(leg.id), count = input("number", { min: -10000, max: 10000, step: 1 }), remove = button("Remove", () => { draft.legs.splice(place, 1); state.priced = null; render(); $("options-price").focus(); });
      const check = () => count.setCustomValidity(Number(count.value) === 0 ? "Enter contracts other than zero." : Number(count.value) < 0 && quote.bid <= 0 ? "Nobody is bidding for this contract." : "");
      count.required = true; count.value = leg.count; count.addEventListener("input", () => { leg.count = count.value; check(); forget(); }); check();
      remove.setAttribute("aria-label", `Remove ${title(quote)}`);
      row.append(field(`options-leg-${place}`, `${title(quote)}: contracts, negative if sold`, count), el("p", "desk-quote", `${number(quote.bid, 4)} bid, ${number(quote.ask, 4)} ask`), remove); list.append(row);
    });
    const extra = el("div", "desk-limits"); extra.append(bind("options-shares", "Shares held with it, negative if short", input("number", { step: 1 }), "shares"), bind("options-fee", `Fee per contract, ${chain.currency}`, input("number", { min: 0, max: 10000, step: "any" }), "fee"));
    const submit = el("button", "button primary", "Price it"); submit.type = "submit"; submit.id = "options-price"; submit.disabled = Boolean(state.busy) || !draft.legs.length || draft.legs.length > 8;
    const row = el("div", "desk-actions"), clear = button("Clear", () => { draft.legs = []; draft.shares = "0"; state.priced = null; render(); }); clear.disabled = clear.disabled || !draft.legs.length; row.append(submit, clear);
    if (draft.legs.length > 8) row.append(el("p", "desk-note desk-problem", "A structure can have at most 8 legs."));
    legs.append(list, extra); form.append(legs, row);
    form.noValidate = true;
    form.addEventListener("submit", (event) => { event.preventDefault(); if ([...legs.querySelectorAll("input")].every((node) => node.reportValidity())) price(); });
    box.append(form);
    return box;
  }

  function terms(data) {
    const first = data.one_expiry ? "at expiry" : "at the first expiry", greeks = data.greeks;
    return facts([[data.entry_cost < 0 ? "Received to enter" : "Paid to enter", `${number(Math.abs(data.entry_cost), 2)} ${data.currency}`], [`Most it can lose ${first}`, bound(data.max_loss, data.max_loss_state)], [`Most it can make ${first}`, bound(data.max_profit, data.max_profit_state)],
      ["Breaks even at", data.breakevens.map((value) => number(value, 2)).join(" and ") || "No price"], ["Chance of profit implied by the quotes", percent(data.chance_of_profit)], ["Cost of crossing the spread", number(data.cost_of_crossing, 2)],
      ["Behaves like, shares", number(greeks.delta, 1)], ["Per point of volatility", number(greeks.vega_per_point, 1)], ["Per day that passes", number(greeks.theta_per_day, 1)], ["Shares to neutralize price moves", number(data.shares_to_hedge)]]);
  }
  const moves = (data) => table("Profit after a move today", ["Price", ...data.volatility_moves.map((move) => move ? `${move > 0 ? "+" : "−"}${number(Math.abs(move) * 100)}` : "No change")], data.moves.map((row) => [`${number(row.price, 2)} (${row.price_move > 0 ? "+" : ""}${number(row.price_move * 100)}%)`, ...row.profit.map((value) => number(value))]));
  function result() {
    const box = el("section", "desk-priced"); box.id = "options-priced"; box.setAttribute("aria-label", "Priced structure");
    if (!state.priced) return box;
    const { data } = state.priced, blocks = el("div", "desk-blocks"), form = el("form", "desk-form"), submit = el("button", "button primary", "Save at these quotes");
    blocks.append(...drawn("options-desk-price", data), block("Profit if the price moved today, by change in volatility points", moves(data)));
    submit.type = "submit"; submit.id = "options-save"; submit.disabled = Boolean(state.busy);
    form.append(bind("options-name", "Name", input("text", { maxLength: 64 }), "name", { priced: false }), bind("options-loss_limit", `Review if the loss passes, ${data.currency}`, input("number", { min: 0.01, step: "any" }), "loss_limit", { priced: false, required: false }),
      bind("options-exit_days", "Review this many days before expiry", input("number", { min: 0, max: 3650, step: "any" }), "exit_days", { priced: false }), submit);
    form.addEventListener("submit", (event) => { event.preventDefault(); save(); });
    box.append(el("h3", null, "This structure"), terms(data), blocks, form);
    return box;
  }

  function structures() {
    const wrap = table("Saved structures", ["Structure", "State", "Profit if closed", "Cost to enter", "Quotes of", "First expiry"], state.rows.map((row) => ["", "", number(row.exit_profit), number(row.entry_cost), day(row.observed_at), day(row.first_expiry)]));
    wrap.querySelectorAll("tbody tr").forEach((line, place) => {
      const item = state.rows[place], node = button(item.name, () => choose(item.name), "desk-open");
      node.setAttribute("aria-pressed", String(item.name === state.chosen)); line.className = item.name === state.chosen ? "desk-chosen" : "";
      line.children[0].append(node, el("p", "desk-factors", `${item.underlying}, ${item.legs} ${item.legs === 1 ? "leg" : "legs"}, ${item.currency}`));
      line.children[1].append(el("span", `desk-state ${stateClass(item.state)}`, words(item.state)));
    });
    return wrap;
  }
  function verdict(data) {
    const { mark } = data, result = `${mark.exit_profit < 0 ? "a loss" : "a profit"} of ${number(Math.abs(mark.exit_profit), 2)} ${data.currency}`;
    if (mark.state === "EXPIRED") return `Every leg has expired. It ended with ${result}.`;
    const why = { LOSS_LIMIT: "the loss is past your limit", EXPIRY_NEAR: `the next expiry is ${number(mark.days_to_next_expiry, 1)} days away`, A_LEG_HAS_EXPIRED: "one leg has expired" };
    return `Closed at the quotes of ${day(data.history.at(-1).observed_at)}, it would have ${result}. ${mark.reasons.length ? `Review it: ${mark.reasons.map((reason) => why[reason]).join(", and ")}.` : "Nothing you set asks for a review."}`;
  }
  function detail() {
    const box = el("section", "desk-detail"), data = state.detail; box.setAttribute("aria-label", "Selected structure");
    if (!state.chosen) { box.append(el("p", "desk-note", "Open a structure to mark it on the newest stored chain and see where its profit came from.")); return box; }
    box.append(el("h3", null, state.chosen));
    const row = el("div", "desk-actions");
    if (state.closing) {
      const confirm = button("Confirm: close this structure", () => work("Closing the structure", async () => { const name = state.chosen; await call({ operation: "close", name }); state.closing = false; await refresh(); return `${name} is closed. Its record is kept.`; }), "button primary"); confirm.id = "options-confirm";
      row.append(confirm, button("Cancel", () => { state.closing = false; render(); }));
    } else {
      const again = button("Mark now", mark), close = button("Close structure", () => { state.closing = true; render(); $("options-confirm").focus(); }); again.id = "options-mark"; close.id = "options-close"; row.append(again, close);
    }
    box.append(row);
    if (!data) return box;
    const { mark: latest, entry } = data, blocks = el("div", "desk-blocks");
    box.append(el("p", "desk-verdict-line", latest ? verdict(data) : `Saved at the quotes of ${day(data.observed_at)} and not marked yet.`), terms({ ...entry, currency: data.currency }));
    blocks.append(block("Legs", table("Legs", ["Contract", "Contracts", "Entry price", ...(latest ? ["Closing price", "Profit"] : [])], entry.legs.map((leg, place) => [title(leg), number(leg.contracts), number(leg.price, 4), ...(latest ? [`${number(latest.legs[place].price, 4)}${latest.legs[place].state === "SETTLED" ? " settled" : ""}`, number(latest.legs[place].profit, 2)] : [])]))));
    if (latest?.explained) blocks.append(block("Where the profit came from, at middle prices", table("Profit explained", ["Source", "Profit"], [...latest.explained.map((part) => [PARTS[part.part], number(part.profit, 2)]), ["Total", number(latest.middle_profit, 2)]])));
    if (latest?.greeks) blocks.append(block("What is left", table("What is left", ["Measure", "Now"], [["Behaves like, shares", number(latest.greeks.delta, 1)], ["Shares to neutralize price moves", number(latest.shares_to_hedge)], ["Per point of volatility", number(latest.greeks.vega_per_point, 1)], ["Per day that passes", number(latest.greeks.theta_per_day, 1)]])));
    blocks.append(...drawn("options-desk-price", entry), ...(data.history.length > 1 ? drawn("options-desk-history", data) : []));
    box.append(blocks);
    return box;
  }

  function render() {
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "", scrolled = root.querySelector(".desk-chain")?.scrollTop ?? 0;
    const head = el("div", "panel-header"), name = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "Options desk"); heading.id = "options-desk-title";
    name.append(el("p", "panel-kicker", "BUILD, PRICE, SAVE, MARK"), heading);
    const reload = button("Refresh", load), all = button("Mark every structure", markAll); reload.id = "options-refresh"; all.id = "options-mark-all"; all.disabled = all.disabled || !state.rows.length;
    tools.append(reload, all); head.append(name, tools);
    const counts = facts([["Stored chains", state.loaded ? state.chains.length : "—"], ["Saved structures", state.loaded ? state.rows.length : "—"], ["To review", state.loaded ? state.review : "—"]], "desk-counts");
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const saved = el("div", "desk-body"); if (state.rows.length) saved.append(structures(), detail());
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, counts, builder(), status, result(), saved, el("p", "desk-note", "European exercise. Each contract keeps its quoted volatility when prices or dates change. Quotes are taken at the size shown; margin, financing and depth beyond the quote are not included. No order is prepared or sent."));
    const chain = root.querySelector(".desk-chain"); if (chain) chain.scrollTop = scrolled;
    if (held && $(held)) $(held).focus({ preventScroll: true });
  }

  window.addEventListener("hashchange", () => { render(); if (visible() && !state.loaded) load(); });
  render();
  if (visible()) load();
})();
