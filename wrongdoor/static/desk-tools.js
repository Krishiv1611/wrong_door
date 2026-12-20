// Desk actions for imports, settings, pairing, audits and restarting.
import { appUrl } from "./base.js";
import { $, KEY, api, hhmm, openOrLink } from "./desk-api.js";
import { refresh } from "./desk-incident.js";
import { invalidatePreview, renderPreview, showError } from "./desk-plan.js";
import { begin, desk, isCurrent } from "./desk-state.js";

// ---------------------------------------------------------------- try your own moves (J2)
// A person plans the same closure by hand; the server checks it by the same rules and against the proof.

const ownRows = new Map();  // guid -> select

function ownRow(guid) {
  if (ownRows.has(guid)) return;
  const talk = desk.state.sessions.find((x) => x.guid === guid);
  if (!talk) return;
  const tr = document.createElement("tr");
  const th = document.createElement("th"); th.scope = "row"; th.textContent = `${talk.title} · ${hhmm(talk.start)}`;
  const td = document.createElement("td");
  const sel = document.createElement("select");
  sel.setAttribute("aria-label", `New room for ${talk.title}`);
  for (const r of desk.state.rooms) { sel.append(new Option(r.id === talk.room ? `${r.id} (stays)` : r.id, r.id)); }
  sel.value = talk.room;
  td.append(sel); tr.append(th, td);
  $("own-rows").append(tr);
  ownRows.set(guid, sel);
}

function renderOwnPlan(p) {
  const closure = Boolean(desk.lastClosureRequest) && Array.isArray(p.affected);
  $("own-plan").hidden = !closure;
  ownRows.clear();
  $("own-rows").replaceChildren();
  $("own-result").textContent = "";
  if (!closure) return;
  for (const a of p.affected) ownRow(a.guid);
  const others = desk.state.sessions.filter((x) => x.status === "scheduled" && !ownRows.has(x.guid));
  $("own-add").replaceChildren(...others.map((x) => new Option(x.title, x.guid)));
}

// ---------------------------------------------------------------- naive board comparison (J3, sandbox only)
// The same three rules a simple status board would use, computed by the server from the same ledger.

// Real process restart (loopback operator only): exits 75 and the supervisor restarts on the same port.

export { renderOwnPlan };

