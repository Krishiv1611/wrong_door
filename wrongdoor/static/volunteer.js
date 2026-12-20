// Volunteer view: what needs doing at the doors, and reports of what was done.
// Three separate client states (A1): observation (pinned on lookup/recheck), pending (immutable until
// validated reply; replayed only via #sheet-retry), and the visible form inputs.
import { requestKey } from "./request-key.js";
import { appUrl } from "./base.js";

const params = new URLSearchParams(location.hash.slice(1));
if (params.get("token")) {
  sessionStorage.setItem("wd-vol", JSON.stringify({ event: params.get("event"), token: params.get("token") }));
  history.replaceState(null, "", location.pathname);
}
const { event: ev, token } = JSON.parse(sessionStorage.getItem("wd-vol") || "{}");
const $ = (id) => document.getElementById(id);
const headers = { "Content-Type": "application/json", "X-Volunteer-Token": token || "" };

let sheetVersions = {};
let sheetStates = {}; // canonical upper ID -> "posted" | "not_posted"
let screenSeqs = {};
let tasksLoaded = false;
let loadSeq = 0;
let submitter = "posted";
let inFlight = false;
let observation = null; // { event, sheetId, version, state, stale, announced }
let pending = null; // { action, sheetId, idemKey, payload }

function roomFromSheet(sheetId) {
  const m = /^S-(.+)-\d+-\d+$/i.exec(sheetId.trim());
  return m ? m[1] : "the door";
}

function revFromSheet(sheetId) {
  const m = /^S-.+-(\d+)-\d+$/i.exec(sheetId.trim());
  return m ? m[1] : "?";
}

function lookupSheet(sheetId) {
  const target = sheetId.trim().toUpperCase();
  if (!target) { return null; }
  for (const [sid, v] of Object.entries(sheetVersions)) {
    if (sid.toUpperCase() === target && Number.isInteger(v) && v >= 0) {
      return { id: sid, version: v, state: sheetStates[sid.toUpperCase()] || "not_posted" };
    }
  }
  return null;
}

function pinObservation(info) {
  observation = {
    event: ev, sheetId: info.id, version: info.version,
    state: info.state, stale: false, announced: false,
  };
}

function renderUI() {
  const removeBtn = $("sheet-form").querySelector('button[value="removed"]');
  const postBtn = $("sheet-form").querySelector('button[value="posted"]');
  const retryBtn = $("sheet-retry");
  const recheckBtn = $("sheet-recheck");
  const ctx = $("sheet-context");
  if (observation) {
    const label = observation.state === "posted" ? "posted" : "not posted";
    ctx.hidden = false;
    ctx.textContent = `${roomFromSheet(observation.sheetId)} · update ${revFromSheet(observation.sheetId)} · observed ${label} (v${observation.version})`;
  } else {
    const info = lookupSheet($("sheet-id").value);
    if (tasksLoaded && info) {
      const label = info.state === "posted" ? "posted" : "not posted";
      ctx.hidden = false;
      ctx.textContent = `${roomFromSheet(info.id)} · update ${revFromSheet(info.id)} · current ${label} (v${info.version})`;
    } else {
      ctx.hidden = true;
      ctx.textContent = "";
    }
  }
  const hasPending = Boolean(pending);
  const isStale = Boolean(observation && observation.stale && !hasPending);
  removeBtn.disabled = inFlight || hasPending || isStale;
  postBtn.disabled = inFlight || hasPending || isStale;
  retryBtn.hidden = !hasPending;
  retryBtn.disabled = inFlight;
  recheckBtn.hidden = !isStale;
  recheckBtn.disabled = inFlight;
}

function checkObservation() {
  if (!observation || pending) { return; }
  const cur = lookupSheet(observation.sheetId);
  if (!cur || cur.version !== observation.version || cur.state !== observation.state) {
    observation.stale = true;
    if (!observation.announced) {
      observation.announced = true;
      $("sheet-result").textContent = cur && cur.state === "posted"
        ? "This sheet was posted again. Check the door before removing it."
        : "This sheet changed. Check the door again.";
    }
  }
}

function parseJsonSafe(raw) {
  try {
    return raw ? JSON.parse(raw) : null;
  } catch (err) {
    return null;
  }
}

