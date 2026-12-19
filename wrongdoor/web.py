"""HTTP server: the single route table, access rules, Host allowlist, caps and static files.

``web`` holds no state of its own; everything lives in the store. Write rules
are enforced again at the domain boundary (``publish``, ``delivery``).
"""
from __future__ import annotations

import hmac
import ipaddress
import json
import re
import secrets
import socket
import sys
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Sequence, Tuple
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

import hashlib
from dataclasses import replace
from datetime import date, datetime, timedelta

from wrongdoor import __version__, delivery, drill, publish, rules, site, templates, views
from wrongdoor.templates import esc
from wrongdoor.model import Closure
from wrongdoor.schedule import canonical_json
from wrongdoor.store import Store, UnknownEvent

STATIC_DIR = Path(__file__).with_name("static")
STATIC_FILES: Dict[str, str] = {
    "/static/desk.js": "desk.js",
    "/static/sign.js": "sign.js",
    "/static/styles.css": "styles.css",
    "/static/volunteer.js": "volunteer.js",
    "/static/drill.js": "drill.js",
    "/static/request-key.js": "request-key.js",
    "/static/desk-state.js": "desk-state.js",
    "/static/outcome-words.js": "outcome-words.js",
}
CONTENT_TYPES = {
    ".csv": "text/csv; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
}
AUTH_KINDS = ("operator", "door", "volunteer", "public")
MAX_HANDLERS = 64


# ---------------------------------------------------------------- requests and responses


@dataclass
class Request:
    method: str
    path: str
    params: Dict[str, str]
    query: Dict[str, str]
    headers: Dict[str, str]
    body: bytes
    client_ip: str

    def json(self) -> Any:
        """The body as a JSON object. Anything else is the client's mistake (400), never a crash."""
        if not self.body:
            return {}
        data = json.loads(self.body.decode("utf-8"))
        if not isinstance(data, dict):
            raise HTTPError(400, "The request body must be a JSON object.")
        return data


@dataclass
class Response:
    status: int
    body: bytes = b""
    content_type: str = "application/json"
    headers: Dict[str, str] = field(default_factory=dict)


class HTTPError(Exception):
    """Raise from a handler to answer with a JSON error."""

    def __init__(self, status: int, message: str, **extra: Any):
        super().__init__(message)
        self.status = status
        self.payload = {"error": message, **extra}


def json_response(status: int, payload: Any) -> Response:
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return Response(status, body, "application/json; charset=utf-8")


def html_response(status: int, html_text: str) -> Response:
    return Response(status, html_text.encode("utf-8"), "text/html; charset=utf-8")


def path_url(*parts: str, **query: str) -> str:
    """Build a URL whose path segments and query parameters are properly encoded (C2)."""
    path = "/" + "/".join(quote(p, safe="") for p in parts)
    return f"{path}?{urlencode(query)}" if query else path


# ---------------------------------------------------------------- routes


@dataclass(frozen=True)
class Route:
    method: str
    pattern: str
    handler: Callable[["App", Request], Response]
    auth: str
    lan_ok: bool
    max_body: int = rules.JSON_CAP

    def __post_init__(self) -> None:
        if self.auth not in AUTH_KINDS:
            raise ValueError(f"unknown auth kind {self.auth}")

    @property
    def regex(self) -> "re.Pattern[str]":
        parts = re.split(r"(\{[a-z_]+\})", self.pattern)
        out = "".join(
            f"(?P<{p[1:-1]}>[^/]+)" if p.startswith("{") else re.escape(p) for p in parts)
        return re.compile(f"^{out}$")


def _health(app: "App", req: Request) -> Response:
    """Liveness check: ok and the version."""
    return json_response(200, {"ok": True, "version": __version__})


def _require_door(app: "App", req: Request, binding_id: str, token: str) -> None:
    ev, door = req.params["event"], req.params["door"]
    if not binding_id or not token or not delivery.door_token_ok(app.store, ev, door, binding_id, token):
        raise HTTPError(403, "This sign is not paired with this door.")


def _door_card(app: "App", req: Request) -> Response:
    """The door's current card, recorded as issued to this sign."""
    ev, door = req.params["event"], req.params["door"]
    binding_id = req.query.get("binding", "")
    _require_door(app, req, binding_id, req.query.get("token", ""))
    app.count(f"card:{binding_id}")
    now = app.store.event_time(ev)
    card = views.door_card(app.store.revisions(ev), door, 1, now.date(), now=now)
    fp = views.card_fingerprint(card)
    issued = delivery.issue_card(app.store, ev, door, binding_id, card, fp, time.monotonic(), day=now.date())
    return json_response(200, {
        "card": views.card_to_dict(card), "fingerprint": fp, "door_rev": issued.door_rev, "epoch": issued.epoch,
        "serve_seq": issued.serve_seq, "event_time": now.isoformat(),
    })


