/* HAAI RAG read-only administrator dashboard (RAG-06).
 *
 * Vanilla JS, no external dependencies. All dynamic values are rendered
 * through DOM textContent/createElement — never innerHTML — so document
 * names, error text and metadata are displayed as data, not markup. */

"use strict";

const HEALTH_POLL_MS = 5000;
const DOCUMENTS_POLL_MS = 15000;

let currentTab = "health";
let healthTimer = null;
let documentsTimer = null;
let lastDocuments = null;
let lastConfig = null;
let selectedDoc = null;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function fmtTime(value) {
  if (!value) return "—";
  return String(value).replace("T", " ").replace("+00:00", " UTC");
}

async function fetchJSON(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    throw new Error(`${url} -> HTTP ${response.status}`);
  }
  return response.json();
}

/* ---------------------------------------------------------------- tabs --- */

function switchTab(tab) {
  currentTab = tab;
  document.querySelectorAll(".tab").forEach((button) => {
    button.classList.toggle("active", button.dataset.tab === tab);
  });
  document.getElementById("tab-health").hidden = tab !== "health";
  document.getElementById("tab-knowledge").hidden = tab !== "knowledge";
  if (tab === "health") {
    loadHealth();
  } else {
    loadKnowledge();
  }
}

/* -------------------------------------------------------------- health --- */

function badge(text, severity) {
  return el("span", `badge ${severity}`, text);
}

const MCP_STATUS_LABELS = {
  reachable: ["reachable", "ok"],
  unresponsive: ["unresponsive", "warning"],
  unverified_responder: ["unverified responder", "warning"],
  stale: ["stale", "unknown"],
  not_probed: ["not probed", "info"],
  disabled: ["probing disabled", "info"],
};

const CHECK_STATUS_CLASSES = {
  failed: "failed",
  transitional: "info",
  deferred: "info",
  in_progress: "info",
  unverified: "unknown",
  not_verified: "not_verified",
};

function mcpStatusBadge(status) {
  const [label, severity] = MCP_STATUS_LABELS[status] || [status, "unknown"];
  return badge(label, severity);
}

function checkBadge(status) {
  return badge(status, CHECK_STATUS_CLASSES[status] || status);
}

function renderKV(grid, rows) {
  clear(grid);
  for (const [key, valueNode] of rows) {
    grid.appendChild(el("div", "k", key));
    const v = el("div", "v");
    if (valueNode === null || valueNode === undefined) {
      v.appendChild(el("span", "muted", "not recorded / not available"));
    } else if (typeof valueNode === "string") {
      v.textContent = valueNode;
    } else {
      v.appendChild(valueNode);
    }
    grid.appendChild(v);
  }
}

