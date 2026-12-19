// The organizer's desk. Shows decisions made by the server; decides nothing itself.
import { intentKey, requestKey } from "/static/request-key.js";
import { begin, invalidate, isCurrent } from "/static/desk-state.js";

const hash = new URLSearchParams(location.hash.slice(1));
if (hash.get("k")) { sessionStorage.setItem("wd-key", hash.get("k")); }
if (hash.get("event")) { sessionStorage.setItem("wd-event", hash.get("event")); }
if (location.hash) { history.replaceState(null, "", location.pathname); }
const KEY = sessionStorage.getItem("wd-key") || "";
const $ = (id) => document.getElementById(id);
const hhmm = (iso) => iso.slice(11, 16);
const newKey = () => requestKey();

let eventId = sessionStorage.getItem("wd-event");
let state = null;
let currentPreview = null;
let currentDiffHash = null;
let lastClosureRequest = null;
let overrideText = "";
const explicitDemands = new Map();
const publishKeys = new Map();
let publishBusy = false;
let stateAbort = null;
let previewAbort = null;
let failures = 0;

async function api(method, path, body, signal) {
  let res;
  try {
    res = await fetch(path, {
      method, cache: "no-store", signal,
      headers: { "Content-Type": "application/json", "X-Operator-Key": KEY },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (err) {
    if (err && err.name === "AbortError") { return { status: -1, data: {}, aborted: true }; }
    return { status: 0, data: { error: "Not confirmed · check the connection and retry." } };
  }
  const raw = await res.text();
  if (!raw) { return { status: res.status, data: {} }; }
  try {
    return { status: res.status, data: JSON.parse(raw) };
  } catch (err) {
    return { status: res.status, data: { error: `Unexpected response from server (${res.status}).` } };
  }
}

function showLink(url, text) {
  $("preview").hidden = false;
  const a = document.createElement("a");
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener";
  a.textContent = text;
  const p = document.createElement("p");
  p.append("The browser blocked the new window. Open it here: ", a);
  $("links").replaceChildren(p);
}

function openOrLink(url, label) {
  const win = window.open(url, "_blank");
  if (!win) {
    showLink(url, label);
    return false;
  }
  return true;
}

function invalidatePreview(reason = "edit") {
  invalidate(reason);
  if (previewAbort) { previewAbort.abort(); previewAbort = null; }
  currentPreview = null;
  currentDiffHash = null;
  $("publish").hidden = true;
  $("publish").disabled = false;
  $("reimport-ack").checked = false;
  $("reimport-ack-wrap").hidden = true;
}

function syncPublishButton() {
  if (!currentPreview || publishBusy) {
    $("publish").hidden = !currentPreview;
    $("publish").disabled = publishBusy;
    return;
  }
  const o = currentPreview.outcome;
  const publishable = ["plan_minimal", "plan_unproven", "manual", "restore"].includes(o.kind);
  const needsAck = Boolean(currentDiffHash && currentPreview.diff && currentPreview.diff.length);
  $("publish").hidden = !publishable || (needsAck && !$("reimport-ack").checked);
  $("publish").disabled = false;
}

// ---------------------------------------------------------------- words (spec §2 wording table)

function screenWords(s) {
  switch (s.kind) {
    case "current": return ["ok", "● Up to date"];
    case "quiet": return ["wait", `○ Quiet · last report ${Math.max(1, Math.round(s.age_s || 0))}s ago · not counted`];
    case "behind": return ["bad", `✗ Screen hasn't updated (last: update ${s.last_update})`];
    case "no_contact": return ["bad", `✗ No contact for ${Math.max(1, Math.round(s.age_s / 60))} min`];
    case "unknown_since_restart":
    case "waiting": return ["wait", "○ Waiting to hear from this screen"];
    case "unassigned": return ["wait", "No screen paired"];
    default: return ["wait", s.kind];
  }
}

const OUTCOME_WORDS = {
  plan_minimal: "Fewest moves (proven)",
  plan_unproven: "A valid plan (fewest moves not proven)",
  no_plan_within_k: "No plan within the move limit",
  impossible: "Impossible (proven)",
  inconclusive: "The search ran out of time",
  needs_decision: "Needs your decision",
  needs_confirmation: "Seat warning: confirm to publish",
  needs_seats: "Enter missing seats",
  unchanged: "No changes",
  manual: "Ready to publish",
  restore: "Restore an earlier update",
};

// ---------------------------------------------------------------- rendering

function renderState() {
  $("event-name").textContent = state.name || "Event";
  $("event-mode").textContent = state.mode || "";
  $("go-live").hidden = state.mode !== "rehearsal";
  $("scenario").textContent = state.labels.scenario;
  $("clock").textContent = state.replay_now ? `REPLAY ${hhmm(state.event_time)}` : `LIVE ${hhmm(state.event_time)}`;
  $("advance").hidden = !state.replay_now;
  $("doors").replaceChildren(...state.doors.map((d) => {
    const tr = document.createElement("tr");
    const room = document.createElement("th");
    room.scope = "row";
    room.textContent = d.label === d.door ? d.door : `${d.door} (${d.label})`;
    const here = document.createElement("td");
    here.textContent = d.here.length ? d.here.map((x) => `${x.title} · ${hhmm(x.start)}`).join("; ") : "—";
    const [cls, words] = screenWords(d.screen);
    const screen = document.createElement("td");
    screen.className = `screen ${cls}`;
    screen.textContent = words;
    const paper = document.createElement("td");
    if (d.paper.stale.length) {
      paper.className = "paper stale";
      paper.textContent = `⚠ OLD SHEET STILL UP · ${d.paper.stale.join(", ")} · remove it`;
    } else if (d.affected && d.covered) {
      paper.className = "paper done";
      paper.textContent = "Done";
    } else if (d.paper.kind === "current") {
      paper.textContent = `Sheet up (${d.paper.posted.join(", ")})`;
    } else {
      paper.textContent = "—";
    }
    if (d.screen_off_confirmed) { screen.textContent += " · covered/off"; }
    if (d.screen.source === "wall") { screen.textContent += " · desk wall tile, not a real screen"; }
    const act = document.createElement("td");
    const print = document.createElement("button");
    print.type = "button";
    print.textContent = "Print sheet";
    print.addEventListener("click", () => printSheet(d.door));
    if (d.has_screen === false) { screen.textContent = "No screen (paper only)"; screen.className = "screen wait"; }
    const off = document.createElement("button");
    off.type = "button";
    off.textContent = "Screen covered/off";
    off.addEventListener("click", async () => {
      const res = await api("POST", `/api/events/${encodeURIComponent(eventId)}/screen-off`, { door: d.door });
      if (res.status !== 200) { showError(res.data.error || "Could not record screen off."); }
      refresh();
    });
    act.append(print, " ", off);
    tr.append(room, here, screen, paper, act);
    return tr;
  }));
  const last = state.history[state.history.length - 1];
  $("happening").textContent = state.head === 1 ? "Nothing has changed yet." : `Update ${last.update}: ${last.reason}`;
  $("incident").textContent = state.head === 1 ? "" : (state.closed ? "All doors done" : "Not done yet");
  $("incident").className = state.closed ? "incident done" : "incident open";
  const site = state.static_site;
  $("site-status").textContent = !site ? "" : site.out_of_date
    ? `Website copy is out of date (last generated: update ${site.last_generated}). Publish it again and upload it.`
    : `Website copy is current (update ${site.last_generated}).`;
  $("site-status").className = site && site.out_of_date ? "site-status stale" : "site-status";
  $("todo").replaceChildren(...state.actions.map((a) => { const li = document.createElement("li"); li.textContent = a; return li; }));
  if (!$("lose-room").options.length) {
    $("lose-room").replaceChildren(...state.doors.map((d) => new Option(d.door, d.door)));
  }
  const go = state.sessions.find((x) => x.title === "The state of Go");
  $("try").hidden = !go;
  if (go && !$("try-title").textContent) {
    $("try-title").textContent = go.title;
    $("try-demand").value = go.demand || 340;
    $("try-slider").value = go.demand || 340;
  }
}

function renderDemands(p) {
  const affected = p.affected || [];
  $("demand-form").hidden = affected.length === 0 || !lastClosureRequest;
  $("demand-fields").replaceChildren(...affected.map((a) => {
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = "number"; input.min = "1"; input.dataset.guid = a.guid;
    const shown = explicitDemands.has(a.guid) ? explicitDemands.get(a.guid) : (a.demand ?? "");
    input.value = shown;
    input.addEventListener("input", () => {
      if (input.value) { explicitDemands.set(a.guid, Number(input.value)); } else { explicitDemands.delete(a.guid); }
      invalidatePreview("edit");
    });
    const kind = explicitDemands.has(a.guid) ? "given" : a.demand_kind;
    label.append(`${a.title} `, input, ` seats (${kind})`);
    return label;
  }));
}

$("demand-form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (!lastClosureRequest) { return; }
  preview(lastClosureRequest.closures, Object.fromEntries(explicitDemands), lastClosureRequest.reopen,
          overrideText || null);
});

function renderPreview(p, diffHash = null) {
  currentPreview = p;
  currentDiffHash = diffHash;
  renderDemands(p);
  const o = p.outcome;
  $("preview").hidden = false;
  $("preview-kind").textContent = OUTCOME_WORDS[o.kind] || o.kind;
  $("preview-moves").replaceChildren(...o.moves.map((m) => {
    const li = document.createElement("li");
    const s = state.sessions.find((x) => x.guid === m.guid);
    li.textContent = `${s ? s.title : m.guid}: ${m.from_room} → ${m.to_room}`;
    return li;
  }));
  $("preview-why").replaceChildren(...o.explanation.map((line) => {
    const li = document.createElement("li");
    li.textContent = line;
    return li;
  }));
  renderDecision(o);
  const needsAck = Boolean(diffHash && p.diff && p.diff.length);
  $("reimport-ack-wrap").hidden = !needsAck;
  $("reimport-ack").checked = false;
  $("confirm-wrap").hidden = o.kind !== "needs_confirmation";
  $("publish-result").textContent = "";
  syncPublishButton();
}

function renderDecision(o) {
  $("decision").hidden = o.kind !== "needs_decision";
  $("decision-talks").replaceChildren(...(o.needs_decision || []).map((guid) => {
    const s = state.sessions.find((x) => x.guid === guid);
    const li = document.createElement("li");
    li.textContent = `${s ? s.title : guid} `;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = s && s.status === "held" ? "On hold" : "Put on hold";
    btn.disabled = Boolean(s && s.status === "held");
    btn.addEventListener("click", () => holdOrRelease("hold", guid));
    li.append(btn);
    return li;
  }));
}

function renderHeld() {
  const held = state.sessions.filter((x) => x.status === "held");
  $("held").hidden = held.length === 0;
  $("held-talks").replaceChildren(...held.map((x) => {
    const li = document.createElement("li");
    li.textContent = `${x.title} · ${x.room} · ${hhmm(x.start)} `;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = "Release";
    btn.addEventListener("click", () => holdOrRelease("release", x.guid));
    li.append(btn);
    return li;
  }));
}

async function holdOrRelease(action, guid) {
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/${action}`,
                                     { guid, idem_key: `${action}-${guid}-${newKey()}` });
  $("publish-result").textContent = status === 200 ? `${action === "hold" ? "On hold" : "Released"} · update ${data.revision}`
    : (data.reason || data.error || `${action} failed (${status})`);
  invalidatePreview("write");
  await refresh();
  if (action === "hold" && lastClosureRequest) {
    await preview(lastClosureRequest.closures, Object.fromEntries(explicitDemands), lastClosureRequest.reopen,
                  overrideText || null);
  }
}

$("override-reason").addEventListener("input", () => {
  overrideText = $("override-reason").value;
  invalidatePreview("edit");
});
$("override-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!lastClosureRequest) { return; }
  overrideText = $("override-reason").value;
  await preview(lastClosureRequest.closures, Object.fromEntries(explicitDemands), lastClosureRequest.reopen, overrideText);
});

// ---------------------------------------------------------------- actions

async function printSheet(door) {
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/sheets`, { door });
  if (status !== 200) { showError(data.error || `Could not create a sheet (${status})`); return; }
  try {
    const res = await fetch(data.url, { headers: { "X-Operator-Key": KEY } });
    if (!res.ok) { showError(`Could not load sheet ${data.sheet_id} (${res.status}).`); return; }
    const url = URL.createObjectURL(await res.blob());
    if (openOrLink(url, `Open sheet ${data.sheet_id}`)) {
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    }
  } catch (err) {
    showError("Could not reach the desk to load the sheet.");
  }
}

const at = (day, v) => (v ? `${day}T${v}:00${state.utc_offset}` : null);

function closureFor(room, from, to) {
  return { room, start: at(state.event_day, from), end: at(state.event_day, to) };
}

async function preview(closures, demands, reopen = [], overrideReason = null) {
  invalidatePreview("preview");
  lastClosureRequest = { closures, reopen };
  const token = begin("preview");
  previewAbort = new AbortController();
  const body = { closures, demands, reopen };
  if (overrideReason) { body.notice_override_reason = overrideReason; }
  const { status, data, aborted } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/preview`,
                                              body, previewAbort.signal);
  if (aborted || !isCurrent(token)) { return; }
  if (status === 200) { renderPreview(data); } else { showError(data.error || `Preview failed (${status})`); }
}

function showError(message) {
  currentPreview = null;
  currentDiffHash = null;
  $("preview").hidden = false;
  $("preview-kind").textContent = message;
  $("preview-moves").replaceChildren();
  $("preview-why").replaceChildren();
  $("publish").hidden = true;
}

$("lose-open").addEventListener("click", () => {
  $("lose-form").hidden = !$("lose-form").hidden;
  if (!$("lose-from").value) { $("lose-from").value = "10:30"; $("lose-to").value = "11:00"; }
  if (!$("lose-form").hidden) {
    const closed = [...new Set(state.closures.map((c) => c.room))];
    $("reopen-box").hidden = closed.length === 0;
    $("reopen").replaceChildren(...closed.map((room) => {
      const label = document.createElement("label");
      const box = document.createElement("input");
      box.type = "checkbox";
      box.value = room;
      box.addEventListener("change", () => invalidatePreview("edit"));
      label.append(box, ` ${room}`);
      return label;
    }));
    $("lose-room").focus();
  }
});

for (const id of ["lose-room", "lose-from", "lose-to"]) {
  $(id).addEventListener("input", () => invalidatePreview("edit"));
  $(id).addEventListener("change", () => invalidatePreview("edit"));
}

$("lose-form").addEventListener("submit", (e) => {
  e.preventDefault();
  explicitDemands.clear();
  overrideText = "";
  $("override-reason").value = "";
  const reopen = [...document.querySelectorAll("#reopen input:checked")].map((c) => c.value);
  preview([closureFor($("lose-room").value, $("lose-from").value, $("lose-to").value)], {}, reopen);
});

// ---------------------------------------------------------------- manual changes

function showChangeFields() {
  const kind = $("change-kind").value;
  for (const label of document.querySelectorAll("#change-form [data-for]")) {
    label.hidden = !label.dataset.for.split(" ").includes(kind);
  }
}

$("change-open").addEventListener("click", () => {
  $("change-form").hidden = !$("change-form").hidden;
  const talks = state.sessions.filter((x) => x.status !== "removed")
    .map((x) => new Option(`${hhmm(x.start)} ${x.title} (${x.room})`, x.guid));
  $("change-talk").replaceChildren(...talks.map((o) => o.cloneNode(true)));
  $("change-other").replaceChildren(...talks);
  $("change-room").replaceChildren(...state.doors.map((d) => new Option(d.door, d.door)));
  showChangeFields();
  $("change-talk").dispatchEvent(new Event("change"));
  if (!$("change-form").hidden) { $("change-kind").focus(); }
});
$("change-kind").addEventListener("change", () => { showChangeFields(); invalidatePreview("edit"); });
$("change-talk").addEventListener("change", () => {
  const talk = state.sessions.find((x) => x.guid === $("change-talk").value);
  if (!talk) { return; }
  $("change-room").value = talk.room;
  $("change-from").value = hhmm(talk.start);
  $("change-to").value = hhmm(talk.end);
  invalidatePreview("edit");
});
for (const id of ["change-other", "change-room", "change-from", "change-to", "change-title", "change-demand", "change-confirm"]) {
  $(id).addEventListener("input", () => invalidatePreview("edit"));
  $(id).addEventListener("change", () => invalidatePreview("edit"));
}

function changeBody() {
  const kind = $("change-kind").value;
  if (kind === "add") {
    return { kind, new: { title: $("change-title").value, room: $("change-room").value,
                          start: at(state.event_day, $("change-from").value),
                          end: at(state.event_day, $("change-to").value),
                          demand: $("change-demand").value ? Number($("change-demand").value) : null } };
  }
  const talk = state.sessions.find((x) => x.guid === $("change-talk").value);
  const day = talk ? talk.start.slice(0, 10) : state.event_day;
  return { kind, guid: $("change-talk").value, swap_with: $("change-other").value,
           to_room: kind === "move" ? $("change-room").value : null,
           to_start: kind === "retime" ? at(day, $("change-from").value) : null,
           to_end: kind === "retime" ? at(day, $("change-to").value) : null };
}

$("change-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  invalidatePreview("preview");
  lastClosureRequest = null;
  const token = begin("preview");
  previewAbort = new AbortController();
  const { status, data, aborted } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/preview`, {
    changes: [changeBody()], confirm_shortfall: $("change-confirm").checked,
  }, previewAbort.signal);
  if (aborted || !isCurrent(token)) { return; }
  if (status === 200) { renderPreview(data); } else { showError(data.error || `Preview failed (${status})`); }
});