def _door_receipt(app: "App", req: Request) -> Response:
    """The sign reports which card it rendered."""
    ev, door = req.params["event"], req.params["door"]
    body = req.json()
    _require_door(app, req, str(body.get("binding", "")), req.headers.get("x-door-token", ""))
    app.count(f"receipt:{body.get('binding')}")
    delivery.accept_receipt(app.store, ev, door, body, time.monotonic())
    return Response(204)


PUBLISH_STATUS = {"ok": 200, "duplicate": 200, "unchanged": 200, "conflict": 409, "expired": 409, "rejected": 422,
                  "not_saved": 503}


def _result(res: "publish.PublishResult", app: Optional["App"] = None) -> Response:
    if res.kind == "not_saved" and app is not None:
        app.log(f"PUBLISH NOT SAVED: {res.reason}")  # never a silent failure (K5)
    return json_response(PUBLISH_STATUS[res.kind], {"kind": res.kind, "revision": res.revision, "reason": res.reason})


def _closures(items: Any) -> List[Closure]:
    if items is None:
        return []
    if not isinstance(items, list):
        raise HTTPError(400, "closures must be a list.")
    out: List[Closure] = []
    try:
        for c in items:
            if not isinstance(c, dict) or not isinstance(c.get("room"), str):
                raise HTTPError(400, "Each closure needs a room, a start and an end.")
            out.append(Closure(c["room"], datetime.fromisoformat(c["start"]), datetime.fromisoformat(c["end"]),
                               str(c.get("reason", ""))))
        return out
    except HTTPError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPError(400, f"Each closure needs a room, a start and an end ({exc}).")


def _changes(items: Any, confirm: Any) -> List["publish.ManualChange"]:
    from wrongdoor.model import Session

    if not isinstance(items, list) or not items:
        raise HTTPError(400, "changes must be a non-empty list.")
    out = []
    for i, c in enumerate(items):
        if not isinstance(c, dict):
            raise HTTPError(400, f"Change {i + 1} must be an object.")
        try:
            new = None
            if c.get("kind") == "add":
                n = c.get("new") or {}
                title = str(n.get("title") or "").strip()
                if not title:
                    raise HTTPError(400, "A new talk needs a title.")
                raw_demand = n.get("demand")
                if raw_demand not in (None, ""):
                    if not isinstance(raw_demand, int) or isinstance(raw_demand, bool) or raw_demand < 1:
                        raise HTTPError(400, "A new talk's demand must be a whole number of at least 1.")
                new = Session(str(n.get("guid") or f"added-{secrets.token_hex(4)}"), title[:300], str(n["room"]),
                              datetime.fromisoformat(n["start"]), datetime.fromisoformat(n["end"]),
                              demand=raw_demand if raw_demand not in (None, "") else None,
                              demand_kind="given" if raw_demand not in (None, "") else None,
                              track=n.get("track") or None)
            out.append(publish.ManualChange(
                str(c.get("kind")), c.get("guid"), c.get("to_room") or None,
                datetime.fromisoformat(c["to_start"]) if c.get("to_start") else None,
                datetime.fromisoformat(c["to_end"]) if c.get("to_end") else None,
                new, c.get("swap_with") or None, bool(confirm)))
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPError(400, f"Change {i + 1} is incomplete or has a bad value ({exc}).")
    return out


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
            if any(c.room == drill.DRILL_A for c in closures) and drill.DRILL_A not in reopen:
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


def _digest(body: Any) -> str:
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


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
        head = app.store.head(ev)
        if any(c.room == drill.DRILL_A for c in head.closures) and not drill.has_step(app.store, ev, "publish"):
            if drill.is_paused(app.store, ev, drill.DRILL_B):
                drill.record(app.store, ev, "pause", f"{drill.DRILL_B} was paused at publish.")
                drill.record(app.store, ev, "publish",
                             f"Update {res.revision} published while {drill.DRILL_B} was paused.")
        if (any(c.room == drill.DRILL_B for c in head.closures)
                and not any(c.room == drill.DRILL_A for c in head.closures)):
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


def _page_file(name: str) -> Callable[["App", Request], Response]:
    def handler(app: "App", req: Request) -> Response:
        """A downloadable template file."""
        return Response(200, (STATIC_DIR / name).read_bytes(), CONTENT_TYPES[Path(name).suffix],
                        {"Content-Disposition": f'attachment; filename="{name}"'})
    return handler


def _page(name: str) -> Callable[["App", Request], Response]:
    def handler(app: "App", req: Request) -> Response:
        """A page of the app."""
        return Response(200, (STATIC_DIR / name).read_bytes(), "text/html; charset=utf-8",
                        {"Cache-Control": "no-store"})
    return handler


