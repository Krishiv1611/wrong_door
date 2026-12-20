"""Q6: the standard-library GIF encoder writes valid, looping GIF89a files that decode back to the same pixels."""
import struct
import unittest
from pathlib import Path

from tools.make_gif import index_of, lzw, make_gif, palette, scale

ROOT = Path(__file__).resolve().parents[1]


def lzw_decode(data: bytes, min_size: int):
    """A reference GIF LZW decoder (from the GIF89a description), to check the encoder round-trips."""
    clear, end = 1 << min_size, (1 << min_size) + 1
    bits = int.from_bytes(data, "little")
    pos, width, table, prev, out = 0, min_size + 1, None, None, []
    while True:
        code = (bits >> pos) & ((1 << width) - 1)
        pos += width
        if code == clear:
            table = [[i] for i in range(clear)] + [None, None]
            width, prev = min_size + 1, None
            continue
        if code == end:
            return out
        entry = table[code] if code < len(table) else table[prev] + [table[prev][0]]
        out.extend(entry)
        if prev is not None and len(table) < 4096:
            table.append(table[prev] + [entry[0]])
            if len(table) == (1 << width) and width < 12:
                width += 1
        prev = code


class MakeGifTests(unittest.TestCase):
    def test_gif_round_trip_header_and_frames(self):
        frames = [(4, 3, [(255, 0, 0)] * 12), (4, 3, [(0, 0, 255)] * 12), (4, 3, [(255, 255, 255)] * 12)]
        gif = make_gif(frames, 50)
        self.assertTrue(gif.startswith(b"GIF89a"))
        self.assertEqual(struct.unpack("<HH", gif[6:10]), (4, 3))
        self.assertIn(b"NETSCAPE2.0\x03\x01\x00\x00\x00", gif)  # loops forever
        self.assertEqual(gif.count(b"\x2C\x00\x00\x00\x00\x04\x00\x03\x00"), 3)  # three image descriptors
        self.assertTrue(gif.endswith(b"\x3B"))

    def test_lzw_round_trips_long_and_repetitive_input(self):
        data = [i % 7 for i in range(5000)] + [200] * 9000 + list(range(256)) * 20
        blocks = lzw(data)
        payload, pos = bytearray(), 1
        while blocks[pos]:
            payload += blocks[pos + 1:pos + 1 + blocks[pos]]
            pos += 1 + blocks[pos]
        self.assertEqual(lzw_decode(bytes(payload), 8), data)

    def test_palette_is_256_and_maps_black_white_exactly(self):
        pal = palette()
        self.assertEqual(len(pal), 256)
        self.assertEqual(pal[index_of((0, 0, 0))], (0, 0, 0))
        self.assertEqual(pal[index_of((255, 255, 255))], (255, 255, 255))

    def test_scale_never_enlarges(self):
        img = (10, 5, [(1, 2, 3)] * 50)
        self.assertIs(scale(img, 20), img)
        self.assertEqual(scale(img, 5)[:2], (5, 2))

    def test_demo_steps_use_existing_selectors(self):
        """D4: every element the recorder drives exists in the app's pages."""
        import re
        from tools.record_demo import SELECTORS
        pages = "".join(p.read_text(encoding="utf-8") for p in
                        [*(ROOT / "wrongdoor" / "static").glob("*.html"), ROOT / "pages_src" / "live" / "index.html"])
        for sel in SELECTORS:
            ident = re.match(r"#([\w-]+)", sel).group(1)
            self.assertIn(f'id="{ident}"', pages, sel)

    def test_demo_gif_under_2mb(self):
        gif = ROOT / "docs" / "media" / "demo.gif"
        if not gif.exists():
            self.skipTest("docs/media/demo.gif not generated yet (tools/record_demo.py)")
        self.assertTrue(gif.read_bytes().startswith(b"GIF89a"))
        self.assertLess(gif.stat().st_size, 2 * 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
