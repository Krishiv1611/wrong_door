"""Check accessible names, text contrast and sign sizing in rendered browser pages."""
import os
import re
import tempfile
import unittest
from pathlib import Path

from tests.e2e.browser_surfaces import demo_surfaces
from tests.e2e.test_live import SITE, expect, serve_site, sync_playwright
from tests.test_drills import Server

UNNAMED_CONTROL = re.compile(
    r"^\s*- (?:button|link|textbox|searchbox|combobox|listbox|checkbox|radio|slider|spinbutton|switch)"
    r"(?=\s*[:\[]|$)",
)

# Resolve translucent foregrounds and backgrounds over the actual ancestor colors.
CONTRAST = """() => {
  const pixel = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
  function color(css) {
    pixel.clearRect(0, 0, 1, 1);
    pixel.fillStyle = css;
    pixel.fillRect(0, 0, 1, 1);
    return Array.from(pixel.getImageData(0, 0, 1, 1).data, x => x / 255);
  }
  function overlay(top, bottom) {
    return bottom.map((channel, i) => top[i] * top[3] + channel * (1 - top[3]));
  }
  function luminance(rgb) {
    return rgb.map(x => x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4)
      .reduce((sum, x, i) => sum + x * [0.2126, 0.7152, 0.0722][i], 0);
  }
  function compare(element, style, sample) {
    if (style.visibility !== 'visible' || element.matches(':disabled')) return;
    let layers = [];
    for (let parent = element; parent; parent = parent.parentElement) {
      const declaration = getComputedStyle(parent);
      layers.push(color(declaration.backgroundColor));
      if (layers.at(-1)[3] === 1) break;
    }
    const background = layers.reverse().reduce((under, layer) => overlay(layer, under), [1, 1, 1]);
    const lum = [luminance(background), luminance(overlay(color(style.color), background))];
    const ratio = (Math.max(...lum) + 0.05) / (Math.min(...lum) + 0.05);
    const size = parseFloat(style.fontSize);
    const minimum = size >= 24 || (size >= 18.667 && Number(style.fontWeight) >= 700) ? 3 : 4.5;
    if (ratio < minimum) failed.push([sample.slice(0, 90), element.id, ratio.toFixed(2), minimum]);
  }
  const failed = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  for (let node; (node = walker.nextNode()); ) {
    const text = node.textContent.trim();
    if (!text || node.parentElement.closest('script,style,option')) continue;
    range.selectNodeContents(node);
    const box = range.getBoundingClientRect();
    if (box.width <= 1 || box.height <= 1) continue;
    compare(node.parentElement, getComputedStyle(node.parentElement), text);
  }
  for (const field of document.querySelectorAll('input:not([type=range]),textarea,select')) {
    if (!field.getClientRects().length) continue;
    if (field.value) compare(field, getComputedStyle(field), field.value);
    else if (field.placeholder) compare(field, getComputedStyle(field, '::placeholder'), field.placeholder);
  }
  return failed;
}"""


@unittest.skipIf(sync_playwright is None or os.environ.get("WRONGDOOR_E2E") != "1" or not SITE
                 or os.environ.get("WRONGDOOR_BROWSER") == "firefox",
                 "optional: accessibility tests need Chromium or WebKit and a rebuilt live site")
class AccessibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser = getattr(cls.pw, os.environ.get("WRONGDOOR_BROWSER", "chromium")).launch()
        cls.addClassCleanup(cls.browser.close)
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        server = Server(Path(tmp.name) / "data")
        cls.addClassCleanup(server.stop)
        cls.urls = demo_surfaces(server)
        live, cls.urls["live"] = serve_site()
        cls.addClassCleanup(live.server_close)
        cls.addClassCleanup(live.shutdown)

    def setUp(self):
        context = self.browser.new_context(viewport={"width": 1366, "height": 900})
        self.addCleanup(context.close)
        self.page = context.new_page()

    def open_surface(self, surface):
        self.page.goto(self.urls[surface])
        if surface == "desk":
            expect(self.page.locator("#doors tr")).to_have_count(4)
            self.page.locator("#tools > summary").click()
        elif surface == "sign":
            expect(self.page.locator("#directions")).to_contain_text("UD2.218A")
        elif surface == "volunteer":
            expect(self.page.locator("#status")).not_to_be_empty()
        elif surface == "live":
            expect(self.page.locator("#status")).to_contain_text("Ready", timeout=90000)

    def test_every_control_has_an_accessible_name(self):
        for surface in ("desk", "volunteer", "sign", "ticket", "live"):
            with self.subTest(surface=surface):
                self.open_surface(surface)
                snapshot = self.page.locator("body").aria_snapshot()
                unnamed = [line for line in snapshot.splitlines() if UNNAMED_CONTROL.match(line)]
                self.assertEqual(unnamed, [])

    def test_text_contrast_meets_aa(self):
        for surface in ("desk", "volunteer", "sign", "ticket", "live"):
            with self.subTest(surface=surface):
                self.open_surface(surface)
                self.assertEqual(self.page.evaluate(CONTRAST), [])

    def test_sign_is_readable_at_distance(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.open_surface("sign")
        pixels = "el => parseFloat(getComputedStyle(el).fontSize)"
        self.assertGreaterEqual(self.page.locator("#door").evaluate(pixels), 32)
        for line in self.page.locator("#directions p").all():
            self.assertGreaterEqual(line.evaluate(pixels), 24)