function renderHealth(data) {
  document.getElementById("instance-name").textContent =
    data.instance.name || "(unknown instance)";
  document.getElementById("instance-bundle").textContent =
    data.instance.bundle_dir || "";

  const overallBadge = document.getElementById("overall-badge");
  overallBadge.className = `badge ${data.overall.status}`;
  overallBadge.textContent = data.overall.status;
  document.getElementById("overall-summary").textContent = data.overall.summary;

  renderKV(document.getElementById("last-checked"), [
    ["Lock checked", fmtTime(data.overall.last_checked.lock)],
    ["Endpoint checked", fmtTime(data.overall.last_checked.mcp)],
    ["Manifest checked", fmtTime(data.overall.last_checked.manifest)],
    ["Config checked", fmtTime(data.overall.last_checked.config)],
  ]);

  const mcp = data.operational.mcp;
  const database = data.operational.database;
  const operational = document.getElementById("operational-grid");
  const modeValue = el("span");
  modeValue.appendChild(badge(data.operational.mode.mode, data.operational.mode.mode === "serving" || data.operational.mode.mode === "unlocked" ? "ok" : "info"));
  modeValue.appendChild(el("span", null, ` — ${data.operational.mode.detail}`));
  const endpointValue = el("span");
  endpointValue.appendChild(mcpStatusBadge(mcp.status));
  endpointValue.appendChild(el("span", null, ` ${mcp.configured_endpoint || "(unknown: configuration invalid)"}`));
  if (mcp.detail) endpointValue.appendChild(el("div", "muted small", mcp.detail));
  const verificationValue = el("span");
  if (mcp.status === "reachable" && mcp.instance_verified) {
    verificationValue.appendChild(badge("instance verified", "ok"));
    verificationValue.appendChild(el("span", null, " — the responding server identifies as this instance under the verified-active serving owner"));
  } else if (mcp.status === "reachable") {
    verificationValue.appendChild(badge("endpoint reachable — availability unverified", "unknown"));
    verificationValue.appendChild(el("span", null, " — the endpoint responds and identifies as this instance, but the serving owner cannot be verified"));
  } else if (mcp.status === "unverified_responder") {
    verificationValue.appendChild(badge("instance NOT verified", "warning"));
    verificationValue.appendChild(el("span", null, " — a service responds but does not identify as this instance"));
  } else if (mcp.status === "stale") {
    verificationValue.appendChild(badge("unverified (stale)", "unknown"));
  } else if (mcp.status === "failed") {
    verificationValue.appendChild(badge("observation failed", "unknown"));
  } else {
    verificationValue.appendChild(el("span", "muted", "not established (no verified live endpoint observation)"));
  }
  const dbValue = el("span");
  dbValue.appendChild(
    badge(
      database.initialized === true ? "initialized" : database.initialized === false ? "not initialized" : "unknown",
      database.initialized === true ? "ok" : database.initialized === false ? "info" : "unknown"
    )
  );
  if (database.detail) dbValue.appendChild(el("div", "muted small", database.detail));
  renderKV(operational, [
    ["Operating mode", modeValue],
    ["MCP endpoint (configured)", endpointValue],
    ["Instance availability", verificationValue],
    ["Database initialization", dbValue],
  ]);
  document.getElementById("operational-note").textContent =
    "Operating mode and availability are separate dimensions: an active serving lock is not evidence that the endpoint responds; a legitimately stopped service or verified maintenance is normal, not a fault.";

  const alertList = document.getElementById("alert-list");
  clear(alertList);
  document.getElementById("alerts-count").textContent =
    `— ${data.overall.active_alerts} active`;
  const categories = data.all_alert_categories || [];
  const ordered = [...categories].sort((a, b) => {
    const rank = (alert) => (alert.active ? 0 : 1);
    return rank(a) - rank(b) || severityRank(b.severity) - severityRank(a.severity);
  });
  for (const alert of ordered) {
    const box = el("div", `alert ${alert.active ? alert.severity : "ok"}`);
    const head = el("div", "alert-head");
    head.appendChild(el("span", "alert-id", alert.id));
    head.appendChild(badge(alert.active ? alert.severity : "no alert", alert.active ? alert.severity : "ok"));
    head.appendChild(el("span", "alert-title", alert.category));
    box.appendChild(head);
    box.appendChild(el("p", "alert-detail", alert.detail));
    if (alert.active && alert.action) {
      box.appendChild(el("p", "alert-action", alert.action));
    }
    alertList.appendChild(box);
  }

  const checksBody = document.querySelector("#checks-table tbody");
  clear(checksBody);
  for (const check of data.checks || []) {
    const row = el("tr");
    row.appendChild(el("td", null, check.name));
    const statusCell = el("td");
    statusCell.appendChild(checkBadge(check.status));
    row.appendChild(statusCell);
    row.appendChild(el("td", null, check.detail || ""));
    row.appendChild(el("td", "mono small", fmtTime(check.observed_at)));
    checksBody.appendChild(row);
  }

  renderDiagnostics(data);

  const process = data.process;
  const identity = el("span");
  if (process.identity_verified === true) {
    identity.appendChild(badge("verified", "ok"));
    identity.appendChild(el("span", null, ` (process-start ${process.process_start})`));
  } else if (process.identity_verified === false) {
    identity.appendChild(badge("not verified", "unknown"));
  } else {
    identity.appendChild(el("span", "muted", "no lock held"));
  }
  const instanceVerified = el("span");
  if (process.instance_verified === true) {
    instanceVerified.appendChild(badge("verified at endpoint", "ok"));
  } else if (process.endpoint_observed === "reachable") {
    instanceVerified.appendChild(badge("endpoint reachable — availability unverified", "unknown"));
  } else if (process.endpoint_observed === "unverified_responder" || process.endpoint_observed === "stale" || process.endpoint_observed === "failed") {
    instanceVerified.appendChild(badge("not verified", "warning"));
  } else {
    instanceVerified.appendChild(el("span", "muted", "no live endpoint observation"));
  }
  renderKV(document.getElementById("process-grid"), [
    ["Lock kind", process.kind],
    ["Command", process.command],
    ["Recorded host", process.host],
    ["PID", process.pid === null || process.pid === undefined ? null : String(process.pid)],
    ["Acquired at", fmtTime(process.started)],
    ["Owner identity", identity],
    ["Lock age", process.age_seconds === null || process.age_seconds === undefined ? null : `${Math.round(process.age_seconds)}s (context only)`],
    ["Configured endpoint", process.configured_endpoint],
    ["Endpoint observed", process.endpoint_observed],
    ["This instance at endpoint", instanceVerified],
  ]);
  document.getElementById("process-note").textContent =
    process.endpoint_note || "";

  document.getElementById("generated-at").textContent =
    `Last rendered: ${fmtTime(data.generated_at)}`;
}

