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
    sync_playwright = None

SITE = os.environ.get("WRONGDOOR_LIVE_SITE", "")


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@unittest.skipIf(sync_playwright is None or os.environ.get("WRONGDOOR_E2E") != "1" or not SITE,
                 "set WRONGDOOR_E2E=1 and WRONGDOOR_LIVE_SITE to a Pages build with the live demo")
class LiveDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = functools.partial(_Quiet, directory=str(Path(SITE)))
        cls.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.root = f"http://127.0.0.1:{cls.httpd.server_address[1]}/wrong_door/live/"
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

    def open_desk(self, query=""):
        page = self.page
        page.goto(self.root + query)
        expect(page.locator("#status")).to_contain_text("Ready", timeout=90000)
        page.locator("#open-desk").click()
        expect(page.locator("#doors tr")).to_have_count(4, timeout=30000)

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
        cdp = self.context.new_cdp_session(page)
        cdp.send("ServiceWorker.enable")
        cdp.send("ServiceWorker.stopAllWorkers")
        page.reload()
        expect(page.locator("#doors tr")).to_have_count(4, timeout=90000)
        expect(page.locator("#problem-meta")).to_contain_text("update 2")

    def test_live_reset_restores_sandbox(self):
        self.test_live_state_survives_worker_restart()
        self.open_desk("?reset=1")
        expect(self.page.locator("#problem-meta")).to_contain_text("update 1")


if __name__ == "__main__":
    unittest.main()
