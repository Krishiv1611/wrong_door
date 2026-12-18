# Wrong Door · FINAL plan · Code Olympics Winter 2026 · Endurance

**Team of four · kickoff Fri 18 Dec 23:30 IST (18:00 UTC) · deadline Mon 21 Dec 23:30 IST**

This is the build plan. It supersedes v1, v2, v3, the V4 review and the master plan. It equals the master plan plus the judges' panel upgrades in [§0.5](#05--judges-panel-review) and the upgrades from the AgentWare judges' written remarks in [§0.6](#06--what-the-agentware-judges-marked-down-and-what-we-changed). Nothing in it is code. **Implementation, including the task-by-task implementation plan, starts at 23:30 IST, not before.** Every number, fixture and script is regenerated inside the window. Use it with [BLIND_TEST_FINAL.md](BLIND_TEST_FINAL.md).

**Honest framing.** No plan guarantees a win. Competitors are unknown and judging is human. This plan maximizes the expected score by putting a working, useful product and the moment judges remember in front of every judge within five minutes, then backing every claim with something they can run.

---

## The one-minute idea

> **The sign remembers which wrong room you were told to visit.**

A conference loses a room ten minutes before the talks. Wrong Door does four things:

- For everyday changes (a swap, a retime, a cancellation, a replacement), it takes the organizer's edit. When a whole room is lost, it finds the fewest moves that keep every talk on time.
- It publishes each change as one atomic revision.
- It tells every door what is arriving, and where *each* earlier audience should go now, in a single step and with room and time.
- It knows which screens actually reported the change. It tracks each paper sheet a volunteer posts, and refuses to call the incident closed while an obsolete sheet is still on a wall.

**The moment judges should remember.** Door B's screen has been dark through two changes. It reconnects and shows the right answer for both audiences. The desk still says *not done*, because sheet S-B-2-01, printed for the previous update, is still taped next to it.

**Why this can win the overall title ($800 + $300).** Every lane uses the same rubric, and a team of four doing Endurance is scored on the same 30/30/20/20 as everyone else. To score highest overall we need four things together:

1. **Zero-friction startup.** One command, no installs, no internet after the clone, on Windows.
2. **One incident that crosses every component.** Planner, revision, door, attendee, volunteer, report and restart.
3. **Code a stranger can trace in a few files.**
4. **An innovation a judge can test, not just read about.** Hand them an old ticket from FOSDEM's real archive, and Wrong Door answers it at the door while a current-only sign can't.

---

## 0 · How this plan was built

- **Inputs:** v1, v2 and v3, the council verdict, and the independent V4 review.
- **Checked:** every factual claim we kept was checked twice before kickoff, on 17–18 Dec. Once by our scripts, and once independently by the V4 reviewer. The data rows match exactly; see the claim register in §7.
- **Kept from v3:**
  - offline-only product;
  - FOSDEM as the single dataset;
  - the closed planner spec;
  - the receipt ledger;
  - preview expiry;
  - the pairing and Host-header hardening;
  - the corrected shifts;
  - the team-size gate;
  - claim discipline.
- **Taken from V4:**
  - the second change happens in one publish, so B is closed at revision 3;
  - paper is tracked per sheet, and a screen counts as covered only after it is reported obscured or switched off;
  - incident closure is derived from the facts, never declared;
  - stricter receipt validity: issue time, process epoch, one authoritative client per door;
  - honest search outcomes, including *inconclusive*;
  - idempotency is resolved before the base check;
  - the server keeps the same port across restarts;
  - an access table per route;
  - `verify` reports what it did not check;
  - one consistent comparison of FOSDEM files, with the Nextcloud room-and-time case;
  - an old-ticket benchmark against a current-only sign;
  - protect the core before imports;
  - a Sunday pilot and a Monday retest;
  - the corrected video;
  - AI disclosure split into planning and implementation.
- **Where we disagree with V4:**
  - The door projection goes to P2, not P3. P3 already owns every screen and the recording; P2 lost the web layer and delivery.
  - The FOSDEM history work is pure data plus the projection with no new UI, so P1 builds it in parallel on Sunday.

---

## 0.5 · Judges' panel review

We role-played the Code Olympics panel scoring the master plan as if it had been built. Each line gives a judge's lens and their verdict.

| Lens | Verdict | What it changed |
|---|---|---|
| Main judge: security and resilience | Strong. Operator access is loopback-only, tokens are scoped, the Host allowlist is enforced, there are no outbound calls, and the crash drills are honest | Nothing |
| QA and reliability | The best test strategy we'd see: sequence attacks, out-of-order receipts, honest search outcomes, `verify` reporting what it skips | A load figure for the distributed-systems judges (**J4**) |
| Pragmatic delivery | Real risk of shipping half. The layer gates are what save it | Keep the gates absolute. Don't add anything beyond J1–J6 |
| Product designer | The vocabulary is engineer-speak (`door_rev`, ledger, "covered"). The first screen isn't designed. Attendees can't be reached off the LAN | **J1**, **J2**, **J3** |
| A judge with 15 minutes | Might never reach the moment that matters: the stale sheet next to a reconnected screen | **J1** guided drill, **J6** time budget |
| Code-quality reviewer, human or AI | Good boundaries, but no map of where to start reading | **J5** reading guide, **J7** API doc |

**Estimated weighted score out of 5.** These are role-play estimates, not data.

| What ships | Score |
|---|---|
| L0–L5 done well | **≈ 4.6** |
| L0–L2 plus part of L3 | ≈ 4.4 |
| L0–L1 only | ≈ 4.1 |

For reference, the published champions scored 4.31 (Summer 2026, adjusted) and 4.48 (2025). **The panel's verdict:** pick this project over the alternatives; win it by protecting the gates and by putting J1–J3 in front of every judge.

**Approaches considered**

- **A. The master plan as-is.** Strong, but loses points in the first five minutes.
- **B. The master plan plus judge-first upgrades.** *Chosen.* Each upgrade is small and fits an existing seam.
- **C. Delivery only, no planner.** Lower risk, but loses technical depth and the Innovation score.
- **D. Pivot to another idea.** Discards the research and the innovation edge.

**The judge-first upgrades**

| ID | Upgrade | Layer | Owner |
|---|---|---|---|
| **J1** | **Guided drill.** A dismissible panel on the desk listing E17's steps. Each step names the real control to use and shows a **live check computed from real state**, for example "✓ B reports update 3" or "✗ waiting for B". There are no animations and no faked results: if a check fails, the panel says so. It ends by pointing to `verify` | L2 | P4 (P3 styles it) |
| **J2** | **Human vocabulary and a designed first screen.** Internal terms never appear in the UI ([§2](#the-first-screen-and-the-words-on-it)) | L2 | P3 |
| **J3** | **Static attendee site.** "Publish for your website" writes a folder of plain HTML from the current revision (talk pages, plus a page per room answering *were you told to come here?*). The organizer uploads it wherever they like. Sheets can carry a QR code to that room's page once a base URL is set. The product still makes no outbound calls | L3, item 5 | P2 (reuses P3's templates) |
| **J4** | **Load check in `verify`.** 50 headless doors poll FOSDEM-sized data: 20 s by default inside `verify`, and the full 60 s with `--load-seconds 60` for the recorded evidence. Report p50 and p95 card latency, the error count, and the laptop it ran on | L2 | P2 |
| **J5** | **Reviewer reading guide.** The README names the five files to read first, and the order to read them in | L5 | P4 |
| **J6** | **A 15-minute judge path**, written into the README ([§8](#a-judge-with-15-minutes)) | L5 | P4 |
| **J7** | **API doc generated from the route table.** A test fails if `docs/API.md` drifts from the routes | L4 | P1 |

---

## 0.6 · What the AgentWare judges marked down, and what we changed

AgentWare 2026 had the same organizer and the same judging culture. Every project page has written feedback from human judges and from AI reviewers; the final score came from the human judges plus two scoring AI reviewers (Claude Opus 5.5 and GPT-6.1 Sol). On 18 Dec we read the written feedback for the top of the ranking:
- Copyhold (1st), prOwl (2nd), Nightclerk (3rd);
- Warden (4th), NIGHTSHIFT (5th), Countersign (6th);
- Hearth (7th, Best Kill Switch), Handover (9th).

Everything below is our paraphrase, not a quote.

**Where the top entries lost points**

| Entry · score · Usefulness | What the reviewers marked down |
|---|---|
| Copyhold · 90.95 · 3.9 | <ul><li>Simulated participants, and a clock running 1,200× real time.</li><li>One run per scenario, so no spread.</li><li>Docker 25+ and Node 24 make the judge's 15 minutes hard.</li><li>One trap result graded too kindly, and a baseline count that disagreed with its own table.</li><li>Replies trusted by the sender's name.</li></ul> |
| prOwl (us) · 90.49 · 3.9 | <ul><li>Live evidence almost entirely on our own repos, which held Usefulness at 4.</li><li>The watcher quit on a provider limit without telling anyone.</li><li>A redaction filter hid real file names in 6 of 20 reports.</li><li>The README needed a short start-here path first.</li></ul> |
| Nightclerk · 90.33 · 4.0 | <ul><li>A per-invoice cap was beaten by splitting one payment into two invoices.</li><li>The sandbox bank accepted any payment.</li><li>The video was mostly graphics, not continuous footage.</li></ul> |
| Warden · 90.09 · 4.0 | <ul><li>The default model provider was never run live.</li><li>The real-bug benchmark wasn't declared before running.</li><li>Stray log files were left in the repo.</li></ul> |
| NIGHTSHIFT · 89.94 · 4.1 | <ul><li>The video was animated text, and one judge said it badly hurt the entry.</li><li>It only handled incidents its authors had built.</li><li>Every adversarial run used the same simulated incident.</li><li>**The one judge who ran it end to end scored it 5 in every category.**</li></ul> |
| Countersign · 89.53 · 4.2 | <ul><li>Months called "unattended" had code playing the owner's approvals.</li><li>Evidence came from a dirty tree, or recorded no commit.</li><li>A canary test proved little.</li><li>The video was cut from three runs, half of it stat slides.</li><li>Judges wanted one claim-to-evidence table instead of a long README.</li></ul> |
| Hearth · 89.51 · 4.1 | <ul><li>The video didn't say a portal was slowed on purpose.</li><li>The dashboard credited "0 by a person" when a script clicked the approvals.</li><li>There was no live run in which the engine refused something.</li><li>The docs made it hard to tell live from replayed.</li><li>One judge couldn't open the video, so Demo was scored from traces.</li><li>There was no easy way to change basic settings.</li></ul> |
| Handover · 89.12 · 4.0 | <ul><li>Sender identity came from the From header alone.</li><li>Adversarial tests were scripted, not live.</li><li>Rules were hard-coded instead of kept in one editable place.</li></ul> |

**Three patterns**
1. **Usefulness stopped at about 4 for every entry whose evidence was its own sandbox.** The ask that repeats on every page: one run on inputs you didn't write.
2. **Small honesty slips cost points.** Scripts counted as people, slow-downs left unlabelled, evidence with no commit, tables that disagree.
3. **What a judge can run beats what they read.** The only full end-to-end judge run gave straight 5s. Slide videos and videos that wouldn't open lost Demo points.

**The upgrades (K1–K11)**, all folded into the sections below:

| ID | Upgrade | Answers | Layer | Owner | Tests |
|---|---|---|---|---|---|
| **K1** | **Runs on the judge's Python.** Floor lowered from 3.11 to **3.10**, because Ubuntu 22.04 LTS ships 3.10. CI on 3.10 and 3.13. A test proves the product imports only the standard library. No stray files in the repo | Copyhold's setup bar; Warden's and Nightclerk's hygiene notes | L0 | P4 | HY01 |
| **K2** | **Inputs we didn't write.** (a) Close every FOSDEM Saturday room in every slot where it hosts a talk, and report what the planner does across all of them. (b) One outside organizer's real past schedule and one change they really made, run cold | prOwl, NIGHTSHIFT, Warden, Copyhold | (a) L4 · (b) Sun–Mon | P1 | CS01, O1 |
| **K3** | **Load a newer version of your schedule.** Re-upload `schedule.xml` or the CSV; the desk diffs it by ID into moves, retimes, additions and removals; it is previewed and published like any manual change. Scenario H then runs through this product path, not a special switch | Every podium entry was asked to connect to the real system. Our pretalx and FOSDEM personas change the schedule in pretalx, not in our desk | L3 item 2b | P1 · P2 · P3 | U08, U09 |
| **K4** | **A mis-tap can't close the incident.** Every printed sheet carries a 4-character check code under its ID. A volunteer's *posted* or *removed* report counts only with the right code. The desk can override with a reason, and the report labels it | Copyhold's and Handover's unauthenticated replies | L1–L2 | P4 · P3 | E21 |
| **K5** | **No silent stops.** The desk shows a banner within 5 s of losing the server, with the restart command. A write failure at publish returns *nothing was published*, keeps the old head, and stays visible | prOwl's silent exit | L2 | P3 · P2 · P4 | E22, E23 |
| **K6** | **Sequences, repeated, checked by an independent oracle.**<ul><li>**SEQ01:** seeded random sequences of publishes, pauses, delayed, dropped, duplicated and reordered receipts, rebinds, restarts and sheet reports.</li><li>**E24:** the crash drill at random points, 50 times.</li><li>**E17:** repeated 20 times.</li><li>**SEQ02:** the same seeds run against a naive desk, declared in advance, as a protections-off baseline.</li></ul> | Copyhold's one-run sample (its 13,000-step fuzz was praised); NIGHTSHIFT's on/off comparison; prOwl's repeated kill-recovery | L2 (SEQ01, E24) · L4 (SEQ02) | P4 · P2 | SEQ01, SEQ02, E24 |
| **K7** | **The overnight soak.** The S2 build runs 6 hours on a spare machine with 20 doors, a change every 5 minutes, and a kill and restart every hour, logging memory, latency, errors and invariants | Countersign's real-time run; Endurance itself | Sun night | P2 | SOAK01 |
| **K8** | **Approvals and limits are scoped.**<ul><li>A notice override covers only its own preview.</li><li>A confirmed seat shortfall is void if the demand changes.</li><li>Pairing guesses spread over several clients still burn the code.</li></ul> | Nightclerk's split invoices; Handover's approval bound to a digest | L1–L3 | P2 · P4 | R27, M07, D10 |
| **K9** | **Imports keep real titles, say what they skipped, and basic settings are editable.**<ul><li>Legitimate odd titles (`@scale`, `+1`, `C++ <templates>`, Arabic, emoji) survive every surface.</li><li>An import summary accounts for every row.</li><li>Event name, notice minutes and assumed-demand % are edited on the desk.</li><li>Every tunable lives in one module.</li></ul> | prOwl's over-broad filter; Copyhold's silent filing; Hearth's settings; Handover's hard-coded rules | L3 | P1 · P3 | U06, U07, U10 |
| **K10** | **Evidence that can't drift.**<ul><li>Evidence files record the commit, a clean-tree flag, and the Python and SQLite versions; `verify --record` refuses a dirty tree.</li><li>A test checks every number in the README against those files.</li><li>History is hash-chained, and `verify` names the first altered row.</li></ul> | Countersign's dirty-tree evidence; Copyhold's mismatched table; the chained audit trail praised on every podium page | L2 (stamp) · L4 (T01) · L5 (CL01) | P4 · P2 | CL01, T01 |
| **K11** | **What the judge sees.**<ul><li>Every scripted or simulated actor is labelled.</li><li>The README's first screen holds the commands, a real-vs-simulated table and a "Try to break it" list.</li><li>One uncut, readable screen recording with no stat slides, reachable from YouTube and from the GitHub release.</li></ul> | Hearth, Countersign, NIGHTSHIFT, Nightclerk | L5 | P4 · P3 | Release gate |

**What we did not take, and why:**
- **A kill switch.** That is an agent concept. A human desk's equivalents already exist: Hold, and a sign that hides its directions when contact is lost.
- **HMAC-keyed history.** A local attacker who can edit the database can read the key too. We chain without a key and state the limit in THREATS.
- **More formats (Sessionize, ICS).** The CSV template stays the universal path, so "four finished features" still holds.
- **A hosted demo.** The product never goes public, and judges run it locally in one command.

**Cost and cuts.**
- **Where the cost lands:** most of K1–K11 is tests and wording on existing seams. The product work is K3, K4, K5 and K9's settings.
- **The §0.5 pragmatic-delivery warning still applies.** Those four are the only new product behaviour, each on a seam that already exists, and each has a place in the cut order.
- **What K3 saves:** it removes Scenario H's separate desk switch.
- **Cut first:** if time runs short, T01's `verify` walk, SEQ02, SOAK01, CS01 and O1 go first, ahead of the existing cut list in §5.
- **Never cut:** K1, K4, K5, K8 and SEQ01, because they protect correctness.

**The score.** The §0.5 estimates are unchanged. These upgrades don't raise the ceiling on paper. They remove deductions this organizer's judges actually made.

---

## 1 · Rules and judging (verified 17–18 Dec)

**Rules from the [brief](https://codeolympics.com/winter-2026/brief/) and the [event page](https://codeolympics.com/winter-2026/):**

- All code is written between 18 Dec 18:00 UTC and 21 Dec 18:00 UTC.
- Teams of 1–4, one lane, one project. **Each member registers individually.** You name the lane at submission.
- Submit a public GitHub repo (keep it public through 8 Jan 2027) and a README covering: discipline, commands, decisions, and AI use. Add one way to see the project; we'll use a short video. The test-command field is optional for Endurance; fill it in.
- The latest submission counts, but **code is judged as of the deadline.**
- **Endurance** rewards "scope delivered end to end, and how well the parts hold together." Ten half-built features lose to four finished ones.
- **Scoring:** Functionality 30, Discipline Mastery 30, Code Quality 20, Innovation 20, averaged over several judges. The overall champion is the highest score across all lanes.

**Who judges.** Senior engineers. The main judge, Sergii Demianchuk (Cisco Security & Trust), describes Endurance as "resilient systems." The bench is strong on QA, reliability and distributed systems. The site describes hostile-input testing for Precision, not Endurance. We prepare for it anyway, without assuming any particular review procedure.

**What this organizer rewarded last time.** The [AgentWare 2026 results](https://agentwarehack.com/winners/) cover 525 teams reviewed, of which 86 were finalists.

- **Copyhold (1st):** a narrow, complete job with read-back. Marked down for setup friction, one run per scenario, and a results table that disagreed with itself.
- **prOwl (2nd):** praised for recovery and offline evidence. Asked for evidence beyond its own examples, a leaner README, and a visible response when a service fails.
- **Nightclerk (3rd):** a reviewer defeated a payment cap by splitting one payment into a *sequence* of two.
- **Top 10 (NIGHTSHIFT, Countersign, Hearth and others):** slide videos and unreachable videos lost Demo points. Scripted "humans" and dirty-tree evidence lost credibility. A judge who ran one entry end to end gave it 5 in every category.

**Lessons** (the full per-entry reading is in [§0.6](#06--what-the-agentware-judges-marked-down-and-what-we-changed)):
- test sequences, not just individual cases, and repeat them;
- derive every results table from an actual run, stamped with its commit;
- use real data and real organizers outside our control;
- never let a failure be silent;
- give judges one quick path, and let them watch the system refuse something.

[Summer 2026](https://codeolympics.com/2026/)'s podium scored 4.312 / 4.241 / 4.177, under a different rubric with statistical adjustment. Margins at the top are tenths of a point.

**Prior art to credit, without claiming firsts:**
- [pretalx](https://docs.pretalx.org/user/schedule/) has drafts, releases and changelogs;
- [UniTime](https://www.unitime.org/uct_courses.php) suggests low-impact changes when a room is lost;
- [Jomablue](https://support.jomablue.com/kb/article/474/digital-signage) offers dynamic session signs;
- Timefold covers minimal-disruption replanning.

Lead with the behaviour a judge can test.

---

## 2 · The product

### Roles and surfaces

| Role | Surface | Can do |
|---|---|---|
| Organizer | Desk with an embedded 4-door wall (loopback only) | Load their own schedule, and later **load a newer version of it** (K3); edit event settings and room seats; make **manual changes** (move, swap, retime, cancel, add a replacement); close a room and get the planner's repair; preview; publish; hold; print sheets (including start-of-day sheets); confirm a screen is obscured; view the incident report |
| Door | A sign page with exactly **one authoritative client per door** | Render its card and report what it rendered |
| Attendee | A server-rendered page that works without JavaScript | Find a talk by title, old title, **old room** or stable link |
| Volunteer | A task list (local by default, a phone over the LAN as an option) | Report a sheet as posted or removed **using the check code printed on it** (K4), and a screen as obscured or off |

**Local default.** One command opens the desk with a four-door wall. Each tile is a real, independently polling client with its own binding. Pausing B stops its traffic. The wall is labelled *local browser clients on one machine*. Real phones and tablets at doors over the LAN come in Layer 3, because a real event needs them. **Mirrors and previews never send acknowledgments.**

### The primary incident (Scenario A: real schedule, simulated incident)

**Data.** FOSDEM 2025, Saturday 1 Feb, 10:30–11:00, from the [schedule](https://archive.fosdem.org/2025/schedule/xml) and [room capacities](https://archive.fosdem.org/2025/schedule/rooms/) (CC BY 2.0 BE). Room D's first listed Saturday track starts at 15:00, so treating it as free at 10:30 is a **simulation assumption**, as are the closure and the demand figures.

| Door | Room | Seats | Talk (10:30–11:00) | Simulated demand |
|---|---|---:|---|---:|
| A | UD2.120 (Chavanne) | 446 | The state of Go | 340 |
| B | UD2.218A | 363 | Spegel, P2P image sharing in Kubernetes | 300 |
| C | UB5.132 | 306 | Apache Iceberg, table format V3 | 280 |
| D | UA2.220 (Guillissen) | 292 | — | — |

| Stage | Schedule truth | What someone at B needs | What the desk may claim |
|---|---|---|---|
| **1 · baseline** (rev 1) | Go A · Spegel B · Iceberg C | Spegel here | B last reported rev 1 |
| **2 · A lost**, B paused before publish (rev 2) | Go **B** · Spegel **C** · Iceberg **D** | Go is arriving here; Spegel has moved to UB5.132 (shown on sheet **S-B-2-01** or the preview; B's screen hasn't got this yet) | *B last reported 1 · owes 2*. Printing the sheet changes nothing. |
| **3 · reopen A and lose B, in one publish** (rev 3) | Go **A** · Spegel C · Iceberg D · **B unavailable** | *This room is unavailable 10:30–11:00. Go → UD2.120. Spegel → UB5.132.* | A volunteer reports S-B-2-01 *posted* after rev 3 exists → **stale sheet** task. B owes 3. |
| **3 · B reconnects** | No new publication | B shows rev 3 directly, skipping 2. A shows Go with no redirect to itself. | B reported 3. **S-B-2-01 still needs removing.** |
| **3 · sheet removed** | — | — | The incident closes, *derived*: every affected door is current or covered, and no stale sheet remains. |
| **Restart** | Head stays at 3 | Old instructions never overwrite rev 3 | History, sheets and tasks survive. Live status reads *unknown since restart* until doors report again on the **same port**. |

**The door at B at revision 3:**

```text
UD2.218A                  10:30–11:00          Update 3 · REPLAY Sat 1 Feb 10:22

THIS ROOM IS UNAVAILABLE 10:30–11:00

LOOKING FOR THE STATE OF GO?      GO TO UD2.120 (Chavanne) · 10:30
LOOKING FOR SPEGEL?               GO TO UB5.132 · 10:30
```

### The first screen and the words on it

This is J2, owned by P3. A judge should understand the desk without reading anything.

```text
WRONG DOOR · FOSDEM 2025 (real schedule) · simulated incident      REPLAY Sat 1 Feb 10:20  [advance ▸]
───────────────────────────────────────────────┬────────────────────────────────────────────────────
DOORS                                          │ WHAT'S HAPPENING
 UD2.120   The state of Go · 10:30   ● Up to date │ Nothing has changed yet.
 UD2.218A  Spegel · 10:30            ● Up to date │
 UB5.132   Iceberg · 10:30           ● Up to date │ [ Lose a room… ]   [ Make a change… ]
 UA2.220   —                         ● Up to date │
 Paper: 4 start-of-day sheets up                │ Try it: Go needs [ 340 ] seats
───────────────────────────────────────────────┴────────────────────────────────────────────────────
GUIDED DRILL · step 1 of 7 · Lose UD2.120 for 10:30–11:00 and preview the fix                [hide]
```

After publishing, with door B paused:

```text
 UD2.218A  Go arrives · Spegel → UB5.132   ✗ Screen hasn't updated (last: update 1)
                                           [ Print sheet ]  [ Screen covered/off ]
```

| Internal term (code and docs only) | What the screen says |
|---|---|
| current | ● **Up to date** |
| behind | ✗ **Screen hasn't updated** (last: update N) |
| no recent contact | ✗ **No contact for 2 min** |
| unknown since restart | ○ **Waiting to hear from this screen** |
| stale present | ⚠ **OLD SHEET STILL UP · S-B-2-01 · remove it** |
| covered | door shows **Done** |
| incident closed | **All doors done** |
| `door_rev` | **update N** |

Colour is never the only signal: every state has an icon and words. Large type on the signs, visible keyboard focus, reduced motion, and narrow screens stack the panels into one column.

### Demand breakpoints (the judge's slider)

In the sandbox, Spegel needs 300 and Iceberg 280. Assume positive integers, no locks, and identical intervals. A is closed; the other rooms have B 363, C 306 and D 292 seats.

| Go demand | Result |
|---|---|
| 1–292 | **1 move:** Go → D |
| 293–306 | **2 moves:** Go → C, Iceberg → D |
| 307–363 | **3 moves:** Go → B, Spegel → C, Iceberg → D |
| ≥ 364 | **Impossible (proven):** no open room fits Go |
| Go 340 with Spegel 307 | **Impossible (proven):** both need B at the same time. 961 seats ≥ 927 required, and it still can't fit |

The desk explains any value the judge picks, live. A rejected repair leaves the published schedule unchanged. **Hold** is a separate, explicit operator action.

### Scenario H · FOSDEM's real history (Layer 4)

**Sources:**
- **J:** the Internet Archive capture of `fosdem.org/2025/schedule/xml`, taken 2025-01-30 09:56:51 UTC.
- **A:** the final [archive XML](https://archive.fosdem.org/2025/schedule/xml).

Both are FOSDEM content under CC BY 2.0 BE. They are re-fetched in-window, pinned by SHA-256, and reduced to the fields we need, with our transformations described. **The comparison is J → A throughout.**

**What changed between J and A** (verified twice before kickoff; regenerate in-window):
- 1,071 shared GUIDs; 34 added; 18 removed.
- **31** changed room; **16** changed start or duration; **1** changed both.
- **46** distinct shared talks changed.
- The room changes are:
  - 17 Free Java talks: UD2.208 → UA2.118;
  - 12 Social Web talks: UA2.118 → UD2.208;
  - the **Nextcloud BOF**, GUID `300f8a08-5aea-5a74-81bf-7eca3dc24f9c`: AW1.121 **14:00** → H.3244 **17:00**;
  - one Matrix talk.
- Two Swift talks in K.4.401 swapped 15:10 and 15:25.

**What it shows:**
1. **Nextcloud at AW1.121, 13:55** (the flagship old-ticket case). The door must say *H.3244 at 17:00*. A notice giving only the room sends people three hours early. A current-only sign says nothing at all.
2. **OpenJDK at UD2.208, 10:20.** A grouped line: *The Free Java devroom is now in UA2.118 (Henriot) · same times*. A track is grouped only if all of that day's sessions in the track are in one room **with unchanged start times**, and at least three moved away from this door.
3. **The Swift swap at K.4.401.** Same room, different times. The redirect rule compares **room and start time**, never the room alone.

**Real data breaks careless code, so:**
- Replays are **structural**: identity, intervals, rooms. Never apply the simulated 80% demand to them; Social Web moving to 174 seats would "fail".
- Disappearance is *"no longer on the schedule"*, never "cancelled". Titles containing "cancelled" are flagged for review, not parsed.
- A redirect to a session whose new start has already passed shows its current status (*started at 10:10* / *ended*), never a stale "go to".
- Rooms are keyed by a canonical ID (`UD2.120`), with the nickname as a display label (`Chavanne`). Capacity joins must be one-to-one.
- Old titles stay searchable when a GUID survives a rename.

### The old-ticket benchmark (Layer 4, the innovation evidence)

This is predeclared in `docs/EVIDENCE.md` before it is first run.

- **Question**, for every changed or removed GUID between J and A: *"You hold the 30 January schedule. You arrive at the old room 5 minutes before the old start. Where and when should you go?"*
- **Expected answers** come independently from reading A for each GUID. P1 prepares them and P4 reviews them.
- **Systems compared:**
  1. a current-only door (shows who is in the room now and next);
  2. the current timetable searched by title;
  3. the Wrong Door door card.
- **Outcomes:** correct room and start · wrong instruction · missing answer · needs review. *Direct at the door* is reported separately from *needed a search*. A baseline that can't answer counts as **missing**, not wrong. A grouped line counts as correct for time only if it states the time.
- **Report:** the actual denominators, every row, and every failure. Name any subset that isn't supported.

### What every door can say

| State | Text |
|---|---|
| Here now / up next | Title, time, *Previously ‹room›* |
| Moved away | *Looking for ‹title›? Go to ‹room› · ‹time›* (time always shown when it changed), or the grouped devroom line |
| Already started or ended elsewhere | *‹title› started at ‹time› in ‹room›* / *has ended* |
| No longer listed | *‹title› is no longer on the schedule* |
| On hold | *‹title› · on hold · check the desk* |
| Room unavailable | *This room is unavailable ‹window›* |
| Out of date | Directions hidden; *This sign may be out of date · check the desk* |

Each door shows at most 4 redirect lines, then *+N more · see the attendee page*. This is tested with a door that has 20 redirects.

**The old-ticket rule.** For each session, record every **(room, start, end)** it has been *published* with since the scenario's baseline. Drafts never count. A door shows the **current** state of every session it ever hosted whose room *or* time has changed since, directly, never by following a chain of redirects. A self-redirect is dropped **only** when room and time both match the current state.

### Is it a real product? End-to-end walkthrough (paper test, 18 Dec)

**Why it matters.** Code Olympics has no "usefulness" line in its rubric. Usefulness still drives Functionality ("it works as described"), Innovation ("a familiar problem solved in a better way"), and every judge's first question: *would anyone actually use this?* At AgentWare, usefulness was prOwl's weakest score. No code may exist before kickoff, so this test walks real organizers through a full event day on the plan as written. Kickoff-day versions of it then become gates: G4b, the pilot, and the retest.

**What real events actually change** (research data from 17–18 Dec; regenerate anything you publish, per §7):

| Source | Room moves | Time moves | Added | Removed |
|---|---:|---:|---:|---:|
| 7 pretalx conferences, versions published during the event | 11 | 5 | 10 | 9 |
| FOSDEM 2025, 30 Jan capture → final (J → A) | 31 | 16 | 34 | 18 |

**Every change we observed was a move, a swap, a retime, an addition or a removal.** A room closure never appears in a schedule file, so we can't count how often the planner's case happens. Conclusion: manual changes are the everyday job and the planner is the rare, high-stakes one. **A real product needs both, and the plan before this walkthrough only had the rare one.**

**Three personas, one event day each:**

| Step | 1 · Campus tech-fest organizer (6 rooms, ~400 people, schedule in a Google Sheet, volunteers with phones, no pretalx) | 2 · Community conference on pretalx (8 rooms, a few tablets at doors) | 3 · FOSDEM-scale volunteer team (35 rooms, almost no door screens) |
|---|---|---|---|
| The day before | Load the sheet. **Gap: only XML upload, and not until L4** → **fix F2** | Load `schedule.xml`. **Gap: upload was L4** → **F2** | Load `schedule.xml` and 35 room seat counts. **Gap: no seats screen** → **F2** |
| Morning setup | Old phones at doors. **Gap: LAN was L4; venue Wi-Fi blocks device-to-device traffic** → **F6** | Tablets sleep after 2 minutes → **F6** | Paper only. **Gap: a door without a screen could never close** → **F4**. **Gap: the morning's printed paper isn't tracked** → **F5** |
| First change of the day | A speaker is stuck in traffic, so swap two talks. **Gap: no manual changes at all** → **F1** | A talk is cancelled and a replacement added (EuroPython v0.40's real pattern) → **F1** | A whole devroom swap (FOSDEM's real pattern) → **F1** |
| Room loss | The AC fails, so close the room and get the planner's repair. **Gap: it asks for every talk's seat demand** → **F3** | Same → **F3** | Same, across 35 rooms (L4 R21) |
| Attendees | Most phones aren't on the laptop's network → **F7** | Same → **F7** | Same → **F7** |
| After | Incident report ✓ | Report ✓; export an updated `schedule.xml` (L4 round trip) | Report ✓ |
| **Can they complete the day?** | **Before the fixes: no. After L3: yes** | **Before: partly. After L3: yes** | **Before: partly. After L3: yes** |

**Findings and fixes, all folded into the layers below:**

- **F1 · Manual changes** (the biggest gap). Move, swap (two or more talks exchange rooms in one publish), retime, cancel, and add a replacement. Each one is a draft that goes through the same preview → publish → door projection, and the projection already handles moves, retimes, additions and removals for the history scenario. Double-booking is always blocked. A seat shortfall gives a warning that must be explicitly confirmed, and is recorded in the revision.
- **F2 · Use my schedule.** Accept pretalx/frab `schedule.xml`, **or one documented CSV template** (Google Sheets → File → Download → CSV). Add a **seats table** to the desk. A room with no seat count is flagged, and the planner never uses it until seats are entered.

**The CSV template.** These columns are frozen in `CONTRACTS.md` at H2:

| Column | Required | Notes |
|---|---|---|
| `date` | yes | `YYYY-MM-DD` |
| `start`, `end` | yes | 24-hour `HH:MM`, event-local, half-open |
| `room` | yes | The room code people see on the door |
| `title` | yes | Up to 300 characters, rendered as literal text |
| `track` | no | |
| `id` | no | A stable ID. If it's missing, one is derived from date + start + room + title, and the desk warns that later edits to the sheet will create new IDs |
| `seats_needed` | no | Marked *given* if present, otherwise *assumed* at incident time |

Room seats go in the desk's seats table, or in an optional `rooms.csv` with columns `room,seats,screen` (`yes`/`no`). The desk offers a downloadable template file with two example rows.
- **F3 · Ask for demand only when it's needed.** Closing a room asks for seats only for the affected talks. The default is ⌈80% of the talk's current room⌉, editable and labelled *assumed*.
- **F4 · Doors without screens.** A room can be marked *no screen*. Such a door counts as covered by a current sheet alone.
- **F5 · Start-of-day sheets.** "Print all doors" creates `S-‹door›-1-01` for every door, so the day's first paper is tracked and goes stale correctly later. Organizers use these sheets instead of untracked prints.
- **F6 · Real devices.** LAN pairing moves to L3. Add `docs/SETUP_AT_A_VENUE.md`, covering three things. Venue Wi-Fi often blocks device-to-device traffic, so bring a travel router or use a phone hotspot. Set screen timeout to *never*: browsers block the Wake Lock API on plain-http LAN pages, because it needs a secure context. Keep chargers plugged in.
- **F7 · Attendee reach.** The live attendee page works for phones on the same network. For everyone else there are two channels. Doors and paper are the core. The **static attendee site (J3)** is a folder of plain HTML the organizer uploads to their own website after each publish, and printed sheets can carry a QR code to that room's page. The product itself still makes no outbound calls and is never hosted publicly. LIMITS and the README state that the static site is only as current as its last upload.
- **F8 · Windows organizers.** The README has a one-line Python install step (python.org, tick *Add to PATH*), tested on a clean Windows account.
- **F9 · Load a newer version (K3).** Personas 2 and 3 make their changes in pretalx, not in our desk. Retyping every change would mean doing it twice, so they wouldn't use the desk mid-event. "Load a newer version" takes the fresh `schedule.xml` or CSV and diffs it against the head by GUID (or the CSV `id`). It shows moves, retimes, additions and removals as one draft, then previews and publishes it under exactly the manual-change rules. Rooms new to the event arrive with *unknown seats*. A CSV without an `id` column can't tell a moved talk from a removed one plus an added one, so the desk says how many talks *look* removed and added, and suggests adding an `id` column.

**Usefulness evidence to collect during the window, separately from product evidence:**

1. **G4b · New-event test.** A non-author gets only the README and a CSV exported from a sample Google Sheet made in-window (4 rooms, 12 talks). In ≤ 15 minutes, without help, they must: create the event, enter seats, print start-of-day sheets, pair one device (if L3 item 5 shipped), make one swap and one cancellation, publish, and close the incident.
2. **Dogfood real changes.** Use a locally downloaded export, not committed (see §7). Reproduce SciPy 2024 v0.32's six-talk swap and EuroPython 2025 v0.40's cancellation and addition with manual changes. Check that the doors say what the real organizers needed said.
3. **Organizer conversations.** Message 5 real organizers (campus fests, meetups, a pretalx-run conference) **before kickoff**, because replies take time. Ask three questions: *How do you handle a room or time change today? What goes wrong? Would door confirmations and paper tracking help?* Record answers anonymously, with permission, in `docs/EVIDENCE.md`. These are interviews, not proof of adoption.
4. **O1 · Outside schedule trial (K2b).** In the same message, ask for a past event's schedule export (CSV, spreadsheet or `schedule.xml`) and one change they really made on the day. A non-author imports it cold on Sunday evening or Monday morning and makes that change, then sends the organizer screenshots of the affected door signs. Ask the organizer: *would this have sent your attendees to the right place, at the right time?* Record the time taken, every problem, and their answer. Their data is never committed without written permission; `EVIDENCE.md` gets a redacted summary. If nobody replies in time, say so and make no claim.

### Layers: build over and over, ship at every layer

Each layer ends the same way: a non-author does a fresh clone, runs the layer's gate, then everyone fixes, commits, and (at S1/S2/S3) submits. **Never start layer N+1 until layer N is green.**

| Layer | Contents | Gate | Target |
|---|---|---|---|
| **L0 · skeleton** | One command serves the desk and a sign; a stored card renders; a real receipt is recorded; CI runs on **Python 3.10 and 3.13** with the stdlib-only import test (K1); the store writes hash-chain columns from schema v1 (K10) | G1 | Sat 05:00 handoff → confirmed at **Sat 12:30** |
| **L1 · first incident** | 4-room fixture; demand edits; planner (closed spec, honest outcomes); preview binding; atomic publish; door cards; ledger receipts; freshness; pause; attendee lookup by old room; print sheet with sheet ID **and check code** (K4); conflict and invalid-edit handling | **G2:** a non-author goes preview → pause → publish → B outstanding → reconnect. R01, R07, first invalid edit | **Sat 20:00 → S1 by 23:00** |
| **L2 · protect the core** | <ul><li>Second change in one publish (R12).</li><li>Sheet lifecycle with **check codes** (K4) and *screen obscured/off*; derived incident closure.</li><li>Restart semantics with a stable port; hold; idempotent retry.</li><li>**No silent stops**: desk banner and fail-closed writes (K5).</li><li>**SEQ01 sequence fuzz with an independent oracle, and E24's repeated crash drill** (K6).</li><li>Incident report.</li><li>Small `verify` including the **load check (J4)** and **stamped evidence** (K10).</li><li>Playwright run of E17 in CI.</li><li>**Guided drill (J1)**; **human wording and the designed first screen (J2)**.</li></ul> | **G3** (Sun 11:30): second change, stale sheet and restart integrated. **G4** (Sun 16:00–20:00): E17 passes in the browser and over HTTP; SEQ01 green; outsider pilot | **S2 by Sun 23:00**, then the **SOAK01** overnight run on the S2 commit (K7) |
| **L3 · real event (usefulness)** — in this order, each only after the previous one is green | <ol><li>**Manual changes** (F1).</li><li>**Use my schedule**: `schedule.xml` or the CSV template, plus the seats-and-settings table, the import summary, and literal titles (F2, K9). **2b. Load a newer version** (F9, K3).</li><li>**Demand asked only at the incident** (F3).</li><li>**Doors without screens and start-of-day sheets** (F4, F5).</li><li>**Static attendee site (J3)**: "Publish for your website", with an optional QR code on sheets (F7).</li><li>**Phones and tablets as doors over the LAN**: code pairing, hardening, venue setup guide (F6).</li></ol> | **G4b · New-event test** (≤ 15 min, non-author, no help) + M01–M07, U01–U10, P01–P03, A01–A03, D07–D08, D10 | Sunday, finished by the **20:00 feature stop** |
| **L4 · proof** (Mon 07:30–10:30, only if L3 is green) | <ul><li>Scenario H (Nextcloud, Free Java, Swift), loaded **through "Load a newer version"** if 2b shipped, and the old-ticket benchmark in `verify`.</li><li>**The real-data closure sweep (CS01)** and the **naive-desk baseline (SEQ02)**.</li></ul>P1 builds the history, benchmark and sweep as pure, offline code on Sunday, so only the wiring is left.<ul><li>**`schedule.xml` export round trip** (RT01).</li><li>**API doc generated from the route table (J7)**.</li><li>**Tamper check in `verify` (T01)**.</li><li>Full-Saturday repair (R21).</li></ul> | H01–H06, CS01, SEQ02, RT01, J7 sync test, T01, R21 | Before the 10:30 freeze |
| **L5 · finish** | <ul><li>**P3 polish pass, Mon 07:30–09:30**: sign typography and spacing, the amber and green states, print layout, the desk's first screen.</li><li>The blind retest; fresh clones on 3 operating systems.</li><li>README with **the reading guide (J5)**, **the 15-minute judge path (J6)**, the real-vs-simulated table and "Try to break it" (K11).</li><li>**The claims test (CL01)**.</li><li>Video; S3; git tags `s1`, `s2`, `s3` at each submission.</li></ul> | Final gate in §8 | Mon 17:30 |

**Protect the usefulness core.**
- L3 items 1 and 2 (manual changes and "use my schedule") come before anything in L4. An entry that can't load a real schedule and make everyday changes isn't a real product, however strong its evidence.
- Item 2b (load a newer version) is cut only after items 6, 5 and 3. If it is cut, Task 27 keeps its own Scenario H switch, as originally planned.

**Cut first:**
- the 7-event survey (it stays out of the product and the README);
- a keyed (HMAC) history chain, Sessionize or ICS import, a hosted demo (see §0.6, "What we did not take");
- stars, ICS, room OPEN/FULL;
- generic rollback;
- any file format beyond `schedule.xml` and the one CSV template;
- pairing polish, analytics, animations;
- QR codes anywhere except J3's optional sheet code. That one uses a single vendored, MIT-licensed encoder with its licence recorded; without it, sheets print the short URL instead.

**Never:**
- ticketing, accounts, email or SMS, AI scheduling;
- indoor navigation, crowd advice, emergency messaging;
- public deployment;
- any outbound network call from the product;
- unlicensed data in the repo.

---

## 3 · System contract

### Stack and commands

- **Runtime:** Python **3.10+** (K1), standard library only. A test (HY01) parses every product module's imports and fails on anything outside `sys.stdlib_module_names` and `wrongdoor`.
- **Why 3.10:**
  - Ubuntu 22.04 LTS ships 3.10, and a judge shouldn't need to install a newer Python.
  - 3.10 reached end of life in October 2026, so CI also runs the newest release (3.13).
  - **Don't use these 3.11-only features:**
    - `tomllib`, `enum.StrEnum`, `datetime.UTC`, `hashlib.file_digest`, `contextlib.chdir`, `sqlite3.Blob`, exception groups;
    - `fromisoformat` with a trailing `Z` (use one helper);
    - the CI job on 3.10 is what catches any that slip through; set ruff's `target-version = "py310"` so it never suggests newer syntax.
- **SQL:** avoid `RETURNING`, `STRICT` tables and the `->>` operator, so the bundled SQLite of older Pythons works. `verify` prints the SQLite version.
- **Frontend:** plain HTML, CSS and ES modules, no build step.
- **Dev only:** ruff and Playwright, via `requirements-dev.txt`.

| Command | Behaviour |
|---|---|
| `python -m wrongdoor` | Creates storage if needed and **reuses the port saved from the last run** (default 8765). If that port is busy, it exits with one clear line and a `--port` hint. Prints the desk URL with the operator key in the `#fragment`. Never wipes data. |
| `python -m wrongdoor --reset-demo` | A fresh sandbox. Other events are kept. |
| `python -m unittest discover -s tests -v` | The offline suite, under 60 s. Collecting zero tests is a failure. |
| `python -m wrongdoor verify` | An ASCII scorecard ([§6](#verify-what-it-proves-and-what-it-does-not)), under 90 s. |
| `python -m wrongdoor verify --full` | Adds the slow sections: SEQ01 at 1,000 seeds, E24 at 50 kills, E17 × 20, the full CS01 sweep and the 60 s load check. Several minutes. |
| `python -m wrongdoor verify --record` | Runs `--full` and writes `evidence/<section>.json`. Each file holds the commit SHA, `dirty: false`, the Python, SQLite and OS versions, the date, the command and the denominators. **On a dirty tree it refuses**, prints one line, and exits 4 (K10). |
| `python tools/soak.py --hours 6` | **Developer tool** (K7). Runs SOAK01 against a fresh data directory and writes `evidence/soak-<sha>.json`. |
| `python -m wrongdoor --lan` (L3) | Serves door, volunteer and attendee routes on the LAN. Operator routes stay on loopback. |
| `python tools/prepare_fosdem.py` | **Developer tool, written in-window.** Fetches J and A, checks the pinned hashes, and writes the reduced data plus `PROVENANCE.md`. Never run by the app or the tests. |

**Windows:**
- Document both `py -3` and `python`.
- Terminal output must be ASCII-safe.
- Paths with spaces or Unicode must work.
- Give clear errors for a read-only data directory or a missing `sqlite3`.
- Don't use `zoneinfo`; use the UTC offsets in the XML.
- On Python below 3.10, print a one-line error.

### Modules and owners

| Module | Owner | Owns | Must never |
|---|---|---|---|
| `model.py` | P1 | Dataclasses | Contain logic |
| `rules.py` | P1 | **Every tunable, with its default and a one-line reason** (notice, demand %, K, time limit, poll, freshness, receipt window, caps) (K9). Event settings override only the ones marked *per event* | Be duplicated as literals anywhere else |
| `schedule.py` | P1 | Half-open intervals; canonical rooms; the single validator; `diff`; demand assumptions (rounded up) | Touch SQL, HTTP or HTML |
| `repair.py`, `baseline.py` | P1 | Closed planner spec and outcomes; direct and greedy baselines | Write to the database |
| `history.py`, `benchmark.py`, `sweep.py` | P1 | Pinned-data loader; the old-ticket benchmark; the real-data closure sweep (CS01) | Change the product's data |
| `formats/` | P1 | Parsers for `schedule.xml` (pretalx, frab, FOSDEM) and the CSV template; errors that name the row and column, or line and field; size caps; the `schedule.xml` exporter for the round trip | Write to the store, or decide whether a schedule is valid (`schedule.validate` does that) |
| `store.py` | P2 | SQLite schema and migrations; revisions; every observation record (receipts, sheets, screen states); invariant checker | Decide whether an observation is trusted |
| `publish.py` | P2 | Preview binding and expiry; idempotency-first publish; hold | Accept assignments computed by a client |
| `views.py` | P2 | **The one source of door instructions**: door cards, `door_rev`, the old-ticket rule, grouping and overflow, attendee and report projections | Compute a second schedule |
| `delivery.py` | **P4** | When an observation is trusted: binding authority, receipt validity, freshness, sheet and screen states, **derived incident closure** | Write HTML |
| `web.py` | P4 | Routes; the access table; Host allowlist; origin checks; caps and timeouts; static allowlist; error mapping | Hold state of its own |
| `verify.py` | P4 | The scorecard. Each owner supplies their own checks. | Touch user events |
| `static/`, `templates/` | P3 | Desk, wall, sign, attendee, volunteer, print | Decide anything; they display decisions |

### Access, route by route

| Route family | Who | Auth | Reachable from |
|---|---|---|---|
| Preview, publish, hold, edits, print, confirm screen obscured, report, create pairing code | Organizer | Operator key header, plus same-origin and Host allowlist | Loopback only, always |
| `GET` card, `POST` receipt | Door | Door binding token, scoped to event, door and binding; one authoritative binding per door | Loopback (LAN in L3) |
| `GET` tasks, `POST` sheet or screen report | Volunteer | Volunteer token, scoped to event. A sheet report also needs **that sheet's check code** (K4) | Loopback (LAN in L3) |
| Attendee pages | Anyone | None; read only | Loopback (LAN in L3) |
| Redeem pairing code (L3) | Device | Single-use 6-digit code, valid 2 minutes, constant-time compare; 5 failures per minute per client; code burned after 10 failures | LAN |

Every route has: a Host allowlist (`127.0.0.1:port`, `localhost:port`, `[::1]:port`, and the LAN address only with `--lan`) answering 421 otherwise; a 64 KiB JSON body cap; a 15 s socket timeout; and a bounded number of concurrent handlers. Write rules are enforced at the domain boundary (`publish` and `delivery`), not only in `web`.

### Data

- **Scenario:**
  - kind: `teaching`, `simulated-incident` or `historical-real`;
  - clock: event time (replay or live) **kept separate from** elapsed contact time;
  - baseline revision;
  - head.
- **Room:** canonical ID, label, seats (or *unknown*), tags, and a *no screen* flag.
- **Manual change:** move, swap, retime, cancel or add, with the actor, a reason, and any confirmed seat-shortfall warning. It becomes a draft, then a revision, exactly like a planner repair.
- **Session:** GUID, title, aliases (old titles), start and end (half-open), room, demand (marked *given* or *assumed*), lock, status.
- **Revision:** an immutable snapshot plus parent, source, reason, actor, time, idempotency key and request digest.
- **`door_rev`:** the latest revision that changed this door's card.
- **Issued card:**
  - `epoch` (a random ID for each server process);
  - `serve_seq` (per binding);
  - `door_rev`;
  - `fingerprint = sha256(canonical card content + door_rev)`, which **excludes clocks, ages and animations**;
  - the issue time.
- **Receipt:** binding, epoch, serve_seq, door_rev, fingerprint, arrival time. Every receipt is stored.
- **Sheet:** `S-‹door›-‹door_rev›-‹nn›`, created at print time with the ID printed large on the sheet. It also gets a **check code** (K4): 4 characters from `23456789ABCDEFGHJKMNPQRSTUVWXYZ`, which leaves out 0, O, 1, I and L. The code comes from `secrets`, is printed under the ID, and is never shown on the desk's task list. Events: `posted` / `removed`, each with actor and time. Duplicate events are rejected idempotently.
- **Screen state:** `obscured/off` confirmed for a door by the organizer or a volunteer, with actor and time, until that door reports again.
- **History chain (K10):**
  - Every row in revisions, receipts, sheet events and screen states stores `prev_hash` and `row_hash = sha256(prev_hash + canonical row)`, one chain per event, written in the same transaction as the row.
  - `verify` walks the chain and names the first row that no longer matches.
  - **Limit, stated in THREATS:** the chain has no key. It detects edits and deletions, not someone who rewrites the whole chain with database access.
- **Actor names:** a person types a name. Anything automated is recorded as `script:‹name›` or `simulated-door:‹door›`, and the report and evidence show these labels as they are (K11).

### Receipts and freshness (the ledger)

A receipt **counts** only if all of these hold:
1. its binding is the door's current authoritative binding;
2. its `epoch` is the current process;
3. its `serve_seq` was issued to that binding;
4. its `door_rev` and `fingerprint` match what was issued;
5. it arrives within 10 s of being issued.

Late receipts are recorded and marked *late*. They never count.

- **Status** comes from the counted receipt with the **highest `serve_seq`**. **Contact age = now − *issue time* of that card**, not arrival time. A delayed receipt therefore can't look fresh.
- The door is **current** only if that receipt's `door_rev` equals the door's current `door_rev`.
- Statuses: *waiting · current · behind · no recent contact · unassigned · unknown since restart*. Desk text example: *UD2.218A · last reported update 1 (2 min ago) · owes update 3*.
- Contact freshness uses elapsed time, never the replay clock. A paused replay doesn't freeze contact ages.
- The client hides its directions after 8 s without contact. When the page becomes visible again, it keeps them hidden until a fresh card arrives. Polling every 2 s is a starting point; tune it by measuring.
- A receipt means the client *reported* rendering the card. It does not prove anyone saw it, and the desk says so. A frozen display can keep showing old pixels.

### Sheets, screens and incident closure (derived)

For each affected door, the desk shows three separate things:
- **screen:** current / behind / unknown / *obscured or off (confirmed)*;
- **paper:** none / current (a sheet for the current `door_rev` is posted) / **stale present** (an older sheet is posted and not removed). When two sheets are up, both are tracked;
- **actions still needed.**

A door is **covered** when any of these holds:
- its screen is current;
- a current sheet is posted **and** the screen has been confirmed obscured or off;
- for a room marked **no screen**, a current sheet is posted.

**Start-of-day sheets** (`S-‹door›-1-01` for every door) are tracked exactly like the others, so the morning's paper goes stale correctly.

**The incident is closed** only when every affected door is covered **and** no stale sheet is present anywhere. This is computed from the facts and never set by hand. Printing, downloading or reconnecting never changes paper status.

**Check codes (K4).**
- A volunteer reports *posted* or *removed* with the sheet ID **and** the 4-character code printed on it. A wrong code is rejected and recorded, the task stays open, and the volunteer sees *That code doesn't match S-B-2-01; check the sheet in your hand*.
- This stops a mis-tap on the wrong row from closing an incident. It also means someone who never held the sheet can't report it.
- The organizer can record the event from the desk without the code, but must type a reason. The report shows it as *marked at the desk without the code*.
- The guided drill (J1) tells the judge where to find the code: on the print view.

**Incident report:** one view, also exportable as HTML, listing for each door:
- the old assignment and the new one;
- the latest counted receipt;
- the sheets that are up;
- the physical action still needed;
- the supporting revisions.

No analytics dashboard.

### The planner: closed spec, honest outcomes

**Move permission**, applied identically at preview, at publish, and to **every** session including the initially displaced ones. A session may move only if:
- it is not locked;
- it has not started at event time;
- it starts at or after event time + notice (5 minutes by default; equal to the boundary counts as movable).

If a displaced session cannot move, the outcome is **Needs decision** (hold, cancel, or a recorded notice override), never an automatic move.

**The search**, given `assign` (session → room or HOMELESS), `placed`, and `budget`:
- A candidate room for a homeless session:
  - has enough seats and the required tags;
  - is open for the session's whole interval;
  - and every occupant overlapping it there is **not in `placed`** and is movable.
- **Step:** take the homeless session with the fewest candidates (ties by GUID). Try rooms in canonical room-ID order. Place the session (add it to `placed`); overlapped occupants become homeless; budget decreases by 1.
- A placed session is never displaced again, so there are no cycles.
- Prune when more sessions are homeless than the budget allows.
- **Cache only proven dead ends**, meaning subtrees exhausted without interruption.
- Iterative deepening runs k = |displaced| … K (default 6), with a 2 s wall-clock limit overall.
- The base schedule must be valid apart from the closure. Any other violation is rejected at edit time.

| Outcome | When |
|---|---|
| **Plan · minimal (proven)** | Found at k, and every smaller budget was exhausted without interruption |
| **Plan · valid, minimality unproven** | Found, but a smaller budget was cut off by the time limit |
| **No plan within K** | Every budget up to K exhausted, no plan found. This states the bound and is **not** "impossible" |
| **Impossible (proven)** | Either a displaced session has no eligible room even when occupants are ignored, or the search was exhausted up to the number of movable sessions while that number is ≤ K |
| **Inconclusive** | Time ran out before any plan was found or the search was exhausted |
| **Needs decision** | A displaced session is running, locked, or inside the notice window |

**Ties.** Among minimal plans, prefer the larger sorted spare seats, compared smallest first, then canonical room IDs. Shown as *tie-break checked* only if enumeration at k finished.

**Claim, stated narrowly.** If any valid repaired schedule with move set M exists under these rules, the search at budget |M| finds a valid schedule with at most |M| moves. *Sketch:* place each homeless session in its room in that schedule. Anything it overlaps there is unplaced and belongs to M, so it is movable. So the first k that succeeds is the minimum number of moved sessions.

The README claims **exactly this, and nothing more.** It is cross-checked against a brute-force enumerator with independent eligibility code, over at least 5,000 seeded small instances.

**Baselines**, all on identical inputs:
- **Direct:** free rooms only.
- **Greedy:** first fit in canonical room-ID order, no backtracking. On R04 it takes 3 moves, because a smallest-fit rule would take 2. Its policy is declared in advance.

### Preview and publish

A preview binds `{base_rev, inputs_hash, event_time, plan}`. `inputs_hash` covers demands, closures, holds, locks and notice.

**Publish**, in this order:
1. Authorize.
2. **Look up the idempotency key and request digest.** Same key and same digest returns the original receipt. Same key with a different digest is rejected.
3. Check the head equals `base_rev`.
4. Recompute `inputs_hash` and recheck move permission at the current event time.
5. In one `BEGIN IMMEDIATE` transaction (WAL, `synchronous=FULL`), write the snapshot, history, `door_rev` values and the key, then advance the head.

Any drift returns 409 with the reason and a **Re-preview** action. Use one connection per request, a bounded busy timeout, and a retryable 503. A crash before commit leaves the old head. A crash after commit leaves the new head, and a retry returns the same receipt.

**Approvals are scoped (K8).**
- A notice override and a confirmed seat shortfall are inputs to *one* preview: they are part of its `inputs_hash`.
- A later preview starts without them.
- Changing a demand after confirming a shortfall changes the hash, so publishing then returns 409 with *the seat warning you confirmed has changed*.

**No silent stops (K5).**
- **Failed writes.** If the write fails (disk full, read-only directory, database locked past the busy timeout), publish returns 503 with *Nothing was published: the desk could not save*. The head is unchanged and the server keeps serving reads. The console prints one line naming the cause.
- **Lost server.** The desk polls `/api/health` every 2 s. After 2 failures it shows a red banner that stays until contact returns, without a reload: *Lost contact with Wrong Door at 10:24:31. Doors will show "may be out of date". Restart with `python -m wrongdoor`*.
- **Handler errors.** An unhandled exception in a handler returns a JSON 500 carrying an error ID, logs the traceback, and never kills the server.

**The invariant checker** runs after every operation in tests and in `verify`:
- the head is valid;
- no room is double-booked;
- every receipt points to an issued card;
- history matches the revisions;
- every sheet event is consistent.

### Security (`docs/THREATS.md`)

- The operator key travels in the URL `#fragment`, then `sessionStorage`, then a request header. No cookie auth.
- Operator routes refuse non-loopback clients even when the key is valid.
- The static allowlist never joins request paths onto the filesystem.
- **No outbound network from the product.** A test fails on any non-loopback connection.
- **Imports** (L3 upload of `schedule.xml` or CSV, and the dev tool):
  - **Limits:** 8 MiB maximum. DOCTYPE and ENTITY are rejected. UTF-8 only. Element, session and room caps. Titles ≤ 300 characters, rendered literally.
  - **Never reject a title for its characters (K9).** A title that starts with `=`, `+`, `-` or `@`, or contains `<`, `&`, emoji, combining marks or right-to-left text, is real data. It is kept as text and escaped on output. The product writes no CSV, so formula injection has no sink.
- Output is escaped by default; JavaScript uses `textContent` only.
- **Volunteer reports** need the token *and* the sheet's check code (K4).
- **History** is hash-chained without a key (K10): tampering is detected, but not prevented.
- **Out of scope:** a malicious operator, a compromised laptop, a hostile LAN (no TLS), multiple tenants. The built-in `http.server` is a local demo boundary, with no production claims.

---

## 4 · Team

### Team-size gate: decide before 23:30

| Confirmed | Plan |
|---|---|
| **4 people**, each registered; roles assigned; Windows, macOS and Linux machines available; blind tester booked | This plan |
| 2 people | Layers L0–L2 only, with Sun 23:00 as the L2 deadline. Wall only |
| 1 person, or not confirmed | Don't start Wrong Door. Follow the scope-locked solo Precision plan instead |

### Roles

| Role | Owns end to end | Deliberately not theirs |
|---|---|---|
| **P1 · planning and data** | <ul><li>`model`, `rules`, `schedule`, `repair`, `baseline`.</li><li>The brute-force reference (reviewed by P4).</li><li>`formats/` (`schedule.xml` and CSV parsers, the exporter, **the import summary and the newer-version diff summary**, K3 and K9).</li><li>`history`, `benchmark`, **`sweep` (CS01)**, `tools/prepare_fosdem.py`, provenance.</li><li>The explanations shown for 293 and 307.</li><li>The sample Google Sheet CSV for G4b; `docs/SETUP_AT_A_VENUE.md`; the generated API doc (J7).</li><li>**Organizer outreach and the O1 trial**.</li></ul> | Database, HTML, survey |
| **P2 · state and projection** | <ul><li>`store` (including the **history chain**, K10), `publish` (including **newer-version drafts**, **scoped approvals** and **fail-closed writes**, K3, K8, K5), `views` (door instructions).</li><li>The static attendee site renderer (J3, using P3's templates).</li><li>Restart and idempotency drills, including **E24's repeated crash drill**.</li><li>**`tests/oracle.py`** (K6), written from the spec alone.</li><li>The load check (J4) and **the SOAK01 harness and overnight run** (K7).</li><li>**T01**.</li></ul> | Deciding whether an observation is trusted; HTML design; video |
| **P3 · experience** | <ul><li>The designed first screen and human wording (J2).</li><li>Desk: the manual-change editor, the **seats-and-settings table**, the demand prompt, **"Load a newer version"**, and the **lost-contact banner** (K3, K5, K9).</li><li>Wall, sign, attendee templates.</li><li>Volunteer view with **code entry**; print layouts with the **check code** (K4).</li><li>Accessibility; **the Monday polish pass**; final recording to the K11 video rules.</li></ul> | Pairing until L3; deciding anything |
| **P4 · trust, integration and release** | <ul><li>`web`; `delivery` (receipt validity, freshness, sheets, **check codes**, screens, closure).</li><li>**The guided drill's live checks and panel (J1)**.</li><li>`verify`, including **`--full` and `--record`**; **the SEQ01 driver and SEQ02** (K6), reviewing P2's oracle.</li><li>CI, including the **3.10 job and HY01** (K1); Playwright E17.</li><li>README integration with the reading guide, the 15-minute path and "Try to break it" (J5, J6, K11); **CL01**.</li><li>Submission.</li></ul> | XML importer, survey, video editing |

**The rule:** P2 persists observations, P4 decides when they are trusted, P3 displays that decision, and P1's solver never writes to the database.

**Two independent checkers.** These live in tests and are deliberately separate from the code they check:
- `tests/reference.py`: the brute-force planner (P1, reviewed by P4).
- `tests/oracle.py` (K6): a few dozen lines restating, from the spec alone, when a door is current and when an incident is closed. It imports nothing from `delivery`. **P2 writes it, because P4 wrote `delivery` and the point is independence.** P4 reviews it.

### Working rules

- **H0–H2: contracts.** `docs/CONTRACTS.md` freezes identifiers, the access table, the revision transition, card, receipt and sheet shapes, the outcome labels, and **example inputs with expected outputs**: R01's door cards and the stage table above. After that, any change needs the affected owners to approve it plus a `BUILD_LOG.md` note.
- **Git:**
  - Trunk-based, branches under 4 hours.
  - Green CI and a reviewer who isn't the author.
  - **Merge or rebase, never squash.** Never force-push `main`.
  - Use CODEOWNERS. Casebook tests need sign-off from both P1 and P4. Nobody, human or AI, edits an expected answer to make CI pass.
  - All four commit under their own names. `BUILD_LOG.md` records each gate: time, SHA, what a non-author verified, and what failed.
- **Definition of done:**
  1. Works through the UI from a fresh clone.
  2. Has a boundary test and an HTTP test.
  3. Is covered by `verify`.
  4. Bad input gives a visible error and no partial write.
  5. Works on every surface it touches.
  6. Is listed in the README and `CLAIMS.md`.
  7. Has no dormant controls.
  8. Reviewed by someone who didn't write it.
  9. **Fails visibly.** Every way it can fail ends in a message a person sees, never a silent stop or a quiet skip (K5).
  10. Any number it produces comes from `verify --record` on a clean tree (K10).
- **Stop the line** for any of these: a wrong destination, a false *current*, stale paper shown as resolved, a lost publication, a misleading historical claim, or a broken fresh clone. Keep the failure, add a regression test, then repeat the whole affected sequence.
- **AI disclosure, two parts:**
  - *Planning* (before kickoff, 17–18 Dec): AI helped with research, data checks, the plan and the test-case derivations. Disclosed.
  - *Implementation* (in-window only): every AI-generated change gets a human review, and is logged in `docs/AI.md` and summarized in the README.
  - No pre-kickoff code, script, fixture or generated file goes into the repo. Each owner can explain their boundary unaided.

---

## 5 · Schedule (IST)

### Before 23:30 tonight (no code)

- [ ] Run the team-size gate. **All four register individually.** Collect registered emails, and the names as you want them on certificates.
- [ ] **Two people derive R01–R26 and H01–H06 on paper independently**, then compare. That comparison is the answer key.
- [ ] Draft `CONTRACTS.md` in prose only: words and tables, no code or schema files.
- [ ] Sketch the desk, the sign states, the sheet layout with a large ID, the volunteer tasks, the attendee page and the report.
- [ ] Prepare machines: Python 3.10 and 3.13, Git, Chromium, one each of Windows, macOS and Linux. Create an empty private repo.
- [ ] Book the blind testers: a **pilot on Sun 16:00–20:00** and a **retest on Mon 09:30–13:00**, ideally a new person on Monday.
- [ ] **Message 5 organizers now** (P1). Send the three interview questions, and ask for a past schedule export plus one real change from the day (O1, K2b). This is outreach, not code, so it's allowed before kickoff.
- [ ] **Line up a spare machine for the Sunday-night soak** (K7): a laptop that can stay awake and plugged in from 23:30 to 05:30.
- [ ] **Nap 18:00–22:00.**

### Shifts

| Pair | Members | Awake Sat | Sleep → Sun | Awake Sun | Sleep → Mon | Awake Mon |
|---|---|---|---|---|---|---|
| Early (E) | P1, P3 | 09:30 → 01:30 | 01:30–08:30 | 08:30 → 01:00 | 01:00–07:30 | 07:30 → |
| Late (L) | P2, P4 | 12:00 → 04:00 | 04:00–11:00 | 11:00 → 03:00 | 03:00–09:30 | 09:30 → |

On the first night, E sleeps from 02:30 and L from 05:00. All-hands syncs happen only when all four are awake: **Sat 12:30 · Sat 20:00 · Sun 11:30 · Sun 20:00 · Mon 09:30 · Mon 15:00.** New feature gates are never scheduled for the moment a pair wakes up.

### Checkpoints

| IST | Evidence due | If missing |
|---|---|---|
| **Fri 23:30 – Sat 00:30** | Contracts frozen; repo, CI and first commits from all four | — |
| **by Sat 05:00** (L handoff) | A sign renders a card from the database, and a real receipt is stored | Stop parallel screen work until the handoff works |
| **Sat 12:30 · G1** | One command serves the desk and a sign; CI is green on Windows | Cut every nonessential view; no LAN or import work |
| **Sat 20:00 · G2** | A non-author, from a clean copy: preview → pause → publish → B outstanding → reconnect, plus R01, R07 and the first invalid edit | Pair on the failing boundary; defer history |
| **Sat 23:00 · S1** | Working slice, a short recording, accurate scope. Repo made public | Submit an honest fallback; no controls for promised features |
| **Sun 11:30 · G3** | Second change (one publish), stale sheet and restart integrated. **Go/no-go on history** | Spend Sunday on the core; no LAN |
| **Sun 16:00–20:00 · G4 + G4b** | E17 passes in the browser and over HTTP; **SEQ01 green at 1,000 seeds**; **outsider pilot**; **G4b new-event test** (L3: CSV → seats → start-of-day sheets → swap and cancel → publish → closed, in ≤ 15 min). **Feature stop at 20:00**; L4 waits for Monday morning | Drop the L3 items that failed, from item 6 back toward item 3. Keep manual changes, use my schedule, doors, paper and recovery |
| **Sun 23:00 · S2** | Working candidate, recording, reproducible claims, public links checked | Keep the last accurate submission |
| **Sun 23:30 · SOAK01 start** | L starts `tools/soak.py --hours 6` on the spare machine against the tagged `s2` commit, then sleeps at 03:00 as planned | No soak; no soak claim |
| **Mon 07:30–10:30** | P3's polish pass (07:30–09:30). E reads the soak result at 08:30 and fixes the pilot findings. L4 (proof) only if L3 is green. **Feature freeze at 10:30, absolute** | A soak failure is a stop-the-line finding: keep it, fix it, and rerun a 1-hour soak on the fix |
| **Mon 09:30–13:00 · G5** | Independent checkout; **uncoached retest** on the release candidate | Fix misleading behaviour before recording; retest anything changed |
| **Mon 15:00–17:30 · S3** | Recording; reconcile the video and evidence against the build; submit; save the confirmation | Use the proven local path if a device is unreliable |
| **Mon 21:30 / 23:00 / 23:30** | Code freeze / last resubmission if needed / deadline | No changes after the deadline count |

### Phases by owner

| When | P1 (E) | P3 (E) | P2 (L) | P4 (L) |
|---|---|---|---|---|
| **Fri 23:30 →** (E to 02:30, L to 05:00) | Contracts (including `rules.py`'s table of tunables); model; validator; casebook tests (failing at first) | Contracts; desk and sign skeletons rendering a stub card | Contracts; schema v1 (revisions, issued cards, receipts, sheets, **chain columns**) | Contracts; repo; CI on **3.10 and 3.13** with **HY01**; `web` skeleton with the operator key and **Host allowlist from day one**. Handoff: stored card + real receipt by 05:00 |
| **Sat** (E 09:30, L 12:00) | Planner: closed spec, outcomes, R01–R11, R15–R26; brute-force differential; baselines; explanations; **check replies from organizers (O1)** | Desk (preview, demand slider, publish, ledger text); wall; sign states; pause; attendee lookup; print sheet with ID **and check code** | Preview binding with **scoped approvals** (R27); idempotency-first publish with **fail-closed writes** (E23); `views` with `door_rev`, the old-ticket rule and overflow | `delivery`: binding authority, receipt validity, freshness; access table; caps and timeouts; README v1 |
| **Sat night** | Begin `prepare_fosdem.py`, provenance | Second-change UI; sheet tasks with **code entry**; screen-obscured control; **lost-contact banner** (E22); **J2 wording pass and the first screen** | Rev-3 single publish (R12); hold; restart semantics; **`tests/oracle.py` from the spec** | Sheet and screen states with **check codes** (E21); derived closure; `verify` v0; Playwright E17 skeleton; **J1 guided drill v0** |
| **Sun** (E 08:30, L 11:00) | <ul><li>**L3:** `schedule.xml` and CSV parsers plus the seats join (U01–U05), **literal titles and the import summary (U06, U07)**; **the newer-version diff summary (U08, U09)**; the default demand rule (F3); the sample sheet CSV; `SETUP_AT_A_VENUE.md`.</li><li>**Then** `history`, `benchmark` and **`sweep`** (pure, offline). Expected answers and the CS01 counting rules are committed **before** the first run and reviewed by P4.</li></ul> | <ul><li>Incident report view.</li><li>**L3:** manual-change editor (move, swap, retime, cancel, add); **seats-and-settings table (U10)**; **"Load a newer version"**; demand prompt; "print all doors".</li><li>Accessibility; narrow screens.</li></ul> | <ul><li>Port persistence; crash, retry and restart drills (E06, E07), **then E24's 50 random kills**; invariant checker; **load check (J4)**.</li><li>**L3:** manual-change and **newer-version drafts** through preview and publish (M01–M07).</li><li>Static attendee site (J3, A01–A03).</li><li>**SOAK01 harness by 20:00**.</li></ul> | <ul><li>E17 in the browser and over HTTP; **SEQ01 to 1,000 seeds**; **J1 live checks finished**.</li><li>**L3:** upload route and the hostile-input suite; no-screen closure (P01); LAN pairing and hardening (D07, **D10**).</li><li>`verify` v1 with **`--full` and `--record`**; CLAIMS, LIMITS, THREATS; **G4b with a non-author**.</li></ul> |
| **Mon** | **L4:** wire Scenario H (through "Load a newer version"), the benchmark and **CS01** into `verify`; round trip RT01; API doc (J7); R21 only if all green; **run O1 if an organizer sent a schedule**; rerun the evidence | **Polish pass 07:30–09:30** (sign typography and spacing, amber and green states, print layout, the desk's first screen); Scenario H screens; pilot fixes; screenshots; **recording to the K11 rules** | **Read the soak result**; **T01** in `verify`; recovery walkthrough; grep for leaked tokens | **SEQ02** baseline; retest with the blind tester; fresh clones on 3 OS; README with "Use it at your event", the reading guide (J5), the 15-minute judge path (J6) and the K11 first screen; **CL01**; **S3** |

**If time slips, cut from the top of this list down:**
- T01's `verify` walk (keep the chain columns being written);
- SEQ02, the naive-desk baseline;
- SOAK01 (no soak, no soak claim);
- CS01 at full size (keep the 10-closure sample in `verify` only if it actually ran);
- O1 (say that no outside schedule was tried);
- R21;
- the round trip;
- the Scenario H screens (keep the benchmark in `verify` only if it actually ran);
- J7, the API doc;
- L3 item 6, LAN (keep the local wall);
- L3 item 5, the static attendee site (keep the live attendee page);
- L3 item 3, the demand prompt (keep the default demand);
- Playwright E17 (keep the HTTP version of E17 and the manual browser checklist);
- the incident report's HTML export (keep the view).

**Protect L3 items 1 and 2** (manual changes, use my schedule) ahead of all of these. **Item 2b** is cut only after items 6, 5 and 3.

**Never cut:**
- L1; the second change; sheets and closure **with check codes**; restart; `verify`;
- **the lost-contact banner and fail-closed writes**; **SEQ01**; **scoped approvals**; **the 3.10 CI job**;
- the README quickstart; the Windows run.

---

## 6 · Tests

### Planner casebook

Default setup for all rows unless stated otherwise: fresh Scenario A; close A 10:30–11:00; event time 10:20; notice 5 minutes. E is UA2.114 (207 seats).

R01–R20 and R22 were brute-force checked on 17–18 Dec. R21 was checked by an exhaustive bounded search plus reasoning by hand. **All of them get re-derived in-window.**

| ID | Input | Required |
|---|---|---|
| R01 | Go 340, Spegel 300, Iceberg 280 | Go→B, Spegel→C, Iceberg→D · 3 moves · *minimal (proven) · tie-break checked* |
| R02 / R03 | Go 290 / Go 292 | 1 move: Go→D |
| R04 | Go 293 | 2 moves: Go→C, Iceberg→D. Greedy (canonical order) takes 3 |
| R05 | Go 307 | 3 moves |
| R06 | Go 364 | **Impossible (proven)**: no open room ≥ 364 |
| R07 | Spegel 307 | **Impossible (proven)**, even though 961 seats ≥ 927 required |
| R08 | Iceberg locked | Chain blocked; *impossible (proven)*, with the lock named |
| R09 | Go needs a tag only A has | Explained; no capacity-only workaround |
| R10 | Close D | 0 moves |
| R11 | A second, identical spare room | Stable tie order |
| R12 | Rev 2 (R01), then **reopen A and close B in one publish** (rev 3) | Go returns to A. B: unavailable, Go → UD2.120, Spegel → UB5.132. A shows no redirect for Go |
| R13 | Restore the rev-1 arrangement while A is still closed | Rejected with the reason; head unchanged |
| R14 / R15 | A talk 11:00–11:30 in A / a talk 11:00–11:10 in B | Half-open intervals: both stay |
| R16 | Close A 10:30–11:30; Generics 11:00–11:30 needs 300 | 4 moves: the chain plus Generics→B |
| R17 | Iceberg runs to 11:10; WebPerf in D 11:00–11:30 (150); E exists; close A 10:30–11:30 | 4 moves: the chain plus WebPerf→B |
| R18 | Event time 10:35, close A 10:35–11:00 | **Needs decision**: Go is running |
| R19 | Event time 10:27, notice 5 | **Needs decision**: Go, Spegel and Iceberg all start inside the notice window, and the desk names the rule. A notice override recorded for this incident restores the R01 plan |
| R20 | Close A and B | Impossible. After holding Go: Spegel→C, Iceberg→D (2 moves + 1 hold) |
| R21 (L4 · proof) | Full Saturday, others at 80% (rounded up) | 3 moves, same chain, the only minimal plan. **Conditional** on pinning A and verifying room availability in-window |
| R22 | Room E′ (320 seats) holds X (needs 310) | 3 moves, the R01 chain. The search terminates and nothing is placed twice |
| **R23** | **Go locked** (it is the displaced session) | **Needs decision**. Never moved automatically |
| **R24** | **Notice boundary.** Event time 10:25, so every 10:30 talk starts exactly at event time + 5 min | All are movable and the result is the R01 plan. At 10:26 the result is **Needs decision**, never an automatic move |
| **R25** | **Interrupted search**: a time limit too small to find anything | **Inconclusive**, never "no plan" or "impossible" |
| **R26** | **Seven-move chain** (rooms with tag pairs force s0→R1→…→s6→R7) | K=6: **No plan within 6** (not impossible). K=7: a 7-move plan. Verify by brute force in-window |
| **R27** | **An override doesn't carry over (K8).** After R19's notice override publishes the R01 plan at 10:27, close UB5.132 10:30–11:00, still at 10:27 | **Needs decision** for Spegel. The earlier override is not applied to the new preview |

### Real event (L3 · usefulness)

| ID | Case | Required |
|---|---|---|
| M01 | **Swap**: two talks exchange rooms in one publish (SciPy 2024's real pattern, recreated from a fixture written in-window) | One revision. Each door shows the arriving talk and where the other audience went |
| M02 | **Retime only**: same room, new time (FOSDEM's real Swift pattern) | The old door shows the new time. The self-redirect is **not** dropped, because the time differs |
| M03 | **Cancel** | *No longer on the schedule* until its slot ends. Nothing is filled into the gap automatically |
| M04 | **Cancel and add a replacement** in the same slot (EuroPython 2025 v0.40's real pattern) | The new talk is marked *New here*; the old title still resolves to *no longer on the schedule* |
| M05 | A manual move that double-books a room | Blocked at preview with the reason. Head unchanged |
| M06 | A manual move into a room with too few seats | A warning that must be explicitly confirmed. The confirmation is recorded in the revision |
| **M07** | **Scoped confirmation (K8).** Confirm M06's shortfall, raise that talk's demand, then publish | 409: *the seat warning you confirmed has changed*. Re-preview offered. Head unchanged |
| U01 | Upload a pretalx `schedule.xml` (a locally downloaded export, never committed) | Rooms and sessions load. Rooms with unknown seats are flagged, and the planner refuses them until seats are entered |
| U02 | Upload the CSV template exported from Google Sheets (BOM, CRLF line endings, quoted commas, a day column, 24-hour times) | Imported. Any error names the row and the column |
| U03 | Hostile CSV or XML: the I03 list plus cells starting with `=`, `+` or `@` | Rejected, or rendered literally as text, with no partial writes |
| U04 | Upload while another event exists | A new event is created; nothing leaks between them |
| U05 | Edit seats after publishing | Recorded as a revision; assignments unchanged |
| **U06** | **Legitimate odd titles (K9)**, a fixture of 12 titles written in-window: `@scale`, `+1 for Rust`, `=, == and ===`, `-O3 flags`, `C++ <templates> & you`, an emoji title, an Arabic title, a combining accent, exactly 300 characters, and one containing *cancelled* | None rejected. Each title is identical (after NFC) on the card, attendee page, static site, print, `schedule.xml` export and re-import. The *cancelled* title is flagged for review, not read as a cancellation |
| **U07** | **Import summary (K9).** A CSV with a blank row, a duplicate `id`, an unknown extra column and a bad time | The summary shows rows read = imported + rejected + blank. Each rejected row is listed with its reason, the ignored column is named, and rooms with unknown seats are listed. Nothing is dropped without a line in the summary |
| **U08** | **Load a newer version (K3).** Create an event from FOSDEM J with event time Fri 31 Jan 12:00 +01:00, then load A | The draft lists 31 room · 16 start-or-duration · 1 both · 34 added · 18 removed, matching H01. After publishing, AW1.121's door answers the Nextcloud BOF with *H.3244 · 17:00*. Seats already entered are kept; new rooms arrive with *unknown seats*. **Precondition, checked in-window:** J and A each pass `validate`. If either has a same-room overlap, Scenario H keeps its own path and U08 runs on a small fixture pair written in-window |
| **U09** | **CSV without IDs (K3).** Change one talk's room in the sheet, then load it | The draft shows 1 removed + 1 added, and the desk says *1 talk looks removed and 1 looks new; add an `id` column to track moves*. With an `id` column, the same edit is 1 move |
| **U10** | **Settings on the desk (K9).** Set notice to 10 minutes; rename the event; set assumed demand to 70% | Each change is a revision. The R24 case at 10:25 now gives **Needs decision**. The new name appears on every page. Only *assumed* demands change; *given* demands don't |
| O1 | **Outside schedule trial (K2b)** | Evidence, not a pass/fail test. Record the time taken, every problem, and the organizer's answer. No claim if it didn't run |
| P01 | A door marked *no screen* | Its task is paper only. A current sheet closes it |
| P02 | Start-of-day sheets, then a change that touches door X | `S-X-1-01` becomes stale-present and a task opens |
| P03 | Close a room | Seats are asked for the affected talks only. Defaults are labelled *assumed*. Entering 340 / 300 / 280 reproduces R01 |
| A01 | **Static attendee site** after rev 3 | The folder opens from disk in a browser with no server. Room B's page answers both old tickets (Go → UD2.120, Spegel → UB5.132). Every page states its revision and generation time |
| A02 | Static site with a hostile title (`<script>`, emoji, right-to-left text) | Rendered literally. No script runs. No absolute paths or tokens appear in the files |
| A03 | Publish a new revision without re-uploading | The desk warns that the static site is out of date (*last generated: update 2*) |
| G4b | **New-event test** (see the walkthrough) | ≤ 15 min, non-author, no help. Record the time and every point where they hesitated |

### History and proof (L4)

| ID | Case | Required |
|---|---|---|
| H01 | Recompute J → A | 1,071 shared · 34 added · 18 removed · 31 room · 16 start-or-duration · 1 both · 46 distinct. The pinned hashes match |
| H02 | Nextcloud at AW1.121, 13:55 | *H.3244 · 17:00*. A room-only answer **fails** |
| H03 | OpenJDK at UD2.208, 10:20 | Grouped Free Java line → UA2.118, *same times*. It must not imply that every displaced session is Java |
| H04 | Swift at K.4.401 | Two same-room time redirects, 15:10 ↔ 15:25 |
| H05 | A removed GUID | *No longer on the schedule*. Never "cancelled" |
| RT01 | **Round trip**: export the current revision to `schedule.xml` and re-import it, both for the sandbox after rev 3 and for FOSDEM A (1,105 events) | Identical GUIDs, titles, canonical rooms and half-open intervals. Any field we deliberately don't carry is listed |
| J7 | **API doc in sync** | `docs/API.md` is generated from the route table. A test fails if any route, method or auth rule differs between the two |
| H06 | Old-ticket benchmark | Expected answers derived independently; three systems compared; outcomes and denominators reported, failures included |
| **CS01** | **Real-data closure sweep (K2a).** The counting rules are committed before the first run. <ul><li>**Which closures:** in FOSDEM A, Saturday, every pair of room and 30-minute slot in which the room hosts a session starting in that slot.</li><li>**Inputs:** event time = slot start − 10 min; demand by the spec's 80% rule; default K and time limit.</li></ul> | <ul><li>Every plan passes `validate`.</li><li>Report the denominator, the count of each outcome, a histogram of move counts, and p50, p95 and max solve time over 3 repetitions.</li><li>Outcomes are identical across repetitions, except where a run hit the time limit, and that is reported.</li><li>Default `verify` runs a fixed sample of 10 closures, chosen in-window so that the section stays under 10 s.</li></ul> |
| **T01** | **Tamper check (K10).** Edit one receipt row and delete one sheet event directly with `sqlite3` | `verify` fails and names the table and row of the first mismatch |
| **CL01** | **Claims test (K10).** Every number in the README, CLAIMS and EVIDENCE sits inside a `<!-- claim:ID -->…<!-- /claim -->` marker | The test compares each one with `evidence/*.json`. A mismatch, or an unmarked figure in a results table, fails CI |

### Handoffs and sequences

| ID | Exercise | Pass |
|---|---|---|
| E01 | Edit → preview → publish → door → attendee → volunteer → report | The same GUIDs, revision and `door_rev` everywhere |
| E02 | Pause B before R01 | Only A, C and D report. *B last reported 1 · owes 2* |
| E03 | B stays dark through rev 3 | On reconnect it skips 2. A late old response can't roll it back |
| E04 | A preview, an attendee page, a mirror tile, a stale duplicate binding | None of them can make a door current |
| E05 | Two desks publish different changes from the same base | Exactly one wins; the other gets a conflict and a Re-preview path |
| E06 | Duplicate publish; a response lost after commit; **then** a retry after the head has moved | One revision. The retry returns the original receipt, because idempotency is checked before the base |
| E07 | Kill the server before commit, after commit, and mid-receipt | Correct head; no partial writes; **same port**; live statuses *unknown* until doors report again |
| E08 | Print sheet S-B-2-01, post it, publish rev 3 | Printing alone did nothing. S-B-2-01 is **stale present** and the task stays open |
| E09 | Hold, restart, then release | Directions stay withdrawn until a valid release |
| E10 | A bad edit after good state | Rejected; the previous state is intact; the error says how to fix it |
| E11 | Internet off, a path with spaces, Windows | Everything works, including Scenario H |
| E12 | `--reset-demo` after a drill | Nothing leaks between events |
| E13 | A title change, an old bookmark, a restart | Resolves by GUID and by old title |
| E14 | A hidden tab, a hard refresh, a locked database | No silent success. Directions stay hidden until refreshed |
| **E15** | **Out-of-order receipts.** B gets the card for update 1 (receipt delayed), then update 2 (receipt arrives). The delayed update-1 receipt arrives late. Then B gets update 3 and reports it | After the two distinct receipts, status reflects update 2, and the late one is recorded as *late*. B is current only after the **fresh** receipt for update 3. Contact age is measured from issue time |
| **E16** | **Preview expiry.** Preview at 10:20, move event time to 10:27, publish | 409: *Spegel now starts in 3 minutes*. Re-preview offered. Head unchanged |
| **E17** | **The hostile-judge rehearsal (pass or fail, no narration).** Pause B → publish rev 2 → print S-B-2-01 → reopen A and close B in one publish (rev 3) → volunteer reports S-B-2-01 posted, with its check code → desk shows it **stale (amber, never green)** → reconnect B → B shows rev 3 with both directions; A has no Go redirect; *incident not closed* → volunteer removes S-B-2-01, with its check code → *closed* → kill the server mid-receipt → restart → head 3, sheets intact, live statuses *unknown* → doors report again on the same port → *closed* again | Runs in the browser (Playwright, CI) **and** over HTTP (`verify`) |
| **E18** | **Two sheets at one door.** Post S-B-2-01 and S-B-3-01, then remove only S-B-3-01 | **Stale present** stays open. Duplicate *posted* is rejected idempotently |
| **E19** | **A current sheet does not cover a live-but-behind screen** | Covered only after *screen obscured or off* is confirmed |
| **E20** | **Guided drill (J1)** on a fresh clone. Run it once correctly, then once with B *not* actually paused | First run: every step's check turns ✓ only from real state. Second run: the "B is behind" check stays ✗ and the panel says why. The panel never advances on its own and never shows a result it didn't compute |
| **LD01** | **Load check (J4):** 50 headless doors poll FOSDEM A data (20 s inside `verify`; the recorded evidence run uses 60 s) | Zero errors and no invariant violations. p50 and p95 card latency recorded with the machine details. The figure is reported only as "on this laptop" |
| **W01** | **Wording (J2):** grep every rendered page and the desk for `door_rev`, `epoch`, `serve_seq`, `ledger`, `binding`, `fingerprint` | Zero hits in the UI. These terms may appear only in code and docs |
| **E21** | **Check codes (K4).** A volunteer reports S-B-2-01 *removed* with a wrong code, then with the right one | <ul><li>**Wrong code:** rejected and recorded; the sheet stays *stale present* and the task stays open.</li><li>**Right code:** the sheet is removed.</li><li>**Desk override without the code:** needs a reason, and the report labels it.</li></ul> |
| **E22** | **Lost server (K5).** Kill the server while the desk is open | <ul><li>Within 5 s, the red banner appears with the time and the restart command.</li><li>Doors hide their directions after 8 s.</li><li>After a restart, the banner clears and the doors report again, with no reload.</li></ul> |
| **E23** | **Fail-closed write (K5).** A fault makes the publish transaction fail, as with a full disk or a read-only directory | <ul><li>503: *Nothing was published*.</li><li>The head and every door are unchanged, and reads keep working.</li><li>One console line names the cause, and the desk shows the error until it is dismissed.</li></ul> |
| **E24** | **Crash drill, repeated (K6).** 50 seeded runs, each killing the server at a random fault point during a publish, a receipt or a sheet event | <ul><li>50/50 restart on the same port with a valid head.</li><li>Zero partial writes and zero duplicate revisions.</li><li>Report the count, never just "passed".</li></ul> |

### Reliability, repeated (K6, K7)

| ID | Exercise | Pass |
|---|---|---|
| **SEQ01** | **Sequence fuzz with an independent oracle.**<ul><li>**Runs:** 1,000 seeds × 40 steps in CI and in `--full`; 100 seeds in the default `verify`. It runs in-process on a fake clock.</li><li>**Random steps:** publish a repair or a manual change; pause or resume a door; deliver a receipt late, drop it, duplicate it or reorder it; rebind a door; restart (a new epoch); print, post or remove a sheet with the right or a wrong code; confirm a screen is off; advance the clock.</li></ul> | <ul><li>After every step, `check_invariants` is empty.</li><li>`delivery` agrees with `tests/oracle.py` on every door's state and on whether the incident is closed.</li><li>A failing seed is printed and becomes a named regression test.</li></ul> |
| **SEQ02** | **Protections-off baseline.** The same 1,000 seeds run against a naive desk, declared in `EVIDENCE.md` before the first run:<ul><li>any receipt since the publish means the door is updated;</li><li>printing a sheet means the door is done;</li><li>every door updated means the incident is closed.</li></ul> | <ul><li>Report the false-current and false-closed counts for both desks, with the same denominators.</li><li>Wrong Door's counts must be 0. The naive desk's are reported as they come out.</li></ul> |
| **E17×20** | E17 over HTTP, repeated 20 times in `--full` | 20/20, reported as a count |
| **SOAK01** | **Overnight soak on the `s2` commit**, 6 h:<ul><li>20 headless doors;</li><li>a scripted change every 5 minutes, and random door pauses;</li><li>a `kill` and restart every hour;</li><li>a scripted volunteer posting and removing sheets with their codes.</li></ul> | <ul><li>**Every minute, record:** memory (RSS), database size, p50 and p95 card latency, errors, the invariant result, and any disagreement with the oracle.</li><li>**Pass:** 0 invariant violations, 0 oracle disagreements and 0 lost publications. Errors appear only inside the recorded restart windows.</li><li>**Report:** memory growth, as measured. Every actor is labelled scripted or simulated.</li></ul> |

### Security and input

| ID | Exercise | Pass |
|---|---|---|
| D01 | Rebinding a door; reusing an old token | The old token gets 403 |
| D02 | An operator route from a non-loopback client that has the key | Refused |
| D03 | A cross-origin POST | Refused |
| D04 | Path traversal, including encoded forms | 404 |
| D05 | Grep logs, exports and HTML for tokens after `verify` | Zero hits |
| D06 | 10,000-request API fuzz | Zero 500s; invariants hold |
| D07 (L3) | Brute-forcing a pairing code | Throttled and burned; never succeeds |
| D08 | `Host: evil.example` | 421 with no data |
| D09 | Any outbound connection during the suite | The test fails |
| **D10** (L3) | **Pairing guesses spread over 3 clients (K8)** | The code is still burned after 10 failures in total. Spreading guesses across clients doesn't help |
| **HY01** | **Stdlib only (K1).** Parse every import in `wrongdoor/**/*.py` with `ast` | Every top-level module is in `sys.stdlib_module_names` or is `wrongdoor` |
| I03 (L3 upload) | DOCTYPE or entity, 9 MiB, invalid UTF-8, duplicate GUIDs, overlaps in one room, unknown room, zero or negative seats, `<script>`, emoji or RTL in titles | Rejected, or rendered literally, with line or field errors and no partial writes |

**Red team** (P4, plus whoever is awake late):
- Close the room that's in use; close two rooms; close all rooms.
- Demands of 0, −1 and 10⁹; a title of 3,000 characters.
- Publish from two tabs.
- Disconnect a door from the network; reload a door; open a door URL with no token; replay an old receipt.
- Kill the server mid-publish; lock or delete the database; make the directory read-only; take the port.
- Run on Python 3.9 (expect the one-line error), from a path with spaces or Unicode, in a non-UTF-8 console.
- Two volunteers reporting the same sheet; a 20-redirect door.

### `verify`: what it proves, and what it does not

A scorecard in under 90 s. Per section, it reports the counts **automated · passed · failed · skipped · unsupported**, the time, the inputs and the first failure.

Sections:
- unit and HTTP suites;
- the planner differential;
- E15–E19 and E21–E23, and the server-side half of E20 (the guided drill's live checks, driven over HTTP);
- the restart and idempotency drills (E24 at 5 kills by default, 50 with `--full`);
- **sequences** (SEQ01 at 100 seeds by default, 1,000 with `--full`; SEQ02 with `--full`);
- the load check (LD01);
- security checks, including HY01;
- the UI wording check (W01);
- the L3 real-event checks (M, U, P, A);
- the round trip and the API-doc sync check (J7);
- the old-ticket benchmark and the CS01 sample (L4);
- **the history chain** (T01, L4).

**Its header line** prints the commit, whether the tree is clean, and the Python and SQLite versions (K10).

**Time budget.** The default run must stay under 90 s on a judge laptop. If the added sections push it over, move the slowest one to `--full`, and have the scorecard name it as *run only with --full*.

**It fails** if any required section collects zero checks, skips anything required, or produces an unexpected result.

It ends with the line: *"Not covered here: browser rendering (see the Playwright CI job), printing, human comprehension (see the blind test), video access."*

**Never advertise that it proves every claim.**

---

## 7 · Evidence and claim discipline

| Claim | Status before kickoff | Caveat | Where it may appear |
|---|---|---|---|
| FOSDEM 2025 A: 1,105 events, 35 rooms, 543 on Saturday; capacities | Checked twice, 17–18 Dec | Seats are listed seats, not attendance | README and video, **after in-window regeneration** |
| J → A: 46 shared changed, 31 room, 16 interval, 34/18; Free Java and Social Web swap (29); Nextcloud room and time | Checked twice, 18 Dec; hashes pinned | An archived comparison: **the publication time is unknown**. Says nothing about cause, attendance, confusion or adoption | Same, never "during the event" or "attendees were misled" |
| Breakpoints 292 / 293 / 306 / 307 / 363 / 364 | Derived from the inputs | A simulated sandbox | README, video |
| R01–R20, R22 brute force; R21 bounded search | 17–18 Dec | R21 assumes demand at 80% of the listed room | Tests; R21 in the README only with its assumption |
| Old-ticket benchmark results | **Not yet run** | Only after the in-window run, with denominators | README, after it has run |
| Blind test | **Not yet run** | One organizer is a case study, not a measure of preference, adoption or time saved | README, after it has run, with permission for any quotes |
| Every observed real change is a move, retime, addition or removal (walkthrough table) | Research, 17–18 Dec | A closure can't appear in a schedule file, so its frequency is unknown | `docs/EVIDENCE.md` only, with this caveat, once regenerated in-window |
| G4b new-event time; organizer conversations | **Not yet run** | Interviews are not evidence of adoption; G4b is one person | README, after it has run, with permission |
| CS01 closure sweep: outcome counts, move histogram, solve times | **Not yet run**; counting rules committed first | Closures and demand are simulated on a real schedule. Times are "on this laptop" | README, after it has run, with the denominator |
| SEQ01 and SEQ02: oracle agreement; false-current and false-closed counts for both desks | **Not yet run**; the naive desk is declared first | Simulated doors and a fake clock. Shows the rules hold under random sequences, not on real hardware | README, after it has run |
| SOAK01: 6 h, restarts, memory and latency over time | **Not yet run** | One machine, simulated doors, scripted operator and volunteer, all labelled | README, after it has run, naming the commit it soaked |
| O1 outside schedule trial | **Not yet run**; depends on an organizer replying | One organizer is a case study. Their data stays private unless they agree in writing | README, after it has run, with permission |
| The 7-event pretalx survey | Research only | Concentrated in a few releases, small sample, dates known only to the day | **Nowhere in the submission** |
| AgentWare placements | — | 525 reviewed, 86 finalists | **Nowhere in the submission** |

**Rules:**
- Regenerate every number with in-window code. Each figure carries its command, date, commit SHA and denominator.
- **Evidence comes only from `verify --record` on a clean tree** (K10). Its files record the commit, `dirty: false`, and the Python, SQLite and OS versions. A figure from a dirty tree, or with no commit, is not evidence.
- **The README can't drift from the evidence.** CL01 checks every marked number against `evidence/*.json`.
- **Commit expected answers before the runs that score them.** This covers the benchmark answers, the CS01 counting rules and the SEQ02 naive-desk definition. Git order proves it, and `EVIDENCE.md` names both commits.
- **Label every actor.** Anything a script did is credited to `script:‹name›`, never to a person, and simulated doors are labelled as such. Nothing is slowed down for show; if a recording ever is, the recording says so (K11).
- **Grade strictly.** When a result could be read two ways, count it the less favourable way and explain why in `EVIDENCE.md`.
- Only report outcomes from inside the window as product evidence. Problems we hit during pre-kickoff research are not product failures.
- Keep first-pass failures visible after they're fixed, in a **Failures we found** list showing finding, fix commit and regression test.

---

## 8 · Judge experience

### The first minute (offline, no choices to make)

```text
git clone … && cd wrong-door
python -m wrongdoor          # → http://127.0.0.1:8765/desk#k=…   (FOSDEM sandbox ready)
python -m wrongdoor verify   # → scorecard (stating what it does not cover)
```

The desk opens on Scenario A with its label: **Real FOSDEM 2025 schedule · simulated closure and demand**. The **guided drill** panel (J1) walks the judge through the steps below, and each step shows a live check computed from real state. A judge can hide the panel and do the same steps unaided. The steps:

1. **Preview loss of UD2.120.**
2. **Pause B.**
3. **Publish.**
4. **Print B's sheet.**
5. **Reopen A and close B.**
6. **Resume B.**
7. **Remove the old sheet.**

Then the **demand slider** (try 293 and 364), and **Old ticket: Nextcloud BOF** (Scenario H).

### A judge with 15 minutes

These are J5 and J6. Write this path into the README under *Start here*.

| Minutes | What the judge does | What they should take away |
|---|---|---|
| 0–2 | Clone, then `python -m wrongdoor` | Nothing to install, and it works offline |
| 2–7 | Follow the **guided drill** (J1) on the real system | The stale sheet next to a reconnected screen: *the sign remembers* |
| 7–10 | Try it themselves: slider at 293 and 364; one manual swap; upload the sample CSV | It's a real tool, not a demo |
| 10–13 | Read the code in the order below | One owner per rule; the code is easy to trace |
| 13–15 | `python -m wrongdoor verify` and the test command | Every claim has a check, and the output says what isn't covered |

**Try to break it (K11).** A short list in the README's first screen, each item ending in a refusal the judge can see:
1. Advance the replay clock to 10:27 and publish the 10:20 preview. → *Refused: Spegel now starts in 3 minutes.* Re-preview offered.
2. Report the old sheet *removed* with any wrong code. → *That code doesn't match.* The incident stays open.
3. Re-pair door B, then open B's old link. → The old link gets no card, and nothing it sends counts.
4. Set Go to 364. → *Impossible (proven)*, with the reason. Nothing is published.
5. Stop the server with the desk open. → The red banner with the restart command appears within 5 s.

This answers Hearth's judge, who wanted to see the engine actually refuse something live. Every item reuses a tested refusal (E16, E21, D01, R06, E22).

**Start reading here (J5).** These five files, in this order:

1. `wrongdoor/schedule.py`: the rules of a valid schedule.
2. `wrongdoor/repair.py`: the planner and its narrow claim.
3. `wrongdoor/views.py`: the old-ticket rule, the one source of door instructions.
4. `wrongdoor/delivery.py`: when a screen report or a sheet counts, and how incident closure is derived.
5. `wrongdoor/publish.py`: atomic, idempotent publishing.

Then `tests/test_casebook.py`.

### README, in order

**The first screen (about 40 lines, K11)** must hold items 1–3, and nothing longer. Long tables, metrics and explanations live in `docs/`.

1. **Wrong Door · Endurance.** The one-line idea, a screenshot of door B at revision 3, and the video link (YouTube, plus the same file on the `s3` GitHub release).
2. **Start here:**
   - prerequisites (Python 3.10+, nothing else);
   - start, stop, `--reset-demo`, `verify`, the test command;
   - *the checkout needs internet once; after that the demo runs offline.*
   - **What's real and what's simulated**, as a 5-row table:
     - schedule and capacities: real FOSDEM 2025;
     - closures and demand: simulated;
     - door devices on the wall: local browser tabs;
     - the replay clock: advanced by hand;
     - the soak and sequence runs: scripted actors, labelled.
3. **The 2-minute drill and Try to break it:** the E17 sequence as steps a judge can follow, then the five refusals above.
4. **Use it at your own event** (about 10 lines):
   - install Python (python.org, tick *Add to PATH*);
   - load `schedule.xml` from pretalx, or the CSV template from a spreadsheet;
   - enter seats; print start-of-day sheets;
   - pair door devices (link to `SETUP_AT_A_VENUE.md`: travel router, screen timeout, chargers);
   - make a change and publish;
   - what to do when a screen dies.
5. **Architecture:** one diagram plus five lines each on the planner claim, the receipt ledger, sheets and closure, the old-ticket rule, and preview expiry.
6. **Claims → evidence** (K10): one table where each row is a claim, its evidence file, the command that regenerates it, and the commit. This replaces numbers scattered through the README, and CL01 checks it. Then the **integration matrix**: capability × desk / door / attendee / volunteer / print / report / `verify`.
7. **Limits:**
   - real versus simulated data;
   - the attendee page only reaches phones on the same network, so doors and paper are the channel for everyone else;
   - venue Wi-Fi that blocks device-to-device traffic (bring a travel router);
   - a receipt is a report, not proof anyone saw the screen;
   - frozen pixels;
   - the local trust boundary;
   - links to LIMITS, THREATS, CLAIMS and EVIDENCE.
8. **Disclosure:** AI use (planning and implementation, separately), data attribution (FOSDEM, CC BY 2.0 BE; the Internet Archive capture; our transformations), the team, and `BUILD_LOG.md`.

### The video (2:00; the critical sequence in one continuous take; disconnections labelled as simulated)

| Seconds | Shot and narration |
|---|---|
| 0–12 | An old schedule: Spegel at UD2.218A. *"You followed yesterday's schedule. This screen stopped updating. Where do you go?"* Label: *simulated incident*. |
| 12–32 | Go at 340; the three-move explanation, *minimal (proven)*. The preview changes no public sign. Pause B. |
| 32–50 | Publish update 2: three doors report, B doesn't. Print sheet S-B-2-01: *"Go is due here. Spegel moved to UB5.132."* B's screen still hasn't reported. |
| 50–75 | Reopen A and close B **in one publish** (update 3). A volunteer (label: *played by a teammate*) reports S-B-2-01 posted with the code printed on it, and the desk turns it **amber**, with the action required. |
| 75–93 | Resume B: *"This room is unavailable. Go is back at UD2.120. Spegel is at UB5.132. The screen has caught up, and we still need to remove the old sheet."* Remove it; the incident closes. |
| 93–109 | Scenario H: the Nextcloud BOF from FOSDEM's archive, *AW1.121 at 14:00 → H.3244 at 17:00*. A current-only sign says nothing. (If L4 didn't ship, show a 10-second manual swap instead, or the 293 slider.) |
| 109–120 | The start command, the `verify` header (commit `s3`, clean tree) and summary, and one limitation. |

**Recording rules (K11):**
- **One screen recording, no stat slides.** The critical sequence (12–93 s) is one uncut take. The only text added is captions and the *simulated* labels.
- **Readable.** Record at 1080p with the desk filling the frame and browser zoom at 125% or more. Burn in captions, so the video works muted.
- **Honest.** Label the replay clock *advanced by hand*, door B *paused on purpose*, and the volunteer *played by a teammate*. Nothing is sped up or slowed down. If any cut is made outside 12–93 s, a caption says so.
- **Reachable two ways.** Upload to YouTube, public or unlisted, and attach the same MP4 to the `s3` GitHub release. Before submitting, open both links signed out, from a different network, and on a phone.

### Submission form

Use the link from the kickoff email or Discord. The V4 review reports it as [tally.so/r/YjOzrd](https://tally.so/r/YjOzrd); confirm they match. [Registration](https://tally.so/r/5Xb5RQ).

> **Description:** Wrong Door is the day-of change desk for conferences. Load your schedule, make a swap, retime or cancellation, or lose a whole room and get the fewest-move repair. Every door then tells people following an older schedule exactly where and when their talk went, and the desk records which screens reported the change and keeps flagging obsolete paper signs until a volunteer removes them.

> **Judges should know:** Python 3.10+, no installs, offline after cloning. Run `python -m wrongdoor`, open the printed URL, and follow the 2-minute drill in the README: pause B, publish twice, reconnect B with an old sheet still posted. Try Go at 293 and 364, then the five "Try to break it" refusals. `python -m wrongdoor verify` runs the checks and says what it doesn't cover. The schedule is real FOSDEM 2025 data (CC BY 2.0 BE). Closures and demand are simulated.

**Test command field:** `python -m unittest discover -s tests -v`, filled in only once it has been verified.

### Likely objections

| Question | Show |
|---|---|
| "Isn't this just a scheduler?" | E17. The planner is step 1 of 7 |
| "Could I use this at my event this weekend?" | G4b: CSV or `schedule.xml` → seats → start-of-day sheets → a swap → publish, in under 15 minutes. `SETUP_AT_A_VENUE.md` covers the hardware. LIMITS covers what it doesn't do |
| "Did you invent the scenario?" | Scenario A says so on screen. Scenario H and the benchmark come from FOSDEM's archive |
| "What if a screen freezes?" | The ledger, *screen obscured/off*, sheets. Old pixels are exactly why paper exists |
| "What if nothing fits?" | *Impossible (proven)* with the facts, then hold |
| "Does it scale to a real venue?" | L4 R21 across 35 rooms. Real deployment would also need hardware, TLS, policy and staff (see LIMITS) |
| "Hasn't pretalx done this?" | pretalx publishes versions. Wrong Door answers the old ticket *at the door* and knows which doors and sheets are still wrong. It also takes pretalx's newer export directly (K3), so nobody types a change twice |
| "Did you only test scenarios you wrote yourselves?" | <ul><li>CS01: every room closed in every slot of a real FOSDEM Saturday.</li><li>U08: FOSDEM's own 30 January → final changes loaded as a newer version.</li><li>O1: an outside organizer's schedule, if one replied.</li><li>SEQ01: 1,000 random sequences we didn't hand-pick.</li></ul> |
| "Is this just one lucky run?" | Counts, not adjectives: E24 50/50, E17 20/20, SEQ01 1,000 seeds, the 6-hour soak, and CS01 timing over 3 repetitions |
| "What if a volunteer taps the wrong sheet?" | E21: without the code printed on the sheet in their hand, the report doesn't count |
| "What if the laptop dies or the disk fills?" | E22 and E23: the desk says so within 5 s, nothing is half-published, and the doors fall back to *may be out of date* |

### Final release gate

- [ ] The team-size gate passed. All four registered individually. Endurance selected. Every member is listed with their registered email. The same team name and contact email are used on every resubmission.
- [ ] All code, fixtures and numbers were produced in-window. Pre-kickoff planning is disclosed. History isn't squashed. Every owner can explain their boundary.
- [ ] A clean clone, with no installs and **offline**, was run by non-authors on 3 operating systems. CI, Playwright E17 and `verify` are green.
- [ ] **E17 passes.** The blind retest has no misleading states left open.
- [ ] **The judge-first upgrades work:**
  - E20: the guided drill runs on a fresh clone, with checks computed from real state;
  - W01: no internal terms appear in the UI;
  - LD01: the load check is recorded;
  - A01–A03: the static site works from disk, if it shipped;
  - the README has the 15-minute path and the reading guide.
- [ ] **G4b passes:** a non-author takes a new event from a spreadsheet CSV to a closed incident in ≤ 15 minutes without help. Manual changes and use-my-schedule work on every surface they touch.
- [ ] Every public number matches the claim register, with its denominator. **CL01 is green**, and every evidence file says `dirty: false` and names its commit.
- [ ] **K-upgrades shipped or honestly absent:**
  - the 3.10 CI job and HY01 are green;
  - E21–E24 and SEQ01 pass;
  - "Try to break it" works on a fresh clone;
  - SOAK01, CS01, SEQ02, T01 and O1 are each reported or marked *not run*.
- [ ] **Repo hygiene (K1):**
  - `git status --porcelain --ignored` shows nothing unexpected;
  - no logs, databases, `-wal` or `-shm` files, or scratch evidence are committed;
  - the only generated files are `docs/API.md` and `evidence/*.json`;
  - the first commit is after 18:00 UTC on 18 Dec, and the README shows the one-line `git log` command that proves it.
- [ ] No keys, operator keys, databases or unlicensed data anywhere in history. Attribution is present.
- [ ] Repo and **both** video links (YouTube and the release file) work while signed out, from another network and on a phone. S3 submitted by Mon 17:30 and the confirmation saved. `main` is final before 23:30.
- [ ] Repo and video stay public through 8 Jan 2027.

**The last question before submitting.** Hand an unfamiliar person sheet S-B-2-01 while revision 3 is live. Do they send both audiences to the right rooms, at the right times, and remove the bad sheet? Fix whatever made them hesitate first.
