/* Scores desk: factor ranks from a saved dataset, and model scores weighted by prior rank correlation. Inside Signals.
 * A score is not an order. Nothing here can send one. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("scores-desk");
  if (!root) return;
  const { el, words, day, known, number, field, facts, table, select, sourceKey, sourceLabel } = window.GigDesk;
  const state = { datasets: [], runs: [], scores: [], bars: [], modes: [], chosen: null, detail: null, busy: "", message: "", failed: false, loaded: false };
  const draft = { source: "", names: "", start: "", end: "", cutoff: "", dataset: "", mode: "momentum", momentum_lookback: "10", reversion_lookback: "5", runs: [], lookback: "20", min_ic_observations: "5" };

  const button = (label, action, className = "button secondary", id = "") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy); if (id) node.id = id;
    node.addEventListener("click", action);
    return node;
  };
  const visible = () => location.hash.slice(1) === "signals";
  async function call(body) {
    for (let attempt = 0; attempt < 8; attempt++) {
      const response = await fetch("/api/v1/workspace/scores-desk", { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify(body), cache: "no-store" });
      if (response.status === 429 && attempt < 7) { await response.arrayBuffer(); await new Promise((resolve) => setTimeout(resolve, 120 * (attempt + 1))); continue; }
      const result = await response.json();
      if (!response.ok || result.state !== "AVAILABLE" || !result.data) throw new Error(result?.state === "UNAVAILABLE" ? "This dataset, model run or score is no longer saved." : "The request was refused. Check the dataset, the runs and the settings.");
      return result.data;
    }
  }
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; render();
  }
  async function refresh() {
    const found = await call({ operation: "list" });
    state.datasets = found.datasets; state.runs = found.runs; state.scores = found.scores; state.bars = found.bars; state.modes = found.modes; state.loaded = true;
    draft.runs = draft.runs.filter((id) => state.runs.some((row) => row.run_id === id));
    if (!state.scores.some((row) => row.signal_id === state.chosen)) { state.chosen = null; state.detail = null; }
  }
  const load = () => work("Loading scores", async () => { await refresh(); if (state.chosen) state.detail = await call({ operation: "show", signal_id: state.chosen }); });
  const choose = (signal) => work("Opening the score", async () => { state.chosen = signal; state.detail = await call({ operation: "show", signal_id: signal }); });
  const refused = (found) => { if (found.refused) throw new Error(found.refused); };
  const prepare = () => work("Saving the dataset", async () => {
    if (!draft.source) throw new Error("Choose stored bars.");
    const [source, classification, currency] = JSON.parse(draft.source);
    const names = draft.names.split(/[\s,]+/).map((name) => name.trim()).filter(Boolean);
    const found = await call({ operation: "prepare", source, classification, currency, names, start: `${draft.start}T00:00:00Z`, end: `${draft.end}T23:59:59Z`, as_of: `${draft.cutoff || draft.end}T23:59:59Z` });
    refused(found); draft.dataset = found.dataset.dataset_id; await refresh();
    return `Dataset saved with ${found.dataset.names} names and ${found.dataset.panel_rows} rows.`;
  });
  const factor = () => work("Scoring the dataset", async () => {
    if (!draft.dataset) throw new Error("Choose a saved dataset.");
    const found = await call({ operation: "factor", dataset_id: draft.dataset, mode: draft.mode, momentum_lookback: Number(draft.momentum_lookback), reversion_lookback: Number(draft.reversion_lookback) });
    refused(found); await refresh(); state.chosen = found.signal_id; state.detail = found;
    return `${found.scores.length} factor scores.`;
  });
  const ensemble = () => work("Scoring the model runs", async () => {
    if (!draft.runs.length) throw new Error("Choose at least one saved model run.");
    const found = await call({ operation: "ensemble", run_ids: draft.runs, lookback: Number(draft.lookback), min_ic_observations: Number(draft.min_ic_observations) });
    refused(found); await refresh(); state.chosen = found.signal_id; state.detail = found;
    return found.scores.length ? `${found.scores.length} blended scores.` : "The score was saved. No model had a positive prior rank correlation, so no blended score was made.";
  });
  const replay = () => work("Checking the score", async () => { state.detail = await call({ operation: "replay", signal_id: state.chosen }); return "The score reproduces from its saved evidence."; });

  const block = (heading, ...content) => { const node = el("div", "desk-block"); node.append(el("h4", null, heading), ...content); return node; };
  const drawn = (kind, data) => window.GigFigures ? window.GigFigures.draw(kind, data, {}, null).filter((node) => node.matches("figure")) : [];
  const bind = (id, label, control, key, required = true) => { const cell = field(id, label, control); control.required = required; control.value = draft[key] ?? ""; const keep = () => { draft[key] = control.value; }; control.addEventListener("input", keep); control.addEventListener("change", keep); return cell; };
  const shown = (value, digits) => known(value) ? number(value, digits) : "—";

  function creator() {
    const box = el("details", "desk-new"), form = el("form", "desk-form"); box.open = true;
    const choices = state.bars.filter((row) => row.currency === "USD").map((row) => [sourceKey(row), sourceLabel(row)]);
    const datasets = state.datasets.map((row) => [row.dataset_id, `${row.source} · ${row.names} names · ${day(row.as_of)}`]);
    const modes = (state.modes.length ? state.modes : ["momentum"]).map((mode) => [mode, words(mode)]);
    form.append(bind("scores-source", "Stored bars", select([["", choices.length ? "Choose stored bars" : "No USD bars are stored"], ...choices]), "source", false),
      bind("scores-names", "Names, 2 to 8", window.GigDesk.input("text", { maxLength: 400, autocomplete: "off" }), "names"),
      bind("scores-start", "From", window.GigDesk.input("date"), "start"), bind("scores-end", "To", window.GigDesk.input("date"), "end"),
      bind("scores-cutoff", "Known by (empty for the end date)", window.GigDesk.input("date"), "cutoff", false),
      bind("scores-dataset", "Or a saved dataset", select([["", datasets.length ? "Choose a dataset" : "No datasets are saved"], ...datasets]), "dataset", false),
      bind("scores-mode", "Factor", select(modes), "mode"),
      bind("scores-momentum", "Momentum dates", window.GigDesk.input("number", { min: 2, max: 252, step: 1 }), "momentum_lookback"),
      bind("scores-reversion", "Reversion dates", window.GigDesk.input("number", { min: 2, max: 60, step: 1 }), "reversion_lookback"));
    const save = button("Save dataset", prepare, "button secondary", "scores-prepare"), run = el("button", "button primary", "Score dataset"); run.type = "submit"; run.id = "scores-factor"; run.disabled = Boolean(state.busy);
    const row = el("div", "desk-actions"); row.append(save, run); form.append(row);
    form.addEventListener("submit", (event) => { event.preventDefault(); factor(); });
    box.append(el("summary", null, "New factor score"), form);
    if (state.runs.length) box.append(models());
    return box;
  }
  function models() {
    const group = el("fieldset", "desk-form"), list = el("div", "desk-limits");
    group.append(el("legend", null, "Or score saved model runs by prior rank correlation"));
    state.runs.forEach((item, place) => {
      const box = window.GigDesk.input("checkbox"), id = `scores-run-${place}`, cell = el("div");
      box.id = id; box.checked = draft.runs.includes(item.run_id);
      box.addEventListener("change", () => { draft.runs = box.checked ? [...draft.runs, item.run_id] : draft.runs.filter((id) => id !== item.run_id); });
      const label = el("label", null, `${words(item.model)} · ${item.source} · ${day(item.as_of)}`); label.htmlFor = id;
      cell.append(box, label); list.append(cell);
    });
    group.append(list, bind("scores-lookback", "Prior dates", window.GigDesk.input("number", { min: 2, max: 200, step: 1 }), "lookback"),
      bind("scores-observations", "Dates needed", window.GigDesk.input("number", { min: 2, max: 200, step: 1 }), "min_ic_observations"));
    const row = el("div", "desk-actions"); row.append(button("Score model runs", ensemble, "button secondary", "scores-ensemble")); group.append(row);
    return group;
  }
  function saved() {
    const wrap = table("Saved scores", ["Score", "Kind", "Names", "State"], state.scores.map((row) => ["", row.kind === "factor" ? words(row.mode || "factor") : "Model runs", number(row.instruments), words(row.scoring_state)]));
    wrap.querySelectorAll("tbody tr").forEach((line, place) => {
      const item = state.scores[place], node = button(item.source, () => choose(item.signal_id), "desk-open"); node.setAttribute("aria-pressed", String(item.signal_id === state.chosen));
      line.className = item.signal_id === state.chosen ? "desk-chosen" : "";
      line.children[0].append(node, el("p", "desk-factors", day(item.as_of)));
    });
    return wrap;
  }
  function detail() {
    const box = el("section", "desk-detail"), data = state.detail; box.setAttribute("aria-label", "Selected score");
    if (!state.chosen || !data) { box.append(el("p", "desk-note", "Open a score to see its ranks.")); return box; }
    const title = data.kind === "factor" ? `${words(data.mode || "factor")} · ${data.source}` : `Model runs · ${data.source}`;
    box.append(el("h3", null, title), el("div", "desk-actions"));
    box.lastChild.append(button("Check the score", replay, "button secondary", "scores-replay"));
    box.append(el("p", "desk-verdict-line", data.scores.length ? `${data.scores.length} research scores. Nothing here is approved to trade.` : "No blended score was made. A model with a nonpositive prior rank correlation gets no weight."));
    if (data.scores.length) box.append(...drawn("scores-desk-ranks", data));
    if (data.models.length) box.append(block("Models", table("Model rank correlation", ["Model", "Mean rank correlation", "Information ratio", "Dates", "Weight"], data.models.map((row) => [words(row.model), shown(row.mean_ic, 3), shown(row.ic_ir, 2), number(row.observations), shown(row.weight, 3)]))));
    if (data.scores.length) box.append(block("Scores", table("Research scores", ["Name", "Score"], data.scores.map((row) => [row.instrument, number(row.score, 3)]))));
    return box;
  }
  function render() {
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "", head = el("div", "panel-header"), title = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "Scores desk"); heading.id = "scores-desk-title";
    title.append(el("p", "panel-kicker", "RANK, CORRELATE, SCORE"), heading); tools.append(button("Refresh", load, "button secondary", "scores-refresh")); head.append(title, tools);
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const body = el("div", "desk-body"); if (state.scores.length) body.append(saved(), detail()); else body.append(el("p", "desk-note", state.loaded ? "No scores are saved yet." : ""));
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, facts([["Scores", state.loaded ? state.scores.length : "—"], ["Datasets", state.loaded ? state.datasets.length : "—"], ["Model runs", state.loaded ? state.runs.length : "—"]], "desk-counts"), creator(), status, body,
      el("p", "desk-note", "A factor score ranks the saved dataset. A model score uses only rank correlation known before the decision. Neither score is an approved trade, and no order is sent."));
    if (held && $(held)) $(held).focus({ preventScroll: true });
  }
  window.addEventListener("hashchange", () => { render(); if (visible()) load(); });
  render();
  if (visible()) load();
})();
