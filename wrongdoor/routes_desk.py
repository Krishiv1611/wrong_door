"""Organizer routes that plan and publish changes: previews, publish, own plans, holds, imports,
rooms and settings, go-live, the replay clock, and the desk's state.
"""
from __future__ import annotations

import os
import time
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from wrongdoor import delivery, drill, publish, rules, views
from wrongdoor.httpbase import (
    EVENT_MODES, HTTPError, Request, Response, SCENARIO_LABELS, _changes, _closures, _digest, _multipart,
    _offset_text, _parse_offset, _result, _summary_json, json_response,
)

if TYPE_CHECKING:  # annotation only; web.py imports this module
    from wrongdoor.web import App


def _preview(app: "App", req: Request) -> Response:
    """Preview a closure repair, a manual change, or a restore; publishes nothing."""
    ev = req.params["event"]
    body = req.json()
    try:
        if body.get("changes") is not None:
            p = publish.preview_manual(app.store, ev, _changes(body["changes"], body.get("confirm_shortfall")),
                                       app.store.event_time(ev))
        elif body.get("restore_rev") is not None:
            p = publish.preview_restore(app.store, ev, int(body["restore_rev"]), app.store.event_time(ev))
        else:
            demands = body.get("demands") or {}
            if not isinstance(demands, dict):
                raise HTTPError(400, "demands must be an object.")
            for g, v in demands.items():
                if not isinstance(v, int) or isinstance(v, bool) or v < 1:
                    raise HTTPError(400, f"Demand for {g} must be a whole number of at least 1.")
            reopen = body.get("reopen") or []
            if not isinstance(reopen, list) or not all(isinstance(r, str) for r in reopen):
                raise HTTPError(400, "reopen must be a list of room IDs.")
            override = body.get("notice_override_reason")
            if override is not None:
                if not isinstance(override, str) or not override.strip():
                    raise HTTPError(422, "Notice override reason cannot be empty.")
            closures = _closures(body.get("closures"))
            p = publish.preview_closure(app.store, ev, closures, demands,
                                        app.store.event_time(ev), override, reopen=reopen)
            if (p.outcome and p.outcome.kind in ("plan_minimal", "plan_unproven")
                    and any(c.room == drill.DRILL_A for c in closures) and drill.DRILL_A not in reopen):
                drill.record(app.store, ev, "preview", f"Preview made for {drill.DRILL_A}.")
    except KeyError as exc:
        raise HTTPError(404, f"Unknown event or session: {exc}")
    except ValueError as exc:
        raise HTTPError(422, str(exc))
    titles = {g: x.title for g, x in p.draft.sessions.items()}
    return json_response(200, {"id": p.id, "base_rev": p.base_rev, "event_time": p.event_time.isoformat(),
                               "outcome": publish.outcome_to_dict(p.outcome) if p.outcome else None,
                               "affected": [{"guid": g, "title": titles.get(g, g), "demand": d, "demand_kind": k}
                                            for g, d, k in p.affected]})


def _publish(app: "App", req: Request) -> Response:
    """Publish a preview as one atomic update (idempotent by key)."""
    ev, body = req.params["event"], req.json()
    if not body.get("preview_id") or not body.get("idem_key"):
        raise HTTPError(400, "preview_id and idem_key are required.")
    try:
        res = publish.publish(app.store, ev, body["preview_id"], str(body["idem_key"]), _digest(body),
                              str(body.get("actor") or "desk"), app.store.event_time(ev),
                              ack_diff_hash=body.get("ack_diff_hash"))
    except KeyError:
        raise HTTPError(404, "Unknown event or preview. Re-preview.")
    if res.kind == "ok":
        app.store.fault("after_commit_before_response")
        committed = next((r for r in app.store.revisions(ev) if r.number == res.revision), None)
        if committed is not None:
            closes_a = any(c.room == drill.DRILL_A for c in committed.closures)
            if closes_a and not drill.has_step(app.store, ev, "publish"):
                if drill.is_paused(app.store, ev, drill.DRILL_B):
                    drill.set_meta(app.store, ev, "publish_rev", str(res.revision))
                    drill.record(app.store, ev, "pause", f"{drill.DRILL_B} was paused at publish.")
                    drill.record(app.store, ev, "publish",
                                 f"Update {res.revision} published while {drill.DRILL_B} was paused.")
            if (any(c.room == drill.DRILL_B for c in committed.closures)
                    and not any(c.room == drill.DRILL_A for c in committed.closures)):
                drill.set_meta(app.store, ev, "second_rev", str(res.revision))
                drill.record(app.store, ev, "second_change",
                             f"Update {res.revision} reopens {drill.DRILL_A} and closes {drill.DRILL_B}.")
    return _result(res, app)