SCENARIO_LABELS = {
    "simulated-incident": "Real schedule · simulated incident",
    "historical-real": "Real FOSDEM 2025 history: the 30 January schedule, then the final one. "
                       "Try UD2.208, AW1.121 or K.4.401",
    "teaching": "Teaching sandbox",
    "live": "Live event",
    "rehearsal": "Your schedule · rehearsal clock (advance it by hand)",
}
EVENT_MODES = {
    "rehearsal": "rehearsal",
    "live": "live",
    "simulated-incident": "sandbox",
    "teaching": "sandbox",
    "historical-real": "history",
}


def _offset_text(when: datetime) -> str:
    off = int((when.utcoffset() or timedelta()).total_seconds() // 60)
    return f"{'-' if off < 0 else '+'}{abs(off) // 60:02d}:{abs(off) % 60:02d}"


def _events(app: "App", req: Request) -> Response:
    """List events, newest first."""
    return json_response(200, {"events": [
        {"id": e["id"], "name": e["name"], "kind": e["kind"], "head": e["head"]} for e in app.store.list_events()]})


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
            "screen_off_confirmed": ds.screen_off_confirmed, "display": ds.display, "paper_ok": ds.paper_ok,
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
        "naive_comparison": naive_comparison,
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
        drill.record(app.store, ev, "print", f"Sheet {ticket.sheet_id} printed.")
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


def _pair(app: "App", req: Request) -> Response:
    """A device redeems a pairing code."""
    code = str(req.json().get("code") or "")[:12]
    got = delivery.redeem_pairing_code(app.store, code, req.client_ip, time.time())  # wall clock (A4)
    if got is None:
        raise HTTPError(403, "That code did not work. Codes last two minutes and work once; "
                             "ask the desk for a new one.")
    return json_response(200, {"url": got[0]})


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
    link_line = (f"All talks for this door: {door_url}" if door_url
                 else "Ask at the information desk for other talks.")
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
            f'<div class="sheet-footer">'
            f'<p class="sheet-id">{esc(sheet_id)}</p>'
            f'<p class="sheet-code">{esc(row["check_code"])}</p>'
            f'<p class="link">{esc(link_line)}</p>'
            f'<p class="meta">Update {esc(row["door_rev"])} · Printed {esc(generated)} · '
            f'Remove this sheet when the desk says it is out of date, and at the end of {esc(day_txt)}.</p>'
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


SHEET_MESSAGES = {
    "rejected:code": "That code doesn't match {sheet}; check the sheet in your hand.",
    "rejected:reason_required": "Say why you are recording this without the sheet's code.",
    "rejected:unknown_sheet": "There is no sheet {sheet}. Check the ID printed at the top.",
    "rejected:action": "A sheet can only be posted or removed.",
}


def _sheet_result(app: "App", ev: str, verdict: str, sheet_id: str) -> Response:
    if verdict.startswith("rejected"):
        return json_response(422, {"verdict": verdict, "error": SHEET_MESSAGES[verdict].format(sheet=sheet_id)})
    stale = False
    with app.store.snapshot() as conn:
        row = conn.execute("SELECT sheet_id, door FROM sheets WHERE event_id=? AND sheet_id=? COLLATE NOCASE",
                           (ev, sheet_id.strip())).fetchone()
        if row is not None:
            inc = delivery.incident_state(app.store, ev, time.monotonic(), conn=conn)
            ds = inc.doors.get(row["door"])
            stale = ds is not None and row["sheet_id"] in ds.paper.stale_sheets
    return json_response(200, {"verdict": verdict, "stale": stale})


def _require_volunteer(app: "App", req: Request) -> str:
    ev = req.params["event"]
    if not delivery.volunteer_token_ok(app.store, ev, req.headers.get("x-volunteer-token", "")):
        raise HTTPError(403, "This volunteer link is not valid for this event. Ask the desk for a new one.")
    return ev


def _volunteer_link(app: "App", req: Request) -> Response:
    """A volunteer link with a fresh token."""
    return json_response(200, {"url": delivery.create_volunteer_link(app.store, req.params["event"])})


def _vol_tasks(app: "App", req: Request) -> Response:
    """What volunteers need to do at the doors."""
    ev = _require_volunteer(app, req)
    with app.store.snapshot() as conn:
        incident = delivery.incident_state(app.store, ev, time.monotonic(), conn=conn)
    doors = [{"door": d, "paper": {"posted": list(s.paper.posted_sheets), "stale": list(s.paper.stale_sheets)},
              "screen_needs_cover": s.affected and not s.covered and not s.display}
             for d, s in sorted(incident.doors.items())]
    return json_response(200, {"tasks": list(incident.actions), "doors": doors, "closed": incident.closed})


def _record_drill_sheet(app: "App", ev: str, sheet_id: str, action: str, verdict: str) -> None:
    if verdict != "recorded" or not drill.is_eligible(app.store, ev):
        return
    with app.store.read() as conn:
        row = conn.execute("SELECT sheet_id, door, door_rev FROM sheets WHERE event_id=? AND sheet_id=? COLLATE NOCASE",
                           (ev, sheet_id.strip())).fetchone()
    if row is None or row["door"] != drill.DRILL_B or row["door_rev"] != 2:
        return
    if action == "posted":
        if (drill.is_paused(app.store, ev, drill.DRILL_B)
                and not drill.has_step(app.store, ev, "resume")
                and drill.has_step(app.store, ev, "second_change")):
            drill.record(app.store, ev, "post_old_sheet", f"Old sheet {row['sheet_id']} posted before resume.")
    elif action == "removed":
        if drill.has_step(app.store, ev, "post_old_sheet") and drill.has_step(app.store, ev, "resume"):
            drill.record(app.store, ev, "remove_old_sheet", f"Old sheet {row['sheet_id']} removed.")


def _vol_sheet(app: "App", req: Request) -> Response:
    """A volunteer reports a sheet up or down, with its code."""
    ev = _require_volunteer(app, req)
    body = req.json()
    sheet_id = str(body.get("sheet_id") or "").strip()
    action = str(body.get("action"))
    actor = str(body.get("actor") or "volunteer")[:80]
    verdict = delivery.record_sheet_event(app.store, ev, sheet_id, action, actor,
                                          str(body.get("idem_key") or ""), str(body.get("code") or ""))
    _record_drill_sheet(app, ev, sheet_id, action, verdict)
    return _sheet_result(app, ev, verdict, sheet_id)


def _vol_screen(app: "App", req: Request) -> Response:
    """A volunteer reports a screen covered or switched off."""
    ev = _require_volunteer(app, req)
    body = req.json()
    door = str(body.get("door") or "")
    if door not in app.store.head(ev).snapshot.rooms:
        raise HTTPError(400, f"Unknown room {door!r}.")
    delivery.confirm_screen_off(app.store, ev, door, str(body.get("actor") or "volunteer")[:80])
    return json_response(200, {"ok": True})


def _desk_sheet_event(app: "App", req: Request) -> Response:
    """The desk records a sheet up or down without its code, with a reason."""
    ev, sheet_id, body = req.params["event"], req.params["sheet"], req.json()
    action = str(body.get("action"))
    verdict = delivery.record_sheet_event(app.store, ev, sheet_id, action, "desk",
                                          str(body.get("idem_key") or ""), None, str(body.get("reason") or ""))
    _record_drill_sheet(app, ev, sheet_id, action, verdict)
    return _sheet_result(app, ev, verdict, sheet_id)


def _desk_screen_off(app: "App", req: Request) -> Response:
    """The desk records a screen covered or switched off."""
    ev, body = req.params["event"], req.json()
    door = str(body.get("door") or "")
    if door not in app.store.head(ev).snapshot.rooms:
        raise HTTPError(400, f"Unknown room {door!r}.")
    delivery.confirm_screen_off(app.store, ev, door, "desk")
    return json_response(200, {"ok": True})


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


def _multipart(req: Request) -> Dict[str, Tuple[Optional[str], bytes]]:
    """Parse multipart/form-data with the standard email package (cgi left Python in 3.13)."""
    import email
    import email.policy

    ctype = req.headers.get("content-type", "")
    if not ctype.lower().startswith("multipart/form-data"):
        raise HTTPError(400, "Send the file as multipart/form-data.")
    msg = email.message_from_bytes(b"Content-Type: " + ctype.encode("latin-1") + b"\r\n\r\n" + req.body,
                                   policy=email.policy.HTTP)
    if not msg.is_multipart():
        raise HTTPError(400, "The upload could not be read.")
    fields: Dict[str, Tuple[Optional[str], bytes]] = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if name:
            fields[str(name)] = (part.get_filename(), part.get_payload(decode=True) or b"")
    return fields


def _summary_json(res: Any) -> Dict[str, Any]:
    from dataclasses import asdict

    return {"summary": asdict(res.summary), "errors": [{"where": e.where, "message": e.message} for e in res.errors]}


def _parse_offset(text: str) -> timedelta:
    """'+01:00', '-05:30', 'UTC+1' or '+1' as a UTC offset; anything else is the client's mistake (400)."""
    import re

    m = re.fullmatch(r"(?:UTC)?\s*([+-])(\d{1,2})(?::?(\d{2}))?", text.strip(), re.IGNORECASE)
    if not m or int(m.group(2)) > 14 or int(m.group(3) or 0) > 59:
        raise HTTPError(400, f"UTC offset {text!r} not understood. Use the form +01:00.")
    minutes = int(m.group(2)) * 60 + int(m.group(3) or 0)
    return timedelta(minutes=-minutes if m.group(1) == "-" else minutes)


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
        "eligible": True, "done": prog.done, "next_step": prog.next_step,
        "steps": [{"step": s.step, "key": s.key, "text": s.text, "ok": s.ok, "why": s.why, "at": s.at}
                  for s in prog.steps],
        "health": {"closed": inc.closed, "stale_sheets": stale},
    })


