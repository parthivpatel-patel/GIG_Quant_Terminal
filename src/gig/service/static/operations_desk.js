/* Operations desk: local dependencies, the broker gate, archive counts and alerts. Inside Operations.
 * A report is not service readiness. Nothing here can send an order. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("operations-desk");
  if (!root) return;
  const { el, words, number, facts, table } = window.GigDesk;
  const state = { report: null, busy: "", message: "", failed: false, loaded: false };

  const button = (label, action, className = "button secondary", id = "") => {
    const node = el("button", className, label);
    node.type = "button"; node.disabled = Boolean(state.busy); if (id) node.id = id;
    node.addEventListener("click", action);
    return node;
  };
  const visible = () => location.hash.slice(1) === "operations";
  const call = (body) => window.GigDesk.call("operations-desk", body, "The operating report could not be read.", "The operating report could not be read.");
  async function work(label, task) {
    if (state.busy) return;
    state.busy = label; state.message = `${label}…`; state.failed = false; render();
    try { state.message = await task() || ""; } catch (problem) { state.failed = true; state.message = problem instanceof Error ? problem.message : "The request failed."; }
    state.busy = ""; render();
  }
  const load = () => work("Reading operating status", async () => { state.report = await call({ operation: "list" }); state.loaded = true; return "Operating status read."; });

  function render() {
    root.classList.toggle("hidden", !visible());
    if (!visible()) return;
    const held = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "", head = el("div", "panel-header"), title = el("div"), tools = el("div", "desk-actions"), heading = el("h2", null, "Operations desk"); heading.id = "operations-desk-title";
    title.append(el("p", "panel-kicker", "DEPENDENCIES, GATE, ARCHIVE"), heading); tools.append(button("Refresh", load, "button secondary", "operations-refresh")); head.append(title, tools);
    const status = el("p", state.failed ? "desk-status desk-problem" : "desk-status", state.message); status.setAttribute("role", "status");
    const report = state.report, body = el("div", "desk-body");
    if (!report) body.append(el("p", "desk-note", state.loaded ? "The operating report is unavailable." : ""));
    else {
      const alerts = el("section", "desk-detail"); alerts.setAttribute("aria-label", "Operating alerts");
      alerts.append(el("h3", null, report.level === "ok" ? "No operating alerts" : "Operating alerts"));
      if (report.alerts.length) alerts.append(table("Alerts", ["Level", "Alert", "Detail"], report.alerts.map((row) => [words(row.level), words(row.code), row.detail])));
      else alerts.append(el("p", "desk-note", "No operating alerts."));
      body.append(table("Dependencies", ["Dependency", "Available"], report.dependencies.map((row) => [row.name, row.available ? "Yes" : "No"])), alerts);
    }
    root.setAttribute("aria-busy", String(Boolean(state.busy)));
    root.replaceChildren(head, facts([
      ["Report", report ? words(report.report_state) : "—"],
      ["Broker", report ? (report.broker_connectivity_disabled ? "Disabled" : "Enabled") : "—"],
      ["Sources", report ? number(report.sources) : "—"],
      ["Kill switch", report ? (report.kill_switch_engaged ? "Engaged" : "Clear") : "—"],
    ], "desk-counts"), status, body,
      el("p", "desk-note", report ? `${report.python} on ${report.architecture}. Data readiness is ${words(report.data_readiness)}. ${report.heartbeat}. A report being available does not mean the service is ready to trade. Broker connectivity stays disabled, and no order is sent.` : "Local diagnostics only. Broker connectivity stays disabled, and no order is sent."));
    if (held && $(held)) $(held).focus({ preventScroll: true });
  }
  window.addEventListener("hashchange", () => { render(); if (visible()) load(); });
  render();
  if (visible()) load();
})();