def _check_plan(app: "App", req: Request) -> Response:
    """Check a person's own moves for a closure against the rules and the proven minimum; publishes nothing."""
    from wrongdoor.repair import Move

    ev, body = req.params["event"], req.json()
    raw = body.get("moves")
    if not isinstance(raw, list) or not all(isinstance(m, dict) and isinstance(m.get("guid"), str)
                                            and isinstance(m.get("to_room"), str) for m in raw):
        raise HTTPError(400, "moves must be a list of {guid, to_room} with text values.")
    demands = body.get("demands") or {}
    if not isinstance(demands, dict):
        raise HTTPError(400, "demands must be an object of talk id -> seats.")
    reopen = body.get("reopen") or []
    if not isinstance(reopen, list) or not all(isinstance(r, str) for r in reopen):
        raise HTTPError(400, "reopen must be a list of room ids.")
    try:
        v = publish.check_own_plan(app.store, ev, _closures(body.get("closures")), demands,
                                   app.store.event_time(ev), [Move(m["guid"], "", m["to_room"]) for m in raw], reopen)
    except KeyError as exc:
        raise HTTPError(404, f"Unknown event or session: {exc}")
    except ValueError as exc:
        raise HTTPError(422, str(exc))
    return json_response(200, {"status": v.status, "violations": list(v.violations), "manual_moves": v.manual_moves,
                               "optimal_moves": v.optimal_moves, "explanation": list(v.explanation),
                               "optimal": [{"guid": m.guid, "from_room": m.from_room, "to_room": m.to_room}
                                           for m in v.optimal]})


def _restart_info(app: "App", req: Request) -> Response:
    """Return the supervised server's process ID (loopback operator only)."""
    if app.on_restart is None:
        raise HTTPError(409, "Restart needs the supervisor: start with python -m wrongdoor --supervised.")
    return json_response(200, {"pid": os.getpid()})


def _restart(app: "App", req: Request) -> Response:
    """Request a real server process restart (loopback operator only)."""
    if app.on_restart is None:
        raise HTTPError(409, "Restart needs the supervisor: start with python -m wrongdoor --supervised.")
    app.on_restart()
    return json_response(202, {"restarting": True})


def _audit_copy(app: "App", req: Request) -> Response:
    """Run the independent auditor (tools/audit_db.py, no Wrong Door imports) on a copy of this event's history."""
    from wrongdoor import tamper

    try:
        return json_response(200, tamper.audit_copy(app.store, req.params["event"]))
    except tamper.NotAllowed as exc:
        raise HTTPError(409, str(exc))


def _tamper_demo(app: "App", req: Request) -> Response:
    """Sandbox only: change one byte in a copy of the history and show the independent auditor catching it."""
    from wrongdoor import tamper

    try:
        return json_response(200, tamper.tamper_demo(app.store, req.params["event"]))
    except tamper.NotAllowed as exc:
        raise HTTPError(409, str(exc))
    except KeyError:
        raise HTTPError(404, "Unknown event.")


def _hold(app: "App", req: Request) -> Response:
    """Put a talk on hold: its directions are withdrawn until released."""
    ev, body = req.params["event"], req.json()
    if not body.get("guid") or not body.get("idem_key"):
        raise HTTPError(400, "guid and idem_key are required.")
    return _result(publish.hold(app.store, ev, str(body["guid"]), str(body.get("actor") or "desk"),
                                str(body["idem_key"]), app.store.event_time(ev)), app)


def _release(app: "App", req: Request) -> Response:
    """Release a held talk: its directions come back, if its room can take it."""
    ev, body = req.params["event"], req.json()
    if not body.get("guid") or not body.get("idem_key"):
        raise HTTPError(400, "guid and idem_key are required.")
    return _result(publish.release(app.store, ev, str(body["guid"]), str(body.get("actor") or "desk"),
                                   str(body["idem_key"]), app.store.event_time(ev)), app)