async function load() {
  if (!ev || !token) { $("status").textContent = "Ask the desk for a volunteer link."; return; }
  const seq = ++loadSeq;
  let res;
  try {
    res = await fetch(appUrl(`/api/vol/${encodeURIComponent(ev)}/tasks`), { headers, cache: "no-store" });
  } catch (err) {
    if (seq !== loadSeq) { return; }
    $("status").textContent = "Can't reach the desk right now. Your next retry will keep the same intent.";
    return;
  }
  if (seq !== loadSeq) { return; }
  if (!res.ok) { $("status").textContent = "This link no longer works. Ask the desk for a new one."; return; }
  const raw = await res.text().catch(() => "");
  const body = parseJsonSafe(raw);
  if (seq !== loadSeq || !body || !Array.isArray(body.tasks) || !Array.isArray(body.doors)) { return; }
  sheetVersions = body.sheet_versions || {};
  const nextStates = {};
  for (const d of body.doors) {
    for (const sid of (d.paper && d.paper.posted) || []) { nextStates[sid.toUpperCase()] = "posted"; }
    for (const sid of (d.paper && d.paper.stale) || []) { nextStates[sid.toUpperCase()] = "posted"; }
  }
  sheetStates = nextStates;
  screenSeqs = body.screen_seqs || {};
  tasksLoaded = true;
  $("status").textContent = body.closed ? "All doors done." : `${body.tasks.length} things to do.`;
  $("tasks").replaceChildren(...body.tasks.map((t) => {
    const li = document.createElement("li");
    li.textContent = t;
    return li;
  }));
  if (!$("screen-door").options.length) {
    $("screen-door").replaceChildren(...body.doors.map((d) => new Option(d.door, d.door)));
  }
  checkObservation();
  renderUI();
}

function handleIdChange() {
  if (pending || inFlight) { return; }
  const typed = $("sheet-id").value.trim().toUpperCase();
  // A stale observation blocks only its own sheet; typing another ID starts over instead of trapping the form.
  if (observation && observation.stale && observation.sheetId.toUpperCase() === typed) { return; }
  observation = null;
  if (tasksLoaded) {
    const info = lookupSheet($("sheet-id").value);
    if (info) { pinObservation(info); }
  }
  renderUI();
}

$("sheet-id").addEventListener("input", handleIdChange);
$("code").addEventListener("input", () => {
  if (pending || inFlight || (observation && observation.stale)) { return; }
  if (!observation && tasksLoaded) {
    const info = lookupSheet($("sheet-id").value);
    if (info) { pinObservation(info); }
  }
  renderUI();
});

$("sheet-recheck").addEventListener("click", async () => {
  if (inFlight) { return; }
  // Recheck replaces observation only; never edits pending.
  observation = null;
  $("sheet-result").textContent = "";
  await load();
  const info = lookupSheet($("sheet-id").value);
  if (info) { pinObservation(info); }
  renderUI();
  $("code").focus();
});

