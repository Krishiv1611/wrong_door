"""E17, the hostile-judge rehearsal, over HTTP against a real server process. Pass or fail, no narration."""
import tempfile
import unittest
from pathlib import Path

from tests.test_drills import A, B, R01_BODY, Server, event_id, report_all

C, D = "UB5.132", "UA2.220"
GO = "10fe3dac-5ae0-526e-b23a-e5fac70816ee"
SPEGEL = "d7a77218-472c-5728-9fb6-a94cfa31c603"
REV3_BODY = {"closures": [{"room": B, "start": "2025-02-01T10:30:00+01:00", "end": "2025-02-01T11:00:00+01:00"}],
             "reopen": [A]}


def run_e17(data_dir: Path) -> None:
    """Raise AssertionError at the first step that does not hold."""
    srv = Server(data_dir)
    try:
        ev = event_id(srv)
        port = srv.port
        doors = {d["door"]: d for d in srv.call("POST", f"/api/events/{ev}/wall", {}, operator=True)[1]["doors"]}
        others = {k: v for k, v in doors.items() if k != B}
        _, link = srv.call("POST", f"/api/events/{ev}/volunteer-link", {}, operator=True)
        vol = {"X-Volunteer-Token": link["url"].split("token=")[1]}
        report_all(srv, ev, doors)

        def state():
            return srv.call("GET", f"/api/events/{ev}/state", operator=True)[1]

        def door(st, name):
            return next(d for d in st["doors"] if d["door"] == name)

        def publish(body, key):
            pid = srv.call("POST", f"/api/events/{ev}/preview", body, operator=True)[1]["id"]
            status, res = srv.call("POST", f"/api/events/{ev}/publish", {"preview_id": pid, "idem_key": key},
                                   operator=True)
            assert status == 200 and res["kind"] == "ok", res
            return res["revision"]

        # 1-2. Pause B, publish update 2: B owes 2.
        assert publish(R01_BODY, "e17-r2") == 2
        report_all(srv, ev, others)
        st = state()
        assert door(st, B)["screen"] == {"kind": "behind", "last_update": 1, "age_s": door(st, B)["screen"]["age_s"],
                                         "source": "wall"}
        # 3. Print S-B-2-01: printing alone does nothing.
        _, sheet = srv.call("POST", f"/api/events/{ev}/sheets", {"door": B}, operator=True)
        assert sheet["sheet_id"] == "S-UD2.218A-2-01", sheet
        assert door(state(), B)["paper"]["kind"] == "none"
        _, page = srv.call("GET", sheet["url"], operator=True)
        code = page.decode("utf-8").split('class="sheet-code">')[1].split("<")[0]
        # 4. Reopen A and close B in one publish: update 3.
        assert publish(REV3_BODY, "e17-r3") == 3
        report_all(srv, ev, others)
        # 5. The volunteer reports S-B-2-01 posted: stale (amber, never green).
        status, res = srv.call("POST", f"/api/vol/{ev}/sheet", {"sheet_id": sheet["sheet_id"], "action": "posted",
                                                               "code": code, "actor": "Sam", "idem_key": "p"},
                               headers=vol)
        assert (status, res["verdict"]) == (200, "recorded"), res
        st = state()
        assert door(st, B)["paper"]["stale"] == ["S-UD2.218A-2-01"] and not st["closed"], st
        # 6. Reconnect B: it shows update 3 with both directions; A has no Go redirect; not closed.
        q = f"binding={doors[B]['binding']}&token={doors[B]['token']}"
        card = srv.call("GET", f"/api/doors/{ev}/{B}/card?{q}")[1]["card"]
        assert card["door_rev"] == 3 and card["unavailable"], card
        assert {(r["guid"], r["to_room"]) for r in card["redirects"]} == {(GO, A), (SPEGEL, C)}, card
        qa = f"binding={doors[A]['binding']}&token={doors[A]['token']}"
        card_a = srv.call("GET", f"/api/doors/{ev}/{A}/card?{qa}")[1]["card"]
        assert card_a["redirects"] == [] and [x["guid"] for x in card_a["here"]] == [GO], card_a
        report_all(srv, ev, doors)
        st = state()
        assert door(st, B)["screen"]["kind"] == "current" and not st["closed"], st
        # 7. The volunteer removes S-B-2-01: closed (derived).
        srv.call("POST", f"/api/vol/{ev}/sheet", {"sheet_id": sheet["sheet_id"], "action": "removed",
                                                  "code": code, "actor": "Sam", "idem_key": "r"}, headers=vol)
        assert state()["closed"] is True
    finally:
        srv.stop()
    # 8. Kill the server mid-receipt, restart: head 3, sheets intact, live statuses unknown.
    crashing = Server(data_dir, fault="mid_receipt")
    try:
        try:
            report_all(crashing, ev, doors)
        except OSError:
            pass
        assert crashing.died()
    finally:
        crashing.stop()
    again = Server(data_dir)
    try:
        assert again.port == port
        st = again.call("GET", f"/api/events/{ev}/state", operator=True)[1]
        assert st["head"] == 3 and {d["screen"]["kind"] for d in st["doors"]} == {"unknown_since_restart"}, st
        assert door(st, B)["paper"]["posted"] == [], st
        # 9. Doors report again on the same port: closed again.
        report_all(again, ev, doors)
        assert again.call("GET", f"/api/events/{ev}/state", operator=True)[1]["closed"] is True
    finally:
        again.stop()


class E17Http(unittest.TestCase):
    def test_E17_over_http(self):
        from wrongdoor.store import Store, verify_chain

        with tempfile.TemporaryDirectory() as tmp:
            run_e17(Path(tmp) / "data")
            # T01: the whole E17 run, crash included, leaves every event's history chain intact.
            store = Store.open(Path(tmp) / "data" / "wrongdoor.db")
            self.assertEqual([verify_chain(store, e["id"]) for e in store.list_events()], [None, None])


if __name__ == "__main__":
    unittest.main()
