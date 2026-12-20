// Live door sign client. Polls its card, renders via pure sign-render.js, then posts a receipt
// and checks the server's actual verdict (never assuming rendering implies counted delivery).
import { classify, parseMs, renderCardInto } from "./sign-render.js";
import { appUrl } from "./base.js";

export { classify };

const params = new URLSearchParams(location.hash.slice(1) || location.search.slice(1));
const ev = params.get("event"), door = params.get("door");
const binding = params.get("binding"), token = params.get("token");

let policy = null;
let last = null;          // {card, epoch, serve_seq, door_rev, fingerprint, event_time, eventTimeMs, at}
let lastOkAt = -Infinity;
let needFresh = false;
let connectFailed = false;
let ackState = "none";    // none, counted, duplicate, failed, rejected:...
let nextSeq = 0;
let newestSeq = 0;
let inFlight = false;
let activeAbort = null;
let pollTimer = null;

const STALE_TEXT = "This sign may be out of date · check the desk";
const UNREACHABLE_TEXT = "Can't reach the desk · retrying";
const el = (id) => document.getElementById(id);

function eventTimeMs() { return last.eventTimeMs + (performance.now() - last.at); }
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
  const stale = performance.now() - lastOkAt > hideAfterMs() || needFresh;
  renderCardInto(document, last, { nowMs: eventTimeMs(), stale, staleText: STALE_TEXT });
  el("meta").dataset.ack = ackState;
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

function isHidden() {
  if (document.visibilityState !== "hidden") { return false; }
  try {
    // Firefox can mark nested wall iframes hidden when a popup opens while the desk stays visible.
    if (window.top && window.top !== window && window.top.document.visibilityState === "visible") {
      return false;
    }
  } catch (err) {
    // Cross-origin parent: trust this document's own visibilityState.
  }
  return true;
}

function scheduleNext() {
  clearPollTimer();
  if (isHidden()) { return; }
  pollTimer = setTimeout(() => { pollTimer = null; poll(); }, pollMs());
}

async function ensurePolicy(controller, timeoutMs) {
  if (policy) { return true; }
  const res = await fetchWithTimeout(appUrl("/api/policy"), { cache: "no-store" }, timeoutMs, controller);
  if (!res.ok) { throw new Error(`policy ${res.status}`); }
  policy = await res.json();
  return true;
}

async function poll() {
  if (isHidden() || inFlight) { return; }
  clearPollTimer();
  inFlight = true;
  const seq = ++nextSeq;
  const controller = new AbortController();
  activeAbort = controller;
  try {
    const timeoutMs = pollMs() * 2;
    await ensurePolicy(controller, timeoutMs);
    const q = new URLSearchParams({ binding, token });
    const base = appUrl(`/api/doors/${encodeURIComponent(ev)}/${encodeURIComponent(door)}`);
    const res = await fetchWithTimeout(`${base}/card?${q}`, { cache: "no-store" }, timeoutMs, controller);
    if (!res.ok) { throw new Error(`card ${res.status}`); }
    const body = await res.json();
    if (isHidden() || controller.signal.aborted || seq < newestSeq) { return; }
    if (last && body.epoch === last.epoch && body.serve_seq < last.serve_seq) { return; }
    newestSeq = seq;
    last = { ...body, eventTimeMs: parseMs(body.event_time), at: performance.now() };
    lastOkAt = performance.now();
    needFresh = false;
    connectFailed = false;
    render();
    try {
      const ackRes = await fetchWithTimeout(`${base}/receipt`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Door-Token": token },
        body: JSON.stringify({ binding, epoch: body.epoch, serve_seq: body.serve_seq,
                               door_rev: body.door_rev, fingerprint: body.fingerprint }),
      }, timeoutMs, controller);
      if (ackRes.status === 204) {
        ackState = "unconfirmed:204";
      } else if (ackRes.status === 200) {
        const ackBody = await ackRes.json().catch(() => null);
        if (!ackBody || typeof ackBody.verdict !== "string" || !ackBody.verdict) {
          ackState = "unconfirmed:json";
        } else if (ackBody.epoch !== body.epoch || ackBody.door_rev !== body.door_rev) {
          ackState = "unconfirmed:mismatch";
        } else {
          ackState = ackBody.verdict;
        }
      } else {
        ackState = `failed:${ackRes.status}`;
      }
    } catch (ackErr) {
      ackState = "failed:network";
    }
    el("meta").dataset.ack = ackState;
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

export function renderRecordedCard(record) {
  if (!record || !record.card) { return; }
  renderCardInto(document, record, { nowMs: parseMs(record.event_time), stale: false });
}

if (ev && door && binding && token) {
  document.addEventListener("visibilitychange", () => {
    if (isHidden()) {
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
  poll();
  setInterval(render, 1000);
} else if (!params.get("replay")) {
  el("door").textContent = "This sign is not paired with a door.";
}
