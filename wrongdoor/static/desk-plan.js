// Edit, preview and publish closures and schedule changes.
import { $, api, hhmm, newKey } from "./desk-api.js";
import { chooseSelectedDoor, loadSelectedSign, refresh, shortTitle } from "./desk-incident.js";
import { renderSelection } from "./desk-sheets.js";
import { begin, desk, invalidate, isCurrent } from "./desk-state.js";
import { renderOwnPlan } from "./desk-tools.js";
import { outcomeLabel } from "./outcome-words.js";
import { intentKey } from "./request-key.js";

function invalidatePreview(reason = "edit") {
  invalidate(reason);
  if (desk.previewAbort) { desk.previewAbort.abort(); desk.previewAbort = null; }
  desk.currentPreview = null;
  desk.currentDiffHash = null;
  $("publish").hidden = true;
  $("publish").disabled = false;
  $("reimport-ack").checked = false;
  $("reimport-ack-wrap").hidden = true;
}

function syncPublishButton() {
  if (!desk.currentPreview || desk.publishBusy) {
    $("publish").hidden = !desk.currentPreview;
    $("publish").disabled = desk.publishBusy;
    return;
  }
  const o = desk.currentPreview.outcome;
  const publishable = ["plan_minimal", "plan_unproven", "manual", "restore"].includes(o.kind);
  const needsAck = Boolean(desk.currentDiffHash && desk.currentPreview.diff && desk.currentPreview.diff.length);
  $("publish").hidden = !publishable || (needsAck && !$("reimport-ack").checked);
  $("publish").disabled = false;
}

// ---------------------------------------------------------------- wording

function renderDemands(p) {
  const affected = p.affected || [];
  $("demand-form").hidden = affected.length === 0 || !desk.lastClosureRequest;
  $("demand-fields").replaceChildren(...affected.map((a) => {
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = "number"; input.min = "1"; input.dataset.guid = a.guid;
    const shown = desk.explicitDemands.has(a.guid) ? desk.explicitDemands.get(a.guid) : (a.demand ?? "");
    input.value = shown;
    input.addEventListener("input", () => {
      if (input.value) { desk.explicitDemands.set(a.guid, Number(input.value)); } else { desk.explicitDemands.delete(a.guid); }
      invalidatePreview("edit");
    });
    const kind = desk.explicitDemands.has(a.guid) ? "given" : a.demand_kind;
    label.append(`${a.title} `, input, ` seats (${kind})`);
    return label;
  }));
}

