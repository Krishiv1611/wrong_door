"""Make a looping GIF from PNG screenshots, with the standard library only (no image packages, no ffmpeg).

    python tools/make_gif.py OUT.gif FRAME1.png FRAME2.png ... [--width 720] [--delay 220]

Frames are scaled down to --width, mapped to one fixed 256-colour palette (6x7x6 colour cube plus greys) and
LZW-compressed as GIF89a with an endless loop; --delay is in hundredths of a second per frame.
"""
from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path
from typing import List, Sequence, Tuple

Image = Tuple[int, int, List[Tuple[int, int, int]]]  # width, height, RGB pixels row by row


def read_png(data: bytes) -> Image:
    """Decode an 8-bit RGB or RGBA, non-interlaced PNG (what browsers write for screenshots)."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    pos, idat, width, height, bpp = 8, b"", 0, 0, 0
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        kind, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            width, height, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
            if depth != 8 or ctype not in (2, 6) or interlace:
                raise ValueError("only 8-bit RGB/RGBA, non-interlaced PNGs are supported")
            bpp = 4 if ctype == 6 else 3
        elif kind == b"IDAT":
            idat += body
        pos += 12 + n
    raw, stride = zlib.decompress(idat), width * bpp
    prev, pixels = bytearray(stride), []
    for y in range(height):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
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
        pixels.extend((line[x], line[x + 1], line[x + 2]) for x in range(0, stride, bpp))
        prev = line
    return width, height, pixels


def scale(img: Image, width: int) -> Image:
    """Shrink by box averaging so text stays readable (never enlarges)."""
    w, h, px = img
    if w <= width:
        return img
    nh = max(1, h * width // w)
    out = []
    for y in range(nh):
        y0, y1 = y * h // nh, max(y * h // nh + 1, (y + 1) * h // nh)
        for x in range(width):
            x0, x1 = x * w // width, max(x * w // width + 1, (x + 1) * w // width)
            r = g = b = n = 0
            for yy in range(y0, y1):
                row = yy * w
                for xx in range(x0, x1):
                    pr, pg, pb = px[row + xx]
                    r, g, b, n = r + pr, g + pg, b + pb, n + 1
            out.append((r // n, g // n, b // n))
    return width, nh, out


def palette() -> List[Tuple[int, int, int]]:
    """252 colour-cube entries (6 red x 7 green x 6 blue) plus 4 extra greys: 256 colours."""
    pal = [(r * 51, g * 255 // 6, b * 51) for r in range(6) for g in range(7) for b in range(6)]
    pal += [(64, 64, 64), (128, 128, 128), (192, 192, 192), (240, 240, 240)]
    return pal


def index_of(rgb: Tuple[int, int, int]) -> int:
    r, g, b = rgb
    if abs(r - g) < 12 and abs(g - b) < 12 and 40 < r < 250 and r not in (0, 51, 102, 153, 204, 255):
        grey = min(((64, 252), (128, 253), (192, 254), (240, 255)), key=lambda p: abs(p[0] - r))
        cube = (round(r / 51), round(g * 6 / 255), round(b / 51))
        cube_err = abs(cube[0] * 51 - r) + abs(cube[1] * 255 // 6 - g) + abs(cube[2] * 51 - b)
        if abs(grey[0] - r) * 3 < cube_err:
            return grey[1]
    return round(r / 51) * 42 + round(g * 6 / 255) * 6 + round(b / 51)


def lzw(indices: Sequence[int], min_size: int = 8) -> bytes:
    """GIF LZW: variable-width codes, packed least-significant bit first, in 255-byte sub-blocks."""
    clear, end = 1 << min_size, (1 << min_size) + 1
    table = {bytes([i]): i for i in range(clear)}
    nxt, width, bits, nbits, out = end + 1, min_size + 1, 0, 0, bytearray()

    def emit(code: int) -> None:
        nonlocal bits, nbits
        bits |= code << nbits
        nbits += width
        while nbits >= 8:
            out.append(bits & 255)
            bits >>= 8
            nbits -= 8

    emit(clear)
    cur = b""
    for i in indices:
        nxt_seq = cur + bytes([i])
        if nxt_seq in table:
            cur = nxt_seq
            continue
        emit(table[cur])
        if nxt < 4096:
            table[nxt_seq] = nxt
            nxt += 1
            if nxt > (1 << width) and width < 12:
                width += 1
        else:
            emit(clear)
            table = {bytes([k]): k for k in range(clear)}
            nxt, width = end + 1, min_size + 1
        cur = bytes([i])
    if cur:
        emit(table[cur])
    emit(end)
    if nbits:
        out.append(bits & 255)
    blocks = bytearray([min_size])
    for k in range(0, len(out), 255):
        chunk = out[k:k + 255]
        blocks += bytes([len(chunk)]) + chunk
    return bytes(blocks + b"\x00")


def make_gif(frames: Sequence[Image], delay_cs: int = 220) -> bytes:
    """A looping GIF89a with one global palette; every frame must have the first frame's size."""
    w, h, _ = frames[0]
    pal = palette()
    gif = bytearray(b"GIF89a" + struct.pack("<HHBBB", w, h, 0xF7, 0, 0))
    gif += bytes(c for rgb in pal for c in rgb)
    gif += b"\x21\xFF\x0BNETSCAPE2.0\x03\x01\x00\x00\x00"  # loop forever
    for fw, fh, px in frames:
        if (fw, fh) != (w, h):
            raise ValueError("all frames must be the same size")
        gif += b"\x21\xF9\x04\x04" + struct.pack("<H", delay_cs) + b"\x00\x00"
        gif += b"\x2C" + struct.pack("<HHHHB", 0, 0, w, h, 0)
        gif += lzw([index_of(p) for p in px])
    gif += b"\x3B"
    return bytes(gif)


def main(argv: List[str]) -> int:
    width, delay, files = 720, 220, []
    it = iter(argv)
    for arg in it:
        if arg == "--width":
            width = int(next(it))
        elif arg == "--delay":
            delay = int(next(it))
        else:
            files.append(arg)
    if len(files) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    out, pngs = Path(files[0]), files[1:]
    frames = [scale(read_png(Path(p).read_bytes()), width) for p in pngs]
    out.write_bytes(make_gif(frames, delay))
    print(f"wrote {out} ({out.stat().st_size // 1024} KB, {len(frames)} frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
