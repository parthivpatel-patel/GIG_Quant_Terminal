/* Markets desk: the stored bar archive, the latest close, and one name's path. Inside Markets.
 * Nothing here fetches a market or sends an order. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("markets-desk");
  if (!root) return;
  const { el, words, day, number, field, facts, table, select } = window.GigDesk;
  const state = { bars: [], universes: [], detail: null, busy: "", message: "", failed: false, loaded: false };
  const draft = { source: "", classification: "SYNTHETIC", currency: "USD", lines: "", chosen: "", instrument: "" };

  const button = (label, action, className = "button secondary", id = "") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy); if (id) node.id = id;
    node.addEventListener("click", action);
    return node;
  };
  const visible = () => location.hash.slice(1) === "markets";
  const call = (body) => window.GigDesk.call("markets-desk", body, "Those bars are no longer stored.", "The request was refused. Check the source, the dates and the closes.");
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; render();
  }
  const key = (row) => JSON.stringify([row.source, row.classification, row.currency]);
  async function refresh() {
    const found = await call({ operation: "list" });
    state.bars = found.bars; state.universes = found.universes; state.loaded = true;
    if (draft.chosen && !state.bars.some((row) => key(row) === draft.chosen)) { draft.chosen = ""; state.detail = null; }
  }
  const load = () => work("Loading the archive", async () => { await refresh(); if (draft.chosen) await open(false); });
  const refused = (found) => { if (found.refused) throw new Error(found.refused); };
  async function open(announce) {
    if (!draft.chosen) throw new Error("Choose a stored source.");
    const [source, classification, currency] = JSON.parse(draft.chosen);
    const body = { operation: "show", source, classification, currency };
    if (draft.instrument) body.instrument = draft.instrument;
    const found = await call(body);
    refused(found); state.detail = found; draft.instrument = found.instrument || "";
    return announce ? `${found.quotes.length} names with a stored close.` : "";
  }
  const show = () => work("Reading the source", () => open(true));
  const admit = () => work("Saving the bars", async () => {
    if (!draft.source.trim() || !draft.lines.trim()) throw new Error("Give a source and at least one bar.");
    const found = await call({ operation: "admit", source: draft.source.trim(), classification: draft.classification, currency: draft.currency.trim().toUpperCase(), lines: draft.lines });
    refused(found); await refresh();
    draft.chosen = JSON.stringify([draft.source.trim(), draft.classification, draft.currency.trim().toUpperCase()]);
    await open(false);
    return `${found.saved} bars saved.`;
  });

  const block = (heading, ...content) => { const node = el("div", "desk-block"); node.append(el("h4", null, heading), ...content); return node; };
  const drawn = (kind, data) => window.GigFigures ? window.GigFigures.draw(kind, data, {}, null).filter((node) => node.matches("figure")) : [];
  const bind = (id, label, control, name, required = true) => { const cell = field(id, label, control); control.required = required; control.value = draft[name] ?? ""; const keep = () => { draft[name] = control.value; }; control.addEventListener("input", keep); control.addEventListener("change", keep); return cell; };

  function creator() {
    const box = el("details", "desk-new"), form = el("form", "desk-form"); box.open = true;
    const lines = el("textarea"); lines.id = "markets-lines"; lines.rows = 5; lines.value = draft.lines;
    lines.addEventListener("input", () => { draft.lines = lines.value; });
    const cell = el("div", "desk-lines"), label = el("label", null, "Bars, one name, date and close per line"); label.htmlFor = "markets-lines"; cell.append(label, lines);
    form.append(bind("markets-source", "Source", window.GigDesk.input("text", { maxLength: 128, autocomplete: "off" }), "source"),
      bind("markets-class", "Data class", select([["SYNTHETIC", "Synthetic"], ["HISTORICAL", "Historical"], ["DELAYED", "Delayed"], ["SNAPSHOT", "Snapshot"], ["REAL_TIME", "Real time"]]), "classification"),
      bind("markets-currency", "Currency", window.GigDesk.input("text", { maxLength: 3, autocomplete: "off" }), "currency"), cell);
    const save = el("button", "button primary", "Save bars"); save.type = "submit"; save.id = "markets-admit"; save.disabled = Boolean(state.busy);
    const row = el("div", "desk-actions"); row.append(save); form.append(row);
    form.addEventListener("submit", (event) => { event.preventDefault(); admit(); });
    box.append(el("summary", null, "New bars"), form);
    return box;
  }
  function sources() {
    const choices = state.bars.map((row) => [key(row), `${row.source} · ${words(row.classification)} · ${row.currency} · ${row.names} names`]);
    const form = el("form", "desk-form");
    const picker = select([["", choices.length ? "Choose a source" : "No bars are stored"], ...choices]);
    form.append(bind("markets-chosen", "Stored source", picker, "chosen", false));
    const names = state.detail ? state.detail.quotes.map((row) => [row.instrument, row.instrument]) : [];
    form.append(bind("markets-instrument", "Name", select([["", names.length ? "First name" : "Open a source first"], ...names]), "instrument", false));
    const row = el("div", "desk-actions");
    const look = el("button", "button primary", "Open source"); look.type = "submit"; look.id = "markets-show"; look.disabled = Boolean(state.busy);
    row.append(look); form.append(row);
    form.addEventListener("submit", (event) => { event.preventDefault(); show(); });
    return form;
  }
  function archive() {
    return table("Stored sources", ["Source", "Class", "Currency", "Names", "Rows", "Last"], state.bars.map((row) => [row.source, words(row.classification), row.currency, number(row.names), number(row.rows), day(row.last)]));
  }
  function detail() {
    const box = el("section", "desk-detail"), data = state.detail; box.setAttribute("aria-label", "Selected source");
    if (!data) { box.append(el("p", "desk-note", state.loaded ? "Open a source to see its latest closes." : "")); return box; }
    box.append(el("h3", null, `${data.source} · ${data.instrument || "No name"}`));
    if (data.path.length) box.append(...drawn("markets-desk-close", data));
    box.append(block("Latest closes", table("Latest closes", ["Name", "Date", "Close", "Volume"], data.quotes.map((row) => [row.instrument, row.date, number(row.close, 4), number(row.volume)]))));
    return box;
  }
  function render() {
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "", head = el("div", "panel-header"), title = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "Markets desk"); heading.id = "markets-desk-title";
    title.append(el("p", "panel-kicker", "ARCHIVE, CLOSE, PATH"), heading); tools.append(button("Refresh", load, "button secondary", "markets-refresh")); head.append(title, tools);
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const body = el("div", "desk-body");
    if (state.bars.length) body.append(archive(), detail()); else body.append(el("p", "desk-note", state.loaded ? "No bars are stored yet." : ""));
    if (state.universes.length) body.append(block("Universes", table("Universes", ["Universe", "Members", "Revisions"], state.universes.map((row) => [row.universe_id, number((row.members || []).length), number(row.revisions)]))));
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, facts([["Sources", state.loaded ? state.bars.length : "—"], ["Universes", state.loaded ? state.universes.length : "—"]], "desk-counts"), creator(), sources(), status, body,
      el("p", "desk-note", "A close is the newest raw bar known now. Saving bars stores them in the local archive. Nothing is fetched, and no order is sent."));
    if (held && $(held)) $(held).focus({ preventScroll: true });
  }
  window.addEventListener("hashchange", () => { render(); if (visible()) load(); });
  render();
  if (visible()) load();
})();
