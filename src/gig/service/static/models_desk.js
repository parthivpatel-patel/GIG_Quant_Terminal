/* Models desk: train a saved CPU model on a dataset and read the later-date scores. Inside Models.
 * Nothing here can send an order. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("models-desk");
  if (!root) return;
  const { el, words, day, known, number, sourceKey, sourceLabel, select, input, field, facts, table } = window.GigDesk;
  const state = { datasets: [], runs: [], models: [], bars: [], chosen: null, detail: null, busy: "", message: "", failed: false, loaded: false };
  const draft = { source: "", names: "", start: "", end: "", cutoff: "", dataset: "", model: "ridge", min_train: "30", test_size: "12", embargo: "1", seed: "17" };

  const button = (label, action, className = "button secondary", id = "") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy); if (id) node.id = id;
    node.addEventListener("click", action);
    return node;
  };
  const visible = () => location.hash.slice(1) === "models";
  const call = (body) => window.GigDesk.call("models-desk", body, "This dataset or model run is no longer saved.", "The request was refused. Check the names, the dates and the settings.");
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; render();
  }
  async function refresh() {
    const found = await call({ operation: "list" });
    state.datasets = found.datasets; state.runs = found.runs; state.models = found.models; state.bars = found.bars; state.loaded = true;
    if (!state.runs.some((row) => row.run_id === state.chosen)) { state.chosen = null; state.detail = null; }
  }
  const load = () => work("Loading models", async () => { await refresh(); if (state.chosen) state.detail = await call({ operation: "show", run_id: state.chosen }); });
  const choose = (run) => work("Opening the run", async () => { state.chosen = run; state.detail = await call({ operation: "show", run_id: run }); });
  const refused = (found) => { if (found.refused) throw new Error(found.refused); };
  const prepare = () => work("Saving the dataset", async () => {
    if (!draft.source) throw new Error("Choose stored bars.");
    const [source, classification, currency] = JSON.parse(draft.source);
    const names = draft.names.split(/[\s,]+/).map((name) => name.trim()).filter(Boolean);
    const found = await call({ operation: "prepare", source, classification, currency, names, start: `${draft.start}T00:00:00Z`, end: `${draft.end}T23:59:59Z`, as_of: `${draft.cutoff || draft.end}T23:59:59Z` });
    refused(found); draft.dataset = found.dataset.dataset_id; await refresh();
    return `Dataset saved with ${found.dataset.names} names and ${found.dataset.panel_rows} rows.`;
  });
  const train = () => work("Training the model", async () => {
    if (!draft.dataset) throw new Error("Choose a saved dataset.");
    const found = await call({ operation: "train", dataset_id: draft.dataset, model: draft.model, min_train: Number(draft.min_train), test_size: Number(draft.test_size), embargo: Number(draft.embargo), seed: Number(draft.seed) });
    refused(found); await refresh(); state.chosen = found.run_id; state.detail = found;
    return `${found.metrics.oos_count} later-date scores from ${found.metrics.fold_count} folds.`;
  });
  const score = () => work("Scoring the saved model", async () => { state.detail = await call({ operation: "score", run_id: state.chosen }); refused(state.detail); return `${state.detail.scored.predictions} scores from the saved model, with no new training.`; });
  const replay = () => work("Checking the run", async () => { state.detail = await call({ operation: "replay", run_id: state.chosen }); return "The run reproduces from its saved dataset."; });

  const block = (heading, ...content) => { const node = el("div", "desk-block"); node.append(el("h4", null, heading), ...content); return node; };
  const drawn = (kind, data) => window.GigFigures ? window.GigFigures.draw(kind, data, {}, null).filter((node) => node.matches("figure")) : [];
  const bind = (id, label, control, key, required = true) => { const cell = field(id, label, control); control.required = required; control.value = draft[key] ?? ""; const keep = () => { draft[key] = control.value; }; control.addEventListener("input", keep); control.addEventListener("change", keep); return cell; };

  function creator() {
    const box = el("details", "desk-new"), form = el("form", "desk-form"); box.open = true;
    const choices = state.bars.filter((row) => row.currency === "USD").map((row) => [sourceKey(row), sourceLabel(row)]);
    const datasets = state.datasets.map((row) => [row.dataset_id, `${row.source} · ${row.names} names · ${day(row.as_of)}`]);
    const models = state.models.filter((row) => row.available).map((row) => [row.model, `${words(row.model)} · ${words(row.kind)}`]);
    form.append(bind("models-source", "Stored bars", select([["", choices.length ? "Choose stored bars" : "No USD bars are stored"], ...choices]), "source", false),
      bind("models-names", "Names, 2 to 8", input("text", { maxLength: 400, autocomplete: "off" }), "names"),
      bind("models-start", "From", input("date"), "start"), bind("models-end", "To", input("date"), "end"), bind("models-cutoff", "Known by (empty for the end date)", input("date"), "cutoff", false),
      bind("models-dataset", "Or a saved dataset", select([["", datasets.length ? "Choose a dataset" : "No datasets are saved"], ...datasets]), "dataset", false),
      bind("models-model", "Model", select(models.length ? models : [["ridge", "Ridge"]]), "model"),
      bind("models-min_train", "Training rows", input("number", { min: 20, max: 800, step: 1 }), "min_train"),
      bind("models-test_size", "Later rows in each fold", input("number", { min: 1, max: 200, step: 1 }), "test_size"),
      bind("models-embargo", "Rows left out between them", input("number", { min: 0, max: 100, step: 1 }), "embargo"),
      bind("models-seed", "Seed", input("number", { min: 0, max: 2147483647, step: 1 }), "seed"));
    const save = button("Save dataset", prepare, "button secondary", "models-prepare"), run = el("button", "button primary", "Train"); run.type = "submit"; run.id = "models-train"; run.disabled = Boolean(state.busy);
    const row = el("div", "desk-actions"); row.append(save, run); form.append(row);
    form.addEventListener("submit", (event) => { event.preventDefault(); train(); });
    box.append(el("summary", null, "New model"), form);
    return box;
  }
  function runs() {
    const wrap = table("Model runs", ["Run", "Model", "Folds", "Later scores", "Mean squared error"], state.runs.map((row) => ["", words(row.model), number(row.folds), number(row.scores), known(row.mse) ? number(row.mse, 6) : "—"]));
    wrap.querySelectorAll("tbody tr").forEach((line, place) => {
      const item = state.runs[place], node = button(item.source, () => choose(item.run_id), "desk-open"); node.setAttribute("aria-pressed", String(item.run_id === state.chosen));
      line.className = item.run_id === state.chosen ? "desk-chosen" : "";
      line.children[0].append(node, el("p", "desk-factors", day(item.as_of)));
    });
    return wrap;
  }
  function detail() {
    const box = el("section", "desk-detail"), data = state.detail; box.setAttribute("aria-label", "Selected model run");
    if (!state.chosen || !data) { box.append(el("p", "desk-note", "Open a run to see its later-date scores.")); return box; }
    const blocks = el("div", "desk-blocks");
    box.append(el("h3", null, `${words(data.model)} · ${data.source}`), el("div", "desk-actions"));
    box.lastChild.append(button("Score without training", score, "button secondary", "models-score"), button("Check the run", replay, "button secondary", "models-replay"));
    box.append(el("p", "desk-verdict-line", `${data.metrics.oos_count} later-date scores across ${data.metrics.fold_count} folds. ${known(data.metrics.mse) ? `Mean squared error ${number(data.metrics.mse, 6)}.` : "This model's output is not in return units, so no mean squared error is shown."}`));
    if (data.path.length) blocks.append(...drawn("models-desk-path", data));
    blocks.append(block("Latest scores", table("Latest model scores", ["Name", "Date", "Score", "Later return"], data.latest.map((row) => [row.instrument, row.date, number(row.prediction, 4), number(row.target, 4)]))));
    if (data.scored) blocks.append(block("Scores without training", table("Saved model scores", ["Name", "Date", "Score"], data.scored.latest.map((row) => [row.instrument, row.date, number(row.prediction, 4)]))));
    box.append(blocks);
    return box;
  }
  function render() {
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "", head = el("div", "panel-header"), title = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "Models desk"); heading.id = "models-desk-title";
    title.append(el("p", "panel-kicker", "TRAIN, SCORE, REPLAY"), heading); tools.append(button("Refresh", load, "button secondary", "models-refresh")); head.append(title, tools);
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const body = el("div", "desk-body"); if (state.runs.length) body.append(runs(), detail()); else body.append(el("p", "desk-note", state.loaded ? "No model runs are saved yet." : ""));
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, facts([["Runs", state.loaded ? state.runs.length : "—"], ["Datasets", state.loaded ? state.datasets.length : "—"], ["Models", state.loaded ? state.models.filter((row) => row.available).length : "—"]], "desk-counts"), creator(), status, body,
      el("p", "desk-note", "Each fold trains only on earlier rows, with a gap before the later rows it scores. A saved model can be scored again without training. Nothing here is a trading signal, and no order is sent."));
    if (held && $(held)) $(held).focus({ preventScroll: true });
  }
  window.addEventListener("hashchange", () => { render(); if (visible()) load(); });
  render();
  if (visible()) load();
})();
