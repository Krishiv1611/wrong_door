# Limits

What Wrong Door does not do, or does only partly.

## `schedule.xml` export (round trip, RT01)

The export carries live talks' GUID, title, room (canonical ID and label), start with UTC offset, duration (keeping seconds when non-zero), and track. Re-importing gives identical GUIDs, titles, rooms, and intervals.

Not carried: removed talks (history remains in Wrong Door), seat counts/demands/locks/holds, abstracts, speakers, links, languages.

## Desk decisions and newer schedule files

Loading a newer export preserves talks the desk cancelled and talks the desk added via revision provenance (`revisions.file_digest` and `revisions.desk_kept`). Talks the desk moved follow the newer file if the file still places them elsewhere; the preview displays every changed talk with flags and requires explicit diff-hash acknowledgment before publishing.

## The desk's door wall

Wall tiles bind doors **only** in `simulated-incident` and `teaching` sandbox events. On `rehearsal`, `live`, and `historical-real` events the wall endpoint is read-only and cannot report or close an incident.

## Time zones

One event uses one fixed UTC offset (CSV imports take an explicit `utc_offset` or default to the laptop's offset). Daylight-saving transitions in the middle of a single event are not handled.

## Known minor limitations

- **M1:** The desk's lost-contact banner displays the browser's wall clock time rather than the server's clock.
- **M6:** Under `--lan`, the HTTP `Host` allowlist is computed once at startup from the detected LAN IP; if the laptop's DHCP address changes mid-event, restart Wrong Door.
