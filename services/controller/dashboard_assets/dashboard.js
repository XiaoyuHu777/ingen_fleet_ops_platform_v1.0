"use strict";

const $ = (id) => document.getElementById(id);
const activeStates = new Set(["pending", "running", "paused", "rolling_back"]);
const actionStates = {
  pause: new Set(["pending", "running"]),
  resume: new Set(["paused"]),
  abort: new Set(["pending", "running", "paused"]),
};
const number = new Intl.NumberFormat("en-US", {maximumFractionDigits: 2});
const percent = new Intl.NumberFormat("en-US", {style: "percent", maximumFractionDigits: 2});
let token = "";
let selected = null;
let refreshId = 0;
let timer = null;
let action = null;
let createKey = null;

function element(tag, className = "", value = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.textContent = value;
  return node;
}

function text(value) {
  const label = String(value ?? "").replaceAll("_", " ");
  return label ? label[0].toUpperCase() + label.slice(1) : "";
}

function count(value) {
  return Number.isFinite(value) ? number.format(value) : "—";
}

function percentage(value) {
  return Number.isFinite(value) ? percent.format(value) : "—";
}

function short(value) {
  return value ? value.slice(0, 8) : "";
}

function badge(node, status) {
  node.className = `badge badge-${String(status).replaceAll("_", "-")}`;
  node.textContent = text(status);
}

function showNote(node, message) {
  if (node.textContent !== (message ?? "")) node.textContent = message ?? "";
  node.hidden = !message;
}

function errorNote(message) {
  showNote($("message"), message);
}

function connected(value) {
  $("console").hidden = !value;
  $("signed-out").hidden = value;
  $("open-create").hidden = !value;
  $("connect-form").hidden = value;
  $("session").hidden = !value;
}

function connectionStatus(delayed) {
  $("connection").classList.toggle("stale", delayed);
  const status = delayed ? "Refresh delayed" : "Connected";
  if ($("connection-text").textContent !== status) $("connection-text").textContent = status;
}

function disconnect(message = "") {
  token = "";
  selected = null;
  refreshId += 1;
  clearTimeout(timer);
  connected(false);
  $("detail").hidden = true;
  $("rollout-list").replaceChildren();
  for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
  errorNote(message);
  $("operator-key").focus();
}

async function request(path, body, replayKey) {
  const headers = {Authorization: `Bearer ${token}`};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (replayKey) headers["Idempotency-Key"] = replayKey;
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers,
    credentials: "omit",
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(5000),
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(payload.error?.message || `Controller returned HTTP ${response.status}.`);
    error.status = response.status;
    throw error;
  }
  return payload;
}

function listRollouts(items) {
  const list = $("rollout-list");
  const active = items.filter((item) => activeStates.has(item.status));
  $("active-count").textContent = `${active.length} active`;
  $("no-rollouts").hidden = items.length > 0;
  const ordered = [...active, ...items.filter((item) => !activeStates.has(item.status))];
  const buttons = new Map([...list.children].map((button) => [button.dataset.id, button]));
  for (const [position, rollout] of ordered.entries()) {
    let button = buttons.get(rollout.id);
    if (!button) {
      button = element("button", "rollout-item");
      button.type = "button";
      button.dataset.id = rollout.id;
      button.title = rollout.id;
      button.append(element("span", "rollout-item-id"), element("span"), element("span", "rollout-item-meta"));
      button.addEventListener("click", () => {
        if (selected === rollout.id) return;
        selected = rollout.id;
        $("detail").hidden = true;
        void refresh();
      });
    }
    buttons.delete(rollout.id);
    button.setAttribute("aria-pressed", String(rollout.id === selected));
    button.children[0].textContent = `Rollout ${short(rollout.id)}`;
    badge(button.children[1], rollout.status);
    button.children[2].textContent = rollout.stage_percent == null ? "Awaiting stage" : `${rollout.stage_percent}% stage`;
    if (list.children[position] !== button) list.insertBefore(button, list.children[position] ?? null);
  }
  for (const button of buttons.values()) button.remove();
}

function renderStages(rollout) {
  const robots = rollout.robots ?? [];
  const updated = robots.filter((robot) => robot.observed_digest === rollout.target_digest).length;
  const elapsed = (Date.parse(rollout.rollback_completed_at) - Date.parse(rollout.breach_at)) / 1000;
  $("stage-overview").textContent = Number.isFinite(elapsed)
    ? `${count(elapsed)} s from ${rollout.status === "aborted" ? "abort" : "breach"} to restore`
    : `${updated} / ${robots.length} robots reporting target`;
  const stages = (rollout.stages ?? []).map((stage) => {
    const current = rollout.stage_percent === stage.percent && activeStates.has(rollout.status);
    const row = element("li", `stage${current ? " current" : stage.completed_at ? " finished" : ""}`);
    if (current) row.setAttribute("aria-current", "step");
    const state = stage.result || (stage.bake_started_at ? `Baking · ${count(stage.bake_seconds)} s` :
      stage.started_at ? "In progress" : "Queued");
    const robots = stage.target_count === 1 ? "robot" : "robots";
    row.append(
      element("span", "stage-name", `${stage.percent}%`),
      element("span", "stage-meta", `${count(stage.target_count)} target ${robots}`),
      element("span", "stage-meta", text(state)),
    );
    return row;
  });
  $("stages").replaceChildren(...stages);
}

