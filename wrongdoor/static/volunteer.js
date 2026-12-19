// Volunteer view: what needs doing at the doors, and reports of what was done.
import { intentKey } from "/static/request-key.js";

const params = new URLSearchParams(location.hash.slice(1));
if (params.get("token")) {
  sessionStorage.setItem("wd-vol", JSON.stringify({ event: params.get("event"), token: params.get("token") }));
  history.replaceState(null, "", location.pathname);
}
const { event: ev, token } = JSON.parse(sessionStorage.getItem("wd-vol") || "{}");
const $ = (id) => document.getElementById(id);
const headers = { "Content-Type": "application/json", "X-Volunteer-Token": token || "" };
const pendingKeys = new Map();
let submitter = "posted";

function roomFromSheet(sheetId) {
  const m = /^S-(.+)-\d+-\d+$/i.exec(sheetId.trim());
  return m ? m[1] : "the door";
}

async function load() {
  if (!ev || !token) { $("status").textContent = "Ask the desk for a volunteer link."; return; }
  let res;
  try {
    res = await fetch(`/api/vol/${encodeURIComponent(ev)}/tasks`, { headers, cache: "no-store" });
  } catch (err) {
    $("status").textContent = "Can't reach the desk right now.";
    return;
  }
  if (!res.ok) { $("status").textContent = "This link no longer works. Ask the desk for a new one."; return; }
  const body = await res.json();
  $("status").textContent = body.closed ? "All doors done." : `${body.tasks.length} things to do.`;
  $("tasks").replaceChildren(...body.tasks.map((t) => { const li = document.createElement("li"); li.textContent = t; return li; }));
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
  const idemKey = intentKey(pendingKeys, intent);
  const word = action === "removed" ? "removal" : "posting";
  $("sheet-result").textContent = `Confirming ${word} of ${sheetId} at ${roomFromSheet(sheetId)}…`;
  let res;
  try {
    res = await fetch(`/api/vol/${encodeURIComponent(ev)}/sheet`, {
      method: "POST", headers,
      body: JSON.stringify({ sheet_id: sheetId, code, action, actor, idem_key: idemKey }),
    });
  } catch (err) {
    $("sheet-result").textContent = "Not confirmed · retry";
    return;
  }
  const body = await res.json().catch(() => ({}));
  if (res.status < 500) { pendingKeys.delete(intent); }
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

$("screen-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await fetch(`/api/vol/${encodeURIComponent(ev)}/screen`, {
      method: "POST", headers, body: JSON.stringify({ door: $("screen-door").value, actor: $("actor").value }),
    });
    $("screen-result").textContent = res.ok ? "Recorded." : "That did not work. Tell the desk.";
  } catch (err) {
    $("screen-result").textContent = "Not confirmed · retry";
  }
  load();
});

load();
setInterval(load, 3000);
