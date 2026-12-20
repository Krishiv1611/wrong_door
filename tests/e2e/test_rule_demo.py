"""The live rule comparison runs in the same browser and preserves the visitor's exercise."""
import os
import unittest

from tests.e2e.test_live import SITE, expect, serve_site, sync_playwright


@unittest.skipIf(sync_playwright is None or os.environ.get("WRONGDOOR_E2E") != "1" or not SITE,
                 "optional: needs the live build and enabled Playwright tests")
class RuleDemoTests(unittest.TestCase):
    def test_break_a_rule_is_caught(self):
        server, root = serve_site()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser = getattr(pw, os.environ.get("WRONGDOOR_BROWSER", "chromium")).launch()
            try:
                page = browser.new_page()
                page.goto(root + "?moment=old-sheet-up")
                expect(page.locator("#status")).to_contain_text("Ready", timeout=90000)
                expect(page.locator("#rule-demo")).to_have_attribute("open", "")
                for label, baseline, changed, check in (
                    ("Count yesterday's sheet as current", "Open", "Closed", "test_sheet_from_another_day_is_stale"),
                    ("Count a receipt twice", "duplicate", "counted", "A2DuplicateReceiptTests"),
                    ("Count a report from before a restart", "rejected:epoch", "counted", "test_epoch_change_unknown"),
                    ("Accept a wrong sheet check code", "rejected:code", "recorded", "test_E21_wrong_code_rejected"),
                ):
                    page.get_by_role("button", name=label).click()
                    expect(page.locator("#rule-result")).to_contain_text(check, timeout=15000)
                    expect(page.locator("#rule-result")).to_contain_text(f"Normal rule: {baseline}")
                    expect(page.locator("#rule-result")).to_contain_text(f"Broken rule: {changed}")
                page.locator("#open-desk").click()
                expect(page.locator("#problem-meta")).to_contain_text("update 3")
                expect(page.locator("#todo")).to_contain_text("S-UD2.218A-2-01")
            finally:
                browser.close()