function tryIt() {
  const go = state.sessions.find((x) => x.title === "The state of Go");
  const demand = Number($("try-demand").value);
  explicitDemands.set(go.guid, demand);
  overrideText = "";
  $("override-reason").value = "";
  preview([closureFor(go.room, hhmm(go.start), hhmm(go.end))], { [go.guid]: demand });
}
$("try-demand").addEventListener("input", () => {
  const go = state && state.sessions.find((x) => x.title === "The state of Go");
  if (go && $("try-demand").value) { explicitDemands.set(go.guid, Number($("try-demand").value)); }
  invalidatePreview("edit");
});
$("try-slider").addEventListener("input", () => {
  $("try-demand").value = $("try-slider").value;
  invalidatePreview("edit");
});
$("try-go").addEventListener("click", tryIt);
$("try-slider").addEventListener("change", () => { $("try-demand").value = $("try-slider").value; tryIt(); });

$("reimport-ack").addEventListener("change", syncPublishButton);

$("publish").addEventListener("click", async () => {
  if (!currentPreview || publishBusy) { return; }
  const previewObj = currentPreview;
  const diffHash = currentDiffHash;
  const intent = `${eventId}:${previewObj.id}:${diffHash || ""}`;
  const idemKey = intentKey(publishKeys, intent);
  const token = begin("publish");
  publishBusy = true;
  syncPublishButton();
  $("publish-result").textContent = "Publishing…";
  const body = { preview_id: previewObj.id, idem_key: idemKey };
  if (diffHash) { body.ack_diff_hash = diffHash; }
  const { status, data, aborted } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/publish`, body);
  publishBusy = false;
  if (aborted || !isCurrent(token)) { syncPublishButton(); return; }
  if (status === 0 || status >= 500) {
    $("publish-result").textContent = "Not confirmed · check connection and retry.";
    syncPublishButton();
    return;
  }
  publishKeys.delete(intent);
  if (status === 200) {
    $("publish-result").textContent = data.kind === "unchanged"
      ? "No changes to publish."
      : `Published as update ${data.revision}.`;
    invalidatePreview("write");
    await refresh();
  } else {
    $("publish-result").textContent = `${data.reason || data.error || `Publish failed (${status})`} `;
    syncPublishButton();
  }
});

// Start-of-day sheets
$("print-all").addEventListener("click", async () => {
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/start-of-day`,
                                     { day: state.event_day });
  if (status !== 200) { showError(data.error || "Could not create the sheets."); return; }
  try {
    const responses = await Promise.all(data.sheets.map((s) =>
      fetch(s.url, { headers: { "X-Operator-Key": KEY } })));
    if (responses.some((r) => !r.ok)) { showError("Could not load one or more sheets."); return; }
    const pages = await Promise.all(responses.map((r) => r.text()));
    const bodies = pages.map((html) => new DOMParser().parseFromString(html, "text/html").body.innerHTML);
    const head = new DOMParser().parseFromString(pages[0] || "", "text/html").head.innerHTML;
    const joined = `<!doctype html><html><head>${head}<style>.page{break-after:page}</style></head><body>` +
      bodies.map((b) => `<section class="page">${b}</section>`).join("") + "</body></html>";
    const url = URL.createObjectURL(new Blob([joined], { type: "text/html" }));
    if (openOrLink(url, "Open all door sheets")) { setTimeout(() => URL.revokeObjectURL(url), 60000); }
  } catch (err) {
    showError("Could not reach the desk to load the sheets.");
  }
});