function renderHealth(health) {
  const updated = health?.updated ?? {};
  const control = health?.control ?? {};
  const violations = health?.violations ?? [];
  const waiting = health?.waiting ?? [];
  badge($("health-status"), violations.length ? "breach" : waiting.length ? "waiting" : "");
  $("health-status").hidden = !violations.length && !waiting.length;
  const source = {live: "Not-yet-updated robots", pre_rollout: "Pre-rollout baseline"}[health?.control_source];
  showNote($("health-source"), source ? `Control source · ${source}` : "");
  showNote($("health-message"), violations.length ? violations.join(" · ") :
    (waiting.length ? `Waiting for sufficient heartbeat data (${waiting.length} checks open).` : ""));
  const metrics = [
    ["Robots", "robots", count],
    ["Samples", "samples", count],
    ["p95 latency (ms)", "p95_latency_ms", count],
    ["Errors / heartbeat", "error_rate", count],
    ["Detection rate", "detection_rate", percentage],
    ["Smoke-test failures", "smoke_failures", count],
    ["Missing heartbeats", "missing_heartbeats", count],
  ];
  const rows = metrics.map(([label, metric, format]) => {
    const row = element("tr");
    const heading = element("th", "", label);
    heading.scope = "row";
    row.append(heading, element("td", "", format(updated[metric])), element("td", "", format(control[metric])));
    return row;
  });
  $("health-rows").replaceChildren(...rows);
}

function renderVersions(rollout) {
  const versions = rollout.versions ?? [];
  const total = versions.reduce((sum, row) => sum + row.robots, 0);
  $("version-scope").textContent = `${total} fleet robots`;
  const rows = [...versions].sort((a, b) => b.robots - a.robots).map(({digest, robots}) => {
    const title = digest === rollout.baseline_digest ? "Baseline" : digest === rollout.target_digest ? "Target" :
      digest ? "Other artifact" : "Unassigned";
    const row = element("li", "version-entry");
    const bar = element("progress");
    bar.max = total;
    bar.value = robots;
    bar.setAttribute("aria-label", `${title}, ${robots} of ${total} robots`);
    row.append(element("span", "version-title", title), element("strong", "version-count", `${robots} / ${total}`));
    if (digest) row.append(element("code", "", digest));
    row.append(bar);
    return row;
  });
  $("version-list").replaceChildren(...(rows.length ? rows : [element("li", "empty", "No artifact observations.")]));
}

function renderAudit(events) {
  const list = $("audit-list");
  const ordered = [...events].sort((a, b) => b.id - a.id).slice(0, 8);
  const existing = [...list.querySelectorAll("details")];
  if (ordered.length && ordered.length === existing.length &&
      ordered.every((event, index) => String(event.id) === existing[index].dataset.id)) return;
  const expanded = new Set(existing.filter((item) => item.open).map((item) => item.dataset.id));
  const rows = ordered.map((event) => {
    const row = element("li", "audit-event");
    const details = element("details");
    details.dataset.id = event.id;
    details.open = expanded.has(String(event.id));
    const summary = element("summary");
    const timestamp = element("time", "audit-time", event.occurred_at.slice(11, 19));
    timestamp.dateTime = event.occurred_at;
    timestamp.title = event.occurred_at;
    summary.append(timestamp, element("span", "audit-label", text(event.event)));
    const meta = [event.stage_percent == null ? "" : `${event.stage_percent}% stage`,
      event.robot_id ? `Robot ${short(event.robot_id)}` : "", event.details?.reason].filter(Boolean).join(" · ");
    if (meta) summary.append(element("span", "audit-inline", meta));
    const snapshot = event.robot_id ? {robot_id: event.robot_id, ...event.details} : event.details;
    details.append(summary, element("pre", "", JSON.stringify(snapshot ?? {}, null, 2)));
    row.append(details);
    return row;
  });
  list.replaceChildren(...(rows.length ? rows : [element("li", "empty", "No audit events yet.")]));
}