def _drill_new(app: "App", req: Request) -> Response:
    """Start a fresh sandbox exercise event without clearing existing data."""
    ev = drill.new_exercise(app.store)
    return json_response(200, {"event_id": ev})


def _wall_toggle(app: "App", req: Request, paused: bool) -> Response:
    ev, door = req.params["event"], req.params["door"]
    try:
        info = app.store.event(ev)
        head = app.store.head(ev)
    except KeyError:
        raise HTTPError(404, "Unknown event.")
    if info["kind"] not in delivery.WALL_EVENT_KINDS:
        raise HTTPError(409, "Wall tiles only run in rehearsal sandbox events.")
    if door not in head.snapshot.rooms:
        raise HTTPError(404, f"Unknown room {door!r}.")
    drill.set_paused(app.store, ev, door, paused)
    if door == drill.DRILL_B:
        if paused:
            drill.record(app.store, ev, "pause", f"{door} paused.")
        elif drill.has_step(app.store, ev, "second_change"):
            drill.record(app.store, ev, "resume", f"{door} resumed.")
    return json_response(200, {"door": door, "paused": paused})


def _wall_pause(app: "App", req: Request) -> Response:
    """Record a rehearsal wall tile pause."""
    return _wall_toggle(app, req, True)


def _wall_resume(app: "App", req: Request) -> Response:
    """Record a rehearsal wall tile resume."""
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
    """Bind each door to a tile on the local wall in rehearsal events; read-only previews everywhere else."""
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