$("site").addEventListener("click", async () => {
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/static-site`, {});
  $("site-status").textContent = status === 200
    ? `Wrote ${data.files} pages for update ${data.update} to the folder ${data.folder} in your Wrong Door data directory. Upload that folder to your website.`
    : (data.error || "Could not write the website copy.");
});

$("export-xml").addEventListener("click", async () => {
  try {
    const res = await fetch(`/api/events/${encodeURIComponent(eventId)}/schedule.xml`,
                            { headers: { "X-Operator-Key": KEY } });
    if (!res.ok) { showError(`Could not export schedule.xml (${res.status}).`); return; }
    const url = URL.createObjectURL(await res.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = `schedule-update-${state.head}.xml`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (err) {
    showError("Could not reach the desk to export schedule.xml.");
  }
});

$("report").addEventListener("click", async () => {
  try {
    const res = await fetch(`/report/${encodeURIComponent(eventId)}`, { headers: { "X-Operator-Key": KEY } });
    if (!res.ok) { showError(`Could not open the report (${res.status}).`); return; }
    const url = URL.createObjectURL(await res.blob());
    if (openOrLink(url, "Open incident report")) { setTimeout(() => URL.revokeObjectURL(url), 60000); }
  } catch (err) {
    showError("Could not reach the desk to open the report.");
  }
});

$("volunteer").addEventListener("click", async () => {
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/volunteer-link`, {});
  if (status !== 200 || !data.url) { showError(data.error || "Could not create a volunteer link."); return; }
  openOrLink(data.url, "Open volunteer view");
});

