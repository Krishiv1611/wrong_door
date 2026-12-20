// Event and edit generation tracking so stale responses never overwrite current intent.
export let eventGen = 0;
export let editGen = 0;

let seq = 0;
const latest = new Map();

export function begin(kind) {
  seq += 1;
  const token = { kind, seq, eventGen, editGen };
  latest.set(kind, token);
  return token;
}

export function isCurrent(token) {
  if (!token) { return false; }
  const cur = latest.get(token.kind);
  if (!cur || cur.seq !== token.seq || token.eventGen !== eventGen) { return false; }
  if (token.kind === "state" || token.kind === "events") { return true; }
  return token.editGen === editGen;
}

export function invalidate(reason) {
  if (reason === "event") {
    eventGen += 1;
    editGen += 1;
    latest.clear();
  } else {
    editGen += 1;
    latest.delete("preview");
    latest.delete("publish");
  }
}

// Shared desk session data, reset when the selected event changes.
export const desk = {
  eventId: null,
  state: null,
  selectedDoor: null,
  currentPreview: null,
  currentDiffHash: null,
  lastClosureRequest: null,
  overrideText: "",
  wallOpened: false,
  explicitDemands: new Map(),
  publishKeys: new Map(),
  doorRows: new Map(), // door -> {tr, selectBtn, here, screen, paper, covered, printBtn, offBtn}
  publishBusy: false,
  stateAbort: null,
  previewAbort: null,
  signAbort: null,
  lastSignKey: "",
  failures: 0,
  removalSeq: 0,
};