function renderPreview(p, diffHash = null, keepResult = false) {
  desk.currentPreview = p;
  renderOwnPlan(p);
  const ideas = (p.outcome && p.outcome.suggestions) || [];
  $("suggest").hidden = ideas.length === 0;
  $("suggest-list").replaceChildren(...ideas.map((t) => { const li = document.createElement("li"); li.textContent = t; return li; }));
  desk.currentDiffHash = diffHash;
  renderDemands(p);
  const o = p.outcome;
  $("preview").hidden = false;
  $("preview-kind").textContent = outcomeLabel(o);
  const affectedMap = new Map((p.affected || []).map((a) => [a.guid, a.demand]));
  const roomsMap = new Map((desk.state.rooms || []).map((r) => [r.id, r.seats]));
  $("preview-moves").replaceChildren(...o.moves.map((m) => {
    const tr = document.createElement("tr");
    const s = desk.state.sessions.find((x) => x.guid === m.guid);
    const tdTalk = document.createElement("td");
    tdTalk.textContent = s ? shortTitle(s.title) : m.guid;
    const tdMove = document.createElement("td");
    tdMove.textContent = `${m.from_room} → ${m.to_room}`;
    const tdSeats = document.createElement("td");
    const needed = affectedMap.has(m.guid) ? affectedMap.get(m.guid) : (s ? s.demand : null);
    const avail = roomsMap.get(m.to_room);
    tdSeats.textContent = `${needed ?? "?"} / ${avail ?? "?"}`;
    tr.append(tdTalk, tdMove, tdSeats);
    return tr;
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
  if (!keepResult) { $("publish-result").textContent = ""; }
  syncPublishButton();
}

// "needs_seats": missing data, not a proof. Send the operator straight to the seat fields that block the plan.
function renderSeatsNeeded(o) {
  const rooms = o.kind === "needs_seats" ? (o.needs_seats_rooms || []) : [];
  $("seats-needed").hidden = rooms.length === 0;
  $("seats-rooms").textContent = rooms.join(", ");
  $("seats-go").dataset.rooms = rooms.join("\n");
}

function renderDecision(o) {
  renderSeatsNeeded(o);
  $("decision").hidden = o.kind !== "needs_decision";
  $("decision-talks").replaceChildren(...(o.needs_decision || []).map((guid) => {
    const s = desk.state.sessions.find((x) => x.guid === guid);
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
  const held = desk.state.sessions.filter((x) => x.status === "held");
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
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/${action}`,
                                     { guid, idem_key: `${action}-${guid}-${newKey()}` });
  $("publish-result").textContent = status === 200 ? `${action === "hold" ? "On hold" : "Released"} · update ${data.revision}`
    : (data.reason || data.error || `${action} failed (${status})`);
  invalidatePreview("write");
  await refresh();
  if (action === "hold" && desk.lastClosureRequest) {
    await preview(desk.lastClosureRequest.closures, Object.fromEntries(desk.explicitDemands), desk.lastClosureRequest.reopen,
                  desk.overrideText || null, true);
  }
}

// ---------------------------------------------------------------- actions

const at = (day, v) => (v ? `${day}T${v}:00${desk.state.utc_offset}` : null);

function closureFor(room, from, to) {
  return { room, start: at(desk.state.event_day, from), end: at(desk.state.event_day, to) };
}

async function preview(closures, demands, reopen = [], overrideReason = null, keepResult = false) {
  invalidatePreview("preview");
  desk.lastClosureRequest = { closures, reopen, demands };
  const token = begin("preview");
  desk.previewAbort = new AbortController();
  const body = { closures, demands, reopen };
  if (overrideReason) { body.notice_override_reason = overrideReason; }
  const { status, data, aborted } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/preview`,
                                              body, desk.previewAbort.signal);
  if (aborted || !isCurrent(token)) { return; }
  if (status === 200) { renderPreview(data, null, keepResult); } else { showError(data.error || `Preview failed (${status})`); }
}

function showError(message) {
  desk.currentPreview = null;
  desk.currentDiffHash = null;
  $("preview").hidden = false;
  $("preview-kind").textContent = message;
  $("preview-moves").replaceChildren();
  $("preview-why").replaceChildren();
  $("publish").hidden = true;
}

function rebuildReopenCheckboxes() {
  const closed = [...new Set(((desk.state && desk.state.closures) || []).map((c) => c.room))];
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
}

for (const id of ["lose-room", "lose-from", "lose-to"]) {
  $(id).addEventListener("input", () => invalidatePreview("edit"));
  $(id).addEventListener("change", () => invalidatePreview("edit"));
}

// ---------------------------------------------------------------- manual changes

function showChangeFields() {
  const kind = $("change-kind").value;
  for (const label of document.querySelectorAll("#change-form [data-for]")) {
    label.hidden = !label.dataset.for.split(" ").includes(kind);
  }
}

for (const id of ["change-other", "change-room", "change-from", "change-to", "change-title", "change-demand", "change-confirm"]) {
  $(id).addEventListener("input", () => invalidatePreview("edit"));
  $(id).addEventListener("change", () => invalidatePreview("edit"));
}

function changeBody() {
  const kind = $("change-kind").value;
  if (kind === "add") {
    return { kind, new: { title: $("change-title").value, room: $("change-room").value,
                          start: at(desk.state.event_day, $("change-from").value),
                          end: at(desk.state.event_day, $("change-to").value),
                          demand: $("change-demand").value ? Number($("change-demand").value) : null } };
  }
  const talk = desk.state.sessions.find((x) => x.guid === $("change-talk").value);
  const day = talk ? talk.start.slice(0, 10) : desk.state.event_day;
  return { kind, guid: $("change-talk").value, swap_with: $("change-other").value,
           to_room: kind === "move" ? $("change-room").value : null,
           to_start: kind === "retime" ? at(day, $("change-from").value) : null,
           to_end: kind === "retime" ? at(day, $("change-to").value) : null };
}

function tryIt() {
  const go = desk.state.sessions.find((x) => x.title === "The state of Go");
  const demand = Number($("try-demand").value);
  desk.explicitDemands.set(go.guid, demand);
  desk.overrideText = "";
  $("override-reason").value = "";
  preview([closureFor(go.room, hhmm(go.start), hhmm(go.end))], { [go.guid]: demand });
}

export { invalidatePreview, renderHeld, renderPreview, showError };

export function wirePlan() {
  $("demand-form").addEventListener("submit", (e) => {
    e.preventDefault();
    if (!desk.lastClosureRequest) { return; }
    preview(desk.lastClosureRequest.closures, Object.fromEntries(desk.explicitDemands), desk.lastClosureRequest.reopen,
            desk.overrideText || null);
  });

  $("seats-go").addEventListener("click", () => {
    const rooms = ($("seats-go").dataset.rooms || "").split("\n").filter(Boolean);
    $("tools").open = true;
    if ($("rooms-form").hidden) $("rooms-open").click();
    let first = null;
    for (const tr of document.querySelectorAll("#rooms-body tr")) {
      const missing = rooms.includes(tr.dataset.room);
      tr.classList.toggle("needs-seats", missing);
      if (missing && !first) first = tr.querySelector("[name=seats]");
    }
    if (first) { first.scrollIntoView({ block: "center" }); first.focus(); }
  });

  $("override-reason").addEventListener("input", () => {
    desk.overrideText = $("override-reason").value;
    invalidatePreview("edit");
  });

  $("override-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!desk.lastClosureRequest) { return; }
    desk.overrideText = $("override-reason").value;
    await preview(desk.lastClosureRequest.closures, Object.fromEntries(desk.explicitDemands), desk.lastClosureRequest.reopen, desk.overrideText);
  });

  $("lose-open").addEventListener("click", () => {
    $("lose-form").hidden = !$("lose-form").hidden;
    if (!$("lose-from").value) { $("lose-from").value = "10:30"; $("lose-to").value = "11:00"; }
    if (!$("lose-form").hidden) {
      rebuildReopenCheckboxes();
      $("lose-room").focus();
    }
  });

  $("lose-form").addEventListener("submit", (e) => {
    e.preventDefault();
    if (!desk.state) { showError("Still loading the event. Try again in a moment."); return; }
    desk.explicitDemands.clear();
    desk.overrideText = "";
    $("override-reason").value = "";
    const reopen = [...document.querySelectorAll("#reopen input:checked")].map((c) => c.value);
    preview([closureFor($("lose-room").value, $("lose-from").value, $("lose-to").value)], {}, reopen);
  });

  $("change-open").addEventListener("click", () => {
    $("change-form").hidden = !$("change-form").hidden;
    const talks = desk.state.sessions.filter((x) => x.status !== "removed")
      .map((x) => new Option(`${hhmm(x.start)} ${x.title} (${x.room})`, x.guid));
    $("change-talk").replaceChildren(...talks.map((o) => o.cloneNode(true)));
    $("change-other").replaceChildren(...talks);
    $("change-room").replaceChildren(...desk.state.doors.map((d) => new Option(d.door, d.door)));
    showChangeFields();
    $("change-talk").dispatchEvent(new Event("change"));
    if (!$("change-form").hidden) { $("change-kind").focus(); }
  });

  $("change-kind").addEventListener("change", () => { showChangeFields(); invalidatePreview("edit"); });

  $("change-talk").addEventListener("change", () => {
    const talk = desk.state.sessions.find((x) => x.guid === $("change-talk").value);
    if (!talk) { return; }
    $("change-room").value = talk.room;
    $("change-from").value = hhmm(talk.start);
    $("change-to").value = hhmm(talk.end);
    invalidatePreview("edit");
  });

  $("change-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    invalidatePreview("preview");
    desk.lastClosureRequest = null;
    const token = begin("preview");
    desk.previewAbort = new AbortController();
    const { status, data, aborted } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/preview`, {
      changes: [changeBody()], confirm_shortfall: $("change-confirm").checked,
    }, desk.previewAbort.signal);
    if (aborted || !isCurrent(token)) { return; }
    if (status === 200) { renderPreview(data); } else { showError(data.error || `Preview failed (${status})`); }
  });

  $("try-demand").addEventListener("input", () => {
    const go = desk.state && desk.state.sessions.find((x) => x.title === "The state of Go");
    if (go && $("try-demand").value) { desk.explicitDemands.set(go.guid, Number($("try-demand").value)); }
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
    if (!desk.currentPreview || desk.publishBusy) { return; }
    const previewObj = desk.currentPreview;
    const diffHash = desk.currentDiffHash;
    const intent = `${desk.eventId}:${previewObj.id}:${diffHash || ""}`;
    const idemKey = intentKey(desk.publishKeys, intent);
    const token = begin("publish");
    desk.publishBusy = true;
    syncPublishButton();
    $("publish-result").textContent = "Publishing…";
    const body = { preview_id: previewObj.id, idem_key: idemKey };
    if (diffHash) { body.ack_diff_hash = diffHash; }
    const { status, data, aborted } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/publish`, body);
    desk.publishBusy = false;
    if (aborted || !isCurrent(token)) { syncPublishButton(); return; }
    if (status === 0 || status >= 500) {
      $("publish-result").textContent = (status === 503 && data && data.error)
        ? data.error
        : "Not confirmed · check connection and retry.";
      syncPublishButton();
      return;
    }
    desk.publishKeys.delete(intent);
    if (status === 200) {
      $("publish-result").textContent = data.kind === "unchanged"
        ? "No changes to publish."
        : `Published as update ${data.revision}.`;
      $("lose-form").hidden = true;
      invalidatePreview("write");
      await refresh();
      rebuildReopenCheckboxes();
      // Highlight the most urgent affected door after publish.
      desk.selectedDoor = null;
      chooseSelectedDoor();
      renderSelection();
      loadSelectedSign(true);
    } else {
      $("publish-result").textContent = `${data.reason || data.error || `Publish failed (${status})`} `;
      syncPublishButton();
    }
  });
}
