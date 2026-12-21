import io
import re
from contextlib import redirect_stderr
import socket
import sys
import tempfile
import unittest
from pathlib import Path

from tests.webtest import LiveServer
from wrongdoor import rules
from wrongdoor.store import Store
from wrongdoor.web import Route, json_response, remember_port, resolve_port, serve


def _boom(app, req):
    raise RuntimeError("deliberate test failure")


class WebSkeletonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live = LiveServer(extra_routes=[Route("GET", "/api/test/boom", _boom, "public", False)])

    @classmethod
    def tearDownClass(cls):
        cls.live.close()

    def test_health(self):
        status, body = self.live.json("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"ok": True, "version": "0.1.1"})

    def test_foreign_host_421(self):
        status, body, _ = self.live.request("GET", "/api/health", host="evil.example")
        self.assertEqual(status, 421)
        self.assertEqual(body, b"")

    def test_static_allowlist(self):
        status, _, headers = self.live.request("GET", "/static/desk.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", headers["content-type"])
        for path in ("/static/../wrongdoor/store.py", "/static/%2e%2e/x", "/static/%2e%2e%2fstore.py"):
            self.assertEqual(self.live.request("GET", path)[0], 404, path)

    def test_body_cap(self):
        raw = b'{"x": "' + b"a" * (65 * 1024) + b'"}'
        for _ in range(20):  # an early 413 must never abort the client's upload mid-send
            status, _, _ = self.live.request("POST", "/api/health", raw=raw,
                                             headers={"Content-Type": "application/json"})
            self.assertEqual(status, 413)

    def test_handler_error_is_visible(self):
        status, body = self.live.json("GET", "/api/test/boom")
        self.assertEqual(status, 500)
        self.assertEqual(body["error"], "internal")
        self.assertRegex(body["error_id"], r"^[0-9a-f]{8}$")
        self.assertTrue(any(body["error_id"] in line for line in self.live.app.log_lines))
        self.assertEqual(self.live.json("GET", "/api/health")[0], 200)

    def test_unknown_route_404(self):
        self.assertEqual(self.live.json("GET", "/api/nope")[0], 404)

    def test_json_response_helper(self):
        resp = json_response(201, {"a": 1})
        self.assertEqual((resp.status, resp.body), (201, b'{"a":1}'))


class PortTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_port_persisted(self):
        store = Store.open(self.data / "wrongdoor.db")
        first = resolve_port(store, None)
        self.assertEqual(first, rules.DEFAULT_PORT)
        self.assertIsNone(store.get_setting("port"))
        self.assertEqual(resolve_port(store, 0), 0)
        self.assertIsNone(store.get_setting("port"))
        remember_port(store, 0)
        self.assertIsNone(store.get_setting("port"))
        remember_port(store, 9001)
        self.assertEqual(store.get_setting("port"), "9001")
        self.assertEqual(resolve_port(store, None), 9001)
        self.assertEqual(resolve_port(store, 9002), 9002)
        self.assertEqual(store.get_setting("port"), "9001")

    def test_busy_port_exits_2(self):
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            blocker.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        port = blocker.getsockname()[1]
        err = io.StringIO()
        try:
            with redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
                serve(self.data, port, False)
            self.assertEqual(ctx.exception.code, 2)
            self.assertIn(str(port), err.getvalue())
            self.assertIn("--port", err.getvalue())
            store = Store.open(self.data / "wrongdoor.db")
            self.assertIsNone(store.get_setting("port"))
        finally:
            blocker.close()

    def test_operator_key_format_and_persisted(self):
        from wrongdoor.web import operator_key

        store = Store.open(self.data / "wrongdoor.db")
        key = operator_key(store)
        self.assertTrue(re.fullmatch(r"[A-Za-z0-9_-]{32}", key))
        self.assertEqual(operator_key(store), key)

    def test_server_bind_skips_getfqdn(self):
        from unittest.mock import patch
        from wrongdoor.web import make_server

        store = Store.open(self.data / "wrongdoor.db")
        with patch("socket.getfqdn", side_effect=AssertionError("server_bind must not call socket.getfqdn")):
            srv = make_server(store, 0, False)
            try:
                self.assertEqual(srv.server_name, "127.0.0.1")
                self.assertEqual(srv.server_port, srv.server_address[1])
            finally:
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
