// Door sign. Polls its card, renders it with textContent only, then reports what it rendered.
// Event time = the server's event_time + performance.now() elapsed since that response. Never Date.now().
const params = new URLSearchParams(location.hash.slice(1) || location.search.slice(1));
const ev = params.get("event"), door = params.get("door");
const binding = params.get("binding"), token = params.get("token");

let policy = null;        // loaded once from /api/policy
let last = null;          // {card, epoch, serve_seq, door_rev, fingerprint, eventTimeMs, at}
let lastOkAt = -Infinity; // performance.now() of the last successful poll
let needFresh = false;    // set when the page becomes visible again or goes hidden
let connectFailed = false;
let nextSeq = 0;
let newestSeq = 0;
let inFlight = false;
let activeAbort = null;
let pollTimer = null;

const STALE_TEXT = "This sign may be out of date · check the desk";
const UNREACHABLE_TEXT = "Can't reach the desk · retrying";

const hhmm = (iso) => iso.slice(11, 16);
const parseMs = (iso) => Date.parse(iso);
const el = (id) => document.getElementById(id);
function line(text, cls) { const p = document.createElement("p"); p.textContent = text; if (cls) p.className = cls; return p; }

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
function when(iso) {
  if (!iso) { return ""; }
  if (iso.slice(0, 10) === last.event_time.slice(0, 10)) { return hhmm(iso); }
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const wd = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
  return `${DAYS[wd]} ${d} ${MONTHS[m - 1]} ${hhmm(iso)}`;
}

function redirectText(r) {
  switch (r.state) {
    case "go_to": return `Looking for ${r.title}? Go to ${r.to_room} · ${when(r.to_start)}`;
    case "started": return `${r.title} started at ${when(r.to_start)} in ${r.to_room}`;
    case "ended": return `${r.title} has ended · it was held in ${r.to_room} at ${when(r.to_start)}`;
    case "not_listed": return `${r.title} is no longer on the schedule`;
    case "on_hold": return `${r.title} · on hold · check the desk`;
    default: return r.title;
  }
}

function eventTimeMs() { return last.eventTimeMs + (performance.now() - last.at); }

// Event-local HH:MM: shift by the offset carried in the server's event_time (e.g. +01:00).
function localHHMM(ms) {
  const m = /([+-])(\d\d):(\d\d)$/.exec(last.event_time);
  const offset = m ? (m[1] === "-" ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3])) : 0;
  return new Date(ms + offset * 60000).toISOString().slice(11, 16);
}

// Retry intervals only before /api/policy responds; once loaded, every timing value comes from /api/policy.
function hideAfterMs() { return (policy ? policy.hide_after_s : 8) * 1000; }
function pollMs() { return (policy ? policy.poll_s : 2) * 1000; }

function render() {
  if (!last) {
    if (connectFailed) {
      el("stale").textContent = UNREACHABLE_TEXT;
      el("stale").hidden = false;
    }
    return;
  }
  const card = last.card;
  el("door").textContent = card.door_label === card.door ? card.door : `${card.door} (${card.door_label})`;
  el("meta").textContent = `Update ${card.door_rev} · ${localHHMM(eventTimeMs())}`;
  const un = el("unavailable");
  un.replaceChildren(...card.unavailable.map(([s, e]) => line(`THIS ROOM IS UNAVAILABLE ${hhmm(s)}–${hhmm(e)}`)));
  un.hidden = card.unavailable.length === 0;
  const stale = performance.now() - lastOkAt > hideAfterMs() || needFresh;
  if (stale) {
    el("now").replaceChildren();
    el("directions").replaceChildren();
    el("stale").textContent = STALE_TEXT;
    el("stale").hidden = false;
    return;
  }
  const [nowOn, next] = classify(card, eventTimeMs());
  const nowLines = [];
  for (const [label, x] of [["Now", nowOn], ["Next", next]]) {
    if (!x) continue;
    nowLines.push(line(`${label} · ${hhmm(x.start)} ${x.title}${x.is_new ? " · New here" : ""}`, "sign-talk"));
    if (x.previously) nowLines.push(line(`Previously ${x.previously}`, "sign-previously"));
  }
  for (const x of card.here.filter((x) => x.status === "held")) nowLines.push(line(`${x.title} · on hold · check the desk`));
  el("now").replaceChildren(...nowLines);
  const dirs = [
    ...card.grouped.map((g) => line(`The ${g.track} devroom is now in ${g.to_room}${g.same_times ? " · same times" : ""}`)),
    ...card.redirects.map((r) => line(redirectText(r))),
    ...(card.more_count ? [line(`+${card.more_count} more · see the attendee page`)] : []),
  ];
  el("directions").replaceChildren(...dirs);
  el("stale").hidden = true;
}

