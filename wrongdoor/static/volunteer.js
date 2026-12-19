// Volunteer view: what needs doing at the doors, and reports of what was done.
// Captures each sheet's observed version before submit and keeps it fixed across retries (V3 S3A).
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
const pendingIntents = new Map(); // intent -> { key, version }
let sheetVersions = {};
let submitter = "posted";

function roomFromSheet(sheetId) {
  const m = /^S-(.+)-\d+-\d+$/i.exec(sheetId.trim());
  return m ? m[1] : "the door";
}

function versionFor(sheetId) {
  const target = sheetId.trim().toUpperCase();
  for (const [sid, v] of Object.entries(sheetVersions)) {
    if (sid.toUpperCase() === target) { return v; }
  }
  return undefined;
}

async function load() {
  if (!ev || !token) { $("status").textContent = "Ask the desk for a volunteer link."; return; }
  let res;
  try {
    res = await fetch(appUrl(`/api/vol/${encodeURIComponent(ev)}/tasks`), { headers, cache: "no-store" });
  } catch (err) {
    $("status").textContent = "Can't reach the desk right now. Your next retry will keep the same intent.";
    return;
  }
  if (!res.ok) { $("status").textContent = "This link no longer works. Ask the desk for a new one."; return; }
  const body = await res.json();
  sheetVersions = body.sheet_versions || {};
  $("status").textContent = body.closed ? "All doors done." : `${body.tasks.length} things to do.`;
  $("tasks").replaceChildren(...body.tasks.map((t) => {
    const li = document.createElement("li");
    li.textContent = t;
    return li;
  }));
  if (!$("screen-door").options.length) {
    $("screen-door").replaceChildren(...body.doors.map((d) => new Option(d.door, d.door)));
  }
}

$("sheet-form").addEventListener("click", (e) => { if (e.target.name === "action") submitter = e.target.value; });
$("sheet-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const action = (e.submitter && e.submitter.value) || submitter;
  const sheetId = $("sheet-id").value.trim();
  const code = $("code").value;
  const actor = $("actor").value;
  const intent = JSON.stringify([action, sheetId.toUpperCase(), code.trim().toUpperCase()]);
  if (!pendingIntents.has(intent)) {
    // Capture the observed version once before the first send; keep it fixed across retries.
    pendingIntents.set(intent, { key: requestKey(), version: versionFor(sheetId) });
  }
  const entry = pendingIntents.get(intent);
  const word = action === "removed" ? "removal" : "posting";
  $("sheet-result").textContent = `Confirming ${word} of ${sheetId} at ${roomFromSheet(sheetId)}…`;
  const payload = { sheet_id: sheetId, code, action, actor, idem_key: entry.key };
  if (entry.version !== undefined) { payload.expected_version = entry.version; }
  let res;
  try {
    res = await fetch(appUrl(`/api/vol/${encodeURIComponent(ev)}/sheet`), {
      method: "POST", headers, body: JSON.stringify(payload),
    });
  } catch (err) {
    $("sheet-result").textContent = "Not confirmed · check connection and tap the same button to retry.";
    return;
  }
  const body = await res.json().catch(() => ({}));
  if (res.status < 500) { pendingIntents.delete(intent); }
  if (res.ok) {
    $("sheet-result").textContent = body.stale
      ? "Recorded · this sheet is old · take it down"
      : (body.verdict === "duplicate" ? "Already recorded." : "Recorded. Thank you.");
    $("code").value = "";
  } else {
    $("sheet-result").textContent = body.error || "Not confirmed · retry";
  }
  load();
});

let screenAction = "covered";
$("screen-form").addEventListener("click", (e) => { if (e.target.name === "screen_kind") screenAction = e.target.value; });
$("screen-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const kind = (e.submitter && e.submitter.value) || screenAction;
  const endpoint = kind === "off" ? "screen" : "screen-covered";
  try {
    const res = await fetch(appUrl(`/api/vol/${encodeURIComponent(ev)}/${endpoint}`), {
      method: "POST", headers, body: JSON.stringify({ door: $("screen-door").value, actor: $("actor").value }),
    });
    $("screen-result").textContent = res.ok
      ? (kind === "off" ? "Recorded switched off." : "Recorded covered · current paper required.")
      : "That did not work. Tell the desk.";
  } catch (err) {
    $("screen-result").textContent = "Not confirmed · retry";
  }
  load();
});

load();
setInterval(load, 3000);
