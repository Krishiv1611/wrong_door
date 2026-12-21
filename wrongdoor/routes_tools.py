"""Organizer tools: sheets and printing, pairing codes, exports, the incident report, the static
website, the drill, the rehearsal door wall and the tamper demonstration's neighbours.
"""
from __future__ import annotations

import time
from datetime import date
from pathlib import Path
from typing import Sequence, TYPE_CHECKING

from wrongdoor import delivery, drill, rules, site, templates, views
from wrongdoor.httpbase import (
    HTTPError, Request, Response, _parse_expected_version, _sheet_result, html_response, json_response, path_url,
)
from wrongdoor.routes_public import _record_drill_sheet
from wrongdoor.templates import esc

if TYPE_CHECKING:  # annotation only; web.py imports this module
    from wrongdoor.web import App


def _create_sheet(app: "App", req: Request) -> Response:
    """Create a tracked sheet for a door (printing alone changes nothing)."""
    ev, body = req.params["event"], req.json()
    door = str(body.get("door") or "")
    head = app.store.head(ev)
    if door not in head.snapshot.rooms:
        raise HTTPError(400, f"Unknown room {door!r}.")
    revs = app.store.revisions(ev)
    today = app.store.event_time(ev).date()
    door_rev = views.door_rev(revs, door, 1, day=today)
    ticket = delivery.create_sheet(app.store, ev, door, door_rev, time.monotonic(), day=today)
    if door == drill.DRILL_B and drill.has_step(app.store, ev, "publish"):
        drill.record(app.store, ev, "print", f"Sheet {ticket.sheet_id} issued (not yet posted).")
    return json_response(200, {"sheet_id": ticket.sheet_id, "url": path_url("print", ev, ticket.sheet_id)})


def _export_xml(app: "App", req: Request) -> Response:
    """Download the current schedule as schedule.xml."""
    from wrongdoor.formats import export_frab

    ev = req.params["event"]
    info = app.store.event(ev)
    head = app.store.head(ev)
    body = export_frab(head.snapshot, {"title": info["name"] or "Schedule"})
    return Response(200, body, "application/xml; charset=utf-8",
                    {"Content-Disposition": f'attachment; filename="schedule-update-{head.number}.xml"'})


def _pairing_code(app: "App", req: Request) -> Response:
    """A one-time 6-digit code to pair a phone or tablet."""
    ev, body = req.params["event"], req.json()
    role, door = str(body.get("role") or ""), body.get("door")
    if role == "door" and door not in app.store.head(ev).snapshot.rooms:
        raise HTTPError(400, f"Unknown room {door!r}.")
    try:
        code = delivery.create_pairing_code(app.store, ev, role, door)
    except ValueError as exc:
        raise HTTPError(400, str(exc))
    return json_response(200, {"code": code, "expires_in": rules.PAIR_CODE_TTL_S, "lan_url": app.lan_url()})


def _static_site(app: "App", req: Request) -> Response:
    """Write the static attendee website folder."""
    ev = req.params["event"]
    revs = app.store.revisions(ev)
    out = Path(app.store.path).parent / "site" / ev
    files = site.render_static_site(revs, 1, out, str(req.json().get("base_url") or "") or None)
    app.store.set_setting(f"{ev}:static_site_rev", str(revs[-1].number))
    return json_response(200, {"update": revs[-1].number, "files": len(files), "folder": f"site/{ev}"})


def _start_of_day(app: "App", req: Request) -> Response:
    """Create one tracked sheet per door for the start of the day."""
    ev = req.params["event"]
    body = req.json()
    try:
        day = date.fromisoformat(str(body["day"])) if body.get("day") else None
    except ValueError:
        raise HTTPError(400, "day must be YYYY-MM-DD.")
    tickets = delivery.create_start_of_day_sheets(app.store, ev, day)
    return json_response(200, {"sheets": [{"sheet_id": t.sheet_id, "url": path_url("print", ev, t.sheet_id)}
                                          for t in tickets]})


def _volunteer_link(app: "App", req: Request) -> Response:
    """A volunteer link with a fresh token."""
    return json_response(200, {"url": delivery.create_volunteer_link(app.store, req.params["event"])})


