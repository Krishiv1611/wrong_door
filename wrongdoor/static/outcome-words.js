// The words the desk shows for a planner outcome. "Proven" is said only for what was proven (plan task A7).
const WORDS = {
  plan_minimal: "Fewest moves (proven)",
  plan_unproven: "A valid plan (fewest moves not proven)",
  no_plan_within_k: "No plan within the move limit",
  impossible: "Impossible (proven)",
  inconclusive: "The search ran out of time",
  needs_decision: "Needs your decision",
  needs_confirmation: "Seat warning: confirm to publish",
  needs_seats: "Enter missing seats",
  unchanged: "No changes",
  manual: "Ready to publish",
  restore: "Restore an earlier update",
};

export function outcomeLabel(o) {
  const words = WORDS[o.kind] || o.kind;
  // Fewest moves is proven by the search; the tie-break between equal plans may have been cut short.
  if (o.kind === "plan_minimal" && o.tie_break_checked === false) {
    return `${words} · best seat margin not checked in time`;
  }
  return words;
}
