"""L2: the live demo (the real wrongdoor package on Pyodide, in a service worker) in a real browser.

Needs a Pages build with the live demo: python tools/build_pages.py --out <site>/wrong_door
--pyodide-cache <pyodide folder>, then WRONGDOOR_E2E=1 WRONGDOOR_LIVE_SITE=<site>.
"""
import functools
import http.server
import os
import threading
import unittest
from pathlib import Path

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # pragma: no cover - optional dev dependency
    expect = sync_playwright = None

SITE = os.environ.get("WRONGDOOR_LIVE_SITE", "")
B = "UD2.218A"


def serve_site(handler_type=None):
    handler = functools.partial(handler_type or _Quiet, directory=str(Path(SITE)))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/wrong_door/live/"


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_error(self, code, message=None, explain=None):
        """Like GitHub Pages: an unknown path under /wrong_door/ gets that site's 404.html, with status 404."""
        page = Path(self.directory) / "wrong_door" / "404.html"
        if code == 404 and self.path.startswith("/wrong_door/") and page.is_file():
            body = page.read_bytes()
            self.send_response(404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().send_error(code, message, explain)


@unittest.skipIf(sync_playwright is None or os.environ.get("WRONGDOOR_E2E") != "1" or not SITE,
                 "set WRONGDOOR_E2E=1 and WRONGDOOR_LIVE_SITE to a Pages build with the live demo")
class LiveDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd, cls.root = serve_site()
        cls.pw = sync_playwright().start()
        cls.browser = getattr(cls.pw, os.environ.get("WRONGDOOR_BROWSER", "chromium")).launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        self.context = self.browser.new_context()
        self.page = self.context.new_page()

    def tearDown(self):
        self.context.close()

    def open_desk(self, query="", root=None):
        page = self.page
        page.goto((root or self.root) + query)
        expect(page.locator("#status")).to_contain_text("Ready", timeout=90000)
        page.locator("#open-desk").click()
        expect(page.locator("#doors tr")).to_have_count(4, timeout=30000)

    def stop_workers(self):
        """Stop the service worker as the browser does when a tab sits idle (Chromium's DevTools protocol)."""
        if os.environ.get("WRONGDOOR_BROWSER", "chromium") != "chromium":
            self.skipTest("stopping a service worker on demand needs Chromium's DevTools protocol")
        cdp = self.context.new_cdp_session(self.page)
        cdp.send("ServiceWorker.enable")
        cdp.send("ServiceWorker.stopAllWorkers")

    def row(self, door):
        return self.page.locator("#doors tr", has=self.page.locator("th", has_text=door))

    def sign(self, door):
        return self.page.frame_locator("#wall-frame").frame_locator(f'iframe[title="Sign for {door}"]')

    def tile_button(self, door):
        return self.page.frame_locator("#wall-frame").locator(".wall-tile", has_text=door).get_by_role("button")

    def open_wall(self):
        tools = self.page.locator("#tools")
        if not tools.evaluate("el => el.open"):
            self.page.locator("#tools > summary").click()
        self.page.locator("#wall-open").click()

    def test_ticket_link_answers_swift(self):
        """D3: the 'Check your ticket' link boots the demo and opens the real archive lookup, prefilled."""
        go = "history/ticket%3Froom%3DK.4.401%26day%3D2025-02-01%26time%3D15%3A10%26title%3DSwift"
        self.page.goto(self.root + "?go=" + go)
        expect(self.page.locator(".answer")).to_contain_text("More than one talk matches", timeout=90000)
        expect(self.page.locator("body")).to_contain_text("Blink them to death using Embedded Swift")
        expect(self.page.locator("body")).to_contain_text("Why Swift is the Next Big Thing for IoT")
        self.assertIn("/wrong_door/live/history/ticket", self.page.url)

    def test_ticket_answer_before_python_loads(self):
        resume = threading.Event()

        class DelayedRuntime(_Quiet):
            def do_GET(self):
                if "/pyodide/" in self.path:
                    resume.wait(20)
                super().do_GET()

        server, root = serve_site(DelayedRuntime)
        go = "history/ticket%3Froom%3DK.4.401%26day%3D2025-02-01%26time%3D15%3A10%26title%3DSwift"
        try:
            self.page.goto(root + "?go=" + go, wait_until="domcontentloaded")
            expect(self.page.locator("#instant-ticket")).to_contain_text("More than one talk matches", timeout=1000)
            expect(self.page.locator("#instant-ticket")).to_contain_text("precomputed by the same code")
            expect(self.page.locator("#instant-ticket")).to_contain_text("Why Swift is the Next Big Thing for IoT")
            resume.set()
            expect(self.page.locator(".answer")).to_contain_text("More than one talk matches", timeout=90000)
            self.page.wait_for_url("**/history/ticket?**", timeout=90000)
            expect(self.page.locator("#instant-ticket")).to_have_count(0)
        finally:
            resume.set()
            server.shutdown()
            server.server_close()

    def test_deep_link_cold_visit(self):
        """F5 2b: a link into the demo opened in a fresh browser (a scanned QR code) still reaches its page."""
        self.page.goto(self.root + "history/ticket?room=K.4.401&day=2025-02-01&time=15:10&title=Swift")
        expect(self.page.locator(".answer")).to_contain_text("More than one talk matches", timeout=90000)
        self.assertIn("/wrong_door/live/history/ticket", self.page.url)
        self.page.goto(self.root.replace("live/", "") + "no-such-page.html")
        expect(self.page.locator("#msg")).to_have_text("This page does not exist.")

    def test_go_never_leaves_the_demo(self):
        for bad in ("%2F%2Fevil.example%2F", "https%3A%2F%2Fevil.example%2F", "..%2F..%2Fsecret"):
            with self.subTest(go=bad):
                self.page.goto(self.root + "?go=" + bad)
                expect(self.page.locator("#status")).to_contain_text("cannot open", timeout=90000)
                self.assertTrue(self.page.url.startswith(self.root), self.page.url)

    def test_landing_390_one_primary_action(self):
        """D2: at phone size the landing page offers one primary action above the fold."""
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.goto(self.root.replace("live/", ""))
        buttons = self.page.locator(".live-cta-button")
        self.assertEqual(buttons.count(), 1)
        self.assertIn("history/ticket", buttons.first.get_attribute("href"))
        box = buttons.first.bounding_box()
        self.assertLess(box["y"] + box["height"], 844, "the primary action is below the fold")
        above = [a for a in self.page.locator("a").all() if a.is_visible() and a.bounding_box()["y"] < 844]
        self.assertLessEqual(len(above), 3, [a.inner_text() for a in above])

    def test_live_check_the_history_yourself(self):
        """H1: the independent auditor runs in the browser on a copy of this tab's history."""
        self.open_desk()
        page = self.page
        page.locator("#tools > summary").click()
        page.locator("#audit-open").click()
        expect(page.locator("#tamper-out")).to_contain_text("RESULT: ok", timeout=30000)
        expect(page.locator("#tamper-out")).to_contain_text("imports nothing from Wrong Door")

    def test_live_desk_loads(self):
        self.open_desk()
        expect(self.page.get_by_role("note")).to_contain_text("Live demo · your browser runs the real Wrong Door code")
        expect(self.page.locator("#problem-meta")).to_contain_text("update 1")

    def test_live_state_survives_worker_restart(self):
        self.open_desk()
        page = self.page
        page.locator("#lose-open").click()
        page.get_by_role("button", name="Preview the fix").click()
        expect(page.locator("#preview-kind")).to_have_text("Fewest moves (proven)", timeout=30000)
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_have_text("Published as update 2.", timeout=30000)
        self.stop_workers()
        page.reload()
        expect(page.locator("#doors tr")).to_have_count(4, timeout=90000)
        expect(page.locator("#problem-meta")).to_contain_text("update 2")

    def test_live_reset_restores_sandbox(self):
        self.test_live_state_survives_worker_restart()
        self.open_desk("?reset=1")
        expect(self.page.locator("#problem-meta")).to_contain_text("update 1")

    def test_live_demo_full_incident(self):
        """L4: the whole E17 incident, with desk, wall, signs, print view and volunteer tab all in the demo."""
        from tests.e2e.incident_assertions import IncidentRecord

        requests = []
        self.context.on("request", lambda r: requests.append(r.url))
        self.open_desk()
        page = self.page
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=30000)
        # Pause B, then preview and publish the repair (update 2).
        self.tile_button(B).click()
        expect(self.tile_button(B)).to_have_text("Resume")
        self.parity = IncidentRecord(page)
        page.locator("#try-go").click()
        expect(page.locator("#preview-kind")).to_have_text("Fewest moves (proven)", timeout=30000)
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_have_text("Published as update 2.", timeout=30000)
        expect(self.row(B)).to_contain_text("Screen hasn't updated (last: update 1)", timeout=15000)
        self.parity.checkpoint()
        # Print B's sheet; read its check code from the print view.
        with page.expect_popup() as pop:
            self.row(B).get_by_role("button", name="Print sheet").click()
        sheet = pop.value
        sheet_id = sheet.locator(".sheet-id").inner_text()
        code = sheet.locator(".sheet-code").inner_text()
        self.assertEqual(sheet_id, "S-UD2.218A-2-01")
        self.parity.printed(sheet)
        # Reopen UD2.120 and lose B in one publish (update 3).
        page.locator("#lose-open").click()
        page.locator("#lose-room").select_option(B)
        page.locator("#reopen input[value='UD2.120']").check()
        page.get_by_role("button", name="Preview the fix").click()
        expect(page.locator("#preview-moves")).to_contain_text("UD2.218A → UD2.120", timeout=30000)
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_have_text("Published as update 3.", timeout=30000)
        # The volunteer reports the old sheet up: amber, never done.
        with page.expect_popup() as vpop:
            page.locator("#volunteer").click()
        vol = vpop.value
        expect(vol.get_by_role("note")).to_contain_text("Live demo")
        vol.locator("#actor").fill("Sam")
        vol.locator("#sheet-id").fill(sheet_id)
        vol.locator("#code").fill(code)
        vol.get_by_role("button", name="I put it up").click()
        expect(vol.locator("#sheet-result")).to_have_text("Recorded · this sheet is old · take it down")
        expect(self.row(B)).to_contain_text("OLD SHEET STILL UP · S-UD2.218A-2-01 · remove it", timeout=15000)
        self.parity.checkpoint()
        self.parity.retry_stale_preview()
        # Resume B: both directions on its sign; still not done.
        self.tile_button(B).click()
        sign = self.sign(B)
        expect(sign.locator("#directions")).to_contain_text("Looking for The state of Go? Go to UD2.120 · 10:30",
                                                            timeout=15000)
        expect(sign.locator("#directions")).to_contain_text("Spegel? Go to UB5.132 · 10:30")
        expect(self.row(B)).to_contain_text("Up to date", timeout=15000)
        expect(page.locator("#incident")).to_have_text("Not done yet")
        self.parity.checkpoint()
        # The volunteer takes it down: closed, derived.
        vol.locator("#code").fill(code)
        vol.get_by_role("button", name="I took it down").click()
        expect(page.locator("#incident")).to_have_text("All doors done", timeout=15000)
        self.parity.checkpoint()
        self.parity.assert_expected(self)
        origin = self.root.split("/wrong_door/")[0]
        leaked = [u for u in requests if not u.startswith((origin + "/", "blob:", "data:"))]
        self.assertEqual(leaked, [], "requests left the demo's own origin")

    def test_live_works_offline_after_first_load(self):
        """L4: after one visit the demo starts with its web server gone (worker restarted, nothing to fetch)."""
        httpd, root = serve_site()
        try:
            self.open_desk(root=root)
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.stop_workers()
        self.page.reload()
        expect(self.page.locator("#doors tr")).to_have_count(4, timeout=90000)
        self.page.goto(root)
        expect(self.page.locator("#status")).to_contain_text("Ready", timeout=90000)

    def test_deep_link_opens_the_old_sheet_moment(self):
        """L5: ?moment=old-sheet-up opens the desk at update 3 with S-UD2.218A-2-01 still up."""
        self.open_desk("?moment=old-sheet-up")
        expect(self.page.locator("#problem-meta")).to_contain_text("update 3")
        expect(self.page.locator("#why-open")).to_be_visible()
        expect(self.page.locator("#todo")).to_contain_text("S-UD2.218A-2-01")
        expect(self.page.locator("#incident")).to_have_text("Not done yet")
        expect(self.page.locator("#drill-title")).to_contain_text("step 7 of 8")

    def test_unknown_moment_falls_back(self):
        """L5: an unknown ?moment= name falls back to a fresh sandbox with a visible note."""
        page = self.page
        page.goto(self.root + "?moment=no-such-moment")
        expect(page.locator("#status")).to_contain_text("Unknown moment", timeout=90000)
        expect(page.locator("#status")).to_contain_text("no-such-moment")
        expect(page.locator("#status")).to_contain_text("fresh")
        page.locator("#open-desk").click()
        expect(page.locator("#doors tr")).to_have_count(4, timeout=30000)
        expect(page.locator("#problem-meta")).to_contain_text("update 1")

    def test_unknown_moment_preserves_work(self):
        """E4: an unknown ?moment= name must keep the user's existing exercise intact."""
        self.open_desk("?moment=old-sheet-up")
        expect(self.page.locator("#problem-meta")).to_contain_text("update 3")
        self.open_desk("?moment=misspelled")
        expect(self.page.locator("#problem-meta")).to_contain_text("update 3")
        expect(self.page.locator("#todo")).to_contain_text("S-UD2.218A-2-01")

    def test_valid_moment_offers_choice_and_corrupt_preset_keeps_work(self):
        """E4: saved work triggers Continue/Replace choice; corrupt preset preserves previous work."""
        self.open_desk("?moment=old-sheet-up")
        expect(self.page.locator("#problem-meta")).to_contain_text("update 3")
        page = self.page
        page.goto(self.root + "?moment=start")
        expect(page.locator("#choice-box")).to_be_visible(timeout=90000)
        page.locator("#continue-work").click()
        expect(page.locator("#status")).to_contain_text("still available")
        page.locator("#open-desk").click()
        expect(page.locator("#problem-meta")).to_contain_text("update 3", timeout=30000)
        # Replacing with a corrupt preset fails cleanly and keeps update 3 intact.
        page.goto(self.root + "?moment=start")
        expect(page.locator("#choice-box")).to_be_visible(timeout=90000)
        page.evaluate("""async () => {
            const url = new URL("moments/start.db", location.href).href;
            for (const name of await caches.keys()) {
                if (name.startsWith("wrongdoor-live-")) {
                    const c = await caches.open(name);
                    await c.put(url, new Response("corrupt", {status: 200}));
                }
            }
        }""")
        page.locator("#replace-work").click()
        expect(page.locator("#status")).to_contain_text("Could not replace", timeout=30000)
        expect(page.locator("#status")).not_to_contain_text("Opened the \"start\"")
        page.locator("#open-desk").click()
        expect(page.locator("#problem-meta")).to_contain_text("update 3", timeout=30000)

    def test_unsupported_browser_shows_recorded_fallback(self):
        """E4: without service workers, show prominent Recorded run fallback on first paint."""
        ctx = self.browser.new_context()
        try:
            p = ctx.new_page()
            p.add_init_script("Object.defineProperty(navigator, 'serviceWorker', {value: undefined});")
            p.goto(self.root)
            expect(p.locator("#status")).to_contain_text("no service workers", timeout=10000)
            expect(p.locator("#fallback-box")).to_have_class("live-fallback prominent")
            expect(p.locator('#fallback-box a[href="../replay.html"]')).to_be_visible()
        finally:
            ctx.close()

    def test_landing_two_clicks(self):
        """S1: landing -> Take the old sheet down -> desk closes it -> All doors done."""
        page = self.page
        landing = self.root.rsplit("live/", 1)[0]
        page.goto(landing)
        page.get_by_role("link", name="Take the old sheet down").click()
        expect(page.locator("#status")).to_contain_text("Ready", timeout=90000)
        page.locator("#open-desk").click()
        expect(page.locator("#doors tr")).to_have_count(4, timeout=30000)
        expect(page.locator("#todo")).to_contain_text("S-UD2.218A-2-01")
        expect(page.locator("#incident")).to_have_text("Not done yet")
        # Screens must report update 3 in this worker's epoch, and stale paper still blocks closure.
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=30000)
        expect(page.locator("#incident")).to_have_text("Not done yet")
        # Removing the stale sheet from the desk requires a reason and derives closure.
        expect(page.locator("#desk-sheet-remove button[type='submit']")).to_have_text("Record: sheet taken down")
        page.locator("#desk-sheet-reason").fill("Taken down at the door")
        page.locator("#desk-sheet-remove button[type='submit']").click()
        expect(page.locator("#ticket-result")).to_contain_text("without a check code")
        expect(page.locator("#incident")).to_have_text("All doors done", timeout=15000)

    def test_failed_save_never_shows_unsaved_update(self):
        """A2: a failed IndexedDB put rolls Python back so reload still shows update 1, then retry succeeds."""
        self.open_desk()
        page = self.page
        page.locator("#lose-open").click()
        page.get_by_role("button", name="Preview the fix").click()
        expect(page.locator("#preview-kind")).to_have_text("Fewest moves (proven)", timeout=30000)
        sw = self.context.service_workers[0]
        sw.evaluate("""() => {
            const put = IDBObjectStore.prototype.put;
            let once = true;
            IDBObjectStore.prototype.put = function (...a) {
                if (once) {
                    once = false;
                    throw new DOMException("quota", "QuotaExceededError");
                }
                return put.apply(this, a);
            };
        }""")
        with page.expect_response(lambda r: r.url.endswith("/publish") and r.request.method == "POST") as resp:
            page.locator("#publish").click()
        self.assertEqual(resp.value.status, 503)
        expect(page.locator("#publish-result")).to_contain_text("storage", ignore_case=True)
        self.assertNotIn("Published as update 2", page.locator("#publish-result").inner_text())
        page.reload()
        expect(page.locator("#doors tr")).to_have_count(4, timeout=30000)
        expect(page.locator("#problem-meta")).to_contain_text("update 1")
        page.locator("#lose-open").click()
        page.get_by_role("button", name="Preview the fix").click()
        expect(page.locator("#preview-kind")).to_have_text("Fewest moves (proven)", timeout=30000)
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_have_text("Published as update 2.", timeout=30000)
        self.stop_workers()
        page.reload()
        expect(page.locator("#doors tr")).to_have_count(4, timeout=60000)
        expect(page.locator("#problem-meta")).to_contain_text("update 2")

    def test_read_during_failing_save_never_sees_unsaved_state(self):
        """A2: a desk read that arrives while a save is pending waits for the save or the rollback."""
        self.open_desk()
        page = self.page
        page.locator("#lose-open").click()
        page.get_by_role("button", name="Preview the fix").click()
        expect(page.locator("#preview-kind")).to_have_text("Fewest moves (proven)", timeout=30000)
        sw = self.context.service_workers[0]
        sw.evaluate("""() => {
            const put = IDBObjectStore.prototype.put;
            let once = true;
            IDBObjectStore.prototype.put = function (...a) {
                const req = put.apply(this, a);
                if (once) {
                    // Keep the transaction open for 1.5 s with harmless reads, then abort it: a slow, failing save.
                    once = false;
                    const store = this, end = Date.now() + 1500;
                    const spin = () => {
                        if (Date.now() < end) { store.get("__spin").onsuccess = spin; return; }
                        store.transaction.abort();
                    };
                    spin();
                }
                return req;
            };
        }""")
        ev = page.evaluate("sessionStorage.getItem('wd-event')")
        key = page.evaluate("sessionStorage.getItem('wd-key')")
        page.evaluate("document.getElementById('publish').click()")
        page.wait_for_timeout(300)  # the publish is now inside Python, its save still pending
        head = page.evaluate("""async ([ev, key]) => {
            const r = await fetch(`api/events/${ev}/state`, {headers: {"X-Operator-Key": key}});
            return (await r.json()).head;
        }""", [ev, key])
        self.assertEqual(head, 1)

    def test_storage_unavailable_says_so_and_still_works(self):
        """A2 (Review Focus 5): unavailable IndexedDB runs in memory and says not saved in this browser."""
        ctx = self.browser.new_context()
        try:
            p = ctx.new_page()
            p.goto(self.root)
            expect(p.locator("#status")).to_contain_text("Ready", timeout=90000)
            sw = ctx.service_workers[0]
            sw.evaluate("""() => {
                indexedDB.open = function () {
                    const req = {};
                    queueMicrotask(() => {
                        req.error = new DOMException("denied", "SecurityError");
                        if (req.onerror) req.onerror();
                    });
                    return req;
                };
            }""")
            p.goto(self.root + "?reset=1")
            expect(p.locator("#status")).to_contain_text("not saved in this browser", ignore_case=True, timeout=30000)
            p.locator("#open-desk").click()
            expect(p.locator("#doors tr")).to_have_count(4, timeout=30000)
            expect(p.locator("[role='note']").first).to_contain_text("not saved in this browser", ignore_case=True)
            p.locator("#lose-open").click()
            p.get_by_role("button", name="Preview the fix").click()
            expect(p.locator("#preview-kind")).to_have_text("Fewest moves (proven)", timeout=30000)
            p.locator("#publish").click()
            expect(p.locator("#publish-result")).to_have_text("Published as update 2.", timeout=30000)
        finally:
            ctx.close()

    def test_live_restart_reboots_python_from_saved_data(self):
        """B1: Restart the server now reboots Pyodide from the saved snapshot and shows Restarted at."""
        self.open_desk()
        page = self.page
        self.open_wall()
        expect(self.row(B)).to_contain_text("Up to date", timeout=30000)
        page.locator("#lose-open").click()
        page.get_by_role("button", name="Preview the fix").click()
        expect(page.locator("#preview-kind")).to_have_text("Fewest moves (proven)", timeout=30000)
        page.locator("#publish").click()
        expect(page.locator("#publish-result")).to_have_text("Published as update 2.", timeout=30000)
        page.locator("#restart-server").click()
        page.locator("#restart-confirm").click()
        expect(page.locator("#restart-banner")).to_contain_text("Restarted at", timeout=60000)
        expect(page.locator("#problem-meta")).to_contain_text("update 2")


if __name__ == "__main__":
    unittest.main()
