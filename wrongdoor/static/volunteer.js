// Volunteer view: what needs doing at the doors, and reports of what was done.
const params = new URLSearchParams(location.hash.slice(1));
if (params.get("token")) {
  sessionStorage.setItem("wd-vol", JSON.stringify({ event: params.get("event"), token: params.get("token") }));
  history.replaceState(null, "", location.pathname);
}
const { event: ev, token } = JSON.parse(sessionStorage.getItem("wd-vol") || "{}");
const $ = (id) => document.getElementById(id);
const headers = { "Content-Type": "application/json", "X-Volunteer-Token": token || "" };
let submitter = "posted";

async function load() {
  if (!ev || !token) { $("status").textContent = "Ask the desk for a volunteer link."; return; }
  const res = await fetch(`/api/vol/${encodeURIComponent(ev)}/tasks`, { headers, cache: "no-store" });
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
  const res = await fetch(`/api/vol/${encodeURIComponent(ev)}/sheet`, {
    method: "POST", headers,
    body: JSON.stringify({ sheet_id: $("sheet-id").value, code: $("code").value, action: submitter,
                           actor: $("actor").value, idem_key: crypto.randomUUID() }),
  });
  const body = await res.json();
  $("sheet-result").textContent = res.ok
    ? (body.verdict === "duplicate" ? "Already recorded." : "Recorded. Thank you.")
    : body.error;
  if (res.ok) { $("code").value = ""; }
  load();
});

$("screen-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const res = await fetch(`/api/vol/${encodeURIComponent(ev)}/screen`, {
    method: "POST", headers, body: JSON.stringify({ door: $("screen-door").value, actor: $("actor").value }),
  });
  $("screen-result").textContent = res.ok ? "Recorded." : "That did not work. Tell the desk.";
  load();
});

load();
setInterval(load, 3000);
