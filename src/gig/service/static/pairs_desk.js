/* Pairs desk: a dataset from stored bars, a saved pair study, and the later-date path. Inside Statistical Arbitrage.
 * Nothing here can send an order. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("pairs-desk");
  if (!root) return;
  const { el, words, day, known, number, percent, sourceKey, sourceLabel, select, input, field, facts, table } = window.GigDesk;
  const SETTINGS = [["training_window", "Training dates", { min: 30, max: 300, step: 1 }], ["test_size", "Later dates in each fold", { min: 1, max: 100, step: 1 }],
    ["embargo", "Dates left out between them", { min: 1, max: 30, step: 1 }], ["entry_z", "Enter when the spread is this many deviations", { min: 0, max: 10, step: "any" }],
    ["cost_bps", "Cost, basis points", { min: 0, max: 1000, step: "any" }], ["borrow_bps", "Borrow, basis points a year", { min: 0, max: 10000, step: "any" }]];
  const state = { datasets: [], runs: [], bars: [], chosen: null, detail: null, busy: "", message: "", failed: false, loaded: false };
  const draft = { source: "", names: "", start: "", end: "", cutoff: "", dataset: "", training_window: "60", test_size: "20", embargo: "1", entry_z: "1.5", cost_bps: "10", borrow_bps: "0" };

  const button = (label, action, className = "button secondary", id = "") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy); if (id) node.id = id;
    node.addEventListener("click", action);
    return node;
  };
  const visible = () => location.hash.slice(1) === "stat-arb";
  const call = (body) => window.GigDesk.call("pairs-desk", body, "This dataset or study is no longer saved.", "The request was refused. Check the names, the dates and the settings.");
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; render();
  }
  async function refresh() {
    const found = await call({ operation: "list" });
    state.datasets = found.datasets; state.runs = found.runs; state.bars = found.bars; state.loaded = true;
    if (!state.runs.some((row) => row.run_id === state.chosen)) { state.chosen = null; state.detail = null; }
  }
  const load = () => work("Loading studies", async () => { await refresh(); if (state.chosen) state.detail = await call({ operation: "show", run_id: state.chosen }); });
  const choose = (run) => work("Opening the study", async () => { state.chosen = run; state.detail = await call({ operation: "show", run_id: run }); });
  const refused = (found) => { if (found.refused) throw new Error(found.refused); };
  const prepare = () => work("Saving the dataset", async () => {
    if (!draft.source) throw new Error("Choose stored bars.");
    const [source, classification, currency] = JSON.parse(draft.source);
    const names = draft.names.split(/[\s,]+/).map((name) => name.trim()).filter(Boolean);
    const found = await call({ operation: "prepare", source, classification, currency, names, start: `${draft.start}T00:00:00Z`, end: `${draft.end}T23:59:59Z`, as_of: `${draft.cutoff || draft.end}T23:59:59Z` });
    refused(found); draft.dataset = found.dataset.dataset_id; await refresh();
    return `Dataset saved with ${found.dataset.names} names and ${found.dataset.panel_rows} rows.`;
  });
  const study = () => work("Running the study", async () => {
    if (!draft.dataset) throw new Error("Choose a saved dataset.");
    const found = await call({ operation: "study", dataset_id: draft.dataset, ...Object.fromEntries(SETTINGS.map(([key]) => [key, Number(draft[key])])) });
    refused(found); await refresh(); state.chosen = found.run_id; state.detail = found;
    return `${found.metrics.selected_pair_folds} pair screens passed across ${found.folds} folds.`;
  });
  const replay = () => work("Checking the study", async () => { state.detail = await call({ operation: "replay", run_id: state.chosen }); return "The study reproduces from its saved dataset."; });

  const block = (heading, ...content) => { const node = el("div", "desk-block"); node.append(el("h4", null, heading), ...content); return node; };
  const drawn = (kind, data) => window.GigFigures ? window.GigFigures.draw(kind, data, {}, null).filter((node) => node.matches("figure")) : [];
  const bind = (id, label, control, key, required = true) => { const cell = field(id, label, control); control.required = required; control.value = draft[key] ?? ""; const keep = () => { draft[key] = control.value; }; control.addEventListener("input", keep); control.addEventListener("change", keep); return cell; };

  function creator() {
    const box = el("details", "desk-new"), form = el("form", "desk-form"); box.open = true;
    const choices = state.bars.filter((row) => row.currency === "USD").map((row) => [sourceKey(row), sourceLabel(row)]);
    const datasets = state.datasets.map((row) => [row.dataset_id, `${row.source} · ${row.names} names · ${day(row.as_of)}`]);
    form.append(bind("pairs-source", "Stored bars", select([["", choices.length ? "Choose stored bars" : "No USD bars are stored"], ...choices]), "source", false),
      bind("pairs-names", "Names, 2 to 8", input("text", { maxLength: 400, autocomplete: "off" }), "names"),
      bind("pairs-start", "From", input("date"), "start"), bind("pairs-end", "To", input("date"), "end"), bind("pairs-cutoff", "Known by (empty for the end date)", input("date"), "cutoff", false),
      bind("pairs-dataset", "Or a saved dataset", select([["", datasets.length ? "Choose a dataset" : "No datasets are saved"], ...datasets]), "dataset", false),
      ...SETTINGS.map(([key, label, limits]) => bind(`pairs-${key}`, label, input("number", limits), key)));
    const save = button("Save dataset", prepare, "button secondary", "pairs-prepare"), run = el("button", "button primary", "Run study"); run.type = "submit"; run.id = "pairs-study"; run.disabled = Boolean(state.busy);
    const row = el("div", "desk-actions"); row.append(save, run); form.append(row);
    form.addEventListener("submit", (event) => { event.preventDefault(); study(); });
    box.append(el("summary", null, "New study"), form);
    return box;
  }
  function studies() {
    const wrap = table("Studies", ["Study", "Pairs kept", "Later dates", "Net return", "Open ideas"], state.runs.map((row) => ["", number(row.selected), number(row.evaluations), known(row.net_return) ? percent(row.net_return) : "—", number(row.proposals)]));
    wrap.querySelectorAll("tbody tr").forEach((line, place) => {
      const item = state.runs[place], node = button(item.source, () => choose(item.run_id), "desk-open"); node.setAttribute("aria-pressed", String(item.run_id === state.chosen));
      line.className = item.run_id === state.chosen ? "desk-chosen" : "";
      line.children[0].append(node, el("p", "desk-factors", day(item.as_of)));
    });
    return wrap;
  }
  function detail() {
    const box = el("section", "desk-detail"), data = state.detail; box.setAttribute("aria-label", "Selected study");
    if (!state.chosen || !data) { box.append(el("p", "desk-note", "Open a study to see which pairs passed and what the later dates did.")); return box; }
    const net = data.metrics.hypothetical_compounded_net_return, blocks = el("div", "desk-blocks");
    box.append(el("h3", null, data.source), el("div", "desk-actions"));
    box.lastChild.append(button("Check the study", replay, "button secondary", "pairs-replay"));
    box.append(el("p", "desk-verdict-line", `${data.metrics.selected_pair_folds} pair screens passed across ${data.folds} folds. ${known(net) ? `After costs the later dates compounded to ${percent(net)}.` : "The later dates could not be compounded, because a return is missing."}`));
    if (data.path.some((row) => known(row.value))) blocks.append(...drawn("pairs-desk-value", data));
    if (data.path.some((row) => known(row.z))) blocks.append(...drawn("pairs-desk-z", data));
    blocks.append(block("Last screen", table("Pair screen", ["Pair", "Kept", "Corrected p", "Half-life", "Why not"], data.screening.map((row) => [`${row.dependent} on ${row.independent}`, row.selected ? "Yes" : "No", known(row.pvalue) ? number(row.pvalue, 4) : "—", known(row.half_life) ? number(row.half_life, 1) : "—", row.selected ? "—" : words(row.reason || "Not kept")]))));
    if (data.proposals.length) blocks.append(block("Latest weights", table("Latest pair weights", ["Pair", "Weights"], data.proposals.map((row) => [`${row.dependent} on ${row.independent}`, Object.entries(row.weights).map(([name, weight]) => `${name} ${percent(weight)}`).join(", ")]))));
    box.append(blocks);
    return box;
  }
  function render() {
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "", head = el("div", "panel-header"), title = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "Pairs desk"); heading.id = "pairs-desk-title";
    title.append(el("p", "panel-kicker", "SCREEN, SCORE, REPLAY"), heading); tools.append(button("Refresh", load, "button secondary", "pairs-refresh")); head.append(title, tools);
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const body = el("div", "desk-body"); if (state.runs.length) body.append(studies(), detail()); else body.append(el("p", "desk-note", state.loaded ? "No studies are saved yet." : ""));
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, facts([["Studies", state.loaded ? state.runs.length : "—"], ["Datasets", state.loaded ? state.datasets.length : "—"], ["USD sources", state.loaded ? state.bars.filter((row) => row.currency === "USD").length : "—"]], "desk-counts"), creator(), status, body,
      el("p", "desk-note", "Screens use only earlier dates, with a correction for testing many pairs. Later dates use a causal hedge and fractional weights, not a share ledger. A universe prepared here is USD and known from the day before the window. No order is sent."));
    if (held && $(held)) $(held).focus({ preventScroll: true });
  }
  window.addEventListener("hashchange", () => { render(); if (visible()) load(); });
  render();
  if (visible()) load();
})();