def _policy(app: "App", req: Request) -> Response:
    """Timing rules shared by the server and every sign client."""
    return json_response(200, {
        "poll_s": rules.POLL_S,
        "hide_after_s": rules.HIDE_AFTER_S,
        "receipt_window_s": rules.RECEIPT_WINDOW_S,
        "no_contact_s": rules.NO_CONTACT_S,
    })


def _history_event_id(app: "App", requested: Optional[str]) -> Optional[str]:
    if requested:
        try:
            app.store.event(requested)
            return requested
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
        return None, None, "No historical event found."
    room = req.query.get("room", "").strip()
    day_s = req.query.get("day", "").strip()
    hhmm = req.query.get("time", "").strip()
    title = req.query.get("title", "").strip()
    if not (room and day_s and hhmm and title):
        return ev, None, None
    try:
        day = date.fromisoformat(day_s)
    except ValueError:
        return ev, None, "Use YYYY-MM-DD for day."
    if not re.fullmatch(r"\d{2}:\d{2}", hhmm):
        return ev, None, "Use HH:MM for time."
    ans = history.old_ticket_answer(app.store, ev, room, day, hhmm, title)
    if ans is None:
        return ev, None, "No matching talk found in that room, day and time."
    return ev, ans, None


def _history_ticket_page(app: "App", req: Request) -> Response:
    """Try an old ticket from FOSDEM 2025's real schedule history."""
    from wrongdoor import history

    ev, ans, err = _history_ticket_lookup(app, req)
    if ans is not None:
        result_html = (
            f'<p class="answer">{esc(ans.answer_line)}</p>'
            f'<p class="note">Old ticket: {esc(ans.title)} · {esc(ans.old_room)} · {esc(ans.old_start[:16])}</p>'
        )
    elif err:
        result_html = f'<p class="answer">{esc(err)}</p>'
    else:
        result_html = ""
    page = templates.render("history_ticket.html", {
        "event_id": esc(ev or ""),
        "room": esc(req.query.get("room", "AW1.121")),
        "day": esc(req.query.get("day", "2025-02-01")),
        "time": esc(req.query.get("time", "14:00")),
        "title": esc(req.query.get("title", "Nextcloud")),
        "result": result_html,
        "source": esc(history.HISTORY_SOURCE),
    })
    return html_response(200, page)


def _history_ticket_json(app: "App", req: Request) -> Response:
    """JSON answer for trying an old FOSDEM 2025 ticket."""
    from dataclasses import asdict

    ev, ans, err = _history_ticket_lookup(app, req)
    if ev is None:
        raise HTTPError(404, err or "No historical event found.")
    if ans is None:
        status = 400 if err and ("YYYY-MM-DD" in err or "HH:MM" in err) else 404
        raise HTTPError(status, err or "No matching talk found.")
    return json_response(200, asdict(ans))