function renderDetail(rollout, audit) {
  $("detail").hidden = false;
  $("rollout-title").textContent = `Rollout ${short(rollout.id)}`;
  $("rollout-title").title = rollout.id;
  badge($("rollout-status"), rollout.status);
  const selector = Object.entries(rollout.selector ?? {}).filter(([, value]) => value);
  $("rollout-selector").textContent = selector.length
    ? selector.map(([field, value]) => `${text(field)}: ${value}`).join(" · ") : "All eligible robots";
  $("baseline-digest").textContent = rollout.baseline_digest;
  $("target-digest").textContent = rollout.target_digest;
  showNote($("rollout-reason"), rollout.reason);
  for (const button of document.querySelectorAll("[data-action]")) {
    button.hidden = !actionStates[button.dataset.action].has(rollout.status);
  }
  renderStages(rollout);
  renderHealth(rollout.health);
  renderVersions(rollout);
  renderAudit(audit.items);
}

async function refresh() {
  if (!token) return;
  const revision = ++refreshId;
  clearTimeout(timer);
  try {
    const {items} = await request("/v1/rollouts");
    if (revision !== refreshId) return;
    if (!items.some((rollout) => rollout.id === selected)) {
      selected = (items.find((rollout) => activeStates.has(rollout.status)) ?? items[0])?.id ?? null;
    }
    listRollouts(items);
    if (selected) {
      const path = `/v1/rollouts/${encodeURIComponent(selected)}`;
      const [rollout, audit] = await Promise.all([request(path), request(`${path}/audit?include_observations=false&recent=true&limit=12`)]);
      if (revision !== refreshId) return;
      renderDetail(rollout, audit);
    } else {
      $("detail").hidden = true;
    }
    connected(true);
    connectionStatus(false);
    errorNote("");
  } catch (error) {
    if (revision !== refreshId) return;
    if (error.status === 401 || error.status === 403) {
      disconnect("Operator authorization failed. Enter a valid operator key.");
    } else {
      connectionStatus(true);
      errorNote(`Unable to refresh controller data. ${error.message}`);
    }
  } finally {
    if (token && revision === refreshId) timer = setTimeout(refresh, 2000);
  }
}

$("connect-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const submit = event.submitter ?? event.target.querySelector('button[type="submit"]');
  submit.disabled = true;
  token = $("operator-key").value.trim();
  $("operator-key").value = "";
  await refresh();
  submit.disabled = false;
  if (!$("session").hidden) $("disconnect").focus();
});
$("disconnect").addEventListener("click", () => disconnect());

$("open-create").addEventListener("click", () => {
  $("create-form").reset();
  createKey = null;
  showNote($("create-form").querySelector(".form-error"), "");
  $("create-dialog").showModal();
});
$("create-form").addEventListener("input", () => { createKey = null; });

async function submitMutation(event, path, body, replayKey) {
  event.preventDefault();
  const form = event.target;
  const submit = event.submitter ?? form.querySelector('button[type="submit"]');
  const errorNode = form.querySelector(".form-error");
  const credential = token;
  if (submit.disabled || !credential) return;
  submit.disabled = true;
  showNote(errorNode, "");
  try {
    const rollout = await request(path, body, replayKey);
    if (token !== credential) return;
    selected = rollout.id ?? selected;
    form.closest("dialog").close();
    await refresh();
  } catch (error) {
    if (token !== credential) return;
    if (error.status === 401 || error.status === 403) {
      disconnect("Operator authorization expired. Reconnect to continue.");
    } else {
      showNote(errorNode, error.message);
    }
  } finally {
    submit.disabled = false;
  }
}

$("create-form").addEventListener("submit", (event) => {
  const fields = new FormData(event.target);
  const value = (name) => String(fields.get(name)).trim();
  const selector = Object.fromEntries(["platform", "site", "cohort"].filter((field) => value(field)).map((field) => [field, value(field)]));
  createKey ??= crypto.randomUUID();
  void submitMutation(event, "/v1/rollouts", {
    baseline_digest: value("baseline_digest"),
    target_digest: value("target_digest"),
    selector,
  }, createKey);
});

for (const button of document.querySelectorAll("[data-action]")) {
  button.addEventListener("click", () => {
    action = {name: button.dataset.action, id: selected};
    $("action-form").reset();
    showNote($("action-form").querySelector(".form-error"), "");
    $("action-heading").textContent = `${text(action.name)} rollout ${short(action.id)}`;
    $("action-description").textContent = action.name === "abort"
      ? "Aborting restores the baseline for robots already assigned the target." : "The reason is recorded in the rollout audit.";
    $("action-submit").textContent = text(action.name);
    $("action-submit").className = action.name === "abort" ? "button-danger" : "button-primary";
    $("action-dialog").showModal();
  });
}

$("action-form").addEventListener("submit", (event) => {
  const reason = $("action-reason").value.trim();
  void submitMutation(event, `/v1/rollouts/${encodeURIComponent(action.id)}/${action.name}`, {reason});
});

for (const button of document.querySelectorAll("[data-close]")) {
  button.addEventListener("click", () => button.closest("dialog").close());
}
