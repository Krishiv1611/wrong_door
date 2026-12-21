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
import socketserver
import sys
import threading
import traceback
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Deque, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import parse_qs, unquote, urlsplit


from wrongdoor import rules
from wrongdoor.store import Store, UnknownEvent
from wrongdoor.httpbase import (
    CONTENT_TYPES, HTTPError, Request, Response, Route, STATIC_DIR,
    STATIC_FILES, json_response,
)
from wrongdoor.routes_attendee import _door_page, _find, _history_ticket_json, _history_ticket_page, _print_sheet, _talk
from wrongdoor.routes_desk import (
    _check_plan, _clock, _events, _go_live, _hold, _import,
    _preview, _publish, _reimport, _release, _restart, _restart_info, _rooms_route, _settings_route,
    _audit_copy, _setup_route, _state, _tamper_demo,
)
from wrongdoor.routes_public import (
    _door_card, _door_receipt, _health, _page, _page_file, _pair,
    _policy, _vol_screen, _vol_screen_covered, _vol_sheet, _vol_tasks,
)
from wrongdoor.routes_tools import (
    _create_sheet, _desk_screen_covered, _desk_screen_off, _desk_screen_restored, _desk_sheet_event,
    _door_preview, _drill, _drill_alt, _drill_new,
    _export_xml, _invariants, _pairing_code, _report, _start_of_day, _static_site,
    _volunteer_link, _wall, _wall_pause, _wall_resume,
)

MAX_HANDLERS = 64


# ---------------------------------------------------------------- requests and responses


# ---------------------------------------------------------------- routes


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
    Route("POST", "/api/events/{event}/screen-covered", _desk_screen_covered, "operator", False),
    Route("POST", "/api/events/{event}/screen-restored", _desk_screen_restored, "operator", False),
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
    Route("POST", "/api/vol/{event}/screen-covered", _vol_screen_covered, "volunteer", True),
    Route("GET", "/api/doors/{event}/{door}/card", _door_card, "door", True),
    Route("POST", "/api/doors/{event}/{door}/receipt", _door_receipt, "door", True),
    Route("POST", "/api/events/{event}/preview", _preview, "operator", False),
    Route("POST", "/api/events/{event}/publish", _publish, "operator", False),
    Route("POST", "/api/events/{event}/hold", _hold, "operator", False),
    Route("POST", "/api/events/{event}/tamper-demo", _tamper_demo, "operator", False),
    Route("POST", "/api/events/{event}/audit", _audit_copy, "operator", False),
    Route("POST", "/api/restart", _restart, "operator", False),
    Route("GET", "/api/restart", _restart_info, "operator", False),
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
    Route("POST", "/api/drill/alt", _drill_alt, "operator", False),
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


_ROOT_LINK = re.compile(rb'(\s(?:href|src|action)=")/(?!/)')


def normalize_base_path(base_path: str) -> str:
    """'' for the root, else '/a/b' (leading slash, no trailing slash); refuses anything but plain segments."""
    base = "/" + base_path.strip("/") if base_path.strip("/") else ""
    if base and (not re.fullmatch(r"(/[A-Za-z0-9._~-]+)+", base)
                 or any(seg in (".", "..") for seg in base.split("/")[1:])):
        raise ValueError(f"Not a usable path prefix: {base_path!r}")
    return base


