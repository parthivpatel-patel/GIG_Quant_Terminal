/* What the working desks share: text-only elements, number formats, requests and the catalog of stored data. */
(() => {
  "use strict";
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  const words = (value) => typeof value === "string" ? value.replace(/_/g, " ").toLowerCase().replace(/^./, (letter) => letter.toUpperCase()) : "—";
  const day = (value) => typeof value === "string" ? value.slice(0, 10) : "—";
  const known = (value) => typeof value === "number" && Number.isFinite(value);
  const number = (value, digits = 0) => known(value) ? value.toLocaleString("en-US", { maximumFractionDigits: digits }) : "—";
  const percent = (value) => known(value) ? `${(value * 100).toFixed(2)}%` : "—";
  const stateClass = (value) => `desk-${String(value).toLowerCase().replace(/_/g, "-")}`;

  async function call(action, body, missing, refused) {
    const response = await fetch(`/api/v1/workspace/${action}`, { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify(body), cache: "no-store" });
    const result = await response.json();
    if (!response.ok || result.state !== "AVAILABLE" || !result.data) throw new Error(result?.state === "UNAVAILABLE" ? missing : refused);
    return result.data;
  }
  const catalog = () => call("stored-data", { operation: "list" }, "The local archive could not be read.", "The local archive could not be read.");
  const sourceKey = (row) => JSON.stringify([row.source, row.classification, row.currency]);
  const sourceLabel = (row) => `${row.source} · ${words(row.classification)} · ${row.currency} · ${row.names.length}${row.more_names ? "+" : ""} names`;

  const select = (options) => {
    const node = el("select");
    options.forEach(([value, label]) => { const option = el("option", null, label); option.value = value; node.append(option); });
    return node;
  };
  const input = (type, limits = {}) => { const node = el("input"); node.type = type; Object.entries(limits).forEach(([key, value]) => { node[key] = String(value); }); return node; };
  const field = (id, label, control) => { control.id = id; const cell = el("div"), text = el("label", null, label); text.htmlFor = id; cell.append(text, control); return cell; };
  const facts = (rows, className = "desk-facts") => {
    const list = el("dl", className);
    rows.forEach(([label, value]) => { const cell = el("div"); cell.append(el("dt", null, label), el("dd", null, value)); list.append(cell); });
    return list;
  };
  /* Rows of cells. The first cell of each row names it; numbers are given as strings already formatted. */
  function table(label, headings, rows) {
    const wrap = el("div", "desk-scroll"), node = el("table"), head = el("thead"), line = el("tr"), body = el("tbody");
    wrap.tabIndex = 0; wrap.setAttribute("role", "region"); wrap.setAttribute("aria-label", label);
    headings.forEach((text, place) => { const cell = el("th", place ? "number" : null, text); cell.scope = "col"; line.append(cell); });
    head.append(line);
    rows.forEach((cells) => {
      const entry = el("tr");
      cells.forEach((value, place) => { const cell = el(place ? "td" : "th", place ? "number" : null, value); if (!place) cell.scope = "row"; entry.append(cell); });
      body.append(entry);
    });
    node.append(head, body); wrap.append(node);
    return wrap;
  }

  window.GigDesk = Object.freeze({ el, words, day, known, number, percent, stateClass, call, catalog, sourceKey, sourceLabel, select, input, field, facts, table });
})();