async function sendPending() {
  if (!pending || inFlight) { return; }
  const active = pending;
  inFlight = true;
  renderUI();
  const word = active.action === "removed" ? "removal" : "posting";
  $("sheet-result").textContent = `Confirming ${word} of ${active.sheetId} at ${roomFromSheet(active.sheetId)}…`;
  let res;
  try {
    res = await fetch(appUrl(`/api/vol/${encodeURIComponent(ev)}/sheet`), {
      method: "POST", headers, body: JSON.stringify(active.payload),
    });
  } catch (err) {
    inFlight = false;
    renderUI();
    $("sheet-result").textContent = "Not confirmed · check connection and tap Retry this report.";
    return;
  }
  let raw;
  try {
    raw = await res.text();
  } catch (err) {
    inFlight = false;
    renderUI();
    $("sheet-result").textContent = "Not confirmed · could not read reply · tap Retry this report.";
    return;
  }
  const body = parseJsonSafe(raw);
  inFlight = false;
  if (res.ok) {
    const sheetOk = !body || body.sheet_id === undefined
      || (typeof body.sheet_id === "string" && body.sheet_id.toUpperCase() === active.sheetId.toUpperCase());
    const validShape = body && sheetOk && typeof body.verdict === "string"
      && Number.isInteger(body.version) && typeof body.current_action === "string";
    if (!validShape) {
      $("sheet-result").textContent = "Not confirmed · unexpected response from server · tap Retry this report.";
    } else if (body.verdict === "recorded") {
      sheetVersions[active.sheetId] = body.version;
      sheetStates[active.sheetId.toUpperCase()] = body.current_action === "posted" ? "posted" : "not_posted";
      pending = null;
      observation = null;
      $("code").value = "";
      $("sheet-result").textContent = body.stale
        ? "Recorded · this sheet is old · take it down"
        : "Recorded. Thank you.";
    } else if (body.verdict === "duplicate") {
      if (body.current_action !== active.action) {
        pending = null;
        if (observation) { observation.stale = true; observation.announced = true; }
        $("sheet-result").textContent = "This sheet changed. Check the door again.";
      } else {
        sheetVersions[active.sheetId] = body.version;
        sheetStates[active.sheetId.toUpperCase()] = body.current_action === "posted" ? "posted" : "not_posted";
        pending = null;
        observation = null;
        $("code").value = "";
        $("sheet-result").textContent = "Already recorded.";
      }
    } else {
      $("sheet-result").textContent = "Not confirmed · unexpected response from server · tap Retry this report.";
    }
  } else if (res.status === 409) {
    pending = null;
    if (observation) { observation.stale = true; observation.announced = true; }
    $("sheet-result").textContent = (body && body.error)
      || "This sheet was posted again. Check the door before removing it.";
  } else if (res.status >= 500) {
    $("sheet-result").textContent = (body && body.error) || "Not confirmed · server error · tap Retry this report.";
  } else {
    pending = null;
    $("sheet-result").textContent = (body && body.error) || "Not confirmed · check the form and try again.";
  }
  renderUI();
  load();
}

$("sheet-retry").addEventListener("click", () => { sendPending(); });
$("sheet-form").addEventListener("click", (e) => { if (e.target.name === "action") submitter = e.target.value; });
$("sheet-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (inFlight || pending) { return; }
  const action = (e.submitter && e.submitter.value) || submitter;
  const typedId = $("sheet-id").value.trim();
  const code = $("code").value;
  const actor = $("actor").value;
  if (observation && observation.stale) {
    renderUI();
    return;
  }
  if (!observation || observation.sheetId.toUpperCase() !== typedId.toUpperCase()) {
    observation = null;
    let info = tasksLoaded ? lookupSheet(typedId) : null;
    if (!info) {
      await load();
      info = lookupSheet($("sheet-id").value);
    }
    if (!info) {
      $("sheet-result").textContent = "Unknown sheet. Check the ID printed at the top.";
      renderUI();
      return;
    }
    pinObservation(info);
  }
  checkObservation();
  if (observation.stale) {
    renderUI();
    return;
  }
  const key = requestKey();
  pending = {
    action, sheetId: observation.sheetId, idemKey: key,
    payload: {
      sheet_id: observation.sheetId, code, action, actor,
      idem_key: key, expected_version: observation.version,
    },
  };
  await sendPending();
});

let screenAction = "covered";
$("screen-form").addEventListener("click", (e) => { if (e.target.name === "screen_kind") screenAction = e.target.value; });
$("screen-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const kind = (e.submitter && e.submitter.value) || screenAction;
  const door = $("screen-door").value;
  const endpoint = kind === "off" ? "screen" : "screen-covered";
  const payload = { door, actor: $("actor").value };
  if (kind === "covered" && tasksLoaded) {
    payload.expected_seq = Number.isInteger(screenSeqs[door]) ? screenSeqs[door] : 0;
  }
  try {
    const res = await fetch(appUrl(`/api/vol/${encodeURIComponent(ev)}/${endpoint}`), {
      method: "POST", headers, body: JSON.stringify(payload),
    });
    const body = parseJsonSafe(await res.text());
    if (res.ok && body && body.ok === true
        && (kind === "off" || (typeof body.verdict === "string" && ["recorded", "duplicate"].includes(body.verdict)))) {
      $("screen-result").textContent = kind === "off"
        ? "Recorded switched off."
        : (body.verdict === "duplicate" ? "Already recorded covered." : "Recorded covered · current paper required.");
    } else if (res.status === 409) {
      $("screen-result").textContent = (body && body.error) || "This screen changed. Check the screen again.";
    } else {
      $("screen-result").textContent = (body && body.error) || "That did not work. Tell the desk.";
    }
  } catch (err) {
    $("screen-result").textContent = "Not confirmed · retry";
  }
  load();
});

load();
setInterval(load, 3000);