def _events(app: "App", req: Request) -> Response:
    """List events, newest first."""
    return json_response(200, {"events": [
        {"id": e["id"], "name": e["name"], "kind": e["kind"], "head": e["head"]} for e in app.store.list_events()]})


def _anchor(app: "App", ev: str) -> Optional[str]:
    """The history checkpoint token for this event (wrongdoor/anchor.py), shown so someone can write it down."""
    from wrongdoor import anchor

    return anchor.token(app.store, ev)


def _state(app: "App", req: Request) -> Response:
    """Everything the desk shows: doors, screens, paper, incident, settings."""
    ev = req.params["event"]
    mono = time.monotonic()
    with app.store.snapshot() as conn:
        try:
            info = app.store.event(ev, conn=conn)
        except KeyError:
            raise HTTPError(404, "Unknown event.")
        revs = app.store.revisions(ev, conn=conn)
        head = revs[-1]
        now = app.store.event_time(ev, conn=conn)
        incident = delivery.incident_state(app.store, ev, mono, conn=conn)
        screen_kinds = delivery.binding_kinds(app.store, ev, conn=conn)
        site_status = _site_status(app, ev, head.number, conn=conn)
        public_base_url = app.store.get_setting(f"{ev}:public_base_url", conn=conn) or ""
        restart = delivery.restart_facts(app.store, ev, incident, head.number, conn=conn)
        sheet_vers = delivery.sheet_versions(app.store, ev, conn=conn)
    doors = []
    for room_id in sorted(head.snapshot.rooms):
        card = views.door_card(revs, room_id, 1, now.date(), now=now)
        ds = incident.doors[room_id]
        screen = ds.screen
        doors.append({
            "door": room_id, "label": head.snapshot.rooms[room_id].label, "update": card.door_rev,
            "required_rev": ds.required_rev, "reported_rev": ds.reported_rev,
            "has_screen": head.snapshot.rooms[room_id].has_screen,
            "here": [{"guid": x.guid, "title": x.title, "start": x.start.isoformat()} for x in card.here],
            "redirects": len(card.redirects) + card.more_count + sum(g.count for g in card.grouped),
            "screen": {"kind": screen.kind, "last_update": screen.last_door_rev, "age_s": screen.age_s,
                       "source": screen_kinds.get(room_id)},
            "paper": {"kind": ds.paper.kind, "posted": list(ds.paper.posted_sheets),
                      "stale": list(ds.paper.stale_sheets)},
            "screen_off_confirmed": ds.screen_off_confirmed, "screen_covered": ds.screen_covered,
            "needs_post_restore_receipt": ds.needs_post_restore_receipt,
            "display": ds.display, "paper_ok": ds.paper_ok,
            "covered": ds.covered, "affected": ds.affected,
        })
    sessions = [{"guid": x.guid, "title": x.title, "room": x.room, "start": x.start.isoformat(),
                 "end": x.end.isoformat(), "demand": x.demand, "demand_kind": x.demand_kind, "status": x.status}
                for x in sorted(head.snapshot.sessions.values(), key=lambda x: (x.start, x.room, x.guid))]
    notice_min = rules.NOTICE_MIN if info["notice_min"] is None else info["notice_min"]
    assumed_pct = rules.ASSUMED_DEMAND_PCT if info["assumed_demand_pct"] is None else info["assumed_demand_pct"]
    naive_comparison = None
    if EVENT_MODES.get(info["kind"]) == "sandbox":  # a teaching comparison, never shown on a real event (J3)
        from wrongdoor import naive

        board = naive.board_state(app.store, ev)
        naive_comparison = {"naive_closed": board.closed, "wrong_door_closed": incident.closed,
                            "discrepancy": naive.discrepancy(board, incident)}
    return json_response(200, {
        "naive_comparison": naive_comparison, "supervised": app.on_restart is not None,
        "anchor": _anchor(app, ev),
        "event": ev, "name": info["name"], "mode": EVENT_MODES.get(info["kind"], info["kind"]),
        "head": head.number, "replay_now": info["replay_now"],
        "event_time": now.isoformat(), "event_day": now.date().isoformat(),
        "utc_offset": _offset_text(now), "closures": [
            {"room": c.room, "start": c.start.isoformat(), "end": c.end.isoformat()} for c in head.closures],
        "doors": doors, "sessions": sessions, "closed": incident.closed, "actions": list(incident.actions),
        "labels": {"scenario": SCENARIO_LABELS.get(info["kind"], info["kind"]), "event": info["name"]},
        "settings": {"notice_min": notice_min, "assumed_demand_pct": assumed_pct, "public_base_url": public_base_url},
        "static_site": site_status,
        "restart": restart,
        "sheet_versions": sheet_vers,
        "rooms": [{"id": r.id, "label": r.label, "seats": r.seats, "has_screen": r.has_screen}
                  for r in sorted(head.snapshot.rooms.values(), key=lambda r: r.id)],
        "history": app.history_summary(ev, revs),
    })


