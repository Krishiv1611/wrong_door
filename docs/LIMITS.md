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

## Desk decisions and newer schedule files

Loading a newer export keeps the talks the desk cancelled and the talks the desk added. A talk the desk
**moved** follows the newer file if the file still has it somewhere else; the preview lists it as moved
before anything is published.

## The desk's door wall

The wall on the desk is a set of local browser tiles, one per door, for rehearsing and for the drill. It
never takes over a door that a real screen is paired to. A door whose only screen is a wall tile counts as
having a screen, and the desk labels it "desk wall tile, not a real screen": close the wall at a real event.

## Time zones

A CSV has no time zone. The import uses the offset you give (for example `+01:00`), otherwise this
laptop's, and the import summary says which. Daylight-saving changes in the middle of an event are not
handled: one event has one offset.
