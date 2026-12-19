"""QR codes for printed sheets, written from the QR specification (ISO/IEC 18004), standard library only.

Byte mode, error-correction level M, versions 1-6 (up to 106 bytes): enough for a door page's address.
The output is an inline SVG string, so a printed sheet needs no image file and no outside code.
"""
from __future__ import annotations

from typing import List, Tuple

# Level M, versions 1-6: (data codewords in total, error-correction codewords per block, number of blocks).
# Every block of one version has the same length at this level, which keeps interleaving simple.
_CAPACITY = {1: (16, 10, 1), 2: (28, 16, 1), 3: (44, 26, 1), 4: (64, 18, 2), 5: (86, 24, 2), 6: (108, 16, 4)}
_ALIGNMENT = {2: 18, 3: 22, 4: 26, 5: 30, 6: 34}  # the one alignment centre per version (row and column)
_REMAINDER_BITS = {1: 0, 2: 7, 3: 7, 4: 7, 5: 7, 6: 7}
MAX_BYTES = 106


def capacity(version: int) -> Tuple[int, int, int]:
    return _CAPACITY[version]


# ---------------------------------------------------------------- Reed-Solomon over GF(256), polynomial 0x11D

_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _generator(degree: int) -> List[int]:
    """Coefficients of (x - a^0)(x - a^1)...(x - a^(degree-1)), highest power first."""
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        for j, c in enumerate(poly):
            nxt[j] ^= c
            nxt[j + 1] ^= _mul(c, _EXP[i])
        poly = nxt
    return poly


def reed_solomon(data: List[int], ec_count: int) -> List[int]:
    """The error-correction codewords for ``data``: the remainder of data(x) * x^n divided by the generator."""
    gen = _generator(ec_count)
    rem = list(data) + [0] * ec_count
    for i in range(len(data)):
        factor = rem[i]
        if factor:
            for j in range(1, len(gen)):
                rem[i + j] ^= _mul(gen[j], factor)
    return rem[len(data):]


# ---------------------------------------------------------------- bit stream and codewords


def _version_for(n: int) -> int:
    for v in range(1, 7):
        if 4 + 8 + 8 * n <= _CAPACITY[v][0] * 8:
            return v
    raise ValueError(f"{n} bytes is more than a version 1-6 QR code holds ({MAX_BYTES} at level M)")