ROUTES: List[Route] = [
    Route("GET", "/api/health", _health, "public", True),
    Route("GET", "/sign", _page("sign.html"), "public", True),
    Route("GET", "/wall", _page("wall.html"), "public", False),
    Route("GET", "/desk", _page("desk.html"), "public", False),
    Route("GET", "/api/events", _events, "operator", False),
    Route("GET", "/api/events/{event}/state", _state, "operator", False),
    Route("POST", "/api/events/{event}/clock", _clock, "operator", False),
    Route("GET", "/find", _find, "public", True),
    Route("GET", "/t/{guid}", _talk, "public", True),
    Route("POST", "/api/events/{event}/sheets", _create_sheet, "operator", False),
    Route("POST", "/api/events/{event}/start-of-day", _start_of_day, "operator", False),
    Route("POST", "/api/events/{event}/static-site", _static_site, "operator", False),
    Route("POST", "/api/events/{event}/pairing-code", _pairing_code, "operator", False),
    Route("GET", "/api/events/{event}/schedule.xml", _export_xml, "operator", False),
    Route("POST", "/api/pair", _pair, "public", True),
    Route("GET", "/pair", _page("pair.html"), "public", True),
    Route("GET", "/print/{event}/{sheet}", _print_sheet, "operator", False),
    Route("POST", "/api/events/{event}/sheets/{sheet}/events", _desk_sheet_event, "operator", False),
    Route("POST", "/api/events/{event}/screen-off", _desk_screen_off, "operator", False),
    Route("GET", "/report/{event}", _report, "operator", False),
    Route("GET", "/api/events/{event}/drill", _drill, "operator", False),
    Route("GET", "/api/events/{event}/invariants", _invariants, "operator", False),
    Route("POST", "/api/events/import", _import, "operator", False, max_body=rules.UPLOAD_CAP + rules.JSON_CAP),
    Route("POST", "/api/events/{event}/rooms", _rooms_route, "operator", False),
    Route("POST", "/api/events/{event}/reimport", _reimport, "operator", False,
          max_body=rules.UPLOAD_CAP + rules.JSON_CAP),
    Route("POST", "/api/events/{event}/settings", _settings_route, "operator", False),
    Route("GET", "/template.csv", _page_file("template.csv"), "public", True),
    Route("GET", "/template-rooms.csv", _page_file("template-rooms.csv"), "public", True),
    Route("POST", "/api/events/{event}/volunteer-link", _volunteer_link, "operator", False),
    Route("GET", "/volunteer", _page("volunteer.html"), "public", True),
    Route("GET", "/api/vol/{event}/tasks", _vol_tasks, "volunteer", True),
    Route("POST", "/api/vol/{event}/sheet", _vol_sheet, "volunteer", True),
    Route("POST", "/api/vol/{event}/screen", _vol_screen, "volunteer", True),
    Route("GET", "/api/doors/{event}/{door}/card", _door_card, "door", True),
    Route("POST", "/api/doors/{event}/{door}/receipt", _door_receipt, "door", True),
    Route("POST", "/api/events/{event}/preview", _preview, "operator", False),
    Route("POST", "/api/events/{event}/publish", _publish, "operator", False),
    Route("POST", "/api/events/{event}/hold", _hold, "operator", False),
    Route("POST", "/api/events/{event}/tamper-demo", _tamper_demo, "operator", False),
    Route("POST", "/api/events/{event}/check-plan", _check_plan, "operator", False),
    Route("POST", "/api/events/{event}/release", _release, "operator", False),
    Route("POST", "/api/events/{event}/wall", _wall, "operator", False),
    Route("GET", "/api/doors/{event}/{door}/preview", _door_preview, "operator", False),
    Route("GET", "/api/policy", _policy, "public", True),
    Route("PUT", "/api/events/{event}/setup", _setup_route, "operator", False),
    Route("POST", "/api/events/{event}/go-live", _go_live, "operator", False),
    Route("GET", "/door/{event}/{door}", _door_page, "public", True),
    Route("GET", "/history/ticket", _history_ticket_page, "public", True),
    Route("GET", "/api/history/ticket", _history_ticket_json, "public", True),
    Route("POST", "/api/events/{event}/wall/{door}/pause", _wall_pause, "operator", False),
    Route("POST", "/api/events/{event}/wall/{door}/resume", _wall_resume, "operator", False),
    Route("POST", "/api/drill/new", _drill_new, "operator", False),
]


# ---------------------------------------------------------------- the application


def operator_key(store: Store) -> str:
    """The desk's operator key: 32 URL-safe characters, kept across restarts."""
    key = store.get_setting("operator_key")
    if key is None:
        key = secrets.token_urlsafe(24)
        store.set_setting("operator_key", key)
    return key


