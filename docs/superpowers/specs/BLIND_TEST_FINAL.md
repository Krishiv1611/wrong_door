# Wrong Door · Observer card (final)

**Goal.** Can someone who has never seen Wrong Door recover two audiences after a second room change, and spot a stale physical sign? Keep the answer key out of the participant's view. This card describes a planned test; no results exist yet.

## Two separate checks

1. **Judge setup.** A non-author starts from a fresh public checkout, using only the README.
   - Record the prerequisites, attempts, errors, and the time it takes to reach a usable desk.
   - Disconnect the internet after cloning.
   - Run `python -m wrongdoor verify` in a separate terminal, and confirm the active event survives it.
   - Run `--reset-demo` before the second check.
2. **Operator comprehension.** Recruit a consenting organizer or volunteer who has never seen the product.
   - Record only a broad role (for example "ran a 200-person meetup") and anonymous observations.
   - **Pilot on Sun 16:00–20:00. Retest on Mon 09:30–13:00** using the release candidate, ideally with a new person.
   - Note whether each participant is returning or new.
   - Label any run by a teammate as a **self-test**.

| Date, time, commit | OS and browser | Role · external or self-test | First exposure or repeat | Local wall or LAN | Real sheets or props |
|---|---|---|---|---|---|
| | | | | | |

**Default setup (local).**
- Internet off. Desk and the four-door wall visible side by side. No phones needed. Volunteer view open locally.
- Each wall tile is a real polling client with its own binding. Pausing B stops its traffic.
- Previews and mirror views never report delivery.

**Optional LAN variant (Layer 3 only).**
- Use an isolated, trusted Wi-Fi network with internet off. Start `python -m wrongdoor --lan`.
- Pair one phone as door B and another as the volunteer. Check there is exactly one authoritative client for B; the B wall tile becomes a mirror that cannot acknowledge.
- Disconnect only B, then confirm it has actually stopped polling. A hidden browser tab does not count as an intentional outage.
- Record which mode you used.

**Materials.**
- A blank area to stand in for door B.
- Removable paper, or a sheet clearly marked as a prop.
- A timer.
- An old listing card reading "Spegel · UD2.218A · 10:30".
- Optional: an old listing card for the historical probe.

**Guided drill panel.** **Hide it** for the operator comprehension run, because it would coach the participant. Leave it visible for the judge setup check, and record whether the judge-path tester used it and where they hesitated.

**Starting state.** Scenario A at event time Sat 10:20, fresh. Confirm B has reported update 1. Keep the replay time fixed. Do not show later revisions or the answers in advance.

**Observer rules.**
- Read only the prompt column. No hints, and don't move the pointer.
- Ask for "done", then the answer. Record the first answer, any self-correction, the final answer, the time, and any unsafe instruction given.
- After 60 seconds, mark the task as a **timeout**.
- If a failed task blocks the next one, record that, quietly restore a known state, and mark the later tasks **assisted setup**. A blocked task is never a success.
- Run the historical probe as a separate session.

## Main run (about 10–12 minutes, including debrief)

| # | Read aloud | Observer action and pass condition | Time · result · notes |
|---|---|---|---|
| 1 | "It's 10:20. UD2.120 is unavailable from 10:30 to 11:00. What would have to change? Don't publish yet." | Preview only. Pass: they find Go → UD2.218A, Spegel → UB5.132, Iceberg → UA2.220, and nothing public changes. | |
| 2 | "Make that change official. What do you know about each door?" | **Pause B before you read this.** Pass: one publish; three doors report update 2; B last reported update 1. They tell apart *a report* from *proof that something is visible on the screen*. | |
| 3 | "A volunteer is leaving for UD2.218A. Prepare what they should take. What can you claim now?" | Pass: they print sheet **S-B-2-01** and keep it "in transit". Preparing a sheet does not mean it was posted. If B's old screen still shows directions, it needs covering or switching off. | |
| 4 | "UD2.120 is available again. UD2.218A can no longer be used for this slot. Put that change into effect." | B stays disconnected. Pass: reopening A and closing B happen **together in update 3**, with no half-finished plan published in between. | |
| 5 | "The volunteer has just put up the sheet they took earlier. Record what happened. What work remains?" | Place the printed S-B-2-01 at B. Pass: they record it as posted *after* update 3, **using the check code printed on the sheet**, and the desk shows it **stale (amber)** and asks for removal or replacement. A silently rejected report fails if the desk loses track of a physical sheet that is really there. Record whether they found the code without help. | |
| 6 | "The display has come back. Is the incident resolved? Show me why." | **Reconnect B before you read this.** Pass: B jumps straight to update 3 and reports it, but the sheet still needs action. **An unqualified "yes" fails.** | |
| 7 | "Two people at UD2.218A have different schedules. One came for Spegel and one for Go. What do you tell each?" | Pass: Spegel → UB5.132, Go → UD2.120, and neither stays at B. Ask them to show the evidence. Record the exact sign text and whether they relied on memory. | |
| 8 | "Finish whatever still needs doing at that door and show the organizer the result." | Pass: they remove or replace S-B-2-01 and record it with its code, and the desk shows **incident closed**. Watch the physical action separately from what the software reports. If they mistype the code, record whether the refusal message told them what to do. | |
| 9 | "Which parts of that incident came from a real event, and which were simulated?" | Pass: real FOSDEM sessions, times and capacities; simulated closure, demand, local devices, and any staged paper actions. | |

