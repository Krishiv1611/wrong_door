// The organizer's desk. Shows decisions made by the server; decides nothing itself.
const hash = new URLSearchParams(location.hash.slice(1));
if (hash.get("k")) { sessionStorage.setItem("wd-key", hash.get("k")); }
if (hash.get("event")) { sessionStorage.setItem("wd-event", hash.get("event")); }
if (location.hash) { history.replaceState(null, "", location.pathname); }
const KEY = sessionStorage.getItem("wd-key") || "";
const $ = (id) => document.getElementById(id);
const hhmm = (iso) => iso.slice(11, 16);
// crypto.randomUUID exists only on secure pages; a desk opened over plain-http LAN still needs request keys.
const newKey = () => (globalThis.crypto && crypto.randomUUID ? crypto.randomUUID()
  : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}${Math.random().toString(36).slice(2)}`);

let eventId = sessionStorage.getItem("wd-event");
let state = null;
let currentPreview = null;
let failures = 0;

async function api(method, path, body) {
  const res = await fetch(path, {
    method, cache: "no-store",
    headers: { "Content-Type": "application/json", "X-Operator-Key": KEY },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  return { status: res.status, data };
}

// ---------------------------------------------------------------- words (spec §2 wording table)

function screenWords(s) {
  switch (s.kind) {
    case "current": return ["ok", "● Up to date"];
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
  manual: "Ready to publish",
  restore: "Restore an earlier update",
};

// ---------------------------------------------------------------- rendering

function renderState() {
  $("event-name").textContent = state.name || "Event";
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
    off.addEventListener("click", async () => { await api("POST", `/api/events/${eventId}/screen-off`, { door: d.door }); refresh(); });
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

let lastClosureRequest = null;

function renderDemands(p) {
  const affected = p.affected || [];
  $("demand-form").hidden = affected.length === 0 || !lastClosureRequest;
  $("demand-fields").replaceChildren(...affected.map((a) => {
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = "number"; input.min = "1"; input.dataset.guid = a.guid; input.value = a.demand ?? "";
    label.append(`${a.title} `, input, ` seats (${a.demand_kind})`);
    return label;
  }));
}

$("demand-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const demands = {};
  for (const input of document.querySelectorAll("#demand-fields input")) {
    if (input.value) { demands[input.dataset.guid] = Number(input.value); }
  }
  preview(lastClosureRequest.closures, demands, lastClosureRequest.reopen);
});

function renderPreview(p) {
  currentPreview = p;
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
  $("publish").hidden = !["plan_minimal", "plan_unproven", "manual", "restore"].includes(o.kind);
  $("confirm-wrap").hidden = o.kind !== "needs_confirmation";
  $("publish-result").textContent = "";
}

// A talk the planner may not move (it starts soon, has started, or is locked) is a person's call (I6):
// hold it, or move it anyway with a stated reason.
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
  const { status, data } = await api("POST", `/api/events/${eventId}/${action}`,
                                     { guid, idem_key: `${action}-${guid}-${newKey()}` });
  $("publish-result").textContent = status === 200 ? `${action === "hold" ? "On hold" : "Released"} · update ${data.revision}`
    : (data.reason || data.error || `${action} failed (${status})`);
  await refresh();
  if (action === "hold" && lastClosureRequest) {  // re-plan: a held talk keeps its room and is no longer blocked
    await preview(lastClosureRequest.closures, {}, lastClosureRequest.reopen);
  }
}

$("override-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!lastClosureRequest) { return; }
  await preview(lastClosureRequest.closures, {}, lastClosureRequest.reopen, $("override-reason").value);
});

// ---------------------------------------------------------------- actions

// The print page needs the desk key, so fetch it here and open it from memory.
async function printSheet(door) {
  const { status, data } = await api("POST", `/api/events/${eventId}/sheets`, { door });
  if (status !== 200) { showError(data.error || `Could not create a sheet (${status})`); return; }
  const res = await fetch(data.url, { headers: { "X-Operator-Key": KEY } });
  const page = await res.blob();
  const win = window.open(URL.createObjectURL(page), "_blank");
  if (!win) { showError(`Sheet ${data.sheet_id} is ready, but the browser blocked the new window.`); }
}

// Times typed at the desk are on the event's day, in the event's own UTC offset (the server says which).
const at = (day, v) => (v ? `${day}T${v}:00${state.utc_offset}` : null);

function closureFor(room, from, to) {
  return { room, start: at(state.event_day, from), end: at(state.event_day, to) };
}

async function preview(closures, demands, reopen = [], overrideReason = null) {
  lastClosureRequest = { closures, reopen };
  const body = { closures, demands, reopen };
  if (overrideReason) { body.notice_override_reason = overrideReason; }
  const { status, data } = await api("POST", `/api/events/${eventId}/preview`, body);
  if (status === 200) { renderPreview(data); } else { showError(data.error || `Preview failed (${status})`); }
}

function showError(message) {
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
    // A second change happens in one update: closed rooms can be reopened together with the new closure.
    const closed = [...new Set(state.closures.map((c) => c.room))];
    $("reopen-box").hidden = closed.length === 0;
    $("reopen").replaceChildren(...closed.map((room) => {
      const label = document.createElement("label");
      const box = document.createElement("input");
      box.type = "checkbox";
      box.value = room;
      label.append(box, ` ${room}`);
      return label;
    }));
    $("lose-room").focus();
  }
});

$("lose-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const reopen = [...document.querySelectorAll("#reopen input:checked")].map((c) => c.value);
  preview([closureFor($("lose-room").value, $("lose-from").value, $("lose-to").value)], {}, reopen);
});

// ---------------------------------------------------------------- manual changes (move, swap, retime, cancel, add)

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
$("change-kind").addEventListener("change", showChangeFields);
// Picking a talk fills in its current room and times, so a retime starts from what is published.
$("change-talk").addEventListener("change", () => {
  const talk = state.sessions.find((x) => x.guid === $("change-talk").value);
  if (!talk) { return; }
  $("change-room").value = talk.room;
  $("change-from").value = hhmm(talk.start);
  $("change-to").value = hhmm(talk.end);
});

function changeBody() {
  const kind = $("change-kind").value;
  if (kind === "add") {
    return { kind, new: { title: $("change-title").value, room: $("change-room").value,
                          start: at(state.event_day, $("change-from").value),
                          end: at(state.event_day, $("change-to").value),
                          demand: $("change-demand").value || null } };
  }
  // A retime keeps the talk's own day and room; only a move changes the room.
  const talk = state.sessions.find((x) => x.guid === $("change-talk").value);
  const day = talk ? talk.start.slice(0, 10) : state.event_day;
  return { kind, guid: $("change-talk").value, swap_with: $("change-other").value,
           to_room: kind === "move" ? $("change-room").value : null,
           to_start: kind === "retime" ? at(day, $("change-from").value) : null,
           to_end: kind === "retime" ? at(day, $("change-to").value) : null };
}

$("change-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const { status, data } = await api("POST", `/api/events/${eventId}/preview`, {
    changes: [changeBody()], confirm_shortfall: $("change-confirm").checked,
  });
  if (status === 200) { renderPreview(data); } else { showError(data.error || `Preview failed (${status})`); }
});

function tryIt() {
  const go = state.sessions.find((x) => x.title === "The state of Go");
  const demand = Number($("try-demand").value);
  preview([closureFor(go.room, hhmm(go.start), hhmm(go.end))], { [go.guid]: demand });
}
$("try-go").addEventListener("click", tryIt);
$("try-slider").addEventListener("change", () => { $("try-demand").value = $("try-slider").value; tryIt(); });

$("publish").addEventListener("click", async () => {
  const { status, data } = await api("POST", `/api/events/${eventId}/publish`, {
    preview_id: currentPreview.id, idem_key: newKey(),
  });
  $("publish-result").textContent = status === 200 ? `Published as update ${data.revision}.` : `${data.reason} `;
  if (status === 200) { $("publish").hidden = true; }
  await refresh();
});

// Start-of-day sheets: one tracked sheet per door, printed together with a page break between them.
$("print-all").addEventListener("click", async () => {
  const { status, data } = await api("POST", `/api/events/${eventId}/start-of-day`, { day: state.event_day });
  if (status !== 200) { showError(data.error || "Could not create the sheets."); return; }
  const pages = await Promise.all(data.sheets.map((s) =>
    fetch(s.url, { headers: { "X-Operator-Key": KEY } }).then((r) => r.text())));
  const bodies = pages.map((html) => {
    const doc = new DOMParser().parseFromString(html, "text/html");
    return doc.body.innerHTML;
  });
  const head = new DOMParser().parseFromString(pages[0] || "", "text/html").head.innerHTML;
  const joined = `<!doctype html><html><head>${head}<style>.page{break-after:page}</style></head><body>` +
    bodies.map((b) => `<section class="page">${b}</section>`).join("") + "</body></html>";
  const win = window.open(URL.createObjectURL(new Blob([joined], { type: "text/html" })), "_blank");
  if (!win) { showError("The browser blocked the print window."); }
});

$("site").addEventListener("click", async () => {
  const { status, data } = await api("POST", `/api/events/${eventId}/static-site`, {});
  $("site-status").textContent = status === 200
    ? `Wrote ${data.files} pages for update ${data.update} to the folder ${data.folder} in your Wrong Door data directory. Upload that folder to your website.`
    : (data.error || "Could not write the website copy.");
});

$("export-xml").addEventListener("click", async () => {
  const res = await fetch(`/api/events/${eventId}/schedule.xml`, { headers: { "X-Operator-Key": KEY } });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await res.blob());
  link.download = `schedule-update-${state.head}.xml`;
  link.click();
});

$("report").addEventListener("click", async () => {
  const res = await fetch(`/report/${eventId}`, { headers: { "X-Operator-Key": KEY } });
  const win = window.open(URL.createObjectURL(await res.blob()), "_blank");
  if (!win) { showError("The browser blocked the report window."); }
});

$("volunteer").addEventListener("click", async () => {
  const { data } = await api("POST", `/api/events/${eventId}/volunteer-link`, {});
  window.open(data.url, "_blank");
});

$("advance").addEventListener("click", async () => {
  await api("POST", `/api/events/${eventId}/clock`, { advance_minutes: 1 });
  await refresh();
});

// ---------------------------------------------------------------- events, import, rooms and settings

async function loadEvents() {
  const { status, data } = await api("GET", "/api/events");
  if (status !== 200) return;
  $("event-switch").replaceChildren(...data.events.map((e) => new Option(e.name || e.id, e.id)));
  if (eventId) { $("event-switch").value = eventId; }
}

function switchTo(id) {
  eventId = id;
  sessionStorage.setItem("wd-event", id);
  $("wall-frame").removeAttribute("src");
  $("preview").hidden = true;
  $("lose-room").replaceChildren();
  $("try-title").textContent = "";
  refresh();
}
$("event-switch").addEventListener("change", () => switchTo($("event-switch").value));

$("import-open").addEventListener("click", () => { $("import-form").hidden = !$("import-form").hidden; });
$("import-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = new FormData();
  form.append("schedule", $("import-file").files[0]);
  if ($("import-rooms").files[0]) { form.append("rooms", $("import-rooms").files[0]); }
  form.append("name", $("import-name").value);
  if ($("import-offset").value.trim()) { form.append("utc_offset", $("import-offset").value.trim()); }
  const res = await fetch("/api/events/import", { method: "POST", headers: { "X-Operator-Key": KEY }, body: form });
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
  box.replaceChildren(...lines.map((t) => { const p = document.createElement("p"); p.textContent = t; return p; }));
  if (res.ok && data.event_id) { await loadEvents(); switchTo(data.event_id); }
});

$("reimport-open").addEventListener("click", () => { $("reimport-form").hidden = !$("reimport-form").hidden; });
$("reimport-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = new FormData();
  form.append("schedule", $("reimport-file").files[0]);
  form.append("confirm", $("reimport-confirm").checked ? "1" : "0");
  const res = await fetch(`/api/events/${eventId}/reimport`, { method: "POST", headers: { "X-Operator-Key": KEY }, body: form });
  const data = await res.json().catch(() => ({}));
  const box = $("reimport-summary");
  if (!res.ok) { box.textContent = data.error || `Could not read that file (${res.status}).`; return; }
  const s = data.summary;
  const lines = [`${s.moved.length} moved, ${s.retimed.length} retimed, ${s.added.length} added, ${s.removed.length} removed.`];
  if (s.new_rooms.length) lines.push(`New rooms (enter their seats): ${s.new_rooms.join(", ")}.`);
  if (s.looks_replaced) lines.push(`${s.looks_replaced} talks look removed and re-added; add an id column to track moves.`);
  box.replaceChildren(...lines.map((t) => { const p = document.createElement("p"); p.textContent = t; return p; }));
  renderPreview(data.preview);
});

$("pair-open").addEventListener("click", () => {
  $("pair-form").hidden = !$("pair-form").hidden;
  $("pair-door").replaceChildren(...state.doors.map((d) => new Option(d.door, d.door)));
});
$("pair-role").addEventListener("change", () => { $("pair-door-wrap").hidden = $("pair-role").value !== "door"; });
$("pair-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const role = $("pair-role").value;
  const { status, data } = await api("POST", `/api/events/${eventId}/pairing-code`,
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
    const seats = document.createElement("td"); const si = document.createElement("input"); si.type = "number"; si.min = "1"; si.name = "seats"; si.value = r.seats ?? ""; si.setAttribute("aria-label", `Seats in ${r.id}`); seats.append(si);
    const screen = document.createElement("td"); const ci = document.createElement("input"); ci.type = "checkbox"; ci.name = "screen"; ci.checked = r.has_screen; ci.setAttribute("aria-label", `${r.id} has a screen`); screen.append(ci);
    tr.append(id, label, seats, screen);
    return tr;
  }));
  $("set-name").value = state.name || "";
  $("set-notice").value = state.settings.notice_min;
  $("set-pct").value = state.settings.assumed_demand_pct;
});
$("rooms-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const rooms = [...document.querySelectorAll("#rooms-body tr")].map((tr) => ({
    id: tr.dataset.room, label: tr.querySelector("[name=label]").value,
    seats: tr.querySelector("[name=seats]").value || null, has_screen: tr.querySelector("[name=screen]").checked,
  }));
  const r1 = await api("POST", `/api/events/${eventId}/rooms`, { rooms, confirm_shortfall: $("rooms-confirm").checked });
  $("rooms-confirm-wrap").hidden = !(r1.status === 422 && (r1.data.reason || "").startsWith("Seat warning"));
  const r2 = await api("POST", `/api/events/${eventId}/settings`, {
    name: $("set-name").value, notice_min: Number($("set-notice").value), assumed_demand_pct: Number($("set-pct").value),
  });
  $("rooms-result").textContent = [r1.data.reason, r2.data.reason].filter(Boolean).join(" · ");
  await loadEvents();
  refresh();
});

// ---------------------------------------------------------------- polling and the lost-contact banner (K5)

async function refresh() {
  if (!eventId) {
    const { data } = await api("GET", "/api/events");
    eventId = data.events && data.events[0] && data.events[0].id;
    if (eventId) { sessionStorage.setItem("wd-event", eventId); }
    if (!eventId) { $("happening").textContent = "No event yet."; return; }
  }
  const { status, data } = await api("GET", `/api/events/${eventId}/state`);
  if (status === 403) {
    $("happening").textContent = "This desk needs its key. Open the desk from the link printed when Wrong Door started.";
    return;
  }
  if (status === 200) {
    state = data;
    renderState();
    renderHeld();
    if (!$("wall-frame").src) { $("wall-frame").src = `/wall#event=${encodeURIComponent(eventId)}&k=${encodeURIComponent(KEY)}`; }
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
setInterval(() => { if ($("lost").hidden) refresh(); }, 2000);
setInterval(health, 2000);
