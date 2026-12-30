# A QR code for a short text: byte mode, up to 106 characters (versions 3 to 5,
# those with a single block, so that nothing has to be interleaved).

_FORMS = ((3, 44, 26, 0), (4, 80, 20, 1), (5, 108, 26, 1))  # version, data and check bytes, level (M is 0, L 1)


def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a <<= 1
        if a & 256:
            a ^= 0x11D
        b >>= 1
    return r


def _check(data, n):
    """The Reed-Solomon bytes."""
    gen, root = [1], 1
    for _ in range(n):
        gen = [x ^ _mul(y, root) for x, y in zip(gen + [0], [0] + gen)]
        root = _mul(root, 2)
    rest = [0] * n
    for d in data:
        f = d ^ rest[0]
        rest = [x ^ _mul(g, f) for x, g in zip(rest[1:] + [0], gen[1:])]
    return rest


def _format(level):
    """The 15 bits that say the level and mask 0."""
    v = level << 3
    r = v << 10
    for i in range(4, -1, -1):
        if r >> (10 + i) & 1:
            r ^= 0x537 << i
    return (v << 10 | r) ^ 0x5412


def make(text):
    """Rows of 0 and 1 (1 is dark), without the quiet zone: that is 4 more
    light modules on every side. ValueError if the text is too long."""
    raw = text.encode()
    for version, room, extra, level in _FORMS:
        if len(raw) <= room - 2:
            break
    else:
        raise ValueError("too long")
    bits = (4 << 8 | len(raw), 12)
    v = bits[0]
    for b in raw:
        v = v << 8 | b
    data = list((v << 4).to_bytes(len(raw) + 2, "big"))
    while len(data) < room:
        data.append(0xEC if (len(data) - len(raw)) % 2 == 0 else 0x11)
    data += _check(data, extra)

    n = 17 + 4 * version
    m = [[None] * n for _ in range(n)]
    for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):         # the three corners
        for y in range(max(0, cy - 4), min(n, cy + 5)):
            for x in range(max(0, cx - 4), min(n, cx + 5)):
                m[y][x] = int(max(abs(x - cx), abs(y - cy)) not in (2, 4))
    c = n - 7
    for y in range(c - 2, c + 3):                           # the small one
        for x in range(c - 2, c + 3):
            m[y][x] = int(max(abs(x - c), abs(y - c)) != 1)
    for i in range(8, n - 8):
        m[6][i] = m[i][6] = 1 - i % 2
    f = _format(level)
    for i in range(15):
        b = f >> i & 1
        m[i if i < 6 else i + 1 if i < 8 else n - 15 + i][8] = b
        m[8][n - 1 - i if i < 8 else 7 if i == 8 else 14 - i] = b
    m[n - 8][8] = 1

    i, up, x = 0, True, n - 1
    while x > 0:
        for y in range(n - 1, -1, -1) if up else range(n):
            for k in (x, x - 1):
                if m[y][k] is None:
                    b = data[i >> 3] >> (7 - (i & 7)) & 1 if i < 8 * len(data) else 0
                    m[y][k] = b ^ ((k + y) % 2 == 0)
                    i += 1
        up = not up
        x -= 3 if x == 8 else 2
    return m
