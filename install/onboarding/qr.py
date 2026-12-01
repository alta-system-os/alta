"""A small QR code encoder (byte mode, error correction M, versions 1-10), no dependencies.

Used by the onboarding server to draw the Telegram link as an SVG. Follows the QR Code Model 2 spec
(ISO/IEC 18004); the structure mirrors Project Nayuki's reference implementation.
"""

ECC_PER_BLOCK = [0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26]   # error correction level M, by version
NUM_BLOCKS = [0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5]
MASKS = [
    lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0, lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0, lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0, lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0]


def _raw_modules(ver):
    n = (16 * ver + 128) * ver + 64
    if ver >= 2:
        a = ver // 7 + 2
        n -= (25 * a - 10) * a - 55
        if ver >= 7:
            n -= 36
    return n


def _data_codewords(ver):
    return _raw_modules(ver) // 8 - ECC_PER_BLOCK[ver] * NUM_BLOCKS[ver]


def _mul(x, y):
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _divisor(degree):
    res, root = [0] * (degree - 1) + [1], 1
    for _ in range(degree):
        for j in range(len(res)):
            res[j] = _mul(res[j], root)
            if j + 1 < len(res):
                res[j] ^= res[j + 1]
        root = _mul(root, 2)
    return res


def _remainder(data, div):
    res = [0] * len(div)
    for b in data:
        f = b ^ res.pop(0)
        res.append(0)
        for i, c in enumerate(div):
            res[i] ^= _mul(c, f)
    return res


def encode(text):
    """Return the QR matrix (list of rows of bools, True = dark) for a short text."""
    data = text.encode('utf-8')
    for ver in range(1, 11):
        cbits = 8 if ver < 10 else 16
        if 4 + cbits + 8 * len(data) <= _data_codewords(ver) * 8:
            break
    else:
        raise ValueError('text too long for a version 1-10 QR code')
    cap = _data_codewords(ver) * 8
    bits = [int(c) for c in '0100' + format(len(data), '0%db' % cbits) + ''.join(format(b, '08b') for b in data)]
    bits += [0] * min(4, cap - len(bits))
    bits += [0] * (-len(bits) % 8)
    words = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(words) < cap // 8:
        words.append(pad)
        pad ^= 0xEC ^ 0x11
    # error correction, block by block, then interleaved
    nb, ecl, raw = NUM_BLOCKS[ver], ECC_PER_BLOCK[ver], _raw_modules(ver) // 8
    nshort, short = nb - raw % nb, raw // nb
    div, blocks, k = _divisor(ecl), [], 0
    for i in range(nb):
        dat = words[k:k + short - ecl + (0 if i < nshort else 1)]
        k += len(dat)
        ecc = _remainder(dat, div)
        if i < nshort:
            dat = dat + [0]
        blocks.append(dat + ecc)
    final = [blk[i] for i in range(len(blocks[0])) for j, blk in enumerate(blocks) if i != short - ecl or j >= nshort]

    size = ver * 4 + 17
    mod = [[False] * size for _ in range(size)]
    fun = [[False] * size for _ in range(size)]

    def put(x, y, dark):
        mod[y][x] = dark
        fun[y][x] = True

    for i in range(size):
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    put(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    if ver > 1:
        na = ver // 7 + 2
        step = (ver * 8 + na * 3 + 5) // (na * 4 - 4) * 2
        pos = list(reversed([size - 7 - i * step for i in range(na - 1)] + [6]))
        for i, ax in enumerate(pos):
            for j, ay in enumerate(pos):
                if (i, j) in ((0, 0), (0, na - 1), (na - 1, 0)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        put(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)

    def format_bits(mask):
        d = mask  # level M = 0b00
        r = d
        for _ in range(10):
            r = (r << 1) ^ ((r >> 9) * 0x537)
        b = (d << 10 | r) ^ 0x5412
        bit = lambda i: (b >> i) & 1 == 1
        for i in range(6):
            put(8, i, bit(i))
        put(8, 7, bit(6))
        put(8, 8, bit(7))
        put(7, 8, bit(8))
        for i in range(9, 15):
            put(14 - i, 8, bit(i))
        for i in range(8):
            put(size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            put(8, size - 15 + i, bit(i))
        put(8, size - 8, True)

    format_bits(0)
    if ver >= 7:
        r = ver
        for _ in range(12):
            r = (r << 1) ^ ((r >> 11) * 0x1F25)
        b = ver << 12 | r
        for i in range(18):
            dark, a, c = (b >> i) & 1 == 1, size - 11 + i % 3, i // 3
            put(a, c, dark)
            put(c, a, dark)

    i, right = 0, size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                y = size - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not fun[y][x] and i < len(final) * 8:
                    mod[y][x] = (final[i >> 3] >> (7 - (i & 7))) & 1 == 1
                    i += 1
        right -= 2

    def masked(m):
        out = [row[:] for row in mod]
        for y in range(size):
            for x in range(size):
                if not fun[y][x] and MASKS[m](x, y):
                    out[y][x] = not out[y][x]
        return out

    def penalty(g):
        p = 0
        for lines in (g, list(zip(*g))):
            for row in lines:
                run = 1
                for a, b in zip(row, row[1:]):
                    if a == b:
                        run += 1
                    else:
                        p += run - 2 if run >= 5 else 0
                        run = 1
                p += run - 2 if run >= 5 else 0
        dark = sum(map(sum, g))
        return p + abs(dark * 20 - size * size * 10) // (size * size) * 10

    best = None
    for m in range(8):
        format_bits(m)
        g = masked(m)
        score = penalty(g)
        if best is None or score < best[0]:
            best = (score, m)
    format_bits(best[1])
    return masked(best[1])


def svg(text, dark='#0b0b0c', light='#f3f1ec', border=3):
    """The QR code as a compact SVG: dark modules on a light tile, so every phone camera reads it."""
    g = encode(text)
    n = len(g) + 2 * border
    path = ''.join('M%d %dh1v1h-1z' % (x + border, y + border) for y, row in enumerate(g) for x, v in enumerate(row) if v)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" shape-rendering="crispEdges">'
            '<rect width="%d" height="%d" fill="%s"/><path fill="%s" d="%s"/></svg>') % (n, n, n, n, light, dark, path)
