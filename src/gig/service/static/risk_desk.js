/* Book risk desk: saved books measured against stored bars, inside Risk.
 * A suggested cut can be loaded into the editor as a new revision. Nothing here can prepare or send an order. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("risk-desk");
  if (!root) return;
  const { el, words, day, known, number, percent, stateClass, sourceKey, sourceLabel, select, input, field, facts, table } = window.GigDesk;
  const WATCHED = ["TRACKING", "CONFIRMED", "PROMOTED", "SUPERSEDED"];
  const MEASURES = { HISTORY: "Past moves as they happened", CURRENT_VOLATILITY: "Past moves rescaled to today's volatility" };
  const state = { rows: [], over: 0, chosen: null, detail: null, stored: { bars: [], universes: [] }, studies: [], busy: "", message: "", failed: false, closing: false, loaded: false };
  const blank = () => ({ name: "", stored: "", adjustment: "RAW", cash: "0", holdings: [{ name: "", shares: "" }], loss_limit: "", max_name: "", max_gross: "", max_exit_days: "", confidence: "97.5", participation: "10", kept: {}, open: false, study: "", capital: "1000000" });
  let draft = blank();

  const button = (label, action, className = "button secondary") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy);
    node.addEventListener("click", action);
    return node;
  };
  const visible = () => location.hash.slice(1) === "risk";
  const call = (body) => window.GigDesk.call("book-risk", body, "Stored bars do not cover every holding, or the book is no longer saved.",
    "The request was refused. A book needs at least 100 shared dates, whole shares, and a value above zero after borrowing.");
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; render();
  }
  async function refresh() {
    const found = await call({ operation: "list" });
    state.rows = found.books; state.over = found.over_limits; state.loaded = true;
    if (!state.rows.some((row) => row.name === state.chosen)) { state.chosen = null; state.detail = null; }
  }
  const load = () => work("Loading books", async () => {
    await refresh();
    state.stored = await window.GigDesk.catalog();
    const team = await window.GigDesk.call("alpha-team", { operation: "list" }, "Studies could not be read.", "Studies could not be read.");
    state.studies = team.studies.filter((item) => WATCHED.includes(item.state));
  });
  const choose = (name) => work("Opening book", async () => {
    state.chosen = name; state.detail = null; state.closing = false;
    const saved = state.rows.find((row) => row.name === name);
    state.detail = await call({ operation: saved.state === "NOT_CHECKED" ? "show" : "replay", name });
  });
  const check = () => work("Checking the book", async () => {
    const count = state.detail?.history?.length ?? 0, found = await call({ operation: "check", name: state.chosen });
    await refresh(); state.detail = found;
    return found.history.length === count ? "The stored bars have not changed since the last check." : `Checked with bars to ${day(found.last_bar)}.`;
  });
  const checkAll = () => work("Checking every book", async () => {
    const found = await call({ operation: "check-all" });
    await refresh(); state.chosen = null; state.detail = null;
    const failed = found.books.filter((row) => row.verdict === "NOT_MEASURED").map((row) => row.name);
    return `${found.books.length - failed.length} measured, ${found.over_limits} over a limit.${failed.length ? ` Not measured: ${failed.join(", ")}.` : ""}`;
  });

  const source = () => state.stored.bars.find((item) => sourceKey(item) === draft.stored);
  function edit(book, name, holdings = book.holdings, cash = book.cash) {
    const { settings } = book, share = (value) => known(value) ? String(Number((value * 100).toFixed(6))) : "";
    draft = { ...blank(), name, stored: sourceKey(book), adjustment: book.adjustment, cash: String(Number(cash.toFixed(2))), holdings: holdings.map((row) => ({ name: row.instrument_id, shares: String(row.shares) })),
      loss_limit: settings.loss_limit === null ? "" : String(settings.loss_limit), max_name: share(settings.max_name), max_gross: share(settings.max_gross), max_exit_days: settings.max_exit_days === null ? "" : String(settings.max_exit_days),
      confidence: share(settings.confidence), participation: share(settings.participation), kept: { history_days: book.history_days, half_life: settings.half_life }, open: true };
  }
  function composed() {
    const optional = (text, scale = 1) => text === "" ? null : Number(text) / scale, bars = source(), settings = { confidence: Number(draft.confidence) / 100, participation: Number(draft.participation) / 100,
      loss_limit: optional(draft.loss_limit), max_name: optional(draft.max_name, 100), max_gross: optional(draft.max_gross, 100), max_exit_days: optional(draft.max_exit_days), ...(draft.kept.half_life ? { half_life: draft.kept.half_life } : {}) };
    return { source: bars.source, classification: bars.classification, currency: bars.currency, adjustment: draft.adjustment, cash: Number(draft.cash), settings, ...(draft.kept.history_days ? { history_days: draft.kept.history_days } : {}),
      holdings: draft.holdings.map((row) => ({ instrument_id: row.name, shares: Number(row.shares) })) };
  }
  const save = () => work("Saving and checking the book", async () => {
    const name = draft.name.trim();
    await call({ operation: "save", name, book: composed() });
    const found = await call({ operation: "check", name });
    await refresh(); state.chosen = name; state.detail = found; draft = blank();
    return `Saved ${name} as revision ${found.revision} and checked it with bars to ${day(found.last_bar)}.`;
  });
  const fill = () => work("Sizing the signal in whole shares", async () => {
    const found = await call({ operation: "from-signal", study_id: draft.study, capital: Number(draft.capital) });
    if (!found.draft) return found.reason;
    draft = { ...draft, stored: sourceKey(found.draft), adjustment: found.draft.adjustment, cash: String(Number(found.draft.cash.toFixed(2))), holdings: found.draft.holdings.map((row) => ({ name: row.instrument_id, shares: String(row.shares) })) };
    return `Filled ${found.draft.holdings.length} holdings from the signal at closes of ${day(found.last_bar)}. Name the book and save it.`;
  });

  function editor() {
    const box = el("details", "desk-new"), usable = state.stored.bars.filter((item) => item.readable); box.open = draft.open; box.addEventListener("toggle", () => { draft.open = box.open; });
    box.append(el("summary", null, state.rows.some((row) => row.name === draft.name) ? `Edit ${draft.name}` : "New book"));
    if (!usable.length) { box.append(el("p", "desk-note", state.loaded ? "No bars are stored yet. Admit bars in the workbench, then refresh." : "Reading the local archive.")); return box; }
    if (!source()) draft.stored = sourceKey(usable[0]);
    const bars = source(), form = el("form", "desk-form"), names = el("datalist"); names.id = "risk-names";
    bars.names.forEach((item) => { const option = el("option"); option.value = item.instrument_id; names.append(option); });
    const bind = (id, label, control, owner, key, required = true) => { const cell = field(id, label, control); control.required = required; control.value = owner[key]; control.addEventListener("input", () => { owner[key] = control.value; }); return cell; };
    form.append(names, bind("risk-name", "Book name", input("text", { maxLength: 64 }), draft, "name"), bind("risk-stored", "Stored bars", select(usable.map((item) => [sourceKey(item), sourceLabel(item)])), draft, "stored"),
      bind("risk-adjustment", "Price adjustment", select(["RAW", "SPLIT_ADJUSTED", "TOTAL_RETURN_ADJUSTED"].map((value) => [value, words(value)])), draft, "adjustment"),
      bind("risk-cash", `Cash, ${bars.currency} (negative if borrowed)`, input("number", { step: "any" }), draft, "cash"));
    form.querySelector("#risk-stored").addEventListener("change", (event) => { draft.stored = event.target.value; render(); });
    if (state.studies.length) {
      const group = el("fieldset"), row = el("div", "desk-limits"), use = button("Fill holdings from this signal", fill); use.id = "risk-fill";
      if (!draft.study) draft.study = state.studies[0].study_id;
      row.append(bind("risk-study", "Tracked study", select(state.studies.map((item) => [item.study_id, `${item.universe} · ${words(item.state)} · ${item.factors}`])), draft, "study", false),
        bind("risk-capital", "Capital to size it for", input("number", { min: 1000, step: "any" }), draft, "capital", false), use);
      group.append(el("legend", null, "Start from a research signal, optional"), row); form.append(group);
    }
    const group = el("fieldset"), list = el("div", "desk-holdings");
    draft.holdings.forEach((holding, place) => {
      const row = el("div", "desk-holding"), name = input("text", { maxLength: 128, autocomplete: "off" }), remove = button("Remove", () => { draft.holdings.splice(place, 1); render(); $("risk-add").focus(); });
      name.setAttribute("list", "risk-names"); remove.disabled = remove.disabled || draft.holdings.length === 1; remove.setAttribute("aria-label", `Remove holding ${place + 1}`);
      const check = () => name.setCustomValidity(bars.more_names || bars.names.some((item) => item.instrument_id === name.value) ? draft.holdings.some((other, at) => at !== place && other.name === name.value) ? "This name is already in the book." : "" : "Choose a name that has stored bars.");
      row.append(bind(`risk-holding-${place}`, `Holding ${place + 1}`, name, holding, "name"), bind(`risk-shares-${place}`, "Shares, negative if short", input("number", { step: 1 }), holding, "shares"), remove);
      name.addEventListener("input", check); check(); list.append(row);
    });
    const add = button("Add holding", () => { draft.holdings.push({ name: "", shares: "" }); render(); $(`risk-holding-${draft.holdings.length - 1}`).focus(); }); add.id = "risk-add"; add.disabled = add.disabled || draft.holdings.length >= 32;
    group.append(el("legend", null, "Holdings"), list, add); form.append(group);
    const limits = el("fieldset"), grid = el("div", "desk-limits"), positive = { min: 0.0001, step: "any" };
    [["loss_limit", `Loss on the worst days, ${bars.currency}`], ["max_name", "Largest position, % of book value"], ["max_gross", "Total exposure, % of book value"], ["max_exit_days", "Days to sell any position"]].forEach(([key, label]) => grid.append(bind(`risk-${key}`, label, input("number", positive), draft, key, false)));
    grid.append(bind("risk-confidence", "Worst days are those beyond, %", input("number", { min: 50, max: 99.5, step: "any" }), draft, "confidence"), bind("risk-participation", "Share of daily volume you can sell, %", input("number", { min: 0.01, max: 100, step: "any" }), draft, "participation"));
    limits.append(el("legend", null, "Limits. Leave one empty to skip it"), grid); form.append(limits);
    const submit = el("button", "button primary", "Save and check"); submit.type = "submit"; submit.id = "risk-save"; submit.disabled = Boolean(state.busy);
    const clear = button("Clear", () => { draft = { ...blank(), open: true }; render(); }), row = el("div", "desk-actions"); row.append(submit, clear); form.append(row);
    form.addEventListener("submit", (event) => { event.preventDefault(); save(); });
    box.append(form);
    return box;
  }

  function books() {
    const wrap = table("Saved books", ["Book", "State", "Loss on worst days", "Of book value", "Bars to"], state.rows.map((item) => ["", "", number(item.expected_shortfall), percent(item.shortfall_share), day(item.last_bar)]));
    wrap.querySelectorAll("tbody tr").forEach((line, place) => {
      const item = state.rows[place], open = button(item.name, () => choose(item.name), "desk-open");
      open.setAttribute("aria-pressed", String(item.name === state.chosen)); line.className = item.name === state.chosen ? "desk-chosen" : "";
      line.children[0].append(open, el("p", "desk-factors", `${item.holdings} ${item.holdings === 1 ? "holding" : "holdings"}, ${item.currency}, revision ${item.revision}`));
      line.children[1].append(el("span", `desk-state ${stateClass(item.state)}`, words(item.state)));
    });
    return wrap;
  }

  function verdict(data) {
    const loss = `On the worst ${number((1 - data.confidence) * 100, 2)}% of days this book loses ${number(data.expected_shortfall)} ${data.book.currency} on average, ${percent(data.shortfall_share)} of its value.`;
    if (data.verdict === "INSIDE_LIMITS") return `${loss} It is inside every limit.`;
    if (data.verdict === "NO_LIMITS_GIVEN") return `${loss} No limits are set.`;
    return `${loss} It is over ${data.over.length === 1 ? "one limit" : `${data.over.length} limits`}.`;
  }
  const block = (heading, ...content) => { const node = el("div", "desk-block"); node.append(el("h4", null, heading), ...content); return node; };
  const drawn = (kind, data) => window.GigFigures ? window.GigFigures.draw(kind, data, {}, null).filter((node) => node.matches("figure")) : [];
  function measured(data) {
    const parts = [], blocks = el("div", "desk-blocks"), limit = data.book.settings, after = data.after_cut, slowest = (rows) => rows.every((row) => known(row.days_to_sell)) ? number(data.days_to_sell, 2) : "Cannot be sold", over = (key) => data.over.includes(key) ? "Over" : "Inside";
    parts.push(el("p", "desk-verdict-line", verdict(data)));
    if (data.later_dates_left_out) parts.push(el("p", "desk-note desk-problem", `Prices are from ${day(data.last_bar)}. ${data.later_dates_left_out} later dates are left out because a holding has no bar on them.`));
    const driver = data.by_position[0], limits = [
      ["Loss on worst days", number(data.expected_shortfall), limit.loss_limit, number(limit.loss_limit), after && number(after.expected_shortfall), "LOSS"],
      ["Largest position", percent(Math.max(...data.by_position.map((row) => Math.abs(row.share_of_value)))), limit.max_name, percent(limit.max_name), after && percent(after.largest_position), "LARGEST_POSITION"],
      ["Total exposure", percent(data.total_exposure), limit.max_gross, percent(limit.max_gross), after && percent(after.total_exposure), "TOTAL_EXPOSURE"],
      ["Days to sell", slowest(data.by_position), limit.max_exit_days, number(limit.max_exit_days, 1), null, "TIME_TO_SELL"]];
    parts.push(facts([["Book value", `${number(data.book_value)} ${data.book.currency}`], ["Biggest source of loss", `${driver.name}, ${percent(driver.share_of_loss)} of it`],
      ["Risk from one shared driver", percent(data.common_driver_share)], ["If every position fell together", number(data.loss_if_all_fall_together)],
      ["Sold after 1, 5, 20 days", [0, 1, 3].map((place) => percent(data.sold_by_day[place].share)).join(", ")], ["Net exposure", percent(data.net_exposure)]]));
    blocks.append(block("Limits", table("Limits", ["Measure", "Now", "Limit", "State", ...(after ? ["After the cut"] : [])], limits.map(([label, now, set, shown, then, key]) => [label, now, set === null ? "None" : shown, set === null ? "—" : over(key), ...(after ? [then ?? (set === null ? "—" : `At most ${shown}`)] : [])]))));
    if (data.cut.length) {
      const use = button("Load the smaller book into the editor", () => {
        const left = Object.fromEntries(data.cut.map((row) => [row.name, row.shares_after])), price = Object.fromEntries(data.by_position.map((row) => [row.name, row.price]));
        const holdings = data.book.holdings.map((row) => ({ ...row, shares: left[row.instrument_id] ?? row.shares }));
        const freed = data.book.holdings.reduce((sum, row, place) => sum + (row.shares - holdings[place].shares) * price[row.instrument_id], 0);
        edit(data.book, data.name, holdings.filter((row) => row.shares), data.book.cash + freed); state.message = "The smaller book is in the editor. Save it to add a revision."; render(); $("risk-save").focus();
      });
      use.id = "risk-use-cut"; use.disabled = use.disabled || data.cut.length === data.book.holdings.length && data.cut.every((row) => !row.shares_after);
      blocks.append(block(`Smallest cut that meets the limits: ${number(after.value_traded)} ${data.book.currency} traded`, table("Smallest cut", ["Name", "Trade, shares", "Left", "Value"], data.cut.map((row) => [row.name, number(row.trade_shares), number(row.shares_after), number(row.value_traded)])), use));
    }
    blocks.append(block("Positions, largest source of loss first", table("Positions", ["Name", "Shares", "Value", "Share of loss", "Loss change if sold", "Days to sell"], data.by_position.map((row) => [row.name, number(row.shares), number(row.value), percent(row.share_of_loss), number(row.loss_change_if_sold), known(row.days_to_sell) ? number(row.days_to_sell, 2) : "Cannot be sold"]))));
    blocks.append(block("Worst past windows with today's holdings", table("Worst past windows", ["Length", "Loss", "Of book value", "Ended"], data.worst_windows.map((row) => [row.days === 1 ? "1 day" : `${row.days} days`, number(row.loss), percent(row.share_of_value), day(row.last_date)]))));
    blocks.append(block("How each estimate would have done", table("Track record", ["Estimate", "Average loss", "Days beyond", "Expected", "Record"], data.measures.map((row) => [`${MEASURES[row.measure]}${row.measure === data.measure ? " (used)" : ""}`, number(row.expected_shortfall), `${row.losses_beyond} of ${row.tested_dates}`, number(row.expected_beyond, 1), row.state === "TOO_MANY" ? "Too many losses" : "In line"]))));
    parts.push(blocks);
    return parts;
  }

  function detail() {
    const box = el("section", "desk-detail"), data = state.detail; box.setAttribute("aria-label", "Selected book");
    if (!state.chosen) { box.append(el("p", "desk-note", state.rows.length ? "Open a book to see what drives its loss, how fast it could be sold and what would bring it inside its limits." : "Save a book to measure it.")); return box; }
    box.append(el("h3", null, state.chosen));
    const row = el("div", "desk-actions");
    if (state.closing) {
      const confirm = button("Confirm: close this book", () => work("Closing the book", async () => { const name = state.chosen; await call({ operation: "close", name }); state.closing = false; await refresh(); return `${name} is closed. Its record is kept.`; }), "button primary"); confirm.id = "risk-confirm";
      row.append(confirm, button("Cancel", () => { state.closing = false; render(); }));
    } else {
      const again = button("Check now", check); again.id = "risk-check"; const change = button("Edit", () => { edit(data.book, data.name); render(); $("risk-name").focus(); }); change.id = "risk-edit"; change.disabled = change.disabled || !data;
      const close = button("Close book", () => { state.closing = true; render(); $("risk-confirm").focus(); }); close.id = "risk-close"; row.append(again, change, close);
    }
    box.append(row);
    if (!data) return box;
    if (data.verdict) box.append(...measured(data)); else box.append(el("p", "desk-note", "This revision has not been checked yet."));
    const figures = el("div", "desk-figures desk-blocks");
    if (data.verdict) figures.append(...drawn(data.operation, data));
    if (data.history.length > 1) figures.append(...drawn("book-risk-history", data));
    box.append(figures);
    return box;
  }

  function render() {
    const opened = root.querySelector("details.desk-new");
    if (opened) draft.open = opened.open;
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "";
    const head = el("div", "panel-header"), title = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "Book risk desk"); heading.id = "risk-desk-title";
    title.append(el("p", "panel-kicker", "MEASURE, EXPLAIN, CUT"), heading);
    const reload = button("Refresh", load), all = button("Check every book", checkAll); reload.id = "risk-refresh"; all.id = "risk-check-all"; all.disabled = all.disabled || !state.rows.length;
    tools.append(reload, all); head.append(title, tools);
    const counts = facts([["Saved books", state.loaded ? state.rows.length : "—"], ["Over a limit", state.loaded ? state.over : "—"], ["Not checked", state.loaded ? state.rows.filter((row) => row.state === "NOT_CHECKED").length : "—"]], "desk-counts");
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const body = el("div", "desk-body"); body.append(state.rows.length ? books() : el("p", "desk-note", state.loaded ? "No books are saved yet." : ""), detail());
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, counts, editor(), status, body, el("p", "desk-note", "Past moves applied to today's holdings. Selling times assume average volume lasts and ignore price impact. The cut ignores trading costs. No order is prepared or sent."));
    if (held && $(held)) $(held).focus();
  }

  window.addEventListener("hashchange", () => { render(); if (visible() && !state.loaded) load(); });
  render();
  if (visible()) load();
})();