def resolve_port(store: Store, requested: Optional[int]) -> int:
    """The requested port (0 allowed), else the saved one, else the default. Saves nothing."""
    if requested is not None:
        return requested
    saved = store.get_setting("port")
    return int(saved) if saved else rules.DEFAULT_PORT


def remember_port(store: Store, port: int) -> None:
    """Record the actually bound port after bind succeeds; never record 0."""
    if port > 0:
        store.set_setting("port", str(port))


def _is_loopback(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip.split("%")[0]).is_loopback
    except ValueError:
        return False


class App:
    def __init__(self, store: Store, lan: bool, extra_routes: Sequence[Route] = ()):
        self.store = store
        self.lan = lan
        self.routes: List[Route] = list(ROUTES) + list(extra_routes)
        self.operator_key = operator_key(store)
        self.allowed_hosts: set = set()
        self.log_lines: Deque[str] = deque(maxlen=2000)
        self.slots = threading.BoundedSemaphore(MAX_HANDLERS)
        self.request_counts: Dict[str, int] = {}
        self._count_lock = threading.Lock()
        self._history_cache: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}

    def history_summary(self, ev: str, revs: Sequence[Any]) -> List[Dict[str, Any]]:
        """History summary cached per (event_id, head revision number)."""
        key = (ev, revs[-1].number)
        cached = self._history_cache.get(key)
        if cached is not None:
            return cached
        summary = [{"update": r.number, "reason": r.reason, "actor": r.actor, "at": r.published_at} for r in revs]
        if len(self._history_cache) > 64:
            self._history_cache.clear()
        self._history_cache[key] = summary
        return summary

    def lan_url(self) -> Optional[str]:
        return f"http://{self.lan_ip}:{self.port}/pair" if self.lan and getattr(self, "lan_ip", None) else None

    def set_port(self, port: int, lan_ip: Optional[str] = None) -> None:
        self.lan_ip = lan_ip
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        if self.lan and lan_ip:
            hosts.add(f"{lan_ip}:{port}")
        self.allowed_hosts = hosts
        self.port = port

    def log(self, line: str) -> None:
        self.log_lines.append(line)
        print(line, file=sys.stderr, flush=True)

    def count(self, key: str) -> None:
        with self._count_lock:
            self.request_counts[key] = self.request_counts.get(key, 0) + 1

    # ------------------------------------------------------------ dispatch

    def match(self, method: str, path: str):
        allowed_methods = []
        for route in self.routes:
            m = route.regex.match(path)
            if m:
                if route.method == method:
                    return route, {k: unquote(v) for k, v in m.groupdict().items()}
                allowed_methods.append(route.method)
        return None, allowed_methods

    def check_auth(self, route: Route, req: Request) -> None:
        if not route.lan_ok and not _is_loopback(req.client_ip):
            raise HTTPError(403, "This page is only available on the desk computer.")
        if route.auth == "operator":
            if not _is_loopback(req.client_ip):
                raise HTTPError(403, "This page is only available on the desk computer.")
            given = req.headers.get("x-operator-key", "")
            if not hmac.compare_digest(given.encode("utf-8"), self.operator_key.encode("utf-8")):
                raise HTTPError(
                    403, "Missing or wrong desk key. Open the desk from the link printed at start.")
            origin = req.headers.get("origin")
            if origin is not None and urlsplit(origin).netloc not in self.allowed_hosts:
                raise HTTPError(403, "Requests from other sites are refused.")

    def handle(self, handler: "Handler", method: str) -> None:
        if not self.slots.acquire(timeout=5):
            handler.send(Response(503, b'{"error":"busy"}'))
            return
        try:
            handler.send(self._dispatch(handler, method))
        finally:
            self.slots.release()

    def _dispatch(self, handler: "Handler", method: str) -> Response:
        host = handler.headers.get("Host", "")
        if host not in self.allowed_hosts:
            return Response(421, b"", "text/plain")
        split = urlsplit(handler.path)
        path = split.path
        route, params_or_methods = self.match(method, path)
        try:
            length = int(handler.headers.get("Content-Length") or 0)
        except ValueError:
            return json_response(400, {"error": "Bad Content-Length."})
        cap = route.max_body if route else rules.JSON_CAP
        if length > cap:
            _drain(handler.rfile, length)
            handler.close_connection = True
            resp = json_response(413, {"error": "Request too large."})
            resp.headers["Connection"] = "close"
            return resp
        body = handler.rfile.read(length) if length > 0 else b""
        if path.startswith("/static/"):
            return self._static(path) if method == "GET" else json_response(405, {"error": "Method not allowed."})
        if route is None:
            if params_or_methods:
                return json_response(405, {"error": "Method not allowed."})
            return json_response(404, {"error": "Not found."})
        req = Request(
            method=method, path=path, params=params_or_methods,
            query={k: v[-1] for k, v in parse_qs(split.query).items()},
            headers={k.lower(): v for k, v in handler.headers.items()},
            body=body, client_ip=handler.client_address[0])
        try:
            self.check_auth(route, req)
            return route.handler(self, req)
        except HTTPError as exc:
            return json_response(exc.status, exc.payload)
        except UnknownEvent:
            return json_response(404, {"error": "Unknown event."})
        except (json.JSONDecodeError, UnicodeDecodeError):
            return json_response(400, {"error": "The request body is not valid UTF-8 JSON."})
        except Exception as exc:  # noqa: BLE001 - every failure must be visible, never fatal
            return self._internal(exc)

    def _internal(self, exc: BaseException) -> Response:
        error_id = secrets.token_hex(4)
        self.log(f"ERROR {error_id}: {exc!r}\n" + traceback.format_exc())
        return json_response(500, {"error": "internal", "error_id": error_id})

    def _static(self, path: str) -> Response:
        name = STATIC_FILES.get(path)
        if name is None:
            return json_response(404, {"error": "Not found."})
        file = STATIC_DIR / name
        ctype = CONTENT_TYPES.get(file.suffix, "application/octet-stream")
        return Response(200, file.read_bytes(), ctype, {"Cache-Control": "no-store"})


