"""
Pure-Python standard QR Code encoder (ISO/IEC 18004, Byte mode, ECC Level L, Versions 1-6).
Zero external dependencies — lets the R36 Ultra render crisp, scannable Wi-Fi and URL
QR codes directly on its 720x720 IPS screen!
"""

# Version parameters for ECC Level L: (total_codewords, data_codewords, ec_per_block, align_centers)
_VERSION_INFO = {
    1: (26, 19, 7, []),
    2: (44, 34, 10, [6, 18]),
    3: (70, 55, 15, [6, 22]),
    4: (100, 80, 20, [6, 26]),
    5: (134, 108, 26, [6, 30]),
    6: (172, 136, 18, [6, 34]),  # Version 6-L uses 2 blocks of (68 data, 18 ec)
}

# GF(256) with primitive polynomial 0x11d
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


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_gen_poly(degree: int):
    poly = [1]
    for i in range(degree):
        # Multiply poly by (x - alpha^i)
        nxt = [0] * (len(poly) + 1)
        a = _EXP[i]
        for j, coeff in enumerate(poly):
            nxt[j] ^= coeff
            nxt[j + 1] ^= _gf_mul(coeff, a)
        poly = nxt
    return poly


def _rs_encode(data: list, ec_len: int) -> list:
    gen = _rs_gen_poly(ec_len)
    rem = [0] * ec_len
    for b in data:
        factor = b ^ rem[0]
        rem = rem[1:] + [0]
        if factor != 0:
            for i in range(ec_len):
                rem[i] ^= _gf_mul(gen[i + 1], factor)
    return rem


def _format_bits(mask: int) -> int:
    # ECC L = 01 -> 5-bit data = (01 << 3) | mask
    data = (0b01 << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    bits = ((data << 10) | rem) ^ 0x5412
    return bits


def make_qr_matrix(text: str):
    """Return a 2D list of bools (True = dark module) for the given text."""
    raw = text.encode("utf-8")
    # Pick smallest version (1..6) that fits Byte mode: 4 bits mode + 8 bits len + 8*N bits + 4 terminator
    ver = None
    for v in range(1, 7):
        _, data_cw, _, _ = _VERSION_INFO[v]
        if len(raw) + 2 <= data_cw:
            ver = v
            break
    if ver is None:
        raw = raw[:130]
        ver = 6

    total_cw, data_cw, ec_per_blk, align = _VERSION_INFO[ver]
    size = ver * 4 + 17

    # Encode bitstream
    bits = []

    def push_bits(val, count):
        for i in range(count - 1, -1, -1):
            bits.append((val >> i) & 1)

    push_bits(0b0100, 4)  # Byte mode
    push_bits(len(raw), 8)
    for b in raw:
        push_bits(b, 8)
    # Terminator
    term = min(4, data_cw * 8 - len(bits))
    push_bits(0, term)
    # Pad to byte boundary
    while len(bits) % 8 != 0:
        bits.append(0)
    codewords = []
    for i in range(0, len(bits), 8):
        v = 0
        for j in range(8):
            v = (v << 1) | bits[i + j]
        codewords.append(v)
    pad_bytes = [0xEC, 0x11]
    pi = 0
    while len(codewords) < data_cw:
        codewords.append(pad_bytes[pi % 2])
        pi += 1

    # Split into blocks and compute RS ECC
    if ver == 6:
        # 2 blocks of 68 data, 18 EC
        b1, b2 = codewords[:68], codewords[68:]
        e1, e2 = _rs_encode(b1, 18), _rs_encode(b2, 18)
        final_cw = []
        for i in range(68):
            final_cw.append(b1[i])
            final_cw.append(b2[i])
        for i in range(18):
            final_cw.append(e1[i])
            final_cw.append(e2[i])
    else:
        ec = _rs_encode(codewords, ec_per_blk)
        final_cw = codewords + ec

    # Convert to bit stream
    data_bits = []
    for cw in final_cw:
        for i in range(7, -1, -1):
            data_bits.append((cw >> i) & 1)

    # Create module & function-mask matrices
    mat = [[False] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(r, c, val):
        if 0 <= r < size and 0 <= c < size:
            mat[r][c] = bool(val)
            is_func[r][c] = True

    # Finder patterns + separators
    for fr, fc in [(0, 0), (0, size - 7), (size - 7, 0)]:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = fr + dr, fc + dc
                if 0 <= r < size and 0 <= c < size:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                    on_border = dr in (0, 6) or dc in (0, 6)
                    in_center = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_func(r, c, in_outer and (on_border or in_center))

    # Timing patterns
    for i in range(8, size - 8):
        set_func(6, i, i % 2 == 0)
        set_func(i, 6, i % 2 == 0)

    # Alignment patterns
    for ar in align:
        for ac in align:
            if is_func[ar][ac]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = max(abs(dr), abs(dc)) != 1
                    set_func(ar + dr, ac + dc, val)

    # Dark module & reserve format info areas
    set_func(size - 8, 8, True)
    for i in range(9):
        if not is_func[8][i]:
            set_func(8, i, False)
        if not is_func[i][8]:
            set_func(i, 8, False)
    for i in range(8):
        set_func(8, size - 1 - i, False)
        set_func(size - 1 - i, 8, False)

    # Place data bits in upward/downward zigzag
    bit_idx = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[r][c]:
                    val = data_bits[bit_idx] if bit_idx < len(data_bits) else 0
                    bit_idx += 1
                    mat[r][c] = bool(val)
        upward = not upward
        col -= 2

    # Apply best mask (evaluate masks 0..7 with simple balance + runs penalty)
    def mask_cond(m, r, c):
        if m == 0: return (r + c) % 2 == 0
        if m == 1: return r % 2 == 0
        if m == 2: return c % 3 == 0
        if m == 3: return (r + c) % 3 == 0
        if m == 4: return ((r // 2) + (c // 3)) % 2 == 0
        if m == 5: return ((r * c) % 2) + ((r * c) % 3) == 0
        if m == 6: return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
        return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0

    best_mat = None
    best_score = 10**9
    for m in range(8):
        cand = [row[:] for row in mat]
        for r in range(size):
            for c in range(size):
                if not is_func[r][c] and mask_cond(m, r, c):
                    cand[r][c] = not cand[r][c]

        # Write format bits
        fb = _format_bits(m)
        for i in range(6):
            cand[8][i] = bool((fb >> (14 - i)) & 1)
        cand[8][7] = bool((fb >> 8) & 1)
        cand[8][8] = bool((fb >> 7) & 1)
        cand[7][8] = bool((fb >> 6) & 1)
        for i in range(6):
            cand[5 - i][8] = bool((fb >> (5 - i)) & 1)

        for i in range(8):
            cand[8][size - 1 - i] = bool((fb >> i) & 1)
        for i in range(7):
            cand[size - 7 + i][8] = bool((fb >> (14 - i)) & 1)

        # Simple penalty score (runs + 2x2 blocks + dark balance)
        score = 0
        dark = 0
        for r in range(size):
            run = 1
            for c in range(size):
                if cand[r][c]:
                    dark += 1
                if c > 0:
                    if cand[r][c] == cand[r][c - 1]:
                        run += 1
                        if run == 5:
                            score += 3
                        elif run > 5:
                            score += 1
                    else:
                        run = 1
                if r > 0 and c > 0:
                    v = cand[r][c]
                    if v == cand[r - 1][c] == cand[r][c - 1] == cand[r - 1][c - 1]:
                        score += 3
        pct = abs(dark * 100 // (size * size) - 50)
        score += (pct // 5) * 10
        if score < best_score:
            best_score = score
            best_mat = cand

    return best_mat