function severityRank(severity) {
  return { critical: 4, warning: 3, info: 2, ok: 1, unknown: 0 }[severity] || 0;
}

function renderDiagnostics(data) {
  const card = document.getElementById("diagnostics-card");
  const body = document.getElementById("diagnostics-body");
  const diagnostics = (data.diagnostics && data.diagnostics.recent_failures) || [];
  const monitoring = data.diagnostics || {};
  clear(body);
  const hasContent = diagnostics.length > 0 || monitoring.monitoring_active === false;
  card.hidden = !hasContent;
  if (!hasContent) return;
  const status = el("p", null);
  status.appendChild(
    badge(
      monitoring.monitoring_active ? "monitoring active" : "monitoring not running",
      monitoring.monitoring_active ? "ok" : "failed"
    )
  );
  if (monitoring.last_cycle_at) {
    status.appendChild(el("span", null, ` — last observation cycle ${fmtTime(monitoring.last_cycle_at)}`));
  }
  body.appendChild(status);
  if (!diagnostics.length) return;
  const list = el("ul", "pending-list");
  for (const failure of diagnostics) {
    const item = el("li", null, `${fmtTime(failure.at)} [${failure.section}] ${failure.error}`);
    list.appendChild(item);
  }
  body.appendChild(list);
}

async function loadHealth() {
  try {
    const data = await fetchJSON("/api/health");
    renderHealth(data);
  } catch (error) {
    document.getElementById("overall-summary").textContent =
      `observation unavailable: ${error}`;
  }
}

/* ----------------------------------------------------------- knowledge --- */

function renderDocuments(data) {
  const manifest = data.manifest || {};
  document.getElementById("stat-docs").textContent =
    manifest.documents === null || manifest.documents === undefined ? "—" : manifest.documents;
  document.getElementById("stat-chunks").textContent =
    manifest.chunks === null || manifest.chunks === undefined ? "—" : manifest.chunks;
  document.getElementById("stat-updated").textContent = fmtTime(manifest.updated_at);

  const inventory = data.inventory || {};
  const pendingBadge = document.getElementById("pending-badge");
  pendingBadge.textContent =
    inventory.status === "ok"
      ? `${(inventory.pending_added || []).length} added · ${(inventory.pending_deleted || []).length} deleted`
      : inventory.status;
  pendingBadge.className = "badge " + (inventory.status === "ok" ? "subtle" : "unknown");

  const body = document.getElementById("pending-body");
  clear(body);
  if (inventory.status !== "ok") {
    body.appendChild(el("p", null, `Inventory ${inventory.status}: ${inventory.detail || ""}`));
  } else {
    const added = inventory.pending_added || [];
    const deleted = inventory.pending_deleted || [];
    if (!added.length && !deleted.length) {
      body.appendChild(el("p", "empty", "No pending path additions or deletions."));
    } else {
      if (added.length) {
        body.appendChild(el("p", null, `Added (on disk, not indexed) — ${added.length}:`));
        const ul = el("ul", "pending-list added");
        for (const item of added) ul.appendChild(el("li", null, item));
        body.appendChild(ul);
      }
      if (deleted.length) {
        body.appendChild(el("p", null, `Deleted (still recorded in the manifest) — ${deleted.length}:`));
        const ul = el("ul", "pending-list deleted");
        for (const item of deleted) ul.appendChild(el("li", null, item));
        body.appendChild(ul);
      }
    }
    if (inventory.stale) {
      body.appendChild(el("p", "muted small", `Observation is stale: ${inventory.stale_reason}`));
    }
  }

  renderDocTable(inventory);
  renderComposition(inventory);

  const consistency = document.getElementById("consistency-body");
  clear(consistency);
  const cb = el("p");
  cb.appendChild(badge("not verified by dashboard", "not_verified"));
  consistency.appendChild(cb);
  consistency.appendChild(el("p", "note", data.consistency ? data.consistency.detail : ""));

  document.getElementById("generated-at").textContent =
    `Last rendered: ${fmtTime(data.generated_at)}`;
}