$("advance").addEventListener("click", async () => {
  const res = await api("POST", `/api/events/${encodeURIComponent(eventId)}/clock`, { advance_minutes: 1 });
  if (res.status !== 200) { showError(res.data.error || "Could not advance clock."); }
  await refresh();
});

// ---------------------------------------------------------------- events, import, rooms, settings, go-live

async function loadEvents() {
  const token = begin("events");
  const { status, data } = await api("GET", "/api/events");
  if (status !== 200 || !isCurrent(token)) return;
  $("event-switch").replaceChildren(...data.events.map((e) => new Option(e.name || e.id, e.id)));
  if (eventId) { $("event-switch").value = eventId; }
}

function switchTo(id) {
  if (stateAbort) { stateAbort.abort(); stateAbort = null; }
  if (previewAbort) { previewAbort.abort(); previewAbort = null; }
  invalidate("event");
  eventId = id;
  sessionStorage.setItem("wd-event", id);
  state = null;
  currentPreview = null;
  currentDiffHash = null;
  lastClosureRequest = null;
  overrideText = "";
  explicitDemands.clear();
  publishKeys.clear();
  publishBusy = false;
  $("wall-frame").removeAttribute("src");
  $("preview").hidden = true;
  $("publish").hidden = true;
  $("publish-result").textContent = "";
  $("links").replaceChildren();
  $("pair-result").textContent = "";
  $("reimport-summary").replaceChildren();
  $("reimport-diff").replaceChildren();
  $("reimport-ack").checked = false;
  $("reimport-ack-wrap").hidden = true;
  $("import-partial-wrap").hidden = true;
  $("import-accept-partial").checked = false;
  $("rooms-confirm").checked = false;
  $("rooms-confirm-wrap").hidden = true;
  $("rooms-result").textContent = "";
  $("go-live-form").hidden = true;
  $("go-live-result").textContent = "";
  $("override-reason").value = "";
  $("lose-room").replaceChildren();
  $("try-title").textContent = "";
  if ([...$("event-switch").options].some((o) => o.value === id)) { $("event-switch").value = id; }
  refresh();
}
$("event-switch").addEventListener("change", () => switchTo($("event-switch").value));