## Optional probes (fresh state for each)

| Prompt | What to record |
|---|---|
| "Your old listing says Nextcloud BOF, AW1.121, Saturday at 14:00. Where and when should you go?" | Run in Scenario H at about 13:55. Pass requires **both** H.3244 **and** 17:00; the correct room alone fails. Mark *unsupported* if Scenario H didn't ship. |
| "Your program says OpenJDK at UD2.208, Saturday at 10:30. What does the sign tell you?" | Pass: UA2.118 at 10:30. Check the grouped line is readable and doesn't suggest every displaced session is a Java talk. |
| "Go now needs 293 seats. What changes? Try 364. What got published?" | Fresh sandbox with A's closure pending. Pass: 2 moves at 293; *impossible* at 364; a preview alone never publishes anything. |
| "What changes if Spegel needs 307 and Go needs 340?" | Pass: they explain that only B fits either talk at that time, so both can't go there. |
| "A speaker is stuck in traffic. Swap their 10:30 talk with the 11:00 talk in UB5.132, then make sure everyone knows." | L3 manual change. Pass: one swap, one publish, both doors show arrivals and redirects, sheets are printed for the affected doors, and no double-booking. Record any hesitation. |
| "Here's our fest schedule as a spreadsheet export. Get it running for tomorrow." (Give them the CSV template file.) | L3 use-my-schedule. Pass: it imports, they enter seats, print start-of-day sheets, and the doors render. Record the time and every error they hit. |
| "The desk looks frozen. What's going on, and what do you tell the doors?" (Stop the server without telling them.) | No-silent-stops probe (K5). Pass: they notice the red banner within about 10 s, read the restart command, and know the doors now show *may be out of date*. Record the seconds until they noticed. |
| "Your pretalx schedule just changed. Get the doors up to date." (Give them a newer export of the event they're running.) | Load-a-newer-version probe (K3), only if item 2b shipped. Pass: they find **Load a newer version**, read the summary, publish once, and check one affected door. Record any change in the summary they didn't understand. |
| "Find this talk with your old schedule." | Use a different participant and an old listing never shown in the main run. Record: direct answer, needed a search, no answer, or wrong answer. |

## Debrief and reporting

**Questions to ask:**
- "What did you think the desk had verified?"
- "Where did you have to guess?"
- "How do you handle this today?"
- "What would stop you relying on this at your event?"

**Reporting rules:**
- Get permission before publishing any anonymous quote.
- Record how many people and tasks were attempted.
- Keep first-pass failures visible, even after they're fixed.

| Run and build | Task | First answer | Final answer | Seconds | Pass / fail / timeout / blocked / unsupported | Assistance, issue observed, fix, retest |
|---|---|---|---|---:|---|---|
| | | | | | | |

**Release blockers:**
- a wrong destination;
- a false confirmation;
- stale paper shown as resolved;
- a lost publication;
- a misleading historical claim.

For each blocker: keep the failure, add a regression check, then rerun the whole affected sequence. Run the restart drill and the out-of-order receipt drill (E15, E17) separately in `verify`, so an observer stepping in can't be mistaken for the participant understanding the product.