def _desk_sheet_event(app: "App", req: Request) -> Response:
    """The desk records a sheet up or down without its code, with a reason."""
    ev, sheet_id, body = req.params["event"], req.params["sheet"], req.json()
    action = str(body.get("action"))
    exp_ver = _parse_expected_version(body.get("expected_version"))
    verdict = delivery.record_sheet_event(app.store, ev, sheet_id, action, "desk",
                                          str(body.get("idem_key") or ""), None, str(body.get("reason") or ""),
                                          expected_version=exp_ver)
    _record_drill_sheet(app, ev, sheet_id, action, verdict)
    return _sheet_result(app, ev, verdict, sheet_id, action)


def _desk_screen_off(app: "App", req: Request) -> Response:
    """The desk records a screen switched off."""
    ev, body = req.params["event"], req.json()
    door = str(body.get("door") or "")
    if door not in app.store.head(ev).snapshot.rooms:
        raise HTTPError(400, f"Unknown room {door!r}.")
    delivery.confirm_screen_off(app.store, ev, door, "desk")
    return json_response(200, {"ok": True})


def _desk_screen_covered(app: "App", req: Request) -> Response:
    """The desk confirms a screen is physically covered (persists until explicitly restored)."""
    ev, body = req.params["event"], req.json()
    door = str(body.get("door") or "")
    if door not in app.store.head(ev).snapshot.rooms:
        raise HTTPError(400, f"Unknown room {door!r}.")
    verdict = delivery.confirm_screen_covered(app.store, ev, door, str(body.get("actor") or "desk")[:80])
    return json_response(200, {"ok": True, "verdict": verdict})


def _desk_screen_restored(app: "App", req: Request) -> Response:
    """The desk confirms a physical cover was removed; a fresh report is still required before trusting display."""
    ev, body = req.params["event"], req.json()
    door = str(body.get("door") or "")
    if door not in app.store.head(ev).snapshot.rooms:
        raise HTTPError(400, f"Unknown room {door!r}.")
    verdict = delivery.confirm_screen_restored(app.store, ev, door, str(body.get("actor") or "desk")[:80])
    return json_response(200, {"ok": True, "verdict": verdict})


def _ul(items: Sequence[str]) -> str:
    return "<ul>" + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>" if items else "—"


def _report(app: "App", req: Request) -> Response:
    """The incident report (HTML, downloadable)."""
    ev = req.params["event"]
    with app.store.snapshot() as conn:
        try:
            info = app.store.event(ev, conn=conn)
        except KeyError:
            raise HTTPError(404, "Unknown event.")
        rep = views.report(app.store, ev, time.monotonic(), conn=conn)
        gen = app.store.event_time(ev, conn=conn).strftime("%a %d %b %H:%M")
    def _row_html(r: "views.ReportRow") -> str:
        req_rep = f"update {r.required_rev} / " + (f"update {r.reported_rev}" if r.reported_rev is not None else "none")
        if r.source:
            req_rep += f" ({r.source})"
        if r.restart_state:
            req_rep += f" · {r.restart_state}"
        paper_items = list(r.sheets_up) + list(r.sheet_notes) + [
            f"Removed {sid} ({actor}, {at})" for sid, actor, at in r.removal]
        hist_items = list(r.blockers_history)
        revs_txt = ", ".join(str(n) for n in r.revisions)
        if revs_txt:
            hist_items.insert(0, f"Updates: {revs_txt}")
        return (
            f"<tr><th scope=\"row\">{esc(r.door)}</th><td>{_ul(r.old_assignment)}</td><td>{_ul(r.new_assignment)}</td>"
            f"<td>{esc(r.latest_counted)}</td><td>{esc(req_rep)}</td><td>{_ul(paper_items)}</td>"
            f"<td>{_ul(r.action_needed)}</td><td>{_ul(hist_items)}</td></tr>"
        )

    rows = "".join(_row_html(r) for r in rep.rows)
    page = templates.render("report.html", {
        "event_name": esc(info["name"] or ev), "head": esc(rep.head),
        "status": "All doors done" if rep.closed else "Not done yet",
        "status_class": "done" if rep.closed else "open",
        "generated": esc(gen),
        "rows": rows or '<tr><td colspan="8">No door has changed yet.</td></tr>'})
    return html_response(200, page)


def _invariants(app: "App", req: Request) -> Response:
    """Structural health checks for an event."""
    from wrongdoor.store import check_invariants

    return json_response(200, {"errors": check_invariants(app.store, req.params["event"])})