$("go-live").addEventListener("click", () => {
  $("go-live-form").hidden = !$("go-live-form").hidden;
  $("go-live-result").textContent = "";
});
$("go-live-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/go-live`,
                                     { confirm_name: $("go-live-name").value });
  if (status === 200 && data.event_id) {
    await loadEvents();
    switchTo(data.event_id);
  } else {
    $("go-live-result").textContent = data.error || `Could not go live (${status}).`;
  }
});

$("import-open").addEventListener("click", () => { $("import-form").hidden = !$("import-form").hidden; });
$("import-file").addEventListener("change", () => {
  $("import-accept-partial").checked = false;
  $("import-partial-wrap").hidden = true;
});
$("import-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = new FormData();
  form.append("schedule", $("import-file").files[0]);
  if ($("import-rooms").files[0]) { form.append("rooms", $("import-rooms").files[0]); }
  form.append("name", $("import-name").value);
  if ($("import-offset").value.trim()) { form.append("utc_offset", $("import-offset").value.trim()); }
  if ($("import-accept-partial").checked) { form.append("accept_partial", "1"); }
  let res;
  try {
    res = await fetch("/api/events/import", { method: "POST", headers: { "X-Operator-Key": KEY }, body: form });
  } catch (err) {
    $("import-summary").textContent = "Could not reach the desk to import.";
    return;
  }
  const data = await res.json().catch(() => ({}));
  const box = $("import-summary");
  const lines = [];
  if (data.summary) {
    const s = data.summary;
    lines.push(`Rows read ${s.rows_read} = imported ${s.imported} + rejected ${s.rejected} + blank ${s.blank}.`);
    if (s.ignored_columns.length) lines.push(`Ignored columns: ${s.ignored_columns.join(", ")}.`);
    if (s.utc_offset) lines.push(`Times read as UTC${s.utc_offset} (the event's local time).`);
    if (s.unknown_seat_rooms.length) lines.push(`Enter seats for: ${s.unknown_seat_rooms.join(", ")} (the planner skips them until then).`);
    if (s.derived_ids) lines.push(`${s.derived_ids} talks have no id column; editing those rows later will look like new talks.`);
    if (s.needs_review.length) lines.push(`${s.needs_review.length} titles mention "cancel": check them, they were imported as scheduled.`);
  }
  for (const err of data.errors || []) lines.push(`${err.where}: ${err.message}`);
  if (data.error) lines.push(data.error);
  $("import-partial-wrap").hidden = !data.needs_accept_partial;
  box.replaceChildren(...lines.map((t) => { const p = document.createElement("p"); p.textContent = t; return p; }));
  if (res.ok && data.event_id) {
    switchTo(data.event_id);
    await loadEvents();
  }
});

