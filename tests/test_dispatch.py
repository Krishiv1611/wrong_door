"""J1 groundwork: App.dispatch answers a request with no socket, exactly as the HTTP server does.

The in-browser demo (or a hosted sandbox) calls dispatch directly; this test pins it to the real server."""
import unittest

from tests.webtest import LiveServer
from wrongdoor.web import ensure_sandbox


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.live = LiveServer()
        self.ev = ensure_sandbox(self.live.store)
        self.key = self.live.operator_headers()

    def tearDown(self):
        self.live.close()

    def both(self, method, target, headers=None, body=b""):
        host = {"Host": f"127.0.0.1:{self.live.port}"}
        status, raw, _ = self.live.request(method, target, raw=body, headers={**host, **(headers or {})})
        resp = self.live.app.dispatch(method, target, {**host, **(headers or {})}, body, "127.0.0.1")
        return (status, raw), (resp.status, resp.body)

    def test_dispatch_matches_http(self):
        json_hdr = {**self.key, "Content-Type": "application/json"}
        cases = [("GET", "/api/health", None, b""), ("GET", "/desk", None, b""),
                 ("GET", "/static/styles.css", None, b""), ("GET", "/static/nope.js", None, b""),
                 ("GET", "/nowhere", None, b""), ("DELETE", "/api/health", None, b""),
                 ("GET", "/api/events", None, b""), ("GET", "/api/policy", None, b""),
                 ("GET", f"/find?e={self.ev}&q=Go", None, b""), ("GET", "/t/nope?e=nope", None, b""),
                 ("POST", f"/api/events/{self.ev}/preview", json_hdr, b"{"),
                 ("POST", f"/api/events/{self.ev}/preview", json_hdr, b"[]"),
                 ("GET", f"/api/doors/{self.ev}/UD2.218A/card?binding=x&token=y", None, b"")]
        for method, target, headers, body in cases:
            with self.subTest(method=method, target=target):
                http, direct = self.both(method, target, headers, body)
                self.assertEqual(http, direct)

    def test_dispatch_status_only_for_state(self):
        http, direct = self.both("GET", f"/api/events/{self.ev}/state", self.key)
        self.assertEqual((http[0], direct[0]), (200, 200))

    def test_dispatch_refuses_a_foreign_host_and_an_oversized_body(self):
        resp = self.live.app.dispatch("GET", "/api/health", {"Host": "evil.example"}, b"", "127.0.0.1")
        self.assertEqual(resp.status, 421)
        big = b"x" * (70 * 1024)
        resp = self.live.app.dispatch("POST", "/api/pair", {"Host": f"127.0.0.1:{self.live.port}"}, big, "127.0.0.1")
        self.assertEqual(resp.status, 413)


if __name__ == "__main__":
    unittest.main()
