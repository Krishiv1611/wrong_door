// Guided drill panel (D4, V3 S3/S6). Guards late responses across event switches and refreshes immediately.
import { appUrl } from "./base.js";
const KEY = sessionStorage.getItem("wd-key") || "";
const panel = document.getElementById("drill");
const detail = document.getElementById("drill-detail");
const list = document.getElementById("drill-steps");
const title = document.getElementById("drill-title");
const newBtn = document.getElementById("drill-new");
let reqSeq = 0;

function eventId() { return sessionStorage.getItem("wd-event") || window.wdEventId || ""; }

async function refresh() {
  const ev = eventId();
  if (!ev) { return; }
  const seq = ++reqSeq;
  const res = await fetch(appUrl(`/api/events/${encodeURIComponent(ev)}/drill`), {
    headers: { "X-Operator-Key": KEY }, cache: "no-store",
  }).catch(() => null);
  // Drop stale responses after switching events or when a newer poll already returned.
  if (!res || !res.ok || seq !== reqSeq || ev !== eventId()) { return; }
  const data = await res.json();
  if (seq !== reqSeq || ev !== eventId()) { return; }
  const steps = data.steps || [];
  if (!data.eligible || !steps.length) {
    window.wdDrillActive = false;
    panel.hidden = true;
    if (detail) { detail.hidden = true; }
    document.getElementById("drill-show").hidden = true;
    return;
  }
  const prevActive = Boolean(window.wdDrillActive);
  window.wdDrillActive = !data.done;
  if (window.wdDrillActive !== prevActive && typeof window.wdRerenderDesk === "function") {
    window.wdRerenderDesk();
  }
  if (!sessionStorage.getItem("wd-drill-hidden")) {
    panel.hidden = false;
    if (detail) { detail.hidden = false; }
  }
  const next = steps.find((s) => !s.ok);
  const healthNote = data.health
    ? (data.health.closed ? "Health: all doors done" : "Health: waiting for fresh reports or paper removal")
    : "";
  title.textContent = next
    ? `GUIDED DRILL · step ${next.step} of ${steps.length} · ${next.text}`
    : (data.done
      ? `GUIDED DRILL · done · ${healthNote} · verify: python -m wrongdoor verify`
      : `GUIDED DRILL · waiting for verified closure · ${healthNote}`);
  list.replaceChildren(...steps.map((s) => {
    const li = document.createElement("li");
    li.className = s.ok ? "ok" : "todo";
    const mark = s.ok ? "✓" : (s.key === data.next_step ? "→" : "·");
    li.textContent = `${mark} ${s.step}. ${s.text} · ${s.why}`;
    return li;
  }));
}

document.getElementById("drill-hide").addEventListener("click", () => {
  panel.hidden = true;
  if (detail) { detail.hidden = true; }
  sessionStorage.setItem("wd-drill-hidden", "1");
  document.getElementById("drill-show").hidden = false;
});
document.getElementById("drill-show").addEventListener("click", () => {
  panel.hidden = false;
  if (detail) { detail.hidden = false; }
  sessionStorage.removeItem("wd-drill-hidden");
  document.getElementById("drill-show").hidden = true;
  refresh();
});
if (newBtn) {
  newBtn.addEventListener("click", async () => {
    const res = await fetch(appUrl("/api/drill/new"), {
      method: "POST", headers: { "Content-Type": "application/json", "X-Operator-Key": KEY }, body: "{}",
    }).catch(() => null);
    if (!res || !res.ok) { return; }
    const data = await res.json();
    if (data.event_id) {
      sessionStorage.setItem("wd-event", data.event_id);
      if (typeof window.wdSwitchEvent === "function") {
        await window.wdSwitchEvent(data.event_id);
      } else {
        location.reload();
      }
      refresh();
    }
  });
}
const altBtn = document.getElementById("alt-sandbox");
if (altBtn) {
  altBtn.addEventListener("click", async () => {
    const res = await fetch(appUrl("/api/drill/alt"), {
      method: "POST", headers: { "Content-Type": "application/json", "X-Operator-Key": KEY }, body: "{}",
    }).catch(() => null);
    if (!res || !res.ok) { return; }
    const data = await res.json();
    if (data.event_id) {
      sessionStorage.setItem("wd-event", data.event_id);
      if (typeof window.wdSwitchEvent === "function") {
        await window.wdSwitchEvent(data.event_id);
      } else {
        location.reload();
      }
      refresh();
    }
  });
}
if (sessionStorage.getItem("wd-drill-hidden")) {
  panel.hidden = true;
  if (detail) { detail.hidden = true; }
  document.getElementById("drill-show").hidden = false;
}
window.wdRefreshDrill = refresh;
refresh();
setInterval(refresh, 2000);
