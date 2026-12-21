"""E17 and the lost-contact banner in a real browser (dev and CI only).

Run: WRONGDOOR_E2E=1 python -m unittest discover -s tests/e2e -t . -v
(needs requirements-dev.txt and `python -m playwright install chromium`)
"""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.test_drills import Server  # noqa: E402

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # pragma: no cover - the e2e job installs it
    expect = sync_playwright = None

B = "UD2.218A"


@unittest.skipIf(sync_playwright is None or os.environ.get("WRONGDOOR_E2E") != "1",
                 "optional: browser tests run with WRONGDOOR_E2E=1 and playwright installed")
class BrowserE17(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        # WRONGDOOR_BROWSER=firefox or webkit runs the same tests in another engine (CI runs all three).
        cls.browser = getattr(cls.pw, os.environ.get("WRONGDOOR_BROWSER", "chromium")).launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.servers = []
        self.context = self.browser.new_context(viewport={"width": 1400, "height": 1000})
        self.page = self.context.new_page()

    def tearDown(self):
        self.context.close()
        for s in self.servers:
            s.stop()
        self.tmp.cleanup()

    def start(self, **kw):
        srv = Server(self.data, **kw)
        self.servers.append(srv)
        return srv

    def row(self, door):
        return self.page.locator("#doors tr", has=self.page.locator("th", has_text=door))

    def sign(self, door):
        return self.page.frame_locator("#wall-frame").frame_locator(f'iframe[title="Sign for {door}"]')

    def tile_button(self, door):
        return self.page.frame_locator("#wall-frame").locator(".wall-tile", has_text=door).get_by_role("button")

    def open_tools(self):
        tools = self.page.locator("#tools")
        if tools.count() and not tools.evaluate("el => el.open"):
            self.page.locator("#tools > summary").click()

    def open_wall(self):
        self.open_tools()
        btn = self.page.locator("#wall-open")
        if btn.count():
            btn.click()

    def test_e17(self):
        from tests.e2e.incident_assertions import IncidentRecord

        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        # 1-2. Pause B, then preview and publish the R01 repair (update 2).
        self.tile_button(B).click()
        expect(self.tile_button(B)).to_have_text("Resume")
        self.parity = IncidentRecord(page)
        page.locator("#try-go").click()
        expect(page.locator("#preview-kind")).to_have_text("Fewest moves (proven)")
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_have_text("Published as update 2.")
        expect(self.row(B)).to_contain_text("Screen hasn't updated (last: update 1)", timeout=10000)
        self.parity.checkpoint()
        # 3. Print S-B-2-01; read its check code from the print view.
        with page.expect_popup() as pop:
            self.row(B).get_by_role("button", name="Print sheet").click()
        sheet = pop.value
        sheet_id = sheet.locator(".sheet-id").inner_text()
        code = sheet.locator(".sheet-code").inner_text()
        self.assertEqual(sheet_id, "S-UD2.218A-2-01")
        self.parity.printed(sheet)
        self.assertRegex(code, r"^[2-9A-HJKMNP-Z]{4}$")
        # 4. Reopen A and close B in one publish (update 3).
        page.locator("#lose-open").click()
        page.locator("#lose-room").select_option(B)
        page.locator("#reopen input[value='UD2.120']").check()
        page.get_by_role("button", name="Preview the fix").click()
        expect(page.locator("#preview-moves")).to_contain_text("UD2.218A → UD2.120")
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_have_text("Published as update 3.")
        # 5. The volunteer reports S-B-2-01 posted, using the code: the desk shows it amber, never green.
        with page.expect_popup() as vpop:
            page.locator("#volunteer").click()
        vol = vpop.value
        vol.locator("#actor").fill("Sam")
        vol.locator("#sheet-id").fill(sheet_id)
        vol.locator("#code").fill(code.lower())
        vol.get_by_role("button", name="I put it up").click()
        expect(vol.locator("#sheet-result")).to_have_text("Recorded · this sheet is old · take it down")
        expect(self.row(B)).to_contain_text("OLD SHEET STILL UP · S-UD2.218A-2-01 · remove it", timeout=10000)
        expect(page.locator("#incident")).to_have_text("Not done yet")
        self.parity.checkpoint()
        self.parity.retry_stale_preview()
        # 6. Resume B: it shows update 3 with both directions; the incident is still not closed.
        self.tile_button(B).click()
        sign = self.sign(B)
        expect(sign.locator("#unavailable")).to_contain_text("THIS ROOM IS UNAVAILABLE 10:30–11:00", timeout=10000)
        expect(sign.locator("#directions")).to_contain_text("Looking for The state of Go? Go to UD2.120 · 10:30")
        expect(sign.locator("#directions")).to_contain_text("Spegel? Go to UB5.132 · 10:30")
        expect(sign.locator("#meta")).to_contain_text("Update 3")
        expect(self.row(B)).to_contain_text("Up to date", timeout=10000)
        expect(page.locator("#incident")).to_have_text("Not done yet")
        expect(self.sign("UD2.120").locator("#directions")).not_to_contain_text("The state of Go")
        self.parity.checkpoint()
        # 7. The volunteer removes the sheet: closed, derived.
        vol.locator("#code").fill(code)
        vol.get_by_role("button", name="I took it down").click()
        expect(page.locator("#incident")).to_have_text("All doors done", timeout=10000)
        self.parity.checkpoint()
        self.parity.assert_expected(self)
        expect(page.locator("#drill-title")).to_contain_text("done", timeout=10000)
        expect(page.locator("#drill-steps li.todo")).to_have_count(0)
        # 8-9. Kill the server mid-receipt; restart on the same port; doors report again; closed again.
        srv.stop()
        expect(page.locator("#lost")).to_be_visible(timeout=10000)
        again = self.start()
        self.assertEqual(again.port, srv.port)
        expect(page.locator("#lost")).to_be_hidden(timeout=10000)
        expect(page.locator("#restart-banner")).to_contain_text("Restarted at", timeout=10000)
        expect(page.locator("#incident")).to_have_text("All doors done", timeout=15000)
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        expect(page.locator("#drill-title")).to_contain_text("done", timeout=10000)

    def test_E22_lost_contact_banner(self):
        srv = self.start()
        self.page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        srv.stop()
        banner = self.page.locator("#lost")
        # Two 2 s health polls; Windows Firefox takes ~2 s per refused loopback SYN (9.1 s observed).
        expect(banner).to_be_visible(timeout=12000)
        expect(banner).to_contain_text("Lost contact with Wrong Door")
        expect(banner).to_contain_text("python -m wrongdoor")
        self.start()
        expect(banner).to_be_hidden(timeout=5000)
        self.assertTrue(re.search(r"/desk$", self.page.url))  # no reload: the key fragment was removed once

    def test_manual_swap_in_browser(self):
        """L3 manual change: swap Spegel and Iceberg from the desk's editor; both doors explain it."""
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        page.locator("#change-open").click()
        page.locator("#change-kind").select_option("swap")
        page.locator("#change-talk").select_option("d7a77218-472c-5728-9fb6-a94cfa31c603")   # Spegel
        page.locator("#change-other").select_option("d1bd257c-0076-58ea-9e50-3037060c32f8")  # Iceberg
        page.get_by_role("button", name="Preview the change").click()
        expect(page.locator("#preview-kind")).to_have_text("Ready to publish")
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_have_text("Published as update 2.")
        expect(self.sign(B).locator("#directions")).to_contain_text("Spegel? Go to UB5.132", timeout=10000)
        expect(self.sign("UB5.132").locator("#directions")).to_contain_text("Iceberg", timeout=10000)

    def test_hold_override_release_in_browser(self):
        """I6: a talk inside the notice window is a person's call: move anyway with a reason, or hold, then release."""
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        for minute in range(21, 27):  # 10:26: The state of Go (10:30) is now inside the 5-minute notice rule
            page.locator("#advance").click()
            expect(page.locator("#clock")).to_have_text(f"REPLAY 10:{minute}", timeout=10000)
        page.locator("#try-go").click()
        expect(page.locator("#preview-kind")).to_have_text("Needs your decision")
        expect(page.locator("#decision-talks")).to_contain_text("The state of Go")
        expect(page.locator("#publish")).to_be_hidden()
        page.locator("#override-reason").fill("speaker agreed at the door")
        page.get_by_role("button", name="Preview again, ignoring the notice rule").click()
        expect(page.locator("#preview-kind")).to_have_text("Fewest moves (proven)")
        page.locator("#try-go").click()
        expect(page.locator("#preview-kind")).to_have_text("Needs your decision")
        go_item = page.locator("#decision-talks li", has_text="The state of Go")
        with page.expect_response(lambda r: r.url.endswith("/preview") and r.request.method == "POST"):
            go_item.get_by_role("button", name="Put on hold").click()
        expect(page.locator("#held")).to_be_visible()
        # Wait for the automatic re-preview to finish rendering, then confirm the hold message was not wiped.
        expect(page.locator("#publish")).to_be_visible(timeout=5000)
        expect(page.locator("#publish-result")).to_contain_text("On hold · update 2")
        expect(self.sign("UD2.120").locator("#now")).to_contain_text("on hold", timeout=10000)
        page.locator("#held-talks").get_by_role("button", name="Release").click()
        expect(page.locator("#publish-result")).to_contain_text("Released · update 3")
        expect(page.locator("#held")).to_be_hidden(timeout=10000)

    def test_import_template_in_browser(self):
        """L3 use-my-schedule: the downloadable template and rooms file import cleanly from the desk."""
        root = Path(__file__).resolve().parents[2] / "wrongdoor" / "static"
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        page.locator("#import-open").click()
        page.locator("#import-name").fill("Campus Fest")
        page.locator("#import-file").set_input_files(str(root / "template.csv"))
        page.locator("#import-rooms").set_input_files(str(root / "template-rooms.csv"))
        page.get_by_role("button", name="Import").click()
        expect(page.locator("#import-summary")).to_contain_text("Rows read 2 = imported 2 + rejected 0 + blank 0")
        expect(page.locator("#event-name")).to_have_text("Campus Fest", timeout=10000)
        expect(page.locator("#scenario")).to_contain_text("rehearsal")
        expect(self.row("Main hall")).to_contain_text("Opening keynote", timeout=10000)

    def test_sign_classify_matches_python(self):
        """sign.js mirrors views.classify on the R01 and R12 cards at several event times."""
        import json
        from datetime import date, datetime, timedelta, timezone

        from tests.test_views import r01_revs, revs_of, moved, close, A as RA, B as RB
        from wrongdoor.views import card_to_dict, classify, door_card

        base, rev2, revs = r01_revs()
        rev3 = moved(rev2, **{"10fe3dac-5ae0-526e-b23a-e5fac70816ee": RA})
        r12 = revs_of((base, []), (rev2, [close(RA)]), (rev3, [close(RB)]))
        srv = self.start()
        self.page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/sign")
        tz = timezone(timedelta(hours=1))
        for revisions in (revs, r12):
            for door in (RA, RB, "UB5.132", "UA2.220"):
                card = door_card(revisions, door, 1, date(2025, 2, 1))
                for hhmm in ("10:20", "10:30", "10:45", "11:00", "11:30"):
                    t = datetime(2025, 2, 1, int(hhmm[:2]), int(hhmm[3:]), tzinfo=tz)
                    now_on, nxt = classify(card, t)
                    want = [now_on.guid if now_on else None, nxt.guid if nxt else None]
                    got = self.page.evaluate(
                        """async ([card, ms]) => {
                            const m = await import("./static/sign.js");
                            const [a, b] = m.classify(card, ms);
                            return [a ? a.guid : null, b ? b.guid : null];
                        }""", [json.loads(json.dumps(card_to_dict(card))), t.timestamp() * 1000])
                    self.assertEqual(got, want, f"{door} at {hhmm}")

    def test_hidden_tab_return_hides_directions_until_fresh(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        page.locator("#try-go").click()
        page.locator("#publish").click()
        sign = self.sign(B)
        expect(sign.locator("#directions")).to_contain_text("Go to UB5.132", timeout=10000)
        srv.stop()  # no fresh card can arrive now
        frame = next(f for f in page.frames if "door=UD2.218A" in f.url)
        frame.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(sign.locator("#stale")).to_be_visible(timeout=3000)
        expect(sign.locator("#directions")).to_have_text("")
        self.start()
        expect(sign.locator("#stale")).to_be_hidden(timeout=10000)
        expect(sign.locator("#directions")).to_contain_text("Go to UB5.132")

    def test_volunteer_over_plain_http(self):
        from datetime import datetime, timedelta, timezone
        from wrongdoor import delivery
        from wrongdoor.model import Room, Schedule, Session
        from wrongdoor.store import Store

        srv = self.start()
        store = Store.open(self.data / "wrongdoor.db")
        tz = timezone(timedelta(hours=1))
        rooms = {"A+B": Room("A+B", "Room A+B", 100), "R&D": Room("R&D", "Room R&D", 100)}
        sessions = {
            "t1": Session("t1", "Talk 1", "A+B", datetime(2025, 2, 1, 10, 0, tzinfo=tz),
                          datetime(2025, 2, 1, 10, 30, tzinfo=tz)),
        }
        ev = store.create_event("rehearsal", Schedule(rooms, sessions),
                                datetime(2025, 2, 1, 9, 30, tzinfo=tz), name="HTTP Test")
        ticket = delivery.create_sheet(store, ev, "A+B", 1, 0.0)
        # The server issues codes: a code dies with the process that made it (A4), so ask the server for one.
        code_pair = srv.call("POST", f"/api/events/{ev}/pairing-code", {"role": "volunteer"}, operator=True)[1]["code"]
        origin = f"http://127.0.0.1:{srv.port}"

        def proxy(route):
            req = route.request
            url = req.url.replace("http://venue.test", origin, 1)
            headers = {k: v for k, v in req.headers.items() if k.lower() not in ("host", "origin")}
            headers["host"] = f"127.0.0.1:{srv.port}"
            if "origin" in req.headers:
                headers["origin"] = origin
            try:
                resp = route.fetch(url=url, headers=headers)
                route.fulfill(response=resp)
            except Exception:
                return

        page = self.page
        page.route("http://venue.test/**", proxy)
        page.goto(f"http://venue.test{srv.base}/pair")
        self.assertFalse(page.evaluate("window.isSecureContext"))
        page.locator("#code").fill(code_pair)
        page.get_by_role("button", name="Pair").click()
        expect(page.locator("#status")).to_contain_text("All doors done.", timeout=10000)
        # Wrong code keeps fields
        page.locator("#actor").fill("Sam")
        page.locator("#sheet-id").fill(ticket.sheet_id)
        page.locator("#code").fill("ZZZZ")
        page.get_by_role("button", name="I put it up").click()
        expect(page.locator("#sheet-result")).to_contain_text("doesn't match", timeout=10000)
        self.assertEqual(page.locator("#sheet-id").input_value(), ticket.sheet_id)
        # Abort the first POST response, then retry with the same intent -> exactly one sheet event
        aborted = [False]

        def abort_once(route):
            if route.request.method == "POST" and "/sheet" in route.request.url and not aborted[0]:
                aborted[0] = True
                route.abort("failed")
                return
            proxy(route)

        page.unroute("http://venue.test/**")
        page.route("http://venue.test/**", abort_once)
        page.locator("#code").fill(ticket.check_code)
        page.get_by_role("button", name="I put it up").click()
        expect(page.locator("#sheet-result")).to_contain_text("Not confirmed", timeout=10000)
        self.assertEqual(page.locator("#code").input_value(), ticket.check_code)
        page.locator("#sheet-retry").click()
        expect(page.locator("#sheet-result")).to_contain_text("Recorded", timeout=10000)
        # Remove works
        page.locator("#code").fill(ticket.check_code)
        page.get_by_role("button", name="I took it down").click()
        expect(page.locator("#sheet-result")).to_contain_text("Recorded. Thank you.", timeout=10000)
        with store.read() as conn:
            recorded = [r["action"] for r in conn.execute(
                "SELECT action FROM sheet_events WHERE event_id=? AND sheet_id=? AND verdict='recorded' "
                "ORDER BY chain_seq", (ev, ticket.sheet_id)).fetchall()]
        self.assertEqual(recorded, ["posted", "removed"])
        # Posting an old sheet says so directly (derived from server state)
        from wrongdoor import publish as pub
        old_ticket = delivery.create_sheet(store, ev, "A+B", 1, 0.0)
        prev = pub.preview_manual(store, ev, [pub.ManualChange("move", "t1", "R&D", None, None, None, None)],
                                  datetime(2025, 2, 1, 9, 30, tzinfo=tz))
        pub.publish(store, ev, prev.id, "move-t1", "d-move", "desk", datetime(2025, 2, 1, 9, 30, tzinfo=tz))
        page.locator("#sheet-id").fill(old_ticket.sheet_id)
        page.locator("#code").fill(old_ticket.check_code)
        page.get_by_role("button", name="I put it up").click()
        expect(page.locator("#sheet-result")).to_have_text("Recorded · this sheet is old · take it down", timeout=10000)
        page.locator("#code").fill(old_ticket.check_code)
        page.get_by_role("button", name="I took it down").click()
        expect(page.locator("#sheet-result")).to_have_text("Recorded. Thank you.", timeout=10000)
        # R&D door option present
        expect(page.locator("#screen-door")).to_contain_text("R&D")
        page.unroute_all(behavior="ignoreErrors")

    def test_edit_after_preview_hides_publish(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        page.locator("#try-demand").fill("340")
        page.locator("#try-go").click()
        expect(page.locator("#preview-kind")).to_have_text("Fewest moves (proven)")
        expect(page.locator("#publish")).to_be_visible()
        page.locator("#try-demand").fill("364")
        expect(page.locator("#publish")).to_be_hidden()

    def test_late_preview_is_dropped(self):
        import threading

        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        gate = threading.Event()
        first = [True]

        def delay_first(route):
            if route.request.method == "POST" and first[0]:
                first[0] = False
                resp = route.fetch()
                gate.wait(timeout=5)
                try:
                    route.fulfill(response=resp)
                except Exception:
                    return
                return
            if route.request.method == "POST":
                route.fulfill(status=422, content_type="application/json",
                              body='{"error":"Second preview failed"}')
                return
            route.continue_()

        page.route("**/api/events/*/preview", delay_first)
        page.locator("#try-demand").fill("340")
        page.locator("#try-go").click()
        page.wait_for_timeout(150)
        page.locator("#try-demand").fill("364")
        page.locator("#try-go").click()
        expect(page.locator("#preview-kind")).to_contain_text("Second preview failed", timeout=5000)
        gate.set()
        page.wait_for_timeout(300)
        expect(page.locator("#preview-kind")).to_contain_text("Second preview failed")
        expect(page.locator("#publish")).to_be_hidden()
        page.unroute_all(behavior="ignoreErrors")

    def test_override_keeps_364(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        for minute in range(21, 27):
            page.locator("#advance").click()
            expect(page.locator("#clock")).to_have_text(f"REPLAY 10:{minute}", timeout=10000)
        page.locator("#try-demand").fill("364")
        page.locator("#try-go").click()
        expect(page.locator("#preview-kind")).to_have_text("Needs your decision")
        page.locator("#override-reason").fill("speaker agreed at the door")
        page.get_by_role("button", name="Preview again, ignoring the notice rule").click()
        expect(page.locator("#preview-kind")).to_have_text("Impossible (proven)", timeout=5000)

    def test_switch_event_mid_poll(self):
        import threading

        srv = self.start()
        ev1 = srv.call("GET", "/api/events", operator=True)[1]["events"][0]["id"]
        ev2 = srv.call("GET", "/api/events", operator=True)[1]["events"][1]["id"]
        ev2_name = srv.call("GET", "/api/events", operator=True)[1]["events"][1]["name"]
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}&event={ev1}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        gate = threading.Event()
        held = [False]

        def delay_ev1(route):
            if f"/events/{ev1}/state" in route.request.url and not held[0]:
                held[0] = True
                resp = route.fetch()
                gate.wait(timeout=5)
                try:
                    route.fulfill(response=resp)
                except Exception:
                    return
                return
            route.continue_()

        page.route("**/api/events/*/state", delay_ev1)
        page.wait_for_timeout(2200)
        page.locator("#event-switch").select_option(ev2)
        expect(page.locator("#event-name")).to_have_text(ev2_name, timeout=10000)
        gate.set()
        page.wait_for_timeout(400)
        expect(page.locator("#event-name")).to_have_text(ev2_name)
        page.unroute_all(behavior="ignoreErrors")

    def test_import_selects_new_event(self):
        root = Path(__file__).resolve().parents[2] / "wrongdoor" / "static"
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        page.locator("#import-open").click()
        page.locator("#import-name").fill("Campus Fest")
        page.locator("#import-file").set_input_files(str(root / "template.csv"))
        page.locator("#import-rooms").set_input_files(str(root / "template-rooms.csv"))
        page.get_by_role("button", name="Import").click()
        expect(page.locator("#event-name")).to_have_text("Campus Fest", timeout=10000)
        events = srv.call("GET", "/api/events", operator=True)[1]["events"]
        ev_id = next(e["id"] for e in events if e["name"] == "Campus Fest")
        expect(page.locator("#event-switch")).to_have_value(ev_id, timeout=5000)  # waits: heading can lead

    def test_publish_retry_after_lost_response(self):
        crashing = self.start(fault="after_commit_before_response")
        page = self.page
        page.goto(f"http://127.0.0.1:{crashing.port}{crashing.base}/desk#k={crashing.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        page.locator("#try-demand").fill("340")
        page.locator("#try-go").click()
        expect(page.locator("#publish")).to_be_visible()
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_contain_text("Not confirmed", timeout=10000)
        self.assertTrue(crashing.died())
        again = self.start()
        self.assertEqual(again.port, crashing.port)
        expect(page.locator("#lost")).to_be_hidden(timeout=10000)
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_contain_text("update 2", timeout=10000)
        ev = again.call("GET", "/api/events", operator=True)[1]["events"][0]["id"]
        state = again.call("GET", f"/api/events/{ev}/state", operator=True)[1]
        self.assertEqual(state["head"], 2)

    def test_desk_forgets_an_event_that_is_gone(self):
        """A remembered event that no longer exists (fresh database, live demo reset) falls back to the first."""
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}&event=ev_gone")
        expect(page.locator("#doors tr")).to_have_count(4, timeout=15000)
        self.assertNotEqual(page.evaluate("sessionStorage.getItem('wd-event')"), "ev_gone")

    def test_popup_blocked_shows_link(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        page.evaluate("window.open = () => null;")
        self.row(B).get_by_role("button", name="Print sheet").click()
        link = page.locator("#preview a, #publish-result a, #links a").first
        expect(link).to_be_visible(timeout=5000)
        expect(link).to_have_attribute("href", re.compile(r"^(blob:|/print/)"))

    def test_old_response_never_repaints(self):
        from wrongdoor import delivery
        srv = self.start()
        ev = srv.call("GET", "/api/events", operator=True)[1]["events"][0]["id"]
        store = __import__("wrongdoor.store", fromlist=["Store"]).Store.open(self.data / "wrongdoor.db")
        binding, token = delivery.bind_door(store, ev, B)
        page = self.page
        page.add_init_script("""
            window.__cardCalls = 0;
            const origFetch = window.fetch.bind(window);
            window.fetch = async (url, opts) => {
              if (String(url).includes("/card?")) {
                window.__cardCalls += 1;
                const n = window.__cardCalls;
                if (n === 1) {
                  await new Promise((r) => { window.__releaseFirst = r; });
                  return new Response(JSON.stringify({
                    card: { door: "UD2.218A", door_label: "UD2.218A", door_rev: 1, unavailable: [],
                            here: [{ guid: "g1", title: "OLD TALK", start: "2025-02-01T10:30:00+01:00",
                                     end: "2025-02-01T11:00:00+01:00", status: "scheduled", is_new: false,
                                     previously: null }],
                            grouped: [], redirects: [], more_count: 0 },
                    epoch: "e1", serve_seq: 1, door_rev: 1, fingerprint: "f1",
                    event_time: "2025-02-01T10:35:00+01:00",
                  }), { status: 200, headers: { "Content-Type": "application/json" } });
                }
                if (n >= 3) {
                  await new Promise(() => {});
                }
                return new Response(JSON.stringify({
                  card: { door: "UD2.218A", door_label: "UD2.218A", door_rev: 2, unavailable: [],
                          here: [{ guid: "g2", title: "NEW TALK", start: "2025-02-01T10:30:00+01:00",
                                   end: "2025-02-01T11:00:00+01:00", status: "scheduled", is_new: false,
                                   previously: null }],
                          grouped: [], redirects: [], more_count: 0 },
                  epoch: "e1", serve_seq: 2, door_rev: 2, fingerprint: "f2",
                  event_time: "2025-02-01T10:35:00+01:00",
                }), { status: 200, headers: { "Content-Type": "application/json" } });
              }
              if (String(url).includes("/receipt")) { return new Response(null, { status: 204 }); }
              return origFetch(url, opts);
            };
        """)
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/sign#event={ev}&door={B}&binding={binding}&token={token}")
        expect(page.locator("#now")).to_contain_text("NEW TALK", timeout=10000)
        page.evaluate("window.__releaseFirst && window.__releaseFirst()")
        page.wait_for_timeout(1200)
        expect(page.locator("#now")).to_contain_text("NEW TALK")
        expect(page.locator("#meta")).to_contain_text("Update 2")

    def test_first_connect_failure_is_shown(self):
        from wrongdoor import delivery
        srv = self.start()
        ev = srv.call("GET", "/api/events", operator=True)[1]["events"][0]["id"]
        store = __import__("wrongdoor.store", fromlist=["Store"]).Store.open(self.data / "wrongdoor.db")
        binding, token = delivery.bind_door(store, ev, B)
        page = self.page
        page.route("**/card?*", lambda r: r.abort("failed"))
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/sign#event={ev}&door={B}&binding={binding}&token={token}")
        expect(page.locator("#stale")).to_contain_text("Can't reach the desk", timeout=5000)
        page.unroute_all(behavior="ignoreErrors")

    def test_stale_hides_now_next_too(self):
        from wrongdoor import delivery
        srv = self.start()
        ev = srv.call("GET", "/api/events", operator=True)[1]["events"][0]["id"]
        store = __import__("wrongdoor.store", fromlist=["Store"]).Store.open(self.data / "wrongdoor.db")
        binding, token = delivery.bind_door(store, ev, B)
        page = self.page
        page.route("**/api/policy", lambda r: r.fulfill(
            status=200, content_type="application/json",
            body='{"poll_s":0.3,"hide_after_s":0.8,"receipt_window_s":10,"no_contact_s":30}'))
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/sign#event={ev}&door={B}&binding={binding}&token={token}")
        expect(page.locator("#now")).to_contain_text("Next", timeout=5000)
        page.route("**/card?*", lambda r: r.abort("failed"))
        expect(page.locator("#stale")).to_be_visible(timeout=5000)
        expect(page.locator("#directions")).to_have_text("")
        expect(page.locator("#now")).to_have_text("")
        page.unroute_all(behavior="ignoreErrors")

    def test_hidden_page_stops_polling(self):
        from wrongdoor import delivery
        srv = self.start()
        ev = srv.call("GET", "/api/events", operator=True)[1]["events"][0]["id"]
        store = __import__("wrongdoor.store", fromlist=["Store"]).Store.open(self.data / "wrongdoor.db")
        binding, token = delivery.bind_door(store, ev, B)
        page = self.page
        page.add_init_script("""
            window.__vis = "visible";
            Object.defineProperty(document, "visibilityState", { get: () => window.__vis, configurable: true });
            window.__polls = 0;
            const orig = window.fetch.bind(window);
            window.fetch = (url, opts) => {
              if (String(url).includes("/card?")) { window.__polls += 1; }
              return orig(url, opts);
            };
        """)
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/sign#event={ev}&door={B}&binding={binding}&token={token}")
        expect(page.locator("#meta")).to_contain_text("Update 1", timeout=5000)
        page.evaluate("""() => {
            window.__vis = "hidden";
            document.dispatchEvent(new Event("visibilitychange"));
            window.__polls = 0;
        }""")
        page.wait_for_timeout(4500)
        self.assertEqual(page.evaluate("window.__polls"), 0)
        page.unroute_all(behavior="ignoreErrors")

    def test_first_screen_fits(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        expect(page.locator("#lose-open")).to_be_visible(timeout=15000)
        for width, height in [(320, 680), (390, 844), (420, 850), (1024, 768), (1366, 768)]:
            page.set_viewport_size({"width": width, "height": height})
            sw = page.evaluate("document.documentElement.scrollWidth")
            self.assertLessEqual(sw, width, f"horizontal overflow at {width}x{height}: {sw} > {width}")
            expect(page.locator("#lose-open")).to_be_in_viewport()
            expect(page.locator("#drill-title")).to_be_in_viewport()

    def test_outcome_label_is_honest(self):
        """A7: 'proven' only for what was proven; an interrupted tie search says so."""
        srv = self.start()
        self.page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/sign")
        labels = self.page.evaluate("""async () => {
            const m = await import("./static/outcome-words.js");
            return [m.outcomeLabel({kind: "plan_minimal", tie_break_checked: true}),
                    m.outcomeLabel({kind: "plan_minimal", tie_break_checked: false}),
                    m.outcomeLabel({kind: "needs_seats"})];
        }""")
        self.assertEqual(labels, ["Fewest moves (proven)",
                                  "Fewest moves (proven) · best seat margin not checked in time",
                                  "Enter missing seats"])

    def test_tamper_demo_names_the_row(self):
        """P2.1: Tools > Try to break the history shows the independent auditor naming the changed row."""
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        expect(self.row(B)).to_be_visible(timeout=15000)
        page.locator("#tools").evaluate("(d) => { d.open = true; }")
        page.get_by_role("button", name="Try to break the history").click()
        out = page.locator("#tamper-out")
        expect(out).to_contain_text("chain_seq", timeout=15000)
        expect(out).to_contain_text("hash mismatch")
        expect(out).to_contain_text("your real history was not touched")

    def test_try_your_own_plan(self):
        """J2: a judge's own plan is checked; a 3-move plan where 2 suffice is called out; a bad one is refused."""
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        expect(self.row(B)).to_be_visible(timeout=15000)
        page.locator("#tools").evaluate("(d) => { d.open = true; }")
        page.locator("#try-demand").fill("293")
        page.locator("#try-go").click()
        expect(page.locator("#preview-kind")).to_contain_text("Fewest moves", timeout=10000)
        own = page.locator("#own-plan")
        own.locator("summary").click()
        page.locator("#own-add").select_option(label="Cache me if you can: P2P Image Sharing in Kubernetes with Spegel")
        page.get_by_role("button", name="Add this talk").click()
        page.get_by_label("New room for The state of Go").select_option("UD2.218A")
        spegel = "New room for Cache me if you can: P2P Image Sharing in Kubernetes with Spegel"
        iceberg = "New room for What the Spec?!: New Features in Apache Iceberg™ Table Format V3"
        page.get_by_label(spegel).select_option("UB5.132")
        page.get_by_label(iceberg).select_option("UA2.220")
        page.get_by_role("button", name="Check my plan").click()
        expect(page.locator("#own-result")).to_contain_text("Valid, but 3 moves; the proven minimum is 2",
                                                            timeout=10000)
        page.get_by_label("New room for The state of Go").select_option("UA2.220")
        page.get_by_role("button", name="Check my plan").click()
        expect(page.locator("#own-result")).to_contain_text("Refused", timeout=10000)
        expect(page.locator("#own-result")).to_contain_text("overlap")
        events = srv.call("GET", "/api/events", operator=True)[1]["events"]
        sandbox = next(e for e in events if e["name"] == "FOSDEM 2025 (real schedule)")
        self.assertEqual(sandbox["head"], 1)  # checking a plan publishes nothing

    def test_naive_board_says_closed_too_early(self):
        """J3: with the comparison on, the naive board claims 'closed' after a print; Wrong Door stays open."""
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        page.get_by_label("Compare with a naive status board").check()
        self.tile_button(B).click()
        expect(self.tile_button(B)).to_have_text("Resume")
        page.locator("#try-demand").fill("340")
        page.locator("#try-go").click()
        expect(page.locator("#publish")).to_be_visible(timeout=10000)
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_contain_text("update 2")
        with page.expect_popup():
            self.row(B).get_by_role("button", name="Print sheet").click()
        banner = page.locator("#naive-banner")
        expect(banner).to_contain_text("would call this incident closed now", timeout=15000)
        expect(banner).to_contain_text("Wrong Door keeps it open")

    def test_impossible_says_what_would_help(self):
        """J4: 364 seats is impossible; the desk names the single changes that would make a plan exist."""
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        expect(self.row(B)).to_be_visible(timeout=15000)
        page.locator("#tools").evaluate("(d) => { d.open = true; }")
        page.locator("#try-demand").fill("364")
        page.locator("#try-go").click()
        expect(page.locator("#preview-kind")).to_have_text("Impossible (proven)", timeout=10000)
        expect(page.locator("#suggest")).to_contain_text("If UD2.218A had 364 seats (1 more), a 3-move plan exists.")

    def test_preview_dropped_when_someone_else_publishes(self):
        """A preview made on update 1 must lose its Publish button once update 2 exists (stale base)."""
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        expect(self.row(B)).to_be_visible(timeout=15000)
        page.locator("#tools").evaluate("(d) => { d.open = true; }")
        page.locator("#try-demand").fill("340")
        page.locator("#try-go").click()
        expect(page.locator("#publish")).to_be_visible(timeout=10000)
        events = srv.call("GET", "/api/events", operator=True)[1]["events"]
        ev = next(e["id"] for e in events if e["name"] == "FOSDEM 2025 (real schedule)")
        go = "10fe3dac-5ae0-526e-b23a-e5fac70816ee"
        self.assertEqual(srv.call("POST", f"/api/events/{ev}/hold", {"guid": go, "idem_key": "other-desk"},
                                  operator=True)[0], 200)
        expect(page.locator("#publish")).to_be_hidden(timeout=10000)

    def test_desk_restart_button_restarts_the_process(self):
        """B1: clicking Restart the server now confirms, replaces the child PID, and keeps state."""
        from tests.test_supervisor import _child_pids

        srv = self.start(supervised=True)
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        before_pids = set(_child_pids(srv.proc.pid))
        self.assertTrue(before_pids, "expected supervised child process")
        page.locator("#restart-server").click()
        page.locator("#restart-confirm").click()
        expect(page.locator("#restart-banner")).to_contain_text("Restarted at", timeout=20000)
        after_pids = set(_child_pids(srv.proc.pid))
        self.assertTrue(after_pids and after_pids.isdisjoint(before_pids), (before_pids, after_pids))
        expect(self.row(B)).to_contain_text("Up to date", timeout=20000)  # the tiles re-report by themselves

    def test_narrow_rows_never_split_words(self):
        """At phone width every word in the door rows stays on one line (no "UA2.2 20", "Icebe rg")."""
        srv = self.start()
        page = self.page
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        expect(self.row(B)).to_be_visible(timeout=15000)
        split = page.evaluate("""() => {
            const bad = [];
            const walker = document.createTreeWalker(document.getElementById("doors"), NodeFilter.SHOW_TEXT);
            for (let n = walker.nextNode(); n; n = walker.nextNode()) {
                const re = /\\S+/g; let m;
                while ((m = re.exec(n.data))) {
                    const r = document.createRange(); r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length);
                    const tops = new Set([...r.getClientRects()].map((x) => Math.round(x.top)));
                    if (tops.size > 1) bad.push(m[0]);
                }
            }
            return bad;
        }""")
        self.assertEqual(split, [])

    def test_screen_column_speaks_plainly(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        text = self.row(B).inner_text()
        self.assertNotIn("req ", text)
        self.assertNotIn("rep ", text)
        self.assertIn("update 1", text)

    def test_drill_says_where_the_wall_is(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        expect(page.locator("#drill-steps li")).to_have_count(8, timeout=15000)
        steps = page.locator("#drill-steps").evaluate("(el) => el.textContent")
        pause = next(line for line in steps.split("Pause")[1:2])
        self.assertIn("Tools", "Pause" + pause, steps)

    def test_unknown_seats_send_the_operator_to_the_seat_field(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        expect(self.row(B)).to_be_visible(timeout=15000)
        page.locator("#tools").evaluate("(d) => { d.open = true; }")
        page.locator("#rooms-open").click()
        page.get_by_label("Seats in UD2.218A").fill("")
        with page.expect_response(lambda r: r.request.method == "PUT" and r.url.endswith("/setup")) as first_save:
            page.get_by_role("button", name="Save rooms and settings").click()
        if first_save.value.status == 422:
            expect(page.locator("#rooms-confirm-wrap")).to_be_visible(timeout=10000)
            page.locator("#rooms-confirm").check()
            with page.expect_response(lambda r: r.request.method == "PUT" and r.url.endswith("/setup")) as second_save:
                page.get_by_role("button", name="Save rooms and settings").click()
            self.assertEqual(second_save.value.status, 200)
        else:
            self.assertEqual(first_save.value.status, 200)
        expect(page.locator("#problem-meta")).to_contain_text("update 2", timeout=10000)
        page.locator("#lose-open").click()
        page.locator("#lose-room").select_option("UD2.120")
        page.get_by_role("button", name="Preview the fix").click()
        expect(page.locator("#preview-kind")).to_have_text("Enter missing seats", timeout=10000)
        expect(page.locator("#seats-rooms")).to_have_text("UD2.218A")
        page.get_by_role("button", name="Enter seats now").click()
        focused = page.evaluate("document.activeElement && document.activeElement.getAttribute('aria-label')")
        self.assertEqual(focused, "Seats in UD2.218A")

    def test_e17_with_lose_a_room(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        # First preview via Lose a room defaulting to UD2.120 in the sandbox drill
        page.locator("#lose-open").click()
        self.assertEqual(page.locator("#lose-room").input_value(), "UD2.120")
        page.get_by_role("button", name="Preview the fix").click()
        expect(page.locator("#preview-kind")).to_have_text("Fewest moves (proven)")
        # Pause B then publish update 2
        self.tile_button(B).click()
        expect(self.tile_button(B)).to_have_text("Resume")
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_have_text("Published as update 2.")
        # Print sheet for B
        with page.expect_popup() as pop:
            self.row(B).get_by_role("button", name="Print sheet").click()
        sheet = pop.value
        sheet_id = sheet.locator(".sheet-id").inner_text()
        code = sheet.locator(".sheet-code").inner_text()
        # After publish the lose form closes; opening it shows reopen checkbox immediately
        expect(page.locator("#lose-form")).to_be_hidden()
        page.locator("#lose-open").click()
        expect(page.locator("#reopen input[value='UD2.120']")).to_be_visible()
        page.locator("#lose-room").select_option(B)
        page.locator("#reopen input[value='UD2.120']").check()
        page.get_by_role("button", name="Preview the fix").click()
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_have_text("Published as update 3.")
        # Volunteer posts old sheet; wrong code keeps it open; correct code closes after resume
        with page.expect_popup() as vpop:
            self.open_tools()
            page.locator("#volunteer").click()
        vol = vpop.value
        vol.locator("#actor").fill("Sam")
        vol.locator("#sheet-id").fill(sheet_id)
        vol.locator("#code").fill(code)
        vol.get_by_role("button", name="I put it up").click()
        expect(vol.locator("#sheet-result")).to_have_text("Recorded · this sheet is old · take it down")
        self.tile_button(B).click()
        expect(self.row(B)).to_contain_text("Up to date", timeout=10000)
        vol.locator("#code").fill("ZZZZ")
        vol.get_by_role("button", name="I took it down").click()
        expect(vol.locator("#sheet-result")).to_contain_text("doesn't match")
        expect(page.locator("#incident")).to_have_text("Not done yet")
        vol.locator("#code").fill(code)
        vol.get_by_role("button", name="I took it down").click()
        expect(page.locator("#incident")).to_have_text("All doors done", timeout=10000)
        expect(page.locator("#drill-title")).to_contain_text("done", timeout=10000)
        expect(page.locator("#drill-steps li.todo")).to_have_count(0)
        # Poll and restart: drill stays done
        srv.stop()
        self.start()
        expect(page.locator("#lost")).to_be_hidden(timeout=10000)
        expect(page.locator("#drill-title")).to_contain_text("done", timeout=10000)

    def test_keyboard_only_flow(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        expect(page.locator("#doors tr")).to_have_count(4, timeout=15000)
        # locator.press focuses and presses in one step, so a desk poll in between cannot steal focus.
        page.locator("#lose-open").press("Enter")
        expect(page.locator("#lose-form")).to_be_visible()
        page.locator("#lose-form button[type='submit']").press("Enter")
        expect(page.locator("#publish")).to_be_visible(timeout=15000)
        page.locator("#publish").press("Enter")
        expect(page.locator("#publish-result")).to_have_text("Published as update 2.", timeout=15000)
        with page.expect_popup():
            self.row(B).get_by_role("button", name="Print sheet").press("Enter")

    def test_focus_survives_two_polls(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        btn = self.row(B).get_by_role("button", name="Print sheet")
        expect(btn).to_be_visible(timeout=15000)
        btn.focus()
        page.wait_for_timeout(4500)
        self.assertTrue(page.evaluate(
            "document.activeElement && document.activeElement.textContent === 'Print sheet' && "
            "document.activeElement.closest('tr') && document.activeElement.closest('tr').dataset.door === 'UD2.218A'"
        ))

    def test_desk_draft_cannot_follow_a_repost(self):
        import io
        from wrongdoor.drillscript import _Drill, _Server
        srv = _Server(self.data, port=0)
        self.servers.append(srv)
        drill = _Drill(srv, io.StringIO())
        drill.steps_1_to_4()
        drill.steps_5_and_6()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}/desk#k={srv.key}")
        # The desk auto-selects the door with stale paper; select it explicitly anyway so the test
        # cannot pass or fail because of the default selection.
        page.locator("#doors tr", has=page.locator("th", has_text=B)).locator(".room-select").click()
        form = page.locator("#desk-sheet-remove")
        expect(form).to_be_visible(timeout=10000)
        reason = page.locator("#desk-sheet-reason")
        reason.fill("Confirmed first posting down")
        self.assertEqual(drill.volunteer("removed", "other-down")[0], 200)
        self.assertEqual(drill.volunteer("posted", "other-up")[0], 200)
        expect(form).to_have_attribute("data-current-version", "3", timeout=10000)
        expect(form.locator("button[type=submit]")).to_be_disabled()
        expect(page.locator("#ticket-result")).to_contain_text("Check the door again")
        self.assertIn(drill.sheet["sheet_id"], next(
            x for x in drill.state()["doors"] if x["door"] == B)["paper"]["stale"])
        # Once the operator explicitly rechecks and types a new reason, the removal succeeds.
        page.locator("#desk-sheet-recheck").click()
        reason.fill("Rechecked version 3 down")
        form.locator("button[type=submit]").click()
        expect(page.locator("#ticket-result")).to_contain_text("Recorded by the desk, without a check code")
        self.assertNotIn(drill.sheet["sheet_id"], next(
            x for x in drill.state()["doors"] if x["door"] == B)["paper"]["stale"])

    def test_desk_removal_409_retry_bad_json_and_two_sheets(self):
        import io
        import json
        from wrongdoor.drillscript import _Drill, _Server
        srv = _Server(self.data, port=0)
        self.servers.append(srv)
        drill = _Drill(srv, io.StringIO())
        drill.steps_1_to_4()
        # Create and post a second sheet at B for update 2 as well.
        st, sh2 = srv.call("POST", f"/api/events/{drill.ev}/sheets", {"door": B}, operator=True)
        self.assertEqual(st, 200)
        _, pg2 = srv.call("GET", sh2["url"], operator=True)
        code2 = pg2.decode("utf-8").split('class="sheet-code">')[1].split("<")[0]
        drill.steps_5_and_6()
        st, _ = srv.call("POST", f"/api/vol/{drill.ev}/sheet",
                         {"sheet_id": sh2["sheet_id"], "action": "posted", "code": code2, "actor": "Sam",
                          "idem_key": "p2", "expected_version": 0}, headers=drill.vol)
        self.assertEqual(st, 200)
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}/desk#k={srv.key}")
        pick = page.locator("#desk-sheet-pick")
        expect(pick).to_be_visible(timeout=10000)
        pick.select_option(drill.sheet["sheet_id"])
        form = page.locator("#desk-sheet-remove")
        reason = page.locator("#desk-sheet-reason")
        reason.fill("Saw first sheet down")
        # 1) Server-side 409 before poll catches up.
        self.assertEqual(drill.volunteer("removed", "race-down")[0], 200)
        self.assertEqual(drill.volunteer("posted", "race-up")[0], 200)
        form.locator("button[type=submit]").click()
        expect(page.locator("#ticket-result")).to_contain_text("Check the door again", timeout=10000)
        expect(form.locator("button[type=submit]")).to_be_disabled()
        # 2) Recheck, inject invalid JSON on 200 -> must NOT claim success.
        page.locator("#desk-sheet-recheck").click()
        reason.fill("Rechecked first sheet")
        bad_url = f"**/api/events/{drill.ev}/sheets/{drill.sheet['sheet_id']}/events"
        page.route(bad_url, lambda r: r.fulfill(status=200, content_type="application/json", body="{bad json"))
        form.locator("button[type=submit]").click()
        expect(page.locator("#ticket-result")).to_contain_text("unexpected response", timeout=10000)
        page.unroute(bad_url)
        # 3) Lost first response retries with identical idem_key.
        keys = []

        def capture_then_abort(route):
            keys.append(json.loads(route.request.post_data)["idem_key"])
            if len(keys) == 1:
                route.abort()
            else:
                route.continue_()

        page.route(bad_url, capture_then_abort)
        form.locator("button[type=submit]").click()
        expect(page.locator("#ticket-result")).to_contain_text("Not confirmed", timeout=10000)
        form.locator("button[type=submit]").click()
        expect(page.locator("#ticket-result")).to_contain_text("Recorded by the desk", timeout=10000)
        self.assertEqual(len(keys), 2)
        self.assertEqual(keys[0], keys[1])
        page.unroute(bad_url)
        # 4) Switching events clears any open draft.
        reason.fill("Draft before switch")
        page.locator("#event-switch").select_option(index=1)
        expect(page.locator("#desk-sheet-reason")).to_have_value("", timeout=10000)

    def test_volunteer_draft_cannot_follow_a_repost(self):
        import io
        from wrongdoor.drillscript import _Drill, _Server
        srv = _Server(self.data, port=0)
        self.servers.append(srv)
        drill = _Drill(srv, io.StringIO())
        drill.steps_1_to_4()
        drill.steps_5_and_6()
        sheet = drill.sheet["sheet_id"]
        path = f"/api/vol/{drill.ev}/tasks"

        def version():
            st, data = srv.call("GET", path, headers=drill.vol)
            self.assertEqual(st, 200)
            return data["sheet_versions"][sheet]

        page = self.page
        sent = []
        page.on("request", lambda req: sent.append(req.post_data_json.get("expected_version"))
                if req.method == "POST" and req.url.endswith("/sheet") else None)
        with page.expect_response(lambda r: r.url.endswith(path)) as first:
            page.goto(f"http://127.0.0.1:{srv.port}/volunteer#event={drill.ev}&token={drill.vol['X-Volunteer-Token']}")
        self.assertEqual(first.value.json()["sheet_versions"][sheet], 1)
        page.locator("#actor").fill("Review")
        page.locator("#sheet-id").fill(f"  {sheet.lower()}  ")
        page.locator("#code").fill(drill.code)
        expect(page.locator("#sheet-context")).to_contain_text("v1", timeout=10000)
        for action in ("removed", "posted"):
            st, data = drill.volunteer(action, "second-" + action)
            self.assertEqual((st, data["verdict"]), (200, "recorded"))
        self.assertEqual(version(), 3)
        expect(page.locator("#sheet-result")).to_contain_text("posted again", timeout=10000)
        expect(page.locator('button[value="removed"]')).to_be_disabled()
        self.assertEqual(sent, [])
        self.assertEqual(version(), 3)
        # Re-check explicitly, then remove version 3 cleanly -> single version 4.
        page.locator("#sheet-recheck").click()
        expect(page.locator("#sheet-context")).to_contain_text("v3", timeout=10000)
        page.locator("#code").fill(drill.code)
        page.locator('button[value="removed"]').click()
        expect(page.locator("#sheet-result")).to_contain_text("Recorded. Thank you.", timeout=10000)
        self.assertEqual(sent, [3])
        self.assertEqual(version(), 4)

    def test_volunteer_invalid_json_not_recorded(self):
        import io
        from wrongdoor.drillscript import _Drill, _Server
        srv = _Server(self.data, port=0)
        self.servers.append(srv)
        drill = _Drill(srv, io.StringIO())
        drill.steps_1_to_4()
        drill.steps_5_and_6()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}/volunteer#event={drill.ev}&token={drill.vol['X-Volunteer-Token']}")
        page.locator("#actor").fill("Sam")
        page.locator("#sheet-id").fill(drill.sheet["sheet_id"])
        page.locator("#code").fill(drill.code)
        expect(page.locator("#sheet-context")).to_contain_text("v1", timeout=10000)
        page.route(f"**/api/vol/{drill.ev}/sheet",
                   lambda r: r.fulfill(status=200, content_type="application/json", body="{oops"))
        page.get_by_role("button", name="I took it down").click()
        expect(page.locator("#sheet-result")).to_contain_text("unexpected response", timeout=10000)
        expect(page.locator("#sheet-result")).not_to_contain_text("Recorded")

    def _vol_setup(self):
        import io
        from wrongdoor.drillscript import _Drill, _Server
        srv = _Server(self.data, port=0)
        self.servers.append(srv)
        drill = _Drill(srv, io.StringIO())
        drill.steps_1_to_4()
        drill.steps_5_and_6()
        sheet = drill.sheet["sheet_id"]
        path = f"/api/vol/{drill.ev}/tasks"
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}/volunteer#event={drill.ev}&token={drill.vol['X-Volunteer-Token']}")
        page.locator("#screen-door option").first.wait_for(state="attached")
        page.locator("#actor").fill("Review")
        page.locator("#sheet-id").fill(sheet)
        page.locator("#code").fill(drill.code)
        expect(page.locator("#sheet-context")).to_contain_text("posted", timeout=10000)
        return srv, drill, sheet, path

    def test_volunteer_edit_sheet_id_never_submits_old_one(self):
        srv, drill, sheet, path = self._vol_setup()
        page = self.page
        sent = []
        page.on("request", lambda r: sent.append(r.post_data_json)
                if r.method == "POST" and r.url.endswith("/sheet") else None)
        page.locator("#sheet-id").fill(sheet + "-X")
        page.locator('button[value="removed"]').click()
        expect(page.locator("#sheet-result")).to_contain_text("Unknown sheet", timeout=10000)
        self.assertEqual(sent, [])
        self.assertEqual(srv.call("GET", path, headers=drill.vol)[1]["sheet_versions"][sheet], 1)

    def test_volunteer_stale_sheet_does_not_trap_a_new_id(self):
        """After the observed sheet changes, typing a different ID clears the stale observation (no trap)."""
        srv, drill, sheet, path = self._vol_setup()
        page = self.page
        sent = []
        page.on("request", lambda r: sent.append(r.post_data_json)
                if r.method == "POST" and r.url.endswith("/sheet") else None)
        for action in ("removed", "posted"):
            self.assertEqual(drill.volunteer(action, f"trap-{action}")[0], 200)
        expect(page.locator("#sheet-result")).to_contain_text("posted again", timeout=10000)
        expect(page.locator('button[value="removed"]')).to_be_disabled()
        page.locator("#sheet-id").fill(sheet + "-X")
        expect(page.locator('button[value="removed"]')).to_be_enabled()
        expect(page.locator("#sheet-recheck")).to_be_hidden()
        page.locator('button[value="removed"]').click()
        expect(page.locator("#sheet-result")).to_contain_text("Unknown sheet", timeout=10000)
        self.assertEqual(sent, [])

    def test_volunteer_opposite_button_never_resends_old_action(self):
        srv, drill, sheet, path = self._vol_setup()
        page = self.page
        sent = []
        page.on("request", lambda r: sent.append(r.post_data_json["action"])
                if r.method == "POST" and r.url.endswith("/sheet") else None)
        page.route("**/sheet", lambda r: r.abort(), times=1)
        page.locator('button[value="removed"]').click()
        expect(page.locator("#sheet-result")).to_contain_text("Not confirmed", timeout=10000)
        expect(page.locator("#sheet-retry")).to_be_visible()
        expect(page.locator('button[value="posted"]')).to_be_disabled()
        self.assertEqual(sent, ["removed"])
        self.assertEqual(srv.call("GET", path, headers=drill.vol)[1]["sheet_versions"][sheet], 1)

    def test_volunteer_recheck_pins_the_observed_version(self):
        srv, drill, sheet, path = self._vol_setup()
        page = self.page
        for i in range(2):
            for action in ("removed", "posted"):
                self.assertEqual(drill.volunteer(action, f"re-{i}-{action}")[0], 200)
            if i == 0:
                expect(page.locator("#sheet-result")).to_contain_text("posted again", timeout=10000)
                page.locator("#sheet-recheck").click()
                expect(page.locator("#sheet-context")).to_contain_text("v3", timeout=10000)
            else:
                expect(page.locator("#sheet-result")).to_contain_text("posted again", timeout=10000)
        expect(page.locator('button[value="removed"]')).to_be_disabled()
        self.assertEqual(srv.call("GET", path, headers=drill.vol)[1]["sheet_versions"][sheet], 5)

    def test_volunteer_new_sheet_while_open_is_found_after_one_refresh(self):
        srv, drill, _, path = self._vol_setup()
        st, sh2 = srv.call("POST", f"/api/events/{drill.ev}/sheets", {"door": B}, operator=True)
        self.assertEqual(st, 200)
        _, pg2 = srv.call("GET", sh2["url"], operator=True)
        code2 = pg2.decode("utf-8").split('class="sheet-code">')[1].split("<")[0]
        page = self.page
        page.locator("#sheet-id").fill(sh2["sheet_id"])
        page.locator("#code").fill(code2)
        page.locator('button[value="posted"]').click()
        expect(page.locator("#sheet-result")).to_contain_text("Recorded", timeout=10000)
        self.assertEqual(srv.call("GET", path, headers=drill.vol)[1]["sheet_versions"][sh2["sheet_id"]], 1)

    def test_volunteer_and_desk_race_records_one_action(self):
        import concurrent.futures
        srv, drill, sheet, _ = self._vol_setup()
        def vol_rm():
            return srv.call("POST", f"/api/vol/{drill.ev}/sheet", {
                "sheet_id": sheet, "action": "removed", "code": drill.code,
                "actor": "Vol", "idem_key": "race-v", "expected_version": 1,
            }, headers=drill.vol)[0]
        def desk_rm():
            return srv.call("POST", f"/api/events/{drill.ev}/sheets/{sheet}/events", {
                "action": "removed", "reason": "Saw it down", "idem_key": "race-d", "expected_version": 1,
            }, operator=True)[0]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f1, f2 = pool.submit(vol_rm), pool.submit(desk_rm)
            codes = sorted([f1.result(), f2.result()])
        self.assertEqual(codes, [200, 409])
        tasks = srv.call("GET", f"/api/vol/{drill.ev}/tasks", headers=drill.vol)[1]
        self.assertEqual(tasks["sheet_versions"][sheet], 2)

    def test_35_doors_long_titles(self):
        srv = self.start()
        events = srv.call("GET", "/api/events", operator=True)[1]["events"]
        hist = next(e["id"] for e in events if e["kind"] == "historical-real")
        page = self.page
        page.set_viewport_size({"width": 1366, "height": 768})
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}&event={hist}")
        expect(page.locator("#doors tr").first).to_be_visible(timeout=15000)
        self.assertGreaterEqual(page.locator("#doors tr").count(), 30)
        sw = page.evaluate("document.documentElement.scrollWidth")
        self.assertLessEqual(sw, 1366, f"horizontal overflow with 35 doors: {sw} > 1366")

    def test_zoom_200(self):
        srv = self.start()
        ctx = self.browser.new_context(viewport={"width": 683, "height": 768}, device_scale_factor=2)
        try:
            page = ctx.new_page()
            page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
            expect(page.locator("#lose-open")).to_be_visible(timeout=15000)
            sw = page.evaluate("document.documentElement.scrollWidth")
            self.assertLessEqual(sw, 683, f"horizontal overflow at 200% zoom: {sw} > 683")
        finally:
            ctx.close()

    def test_paper_cell_never_done_when_empty(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        page.locator("#lose-open").click()
        page.get_by_role("button", name="Preview the fix").click()
        page.locator("#publish").click()
        expect(page.locator("#incident")).to_have_text("All doors done", timeout=10000)
        paper_text = self.row(B).locator("td.paper").inner_text()
        self.assertNotIn("Done", paper_text)
        self.assertIn("—", paper_text)

    def test_two_directions_in_order(self):
        srv = self.start()
        page = self.page
        page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/desk#k={srv.key}")
        page.locator("#lose-open").click()
        page.get_by_role("button", name="Preview the fix").click()
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_have_text("Published as update 2.", timeout=5000)
        page.locator("#lose-open").click()
        page.locator("#lose-room").select_option(B)
        page.locator("#reopen input[value='UD2.120']").check()
        page.get_by_role("button", name="Preview the fix").click()
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_have_text("Published as update 3.", timeout=5000)
        expect(page.locator("#selected-sign")).to_contain_text("UD2.218A", timeout=5000)
        expect(page.locator("#selected-sign")).to_contain_text("UB5.132", timeout=5000)
        sign_text = page.locator("#selected-sign").inner_text()
        self.assertIn("Go", sign_text)
        self.assertIn("UD2.120", sign_text)
        self.assertIn("Spegel", sign_text)
        self.assertIn("UB5.132", sign_text)
        self.assertLess(sign_text.index("Go"), sign_text.index("Spegel"))

    def test_all_64_lines_render(self):
        import json
        from datetime import datetime
        from wrongdoor import delivery
        from wrongdoor.history import DATA, create_history_event
        from wrongdoor.store import Store

        srv = self.start()
        store = Store.open(self.data / "wrongdoor.db")
        ev = create_history_event(store)
        spec = json.loads((DATA / "expected_answers.json").read_text(encoding="utf-8"))
        page = self.page
        bindings = {}
        for item in spec["rows"]:
            room = item["old_room"]
            if room not in bindings:
                bindings[room] = delivery.bind_door(store, ev, room)
        for item in spec["rows"]:
            room = item["old_room"]
            binding, token = bindings[room]
            arrive = datetime.fromisoformat(item["arrive_at"])
            store.set_replay_now(ev, arrive)
            page.goto("about:blank")
            page.goto(f"http://127.0.0.1:{srv.port}{srv.base}/sign#event={ev}&door={room}&binding={binding}&token={token}")
            expect(page.locator("#directions")).not_to_be_empty(timeout=5000)
            text = page.locator("#directions").inner_text()
            exp = item["expected"]
            if exp["state"] == "not_listed":
                self.assertIn("no longer on the schedule", text, item["title"])
            else:
                hhmm = datetime.fromisoformat(exp["start"]).strftime("%H:%M")
                if exp["room"] in text and hhmm in text:
                    continue
                self.assertIn("same times", text, f"{item['title']}: {text!r}")

    def test_replay_page_steps(self):
        import functools
        import http.server
        import threading
        from tools.build_pages import build_pages

        out = Path(self.tmp.name) / "_pages"
        build_pages(out_dir=out, allow_dirty=True, allow_missing_evidence=True)
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out))
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            page = self.page
            api_hits = []
            page.on("request", lambda req: api_hits.append(req.url) if "/api/" in req.url else None)
            page.goto(f"http://127.0.0.1:{port}/replay.html")
            expect(page.locator("#door")).to_contain_text("UD2.218A", timeout=5000)
            # Step 6 shows last counted report (Update 1), honestly distinct from published Update 3.
            expect(page.locator("#st-pub")).to_contain_text("Update 3")
            expect(page.locator("#st-rep")).to_contain_text("Update 1")
            expect(page.locator("#meta")).to_contain_text("Update 1")
            expect(page.locator("#ticket-answer")).to_contain_text("UD2.120")
            page.locator("#view-end").click()
            expect(page.locator("#ticket-answer")).to_contain_text("Missing")
            expect(page.locator("#meta")).to_contain_text("Update 1")
            expect(page.locator("#card-source")).to_contain_text("update 1")
            page.locator("#view-full").click()
            page.locator("#first-disagreement").click()
            expect(page.locator("#st-closed")).to_contain_text("Open")
            expect(page.locator("#naive-box")).to_be_visible()
            expect(page.locator("#step-action")).to_contain_text("Issue sheet")
            # Reconnecting shows both directions on UD2.218A while staying open for stale paper.
            page.get_by_role("button", name="7. reconnect first").click()
            expect(page.locator("#meta")).to_contain_text("Update 3")
            expect(page.locator("#directions")).to_contain_text("The state of Go")
            expect(page.locator("#directions")).to_contain_text("UD2.120")
            expect(page.locator("#directions")).to_contain_text("Spegel")
            expect(page.locator("#directions")).to_contain_text("UB5.132")
            expect(page.locator("#st-closed")).to_contain_text("Open")
            # Step 3 shows published Update 2 vs last counted report Update 1.
            page.get_by_role("button", name="3. others report").click()
            expect(page.locator("#st-pub")).to_contain_text("Update 2")
            expect(page.locator("#meta")).to_contain_text("Update 1")
            expect(page.locator("#st-rep")).to_contain_text("Update 1")
            # Step 8 closes once both screen and paper are resolved.
            page.get_by_role("button", name="8. remove sheet").click()
            expect(page.locator("#st-closed")).to_contain_text("Closed on current reports")
            # Restart step shows no current report and claims no delivered directions.
            page.get_by_role("button", name="Restart", exact=True).click()
            expect(page.locator("#meta")).to_contain_text("No current report")
            expect(page.locator("#directions")).to_have_text("")
            # Reverse order and invalid branch hash stay safe.
            page.get_by_role("button", name="Remove old paper first").click()
            page.get_by_role("button", name="7. remove first").click()
            expect(page.locator("#st-closed")).to_contain_text("Open")
            expect(page.locator("#st-rep")).to_contain_text("Update 1")
            page.goto(f"http://127.0.0.1:{port}/replay.html#branch=__proto__&step=6")
            expect(page.locator("#door")).to_contain_text("UD2.218A", timeout=5000)
            self.assertEqual(api_hits, [])
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
