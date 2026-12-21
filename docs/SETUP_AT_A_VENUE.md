# Setting up Wrong Door at a venue

Wrong Door runs on one laptop at the desk. On `rehearsal`, `live`, and `historical-real` events, wall tiles are read-only previews and cannot satisfy coverage; real doors use paired phones or tablets (`--lan`) or current posted paper sheets. Wall tiles bind doors only in `simulated-incident` and `teaching` sandbox events ([Contracts](CONTRACTS.md)). Volunteers can use their own phones on the same network.

## Readiness checklist

- [ ] Select the right event and day.
- [ ] Confirm room labels, seat capacities, and notice settings.
- [ ] If promoting a rehearsal, review closures and run **Go live…** before pairing devices or printing sheets.
- [ ] Confirm trusted local network reachability (no client isolation).
- [ ] Pair each active door device (`--lan`) and observe a fresh receipt.
- [ ] Issue paper sheets for the day and record actual postings.

**Go live** creates a new event from the rehearsal’s current schedule, closures, name, notice window and demand settings. Review the closures before promotion. Pair devices and issue fresh sheets in the new live event.

## 1. The network

Phones and tablets talk to the laptop directly over Wi-Fi. **Venue and campus Wi-Fi often blocks
device-to-device traffic** ("client isolation"), so the phones can see the internet but not the laptop.

- Bring a cheap travel router, or use a phone's hotspot, and put the laptop and every door device on it.
- Nothing needs the internet. Wrong Door makes no outbound connections.

## 2. Start Wrong Door for the network

```text
python -m wrongdoor --lan
```

It prints the desk link (for this laptop only) and a pairing address such as `http://192.168.8.10:8765/pair`
for phones. The desk itself never answers other devices; only door, volunteer and attendee pages do.
The allowed `Host` header is fixed to the LAN IP detected at startup; if the laptop's IP changes, restart Wrong Door.

## 3. Pair each door device

1. On the desk: **Pair a phone…** → *a door sign* → choose the door → **Show a pairing code**.
2. On the phone: open the pairing address and type the 6-digit code. The phone becomes that door's sign.
3. A code works once and for two minutes. Five wrong tries a minute from one phone are refused, and all codes
   are burned after ten wrong tries in total; ask the desk for a new one.

Pairing a door again replaces its previous device: only one device speaks for a door.

## 4. Keep the screens awake and recover stale displays

- Set each device's screen timeout to **never** and keep it on a charger. Browsers do not allow the
  Wake Lock API on plain-HTTP network pages, so the device's own setting is what keeps it on.
- If a sign loses the laptop for 8 seconds it hides its directions and shows
  *This sign may be out of date · check the desk*. The desk shows that screen as not up to date.
- At the browser's default text size, the door heading is at least 32 CSS px and directions are at least 24 CSS px.
  The browser test measures both at a 390 px viewport.
- **Recovery example:** if a visible screen is stale and cannot reconnect, mark it switched off or physically covered from the desk (or volunteer view), confirm its state, post current paper, and report any outdated sheet removed. When the display is usable again, explicitly restore a covered screen and wait for a fresh receipt.

## 5. Paper: volunteer and operator paths

Print **Print all doors** at the start of each day and post each sheet. Each sheet carries an ID and a four-character check code.

- **Volunteer path:** open a volunteer link issued by the desk or redeem a volunteer pairing code at `/pair` first (a bare visit to `/volunteer` asks for a link). Then report sheets up or down using the printed sheet ID and four-character check code.
- **Operator path:** if a code cannot be entered at the door, record removal directly from the desk with a written reason (kept in history).

Set *Public link URL* in **Tools → Rooms and settings…** if you want printed sheets to link to a public attendee page;
otherwise sheets use the LAN URL (when running with `--lan`) or direct people to the information desk (never loopback).

## 6. Attendees

Attendee pages work for phones on the same network only. For everyone else, use **Publish for your
website** after each change and upload the folder to your own website.

For what has been measured on real phones versus emulated profiles, see [Browser and phone checks](EVIDENCE.md#browser-and-phone-checks) and [Limits](LIMITS.md).

---

Next: [Evidence](EVIDENCE.md#browser-and-phone-checks) · [Threats](THREATS.md) · [Limits](LIMITS.md) · [Back to README](../README.md)
