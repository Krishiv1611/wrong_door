// Pure door-sign rendering with zero network calls, timers, or window/document listeners.
// Safe to import in both the live sign page and the static recorded replay.

export const hhmm = (iso) => iso.slice(11, 16);
export const parseMs = (iso) => Date.parse(iso);

function line(doc, text, cls) {
  const p = doc.createElement("p");
  p.textContent = text;
  if (cls) { p.className = cls; }
  return p;
}

// Mirror of views.classify: (here now, up next) at event time t (ms).
export function classify(card, t) {
  const live = card.here.filter((x) => x.status === "scheduled");
  const nowOn = live.find((x) => parseMs(x.start) <= t && t < parseMs(x.end)) || null;
  const next = live.filter((x) => parseMs(x.start) > t && x !== nowOn)
    .sort((a, b) => parseMs(a.start) - parseMs(b.start) || (a.guid < b.guid ? -1 : 1))[0] || null;
  return [nowOn, next];
}

// Mirror of views.day_label / _when: a talk moved to another day names that day ("Sun 2 Feb 10:30").
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export function when(iso, eventTimeIso) {
  if (!iso) { return ""; }
  if (eventTimeIso && iso.slice(0, 10) === eventTimeIso.slice(0, 10)) { return hhmm(iso); }
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const wd = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
  return `${DAYS[wd]} ${d} ${MONTHS[m - 1]} ${hhmm(iso)}`;
}

export function redirectText(r, eventTimeIso) {
  switch (r.state) {
    case "go_to": return `Looking for ${r.title}? Go to ${r.to_room} · ${when(r.to_start, eventTimeIso)}`;
    case "started": return `${r.title} started at ${when(r.to_start, eventTimeIso)} in ${r.to_room}`;
    case "ended": return `${r.title} has ended · it was held in ${r.to_room} at ${when(r.to_start, eventTimeIso)}`;
    case "not_listed": return `${r.title} is no longer on the schedule`;
    case "on_hold": return `${r.title} · on hold · check the desk`;
    default: return r.title;
  }
}

export function localHHMM(eventTimeIso, ms) {
  const m = /([+-])(\d\d):(\d\d)$/.exec(eventTimeIso || "");
  const offset = m ? (m[1] === "-" ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3])) : 0;
  return new Date(ms + offset * 60000).toISOString().slice(11, 16);
}

export function renderCardInto(doc, record, opts = {}) {
  const el = (id) => doc.getElementById(id);
  const card = record.card;
  const eventTimeIso = record.event_time;
  const nowMs = opts.nowMs !== undefined ? opts.nowMs : parseMs(eventTimeIso);
  const stale = Boolean(opts.stale);
  const staleText = opts.staleText || "This sign may be out of date · check the desk";
  el("door").textContent = card.door_label === card.door ? card.door : `${card.door} (${card.door_label})`;
  el("meta").textContent = `Update ${card.door_rev} · ${localHHMM(eventTimeIso, nowMs)}`;
  const un = el("unavailable");
  if (stale) {
    // Hide the live closure banner when stale so outdated status is not presented as current.
    un.hidden = true;
    un.replaceChildren();
    el("now").replaceChildren();
    el("directions").replaceChildren();
    el("stale").textContent = staleText;
    el("stale").hidden = false;
    return;
  }
  un.replaceChildren(...(card.unavailable || []).map(([s, e]) =>
    line(doc, `THIS ROOM IS UNAVAILABLE ${hhmm(s)}–${hhmm(e)}`)));
  un.hidden = !(card.unavailable || []).length;
  const [nowOn, next] = classify(card, nowMs);
  const nowLines = [];
  for (const [label, x] of [["Now", nowOn], ["Next", next]]) {
    if (!x) { continue; }
    nowLines.push(line(doc, `${label} · ${hhmm(x.start)} ${x.title}${x.is_new ? " · New here" : ""}`, "sign-talk"));
    if (x.previously) { nowLines.push(line(doc, `Previously ${x.previously}`, "sign-previously")); }
  }
  for (const x of card.here.filter((x) => x.status === "held")) {
    nowLines.push(line(doc, `${x.title} · on hold · check the desk`));
  }
  el("now").replaceChildren(...nowLines);
  const moreUrl = card.more_url || opts.moreUrl || "";
  const moreTail = moreUrl ? `see ${moreUrl}` : "see the attendee page";
  const dirs = [
    ...(card.grouped || []).map((g) => line(doc,
      `The ${g.track} devroom is now in ${g.to_room}${g.same_times ? " · same times" : ""}`)),
    ...(card.redirects || []).map((r) => line(doc, redirectText(r, eventTimeIso))),
    ...(card.more_count ? [line(doc, `+${card.more_count} more · ${moreTail}`)] : []),
  ];
  el("directions").replaceChildren(...dirs);
  el("stale").hidden = true;
}