def _site_status(app: "App", ev: str, head: int, conn: Optional[Any] = None) -> Optional[Dict[str, Any]]:
    last = app.store.get_setting(f"{ev}:static_site_rev", conn=conn)
    return None if last is None else {"last_generated": int(last), "out_of_date": int(last) < head}


def _clock(app: "App", req: Request) -> Response:
    """Advance a replay or rehearsal clock."""
    ev, body = req.params["event"], req.json()
    try:
        minutes = int(body.get("advance_minutes", 0))
    except (TypeError, ValueError):
        raise HTTPError(400, "advance_minutes must be a whole number.")
    if not 0 < minutes <= 24 * 60:
        raise HTTPError(400, "Advance the replay clock by 1 minute to 24 hours.")
    try:
        when = app.store.advance_replay(ev, minutes)
    except KeyError:
        raise HTTPError(404, "Unknown event.")
    if when is None:
        raise HTTPError(409, "This event runs on the real clock.")
    return json_response(200, {"replay_now": when.isoformat()})


def _import(app: "App", req: Request) -> Response:
    """Import schedule.xml or the CSV template as a new event."""
    from wrongdoor.formats import parse_csv, parse_frab

    fields = _multipart(req)
    if "schedule" not in fields:
        raise HTTPError(400, "Choose a schedule.xml or CSV file.")
    filename, data = fields["schedule"]
    is_xml = (filename or "").lower().endswith(".xml") or data.lstrip()[:1] == b"<"
    rooms = fields.get("rooms", (None, b""))[1] or None
    # A CSV has no time zone: the organizer states the event's UTC offset; default is this laptop's (I9).
    stated = fields.get("utc_offset", (None, b""))[1].decode("utf-8", "replace").strip()
    offset = _parse_offset(stated) if stated else (datetime.now().astimezone().utcoffset() or timedelta())
    res = parse_frab(data) if is_xml else parse_csv(data, rooms, utc_offset=offset)
    if res.schedule is None:
        return json_response(422, _summary_json(res))
    accept_partial = fields.get("accept_partial", (None, b""))[1].strip().lower() in (b"1", b"true", b"yes")
    if res.summary.rejected > 0 and not accept_partial:
        out = _summary_json(res)
        out["error"] = f"{res.summary.rejected} row(s) were rejected. Fix them or accept the partial import."
        out["needs_accept_partial"] = True
        return json_response(422, out)
    schedule = res.schedule
    room_errors: List[Any] = []
    if is_xml and rooms:  # seats for a schedule.xml come from the rooms CSV too
        from wrongdoor.formats.csvtemplate import _rooms
        extra, room_errors = _rooms(rooms)
        merged = dict(schedule.rooms)
        for rid, r in extra.items():
            if rid in merged:
                merged[rid] = replace(merged[rid], seats=r.seats, has_screen=r.has_screen)
        schedule = replace(schedule, rooms=merged)
    name = (fields.get("name", (None, b""))[1].decode("utf-8", "replace").strip() or (filename or "My event"))[:120]
    # Live clock on the event's own day; otherwise a labelled rehearsal clock 30 minutes before the first talk.
    first = min(schedule.sessions.values(), key=lambda x: x.start, default=None)
    days = {x.start.date() for x in schedule.sessions.values()}
    today = datetime.now(first.start.tzinfo).date() if first else None
    if first is None or today in days:
        ev = app.store.create_event("live", schedule, None, name=name)
    else:
        ev = app.store.create_event("rehearsal", schedule, first.start - timedelta(minutes=30), name=name)
    out = _summary_json(res)
    if room_errors:
        out["errors"].extend({"where": e.where, "message": e.message} for e in room_errors)
    out["summary"]["unknown_seat_rooms"] = sorted(r for r, x in schedule.rooms.items() if x.seats is None)
    out["summary"]["utc_offset"] = _offset_text(first.start) if first else None
    out["event_id"] = ev
    return json_response(200, out)