function docMatchesFilters(doc) {
  const search = document.getElementById("doc-search").value.trim().toLowerCase();
  const format = document.getElementById("doc-format").value;
  const status = document.getElementById("doc-status").value;
  if (search && !doc.relpath.toLowerCase().includes(search)) return false;
  if (format && doc.format !== format) return false;
  if (status && doc.status !== status) return false;
  return true;
}

function statusBadge(status) {
  const map = {
    indexed: ["indexed", "ok"],
    added: ["added (not indexed)", "warning"],
    deleted: ["deleted (still recorded)", "critical"],
  };
  const [label, severity] = map[status] || [status, "unknown"];
  return badge(label, severity);
}

function renderDocTable(inventory) {
  const documents = inventory.documents || [];
  const formatSelect = document.getElementById("doc-format");
  const previous = formatSelect.value;
  clear(formatSelect);
  formatSelect.appendChild(el("option", null, "all formats")).value = "";
  const formats = [...new Set(documents.map((doc) => doc.format))].sort();
  for (const format of formats) {
    const option = el("option", null, format);
    option.value = format;
    formatSelect.appendChild(option);
  }
  formatSelect.value = formats.includes(previous) ? previous : "";

  const tbody = document.querySelector("#doc-table tbody");
  clear(tbody);
  const visible = documents.filter(docMatchesFilters);
  document.getElementById("doc-count").textContent =
    `${visible.length} of ${documents.length} document path(s)`;
  if (inventory.status !== "ok") {
    tbody.appendChild(el("tr", null)).appendChild(el("td", "empty", `Inventory ${inventory.status}: ${inventory.detail || ""}`));
  } else if (!visible.length) {
    const row = el("tr");
    const cell = el("td", "empty", "No matching documents.");
    cell.colSpan = 5;
    row.appendChild(cell);
    tbody.appendChild(row);
  }
  for (const doc of visible) {
    const row = el("tr", "clickable");
    if (selectedDoc === doc.relpath) row.classList.add("selected");
    row.appendChild(el("td", "mono", doc.relpath));
    row.appendChild(el("td", null, doc.format));
    row.appendChild(el("td", null, doc.num_chunks));
    row.appendChild(el("td", "mono small", fmtTime(doc.indexed_at)));
    const statusCell = el("td");
    statusCell.appendChild(statusBadge(doc.status));
    row.appendChild(statusCell);
    row.addEventListener("click", () => {
      selectedDoc = selectedDoc === doc.relpath ? null : doc.relpath;
      renderDocDetails(documents);
      renderDocTable(inventory);
    });
    tbody.appendChild(row);
  }
  renderDocDetails(documents);
}

function renderDocDetails(documents) {
  const container = document.getElementById("doc-details");
  clear(container);
  if (!selectedDoc) return;
  const doc = documents.find((item) => item.relpath === selectedDoc);
  if (!doc) return;
  const box = el("div", "card-inner");
  box.appendChild(el("h3", null, `Manifest details — ${doc.relpath}`));
  const kv = el("div", "kv-grid");
  renderKV(kv, [
    ["Status", statusBadge(doc.status).textContent],
    ["Format", doc.format],
    ["Recorded chunks", String(doc.num_chunks)],
    ["Indexed at", fmtTime(doc.indexed_at)],
  ]);
  box.appendChild(kv);
  box.appendChild(el("h3", null, "Chunk identifiers (manifest-backed)"));
  const ids = el("div", "chunk-ids mono");
  for (const id of doc.chunk_ids) {
    ids.appendChild(el("span", null, id));
  }
  if (!doc.chunk_ids.length) ids.appendChild(el("span", "muted", "none (not in the manifest)"));
  box.appendChild(ids);
  container.appendChild(box);
}

