"""Routes for devices at the venue: door signs (cards and receipts), pairing, volunteers, and the
pages they load. Authorized by door or volunteer tokens, never the operator key.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, TYPE_CHECKING

from wrongdoor import __version__, delivery, drill, rules, sheets, views
from wrongdoor.httpbase import (
    CONTENT_TYPES, HTTPError, Request, Response, STATIC_DIR, _parse_expected_version, _require_door,
    _require_volunteer, _sheet_result, json_response,
)

if TYPE_CHECKING:  # annotation only; web.py imports this module
    from wrongdoor.web import App


def _health(app: "App", req: Request) -> Response:
    """Liveness check: ok and the version."""
    return json_response(200, {"ok": True, "version": __version__})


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
        "more_url": f"/door/{ev}/{door}",
    })


def _door_receipt(app: "App", req: Request) -> Response:
    """The sign reports which card it rendered; returns the actual server verdict."""
    ev, door = req.params["event"], req.params["door"]
    body = req.json()
    _require_door(app, req, str(body.get("binding", "")), req.headers.get("x-door-token", ""))
    app.count(f"receipt:{body.get('binding')}")
    mono = time.monotonic()
    verdict = delivery.accept_receipt(app.store, ev, door, body, mono)
    if verdict == "counted":
        drill.on_counted_receipt(app.store, ev, door, mono)
    return json_response(200, {"verdict": verdict, "door_rev": body.get("door_rev"), "epoch": body.get("epoch")})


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


def _pair(app: "App", req: Request) -> Response:
    """A device redeems a pairing code."""
    code = str(req.json().get("code") or "")[:12]
    got = delivery.redeem_pairing_code(app.store, code, req.client_ip, time.time())  # wall clock (A4)
    if got is None:
        raise HTTPError(403, "That code did not work. Codes last two minutes and work once; "
                             "ask the desk for a new one.")
    return json_response(200, {"url": got[0]})


def _vol_tasks(app: "App", req: Request) -> Response:
    """What volunteers need to do at the doors, plus current sheet observation versions."""
    ev = _require_volunteer(app, req)
    with app.store.snapshot() as conn:
        incident = delivery.incident_state(app.store, ev, time.monotonic(), conn=conn)
        versions = delivery.sheet_versions(app.store, ev, conn=conn)
        cover_seqs = sheets.screen_cover_seqs(app.store, ev, conn=conn)
    doors = [{"door": d, "paper": {"posted": list(s.paper.posted_sheets), "stale": list(s.paper.stale_sheets)},
              "screen_needs_cover": s.affected and not s.covered and not s.display}
             for d, s in sorted(incident.doors.items())]
    return json_response(200, {"tasks": list(incident.actions), "doors": doors, "closed": incident.closed,
                               "sheet_versions": versions, "screen_seqs": cover_seqs})


def _record_drill_sheet(app: "App", ev: str, sheet_id: str, action: str, verdict: str) -> None:
    if verdict != "recorded" or not drill.is_eligible(app.store, ev):
        return
    with app.store.read() as conn:
        row = conn.execute("SELECT sheet_id, door, door_rev FROM sheets WHERE event_id=? AND sheet_id=? COLLATE NOCASE",
                           (ev, sheet_id.strip())).fetchone()
    if row is None or row["door"] != drill.DRILL_B:
        return
    expected_pub = drill.get_meta(app.store, ev, "publish_rev")
    if row["door_rev"] != (int(expected_pub) if expected_pub else 2):
        return
    if action == "posted":
        if (drill.is_paused(app.store, ev, drill.DRILL_B)
                and drill.get_meta(app.store, ev, "resume_requested") != "1"
                and not drill.has_step(app.store, ev, "resume")
                and drill.has_step(app.store, ev, "second_change")):
            drill.set_meta(app.store, ev, "posted_sheet", row["sheet_id"])
            drill.record(app.store, ev, "post_old_sheet", f"Old sheet {row['sheet_id']} posted before resume.")
    elif action == "removed":
        posted_id = drill.get_meta(app.store, ev, "posted_sheet")
        if (drill.has_step(app.store, ev, "post_old_sheet")
                and (posted_id is None or posted_id == row["sheet_id"])):
            drill.record(app.store, ev, "remove_old_sheet", f"Old sheet {row['sheet_id']} removed.")
            drill.maybe_complete(app.store, ev)


def _vol_sheet(app: "App", req: Request) -> Response:
    """A volunteer reports a sheet up or down, with its code and observed version."""
    ev = _require_volunteer(app, req)
    body = req.json()
    sheet_id = str(body.get("sheet_id") or "").strip()
    action = str(body.get("action"))
    actor = str(body.get("actor") or "volunteer")[:80]
    exp_ver = _parse_expected_version(body.get("expected_version"))
    verdict = delivery.record_sheet_event(app.store, ev, sheet_id, action, actor,
                                          str(body.get("idem_key") or ""), str(body.get("code") or ""),
                                          expected_version=exp_ver)
    _record_drill_sheet(app, ev, sheet_id, action, verdict)
    return _sheet_result(app, ev, verdict, sheet_id, action)


def _vol_screen(app: "App", req: Request) -> Response:
    """A volunteer reports a screen switched off."""
    ev = _require_volunteer(app, req)
    body = req.json()
    door = str(body.get("door") or "")
    if door not in app.store.head(ev).snapshot.rooms:
        raise HTTPError(400, f"Unknown room {door!r}.")
    delivery.confirm_screen_off(app.store, ev, door, str(body.get("actor") or "volunteer")[:80])
    return json_response(200, {"ok": True})


def _vol_screen_covered(app: "App", req: Request) -> Response:
    """A volunteer reports a screen physically covered (persists until operator confirms restoration)."""
    ev = _require_volunteer(app, req)
    body = req.json()
    door = str(body.get("door") or "")
    if door not in app.store.head(ev).snapshot.rooms:
        raise HTTPError(400, f"Unknown room {door!r}.")
    exp_seq = _parse_expected_version(body.get("expected_seq"))
    verdict = delivery.confirm_screen_covered(app.store, ev, door, str(body.get("actor") or "volunteer")[:80],
                                              expected_seq=exp_seq)
    if verdict == "rejected:stale_screen":
        return json_response(409, {"ok": False, "verdict": verdict,
                                   "error": "This screen changed since you loaded tasks. Check the screen again."})
    return json_response(200, {"ok": True, "verdict": verdict})


def _policy(app: "App", req: Request) -> Response:
    """Timing rules shared by the server and every sign client."""
    return json_response(200, {
        "poll_s": rules.POLL_S,
        "hide_after_s": rules.HIDE_AFTER_S,
        "receipt_window_s": rules.RECEIPT_WINDOW_S,
        "no_contact_s": rules.NO_CONTACT_S,
    })
