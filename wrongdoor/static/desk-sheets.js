// Show sheet history, print sheets, and record an observed removal.
import { appUrl } from "./base.js";
import { $, KEY, api, newKey, openOrLink } from "./desk-api.js";
import { refresh } from "./desk-incident.js";
import { showError } from "./desk-plan.js";
import { desk } from "./desk-state.js";

const observed = (event, sheet, version) => JSON.stringify([event, sheet, version]);
const validVersion = (v) => Number.isInteger(v) && v >= 0;
let removalDraft = null;
let removalBusy = false;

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
  for (const [door, entry] of desk.doorRows) {
    entry.tr.classList.toggle("selected-door", door === desk.selectedDoor);
  }
  const d = desk.state && desk.state.doors.find((x) => x.door === desk.selectedDoor);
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
    const curVer = desk.state && desk.state.sheet_versions ? desk.state.sheet_versions[sid] : undefined;
    removeForm.dataset.sheet = sid;
    removeForm.dataset.currentVersion = validVersion(curVer) ? String(curVer) : "";
    invalidateChangedDraft(desk.eventId, sid, curVer);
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
    invalidateChangedDraft(desk.eventId, "", -1);
    removeForm.hidden = true;
    removeForm.dataset.sheet = "";
    removeForm.dataset.currentVersion = "";
    pickWrap.hidden = true;
  } else {
    ticketBox.className = "paper-ticket";
    ticketTitle.textContent = "No sheet posted";
    ticketExplain.textContent = "A print request alone cannot confirm that paper is up.";
    invalidateChangedDraft(desk.eventId, "", -1);
    removeForm.hidden = true;
    removeForm.dataset.sheet = "";
    removeForm.dataset.currentVersion = "";
    pickWrap.hidden = true;
  }
}

async function printSheet(door) {
  const { status, data } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/sheets`, { door });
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

export { clearRemovalDraft, printSheet, renderSelection };

export function wireSheets() {
  $("desk-sheet-pick").addEventListener("change", () => {
    const sid = $("desk-sheet-pick").value;
    const curVer = desk.state && desk.state.sheet_versions ? desk.state.sheet_versions[sid] : undefined;
    invalidateChangedDraft(desk.eventId, sid, curVer);
    renderSelection();
  });

  $("desk-sheet-reason").addEventListener("input", () => {
    const val = $("desk-sheet-reason").value;
    const form = $("desk-sheet-remove");
    const sid = form.dataset.sheet;
    const ver = form.dataset.currentVersion === "" ? NaN : Number(form.dataset.currentVersion);
    if (!removalDraft) {
      if (val.trim() && !removalBusy) {
        beginRemoval(desk.eventId, sid, ver);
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
    const curVer = desk.state && desk.state.sheet_versions ? desk.state.sheet_versions[curSid] : undefined;
    if (removalDraft) { invalidateChangedDraft(desk.eventId, curSid, curVer); }
    if (removalDraft && removalDraft.invalid) {
      renderSelection();
      return;
    }
    if (!removalDraft) {
      const raw = $("desk-sheet-reason").value.trim();
      if (!raw || !curSid || !validVersion(curVer)) { return; }
      beginRemoval(desk.eventId, curSid, curVer);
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
    const mySeq = ++desk.removalSeq;
    const myEvent = desk.eventId;
    removalBusy = true;
    renderSelection();
    const { status, data } = await api(
      "POST",
      `/api/events/${encodeURIComponent(draft.event)}/sheets/${encodeURIComponent(draft.sheet)}/events`,
      draft.payload,
    );
    if (mySeq !== desk.removalSeq || myEvent !== desk.eventId) { return; }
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

  $("print-all").addEventListener("click", async () => {
    const { status, data } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/start-of-day`,
                                       { day: desk.state.event_day });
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
}
