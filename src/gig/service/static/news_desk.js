/* News desk: admit cited text, search it, extract an answer, and check a citation. Inside NLP / News.
 * A citation is a byte match, not financial truth. Nothing here can send an order. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("news-desk");
  if (!root) return;
  const { el, words, day, number, field, facts, table } = window.GigDesk;
  const state = { documents: [], result: null, verified: null, brief: null, busy: "", message: "", failed: false, loaded: false };
  const draft = { source_id: "", title: "", text: "", query: "", company: "" };

  const button = (label, action, className = "button secondary", id = "") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy); if (id) node.id = id;
    node.addEventListener("click", action);
    return node;
  };
  const visible = () => location.hash.slice(1) === "news";
  const call = (body) => window.GigDesk.call("news-desk", body, "This document is no longer saved.", "The request was refused. Check the text, the query and the company.");
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; render();
  }
  async function refresh() {
    const found = await call({ operation: "list" });
    state.documents = found.documents; state.loaded = true;
  }
  const load = () => work("Loading documents", refresh);
  const refused = (found) => { if (found.refused) throw new Error(found.refused); };
  const slug = (value) => value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 80) || "authored-note";
  const admit = () => work("Saving the document", async () => {
    if (!draft.title.trim() || !draft.text.trim()) throw new Error("Give the document a title and its text.");
    const found = await call({ operation: "admit", source_id: draft.source_id.trim() || slug(draft.title), title: draft.title.trim(), text: draft.text });
    refused(found); await refresh();
    return `Saved ${found.document.title}.`;
  });
  const reference = () => work("Admitting the Treasury document", async () => {
    const found = await call({ operation: "reference" });
    refused(found); await refresh();
    return "The permitted Treasury document is admitted.";
  });
  const search = (answer) => work(answer ? "Extracting an answer" : "Searching", async () => {
    if (!draft.query.trim()) throw new Error("Enter a search.");
    const found = await call({ operation: "search", query: draft.query.trim(), answer });
    refused(found); state.result = found; state.verified = null;
    return found.rows.length ? `${found.rows.length} cited passages.` : "No passage matched.";
  });
  const verify = (passage) => work("Checking the citation", async () => {
    const found = await call({ operation: "verify", snapshot_id: state.result.snapshot_id, passage_id: passage });
    refused(found); state.verified = found.verified;
    return found.verified.direct_text_byte_match ? "The citation matches the saved source bytes." : "The citation is bound to the saved source. Direct text matching is not claimed.";
  });
  const brief = () => work("Reading the company", async () => {
    if (!draft.company.trim()) throw new Error("Name the company.");
    if (!state.documents.length) throw new Error("Admit a document first.");
    const found = await call({ operation: "brief", company: draft.company.trim(), document_ids: state.documents.slice(0, 16).map((row) => row.document_id) });
    refused(found); state.brief = found.brief;
    return found.brief.brief_state === "AVAILABLE" ? `Brief for ${found.brief.company}.` : "No recognized statement rows were found.";
  });

  const block = (heading, ...content) => { const node = el("div", "desk-block"); node.append(el("h4", null, heading), ...content); return node; };
  const bind = (id, label, control, key, required = true) => { const cell = field(id, label, control); control.required = required; control.value = draft[key] ?? ""; const keep = () => { draft[key] = control.value; }; control.addEventListener("input", keep); control.addEventListener("change", keep); return cell; };
  const textArea = (id, label, key) => {
    const node = el("textarea"); node.id = id; node.rows = 6; node.maxLength = 32000; node.value = draft[key];
    node.addEventListener("input", () => { draft[key] = node.value; });
    const cell = el("div", "desk-lines"), text = el("label", null, label); text.htmlFor = id; cell.append(text, node); return cell;
  };

  function creator() {
    const box = el("details", "desk-new"), form = el("form", "desk-form"); box.open = true;
    form.append(bind("news-source", "Source name", window.GigDesk.input("text", { maxLength: 80, autocomplete: "off" }), "source_id", false),
      bind("news-title", "Title", window.GigDesk.input("text", { maxLength: 256, autocomplete: "off" }), "title"),
      textArea("news-text", "Authored text", "text"));
    const save = el("button", "button primary", "Save document"); save.type = "submit"; save.id = "news-admit"; save.disabled = Boolean(state.busy);
    const row = el("div", "desk-actions"); row.append(save, button("Admit Treasury document", reference, "button secondary", "news-reference")); form.append(row);
    form.addEventListener("submit", (event) => { event.preventDefault(); admit(); });
    box.append(el("summary", null, "New document"), form);
    return box;
  }
  function finder() {
    const form = el("form", "desk-form");
    form.append(bind("news-query", "Search", window.GigDesk.input("text", { maxLength: 512, autocomplete: "off" }), "query"),
      bind("news-company", "Company", window.GigDesk.input("text", { maxLength: 96, autocomplete: "off" }), "company", false));
    const row = el("div", "desk-actions");
    const look = el("button", "button primary", "Search"); look.type = "submit"; look.id = "news-search"; look.disabled = Boolean(state.busy);
    row.append(look, button("Extract answer", () => search(true), "button secondary", "news-answer"), button("Company brief", brief, "button secondary", "news-brief"));
    form.append(row);
    form.addEventListener("submit", (event) => { event.preventDefault(); search(false); });
    return form;
  }
  function documents() {
    return table("Documents", ["Document", "Known", "Passages", "Class"], state.documents.map((row) => [row.title, day(row.known_at), number(row.passages), words(row.classification)]));
  }
  function results() {
    const box = el("section", "desk-detail"); box.setAttribute("aria-label", "Search results");
    if (!state.result) { box.append(el("p", "desk-note", state.loaded ? "Search the admitted documents." : "")); return box; }
    if (state.result.answer) box.append(el("p", "desk-verdict-line", state.result.answer));
    const wrap = table("Cited passages", ["Passage", "Score", "Check"], state.result.rows.map((row) => [row.text, number(row.score, 3), ""]));
    wrap.querySelectorAll("tbody tr").forEach((line, place) => {
      const item = state.result.rows[place];
      line.children[2].append(button("Check citation", () => verify(item.passage_id), "desk-open", place === 0 ? "news-verify" : ""));
    });
    box.append(wrap);
    if (state.verified) box.append(el("p", "desk-note", `${state.verified.source_excerpt} · truth ${words(state.verified.content_truth_state)}`));
    return box;
  }
  function company() {
    if (!state.brief) return el("p", "desk-note", "");
    const blocks = el("div", "desk-blocks");
    blocks.append(block("Company brief", el("p", "desk-verdict-line", `${state.brief.company}. ${state.brief.label_found ? "The name appears in the documents." : "The name was not found in the documents."}`),
      table("Latest statement rows", ["Item", "Period", "Value"], state.brief.history.map((row) => [words(row.metric), row.period, row.value]))));
    if (state.brief.flags.length) blocks.append(block("Flags", el("p", "desk-note", state.brief.flags.map(words).join(". "))));
    if (state.brief.questions.length) blocks.append(block("Open questions", el("p", "desk-note", state.brief.questions.join(". "))));
    return blocks;
  }
  function render() {
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "", head = el("div", "panel-header"), title = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "News desk"); heading.id = "news-desk-title";
    title.append(el("p", "panel-kicker", "ADMIT, SEARCH, CITE"), heading); tools.append(button("Refresh", load, "button secondary", "news-refresh")); head.append(title, tools);
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const body = el("div", "desk-body");
    if (state.documents.length) body.append(documents(), results()); else body.append(el("p", "desk-note", state.loaded ? "No documents are admitted yet." : ""));
    body.append(company());
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, facts([["Documents", state.loaded ? state.documents.length : "—"], ["Passages", state.result ? state.result.rows.length : "—"]], "desk-counts"), creator(), finder(), status, body,
      el("p", "desk-note", "A search returns cited passages. An answer is one of those passages, not a generated summary. Checking a citation confirms the saved bytes. It does not confirm that the text is true. No order is sent."));
    if (held && $(held)) $(held).focus({ preventScroll: true });
  }
  window.addEventListener("hashchange", () => { render(); if (visible()) load(); });
  render();
  if (visible()) load();
})();
