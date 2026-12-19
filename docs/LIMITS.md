# Limits

What Wrong Door does not do, or does only partly. The README links here.

## `schedule.xml` export (round trip, RT01)

The export carries each live talk's GUID, title, room (canonical ID and label), start with its UTC offset,
duration and track, grouped by day and room. Re-importing it gives identical GUIDs, titles, rooms and
intervals (checked on FOSDEM 2025's 1,105 talks and on the sandbox after update 3).

Not carried:
- removed talks (the export is the current schedule; their history stays in Wrong Door);
- seats, seats needed, locks and holds (Wrong Door's own facts, not schedule data);
- abstracts, speakers, links, languages and other pretalx/frab fields (never imported).
