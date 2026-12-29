/* Command desk: what each research desk has already saved. Inside Command Center.
 * A count is not a trading approval. Nothing here can send an order. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("command-desk");
  if (!root) return;
  const { el, number, facts, table } = window.GigDesk;
  const state = { report: null, busy: "", message: "", failed: false, loaded: false };

  const button = (label, action, className = "button secondary", id = "") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy); if (id) node.id = id;
    node.addEventListener("click", action);
    return node;
  };
  const section = () => location.hash.slice(1) || "command-center";
  const visible = () => section() === "command-center";
  const call = (body) => window.GigDesk.call("command-desk", body, "The saved research could not be read.", "The saved research could not be read.");
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; render();
  }
  const load = () => work("Reading saved research", async () => { state.report = await call({ operation: "list" }); state.loaded = true; return "Saved research read."; });

  function desks() {
    const wrap = table("Saved desks", ["Desk", "Saved", "Latest"], state.report.desks.map((row) => ["", number(row.saved), row.latest]));
    wrap.querySelectorAll("tbody tr").forEach((line, place) => {
      const item = state.report.desks[place], node = button(item.desk, () => { location.hash = item.section; }, "desk-open");
      line.children[0].append(node);
    });
    return wrap;
  }
  function render() {
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "", head = el("div", "panel-header"), title = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "Command desk"); heading.id = "command-desk-title";
    title.append(el("p", "panel-kicker", "SAVED RESEARCH, ONE PLACE"), heading); tools.append(button("Refresh", load, "button secondary", "command-refresh")); head.append(title, tools);
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const report = state.report, body = el("div", "desk-body");
    if (!report) body.append(el("p", "desk-note", state.loaded ? "The saved research is unavailable." : ""));
    else body.append(desks());
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, facts([
      ["Saved", report ? number(report.saved) : "—"],
      ["Sources", report ? number(report.sources) : "—"],
      ["Screens", report ? number(report.screens) : "—"],
      ["Broker", report ? (report.broker_connectivity_disabled ? "Disabled" : "Enabled") : "—"],
    ], "desk-counts"), status, body,
      el("p", "desk-note", "Each row is what that desk has already saved. Opening a row goes to that desk. A count is not a trading approval, broker connectivity stays disabled, and no order is sent."));
    if (held && $(held)) $(held).focus({ preventScroll: true });
  }
  window.addEventListener("hashchange", () => { render(); if (visible()) load(); });
  render();
  if (visible()) load();
})();