class App:
    def __init__(self, store: Store, lan: bool, extra_routes: Sequence[Route] = (), base_path: str = ""):
        self.store = store
        self.lan = lan
        self.base_path = normalize_base_path(base_path)
        self.routes: List[Route] = list(ROUTES) + list(extra_routes)
        self.operator_key = operator_key(store)
        self.allowed_hosts: set = set()
        self.log_lines: Deque[str] = deque(maxlen=2000)
        self.slots = threading.BoundedSemaphore(MAX_HANDLERS)
        self.request_counts: Dict[str, int] = {}
        self._count_lock = threading.Lock()
        self._history_cache: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
        self.on_restart: Optional[Any] = None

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
        if not (self.lan and getattr(self, "lan_ip", None)):
            return None
        return f"http://{self.lan_ip}:{self.port}{self.base_path}/pair"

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
        """Socket side only: refuse an oversized body without reading it, then hand the request to dispatch."""
        raw_path = urlsplit(handler.path).path
        if self.base_path:
            match_path = raw_path[len(self.base_path):] if raw_path.startswith(self.base_path + "/") else ""
        else:
            match_path = raw_path
        route, _ = self.match(method, match_path)
        try:
            length = int(handler.headers.get("Content-Length") or 0)
        except ValueError:
            return json_response(400, {"error": "Bad Content-Length."})
        if handler.headers.get("Host", "") in self.allowed_hosts and length > (route.max_body if route else
                                                                               rules.JSON_CAP):
            _drain(handler.rfile, length)
            handler.close_connection = True
            resp = json_response(413, {"error": "Request too large."})
            resp.headers["Connection"] = "close"
            return resp
        body = handler.rfile.read(length) if length > 0 else b""
        return self.dispatch(method, handler.path, dict(handler.headers.items()), body, handler.client_address[0])

    def dispatch(self, method: str, target: str, headers: Mapping[str, str], body: bytes,
                 client_ip: str) -> Response:
        """Answer one request with no socket: the HTTP server and the in-browser demo both come through here."""
        lower = {k.lower(): v for k, v in headers.items()}
        if lower.get("host", "") not in self.allowed_hosts:
            return Response(421, b"", "text/plain")
        split = urlsplit(target)
        path = split.path
        if self.base_path:
            if not path.startswith(self.base_path + "/"):
                return json_response(404, {"error": "Not found."})
            return self._with_base(self._dispatch_path(method, path[len(self.base_path):], split.query, lower,
                                                       body, client_ip))
        return self._dispatch_path(method, path, split.query, lower, body, client_ip)

    def _with_base(self, resp: Response) -> Response:
        """Under a prefix, root-relative links in HTML pages point inside it (JSON is unchanged)."""
        if not resp.content_type.startswith("text/html") or not resp.body:
            return resp
        body = _ROOT_LINK.sub(lambda m: m.group(1) + self.base_path.encode("ascii") + b"/", resp.body)
        return Response(resp.status, body, resp.content_type, resp.headers)

    def _dispatch_path(self, method: str, path: str, query: str, lower: Dict[str, str], body: bytes,
                       client_ip: str) -> Response:
        route, params_or_methods = self.match(method, path)
        if len(body) > (route.max_body if route else rules.JSON_CAP):
            return json_response(413, {"error": "Request too large."})
        if path.startswith("/static/"):
            return self._static(path) if method == "GET" else json_response(405, {"error": "Method not allowed."})
        if route is None:
            if params_or_methods:
                return json_response(405, {"error": "Method not allowed."})
            return json_response(404, {"error": "Not found."})
        req = Request(method=method, path=path, params=params_or_methods,
                      query={k: v[-1] for k, v in parse_qs(query).items()}, headers=lower, body=body,
                      client_ip=client_ip)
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
        ctype = CONTENT_TYPES.get(Path(name).suffix, "application/octet-stream")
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
        self.wfile.flush()
        if getattr(self.server, "restart_pending", False):
            self.server.restart_pending = False
            threading.Thread(target=self.server.shutdown, daemon=True).start()

    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        self.server.app.handle(self, "GET")

    def do_POST(self) -> None:  # noqa: N802
        self.server.app.handle(self, "POST")

    def do_PUT(self) -> None:  # noqa: N802
        self.server.app.handle(self, "PUT")

    def do_DELETE(self) -> None:  # noqa: N802 - answered 405 in JSON like any other wrong method
        self.server.app.handle(self, "DELETE")

    def do_PATCH(self) -> None:  # noqa: N802
        self.server.app.handle(self, "PATCH")

    def log_message(self, fmt: str, *args: Any) -> None:
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # Default listen backlog of 5 drops/delays bursts when 50 doors poll simultaneously on Windows.
    request_queue_size = 128
    # On Windows, SO_REUSEADDR lets two servers share a port; use exclusive binding instead.
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self) -> None:
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # Skip HTTPServer.server_bind's socket.getfqdn(host): unused, and blocks ~35 s on macOS 15+ runners.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def make_server(store: Store, port: int, lan: bool, extra_routes: Sequence[Route] = (),
                base_path: str = "") -> Server:
    app = App(store, lan, extra_routes, base_path=base_path)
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


def serve(data_dir: Path, port: Optional[int], lan: bool, base_path: str = "",
          supervised: bool = False) -> None:
    store = Store.open(Path(data_dir) / "wrongdoor.db")
    ensure_sandbox(store)
    chosen = resolve_port(store, port)
    try:
        server = make_server(store, chosen, lan, base_path=base_path)
    except OSError:
        print(f"Port {chosen} is in use. Close the other Wrong Door or start with --port <another>.",
              file=sys.stderr)
        raise SystemExit(2)
    server.restart_pending = False
    server.restart_requested = False
    if supervised:
        def _req_restart() -> None:
            server.restart_requested = True
            server.restart_pending = True

        server.app.on_restart = _req_restart
    bound = server.server_address[1]
    remember_port(store, bound)
    print(f"Desk: http://127.0.0.1:{bound}{server.app.base_path}/desk#k={server.app.operator_key}", flush=True)
    if lan:
        print(f"Phones and tablets on this network: {server.app.lan_url() or 'no network address found'}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.", flush=True)
    finally:
        server.server_close()
        store.close()
    if server.restart_requested:
        from wrongdoor.supervisor import RESTART_EXIT

        raise SystemExit(RESTART_EXIT)


_SPLIT_MODULES = ("httpbase", "routes_desk", "routes_tools", "routes_public", "routes_attendee")


def __getattr__(name: str) -> Any:
    """Names that moved out of this module stay reachable as web.<name> (tests and tools use a few)."""
    import importlib

    for module in _SPLIT_MODULES:
        mod = importlib.import_module(f"wrongdoor.{module}")
        if hasattr(mod, name):
            return getattr(mod, name)
    raise AttributeError(f"module 'wrongdoor.web' has no attribute {name!r}")
