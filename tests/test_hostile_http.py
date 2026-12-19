"""A6: no route ever answers 500, whatever a client sends (plan task A6; it guards, so it also proves it can fail)."""
import itertools
import json
import re
import unittest
from unittest import mock

from tests.webtest import LiveServer
from wrongdoor.web import ROUTES, ensure_sandbox

BODIES = [
    b"", b"[]", b'"str"', b"null", b"123", b"{", b"\xff\xfe", json.dumps({"a": [1, 2]}).encode(),
    json.dumps({"closures": [{"room": "UD2.120", "start": "2025-02-01T10:00:00",
                              "end": "2025-02-01T11:00:00"}]}).encode(),
    json.dumps({k: v for k, v in zip(
        ["closures", "demands", "reopen", "changes", "guid", "idem_key", "preview_id", "day", "rooms", "settings",
         "door", "sheet_id", "action", "code", "advance_minutes", "moves", "utc_offset"],
        ["x", [], 5, {}, 5, [], {}, 5, "x", [], [], 5, 5, 5, "x", "x", 5])}).encode(),
    json.dumps({"changes": [{"kind": "retime", "guid": "x", "to_start": "nope"}]}).encode(),
    json.dumps({"restore_rev": "abc"}).encode(), json.dumps({"restore_rev": True}).encode(),
]
QUERIES = ["", "?e=%ff&q=%00&binding=x&token=x&day=abc"]


def sweep(live, ev, routes=ROUTES):
    """Every route x hostile body x query x with/without the operator key; returns the requests that got a 500."""
    bad = []
    for route, auth in itertools.product(routes, (True, False)):
        path = route.pattern.replace("{event}", ev).replace("{door}", "UD2.120")
        path = re.sub(r"\{[^}]+\}", "x", path)
        headers = {"Content-Type": "application/json", **(live.operator_headers() if auth else {})}
        for body, query in itertools.product(BODIES if route.method != "GET" else [b""], QUERIES):
            try:
                status = live.request(route.method, path + query, raw=body, headers=headers)[0]
            except OSError as exc:
                status = f"connection {type(exc).__name__}"
            if status == 500 or isinstance(status, str):
                bad.append((route.method, route.pattern, body[:30], query, status))
    return bad


class HostileHttpTests(unittest.TestCase):
    def setUp(self):
        self.live = LiveServer()
        self.ev = ensure_sandbox(self.live.store)

    def tearDown(self):
        self.live.close()

    def test_no_route_ever_returns_500(self):
        self.assertEqual(sweep(self.live, self.ev), [])

    def test_the_sweep_would_catch_a_500(self):
        # Break what /state depends on; the sweep must report it (proves the test can fail).
        with mock.patch("wrongdoor.delivery.incident_state", side_effect=TypeError("boom")):
            bad = sweep(self.live, self.ev, [r for r in ROUTES if r.pattern == "/api/events/{event}/state"])
        self.assertTrue(any(p == "/api/events/{event}/state" for _, p, _, _, _ in bad))


if __name__ == "__main__":
    unittest.main()
