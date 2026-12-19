"""J6: a QR encoder written from the specification (ISO/IEC 18004), standard library only.

Two checks do not depend on this code: the Reed-Solomon codewords of the textbook "HELLO WORLD" 1-M message,
and the format-information table for error-correction level M. A decode of our own matrices checks placement.
A person still scans a printed sheet with a phone (EVIDENCE.md, manual checks)."""
import ast
import sys
import unittest
from pathlib import Path

from wrongdoor import qr

# "HELLO WORLD", version 1-M, alphanumeric mode: the 16 data codewords and their 10 error-correction codewords.
HELLO_DATA = [32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17]
HELLO_EC = [196, 35, 39, 119, 235, 215, 231, 226, 93, 23]
# Format information for level M, masks 0-7 (15 bits each, after the BCH code and the 101010000010010 mask).
FORMAT_M = ["101010000010010", "101000100100101", "101111001111100", "101101101001011",
            "100010111111001", "100000011001110", "100111110010111", "100101010100000"]


def decode(matrix):
    """Read back the bytes of a byte-mode symbol (format bits -> unmask -> zigzag -> bit stream)."""
    size = len(matrix)
    version = (size - 17) // 4
    fmt = 0
    for i in range(6):
        fmt |= matrix[i][8] << i
    fmt |= matrix[7][8] << 6 | matrix[8][8] << 7 | matrix[8][7] << 8
    for i in range(9, 15):
        fmt |= matrix[8][14 - i] << i
    mask = ((fmt ^ 0x5412) >> 10) & 7
    reserved = qr.function_modules(version)
    bits = []
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                y = size - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not reserved[y][x]:
                    bits.append(matrix[y][x] ^ qr.mask_bit(mask, x, y))
        right -= 2
    data_len, _, blocks = qr.capacity(version)
    codewords = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits) - 7, 8)]
    per = data_len // blocks
    data = [codewords[i * blocks + b] for b in range(blocks) for i in range(per)]
    stream = "".join(f"{c:08b}" for c in data)
    assert stream[:4] == "0100", "byte mode"
    n = int(stream[4:12], 2)
    return bytes(int(stream[12 + 8 * i:20 + 8 * i], 2) for i in range(n))


class QrTests(unittest.TestCase):
    def test_reed_solomon_matches_the_textbook_example(self):
        self.assertEqual(qr.reed_solomon(HELLO_DATA, 10), HELLO_EC)

    def test_format_bits_match_the_specification_table(self):
        self.assertEqual([f"{qr.format_bits(m):015b}" for m in range(8)], FORMAT_M)

    def test_sizes_by_version(self):
        for data, size in ((b"a", 21), (b"x" * 20, 25), (b"x" * 40, 29), (b"x" * 60, 33), (b"x" * 80, 37),
                           (b"x" * 100, 41)):
            self.assertEqual(len(qr.matrix(data)), size, len(data))
        with self.assertRaises(ValueError):
            qr.matrix(b"x" * 107)

    def test_finders_and_timing_are_exact(self):
        m = qr.matrix(b"https://example.org/door/ev/UD2.218A")
        size = len(m)
        finder = [[1, 1, 1, 1, 1, 1, 1], [1, 0, 0, 0, 0, 0, 1], [1, 0, 1, 1, 1, 0, 1], [1, 0, 1, 1, 1, 0, 1],
                  [1, 0, 1, 1, 1, 0, 1], [1, 0, 0, 0, 0, 0, 1], [1, 1, 1, 1, 1, 1, 1]]
        for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
            self.assertEqual([row[left:left + 7] for row in m[top:top + 7]], finder)
        self.assertEqual([m[6][x] for x in range(8, size - 8)], [1 - (x % 2) for x in range(8, size - 8)])
        self.assertEqual(m[size - 8][8], 1)  # the dark module

    def test_round_trip_every_version(self):
        for data in (b"S-UD2.218A-2-01", b"http://192.168.1.10:8765/door/ev_0123456789ab/UD2.218A?e=x",
                     "Salle é · R&D #5".encode("utf-8"), b"x" * 106):
            self.assertEqual(decode(qr.matrix(data)), data)

    def test_svg_is_inline_and_square(self):
        svg = qr.svg(b"https://example.org")
        self.assertTrue(svg.startswith("<svg") and svg.endswith("</svg>"))
        self.assertIn('viewBox="0 0 33 33"', svg)  # 25 modules + a 4-module quiet zone each side

    def test_standard_library_only(self):
        tree = ast.parse((Path(qr.__file__)).read_text(encoding="utf-8"))
        names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertTrue(names <= set(sys.stdlib_module_names) | {"__future__"}, names)


class SheetQrTests(unittest.TestCase):
    def test_sheet_carries_a_qr_of_the_door_page_only_when_reachable(self):
        from tests.webtest import LiveServer
        from wrongdoor.web import ensure_sandbox
        live = LiveServer()
        try:
            ev = ensure_sandbox(live.store)
            hdr = live.operator_headers()
            _, sheet = live.json("POST", f"/api/events/{ev}/sheets", {"door": "UD2.218A"}, headers=hdr)
            loopback = live.request("GET", sheet["url"], headers=hdr)[1].decode("utf-8")
            self.assertNotIn("<svg", loopback)  # no address a phone could open: no code to scan
            live.store.set_setting(f"{ev}:public_base_url", "https://conf.example/wd")
            _, sheet = live.json("POST", f"/api/events/{ev}/sheets", {"door": "UD2.218A"}, headers=hdr)
            html = live.request("GET", sheet["url"], headers=hdr)[1].decode("utf-8")
            self.assertIn('aria-label="QR code"', html)
            expected = qr.svg(f"https://conf.example/wd/door/{ev}/UD2.218A".encode("utf-8"))
            self.assertIn(expected, html)
        finally:
            live.close()


if __name__ == "__main__":
    unittest.main()