def _codewords(data: bytes, version: int) -> List[int]:
    """Mode, length, data, terminator and padding, split into blocks, each block given its error correction,
    then interleaved: the order the codewords are placed in the symbol."""
    total, ec, blocks = _CAPACITY[version]
    bits = "0100" + f"{len(data):08b}" + "".join(f"{b:08b}" for b in data)
    bits += "0" * min(4, total * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    pad = 0
    while len(words) < total:
        words.append((0xEC, 0x11)[pad % 2])
        pad += 1
    per = total // blocks
    data_blocks = [words[b * per:(b + 1) * per] for b in range(blocks)]
    ec_blocks = [reed_solomon(block, ec) for block in data_blocks]
    return [blk[i] for i in range(per) for blk in data_blocks] + [blk[i] for i in range(ec) for blk in ec_blocks]


# ---------------------------------------------------------------- the matrix


def function_modules(version: int) -> List[List[bool]]:
    """True where a module belongs to a fixed pattern (finders, timing, alignment, format area, dark module)."""
    size = 4 * version + 17
    fixed = [[False] * size for _ in range(size)]
    for top, left in ((0, 0), (0, size - 8), (size - 8, 0)):  # finders with their separators
        for y in range(top, top + 8):
            for x in range(left, left + 8):
                if 0 <= y < size and 0 <= x < size:
                    fixed[y][x] = True
    for i in range(size):
        fixed[6][i] = fixed[i][6] = True
    if version in _ALIGNMENT:
        c = _ALIGNMENT[version]
        for y in range(c - 2, c + 3):
            for x in range(c - 2, c + 3):
                fixed[y][x] = True
    for i in range(9):  # format information around the top-left finder
        fixed[8][i] = fixed[i][8] = True
    for i in range(8):  # its second copy
        fixed[8][size - 1 - i] = fixed[size - 1 - i][8] = True
    return fixed


def _patterns(version: int) -> List[List[int]]:
    size = 4 * version + 17
    m = [[0] * size for _ in range(size)]
    for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dy in range(7):
            for dx in range(7):
                edge = dy in (0, 6) or dx in (0, 6)
                core = 2 <= dy <= 4 and 2 <= dx <= 4
                m[top + dy][left + dx] = 1 if edge or core else 0
    for i in range(8, size - 8):
        m[6][i] = m[i][6] = 1 - (i % 2)
    if version in _ALIGNMENT:
        c = _ALIGNMENT[version]
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                m[c + dy][c + dx] = 1 if max(abs(dy), abs(dx)) != 1 else 0
    m[size - 8][8] = 1  # the dark module
    return m


def mask_bit(mask: int, x: int, y: int) -> int:
    """1 where mask pattern ``mask`` flips the module in column x, row y."""
    return int((
        (x + y) % 2 == 0, y % 2 == 0, x % 3 == 0, (x + y) % 3 == 0, (x // 3 + y // 2) % 2 == 0,
        x * y % 2 + x * y % 3 == 0, (x * y % 2 + x * y % 3) % 2 == 0, ((x + y) % 2 + x * y % 3) % 2 == 0,
    )[mask])


def format_bits(mask: int) -> int:
    """15 format bits for level M (indicator 00) and ``mask``: BCH(15,5) with generator 0x537, XOR 0x5412."""
    data = (0 << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _place_format(m: List[List[int]], mask: int) -> None:
    size, bits = len(m), format_bits(mask)
    bit = [(bits >> i) & 1 for i in range(15)]
    for i in range(6):
        m[i][8] = bit[i]
    m[7][8], m[8][8], m[8][7] = bit[6], bit[7], bit[8]
    for i in range(9, 15):
        m[8][14 - i] = bit[i]
    for i in range(8):
        m[8][size - 1 - i] = bit[i]
    for i in range(8, 15):
        m[size - 15 + i][8] = bit[i]
    m[size - 8][8] = 1


def _place_data(m: List[List[int]], fixed: List[List[bool]], words: List[int], version: int) -> None:
    """Codeword bits in the zigzag order: two columns at a time, from the bottom right, skipping column 6."""
    size = len(m)
    stream = [(w >> (7 - k)) & 1 for w in words for k in range(8)] + [0] * _REMAINDER_BITS[version]
    i, right = 0, size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                y = size - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not fixed[y][x] and i < len(stream):
                    m[y][x] = stream[i]
                    i += 1
        right -= 2


def _penalty(m: List[List[int]]) -> int:
    """The specification's four penalty rules; the mask with the lowest score is used."""
    size, score = len(m), 0
    lines = m + [list(col) for col in zip(*m)]
    for line in lines:  # rule 1: runs of five or more
        run = 1
        for a, b in zip(line, line[1:]):
            run = run + 1 if a == b else 1
            score += (3 if run == 5 else 1 if run > 5 else 0)
    for y in range(size - 1):  # rule 2: 2x2 blocks
        for x in range(size - 1):
            if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                score += 3
    finder = ([1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0], [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1])
    for line in lines:  # rule 3: finder-like patterns
        for k in range(len(line) - 10):
            if line[k:k + 11] in finder:
                score += 40
    dark = sum(map(sum, m))  # rule 4: balance of dark and light
    score += 10 * (abs(dark * 100 // (size * size) - 50) // 5)
    return score


def matrix(data: bytes) -> List[List[int]]:
    """The QR symbol for ``data`` as rows of 1 (dark) and 0 (light), without the quiet zone."""
    if len(data) > MAX_BYTES:
        raise ValueError(f"{len(data)} bytes is more than a version 1-6 QR code holds ({MAX_BYTES} at level M)")
    version = _version_for(len(data))
    fixed = function_modules(version)
    base = _patterns(version)
    _place_data(base, fixed, _codewords(data, version), version)
    best = None
    for mask in range(8):
        m = [[cell ^ (mask_bit(mask, x, y) if not fixed[y][x] else 0) for x, cell in enumerate(row)]
             for y, row in enumerate(base)]
        _place_format(m, mask)
        score = _penalty(m)
        if best is None or score < best[0]:
            best = (score, m)
    return best[1]


def svg(data: bytes, quiet: int = 4) -> str:
    """An inline SVG of the symbol with a ``quiet``-module light border; one path, crisp at any print size."""
    m = matrix(data)
    size = len(m) + 2 * quiet
    path = "".join(f"M{x + quiet} {y + quiet}h1v1h-1z" for y, row in enumerate(m) for x, cell in enumerate(row) if cell)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" shape-rendering="crispEdges" '
            f'role="img" aria-label="QR code"><rect width="{size}" height="{size}" fill="#fff"/>'
            f'<path d="{path}" fill="#000"/></svg>')
