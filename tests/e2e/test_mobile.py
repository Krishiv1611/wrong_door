"""Exercise the loopback app with Android and iPhone browser profiles (touch emulation)."""
import os
import tempfile
import unittest
from pathlib import Path

from tests.e2e.browser_surfaces import demo_surfaces
from tests.e2e.test_e17 import expect, sync_playwright
from tests.test_drills import Server

BROWSER = os.environ.get("WRONGDOOR_BROWSER", "chromium")


@unittest.skipIf(sync_playwright is None or os.environ.get("WRONGDOOR_E2E") != "1" or BROWSER == "firefox",
                 "optional: mobile profiles need an enabled Chromium or WebKit browser suite")
class MobileTests(unittest.TestCase):
    def test_mobile_emulation_flows(self):
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            browser = getattr(pw, BROWSER).launch()
            try:
                for profile in ("Pixel 7", "iPhone 13"):
                    with self.subTest(profile=profile, browser=BROWSER):
                        server = Server(Path(tmp) / profile)
                        try:
                            with browser.new_context(**pw.devices[profile]) as context:
                                self.check_surfaces(context.new_page(), demo_surfaces(server))
                        finally:
                            server.stop()
            finally:
                browser.close()

    def check_surfaces(self, page, urls):
        page.goto(urls["sign"])
        expect(page.locator("#meta")).to_have_attribute("data-ack", "counted", timeout=10000)
        expect(page.locator("#directions")).to_contain_text("UD2.218A")
        self.assert_width(page)

        page.goto(urls["volunteer"])
        sheet_id, code = urls["sheet"]
        page.get_by_label("Your name").fill("Sam")
        page.get_by_label("Sheet ID (top of the sheet)").fill(sheet_id)
        page.get_by_label("Check code (4 characters)").fill(code)
        page.evaluate("document.addEventListener('touchstart', () => document.body.dataset.tapped = 'yes')")
        page.get_by_role("button", name="I put it up").tap()
        expect(page.locator("body")).to_have_attribute("data-tapped", "yes")
        expect(page.locator("#sheet-result")).to_contain_text("Recorded")
        self.assert_width(page)

        page.goto(urls["ticket"])
        for label, value in (("Room on old ticket", "K.4.401"), ("Day (YYYY-MM-DD)", "2025-02-01"),
                             ("Start time (HH:MM)", "15:10"), ("Part of the talk title", "Swift")):
            page.get_by_label(label).fill(value)
        page.get_by_role("button", name="Show door sign line").tap()
        page.get_by_role("link", name="Why Swift is the Next Big Thing for IoT").tap()
        expect(page.locator(".answer")).to_contain_text("15:25")
        self.assert_width(page)

    def assert_width(self, page):
        content, viewport = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
        self.assertAlmostEqual(viewport, page.viewport_size["width"], delta=1, msg=page.title())
        self.assertLessEqual(content, viewport, page.title())