function renderComposition(inventory) {
  const container = document.getElementById("composition-body");
  clear(container);
  const composition = inventory.composition || {};
  const entries = Object.entries(composition).sort((a, b) => b[1].chunks - a[1].chunks);
  if (!entries.length) {
    container.appendChild(el("p", "empty", "No manifest-recorded documents."));
    return;
  }
  const maxDocs = Math.max(...entries.map(([, value]) => value.documents), 1);
  const maxChunks = Math.max(...entries.map(([, value]) => value.chunks), 1);
  for (const [format, value] of entries) {
    const row = el("div", "comp-row");
    row.appendChild(el("span", "fmt", format));
    const bars = el("div", "comp-bar-wrap");
    const docsBar = el("div", "comp-bar docs");
    docsBar.style.width = `${Math.round((value.documents / maxDocs) * 100)}%`;
    const chunksBar = el("div", "comp-bar chunks");
    chunksBar.style.width = `${Math.round((value.chunks / maxChunks) * 100)}%`;
    bars.appendChild(chunksBar);
    bars.appendChild(docsBar);
    row.appendChild(bars);
    row.appendChild(el("span", "num", `${value.documents} doc`));
    row.appendChild(el("span", "num", `${value.chunks} chunks`));
    container.appendChild(row);
  }
  const legend = el("p", "muted small", "");
  legend.appendChild(document.createTextNode("bars: "));
  const docsLegend = el("span");
  docsLegend.textContent = "■ documents   ";
  docsLegend.style.color = "#2c7ea3";
  const chunksLegend = el("span");
  chunksLegend.textContent = "■ recorded chunks";
  chunksLegend.style.color = "#1b5570";
  legend.appendChild(docsLegend);
  legend.appendChild(chunksLegend);
  container.appendChild(legend);
}

function renderConfig(data) {
  const status = document.getElementById("config-status");
  clear(status);
  if (data.config && data.config.status === "invalid") {
    const box = el("p");
    box.appendChild(badge("configuration invalid", "critical"));
    box.appendChild(el("span", null, ` — ${data.config.detail}`));
    status.appendChild(box);
  } else if (data.config && data.config.status === "ok") {
    const box = el("p");
    box.appendChild(badge("configuration valid", "ok"));
    const source = data.instance.config_path
      ? `loaded from ${data.instance.config_path}`
      : "defaults (no config.yaml)";
    box.appendChild(el("span", null, ` — ${source}`));
    status.appendChild(box);
  }

  const tbody = document.querySelector("#config-table tbody");
  clear(tbody);
  for (const setting of data.settings || []) {
    const row = el("tr");
    row.appendChild(el("td", "mono", setting.key));
    row.appendChild(el("td", "mono", setting.value === null ? "null" : String(setting.value)));
    const source = el("td");
    source.appendChild(
      badge(setting.is_default ? "default" : "configured", setting.is_default ? "subtle" : "info")
    );
    if (!setting.is_default && setting.default_value !== null && setting.default_value !== undefined) {
      source.appendChild(el("div", "muted small", `default: ${setting.default_value}`));
    }
    row.appendChild(source);
    tbody.appendChild(row);
  }

  const notes = document.getElementById("config-notes");
  clear(notes);
  for (const note of data.notes || []) {
    notes.appendChild(el("p", "note", note));
  }

  const persisted = document.getElementById("persisted-indexing");
  clear(persisted);
  if (data.persisted_indexing) {
    persisted.appendChild(el("span", null, JSON.stringify(data.persisted_indexing, null, 1)));
  } else {
    persisted.appendChild(el("span", "muted", "no manifest / not initialized"));
  }
}

async function loadKnowledge() {
  try {
    const [documents, config] = await Promise.all([
      fetchJSON("/api/documents"),
      fetchJSON("/api/config"),
    ]);
    lastDocuments = documents;
    lastConfig = config;
    renderDocuments(documents);
    renderConfig(config);
  } catch (error) {
    const body = document.getElementById("pending-body");
    clear(body);
    body.appendChild(el("p", null, `observation unavailable: ${error}`));
  }
}

function reapplyFilters() {
  if (lastDocuments) {
    renderDocTable(lastDocuments.inventory || {});
  }
}

/* -------------------------------------------------------------- wiring --- */

async function refreshObservations() {
  const button = document.getElementById("refresh-btn");
  button.disabled = true;
  try {
    await fetchJSON("/api/refresh", { method: "POST" });
  } catch (error) {
    /* surfaced by the next render */
  } finally {
    button.disabled = false;
  }
  await loadHealth();
  if (currentTab === "knowledge") {
    await loadKnowledge();
  }
}

function startTimers() {
  healthTimer = window.setInterval(() => {
    if (currentTab === "health") loadHealth();
  }, HEALTH_POLL_MS);
  documentsTimer = window.setInterval(() => {
    if (currentTab === "knowledge") loadKnowledge();
  }, DOCUMENTS_POLL_MS);
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".tab").forEach((button) => {
    button.addEventListener("click", () => switchTab(button.dataset.tab));
  });
  document.getElementById("refresh-btn").addEventListener("click", refreshObservations);
  document.getElementById("doc-search").addEventListener("input", reapplyFilters);
  document.getElementById("doc-format").addEventListener("change", reapplyFilters);
  document.getElementById("doc-status").addEventListener("change", reapplyFilters);
  loadHealth();
  startTimers();
});
