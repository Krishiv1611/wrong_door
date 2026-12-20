"""Attendee-facing pages: find a talk, a talk's answer, door pages, printed sheets and the
old-ticket page for real FOSDEM history. Always scoped to one event.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, TYPE_CHECKING
from urllib.parse import urlencode, urlsplit

from wrongdoor import qr, templates, views
from wrongdoor.httpbase import HTTPError, Request, Response, html_response, json_response, path_url
from wrongdoor.templates import esc

if TYPE_CHECKING:  # annotation only; web.py imports this module
    from wrongdoor.web import App


def _events_with(app: "App", guid: str) -> List[Dict[str, Any]]:
    hits = []
    for e in app.store.list_events():
        for rev in app.store.revisions(e["id"]):
            if guid in rev.snapshot.sessions:
                hits.append(e)
                break
    return hits


def _latest_event_with(app: "App", guid: Optional[str] = None) -> Optional[str]:
    for e in app.store.list_events():
        if guid is None:
            return e["id"]
        for rev in app.store.revisions(e["id"]):
            if guid in rev.snapshot.sessions:
                return e["id"]
    return None


def _answers_html(ev: str, answers: Sequence["views.AttendeeAnswer"]) -> str:
    if not answers:
        return '<p class="answer">No talk matches that. Try part of the title or the room on your ticket.</p>'
    items = "".join(f'<li><a href="{esc(views.talk_url(ev, a.guid))}">{esc(views.answer_text(a))}</a></li>'
                    for a in answers)
    return f'<ul class="answers">{items}</ul>'


def _find(app: "App", req: Request) -> Response:
    """Attendee search by title, earlier title, old room or link code."""
    scoped = req.query.get("e")
    ev = scoped if scoped else _latest_event_with(app)
    query = req.query.get("q", "")[:200]
    if ev is None:
        raise HTTPError(404, "No event yet.")
    if scoped:
        try:
            app.store.event(ev)
        except KeyError:
            return html_response(404, "<!doctype html><title>Not found</title><p>Unknown event.</p>")
    revs = app.store.revisions(ev)
    now = app.store.event_time(ev)
    answers = views.attendee_lookup(revs, query, 1, now) if query else []
    page = templates.render("attendee_search.html", {
        "event_id": esc(ev),
        "query": esc(query), "results": _answers_html(ev, answers) if query else "",
        "update": esc(revs[-1].number), "generated": esc(now.strftime("%a %d %b %H:%M"))})
    return html_response(200, page)


def _talk(app: "App", req: Request) -> Response:
    """Attendee page for one talk: where and when it is now."""
    guid = req.params["guid"]
    scoped = req.query.get("e")
    if scoped:
        try:
            app.store.event(scoped)
        except KeyError:
            return html_response(404, "<!doctype html><title>Not found</title><p>Unknown event.</p>")
        ev = scoped
    else:
        hits = _events_with(app, guid)
        if not hits:
            return html_response(404, "<!doctype html><title>Not found</title><p>No talk has this link.</p>")
        if len(hits) > 1:
            items = []
            for e in hits:
                day = app.store.event_time(e["id"]).date()
                label = f"{e['name'] or e['id']} · {views.day_label(day)}"
                items.append(f'<li><a href="{esc(views.talk_url(e["id"], guid))}">{esc(label)}</a></li>')
            chooser = (
                "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
                "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
                "<title>Choose event · Wrong Door</title><link rel=\"stylesheet\" href=\"/static/styles.css\">"
                "</head><body class=\"attendee\"><main><h1>Choose your event</h1>"
                "<p>This talk ID appears in more than one event:</p>"
                f"<ul class=\"answers\">{''.join(items)}</ul></main></body></html>"
            )
            return html_response(200, chooser)
        ev = hits[0]["id"]
    revs = app.store.revisions(ev)
    now = app.store.event_time(ev)
    found = [a for a in views.attendee_lookup(revs, guid, 1, now) if a.guid == guid]
    if not found:
        return html_response(404, "<!doctype html><title>Not found</title><p>No talk has this link in this event.</p>")
    a = found[0]
    find_url = "/find?" + urlencode({"e": ev})
    page = templates.render("attendee_talk.html", {
        "title": esc(a.title), "answer": esc(views.answer_text(a)), "update": esc(revs[-1].number),
        "generated": esc(now.strftime("%a %d %b %H:%M")), "find_url": esc(find_url)})
    return html_response(200, page)


LINES_PER_SHEET_PAGE = 12


def _sheet_base_url(app: "App", ev: str) -> Optional[str]:
    """Configured public URL, else non-loopback LAN base URL, else None (never loopback)."""
    def _ok(url: Optional[str]) -> Optional[str]:
        if not url:
            return None
        cleaned = url.strip().rstrip("/")
        host = (urlsplit(cleaned).hostname or "").lower()
        if not host or host in ("127.0.0.1", "localhost", "::1"):
            return None
        return cleaned

    configured = _ok(app.store.get_setting(f"{ev}:public_base_url"))
    if configured:
        return configured
    if app.lan and getattr(app, "lan_ip", None):
        return _ok(f"http://{app.lan_ip}:{app.port}")
    return None


def _print_sheet(app: "App", req: Request) -> Response:
    """The printable sheet: room and directions first, sheet ID/code and link at the bottom."""
    ev, sheet_id = req.params["event"], req.params["sheet"]
    with app.store.read() as conn:
        row = conn.execute("SELECT * FROM sheets WHERE event_id=? AND sheet_id=?", (ev, sheet_id)).fetchone()
    if row is None:
        raise HTTPError(404, "Unknown sheet.")
    revs = [r for r in app.store.revisions(ev) if r.number <= row["door_rev"]]
    now = app.store.event_time(ev)
    day = date.fromisoformat(row["day"]) if row["day"] else now.date()  # a sheet is printed for one day (I8)
    card = views.door_card(revs, row["door"], 1, day, now=now)
    base_url = _sheet_base_url(app, ev)
    door_url = f"{base_url}{path_url('door', ev, row['door'])}" if base_url else None
    raw_lines = views.card_lines(card, day, more_url=door_url)
    room = revs[-1].snapshot.rooms.get(row["door"])
    label = row["door"] if room is None or room.label == row["door"] else f"{row['door']} ({room.label})"
    day_txt = views.day_label(day)
    generated = f"{now.strftime('%a %d %b %H:%M')} (event time)"
    from wrongdoor import anchor
    checkpoint = anchor.token(app.store, ev) or "none yet"
    link_line = (f"All talks for this door: {door_url}" if door_url
                 else "Ask at the information desk for other talks.")
    # A phone can open the door page from the paper too (J6); only for an address a phone can reach.
    code_url = door_url.encode("utf-8") if door_url else b""
    qr_html = f'<div class="qr">{qr.svg(code_url)}</div>' if door_url and len(code_url) <= qr.MAX_BYTES else ""
    chunks = [raw_lines[i:i + LINES_PER_SHEET_PAGE] for i in range(0, len(raw_lines), LINES_PER_SHEET_PAGE)] or [[]]
    total_pages = len(chunks)
    page_blocks = []
    for idx, chunk in enumerate(chunks, start=1):
        lines_html = "".join(f'<p class="line {esc(kind)}">{esc(text)}</p>' for kind, text in chunk)
        if not lines_html:
            lines_html = '<p class="line">No changes at this door.</p>'
        paging = f" · page {idx} of {total_pages}" if total_pages > 1 else ""
        page_blocks.append(
            f'<section class="sheet-page">'
            f'<p class="room">{esc(label)}</p>'
            f'<p class="day">For {esc(day_txt)} only{esc(paging)}</p>'
            f'{lines_html}'
            f'<div class="sheet-footer">{qr_html}'
            f'<p class="sheet-id">{esc(sheet_id)}</p>'
            f'<p class="sheet-code">{esc(row["check_code"])}</p>'
            f'<p class="link">{esc(link_line)}</p>'
            f'<p class="meta">Update {esc(row["door_rev"])} · Printed {esc(generated)} · '
            f'Remove this sheet when the desk says it is out of date, and at the end of {esc(day_txt)}.</p>'
            f'<p class="meta checkpoint">History checkpoint {esc(checkpoint)}</p>'
            f'</div></section>'
        )
    page = templates.render("print_sheet.html", {"sheet_id": esc(sheet_id), "pages": "\n".join(page_blocks)})
    return html_response(200, page)


def _door_page(app: "App", req: Request) -> Response:
    """Public event-scoped door page listing every line for that door and day."""
    ev, door = req.params["event"], req.params["door"]
    try:
        info = app.store.event(ev)
    except KeyError:
        return html_response(404, "<!doctype html><title>Not found</title><p>Unknown event.</p>")
    revs = app.store.revisions(ev)
    if door not in revs[-1].snapshot.rooms:
        return html_response(404, "<!doctype html><title>Not found</title><p>Unknown room.</p>")
    now = app.store.event_time(ev)
    day_param = req.query.get("day")
    try:
        day = date.fromisoformat(day_param) if day_param else now.date()
    except ValueError:
        day = now.date()
    card = views.door_card_full(revs, door, 1, day, now=now)
    room = revs[-1].snapshot.rooms[door]
    label = door if room.label == door else f"{door} ({room.label})"
    lines_html = "".join(f'<p class="line {esc(kind)}">{esc(text)}</p>' for kind, text in views.card_lines(card, day))
    if not lines_html:
        lines_html = '<p class="answer">No talks or redirects on this day.</p>'
    find_url = "/find?" + urlencode({"e": ev})
    html_text = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{esc(label)} · {esc(info["name"] or ev)}</title>'
        '<link rel="stylesheet" href="/static/styles.css"></head>'
        f'<body class="attendee"><main><h1>{esc(label)}</h1>'
        f'<p class="note">{esc(info["name"] or ev)} · {esc(views.day_label(day))} · update {esc(card.door_rev)}</p>'
        f'{lines_html}'
        f'<p><a href="{esc(find_url)}">Search all talks</a></p></main></body></html>'
    )
    return html_response(200, html_text)


def _history_event_id(app: "App", requested: Optional[str]) -> Optional[str]:
    if requested:
        try:
            info = app.store.event(requested)
            return requested if info["kind"] == "historical-real" else None
        except KeyError:
            return None
    for e in app.store.list_events():
        if e["kind"] == "historical-real":
            return e["id"]
    return None


def _history_ticket_lookup(app: "App", req: Request):
    from wrongdoor import history

    ev = _history_event_id(app, req.query.get("e"))
    if ev is None:
        return None, None, [], "No historical archive event found.", 404
    room = req.query.get("room", "").strip()
    day_s = req.query.get("day", "").strip()
    hhmm = req.query.get("time", "").strip()
    title = req.query.get("title", "").strip()
    guid = req.query.get("guid", "").strip() or None
    if not (room and day_s and hhmm and title):
        return ev, None, [], None, 200
    try:
        day = date.fromisoformat(day_s)
    except ValueError:
        return ev, None, [], "Use YYYY-MM-DD for day.", 400
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", hhmm):
        return ev, None, [], "Use HH:MM for time.", 400
    ans, candidates = history.resolve_old_ticket(app.store, ev, room, day, hhmm, title, guid=guid)
    if ans is not None:
        return ev, ans, [], None, 200
    if not guid and len(candidates) > 1:
        choices = [{"guid": s.guid, "title": s.title} for s in candidates]
        return ev, None, choices, "More than one talk matches that title, room, day and time. Choose one.", 409
    return ev, None, [], "No matching talk found in that room, day and time.", 404


def _history_ticket_page(app: "App", req: Request) -> Response:
    """Try an old ticket from FOSDEM 2025's real schedule history."""
    from wrongdoor import history

    ev, ans, choices, err, _ = _history_ticket_lookup(app, req)
    room = req.query.get("room", "AW1.121")
    day_s = req.query.get("day", "2025-02-01")
    hhmm = req.query.get("time", "14:00")
    title = req.query.get("title", "Nextcloud")
    if ans is not None:
        result_html = (
            f'<p class="answer">{esc(ans.answer_line)}</p>'
            f'<p class="note">Old ticket: {esc(ans.title)} · {esc(ans.old_room)} · {esc(ans.old_start[:16])}</p>'
        )
    elif choices and ev:
        items = "".join(
            '<li><a href="' + esc(path_url(
                "history", "ticket", e=ev, room=room, day=day_s, time=hhmm, title=title, guid=c["guid"]
            )) + f'">{esc(c["title"])}</a></li>'
            for c in choices
        )
        result_html = f'<p class="answer">{esc(err)}</p><ul class="answers">{items}</ul>'
    elif err:
        result_html = f'<p class="answer">{esc(err)}</p>'
    else:
        result_html = ""
    page = templates.render("history_ticket.html", {
        "event_id": esc(ev or ""),
        "room": esc(room),
        "day": esc(day_s),
        "time": esc(hhmm),
        "title": esc(title),
        "result": result_html,
        "source": esc(history.HISTORY_SOURCE if ev else "None (no historical archive loaded)"),
    })
    return html_response(200, page)


def _history_ticket_json(app: "App", req: Request) -> Response:
    """JSON answer for trying an old FOSDEM 2025 ticket."""
    from dataclasses import asdict

    ev, ans, choices, err, status = _history_ticket_lookup(app, req)
    if ev is None:
        raise HTTPError(404, err or "No historical event found.")
    if choices:
        return json_response(409, {"error": err, "choices": choices})
    if ans is None:
        raise HTTPError(status if status >= 400 else 404, err or "No matching talk found.")
    return json_response(200, asdict(ans))
