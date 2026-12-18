// Guided drill panel (J1). It only shows checks the server computed from real state.
// It never clicks anything, never advances on its own, and can be hidden.
const KEY = sessionStorage.getItem("wd-key") || "";
const panel = document.getElementById("drill");
const list = document.getElementById("drill-steps");
const title = document.getElementById("drill-title");

function eventId() { return sessionStorage.getItem("wd-event") || window.wdEventId || ""; }

async function refresh() {
  if (panel.hidden || !eventId()) return;
  const res = await fetch(`/api/events/${encodeURIComponent(eventId())}/drill`, {
    headers: { "X-Operator-Key": KEY }, cache: "no-store",
  }).catch(() => null);
  if (!res || !res.ok) return;
  const { steps } = await res.json();
  if (!steps.length) { panel.hidden = true; return; }
  const next = steps.find((s) => !s.ok);
  title.textContent = next ? `GUIDED DRILL · step ${next.step} of ${steps.length} · ${next.text}`
                           : "GUIDED DRILL · done · now run: python -m wrongdoor verify";
  list.replaceChildren(...steps.map((s) => {
    const li = document.createElement("li");
    li.className = s.ok ? "ok" : "todo";
    li.textContent = `${s.ok ? "✓" : "✗"} ${s.step}. ${s.text} · ${s.why}`;
    return li;
  }));
}

document.getElementById("drill-hide").addEventListener("click", () => {
  panel.hidden = true;
  sessionStorage.setItem("wd-drill-hidden", "1");
  document.getElementById("drill-show").hidden = false;
});
document.getElementById("drill-show").addEventListener("click", () => {
  panel.hidden = false;
  sessionStorage.removeItem("wd-drill-hidden");
  document.getElementById("drill-show").hidden = true;
  refresh();
});
if (sessionStorage.getItem("wd-drill-hidden")) { panel.hidden = true; document.getElementById("drill-show").hidden = false; }
refresh();
setInterval(refresh, 2000);