$("reimport-open").addEventListener("click", () => { $("reimport-form").hidden = !$("reimport-form").hidden; });
$("reimport-file").addEventListener("change", () => invalidatePreview("edit"));
$("reimport-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  invalidatePreview("preview");
  const token = begin("preview");
  const form = new FormData();
  form.append("schedule", $("reimport-file").files[0]);
  form.append("confirm", $("reimport-confirm").checked ? "1" : "0");
  let res;
  try {
    res = await fetch(`/api/events/${encodeURIComponent(eventId)}/reimport`,
                      { method: "POST", headers: { "X-Operator-Key": KEY }, body: form });
  } catch (err) {
    if (isCurrent(token)) { showError("Could not reach the desk to compare the file."); }
    return;
  }
  const data = await res.json().catch(() => ({}));
  if (!isCurrent(token)) { return; }
  const box = $("reimport-summary");
  if (!res.ok) {
    const lines = [data.error || `Could not read that file (${res.status}).`, ...(data.problems || [])];
    box.replaceChildren(...lines.map((t) => { const p = document.createElement("p"); p.textContent = t; return p; }));
    $("reimport-diff").replaceChildren();
    return;
  }
  const s = data.summary;
  const lines = [`${s.moved.length} moved, ${s.retimed.length} retimed, ${s.added.length} added, ${s.removed.length} removed.`];
  if (s.new_rooms.length) lines.push(`New rooms (enter their seats): ${s.new_rooms.join(", ")}.`);
  if (s.looks_replaced) lines.push(`${s.looks_replaced} talks look removed and re-added; add an id column to track moves.`);
  box.replaceChildren(...lines.map((t) => { const p = document.createElement("p"); p.textContent = t; return p; }));
  const diff = data.preview.diff || [];
  if (diff.length) {
    const ul = document.createElement("ul");
    for (const tc of diff) {
      const li = document.createElement("li");
      const changes = (tc.changes || []).map(([k, a, b]) => `${k}: ${a} → ${b}`).join("; ");
      const flags = (tc.flags || []).length ? ` [${tc.flags.join(", ")}]` : "";
      li.textContent = `${tc.title} (${changes})${flags}`;
      ul.append(li);
    }
    $("reimport-diff").replaceChildren(ul);
  } else {
    $("reimport-diff").replaceChildren();
  }
  renderPreview(data.preview, data.preview.diff_hash || null);
});