DRAIN_LIMIT = 64 * 1024  # never read megabytes from an unauthenticated client (A3)


def _drain(rfile: Any, length: int) -> None:
    """Read and discard an oversized body (bounded) so the client sees the 413 instead of a reset."""
    remaining = min(length, DRAIN_LIMIT)
    try:
        sock = getattr(rfile, "raw", None)
        sock = getattr(sock, "_sock", None)
        if sock is not None:
            sock.settimeout(1.0)  # a client that sends nothing more cannot hold the thread
        while remaining > 0:
            chunk = rfile.read(min(1 << 16, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
    except OSError:
        pass


class Handler(BaseHTTPRequestHandler):
    server_version = "WrongDoor"
    sys_version = ""
    timeout = rules.SOCKET_TIMEOUT_S

    def send(self, resp: Response) -> None:
        self.send_response(resp.status)
        if resp.body or resp.status not in (204, 421):
            self.send_header("Content-Type", resp.content_type)
        self.send_header("Content-Length", str(len(resp.body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in resp.headers.items():
            self.send_header(k, v)
        self.end_headers()
        if resp.body and self.command != "HEAD":
            self.wfile.write(resp.body)

    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        self.server.app.handle(self, "GET")

    def do_POST(self) -> None:  # noqa: N802
        self.server.app.handle(self, "POST")

    def do_PUT(self) -> None:  # noqa: N802
        self.server.app.handle(self, "PUT")

    def log_message(self, fmt: str, *args: Any) -> None:
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, SO_REUSEADDR lets two servers share a port; use exclusive binding instead.
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self) -> None:
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(store: Store, port: int, lan: bool, extra_routes: Sequence[Route] = ()) -> Server:
    app = App(store, lan, extra_routes)
    bind_host = "0.0.0.0" if lan else "127.0.0.1"
    server = Server((bind_host, port), Handler)
    server.app = app
    app.set_port(server.server_address[1], lan_ip=_lan_ip() if lan else None)
    return server


def _lan_ip() -> Optional[str]:
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))  # TEST-NET address: no packet is sent for UDP connect
        return probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()


def ensure_sandbox(store: Store) -> Optional[str]:
    """On a first start, create the FOSDEM sandbox so the desk opens on something real."""
    if store.list_events():
        return None
    from wrongdoor.fixtures import load_sample

    from wrongdoor.history import create_history_event

    with store.faults_suppressed():
        create_history_event(store)  # Scenario H: FOSDEM's real 30 Jan → final changes, for the old-ticket probe
        sample, now = load_sample()
        return store.create_event("simulated-incident", sample, now, name="FOSDEM 2025 (real schedule)")


def serve(data_dir: Path, port: Optional[int], lan: bool) -> None:
    store = Store.open(Path(data_dir) / "wrongdoor.db")
    ensure_sandbox(store)
    chosen = resolve_port(store, port)
    try:
        server = make_server(store, chosen, lan)
    except OSError:
        print(f"Port {chosen} is in use. Close the other Wrong Door or start with --port <another>.",
              file=sys.stderr)
        raise SystemExit(2)
    bound = server.server_address[1]
    remember_port(store, bound)
    print(f"Desk: http://127.0.0.1:{bound}/desk#k={server.app.operator_key}", flush=True)
    if lan:
        print(f"Phones and tablets on this network: {server.app.lan_url() or 'no network address found'}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.", flush=True)
    finally:
        server.server_close()
