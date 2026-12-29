/* Research desk: a saved dataset becomes ranked research labels. Inside Research.
 * A label is not an order. Nothing here can send one. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("research-desk");
  if (!root) return;
  const { el, words, day, number, field, facts, table, select, sourceKey, sourceLabel } = window.GigDesk;
  const SETTINGS = [["momentum_lookback", "Momentum dates", { min: 2, max: 252, step: 1 }], ["reversion_lookback", "Reversion dates", { min: 2, max: 60, step: 1 }],
    ["buy_threshold", "Buy at or above", { min: -1, max: 1, step: "any" }], ["sell_threshold", "Sell at or below", { min: -1, max: 1, step: "any" }]];
  const state = { datasets: [], screens: [], bars: [], modes: [], chosen: null, detail: null, busy: "", message: "", failed: false, loaded: false };
  const draft = { source: "", names: "", start: "", end: "", cutoff: "", dataset: "", mode: "momentum", momentum_lookback: "10", reversion_lookback: "5", buy_threshold: "0", sell_threshold: "-0.01" };

  const button = (label, action, className = "button secondary", id = "") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy); if (id) node.id = id;
    node.addEventListener("click", action);
    return node;
  };
  const visible = () => location.hash.slice(1) === "research";
  const call = (body) => window.GigDesk.call("research-desk", body, "This dataset or screen is no longer saved.", "The request was refused. Check the dataset, the mode and the thresholds.");
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; render();
  }
  async function refresh() {
    const found = await call({ operation: "list" });
    state.datasets = found.datasets; state.screens = found.screens; state.bars = found.bars; state.modes = found.modes; state.loaded = true;
    if (!state.screens.some((row) => row.screen_id === state.chosen)) { state.chosen = null; state.detail = null; }
  }
  const load = () => work("Loading screens", async () => { await refresh(); if (state.chosen) state.detail = await call({ operation: "show", screen_id: state.chosen }); });
  const choose = (screen) => work("Opening the screen", async () => { state.chosen = screen; state.detail = await call({ operation: "show", screen_id: screen }); });
  const refused = (found) => { if (found.refused) throw new Error(found.refused); };
  const prepare = () => work("Saving the dataset", async () => {
    if (!draft.source) throw new Error("Choose stored bars.");
    const [source, classification, currency] = JSON.parse(draft.source);
    const names = draft.names.split(/[\s,]+/).map((name) => name.trim()).filter(Boolean);
    const found = await call({ operation: "prepare", source, classification, currency, names, start: `${draft.start}T00:00:00Z`, end: `${draft.end}T23:59:59Z`, as_of: `${draft.cutoff || draft.end}T23:59:59Z` });
    refused(found); draft.dataset = found.dataset.dataset_id; await refresh();
    return `Dataset saved with ${found.dataset.names} names and ${found.dataset.panel_rows} rows.`;
  });
  const screen = () => work("Running the screen", async () => {
    if (!draft.dataset) throw new Error("Choose a saved dataset.");
    const found = await call({ operation: "screen", dataset_id: draft.dataset, mode: draft.mode, ...Object.fromEntries(SETTINGS.map(([key]) => [key, Number(draft[key])])) });
    refused(found); await refresh(); state.chosen = found.screen_id; state.detail = found;
    return `${found.metrics.research_buys} research buys and ${found.metrics.research_sells} research sells.`;
  });
  const replay = () => work("Checking the screen", async () => { state.detail = await call({ operation: "replay", screen_id: state.chosen }); return "The screen reproduces from its saved evidence."; });

  const block = (heading, ...content) => { const node = el("div", "desk-block"); node.append(el("h4", null, heading), ...content); return node; };
  const drawn = (kind, data) => window.GigFigures ? window.GigFigures.draw(kind, data, {}, null).filter((node) => node.matches("figure")) : [];
  const bind = (id, label, control, key, required = true) => { const cell = field(id, label, control); control.required = required; control.value = draft[key] ?? ""; const keep = () => { draft[key] = control.value; }; control.addEventListener("input", keep); control.addEventListener("change", keep); return cell; };

  function creator() {
    const box = el("details", "desk-new"), form = el("form", "desk-form"); box.open = true;
    const choices = state.bars.filter((row) => row.currency === "USD").map((row) => [sourceKey(row), sourceLabel(row)]);
    const datasets = state.datasets.map((row) => [row.dataset_id, `${row.source} · ${row.names} names · ${day(row.as_of)}`]);
    const modes = (state.modes.length ? state.modes : ["momentum"]).map((mode) => [mode, words(mode)]);
    form.append(bind("research-source", "Stored bars", select([["", choices.length ? "Choose stored bars" : "No USD bars are stored"], ...choices]), "source", false),
      bind("research-names", "Names, 2 to 8", window.GigDesk.input("text", { maxLength: 400, autocomplete: "off" }), "names"),
      bind("research-start", "From", window.GigDesk.input("date"), "start"), bind("research-end", "To", window.GigDesk.input("date"), "end"),
      bind("research-cutoff", "Known by (empty for the end date)", window.GigDesk.input("date"), "cutoff", false),
      bind("research-dataset", "Or a saved dataset", select([["", datasets.length ? "Choose a dataset" : "No datasets are saved"], ...datasets]), "dataset", false),
      bind("research-mode", "Mode", select(modes), "mode"),
      ...SETTINGS.map(([key, label, limits]) => bind(`research-${key}`, label, window.GigDesk.input("number", limits), key)));
    const save = button("Save dataset", prepare, "button secondary", "research-prepare"), run = el("button", "button primary", "Run screen"); run.type = "submit"; run.id = "research-screen"; run.disabled = Boolean(state.busy);
    const row = el("div", "desk-actions"); row.append(save, run); form.append(row);
    form.addEventListener("submit", (event) => { event.preventDefault(); screen(); });
    box.append(el("summary", null, "New screen"), form);
    return box;
  }
  function screens() {
    const wrap = table("Screens", ["Screen", "Buys", "Sells", "Holds", "Ranked"], state.screens.map((row) => ["", number(row.buys), number(row.sells), number(row.holds), number(row.ranked)]));
    wrap.querySelectorAll("tbody tr").forEach((line, place) => {
      const item = state.screens[place], node = button(item.source, () => choose(item.screen_id), "desk-open"); node.setAttribute("aria-pressed", String(item.screen_id === state.chosen));
      line.className = item.screen_id === state.chosen ? "desk-chosen" : "";
      line.children[0].append(node, el("p", "desk-factors", day(item.as_of)));
    });
    return wrap;
  }
  function detail() {
    const box = el("section", "desk-detail"), data = state.detail; box.setAttribute("aria-label", "Selected screen");
    if (!state.chosen || !data) { box.append(el("p", "desk-note", "Open a screen to see its labels.")); return box; }
    box.append(el("h3", null, `${words(data.mode || "screen")} · ${data.source}`), el("div", "desk-actions"));
    box.lastChild.append(button("Check the screen", replay, "button secondary", "research-replay"));
    box.append(el("p", "desk-verdict-line", `${data.metrics.research_buys} research buys, ${data.metrics.research_sells} research sells and ${data.metrics.research_holds} holds. Nothing here is approved to trade.`));
    if (data.ranking.length) box.append(...drawn("research-desk-weights", data));
    box.append(block("Labels", table("Research labels", ["Name", "Label", "Weight", "Rank"], data.labels.map((row) => [row.instrument, words(row.stance), number(row.weight, 3), row.rank == null ? "—" : number(row.rank)]))));
    return box;
  }
  function render() {
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "", head = el("div", "panel-header"), title = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "Research desk"); heading.id = "research-desk-title";
    title.append(el("p", "panel-kicker", "DATASET, RANK, LABEL"), heading); tools.append(button("Refresh", load, "button secondary", "research-refresh")); head.append(title, tools);
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const body = el("div", "desk-body"); if (state.screens.length) body.append(screens(), detail()); else body.append(el("p", "desk-note", state.loaded ? "No screens are saved yet." : ""));
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, facts([["Screens", state.loaded ? state.screens.length : "—"], ["Datasets", state.loaded ? state.datasets.length : "—"]], "desk-counts"), creator(), status, body,
      el("p", "desk-note", "A screen ranks the saved dataset and labels each name buy, hold or sell for research. The labels are not approved trades, and no order is sent."));
    if (held && $(held)) $(held).focus({ preventScroll: true });
  }
  window.addEventListener("hashchange", () => { render(); if (visible()) load(); });
  render();
  if (visible()) load();
})();