def _drill(app: "App", req: Request) -> Response:
    """The guided drill's durable milestones plus current health separately."""
    ev = req.params["event"]
    prog = drill.progress(app.store, ev)
    if not prog.eligible:
        return json_response(200, {"eligible": False, "steps": [], "next_step": None, "done": False, "health": None})
    inc = delivery.incident_state(app.store, ev, time.monotonic())
    stale = [sid for d in inc.doors.values() for sid in d.paper.stale_sheets]
    return json_response(200, {
        "eligible": True, "done": prog.done, "verified_closed": prog.verified_closed,
        "resume_requested": prog.resume_requested, "early_resume": prog.early_resume,
        "next_step": prog.next_step,
        "steps": [{"step": s.step, "key": s.key, "text": s.text, "ok": s.ok, "why": s.why, "at": s.at}
                  for s in prog.steps],
        "health": {"closed": inc.closed, "stale_sheets": stale},
    })


def _drill_new(app: "App", req: Request) -> Response:
    """Start a fresh sandbox exercise event without clearing existing data."""
    ev = drill.new_exercise(app.store)
    return json_response(200, {"event_id": ev})


def _drill_alt(app: "App", req: Request) -> Response:
    """Start a fresh sandbox exercise using unrelated room IDs (HALL-1..HALL-4)."""
    ev = drill.new_alt_exercise(app.store)
    return json_response(200, {"event_id": ev})


def _wall_toggle(app: "App", req: Request, paused: bool) -> Response:
    ev, door = req.params["event"], req.params["door"]
    try:
        info = app.store.event(ev)
        head = app.store.head(ev)
    except KeyError:
        raise HTTPError(404, "Unknown event.")
    if info["kind"] not in delivery.WALL_EVENT_KINDS:
        raise HTTPError(409, "Wall tiles only run in simulated-incident or teaching sandbox events.")
    if door not in head.snapshot.rooms:
        raise HTTPError(404, f"Unknown room {door!r}.")
    drill.set_paused(app.store, ev, door, paused)
    if door == drill.DRILL_B:
        if paused:
            drill.record(app.store, ev, "pause", f"{door} paused.")
        elif drill.has_step(app.store, ev, "second_change"):
            drill.mark_resume_requested(app.store, ev)
    return json_response(200, {"door": door, "paused": paused})


def _wall_pause(app: "App", req: Request) -> Response:
    """Record a sandbox wall tile pause (simulated-incident or teaching events only)."""
    return _wall_toggle(app, req, True)


def _wall_resume(app: "App", req: Request) -> Response:
    """Record a sandbox wall tile resume (simulated-incident or teaching events only)."""
    return _wall_toggle(app, req, False)


def _door_preview(app: "App", req: Request) -> Response:
    """Read-only door card for previewing a door; records nothing."""
    ev, door = req.params["event"], req.params["door"]
    now = app.store.event_time(ev)
    revs = app.store.revisions(ev)
    if door not in revs[-1].snapshot.rooms:
        raise HTTPError(404, f"Unknown room {door!r}.")
    card = views.door_card(revs, door, 1, now.date(), now=now)
    fp = views.card_fingerprint(card)
    return json_response(200, {
        "card": views.card_to_dict(card), "fingerprint": fp, "door_rev": card.door_rev,
        "event_time": now.isoformat(), "read_only": True,
    })


def _wall(app: "App", req: Request) -> Response:
    """Bind doors to wall tiles in simulated-incident or teaching events; read-only previews elsewhere."""
    ev = req.params["event"]
    try:
        info = app.store.event(ev)
        head = app.store.head(ev)
    except KeyError:
        raise HTTPError(404, "Unknown event.")
    if info["kind"] not in delivery.WALL_EVENT_KINDS:
        device_kinds = delivery.binding_kinds(app.store, ev)
        doors = [
            {"door": room_id, "label": head.snapshot.rooms[room_id].label,
             "paired_device": device_kinds.get(room_id) == "device", "binding": None, "token": None}
            for room_id in sorted(head.snapshot.rooms)
        ]
        return json_response(200, {"event": ev, "doors": doors, "read_only": True})
    doors = []
    for room_id in sorted(head.snapshot.rooms):
        bound = delivery.bind_door(app.store, ev, room_id, kind="wall")
        doors.append({"door": room_id, "label": head.snapshot.rooms[room_id].label, "paired_device": bound is None,
                      "binding": bound[0] if bound else None, "token": bound[1] if bound else None})
    return json_response(200, {"event": ev, "doors": doors, "read_only": False})