$("pair-open").addEventListener("click", () => {
  $("pair-form").hidden = !$("pair-form").hidden;
  $("pair-door").replaceChildren(...state.doors.map((d) => new Option(d.door, d.door)));
});
$("pair-role").addEventListener("change", () => { $("pair-door-wrap").hidden = $("pair-role").value !== "door"; });
$("pair-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const role = $("pair-role").value;
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/pairing-code`,
    { role, door: role === "door" ? $("pair-door").value : null });
  if (status !== 200) { $("pair-result").textContent = data.error || "Could not make a code."; return; }
  $("pair-result").textContent = data.lan_url
    ? `On the phone, open ${data.lan_url} and enter ${data.code}. The code works once, for ${data.expires_in / 60} minutes.`
    : `Code ${data.code} (works once, for ${data.expires_in / 60} minutes). Phones need Wrong Door started with --lan: python -m wrongdoor --lan`;
});

$("rooms-open").addEventListener("click", () => {
  $("rooms-form").hidden = !$("rooms-form").hidden;
  if ($("rooms-form").hidden) return;
  $("rooms-body").replaceChildren(...state.rooms.map((r) => {
    const tr = document.createElement("tr");
    tr.dataset.room = r.id;
    const id = document.createElement("th"); id.scope = "row"; id.textContent = r.id;
    const label = document.createElement("td"); const li = document.createElement("input"); li.value = r.label; li.name = "label"; li.setAttribute("aria-label", `Label for ${r.id}`); label.append(li);
    const seats = document.createElement("td"); const si = document.createElement("input"); si.type = "number"; si.min = "0"; si.name = "seats"; si.value = r.seats ?? ""; si.setAttribute("aria-label", `Seats in ${r.id}`); seats.append(si);
    const screen = document.createElement("td"); const ci = document.createElement("input"); ci.type = "checkbox"; ci.name = "screen"; ci.checked = r.has_screen; ci.setAttribute("aria-label", `${r.id} has a screen`); screen.append(ci);
    tr.append(id, label, seats, screen);
    return tr;
  }));
  $("set-name").value = state.name || "";
  $("set-notice").value = state.settings.notice_min;
  $("set-pct").value = state.settings.assumed_demand_pct;
  $("set-public-url").value = state.settings.public_base_url || "";
  $("rooms-confirm").checked = false;
  $("rooms-confirm-wrap").hidden = true;
});
$("rooms-form").addEventListener("input", (e) => {
  if (e.target && e.target.id !== "rooms-confirm") {
    $("rooms-confirm").checked = false;
    $("rooms-confirm-wrap").hidden = true;
  }
});
$("rooms-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const rooms = [...document.querySelectorAll("#rooms-body tr")].map((tr) => ({
    id: tr.dataset.room, label: tr.querySelector("[name=label]").value,
    seats: tr.querySelector("[name=seats]").value === "" ? null : Number(tr.querySelector("[name=seats]").value),
    has_screen: tr.querySelector("[name=screen]").checked,
  }));
  const settings = {
    name: $("set-name").value,
    notice_min: Number($("set-notice").value),
    assumed_demand_pct: Number($("set-pct").value),
    public_base_url: $("set-public-url").value.trim(),
  };
  const { status, data } = await api("PUT", `/api/events/${encodeURIComponent(eventId)}/setup`, {
    base_rev: state.head, rooms, settings, confirm_shortfall: $("rooms-confirm").checked,
  });
  $("rooms-confirm-wrap").hidden = !(status === 422 && (data.reason || "").startsWith("Seat warning"));
  $("rooms-result").textContent = data.reason || data.error || (status === 200 ? "Saved." : `Save failed (${status})`);
  if (status === 200) {
    invalidatePreview("write");
    await loadEvents();
    await refresh();
  }
});

// ---------------------------------------------------------------- polling and the lost-contact banner (K5)

async function refresh() {
  if (!eventId) {
    const token = begin("events");
    const { status, data } = await api("GET", "/api/events");
    if (status !== 200 || !isCurrent(token)) return;
    eventId = data.events && data.events[0] && data.events[0].id;
    if (eventId) { sessionStorage.setItem("wd-event", eventId); }
    if (!eventId) { $("happening").textContent = "No event yet."; return; }
  }
  const prevHead = state ? state.head : null;
  if (stateAbort) { stateAbort.abort(); }
  stateAbort = new AbortController();
  const token = begin("state");
  const { status, data, aborted } = await api("GET", `/api/events/${encodeURIComponent(eventId)}/state`,
                                              undefined, stateAbort.signal);
  if (aborted || !isCurrent(token)) { return; }
  if (status === 403) {
    $("happening").textContent = "This desk needs its key. Open the desk from the link printed when Wrong Door started.";
    return;
  }
  if (status === 200) {
    if (prevHead !== null && data.head !== prevHead && publishKeys.size === 0) {
      invalidatePreview("head");
    }
    state = data;
    renderState();
    renderHeld();
    if (!$("wall-frame").src) {
      $("wall-frame").src = `/wall#event=${encodeURIComponent(eventId)}&k=${encodeURIComponent(KEY)}`;
    }
  }
}

async function health() {
  try {
    const res = await fetch("/api/health", { cache: "no-store" });
    if (!res.ok) throw new Error(String(res.status));
    if (failures >= 2) { $("lost").hidden = true; await refresh(); }
    failures = 0;
  } catch (err) {
    failures += 1;
    if (failures === 2) {
      const at = new Date().toTimeString().slice(0, 8);
      $("lost").textContent = `Lost contact with Wrong Door at ${at}. Doors will show "may be out of date". ` +
        "Restart with: python -m wrongdoor";
      $("lost").hidden = false;
    }
  }
}

refresh().then(loadEvents);
window.wdSwitchEvent = async (id) => { await loadEvents(); switchTo(id); };
setInterval(() => { if ($("lost").hidden) refresh(); }, 2000);
setInterval(health, 2000);
