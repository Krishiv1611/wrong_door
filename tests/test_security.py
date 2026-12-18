"""Security and input checks: D05 (no secrets in output), D06 (request fuzz), D09 (no outbound connections)."""
import json
import os
import random
import socket
import unittest
from unittest import mock

from tests.webtest import LiveServer
from wrongdoor.fixtures import load_sample
from wrongdoor.store import check_invariants

A = "UD2.120"
BODY = {"closures": [{"room": A, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}],
        "demands": {}}


def flow(live, event):
    """Exercise most routes the way the desk, a door and a volunteer would."""
    hdr = live.operator_headers()
    _, wall = live.json("POST", f"/api/events/{event}/wall", {}, headers=hdr)
    _, prev = live.json("POST", f"/api/events/{event}/preview", BODY, headers=hdr)
    live.json("POST", f"/api/events/{event}/publish", {"preview_id": prev["id"], "idem_key": "k"}, headers=hdr)
    pages = []
    for d in wall["doors"]:
        _, card = live.json("GET", f"/api/doors/{event}/{d['door']}/card?binding={d['binding']}&token={d['token']}")
        pages.append(json.dumps(card))
    _, sheet = live.json("POST", f"/api/events/{event}/sheets", {"door": "UD2.218A"}, headers=hdr)
    _, link = live.json("POST", f"/api/events/{event}/volunteer-link", {}, headers=hdr)
    for path in (sheet["url"], f"/report/{event}"):
        pages.append(live.request("GET", path, headers=hdr)[1].decode("utf-8"))
    for path in ("/find?q=UD2", "/t/d7a77218-472c-5728-9fb6-a94cfa31c603", "/desk", "/sign", "/volunteer"):
        pages.append(live.request("GET", path)[1].decode("utf-8"))
    pages.append(json.dumps(live.json("GET", f"/api/events/{event}/state", headers=hdr)[1]))
    secrets = [live.app.operator_key, link["url"].split("token=")[1]] + [d["token"] for d in wall["doors"]]
    return pages, secrets


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.live = LiveServer()
        sample, now = load_sample()
        self.event = self.live.store.create_event("simulated-incident", sample, now)

    def tearDown(self):
        self.live.close()

    def test_D05_no_secrets_in_pages_or_logs(self):
        pages, secrets = flow(self.live, self.event)
        text = "\n".join(pages) + "\n".join(self.live.app.log_lines)
        self.assertEqual([s for s in secrets if s in text], [])

    def test_D06_request_fuzz(self):
        n = 10_000 if os.environ.get("WRONGDOOR_FULL") == "1" else 300
        rng = random.Random(6)
        ev = self.event
        paths = ["/api/health", f"/api/events/{ev}/preview", f"/api/events/{ev}/publish", f"/api/events/{ev}/state",
                 f"/api/events/{ev}/hold", f"/api/doors/{ev}/UD2.120/card", f"/api/doors/{ev}/UD2.120/receipt",
                 f"/api/vol/{ev}/sheet", f"/api/events/{ev}/sheets", "/find", "/t/x", f"/print/{ev}/S-X-1-01",
                 f"/api/events/{ev}/clock", "/static/../x", "/%00", "/api/events/%ff/state"]
        bodies = [None, {}, {"closures": "x"}, {"closures": [{"room": 1}]}, {"demands": {"x": "y"}},
                  {"preview_id": "nope", "idem_key": 5}, {"advance_minutes": "lots"}, [1, 2], "str", 12,
                  {"closures": [{"room": A, "start": "bad", "end": "worse"}]}, {"door": None}]
        hdr = self.live.operator_headers()
        statuses = {}
        for i in range(n):
            method = rng.choice(["GET", "POST"])
            path = rng.choice(paths) + rng.choice(["", "?q=%3Cscript%3E", "?binding=x&token=y", "?e=nope"])
            body = rng.choice(bodies)
            headers = hdr if rng.random() < 0.7 else {}
            raw = rng.choice([None, b"{not json", b"\xff\xfe"]) if rng.random() < 0.1 else None
            status, _, _ = self.live.request(method, path, None if raw else body, headers=headers, raw=raw)
            statuses[status] = statuses.get(status, 0) + 1
        self.assertNotIn(500, statuses, statuses)
        self.assertEqual(check_invariants(self.live.store, ev), [])

    def test_D09_no_outbound_connections(self):
        seen = []
        real_connect = socket.socket.connect

        def spy(sock, address):
            seen.append(address)
            return real_connect(sock, address)

        with mock.patch.object(socket.socket, "connect", spy):
            flow(self.live, self.event)
        outbound = [a for a in seen if isinstance(a, tuple) and a[0] not in ("127.0.0.1", "::1", "localhost")]
        self.assertTrue(seen, "the spy saw no connections at all")
        self.assertEqual(outbound, [])


if __name__ == "__main__":
    unittest.main()
