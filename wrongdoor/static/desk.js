// The organizer's desk. Shows decisions made by the server; decides nothing itself.
import { appUrl } from "./base.js";
import { outcomeLabel } from "./outcome-words.js";
import { intentKey, requestKey } from "./request-key.js";
import { begin, invalidate, isCurrent } from "./desk-state.js";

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
let selectedDoor = null;
let currentPreview = null;
let currentDiffHash = null;
let lastClosureRequest = null;
let overrideText = "";
let wallOpened = false;
const explicitDemands = new Map();
const publishKeys = new Map();
const doorRows = new Map(); // door -> {tr, selectBtn, here, screen, paper, covered, printBtn, offBtn}
let publishBusy = false;
let stateAbort = null;
let previewAbort = null;
let signAbort = null;
let lastSignKey = "";
let failures = 0;

async function api(method, path, body, signal) {
  let res;
  try {
    res = await fetch(appUrl(path), {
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

// ---------------------------------------------------------------- wording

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


function shortTitle(title) {
  if (!title) { return ""; }
  if (title.includes("Spegel")) { return "Spegel"; }
  if (title.includes("Iceberg")) { return "Iceberg"; }
  if (title.startsWith("The state of Go")) { return "Go"; }
  return title.length > 34 ? `${title.slice(0, 32)}…` : title;
}

function doorPriority(d) {
  if (d.paper.stale.length) { return 0; }
  if (d.affected && !d.covered) { return 1; }
  if (d.screen.kind === "behind" || d.screen.kind === "no_contact") { return 2; }
  if (d.affected) { return 3; }
  return 4;
}

// ---------------------------------------------------------------- keyed door rows

function ensureDoorRow(door) {
  const existing = doorRows.get(door);
  if (existing) { return existing; }
  const tr = document.createElement("tr");
  tr.dataset.door = door;
  const room = document.createElement("th");
  room.scope = "row";
  const selectBtn = document.createElement("button");
  selectBtn.type = "button";
  selectBtn.className = "room-select";
  selectBtn.addEventListener("click", () => {
    selectedDoor = door;
    renderSelection();
    loadSelectedSign(true);
  });
  room.append(selectBtn);
  const here = document.createElement("td");
  const screen = document.createElement("td");
  const paper = document.createElement("td");
  paper.className = "paper";
  const covered = document.createElement("td");
  const act = document.createElement("td");
  // Labels for the stacked phone layout, where the column headings are hidden.
  here.dataset.label = "Here"; screen.dataset.label = "Screen"; paper.dataset.label = "Sheet"; covered.dataset.label = "Door";
  act.className = "row-actions";
  const printBtn = document.createElement("button");
  printBtn.type = "button";
  printBtn.textContent = "Print sheet";
  printBtn.addEventListener("click", () => printSheet(door));
  const offBtn = document.createElement("button");
  offBtn.type = "button";
  offBtn.textContent = "Screen off";
  offBtn.addEventListener("click", async () => {
    const res = await api("POST", `/api/events/${encodeURIComponent(eventId)}/screen-off`, { door });
    if (res.status !== 200) { showError(res.data.error || "Could not record screen off."); }
    refresh();
  });
  const coverBtn = document.createElement("button");
  coverBtn.type = "button";
  coverBtn.textContent = "Screen covered";
  coverBtn.addEventListener("click", async () => {
    const isCovered = coverBtn.dataset.covered === "1";
    const endpoint = isCovered ? "screen-restored" : "screen-covered";
    const res = await api("POST", `/api/events/${encodeURIComponent(eventId)}/${endpoint}`, { door });
    if (res.status !== 200) { showError(res.data.error || "Could not update screen cover state."); }
    refresh();
  });
  act.append(printBtn, offBtn, coverBtn);
  tr.append(room, here, screen, paper, covered, act);
  const entry = { tr, selectBtn, here, screen, paper, covered, printBtn, offBtn, coverBtn };
  doorRows.set(door, entry);
  return entry;
}

function chooseSelectedDoor() {
  if (selectedDoor && state.doors.some((d) => d.door === selectedDoor)) {
    return;
  }
  const stale = state.doors.find((d) => d.paper.stale.length);
  const closedRoom = state.closures && state.closures[0] && state.doors.find((d) => d.door === state.closures[0].room);
  const uncovered = state.doors.find((d) => d.affected && !d.covered);
  const sandB = state.doors.find((d) => d.door === "UD2.218A");
  selectedDoor = (stale && stale.door) || (closedRoom && closedRoom.door) || (uncovered && uncovered.door)
    || (sandB && sandB.door) || (state.doors[0] && state.doors[0].door) || null;
}

const observed = (event, sheet, version) => JSON.stringify([event, sheet, version]);
const validVersion = (v) => Number.isInteger(v) && v >= 0;
let removalDraft = null;
let removalBusy = false;
let removalSeq = 0;

function beginRemoval(event, sheet, version) {
  if (!validVersion(version)) { return; }
  removalDraft = { target: observed(event, sheet, version), event, sheet,
                   version, key: newKey(), invalid: false, announced: false, payload: null, text: "" };
}

function invalidateChangedDraft(event, sheet, version) {
  if (removalDraft && removalDraft.target !== observed(event, sheet, version)) {
    removalDraft.invalid = true;
  }
}

function clearRemovalDraft() {
  removalDraft = null;
  removalBusy = false;
  $("desk-sheet-discarded").hidden = true;
  $("desk-sheet-discarded").textContent = "";
  $("desk-sheet-recheck").hidden = true;
  $("desk-sheet-reason").disabled = false;
  $("desk-sheet-remove").querySelector("button[type='submit']").disabled = false;
}

function renderSelection() {
  for (const [door, entry] of doorRows) {
    entry.tr.classList.toggle("selected-door", door === selectedDoor);
  }
  const d = state && state.doors.find((x) => x.door === selectedDoor);
  const ticketTitle = $("ticket-title");
  const ticketExplain = $("ticket-explain");
  const ticketBox = $("selected-ticket");
  const removeForm = $("desk-sheet-remove");
  const submitBtn = removeForm.querySelector("button[type='submit']");
  const pickWrap = $("desk-sheet-pick-wrap");
  const pick = $("desk-sheet-pick");
  if (!d) {
    ticketBox.className = "paper-ticket";
    ticketTitle.textContent = "No sheet posted";
    ticketExplain.textContent = "A print request alone cannot confirm that paper is up.";
    removeForm.hidden = true;
    removeForm.dataset.sheet = "";
    removeForm.dataset.currentVersion = "";
    pickWrap.hidden = true;
    return;
  }
  if (d.paper.stale.length) {
    ticketBox.className = "paper-ticket stale";
    ticketTitle.textContent = `${d.paper.stale.join(", ")} · Old sheet posted`;
    ticketExplain.textContent = "Printed for an earlier update. Remove it from the door and report the 4-character code, or record removal at the desk with a reason.";
    removeForm.hidden = false;
    pickWrap.hidden = d.paper.stale.length <= 1;
    const prevChoices = [...pick.options].map((o) => o.value);
    if (prevChoices.length !== d.paper.stale.length || prevChoices.some((v, i) => v !== d.paper.stale[i])) {
      const keep = d.paper.stale.includes(pick.value) ? pick.value : d.paper.stale[0];
      pick.replaceChildren(...d.paper.stale.map((sid) => new Option(sid, sid)));
      pick.value = keep;
    }
    const sid = d.paper.stale.length > 1 ? pick.value : d.paper.stale[0];
    const curVer = state && state.sheet_versions ? state.sheet_versions[sid] : undefined;
    removeForm.dataset.sheet = sid;
    removeForm.dataset.currentVersion = validVersion(curVer) ? String(curVer) : "";
    invalidateChangedDraft(eventId, sid, curVer);
    if (removalDraft && removalDraft.invalid) {
      submitBtn.disabled = true;
      $("desk-sheet-reason").disabled = true;
      $("desk-sheet-recheck").hidden = false;
      $("desk-sheet-discarded").hidden = false;
      $("desk-sheet-discarded").textContent = `Discarded note (not sent): ${removalDraft.text || $("desk-sheet-reason").value}`;
      if (!removalDraft.announced) {
        removalDraft.announced = true;
        $("ticket-result").textContent = "This posting changed. Check the door again.";
      }
    } else {
      submitBtn.disabled = removalBusy || !validVersion(curVer);
      $("desk-sheet-reason").disabled = removalBusy;
      $("desk-sheet-recheck").hidden = true;
      $("desk-sheet-discarded").hidden = true;
    }
  } else if (d.paper.posted.length) {
    ticketBox.className = "paper-ticket";
    ticketTitle.textContent = `${d.paper.posted.join(", ")} · Sheet up`;
    ticketExplain.textContent = "A volunteer recorded posting this sheet for the current update.";
    invalidateChangedDraft(eventId, "", -1);
    removeForm.hidden = true;
    removeForm.dataset.sheet = "";
    removeForm.dataset.currentVersion = "";
    pickWrap.hidden = true;
  } else {
    ticketBox.className = "paper-ticket";
    ticketTitle.textContent = "No sheet posted";
    ticketExplain.textContent = "A print request alone cannot confirm that paper is up.";
    invalidateChangedDraft(eventId, "", -1);
    removeForm.hidden = true;
    removeForm.dataset.sheet = "";
    removeForm.dataset.currentVersion = "";
    pickWrap.hidden = true;
  }
}

$("desk-sheet-pick").addEventListener("change", () => {
  const sid = $("desk-sheet-pick").value;
  const curVer = state && state.sheet_versions ? state.sheet_versions[sid] : undefined;
  invalidateChangedDraft(eventId, sid, curVer);
  renderSelection();
});

$("desk-sheet-reason").addEventListener("input", () => {
  const val = $("desk-sheet-reason").value;
  const form = $("desk-sheet-remove");
  const sid = form.dataset.sheet;
  const ver = form.dataset.currentVersion === "" ? NaN : Number(form.dataset.currentVersion);
  if (!removalDraft) {
    if (val.trim() && !removalBusy) {
      beginRemoval(eventId, sid, ver);
      removalDraft.text = val;
    }
  } else if (!removalDraft.invalid) {
    if (!val.trim() && removalDraft.payload === null) {
      removalDraft = null;
    } else {
      removalDraft.text = val;
    }
  }
});

$("desk-sheet-recheck").addEventListener("click", () => {
  clearRemovalDraft();
  $("desk-sheet-reason").value = "";
  $("ticket-result").textContent = "";
  renderSelection();
  $("desk-sheet-reason").focus();
});

$("desk-sheet-remove").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (removalBusy) { return; }
  const form = e.currentTarget;
  const curSid = form.dataset.sheet;
  const curVer = state && state.sheet_versions ? state.sheet_versions[curSid] : undefined;
  if (removalDraft) { invalidateChangedDraft(eventId, curSid, curVer); }
  if (removalDraft && removalDraft.invalid) {
    renderSelection();
    return;
  }
  if (!removalDraft) {
    const raw = $("desk-sheet-reason").value.trim();
    if (!raw || !curSid || !validVersion(curVer)) { return; }
    beginRemoval(eventId, curSid, curVer);
    removalDraft.text = raw;
  }
  if (!removalDraft.payload) {
    const reason = $("desk-sheet-reason").value.trim();
    if (!reason) { return; }
    removalDraft.text = reason;
    removalDraft.payload = { action: "removed", reason, idem_key: removalDraft.key,
                             expected_version: removalDraft.version };
  }
  const draft = removalDraft;
  const mySeq = ++removalSeq;
  const myEvent = eventId;
  removalBusy = true;
  renderSelection();
  const { status, data } = await api(
    "POST",
    `/api/events/${encodeURIComponent(draft.event)}/sheets/${encodeURIComponent(draft.sheet)}/events`,
    draft.payload,
  );
  if (mySeq !== removalSeq || myEvent !== eventId) { return; }
  removalBusy = false;
  if (status === 200) {
    const shapeOk = data && typeof data.verdict === "string"
      && Number.isInteger(data.version) && typeof data.current_action === "string";
    if (!shapeOk) {
      $("ticket-result").textContent = "Not confirmed · unexpected response from server · retry";
    } else if (data.current_action !== "removed") {
      draft.invalid = true;
      draft.announced = true;
      $("ticket-result").textContent = "This posting changed. Check the door again.";
    } else {
      $("desk-sheet-reason").value = "";
      $("ticket-result").textContent = data.verdict === "duplicate"
        ? `Already recorded by the desk, without a check code: ${draft.sheet} taken down.`
        : `Recorded by the desk, without a check code: ${draft.sheet} taken down.`;
      clearRemovalDraft();
    }
  } else if (status === 409) {
    draft.invalid = true;
    draft.announced = true;
    $("ticket-result").textContent = data && data.error
      ? `${data.error} Check the door again.`
      : "This posting changed. Check the door again.";
  } else if (status === 0 || status >= 500) {
    $("ticket-result").textContent = "Not confirmed · retry to resend the same report.";
  } else {
    $("ticket-result").textContent = (data && data.error) || `Could not record removal (${status}).`;
  }
  renderSelection();
  refresh();
});

async function loadSelectedSign(force = false) {
  if (!state || !selectedDoor) { return; }
  const d = state.doors.find((x) => x.door === selectedDoor);
  if (!d) { return; }
  const key = `${eventId}:${selectedDoor}:${state.head}:${d.required_rev}:${state.event_time.slice(0, 16)}`;
  if (!force && key === lastSignKey) { return; }
  lastSignKey = key;
  if (signAbort) { signAbort.abort(); }
  signAbort = new AbortController();
  const token = begin("sign");
  const { status, data, aborted } = await api("GET", `/api/doors/${encodeURIComponent(eventId)}/${encodeURIComponent(selectedDoor)}/preview`, undefined, signAbort.signal);
  if (aborted || status !== 200 || !isCurrent(token)) { return; }
  const card = data.card;
  $("sign-room").textContent = card.door_label === card.door ? card.door : `${card.door} (${card.door_label})`;
  const paused = d.screen.kind === "behind" || d.screen.kind === "no_contact";
  $("sign-meta").textContent = paused
    ? `Screen last reported update ${d.reported_rev ?? "—"} · needs ${d.required_rev}`
    : `Update ${card.door_rev}`;
  const banner = $("sign-banner");
  if (card.unavailable && card.unavailable.length) {
    banner.hidden = false;
    banner.textContent = `Room unavailable · ${card.unavailable.map(([s, e]) => `${hhmm(s)}–${hhmm(e)}`).join(", ")}`;
  } else if (d.paper.stale.length) {
    banner.hidden = false;
    banner.textContent = `Old sheet still up: ${d.paper.stale.join(", ")}`;
  } else {
    banner.hidden = true;
  }
  const routes = [];
  const fullTitles = [];
  for (const g of card.grouped || []) {
    routes.push([`${g.track} · all talks`, `${g.to_room}${g.same_times ? " (same times)" : ""}`]);
    fullTitles.push(`The ${g.track} devroom is now in ${g.to_room}`);
  }
  const stateRank = { started: 0, go_to: 1, on_hold: 2, not_listed: 3, ended: 4 };
  const orderedRedirects = [...(card.redirects || [])].sort((a, b) =>
    (stateRank[a.state] ?? 5) - (stateRank[b.state] ?? 5)
    || String(a.to_start || "").localeCompare(String(b.to_start || ""))
    || shortTitle(a.title).localeCompare(shortTitle(b.title)));
  for (const r of orderedRedirects) {
    const dest = r.to_room ? `${r.to_room}${r.to_start ? ` · ${hhmm(r.to_start)}` : ""}` : r.state;
    const label = `${shortTitle(r.title)}${r.to_start ? ` · ${hhmm(r.to_start)}` : ""}`;
    routes.push([label, dest]);
    fullTitles.push(`${r.title} → ${dest}`);
  }
  if (!routes.length && card.here && card.here.length) {
    const x = card.here[0];
    routes.push([`${shortTitle(x.title)} · ${hhmm(x.start)}`, "Here"]);
    fullTitles.push(`${x.title} · ${hhmm(x.start)} (here)`);
  }
  $("sign-routes").replaceChildren(...routes.map(([lbl, dest]) => {
    const row = document.createElement("div");
    row.className = "sign-route";
    const arrow = document.createElement("span");
    arrow.className = "sign-arrow";
    arrow.setAttribute("aria-hidden", "true");
    arrow.textContent = "→";
    const text = document.createElement("div");
    const sm = document.createElement("small");
    sm.textContent = lbl;
    const st = document.createElement("strong");
    st.textContent = dest;
    text.append(sm, st);
    row.append(arrow, text);
    return row;
  }));
  $("sign-full").hidden = fullTitles.length === 0;
  $("sign-full-list").replaceChildren(...fullTitles.map((t) => {
    const li = document.createElement("li");
    li.textContent = t;
    return li;
  }));
  $("sign-foot").textContent = card.more_count
    ? `+${card.more_count} more on the door page · preview only`
    : (routes.length ? "Preview of what this door should show" : "No changes at this door");
}

// ---------------------------------------------------------------- rendering

function renderState() {
  $("event-name").textContent = state.name || "Event";
  $("event-mode").textContent = state.mode || "";
  $("go-live").hidden = state.mode !== "rehearsal";
  $("tamper-open").hidden = state.mode !== "sandbox";  // never offered on a real event's history
  $("restart-server").hidden = !state.supervised;  // a real restart needs the supervisor (--supervised)
  $("anchor-line").textContent = state.anchor
    ? `History checkpoint ${state.anchor}: write it down; later, python tools/audit_db.py --anchor checks that `
      + "the history was not rewritten after this moment (it needs anchor.key from the data folder)."
    : "";
  renderNaive();
  $("scenario").textContent = state.labels.scenario;
  $("clock").textContent = state.replay_now ? `REPLAY ${hhmm(state.event_time)}` : `LIVE ${hhmm(state.event_time)}`;
  $("advance").hidden = !state.replay_now;
  chooseSelectedDoor();

  const pinDrill = Boolean(window.wdDrillActive) && state.doors.some((d) => d.door === "UD2.218A");
  const sorted = [...state.doors].sort((a, b) => {
    if (pinDrill) {
      if (a.door === "UD2.218A") { return -1; }
      if (b.door === "UD2.218A") { return 1; }
    }
    return doorPriority(a) - doorPriority(b) || (a.door < b.door ? -1 : 1);
  });
  const tbody = $("doors");
  const liveSet = new Set(sorted.map((d) => d.door));
  for (const [door, entry] of doorRows) {
    if (!liveSet.has(door)) {
      entry.tr.remove();
      doorRows.delete(door);
    }
  }
  const orderedNodes = [];
  for (const d of sorted) {
    const entry = ensureDoorRow(d.door);
    entry.selectBtn.textContent = d.label === d.door ? d.door : `${d.door} (${d.label})`;
    entry.here.textContent = d.here.length ? d.here.map((x) => `${shortTitle(x.title)} · ${hhmm(x.start)}`).join("; ") : "—";
    if (d.has_screen === false) {
      entry.screen.className = "screen wait";
      entry.screen.textContent = "No screen (paper only)";
      entry.coverBtn.hidden = true;
      entry.offBtn.hidden = true;
    } else {
      entry.offBtn.hidden = false;
      const [cls, words] = screenWords(d.screen);
      // Plain words for which update the door needs and which one its screen last showed.
      let txt = d.reported_rev === null || d.reported_rev === undefined
        ? `${words} · needs update ${d.required_rev}`
        : (d.reported_rev === d.required_rev ? `${words} · update ${d.required_rev}`
          : `${words} · needs update ${d.required_rev}, showing ${d.reported_rev}`);
      if (d.screen.age_s !== null && d.screen.age_s !== undefined && d.screen.kind !== "quiet") {
        txt += ` · ${Math.max(0, Math.round(d.screen.age_s))}s`;
      }
      if (d.screen_covered) {
        txt = "Screen covered · current paper required";
      } else {
        if (d.needs_post_restore_receipt) { txt += " · cover removed, waiting for fresh report"; }
        if (d.screen_off_confirmed) { txt += " · switched off"; }
      }
      if (d.screen.source === "wall") { txt += " · desk wall tile"; }
      entry.screen.className = `screen ${d.screen_covered ? "bad" : cls}`;
      entry.screen.textContent = txt;
      entry.coverBtn.hidden = false;
      entry.coverBtn.dataset.covered = d.screen_covered ? "1" : "0";
      entry.coverBtn.textContent = d.screen_covered ? "Cover removed" : "Screen covered";
    }
    if (d.paper.stale.length) {
      entry.paper.className = "paper stale";
      entry.paper.textContent = `⚠ OLD SHEET STILL UP · ${d.paper.stale.join(", ")} · remove it`;
    } else if (d.paper.posted.length) {
      entry.paper.className = "paper up";
      entry.paper.textContent = `Sheet up (${d.paper.posted.join(", ")})`;
    } else {
      entry.paper.className = "paper";
      entry.paper.textContent = "—";
    }
    if (d.paper.stale.length) {
      entry.covered.className = "covered-no";
      entry.covered.textContent = "Not covered";
    } else if (d.affected) {
      entry.covered.className = d.covered ? "covered-ok" : "covered-no";
      entry.covered.textContent = d.covered ? "Covered" : "Not covered";
    } else {
      entry.covered.className = "";
      entry.covered.textContent = "—";
    }
    orderedNodes.push(entry.tr);
  }
  // Only reorder DOM if order actually changed, so activeElement focus survives polls.
  let sameOrder = tbody.children.length === orderedNodes.length;
  if (sameOrder) {
    for (let i = 0; i < orderedNodes.length; i += 1) {
      if (tbody.children[i] !== orderedNodes[i]) { sameOrder = false; break; }
    }
  }
  if (!sameOrder) {
    const focused = document.activeElement;
    const keepFocus = focused && tbody.contains(focused);
    tbody.replaceChildren(...orderedNodes);
    if (keepFocus) { focused.focus({ preventScroll: true }); }
  }

  const last = state.history[state.history.length - 1];
  $("problem-meta").textContent = `${state.mode || ""} · ${selectedDoor || "—"} · ${hhmm(state.event_time)} · update ${state.head}`;
  $("happening").textContent = state.head === 1 ? "Nothing has changed yet." : `Update ${last.update}: ${last.reason}`;
  $("incident").textContent = state.head === 1 ? "" : (state.closed ? "All doors done" : "Not done yet");
  $("incident").className = state.closed ? "incident done" : "incident open";
  const site = state.static_site;
  $("site-status").textContent = !site ? "" : site.out_of_date
    ? `Website copy is out of date (last generated: update ${site.last_generated}). Publish it again and upload it.`
    : `Website copy is current (update ${site.last_generated}).`;
  $("site-status").className = site && site.out_of_date ? "site-status stale" : "site-status";
  const rb = $("restart-banner");
  if (state.restart) {
    const k = state.restart.kept;
    const sheetsTxt = k.sheets_up.length ? `${k.sheets_up.length} sheet${k.sheets_up.length === 1 ? "" : "s"} up (${k.sheets_up.join(", ")})` : "no sheets up";
    const needTxt = state.restart.needs_fresh_report.length ? state.restart.needs_fresh_report.join(", ") : "none";
    rb.textContent = `Restarted at ${hhmm(state.restart.at)} · kept: ${k.updates} updates, ${sheetsTxt}, ${k.history_rows} history rows · screens must report again: ${needTxt}`;
    rb.hidden = false;
  } else {
    rb.hidden = true;
  }
  $("why-open").hidden = state.actions.length === 0;
  $("todo").replaceChildren(...state.actions.map((a) => { const li = document.createElement("li"); li.textContent = a; return li; }));
  if (!$("lose-room").options.length) {
    $("lose-room").replaceChildren(...state.doors.map((d) => new Option(d.door, d.door)));
    if (state.mode === "sandbox" && state.doors.some((d) => d.door === "UD2.120")) {
      $("lose-room").value = "UD2.120";
    }
  }
  const go = state.sessions.find((x) => x.title === "The state of Go");
  $("try").hidden = !go;
  if (go && !$("try-title").textContent) {
    $("try-title").textContent = go.title;
    $("try-demand").value = go.demand || 340;
    $("try-slider").value = go.demand || 340;
  }
  renderSelection();
  loadSelectedSign(false);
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

function renderPreview(p, diffHash = null, keepResult = false) {
  currentPreview = p;
  renderOwnPlan(p);
  const ideas = (p.outcome && p.outcome.suggestions) || [];
  $("suggest").hidden = ideas.length === 0;
  $("suggest-list").replaceChildren(...ideas.map((t) => { const li = document.createElement("li"); li.textContent = t; return li; }));
  currentDiffHash = diffHash;
  renderDemands(p);
  const o = p.outcome;
  $("preview").hidden = false;
  $("preview-kind").textContent = outcomeLabel(o);
  const affectedMap = new Map((p.affected || []).map((a) => [a.guid, a.demand]));
  const roomsMap = new Map((state.rooms || []).map((r) => [r.id, r.seats]));
  $("preview-moves").replaceChildren(...o.moves.map((m) => {
    const tr = document.createElement("tr");
    const s = state.sessions.find((x) => x.guid === m.guid);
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

function renderDecision(o) {
  renderSeatsNeeded(o);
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
                  overrideText || null, true);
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
    const res = await fetch(appUrl(data.url), { headers: { "X-Operator-Key": KEY } });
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

async function preview(closures, demands, reopen = [], overrideReason = null, keepResult = false) {
  invalidatePreview("preview");
  lastClosureRequest = { closures, reopen, demands };
  const token = begin("preview");
  previewAbort = new AbortController();
  const body = { closures, demands, reopen };
  if (overrideReason) { body.notice_override_reason = overrideReason; }
  const { status, data, aborted } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/preview`,
                                              body, previewAbort.signal);
  if (aborted || !isCurrent(token)) { return; }
  if (status === 200) { renderPreview(data, null, keepResult); } else { showError(data.error || `Preview failed (${status})`); }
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

function rebuildReopenCheckboxes() {
  const closed = [...new Set(((state && state.closures) || []).map((c) => c.room))];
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

$("lose-open").addEventListener("click", () => {
  $("lose-form").hidden = !$("lose-form").hidden;
  if (!$("lose-from").value) { $("lose-from").value = "10:30"; $("lose-to").value = "11:00"; }
  if (!$("lose-form").hidden) {
    rebuildReopenCheckboxes();
    $("lose-room").focus();
  }
});

for (const id of ["lose-room", "lose-from", "lose-to"]) {
  $(id).addEventListener("input", () => invalidatePreview("edit"));
  $(id).addEventListener("change", () => invalidatePreview("edit"));
}

$("lose-form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (!state) { showError("Still loading the event. Try again in a moment."); return; }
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
    $("publish-result").textContent = (status === 503 && data && data.error)
      ? data.error
      : "Not confirmed · check connection and retry.";
    syncPublishButton();
    return;
  }
  publishKeys.delete(intent);
  if (status === 200) {
    $("publish-result").textContent = data.kind === "unchanged"
      ? "No changes to publish."
      : `Published as update ${data.revision}.`;
    $("lose-form").hidden = true;
    invalidatePreview("write");
    await refresh();
    rebuildReopenCheckboxes();
    // Highlight the most urgent affected door after publish.
    selectedDoor = null;
    chooseSelectedDoor();
    renderSelection();
    loadSelectedSign(true);
  } else {
    $("publish-result").textContent = `${data.reason || data.error || `Publish failed (${status})`} `;
    syncPublishButton();
  }
});

// ---------------------------------------------------------------- tools actions

$("wall-open").addEventListener("click", () => {
  wallOpened = true;
  $("wall-wrap").hidden = false;
  $("wall-frame").hidden = false;
  if (!$("wall-frame").src && eventId) {
    $("wall-frame").src = appUrl(`/wall#event=${encodeURIComponent(eventId)}&k=${encodeURIComponent(KEY)}`);
  }
});

$("print-all").addEventListener("click", async () => {
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/start-of-day`,
                                     { day: state.event_day });
  if (status !== 200) { showError(data.error || "Could not create the sheets."); return; }
  try {
    const responses = await Promise.all(data.sheets.map((s) =>
      fetch(appUrl(s.url), { headers: { "X-Operator-Key": KEY } })));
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
    const res = await fetch(appUrl(`/api/events/${encodeURIComponent(eventId)}/schedule.xml`),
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
    const res = await fetch(appUrl(`/report/${encodeURIComponent(eventId)}`), { headers: { "X-Operator-Key": KEY } });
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
  openOrLink(appUrl(data.url), "Open volunteer view");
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
  if (signAbort) { signAbort.abort(); signAbort = null; }
  invalidate("event");
  eventId = id;
  sessionStorage.setItem("wd-event", id);
  state = null;
  selectedDoor = null;
  lastSignKey = "";
  currentPreview = null;
  currentDiffHash = null;
  lastClosureRequest = null;
  overrideText = "";
  wallOpened = false;
  explicitDemands.clear();
  publishKeys.clear();
  publishBusy = false;
  doorRows.clear();
  $("doors").replaceChildren();
  $("wall-frame").removeAttribute("src");
  $("wall-wrap").hidden = true;
  $("wall-frame").hidden = true;
  $("preview").hidden = true;
  $("publish").hidden = true;
  $("publish-result").textContent = "";
  removalSeq += 1;
  clearRemovalDraft();
  $("desk-sheet-reason").value = "";
  $("ticket-result").textContent = "";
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
  if (typeof window.wdRefreshDrill === "function") { window.wdRefreshDrill(); }
  refresh();
}
$("event-switch").addEventListener("change", () => switchTo($("event-switch").value));

$("go-live").addEventListener("click", () => {
  $("tools").open = true;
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
    res = await fetch(appUrl("/api/events/import"), { method: "POST", headers: { "X-Operator-Key": KEY }, body: form });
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
    res = await fetch(appUrl(`/api/events/${encodeURIComponent(eventId)}/reimport`),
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

// ---------------------------------------------------------------- polling and lost-contact banner

async function refresh() {
  if (!eventId) {
    const token = begin("events");
    const { status, data } = await api("GET", "/api/events");
    if (status !== 200 || !isCurrent(token)) return;
    eventId = data.events && data.events[0] && data.events[0].id;
    if (eventId) {
      sessionStorage.setItem("wd-event", eventId);
      if (typeof window.wdRefreshDrill === "function") { window.wdRefreshDrill(); }
    }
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
  if (status === 404 && eventId) {
    // The remembered event is gone (a fresh database, or the live demo was reset): start from the first event.
    sessionStorage.removeItem("wd-event");
    eventId = null;
    state = null;
    refresh();
    return;
  }
  if (status === 200) {
    // Drop a preview only when it is stale: made on an earlier update than the one now published. A preview
    // requested right after this desk's own save is already based on the new head and stays.
    const stalePreview = currentPreview && currentPreview.base_rev !== data.head;
    if (prevHead !== null && data.head !== prevHead && publishKeys.size === 0 && stalePreview) {
      invalidatePreview("head");
    }
    state = data;
    renderState();
    renderHeld();
    if (wallOpened && !$("wall-frame").src) {
      $("wall-frame").src = appUrl(`/wall#event=${encodeURIComponent(eventId)}&k=${encodeURIComponent(KEY)}`);
    }
  }
}

async function health() {
  try {
    const res = await fetch(appUrl("/api/health"), { cache: "no-store" });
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
window.wdRerenderDesk = () => { if (state) { renderState(); } };
setInterval(() => { if ($("lost").hidden) refresh(); }, 2000);
setInterval(health, 2000);

// "Check the history yourself": the independent auditor (it imports nothing from Wrong Door) on a copy.
$("audit-open").addEventListener("click", async () => {
  $("tamper").hidden = false;
  $("tamper-out").textContent = "Copying the history and running the independent auditor…";
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/audit`, {});
  if (status !== 200) { $("tamper-out").textContent = data.error || `Could not run the auditor (${status}).`; return; }
  $("tamper-out").textContent = "$ python tools/audit_db.py copy.db   (this checker imports nothing from Wrong Door)\n"
    + `${data.report}\n(exit ${data.exit_code})`;
});

// "Try to break the history": the server changes one byte in a copy and runs the independent auditor on it.
$("tamper-open").addEventListener("click", async () => {
  $("tamper").hidden = false;
  $("tamper-out").textContent = "Changing one character in a copy and running the auditor…";
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/tamper-demo`, {});
  if (status !== 200) { $("tamper-out").textContent = data.error || `Could not run the demonstration (${status}).`; return; }
  $("tamper-out").textContent =
    `Changed ${data.table} row chain_seq ${data.chain_seq}, column ${data.column}: ` +
    `"${data.before}" -> "${data.after}" (one bit, in a copy; your real history was not touched).\n\n` +
    `$ python tools/audit_db.py copy.db\n${data.report}\n(exit ${data.exit_code})`;
});

// ---------------------------------------------------------------- try your own moves (J2)
// A person plans the same closure by hand; the server checks it by the same rules and against the proof.

const ownRows = new Map();  // guid -> select

function ownRow(guid) {
  if (ownRows.has(guid)) return;
  const talk = state.sessions.find((x) => x.guid === guid);
  if (!talk) return;
  const tr = document.createElement("tr");
  const th = document.createElement("th"); th.scope = "row"; th.textContent = `${talk.title} · ${hhmm(talk.start)}`;
  const td = document.createElement("td");
  const sel = document.createElement("select");
  sel.setAttribute("aria-label", `New room for ${talk.title}`);
  for (const r of state.rooms) { sel.append(new Option(r.id === talk.room ? `${r.id} (stays)` : r.id, r.id)); }
  sel.value = talk.room;
  td.append(sel); tr.append(th, td);
  $("own-rows").append(tr);
  ownRows.set(guid, sel);
}

function renderOwnPlan(p) {
  const closure = Boolean(lastClosureRequest) && Array.isArray(p.affected);
  $("own-plan").hidden = !closure;
  ownRows.clear();
  $("own-rows").replaceChildren();
  $("own-result").textContent = "";
  if (!closure) return;
  for (const a of p.affected) ownRow(a.guid);
  const others = state.sessions.filter((x) => x.status === "scheduled" && !ownRows.has(x.guid));
  $("own-add").replaceChildren(...others.map((x) => new Option(x.title, x.guid)));
}

$("own-add-go").addEventListener("click", () => {
  if ($("own-add").value) { ownRow($("own-add").value); $("own-add").selectedOptions[0].remove(); }
});

$("own-check").addEventListener("click", async () => {
  if (!lastClosureRequest) return;
  const moves = [...ownRows].map(([guid, sel]) => ({ guid, to_room: sel.value }));
  $("own-result").textContent = "Checking…";
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(eventId)}/check-plan`, {
    closures: lastClosureRequest.closures, reopen: lastClosureRequest.reopen,
    demands: lastClosureRequest.demands || {}, moves,
  });
  if (status !== 200) { $("own-result").textContent = data.error || `Could not check the plan (${status}).`; return; }
  const lines = [];
  if (data.status === "invalid") {
    lines.push("Refused. This plan breaks a rule:", ...data.violations.map((v) => `· ${v}`));
  } else if (data.status === "suboptimal") {
    lines.push(`Valid, but ${data.manual_moves} moves; the proven minimum is ${data.optimal_moves}.`,
               "The plan above is that minimum.");
  } else if (data.status === "optimal") {
    lines.push(`Valid and as good as it gets: ${data.manual_moves} moves, the proven minimum.`);
  } else {
    lines.push("Valid. The planner could not prove a minimum for this closure in time, so it cannot compare.");
  }
  $("own-result").replaceChildren(...lines.map((t) => { const el = document.createElement("p"); el.textContent = t; return el; }));
});

// ---------------------------------------------------------------- naive board comparison (J3, sandbox only)
// The same three rules a simple status board would use, computed by the server from the same ledger.
function renderNaive() {
  const cmp = state.naive_comparison;
  $("naive-wrap").hidden = !cmp;
  const on = Boolean(cmp) && $("naive-toggle").checked;
  $("naive-banner").hidden = !on;
  if (!on) return;
  const word = (closed) => (closed ? "closed" : "open");
  $("naive-banner").className = `naive-banner ${cmp.discrepancy ? "naive-wrong" : ""}`;
  $("naive-banner").textContent = cmp.discrepancy
    || `Naive board: ${word(cmp.naive_closed)} · Wrong Door: ${word(cmp.wrong_door_closed)} (they agree right now).`;
}
$("naive-toggle").addEventListener("change", renderNaive);

// Real process restart (loopback operator only): exits 75 and the supervisor restarts on the same port.
$("restart-server").addEventListener("click", () => {
  $("restart-status").textContent = "";
  $("restart-confirm-box").hidden = false;
});
$("restart-cancel").addEventListener("click", () => {
  $("restart-confirm-box").hidden = true;
});
$("restart-confirm").addEventListener("click", async () => {
  $("restart-confirm").disabled = true;
  $("restart-status").textContent = "Restarting server…";
  const { status, data } = await api("POST", "/api/restart", {});
  if (status !== 202) {
    $("restart-confirm").disabled = false;
    $("restart-status").textContent = (data && data.error) || `Could not restart (${status}).`;
    return;
  }
  await new Promise((resolve) => setTimeout(resolve, 300));
  const deadline = Date.now() + 20000;
  while (Date.now() < deadline) {
    const h = await api("GET", "/api/health");
    if (h.status === 200) { break; }
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  $("restart-confirm").disabled = false;
  $("restart-confirm-box").hidden = true;
  $("restart-status").textContent = "";
  await refresh();
});
