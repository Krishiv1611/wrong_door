// Render the incident, refresh its state and project the selected sign.
import { appUrl } from "./base.js";
import { $, KEY, api, hhmm } from "./desk-api.js";
import { invalidatePreview, renderHeld, showError } from "./desk-plan.js";
import { printSheet, renderSelection } from "./desk-sheets.js";
import { begin, desk, isCurrent } from "./desk-state.js";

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
  const existing = desk.doorRows.get(door);
  if (existing) { return existing; }
  const tr = document.createElement("tr");
  tr.dataset.door = door;
  const room = document.createElement("th");
  room.scope = "row";
  const selectBtn = document.createElement("button");
  selectBtn.type = "button";
  selectBtn.className = "room-select";
  selectBtn.addEventListener("click", () => {
    desk.selectedDoor = door;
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
    const res = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/screen-off`, { door });
    if (res.status !== 200) { showError(res.data.error || "Could not record screen off."); }
    refresh();
  });
  const coverBtn = document.createElement("button");
  coverBtn.type = "button";
  coverBtn.textContent = "Screen covered";
  coverBtn.addEventListener("click", async () => {
    const isCovered = coverBtn.dataset.covered === "1";
    const endpoint = isCovered ? "screen-restored" : "screen-covered";
    const res = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/${endpoint}`, { door });
    if (res.status !== 200) { showError(res.data.error || "Could not update screen cover state."); }
    refresh();
  });
  act.append(printBtn, offBtn, coverBtn);
  tr.append(room, here, screen, paper, covered, act);
  const entry = { tr, selectBtn, here, screen, paper, covered, printBtn, offBtn, coverBtn };
  desk.doorRows.set(door, entry);
  return entry;
}

function chooseSelectedDoor() {
  if (desk.selectedDoor && desk.state.doors.some((d) => d.door === desk.selectedDoor)) {
    return;
  }
  const stale = desk.state.doors.find((d) => d.paper.stale.length);
  const closedRoom = desk.state.closures && desk.state.closures[0] && desk.state.doors.find((d) => d.door === desk.state.closures[0].room);
  const uncovered = desk.state.doors.find((d) => d.affected && !d.covered);
  const sandB = desk.state.doors.find((d) => d.door === "UD2.218A");
  desk.selectedDoor = (stale && stale.door) || (closedRoom && closedRoom.door) || (uncovered && uncovered.door)
    || (sandB && sandB.door) || (desk.state.doors[0] && desk.state.doors[0].door) || null;
}

