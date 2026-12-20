// Volunteer view: what needs doing at the doors, and reports of what was done.
// Pins each sheet draft to the observed posting (event, canonical ID, state, version) and freezes retries (W1).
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
let draft = null; // { event, sheetId, version, observedState, key, invalid, announced, submitted, action, payload }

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

function renderDraftUI() {
  const removeBtn = $("sheet-form").querySelector('button[value="removed"]');
  const postBtn = $("sheet-form").querySelector('button[value="posted"]');
  const recheckBtn = $("sheet-recheck");
  const ctx = $("sheet-context");
  if (draft) {
    const label = draft.observedState === "posted" ? "posted" : "not posted";
    ctx.hidden = false;
    ctx.textContent = `${roomFromSheet(draft.sheetId)} · update ${revFromSheet(draft.sheetId)} · observed ${label} (v${draft.version})`;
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
  const blocked = Boolean(draft && draft.invalid && !draft.payload);
  removeBtn.disabled = inFlight || blocked;
  postBtn.disabled = inFlight || blocked;
  recheckBtn.hidden = !blocked;
}

function checkDraftAgainstState() {
  if (!draft || draft.submitted || draft.payload) { return; }
  const cur = lookupSheet(draft.sheetId);
  if (!cur || cur.version !== draft.version || cur.state !== draft.observedState) {
    draft.invalid = true;
    if (!draft.announced) {
      draft.announced = true;
      $("sheet-result").textContent = cur && cur.state === "posted"
        ? "This sheet was posted again. Check the door before removing it."
        : "This sheet changed. Check the door before continuing.";
    }
  }
}

function captureDraftIfKnown() {
  if (!tasksLoaded || inFlight) { return; }
  if (draft && (draft.payload || draft.invalid)) { return; }
  const info = lookupSheet($("sheet-id").value);
  if (!info) { return; }
  if (draft && draft.sheetId.toUpperCase() === info.id.toUpperCase()) { return; }
  draft = {
    event: ev, sheetId: info.id, version: info.version, observedState: info.state,
    key: requestKey(), invalid: false, announced: false, submitted: false, action: null, payload: null,
  };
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
  const body = parseJsonSafe(await res.text());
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
  checkDraftAgainstState();
  renderDraftUI();
}

$("sheet-id").addEventListener("input", () => {
  captureDraftIfKnown();
  renderDraftUI();
});
$("code").addEventListener("input", () => {
  if (!draft) { captureDraftIfKnown(); }
  renderDraftUI();
});
$("sheet-recheck").addEventListener("click", async () => {
  if (inFlight) { return; }
  draft = null;
  $("sheet-result").textContent = "";
  await load();
  renderDraftUI();
  $("code").focus();
});

$("sheet-form").addEventListener("click", (e) => { if (e.target.name === "action") submitter = e.target.value; });
$("sheet-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (inFlight) { return; }
  const action = (e.submitter && e.submitter.value) || submitter;
  const typedId = $("sheet-id").value.trim();
  const code = $("code").value;
  const actor = $("actor").value;
  if (!draft) {
    if (!tasksLoaded) {
      $("sheet-result").textContent = "Tasks have not loaded yet. Wait or refresh before reporting.";
      return;
    }
    const info = lookupSheet(typedId);
    if (!info) {
      $("sheet-result").textContent = action === "removed"
        ? "Unknown sheet. Check the ID printed at the top and refresh tasks."
        : "Unknown sheet. Check the ID printed at the top.";
      return;
    }
    draft = {
      event: ev, sheetId: info.id, version: info.version, observedState: info.state,
      key: requestKey(), invalid: false, announced: false, submitted: false, action: null, payload: null,
    };
  }
  if (draft.invalid && !draft.payload) {
    renderDraftUI();
    return;
  }
  if (!draft.payload) {
    checkDraftAgainstState();
    if (draft.invalid) {
      renderDraftUI();
      return;
    }
    draft.action = action;
    draft.payload = {
      sheet_id: draft.sheetId, code, action, actor,
      idem_key: draft.key, expected_version: draft.version,
    };
  }
  const active = draft;
  active.submitted = true;
  inFlight = true;
  renderDraftUI();
  const word = active.action === "removed" ? "removal" : "posting";
  $("sheet-result").textContent = `Confirming ${word} of ${active.sheetId} at ${roomFromSheet(active.sheetId)}…`;
  let res;
  try {
    res = await fetch(appUrl(`/api/vol/${encodeURIComponent(active.event)}/sheet`), {
      method: "POST", headers, body: JSON.stringify(active.payload),
    });
  } catch (err) {
    inFlight = false;
    renderDraftUI();
    $("sheet-result").textContent = "Not confirmed · check connection and tap the same button to retry.";
    return;
  }
  const body = parseJsonSafe(await res.text());
  inFlight = false;
  if (res.ok) {
    const validShape = body && typeof body.verdict === "string"
      && Number.isInteger(body.version) && typeof body.current_action === "string";
    if (!validShape) {
      $("sheet-result").textContent = "Not confirmed · unexpected response from server · retry";
    } else if (body.verdict === "recorded") {
      sheetVersions[active.sheetId] = body.version;
      sheetStates[active.sheetId.toUpperCase()] = body.current_action === "posted" ? "posted" : "not_posted";
      draft = null;
      $("code").value = "";
      $("sheet-result").textContent = body.stale
        ? "Recorded · this sheet is old · take it down"
        : "Recorded. Thank you.";
    } else if (body.verdict === "duplicate") {
      if (body.current_action !== active.action) {
        active.payload = null;
        active.invalid = true;
        active.announced = true;
        $("sheet-result").textContent = "This sheet changed. Check the door before continuing.";
      } else {
        sheetVersions[active.sheetId] = body.version;
        sheetStates[active.sheetId.toUpperCase()] = body.current_action === "posted" ? "posted" : "not_posted";
        draft = null;
        $("code").value = "";
        $("sheet-result").textContent = "Already recorded.";
      }
    } else {
      $("sheet-result").textContent = "Not confirmed · unexpected response from server · retry";
    }
  } else if (res.status === 409) {
    active.payload = null;
    active.invalid = true;
    active.announced = true;
    $("sheet-result").textContent = (body && body.error)
      || "This sheet was posted again. Check the door before removing it.";
  } else if (res.status >= 500) {
    $("sheet-result").textContent = (body && body.error) || "Not confirmed · server error · retry";
  } else {
    // Client error (e.g. wrong check code): keep pinned draft version, clear frozen payload for fresh key.
    active.payload = null;
    active.submitted = false;
    active.key = requestKey();
    $("sheet-result").textContent = (body && body.error) || "Not confirmed · retry";
  }
  renderDraftUI();
  load();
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
