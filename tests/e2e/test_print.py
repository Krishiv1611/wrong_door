"""F5: a printed sheet renders on A4 and Letter, and its QR code decodes from the rendered image.

No printer or camera is involved: the print view is rendered to PDF by Chromium, and the QR code is read back
from a screenshot of the rendered page. docs/LIMITS.md says so; a real camera scan is recorded separately.
"""
import os
import re
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - optional dev dependency
    sync_playwright = None

from tests.test_qr import decode
from wrongdoor import drillscript

DOOR = "UD2.218A"
PUBLIC = "https://krishiv1611.github.io/wrong_door/live"


def png_gray(data: bytes):
    """Decode an 8-bit RGB/RGBA PNG (as Playwright writes them) to rows of grey levels."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, width = 8, b"", 0
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        kind, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            width, height, depth, ctype = struct.unpack(">IIBB", body[:10])
            assert depth == 8 and ctype in (2, 6), (depth, ctype)
            bpp = 4 if ctype == 6 else 3
        elif kind == b"IDAT":
            idat += body
        pos += 12 + n
    raw, stride, rows, prev = zlib.decompress(idat), width * bpp, [], bytearray(width * bpp)
    for y in range(height):
        f, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], prev[i - bpp] if i >= bpp else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append([sum(line[x * bpp:x * bpp + 3]) // 3 for x in range(width)])
        prev = line
    return rows


@unittest.skipIf(sync_playwright is None or os.environ.get("WRONGDOOR_E2E") != "1", "set WRONGDOOR_E2E=1")
@unittest.skipUnless(
    os.environ.get("WRONGDOOR_BROWSER", "chromium") == "chromium",
    "the print PDF and QR checks run in the Chromium job",
)
class PrintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.srv = drillscript._Server(Path(cls.tmp.name) / "data", port=0)
        cls.ev = cls.srv.call("GET", "/api/events", operator=True)[1]["events"][0]["id"]
        st, res = cls.srv.call("POST", f"/api/events/{cls.ev}/settings", {"public_base_url": PUBLIC}, operator=True)
        assert st == 200, (st, res)
        st, cls.sheet = cls.srv.call("POST", f"/api/events/{cls.ev}/sheets", {"door": DOOR}, operator=True)
        assert st == 200, (st, cls.sheet)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.srv.stop()
        cls.tmp.cleanup()

    def open_sheet(self, scale=1):
        ctx = self.browser.new_context(device_scale_factor=scale,
                                       extra_http_headers={"X-Operator-Key": self.srv.key})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.goto(f"http://127.0.0.1:{self.srv.port}{self.sheet['url']}")
        return page

    def test_sheet_pdf_a4_and_letter(self):
        page = self.open_sheet()
        text = page.inner_text("body")
        self.assertIn(self.sheet["sheet_id"], text)
        for fmt in ("A4", "Letter"):
            with self.subTest(format=fmt):
                pdf = page.pdf(format=fmt, print_background=True)
                pages = len(re.findall(rb"/Type\s*/Page[^s]", pdf))
                self.assertEqual(pages, 1, f"{fmt}: {pages} pages")
        page.emulate_media(media="print")
        page.set_viewport_size({"width": 794, "height": 1123})  # A4 at 96 dpi
        for sel in (".sheet-id", ".sheet-code", ".qr"):
            box = page.locator(sel).first.bounding_box()
            self.assertIsNotNone(box, sel)
            self.assertLessEqual(box["x"] + box["width"], 794, f"{sel} runs past the page edge")

    def test_printed_qr_decodes_from_the_render(self):
        page = self.open_sheet(scale=3)
        svg = page.locator(".qr svg")
        size = int(svg.get_attribute("viewBox").split()[2])  # modules plus a 4-module quiet zone each side
        rows = png_gray(svg.screenshot())
        px = len(rows[0]) / size
        n = size - 8
        matrix = [[1 if rows[int((4 + y + 0.5) * px)][int((4 + x + 0.5) * px)] < 128 else 0 for x in range(n)]
                  for y in range(n)]
        want = f"{PUBLIC}/door/{self.ev}/{DOOR}"
        self.assertEqual(decode(matrix).decode("utf-8"), want)


if __name__ == "__main__":
    unittest.main()