async function loadSelectedSign(force = false) {
  if (!desk.state || !desk.selectedDoor) { return; }
  const d = desk.state.doors.find((x) => x.door === desk.selectedDoor);
  if (!d) { return; }
  const key = `${desk.eventId}:${desk.selectedDoor}:${desk.state.head}:${d.required_rev}:${desk.state.event_time.slice(0, 16)}`;
  if (!force && key === desk.lastSignKey) { return; }
  desk.lastSignKey = key;
  if (desk.signAbort) { desk.signAbort.abort(); }
  desk.signAbort = new AbortController();
  const token = begin("sign");
  const { status, data, aborted } = await api("GET", `/api/doors/${encodeURIComponent(desk.eventId)}/${encodeURIComponent(desk.selectedDoor)}/preview`, undefined, desk.signAbort.signal);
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
  $("event-name").textContent = desk.state.name || "Event";
  $("event-mode").textContent = desk.state.mode || "";
  $("go-live").hidden = desk.state.mode !== "rehearsal";
  $("tamper-open").hidden = desk.state.mode !== "sandbox";  // never offered on a real event's history
  $("restart-server").hidden = !desk.state.supervised;  // a real restart needs the supervisor (--supervised)
  $("anchor-line").textContent = desk.state.anchor
    ? `History checkpoint ${desk.state.anchor}: write it down; later, python tools/audit_db.py --anchor checks that `
      + "the history was not rewritten after this moment (it needs anchor.key from the data folder)."
    : "";
  renderNaive();
  $("scenario").textContent = desk.state.labels.scenario;
  $("clock").textContent = desk.state.replay_now ? `REPLAY ${hhmm(desk.state.event_time)}` : `LIVE ${hhmm(desk.state.event_time)}`;
  $("advance").hidden = !desk.state.replay_now;
  chooseSelectedDoor();

  const pinDrill = Boolean(window.wdDrillActive) && desk.state.doors.some((d) => d.door === "UD2.218A");
  const sorted = [...desk.state.doors].sort((a, b) => {
    if (pinDrill) {
      if (a.door === "UD2.218A") { return -1; }
      if (b.door === "UD2.218A") { return 1; }
    }
    return doorPriority(a) - doorPriority(b) || (a.door < b.door ? -1 : 1);
  });
  const tbody = $("doors");
  const liveSet = new Set(sorted.map((d) => d.door));
  for (const [door, entry] of desk.doorRows) {
    if (!liveSet.has(door)) {
      entry.tr.remove();
      desk.doorRows.delete(door);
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

  const last = desk.state.history[desk.state.history.length - 1];
  $("problem-meta").textContent = `${desk.state.mode || ""} · ${desk.selectedDoor || "—"} · ${hhmm(desk.state.event_time)} · update ${desk.state.head}`;
  $("happening").textContent = desk.state.head === 1 ? "Nothing has changed yet." : `Update ${last.update}: ${last.reason}`;
  $("incident").textContent = desk.state.head === 1 ? "" : (desk.state.closed ? "All doors done" : "Not done yet");
  $("incident").className = desk.state.closed ? "incident done" : "incident open";
  const site = desk.state.static_site;
  $("site-status").textContent = !site ? "" : site.out_of_date
    ? `Website copy is out of date (last generated: update ${site.last_generated}). Publish it again and upload it.`
    : `Website copy is current (update ${site.last_generated}).`;
  $("site-status").className = site && site.out_of_date ? "site-status stale" : "site-status";
  const rb = $("restart-banner");
  if (desk.state.restart) {
    const k = desk.state.restart.kept;
    const sheetsTxt = k.sheets_up.length ? `${k.sheets_up.length} sheet${k.sheets_up.length === 1 ? "" : "s"} up (${k.sheets_up.join(", ")})` : "no sheets up";
    const needTxt = desk.state.restart.needs_fresh_report.length ? desk.state.restart.needs_fresh_report.join(", ") : "none";
    rb.textContent = `Restarted at ${hhmm(desk.state.restart.at)} · kept: ${k.updates} updates, ${sheetsTxt}, ${k.history_rows} history rows · screens must report again: ${needTxt}`;
    rb.hidden = false;
  } else {
    rb.hidden = true;
  }
  $("why-open").hidden = desk.state.actions.length === 0;
  $("todo").replaceChildren(...desk.state.actions.map((a) => { const li = document.createElement("li"); li.textContent = a; return li; }));
  if (!$("lose-room").options.length) {
    $("lose-room").replaceChildren(...desk.state.doors.map((d) => new Option(d.door, d.door)));
    if (desk.state.mode === "sandbox" && desk.state.doors.some((d) => d.door === "UD2.120")) {
      $("lose-room").value = "UD2.120";
    }
  }
  const go = desk.state.sessions.find((x) => x.title === "The state of Go");
  $("try").hidden = !go;
  if (go && !$("try-title").textContent) {
    $("try-title").textContent = go.title;
    $("try-demand").value = go.demand || 340;
    $("try-slider").value = go.demand || 340;
  }
  renderSelection();
  loadSelectedSign(false);
}

async function refresh() {
  if (!desk.eventId) {
    const token = begin("events");
    const { status, data } = await api("GET", "/api/events");
    if (status !== 200 || !isCurrent(token)) return;
    desk.eventId = data.events && data.events[0] && data.events[0].id;
    if (desk.eventId) {
      sessionStorage.setItem("wd-event", desk.eventId);
      if (typeof window.wdRefreshDrill === "function") { window.wdRefreshDrill(); }
    }
    if (!desk.eventId) { $("happening").textContent = "No event yet."; return; }
  }
  const prevHead = desk.state ? desk.state.head : null;
  if (desk.stateAbort) { desk.stateAbort.abort(); }
  desk.stateAbort = new AbortController();
  const token = begin("state");
  const { status, data, aborted } = await api("GET", `/api/events/${encodeURIComponent(desk.eventId)}/state`,
                                              undefined, desk.stateAbort.signal);
  if (aborted || !isCurrent(token)) { return; }
  if (status === 403) {
    $("happening").textContent = "This desk needs its key. Open the desk from the link printed when Wrong Door started.";
    return;
  }
  if (status === 404 && desk.eventId) {
    // The remembered event is gone (a fresh database, or the live demo was reset): start from the first event.
    sessionStorage.removeItem("wd-event");
    desk.eventId = null;
    desk.state = null;
    refresh();
    return;
  }
  if (status === 200) {
    // Drop a preview only when it is stale: made on an earlier update than the one now published. A preview
    // requested right after this desk's own save is already based on the new head and stays.
    const stalePreview = desk.currentPreview && desk.currentPreview.base_rev !== data.head;
    if (prevHead !== null && data.head !== prevHead && desk.publishKeys.size === 0 && stalePreview) {
      invalidatePreview("head");
    }
    desk.state = data;
    renderState();
    renderHeld();
    if (desk.wallOpened && !$("wall-frame").src) {
      $("wall-frame").src = appUrl(`/wall#event=${encodeURIComponent(desk.eventId)}&k=${encodeURIComponent(KEY)}`);
    }
  }
}

function renderNaive() {
  const cmp = desk.state.naive_comparison;
  $("naive-wrap").hidden = !cmp;
  const on = Boolean(cmp) && $("naive-toggle").checked;
  $("naive-banner").hidden = !on;
  if (!on) return;
  const word = (closed) => (closed ? "closed" : "open");
  $("naive-banner").className = `naive-banner ${cmp.discrepancy ? "naive-wrong" : ""}`;
  $("naive-banner").textContent = cmp.discrepancy
    || `Naive board: ${word(cmp.naive_closed)} · Wrong Door: ${word(cmp.wrong_door_closed)} (they agree right now).`;
}

export { chooseSelectedDoor, loadSelectedSign, refresh, renderState, shortTitle };

export function wireIncident() {
  $("naive-toggle").addEventListener("change", renderNaive);
}