def _reimport(app: "App", req: Request) -> Response:
    """Compare a newer schedule export with what is published."""
    from dataclasses import asdict

    ev = req.params["event"]
    fields = _multipart(req)
    if "schedule" not in fields:
        raise HTTPError(400, "Choose the newer schedule.xml or CSV file.")
    filename, data = fields["schedule"]
    fmt = "frab" if (filename or "").lower().endswith(".xml") or data.lstrip()[:1] == b"<" else "csv"
    confirm = fields.get("confirm", (None, b""))[1].strip() in (b"1", b"true", b"yes")
    try:
        p, summary = publish.preview_reimport(app.store, ev, data, fmt, app.store.event_time(ev), confirm)
    except publish.ReimportRefused as exc:
        return json_response(422, {"error": str(exc), "problems": list(exc.problems)})
    except ValueError as exc:
        raise HTTPError(422, str(exc))
    diff_json = [{"guid": tc.guid, "title": tc.title, "changes": [list(c) for c in tc.changes],
                  "flags": sorted(tc.flags)} for tc in p.diff]
    return json_response(200, {"preview": {"id": p.id, "base_rev": p.base_rev,
                                           "outcome": publish.outcome_to_dict(p.outcome),
                                           "diff": diff_json, "diff_hash": p.diff_hash},
                               "summary": asdict(summary)})


def _rooms_route(app: "App", req: Request) -> Response:
    """Edit seats, labels and screens (seat shortfalls need confirming)."""
    body = req.json()
    edits = body.get("rooms")
    if not isinstance(edits, list) or not all(isinstance(e, dict) for e in edits):
        raise HTTPError(400, "rooms must be a list of objects.")
    return _result(publish.update_rooms(app.store, req.params["event"], edits, bool(body.get("confirm_shortfall")),
                                        "desk"), app)


def _settings_route(app: "App", req: Request) -> Response:
    """Edit the event name, notice minutes and assumed demand."""
    body = req.json()
    res = publish.update_settings(app.store, req.params["event"], body, "desk")
    if res.kind in ("ok", "duplicate") and "public_base_url" in body:
        app.store.set_setting(f"{req.params['event']}:public_base_url", str(body["public_base_url"] or "").strip())
    return _result(res, app)


def _setup_route(app: "App", req: Request) -> Response:
    """Save rooms and settings together in one transaction checked against base_rev."""
    body = req.json()
    rooms = body.get("rooms", [])
    settings = body.get("settings", {})
    if not isinstance(rooms, list) or not all(isinstance(e, dict) for e in rooms):
        raise HTTPError(400, "rooms must be a list of objects.")
    if not isinstance(settings, dict):
        raise HTTPError(400, "settings must be an object.")
    if "base_rev" not in body:
        raise HTTPError(400, "base_rev is required.")
    res = publish.update_event_setup(app.store, req.params["event"], body["base_rev"], rooms, settings,
                                     bool(body.get("confirm_shortfall")), "desk")
    if res.kind == "ok" and "public_base_url" in settings:
        app.store.set_setting(f"{req.params['event']}:public_base_url", str(settings["public_base_url"] or "").strip())
    return _result(res, app)


def _go_live(app: "App", req: Request) -> Response:
    """Create a fresh live event from a rehearsal after exact name confirmation."""
    ev = req.params["event"]
    body = req.json()
    try:
        new_ev = publish.go_live(app.store, ev, body.get("confirm_name", ""), "desk")
    except PermissionError as exc:
        raise HTTPError(409, str(exc))
    except ValueError as exc:
        raise HTTPError(422, str(exc))
    return json_response(200, {"event_id": new_ev, "mode": "live"})
