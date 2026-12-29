/* Alpha research desk: the team's ledger as a working view inside Signals.
 * It offers only the actions a study's saved state allows. Decisions take two
 * steps. Nothing here can prepare or send an order. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("alpha-desk");
  if (!root) return;
  const ENDPOINT = "/api/v1/workspace/alpha-team";
  const WATCHED = ["TRACKING", "CONFIRMED", "PROMOTED", "SUPERSEDED"];
  const BLOCKING = { STOPPED_AT_LOSS_LIMIT: "Its latest simulation hit the loss limit.", COSTS_TOOK_THE_PROFIT: "Its latest simulation lost the profit to costs." };
  const DECISIONS = { approve: "Approve tracking", reject: "Reject", promote: "Promote signal", rollback: "Roll back" };
  const WORK = { review: "Review later results", simulate: "Simulate trading", book: "Size current book", replay: "Replay and verify" };
  const state = { rows: [], current: [], waiting: 0, chosen: null, detail: null, busy: "", message: "", failed: false, confirming: null, loaded: false };

  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  const words = (value) => typeof value === "string" ? value.replace(/_/g, " ").toLowerCase().replace(/^./, (letter) => letter.toUpperCase()) : "—";
  const day = (value) => typeof value === "string" ? value.slice(0, 10) : "—";
  const number = (value, digits = 0) => typeof value === "number" && Number.isFinite(value) ? value.toLocaleString("en-US", { maximumFractionDigits: digits }) : "—";
  const percent = (value) => typeof value === "number" && Number.isFinite(value) ? `${(value * 100).toFixed(2)}%` : "—";
  const button = (label, action, className = "button secondary") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy);
    node.addEventListener("click", action);
    return node;
  };
  const visible = () => location.hash.slice(1) === "signals";

  async function call(body) {
    const response = await fetch(ENDPOINT, { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify(body), cache: "no-store" });
    const result = await response.json();
    if (!response.ok || result.state !== "AVAILABLE" || !result.data) throw new Error(result?.state === "UNAVAILABLE" ? "No stored bars or saved study match this request." : "The request was refused. Check the inputs and the study's state.");
    return result.data;
  }
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; render();
  }
  async function refresh() {
    const found = await call({ operation: "list" });
    state.rows = found.studies; state.current = found.current; state.waiting = found.waiting_for_approval; state.loaded = true;
    if (!state.rows.some((row) => row.study_id === state.chosen)) { state.chosen = null; state.detail = null; }
  }
  const row = () => state.rows.find((item) => item.study_id === state.chosen);

  const load = () => work("Loading studies", refresh);
  const choose = (identity) => work("Opening study", async () => {
    state.chosen = identity; state.confirming = null; state.detail = null;
    state.detail = await call({ operation: "show", study_id: identity });
  });
  const act = (operation, fields = {}) => work(DECISIONS[operation] || WORK[operation], async () => {
    state.confirming = null;
    const found = await call({ operation, study_id: state.chosen, ...fields });
    await refresh();
    state.detail = operation in DECISIONS ? await call({ operation: "show", study_id: state.chosen }) : found;
    return operation in DECISIONS ? `Saved. The study is now ${words(found.state).toLowerCase()}.` : `${WORK[operation]}: done.`;
  });
  const reviewAll = () => work("Reviewing tracked studies", async () => {
    const found = await call({ operation: "review-all" });
    await refresh(); state.detail = found; state.chosen = null; state.confirming = null;
    return `${found.reviewed} reviewed, ${found.not_reviewed} not reviewed.`;
  });

  function allowed(study) {
    if (study.state === "WAITING_FOR_APPROVAL") return ["approve", "reject", "replay"];
    if (!WATCHED.includes(study.state)) return ["replay"];
    return ["review", "simulate", "book", "replay", ...(study.state === "CONFIRMED" ? ["promote"] : []), "rollback"];
  }

  function counters() {
    const box = el("dl", "desk-counts");
    [["Waiting for approval", state.waiting], ["Tracking", state.rows.filter((item) => item.state === "TRACKING").length],
      ["Confirmed", state.rows.filter((item) => item.state === "CONFIRMED").length], ["Current signals", state.current.length]].forEach(([label, value]) => {
      const cell = el("div"); cell.append(el("dt", null, label), el("dd", null, state.loaded ? value : "—")); box.append(cell);
    });
    return box;
  }

  function table() {
    const wrap = el("div", "desk-scroll"); wrap.tabIndex = 0; wrap.setAttribute("role", "region"); wrap.setAttribute("aria-label", "Saved studies");
    const node = el("table"), head = el("thead"), line = el("tr"), body = el("tbody");
    ["Universe and factors", "State", "Data ends", "Reviewed to", "Simulated profit"].forEach((label) => { const cell = el("th", null, label); cell.scope = "col"; line.append(cell); });
    head.append(line);
    state.rows.forEach((item) => {
      const entry = el("tr", item.study_id === state.chosen ? "desk-chosen" : ""), first = el("th"); first.scope = "row";
      const open = button(item.universe, () => choose(item.study_id), "desk-open");
      open.setAttribute("aria-pressed", String(item.study_id === state.chosen)); open.setAttribute("aria-label", `Open ${item.universe}, data to ${day(item.data_ends)}, ${words(item.state)}`);
      first.append(open, el("p", "desk-factors", item.factors || words(item.verdict)));
      const status = el("td"); status.append(el("span", `desk-state desk-${item.state.toLowerCase().replace(/_/g, "-")}`, words(item.state)));
      entry.append(first, status, el("td", null, day(item.data_ends)), el("td", null, day(item.reviewed_through)),
        el("td", "number", item.simulated ? `${number(item.simulated_profit)}${item.simulated === "RUNNING" ? "" : ` · ${words(item.simulated)}`}` : "—"));
      body.append(entry);
    });
    node.append(head, body); wrap.append(node);
    return wrap;
  }

  function facts(data) {
    const found = [];
    if (data.reason) found.push([data.findings ? "Outcome of the study" : "Outcome", data.reason]);
    if (data.operation === "alpha-team-simulate" && data.days) {
      found.push(["Account value", `${number(data.ending_value)} from ${number(data.capital)} (${percent(data.return)})`], ["Profit with free, instant trading", number(data.profit_without_costs)],
        ["Largest fall", percent(data.largest_fall)], ["Cost per dollar traded", typeof data.cost_per_dollar_bps === "number" ? `${number(data.cost_per_dollar_bps, 1)} basis points, ${number(data.assumed_cost_bps, 1)} assumed` : "Nothing traded"]);
    } else if (data.operation === "alpha-team-review" && data.new_dates) {
      found.push(["Later dates scored", data.new_dates], ["Mean and expected rank correlation", `${number(data.mean_ic, 3)} and ${number(data.expected_ic, 3)}`],
        ["Evidence it works, it fails", `${number(data.evidence_it_works, 1)}, ${number(data.evidence_it_fails, 1)} (${data.evidence_needed} needed)`],
        ["Return after costs", percent(data.net_return)], ["Largest fall", percent(data.largest_fall)]);
    } else if (data.typical_dates_to_confirm) found.push(["Typical dates to confirm", data.typical_dates_to_confirm], ["Typical dates to notice a failure", data.typical_dates_to_notice_failure]);
    if (data.replay_state) found.push(["Replay", words(data.replay_state)]);
    if (data.restored_study) found.push(["Current again", data.restored_study]);
    return found;
  }

  function actions(study) {
    const box = el("div", "desk-actions"), blocked = BLOCKING[study.simulated];
    if (state.confirming) {
      const label = el("label", null, "Note for the ledger, optional"), note = el("input"); label.htmlFor = note.id = "desk-note"; note.maxLength = 500;
      const confirm = button(`Confirm: ${DECISIONS[state.confirming].toLowerCase()}`, () => act(state.confirming, note.value ? { note: note.value } : {}), "button primary"); confirm.id = "desk-confirm";
      box.append(label, note, confirm, button("Cancel", () => { state.confirming = null; render(); }));
      return box;
    }
    allowed(study).forEach((operation) => {
      const node = button(DECISIONS[operation] || WORK[operation], () => {
        if (operation in DECISIONS) { state.confirming = operation; render(); $("desk-confirm").focus(); } else act(operation);
      });
      node.dataset.operation = operation;
      if (operation === "promote" && blocked) { node.disabled = true; node.setAttribute("aria-describedby", "desk-blocked"); }
      box.append(node);
    });
    if (blocked && study.state === "CONFIRMED") { const reason = el("p", "desk-note", `${blocked} Simulate it on later dates or other terms before promoting it.`); reason.id = "desk-blocked"; box.append(reason); }
    return box;
  }

  function detail() {
    const box = el("section", "desk-detail"), study = row(), data = state.detail;
    box.setAttribute("aria-label", "Selected study");
    if (study) {
      box.append(el("h3", null, `${study.universe} · ${words(study.state)}`), el("p", "desk-id", study.study_id), actions(study));
    } else if (data) box.append(el("h3", null, "Scheduled review"));
    else { box.append(el("p", "desk-note", state.rows.length ? "Open a study to see what each role found and what you can do next." : "Studies appear here once the team has run.")); return box; }
    if (!data) return box;
    const rows = facts(data);
    if (rows.length) { const list = el("dl", "desk-facts"); rows.forEach(([label, value]) => { const cell = el("div"); cell.append(el("dt", null, label), el("dd", null, value)); list.append(cell); }); box.append(list); }
    if (Array.isArray(data.findings)) {
      const list = el("ol", "desk-findings");
      data.findings.forEach((item) => { const entry = el("li"); entry.append(el("strong", null, item.role), el("span", `desk-verdict desk-${item.state.toLowerCase().replace(/_/g, "-")}`, words(item.state)), el("p", null, item.summary)); list.append(entry); });
      box.append(list);
    }
    if (window.GigFigures) { const figures = el("div", "desk-figures"); const { findings, ...rest } = data; figures.append(...window.GigFigures.draw(data.operation, rest, {}, null)); box.append(figures); }
    return box;
  }

  const draft = { source: "", classification: "SYNTHETIC", currency: "USD", universe_id: "", start: "", end: "", adjustment: "RAW", cost_bps: "5", open: false };
  function composer() {
    const box = el("details", "desk-new"); box.open = draft.open; box.addEventListener("toggle", () => { draft.open = box.open; });
    const form = el("form", "desk-form");
    const add = (key, label, control) => { control.id = `desk-${key}`; control.required = true; control.value = draft[key]; control.addEventListener("input", () => { draft[key] = control.value; }); const text = el("label", null, label); text.htmlFor = control.id; const cell = el("div"); cell.append(text, control); form.append(cell); };
    const input = (type) => { const node = el("input"); node.type = type; return node; };
    const select = (values) => { const node = el("select"); values.forEach((value) => { const option = el("option", null, words(value)); option.value = value; node.append(option); }); return node; };
    add("source", "Bar source", input("text")); add("universe_id", "Universe", input("text")); add("classification", "Data class", select(["SYNTHETIC", "HISTORICAL", "SNAPSHOT", "DELAYED", "REAL_TIME"]));
    add("start", "First date", input("date")); add("end", "Last date", input("date")); add("adjustment", "Price adjustment", select(["RAW", "SPLIT_ADJUSTED", "TOTAL_RETURN_ADJUSTED"]));
    add("currency", "Currency", input("text")); const cost = input("number"); cost.min = "0"; cost.max = "500"; cost.step = "any"; add("cost_bps", "Cost per trade, basis points", cost);
    const submit = el("button", "button primary", "Run the research team"); submit.type = "submit"; submit.id = "desk-run"; submit.disabled = Boolean(state.busy);
    form.append(submit, el("p", "desk-note", "Names come from the universe known on the first date. Studying the same later dates again needs stronger evidence."));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const end = `${draft.end}T23:59:59+00:00`, request = { source: draft.source.trim(), classification: draft.classification, currency: draft.currency.trim(), universe_id: draft.universe_id.trim(), start: `${draft.start}T00:00:00+00:00`, end, as_of: end, adjustment: draft.adjustment };
      work("Running the research team", async () => {
        const found = await call({ operation: "study", request, settings: { cost_bps: Number(draft.cost_bps) } });
        await refresh(); state.chosen = found.study_id; state.detail = found; state.confirming = null; draft.open = false;
        return found.already_saved ? "This study was already saved." : `Study saved: ${words(found.verdict).toLowerCase()}.`;
      });
    });
    box.append(el("summary", null, "Start a study"), form);
    return box;
  }

  function render() {
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "";
    const head = el("div", "panel-header"), title = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "Alpha research desk");
    heading.id = "alpha-desk-title"; title.append(el("p", "panel-kicker", "SEARCH, CHALLENGE, APPROVE, TRACK"), heading);
    const reload = button("Refresh", load); reload.id = "desk-refresh"; const all = button("Review all tracked", reviewAll); all.id = "desk-review-all"; all.disabled = all.disabled || !state.rows.some((item) => WATCHED.includes(item.state));
    tools.append(reload, all); head.append(title, tools);
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const body = el("div", "desk-body"); body.append(state.rows.length ? table() : el("p", "desk-note", state.loaded ? "No studies are saved yet." : ""), detail());
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, counters(), composer(), status, body, el("p", "desk-note", "Research weights and simulated fills only. Promotion marks the current signal for its universe. No order is prepared or sent."));
    if (held && $(held)) $(held).focus();
  }

  window.addEventListener("hashchange", () => { render(); if (visible() && !state.loaded) load(); });
  window.GIGAlphaDesk = { reload: load };
  render();
  if (visible()) load();
})();
