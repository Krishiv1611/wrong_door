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
