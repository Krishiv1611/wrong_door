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

    def _run_fuzz(self, live, ev, n):
        rng = random.Random(6)
        paths = ["/api/health", f"/api/events/{ev}/preview", f"/api/events/{ev}/publish", f"/api/events/{ev}/state",
                 f"/api/events/{ev}/hold", f"/api/doors/{ev}/UD2.120/card", f"/api/doors/{ev}/UD2.120/receipt",
                 f"/api/vol/{ev}/sheet", f"/api/events/{ev}/sheets", "/find", "/t/x", f"/print/{ev}/S-X-1-01",
                 f"/api/events/{ev}/clock", "/static/../x", "/%00", "/api/events/%ff/state"]
        bodies = [None, {}, {"closures": "x"}, {"closures": [{"room": 1}]}, {"demands": {"x": "y"}},
                  {"preview_id": "nope", "idem_key": 5}, {"advance_minutes": "lots"}, [1, 2], "str", 12,
                  {"closures": [{"room": A, "start": "bad", "end": "worse"}]}, {"door": None}]
        hdr = live.operator_headers()
        statuses = {}
        for i in range(n):
            method = rng.choice(["GET", "POST"])
            path = rng.choice(paths) + rng.choice(["", "?q=%3Cscript%3E", "?binding=x&token=y", "?e=nope"])
            body = rng.choice(bodies)
            headers = hdr if rng.random() < 0.7 else {}
            raw = rng.choice([None, b"{not json", b"\xff\xfe"]) if rng.random() < 0.1 else None
            try:
                status, _, _ = live.request(method, path, None if raw else body, headers=headers, raw=raw, timeout=10)
            except OSError as exc:
                self.fail(f"fuzz request {i} ({method} {path}) failed: {exc!r}")
            statuses[status] = statuses.get(status, 0) + 1
        self.assertNotIn(500, statuses, statuses)
        self.assertEqual(check_invariants(live.store, ev), [])

    def test_D06_request_fuzz(self):
        n = 10_000 if os.environ.get("WRONGDOOR_FULL") == "1" else 300
        self._run_fuzz(self.live, self.event, n)

    def test_fuzz_after_load_is_stable(self):
        from wrongdoor.verify import _load_check
        sample, now = load_sample()
        for round_idx in range(3):
            load_res = _load_check(5.0)
            self.assertEqual(load_res.details["errors"], 0, f"round {round_idx}: {load_res.first_failure}")
            live = LiveServer()
            try:
                ev = live.store.create_event("simulated-incident", sample, now)
                self._run_fuzz(live, ev, 1_000)
            finally:
                live.close()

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


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.live = LiveServer()
        sample, now = load_sample()
        self.event = self.live.store.create_event("simulated-incident", sample, now)
        self.hdr = self.live.operator_headers()

    def tearDown(self):
        self.live.close()

    def code(self, role="door", door="UD2.218A", mono=None):
        from wrongdoor import delivery
        return delivery.create_pairing_code(self.live.store, self.event, role, door if role == "door" else None, mono)

    def test_D07_bruteforce(self):
        from wrongdoor import delivery
        real = self.code(mono=1000.0)
        wrong = "000000" if real != "000000" else "111111"
        results = [delivery.redeem_pairing_code(self.live.store, wrong, "10.0.0.5", 1000.0 + i) for i in range(5)]
        self.assertEqual(results, [None] * 5)
        # A sixth try from the same client within the minute is throttled, even with the right code.
        self.assertIsNone(delivery.redeem_pairing_code(self.live.store, real, "10.0.0.5", 1010.0))
        # After a minute the client may try again; the right code still works (5 failures < 10).
        self.assertIsNotNone(delivery.redeem_pairing_code(self.live.store, real, "10.0.0.5", 1070.0))
        # Single use.
        self.assertIsNone(delivery.redeem_pairing_code(self.live.store, real, "10.0.0.6", 1071.0))

    def test_D10_spread_over_clients(self):
        from wrongdoor import delivery
        real = self.code(mono=2000.0)
        wrong = "000000" if real != "000000" else "111111"
        for i, ip in enumerate(["10.0.0.1"] * 4 + ["10.0.0.2"] * 3 + ["10.0.0.3"] * 3):
            self.assertIsNone(delivery.redeem_pairing_code(self.live.store, wrong, ip, 2000.0 + i))
        self.assertIsNone(delivery.redeem_pairing_code(self.live.store, real, "10.0.0.9", 2011.0))

    def test_code_expires(self):
        from wrongdoor import delivery
        real = self.code()
        self.assertIsNone(delivery.redeem_pairing_code(self.live.store, real, "10.0.0.7", 10 ** 9))

    def test_lan_operator_refused(self):
        from wrongdoor.web import HTTPError, Request
        app = self.live.app
        path = f"/api/events/{self.event}/pairing-code"
        route, _ = app.match("POST", path)
        lan = Request("POST", path, {"event": self.event}, {}, {"x-operator-key": app.operator_key}, b"",
                      "192.168.1.20")
        with self.assertRaises(HTTPError) as ctx:
            app.check_auth(route, lan)
        self.assertEqual(ctx.exception.status, 403)
        pair_route, _ = app.match("POST", "/api/pair")
        app.check_auth(pair_route, Request("POST", "/api/pair", {}, {}, {}, b"", "192.168.1.20"))  # allowed

    def test_pair_then_card(self):
        status, made = self.live.json("POST", f"/api/events/{self.event}/pairing-code",
                                      {"role": "door", "door": "UD2.218A"}, headers=self.hdr)
        self.assertEqual(status, 200)
        self.assertRegex(made["code"], r"^\d{6}$")
        status, paired = self.live.json("POST", "/api/pair", {"code": made["code"]})
        self.assertEqual(status, 200, paired)
        frag = dict(p.split("=", 1) for p in paired["url"].split("#", 1)[1].split("&"))
        self.assertEqual((frag["event"], frag["door"]), (self.event, "UD2.218A"))
        status, card = self.live.json("GET", f"/api/doors/{self.event}/UD2.218A/card?binding={frag['binding']}"
                                             f"&token={frag['token']}")
        self.assertEqual((status, card["card"]["door"]), (200, "UD2.218A"))
        self.assertEqual(self.live.json("POST", "/api/pair", {"code": made["code"]})[0], 403)
        status, vol = self.live.json("POST", f"/api/events/{self.event}/pairing-code", {"role": "volunteer"},
                                     headers=self.hdr)
        status, paired = self.live.json("POST", "/api/pair", {"code": vol["code"]})
        self.assertTrue(paired["url"].startswith("/volunteer#event="))
        self.assertEqual(self.live.request("GET", "/pair")[0], 200)
