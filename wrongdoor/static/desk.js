// Wire desk controls, event selection and periodic health checks.
import { appUrl } from "./base.js";
import { $, api } from "./desk-api.js";
import { refresh, renderState, wireIncident } from "./desk-incident.js";
import { wirePlan } from "./desk-plan.js";
import { clearRemovalDraft, wireSheets } from "./desk-sheets.js";
import { begin, desk, invalidate, isCurrent } from "./desk-state.js";
import { wireTools } from "./desk-tools.js";

async function loadEvents() {
  const token = begin("events");
  const { status, data } = await api("GET", "/api/events");
  if (status !== 200 || !isCurrent(token)) return;
  $("event-switch").replaceChildren(...data.events.map((e) => new Option(e.name || e.id, e.id)));
  if (desk.eventId) { $("event-switch").value = desk.eventId; }
}

function switchTo(id) {
  if (desk.stateAbort) { desk.stateAbort.abort(); desk.stateAbort = null; }
  if (desk.previewAbort) { desk.previewAbort.abort(); desk.previewAbort = null; }
  if (desk.signAbort) { desk.signAbort.abort(); desk.signAbort = null; }
  invalidate("event");
  desk.eventId = id;
  sessionStorage.setItem("wd-event", id);
  desk.state = null;
  desk.selectedDoor = null;
  desk.lastSignKey = "";
  desk.currentPreview = null;
  desk.currentDiffHash = null;
  desk.lastClosureRequest = null;
  desk.overrideText = "";
  desk.wallOpened = false;
  desk.explicitDemands.clear();
  desk.publishKeys.clear();
  desk.publishBusy = false;
  desk.doorRows.clear();
  $("doors").replaceChildren();
  $("wall-frame").removeAttribute("src");
  $("wall-wrap").hidden = true;
  $("wall-frame").hidden = true;
  $("preview").hidden = true;
  $("publish").hidden = true;
  $("publish-result").textContent = "";
  desk.removalSeq += 1;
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

async function health() {
  try {
    const res = await fetch(appUrl("/api/health"), { cache: "no-store" });
    if (!res.ok) throw new Error(String(res.status));
    if (desk.failures >= 2) { $("lost").hidden = true; await refresh(); }
    desk.failures = 0;
  } catch (err) {
    desk.failures += 1;
    if (desk.failures === 2) {
      const at = new Date().toTimeString().slice(0, 8);
      $("lost").textContent = `Lost contact with Wrong Door at ${at}. Doors will show "may be out of date". ` +
        "Restart with: python -m wrongdoor";
      $("lost").hidden = false;
    }
  }
}

desk.eventId = sessionStorage.getItem("wd-event");
wireIncident();
wireSheets();
wirePlan();
wireTools(loadEvents, switchTo);
refresh().then(loadEvents);
window.wdSwitchEvent = async (id) => { await loadEvents(); switchTo(id); };
window.wdRerenderDesk = () => { if (desk.state) { renderState(); } };
setInterval(() => { if ($("lost").hidden) refresh(); }, 2000);
setInterval(health, 2000);
