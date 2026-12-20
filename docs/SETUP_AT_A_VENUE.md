# Setting up Wrong Door at a venue

Wrong Door runs on one laptop at the desk. Door signs can be browser tabs on that laptop (the wall), or
old phones and tablets taped next to each door. Volunteers can use their own phones.

## 1. The network

Phones and tablets talk to the laptop directly over Wi-Fi. **Venue and campus Wi-Fi often blocks
device-to-device traffic** ("client isolation"), so the phones can see the internet but not the laptop.

- Bring a cheap travel router, or use a phone's hotspot, and put the laptop and every door device on it.
- Nothing needs the internet. Wrong Door makes no outbound connections.

## 2. Start Wrong Door for the network

```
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

## 4. Keep the screens awake

- Set each device's screen timeout to **never** and keep it on a charger. Browsers do not allow the
  Wake Lock API on plain-HTTP network pages, so the device's own setting is what keeps it on.
- If a sign loses the laptop for 8 seconds it hides its directions and shows
  *This sign may be out of date · check the desk*. The desk shows that screen as not up to date.
- At the browser's default text size, the door heading is at least 32 CSS px and directions are at least 24 CSS px.
  The browser test measures both at a 390 px viewport.

## 5. Paper

Print **Print all doors** at the start of the day and put each sheet up. Each sheet has an ID and a
4-character check code; volunteers report sheets up or down with that code, so the desk knows which paper is old.
Set *Public link URL* in **Tools → Rooms and settings…** if you want printed sheets to link to a public attendee page;
otherwise sheets use the LAN URL (when running with `--lan`) or direct people to the information desk (never loopback).

## 6. Attendees

Attendee pages work for phones on the same network only. For everyone else, use **Publish for your
website** after each change and upload the folder to your own website.