export function wireTools(loadEvents, switchTo) {
  $("wall-open").addEventListener("click", () => {
    desk.wallOpened = true;
    $("wall-wrap").hidden = false;
    $("wall-frame").hidden = false;
    if (!$("wall-frame").src && desk.eventId) {
      $("wall-frame").src = appUrl(`/wall#event=${encodeURIComponent(desk.eventId)}&k=${encodeURIComponent(KEY)}`);
    }
  });

  $("site").addEventListener("click", async () => {
    const { status, data } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/static-site`, {});
    $("site-status").textContent = status === 200
      ? `Wrote ${data.files} pages for update ${data.update} to the folder ${data.folder} in your Wrong Door data directory. Upload that folder to your website.`
      : (data.error || "Could not write the website copy.");
  });

  $("export-xml").addEventListener("click", async () => {
    try {
      const res = await fetch(appUrl(`/api/events/${encodeURIComponent(desk.eventId)}/schedule.xml`),
                              { headers: { "X-Operator-Key": KEY } });
      if (!res.ok) { showError(`Could not export schedule.xml (${res.status}).`); return; }
      const url = URL.createObjectURL(await res.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = `schedule-update-${desk.state.head}.xml`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      showError("Could not reach the desk to export schedule.xml.");
    }
  });

  $("report").addEventListener("click", async () => {
    try {
      const res = await fetch(appUrl(`/report/${encodeURIComponent(desk.eventId)}`), { headers: { "X-Operator-Key": KEY } });
      if (!res.ok) { showError(`Could not open the report (${res.status}).`); return; }
      const url = URL.createObjectURL(await res.blob());
      if (openOrLink(url, "Open incident report")) { setTimeout(() => URL.revokeObjectURL(url), 60000); }
    } catch (err) {
      showError("Could not reach the desk to open the report.");
    }
  });

  $("volunteer").addEventListener("click", async () => {
    const { status, data } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/volunteer-link`, {});
    if (status !== 200 || !data.url) { showError(data.error || "Could not create a volunteer link."); return; }
    openOrLink(appUrl(data.url), "Open volunteer view");
  });

  $("advance").addEventListener("click", async () => {
    const res = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/clock`, { advance_minutes: 1 });
    if (res.status !== 200) { showError(res.data.error || "Could not advance clock."); }
    await refresh();
  });

  $("go-live").addEventListener("click", () => {
    $("tools").open = true;
    $("go-live-form").hidden = !$("go-live-form").hidden;
    $("go-live-result").textContent = "";
  });

  $("go-live-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const { status, data } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/go-live`,
                                       { confirm_name: $("go-live-name").value });
    if (status === 200 && data.event_id) {
      await loadEvents();
      switchTo(data.event_id);
    } else {
      $("go-live-result").textContent = data.error || `Could not go live (${status}).`;
    }
  });

  $("import-open").addEventListener("click", () => { $("import-form").hidden = !$("import-form").hidden; });

  $("import-file").addEventListener("change", () => {
    $("import-accept-partial").checked = false;
    $("import-partial-wrap").hidden = true;
  });

  $("import-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = new FormData();
    form.append("schedule", $("import-file").files[0]);
    if ($("import-rooms").files[0]) { form.append("rooms", $("import-rooms").files[0]); }
    form.append("name", $("import-name").value);
    if ($("import-offset").value.trim()) { form.append("utc_offset", $("import-offset").value.trim()); }
    if ($("import-accept-partial").checked) { form.append("accept_partial", "1"); }
    let res;
    try {
      res = await fetch(appUrl("/api/events/import"), { method: "POST", headers: { "X-Operator-Key": KEY }, body: form });
    } catch (err) {
      $("import-summary").textContent = "Could not reach the desk to import.";
      return;
    }
    const data = await res.json().catch(() => ({}));
    const box = $("import-summary");
    const lines = [];
    if (data.summary) {
      const s = data.summary;
      lines.push(`Rows read ${s.rows_read} = imported ${s.imported} + rejected ${s.rejected} + blank ${s.blank}.`);
      if (s.ignored_columns.length) lines.push(`Ignored columns: ${s.ignored_columns.join(", ")}.`);
      if (s.utc_offset) lines.push(`Times read as UTC${s.utc_offset} (the event's local time).`);
      if (s.unknown_seat_rooms.length) lines.push(`Enter seats for: ${s.unknown_seat_rooms.join(", ")} (the planner skips them until then).`);
      if (s.derived_ids) lines.push(`${s.derived_ids} talks have no id column; editing those rows later will look like new talks.`);
      if (s.needs_review.length) lines.push(`${s.needs_review.length} titles mention "cancel": check them, they were imported as scheduled.`);
    }
    for (const err of data.errors || []) lines.push(`${err.where}: ${err.message}`);
    if (data.error) lines.push(data.error);
    $("import-partial-wrap").hidden = !data.needs_accept_partial;
    box.replaceChildren(...lines.map((t) => { const p = document.createElement("p"); p.textContent = t; return p; }));
    if (res.ok && data.event_id) {
      switchTo(data.event_id);
      await loadEvents();
    }
  });

  $("reimport-open").addEventListener("click", () => { $("reimport-form").hidden = !$("reimport-form").hidden; });

  $("reimport-file").addEventListener("change", () => invalidatePreview("edit"));

  $("reimport-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    invalidatePreview("preview");
    const token = begin("preview");
    const form = new FormData();
    form.append("schedule", $("reimport-file").files[0]);
    form.append("confirm", $("reimport-confirm").checked ? "1" : "0");
    let res;
    try {
      res = await fetch(appUrl(`/api/events/${encodeURIComponent(desk.eventId)}/reimport`),
                        { method: "POST", headers: { "X-Operator-Key": KEY }, body: form });
    } catch (err) {
      if (isCurrent(token)) { showError("Could not reach the desk to compare the file."); }
      return;
    }
    const data = await res.json().catch(() => ({}));
    if (!isCurrent(token)) { return; }
    const box = $("reimport-summary");
    if (!res.ok) {
      const lines = [data.error || `Could not read that file (${res.status}).`, ...(data.problems || [])];
      box.replaceChildren(...lines.map((t) => { const p = document.createElement("p"); p.textContent = t; return p; }));
      $("reimport-diff").replaceChildren();
      return;
    }
    const s = data.summary;
    const lines = [`${s.moved.length} moved, ${s.retimed.length} retimed, ${s.added.length} added, ${s.removed.length} removed.`];
    if (s.new_rooms.length) lines.push(`New rooms (enter their seats): ${s.new_rooms.join(", ")}.`);
    if (s.looks_replaced) lines.push(`${s.looks_replaced} talks look removed and re-added; add an id column to track moves.`);
    box.replaceChildren(...lines.map((t) => { const p = document.createElement("p"); p.textContent = t; return p; }));
    const diff = data.preview.diff || [];
    if (diff.length) {
      const ul = document.createElement("ul");
      for (const tc of diff) {
        const li = document.createElement("li");
        const changes = (tc.changes || []).map(([k, a, b]) => `${k}: ${a} → ${b}`).join("; ");
        const flags = (tc.flags || []).length ? ` [${tc.flags.join(", ")}]` : "";
        li.textContent = `${tc.title} (${changes})${flags}`;
        ul.append(li);
      }
      $("reimport-diff").replaceChildren(ul);
    } else {
      $("reimport-diff").replaceChildren();
    }
    renderPreview(data.preview, data.preview.diff_hash || null);
  });

  $("pair-open").addEventListener("click", () => {
    $("pair-form").hidden = !$("pair-form").hidden;
    $("pair-door").replaceChildren(...desk.state.doors.map((d) => new Option(d.door, d.door)));
  });

  $("pair-role").addEventListener("change", () => { $("pair-door-wrap").hidden = $("pair-role").value !== "door"; });

  $("pair-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const role = $("pair-role").value;
    const { status, data } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/pairing-code`,
      { role, door: role === "door" ? $("pair-door").value : null });
    if (status !== 200) { $("pair-result").textContent = data.error || "Could not make a code."; return; }
    $("pair-result").textContent = data.lan_url
      ? `On the phone, open ${data.lan_url} and enter ${data.code}. The code works once, for ${data.expires_in / 60} minutes.`
      : `Code ${data.code} (works once, for ${data.expires_in / 60} minutes). Phones need Wrong Door started with --lan: python -m wrongdoor --lan`;
  });

  $("rooms-open").addEventListener("click", () => {
    $("rooms-form").hidden = !$("rooms-form").hidden;
    if ($("rooms-form").hidden) return;
    $("rooms-body").replaceChildren(...desk.state.rooms.map((r) => {
      const tr = document.createElement("tr");
      tr.dataset.room = r.id;
      const id = document.createElement("th"); id.scope = "row"; id.textContent = r.id;
      const label = document.createElement("td"); const li = document.createElement("input"); li.value = r.label; li.name = "label"; li.setAttribute("aria-label", `Label for ${r.id}`); label.append(li);
      const seats = document.createElement("td"); const si = document.createElement("input"); si.type = "number"; si.min = "0"; si.name = "seats"; si.value = r.seats ?? ""; si.setAttribute("aria-label", `Seats in ${r.id}`); seats.append(si);
      const screen = document.createElement("td"); const ci = document.createElement("input"); ci.type = "checkbox"; ci.name = "screen"; ci.checked = r.has_screen; ci.setAttribute("aria-label", `${r.id} has a screen`); screen.append(ci);
      tr.append(id, label, seats, screen);
      return tr;
    }));
    $("set-name").value = desk.state.name || "";
    $("set-notice").value = desk.state.settings.notice_min;
    $("set-pct").value = desk.state.settings.assumed_demand_pct;
    $("set-public-url").value = desk.state.settings.public_base_url || "";
    $("rooms-confirm").checked = false;
    $("rooms-confirm-wrap").hidden = true;
  });

  $("rooms-form").addEventListener("input", (e) => {
    if (e.target && e.target.id !== "rooms-confirm") {
      $("rooms-confirm").checked = false;
      $("rooms-confirm-wrap").hidden = true;
    }
  });

  $("rooms-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const rooms = [...document.querySelectorAll("#rooms-body tr")].map((tr) => ({
      id: tr.dataset.room, label: tr.querySelector("[name=label]").value,
      seats: tr.querySelector("[name=seats]").value === "" ? null : Number(tr.querySelector("[name=seats]").value),
      has_screen: tr.querySelector("[name=screen]").checked,
    }));
    const settings = {
      name: $("set-name").value,
      notice_min: Number($("set-notice").value),
      assumed_demand_pct: Number($("set-pct").value),
      public_base_url: $("set-public-url").value.trim(),
    };
    const { status, data } = await api("PUT", `/api/events/${encodeURIComponent(desk.eventId)}/setup`, {
      base_rev: desk.state.head, rooms, settings, confirm_shortfall: $("rooms-confirm").checked,
    });
    $("rooms-confirm-wrap").hidden = !(status === 422 && (data.reason || "").startsWith("Seat warning"));
    $("rooms-result").textContent = data.reason || data.error || (status === 200 ? "Saved." : `Save failed (${status})`);
    if (status === 200) {
      invalidatePreview("write");
      await loadEvents();
      await refresh();
    }
  });

  $("audit-open").addEventListener("click", async () => {
    $("tamper").hidden = false;
    $("tamper-out").textContent = "Copying the history and running the independent auditor…";
    const { status, data } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/audit`, {});
    if (status !== 200) { $("tamper-out").textContent = data.error || `Could not run the auditor (${status}).`; return; }
    $("tamper-out").textContent = "$ python tools/audit_db.py copy.db   (this checker imports nothing from Wrong Door)\n"
      + `${data.report}\n(exit ${data.exit_code})`;
  });

  $("tamper-open").addEventListener("click", async () => {
    $("tamper").hidden = false;
    $("tamper-out").textContent = "Changing one character in a copy and running the auditor…";
    const { status, data } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/tamper-demo`, {});
    if (status !== 200) { $("tamper-out").textContent = data.error || `Could not run the demonstration (${status}).`; return; }
    $("tamper-out").textContent =
      `Changed ${data.table} row chain_seq ${data.chain_seq}, column ${data.column}: ` +
      `"${data.before}" -> "${data.after}" (one bit, in a copy; your real history was not touched).\n\n` +
      `$ python tools/audit_db.py copy.db\n${data.report}\n(exit ${data.exit_code})`;
  });

  $("own-add-go").addEventListener("click", () => {
    if ($("own-add").value) { ownRow($("own-add").value); $("own-add").selectedOptions[0].remove(); }
  });

  $("own-check").addEventListener("click", async () => {
    if (!desk.lastClosureRequest) return;
    const moves = [...ownRows].map(([guid, sel]) => ({ guid, to_room: sel.value }));
    $("own-result").textContent = "Checking…";
    const { status, data } = await api("POST", `/api/events/${encodeURIComponent(desk.eventId)}/check-plan`, {
      closures: desk.lastClosureRequest.closures, reopen: desk.lastClosureRequest.reopen,
      demands: desk.lastClosureRequest.demands || {}, moves,
    });
    if (status !== 200) { $("own-result").textContent = data.error || `Could not check the plan (${status}).`; return; }
    const lines = [];
    if (data.status === "invalid") {
      lines.push("Refused. This plan breaks a rule:", ...data.violations.map((v) => `· ${v}`));
    } else if (data.status === "suboptimal") {
      lines.push(`Valid, but ${data.manual_moves} moves; the proven minimum is ${data.optimal_moves}.`,
                 "The plan above is that minimum.");
    } else if (data.status === "optimal") {
      lines.push(`Valid and as good as it gets: ${data.manual_moves} moves, the proven minimum.`);
    } else {
      lines.push("Valid. The planner could not prove a minimum for this closure in time, so it cannot compare.");
    }
    $("own-result").replaceChildren(...lines.map((t) => { const el = document.createElement("p"); el.textContent = t; return el; }));
  });

  $("restart-server").addEventListener("click", () => {
    $("restart-status").textContent = "";
    $("restart-confirm-box").hidden = false;
  });

  $("restart-cancel").addEventListener("click", () => {
    $("restart-confirm-box").hidden = true;
  });

  $("restart-confirm").addEventListener("click", async () => {
    $("restart-confirm").disabled = true;
    $("restart-status").textContent = "Restarting server…";
    const { status, data } = await api("POST", "/api/restart", {});
    if (status !== 202) {
      $("restart-confirm").disabled = false;
      $("restart-status").textContent = (data && data.error) || `Could not restart (${status}).`;
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 300));
    const deadline = Date.now() + 20000;
    while (Date.now() < deadline) {
      const h = await api("GET", "/api/health");
      if (h.status === 200) { break; }
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
    $("restart-confirm").disabled = false;
    $("restart-confirm-box").hidden = true;
    $("restart-status").textContent = "";
    await refresh();
  });
}