function fetchWithTimeout(url, opts, timeoutMs, controller) {
  let timer = null;
  const timeoutPromise = new Promise((_, reject) => {
    timer = setTimeout(() => {
      controller.abort();
      reject(new Error("timeout"));
    }, timeoutMs);
  });
  return Promise.race([
    fetch(url, { ...opts, signal: controller.signal }),
    timeoutPromise,
  ]).finally(() => { if (timer !== null) { clearTimeout(timer); } });
}

function clearPollTimer() {
  if (pollTimer !== null) { clearTimeout(pollTimer); pollTimer = null; }
}

function scheduleNext() {
  clearPollTimer();
  if (document.visibilityState === "hidden") { return; }
  pollTimer = setTimeout(() => { pollTimer = null; poll(); }, pollMs());
}

async function ensurePolicy(controller, timeoutMs) {
  if (policy) { return true; }
  const res = await fetchWithTimeout("/api/policy", { cache: "no-store" }, timeoutMs, controller);
  if (!res.ok) { throw new Error(`policy ${res.status}`); }
  policy = await res.json();
  return true;
}

async function poll() {
  if (document.visibilityState === "hidden" || inFlight) { return; }
  clearPollTimer();
  inFlight = true;
  const seq = ++nextSeq;
  const controller = new AbortController();
  activeAbort = controller;
  try {
    const timeoutMs = pollMs() * 2;
    await ensurePolicy(controller, timeoutMs);
    const q = new URLSearchParams({ binding, token });
    const base = `/api/doors/${encodeURIComponent(ev)}/${encodeURIComponent(door)}`;
    const res = await fetchWithTimeout(`${base}/card?${q}`, { cache: "no-store" }, timeoutMs, controller);
    if (!res.ok) throw new Error(`card ${res.status}`);
    const body = await res.json();
    if (document.visibilityState === "hidden" || controller.signal.aborted || seq < newestSeq) { return; }
    if (last && body.epoch === last.epoch && body.serve_seq < last.serve_seq) { return; }
    newestSeq = seq;
    last = { ...body, eventTimeMs: parseMs(body.event_time), at: performance.now() };
    lastOkAt = performance.now();
    needFresh = false;
    connectFailed = false;
    render();
    await fetchWithTimeout(`${base}/receipt`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Door-Token": token },
      body: JSON.stringify({ binding, epoch: body.epoch, serve_seq: body.serve_seq,
                             door_rev: body.door_rev, fingerprint: body.fingerprint }),
    }, timeoutMs, controller);
  } catch (err) {
    if (!last) { connectFailed = true; }
    render();
  } finally {
    if (activeAbort === controller) {
      inFlight = false;
      activeAbort = null;
    }
    scheduleNext();
  }
}

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") {
    clearPollTimer();
    if (activeAbort) { activeAbort.abort(); activeAbort = null; inFlight = false; }
    needFresh = true;
    render();
  } else if (document.visibilityState === "visible") {
    needFresh = true;
    render();
    poll();
  }
});

export function renderRecordedCard(record) {
  if (!record || !record.card) { return; }
  last = { ...record, eventTimeMs: parseMs(record.event_time), at: performance.now() };
  lastOkAt = performance.now();
  needFresh = false;
  connectFailed = false;
  render();
}

const replayFile = params.get("replay");
if (replayFile) {
  fetch(replayFile, { cache: "no-store" })
    .then((res) => res.json())
    .then((data) => {
      const rec = Array.isArray(data)
        ? (data.find((f) => (!door || f.door === door)) || data[0])
        : data;
      renderRecordedCard(rec);
    })
    .catch(() => { el("door").textContent = "Could not load replay file."; });
} else if (ev && door && binding && token) {
  poll();
  setInterval(render, 1000);
} else {
  el("door").textContent = "This sign is not paired with a door.";
}
