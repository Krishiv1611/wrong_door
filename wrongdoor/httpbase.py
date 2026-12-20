"""The HTTP building blocks every route uses: requests, responses, errors, the route table entry, and
input parsing shared by several routes. No route handlers live here.
"""
from __future__ import annotations

from importlib import resources
import hashlib
import json
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, TYPE_CHECKING, Tuple
from urllib.parse import quote, urlencode

from wrongdoor import delivery, publish, rules
from wrongdoor.model import Closure
from wrongdoor.schedule import canonical_json

if TYPE_CHECKING:  # annotation only; web.py imports this module
    from wrongdoor.web import App


STATIC_DIR = resources.files("wrongdoor") / "static"  # works from a folder or from inside wrongdoor.pyz


STATIC_FILES: Dict[str, str] = {
    "/static/base.js": "base.js",
    "/static/desk.js": "desk.js",
    "/static/desk-api.js": "desk-api.js",
    "/static/desk-incident.js": "desk-incident.js",
    "/static/desk-plan.js": "desk-plan.js",
    "/static/desk-sheets.js": "desk-sheets.js",
    "/static/desk-tools.js": "desk-tools.js",
    "/static/sign.js": "sign.js",
    "/static/sign-render.js": "sign-render.js",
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


def _require_door(app: "App", req: Request, binding_id: str, token: str) -> None:
    ev, door = req.params["event"], req.params["door"]
    if not binding_id or not token or not delivery.door_token_ok(app.store, ev, door, binding_id, token):
        raise HTTPError(403, "This sign is not paired with this door.")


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


def _digest(body: Any) -> str:
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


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


SHEET_MESSAGES = {
    "rejected:code": "That code doesn't match {sheet}; check the sheet in your hand.",
    "rejected:reason_required": "Say why you are recording this without the sheet's code.",
    "rejected:unknown_sheet": "There is no sheet {sheet}. Check the ID printed at the top.",
    "rejected:action": "A sheet can only be posted or removed.",
    "rejected:stale_version": "This sheet was reported up again. Check the door before confirming removal.",
    "rejected:idem_conflict": "That retry key was already used for a different action on {sheet}.",
}


def _parse_expected_version(raw: Any) -> Optional[int]:
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        raise HTTPError(400, "expected_version must be a whole number of at least 0.")
    return raw


def _sheet_result(app: "App", ev: str, verdict: str, sheet_id: str, action: str = "") -> Response:
    stale = False
    version = 0
    current_action: Optional[str] = None
    with app.store.snapshot() as conn:
        row = conn.execute("SELECT sheet_id, door FROM sheets WHERE event_id=? AND sheet_id=? COLLATE NOCASE",
                           (ev, sheet_id.strip())).fetchone()
        if row is not None:
            sid = row["sheet_id"]
            version = delivery.sheet_versions(app.store, ev, conn=conn).get(sid, 0)
            last = conn.execute(
                "SELECT action FROM sheet_events WHERE event_id=? AND sheet_id=? AND verdict='recorded' "
                "ORDER BY chain_seq DESC LIMIT 1", (ev, sid)).fetchone()
            current_action = last["action"] if last else None
            inc = delivery.incident_state(app.store, ev, time.monotonic(), conn=conn)
            ds = inc.doors.get(row["door"])
            stale = ds is not None and sid in ds.paper.stale_sheets
    if verdict in ("rejected:stale_version", "rejected:idem_conflict"):
        msg = SHEET_MESSAGES[verdict].format(sheet=sheet_id)
        if verdict == "rejected:stale_version" and action == "posted":
            msg = "This sheet changed while you were reporting it. Refresh and check the door before reporting again."
        return json_response(409, {"verdict": verdict, "sheet_id": row["sheet_id"] if row else sheet_id,
                                   "error": msg, "version": version,
                                   "current_action": current_action, "stale": stale,
                                   "reconcile_needed": action == "posted" and verdict == "rejected:stale_version"})
    if verdict.startswith("rejected"):
        return json_response(422, {"verdict": verdict, "sheet_id": row["sheet_id"] if row else sheet_id,
                                   "error": SHEET_MESSAGES[verdict].format(sheet=sheet_id),
                                   "version": version, "current_action": current_action})
    return json_response(200, {"verdict": verdict, "sheet_id": row["sheet_id"] if row else sheet_id,
                               "stale": stale, "version": version, "current_action": current_action})


def _require_volunteer(app: "App", req: Request) -> str:
    ev = req.params["event"]
    if not delivery.volunteer_token_ok(app.store, ev, req.headers.get("x-volunteer-token", "")):
        raise HTTPError(403, "This volunteer link is not valid for this event. Ask the desk for a new one.")
    return ev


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
