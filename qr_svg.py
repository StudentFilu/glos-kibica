"""Pure-Python ISO/IEC 18004 QR Code SVG generator (Byte mode, ECC Level M, Versions 1-8).

Generates crisp, standards-compliant QR codes as SVG strings with zero external dependencies,
suitable for offline hackathon demos where participants scan URLs from phones.
"""

from __future__ import annotations

from functools import lru_cache
from html import escape

# Version parameters for ECC Level M:
# version: (total_codewords, ec_codewords_per_block, group1_blocks, group1_data_cw, group2_blocks, group2_data_cw)
_VERSION_SPEC_M: dict[int, tuple[int, int, int, int, int, int]] = {
    1: (26, 10, 1, 16, 0, 0),
    2: (44, 16, 1, 28, 0, 0),
    3: (70, 26, 1, 44, 0, 0),
    4: (100, 18, 2, 32, 0, 0),
    5: (134, 24, 2, 43, 0, 0),
    6: (172, 16, 4, 27, 0, 0),
    7: (196, 18, 4, 31, 0, 0),
    8: (242, 22, 2, 38, 2, 39),
}

_ALIGNMENT_POSITIONS: dict[int, tuple[int, ...]] = {
    1: (),
    2: (6, 18),
    3: (6, 22),
    4: (6, 26),
    5: (6, 30),
    6: (6, 34),
    7: (6, 22, 38),
    8: (6, 24, 42),
}

# Precomputed GF(256) exp/log tables with primitive polynomial 0x11D
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


@lru_cache(maxsize=16)
def _rs_generator_poly(degree: int) -> tuple[int, ...]:
    poly = [1]
    for i in range(degree):
        next_poly = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coeff in enumerate(poly):
            next_poly[j] ^= coeff
            next_poly[j + 1] ^= _gf_mul(coeff, root)
        poly = next_poly
    return tuple(poly)


def _rs_remainder(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator_poly(ec_len)
    res = data + [0] * ec_len
    for i in range(len(data)):
        factor = res[i]
        if factor != 0:
            for j in range(1, len(gen)):
                res[i + j] ^= _gf_mul(gen[j], factor)
    return res[len(data) :]


def _select_version(byte_len: int) -> int:
    for version, (total_cw, ec_cw, g1_b, g1_d, g2_b, g2_d) in _VERSION_SPEC_M.items():
        total_data_cw = g1_b * g1_d + g2_b * g2_d
        # Byte mode: 4-bit mode + 8-bit length (versions 1-9) + payload + up to 4-bit terminator
        capacity_bits = total_data_cw * 8
        needed_bits = 4 + 8 + byte_len * 8
        if needed_bits <= capacity_bits:
            return version
    raise ValueError(f"Payload too long for QR Versions 1-8 ECC-M ({byte_len} bytes)")


def _encode_data_bits(payload: bytes, version: int) -> list[int]:
    _, _, g1_b, g1_d, g2_b, g2_d = _VERSION_SPEC_M[version]
    total_data_cw = g1_b * g1_d + g2_b * g2_d
    capacity_bits = total_data_cw * 8

    bits: list[int] = []

    def push_bits(val: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            bits.append((val >> shift) & 1)

    # Mode 0100 (Byte), 8-bit character count (valid for versions 1-9)
    push_bits(0b0100, 4)
    push_bits(len(payload), 8)
    for b in payload:
        push_bits(b, 8)

    # Terminator (up to 4 zeros)
    rem = capacity_bits - len(bits)
    if rem > 0:
        push_bits(0, min(4, rem))

    # Pad to byte boundary
    while len(bits) % 8 != 0:
        bits.append(0)

    # Pad codewords alternating 0xEC, 0x11
    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(bits) < capacity_bits:
        push_bits(pad_bytes[pad_idx % 2], 8)
        pad_idx += 1

    # Convert to codewords
    codewords = [0] * total_data_cw
    for i in range(total_data_cw):
        byte_val = 0
        for b in range(8):
            byte_val = (byte_val << 1) | bits[i * 8 + b]
        codewords[i] = byte_val

    # Split into blocks and compute Reed-Solomon EC codewords
    _, ec_cw, g1_b, g1_d, g2_b, g2_d = _VERSION_SPEC_M[version]
    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    offset = 0
    for _ in range(g1_b):
        blk = codewords[offset : offset + g1_d]
        offset += g1_d
        data_blocks.append(blk)
        ec_blocks.append(_rs_remainder(blk, ec_cw))
    for _ in range(g2_b):
        blk = codewords[offset : offset + g2_d]
        offset += g2_d
        data_blocks.append(blk)
        ec_blocks.append(_rs_remainder(blk, ec_cw))

    # Interleave data then EC codewords
    interleaved: list[int] = []
    max_data_len = max(len(b) for b in data_blocks)
    for i in range(max_data_len):
        for blk in data_blocks:
            if i < len(blk):
                interleaved.append(blk[i])
    for i in range(ec_cw):
        for blk in ec_blocks:
            interleaved.append(blk[i])

    out_bits: list[int] = []
    for cw in interleaved:
        for shift in range(7, -1, -1):
            out_bits.append((cw >> shift) & 1)

    # Remainder zero bits for versions 2-6 (7 bits)
    if 2 <= version <= 6:
        out_bits.extend([0] * 7)
    return out_bits


def _format_bits(mask: int) -> int:
    # ECC Level M indicator is 0b00
    data = (0b00 << 3) | mask
    rem = data << 10
    gen = 0b10100110111
    for i in range(14, 9, -1):
        if rem & (1 << i):
            rem ^= gen << (i - 10)
    return ((data << 10) | rem) ^ 0b101010000010010


def _version_bits(version: int) -> int:
    rem = version << 12
    gen = 0b1111100100101
    for i in range(17, 11, -1):
        if rem & (1 << i):
            rem ^= gen << (i - 12)
    return (version << 12) | rem


def _build_matrix(version: int, bit_stream: list[int]) -> list[list[int]]:
    size = version * 4 + 17
    matrix: list[list[int | None]] = [[None] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            matrix[r][c] = val
            is_func[r][c] = True

    def place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if dr in (-1, 7) or dc in (-1, 7):
                    set_func(r, c, 0)
                elif dr in (0, 6) or dc in (0, 6):
                    set_func(r, c, 1)
                elif 2 <= dr <= 4 and 2 <= dc <= 4:
                    set_func(r, c, 1)
                else:
                    set_func(r, c, 0)

    def place_alignment(cr: int, cc: int) -> None:
        for dr in range(-2, 3):
            for dc in range(-2, 3):
                val = 1 if (abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0)) else 0
                set_func(cr + dr, cc + dc, val)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        set_func(6, i, val)
        set_func(i, 6, val)

    # Alignment patterns
    centers = _ALIGNMENT_POSITIONS[version]
    for r in centers:
        for c in centers:
            if (r == 6 and c == 6) or (r == 6 and c == size - 7) or (r == size - 7 and c == 6):
                continue
            place_alignment(r, c)

    # Dark module + reserve format info areas
    set_func(4 * version + 9, 8, 1)
    for i in range(9):
        if not is_func[8][i]:
            set_func(8, i, 0)
        if not is_func[i][8]:
            set_func(i, 8, 0)
    for i in range(8):
        set_func(8, size - 1 - i, 0)
    for i in range(7):
        set_func(size - 1 - i, 8, 0)

    # Reserve/fill version info for Version >= 7
    if version >= 7:
        vbits = _version_bits(version)
        for i in range(18):
            bit = (vbits >> i) & 1
            r = i // 3
            c = size - 11 + (i % 3)
            set_func(r, c, bit)
            set_func(c, r, bit)

    # Place data bits in zig-zag order
    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        row_range = range(size - 1, -1, -1) if upward else range(size)
        for row in row_range:
            for dc in (0, -1):
                c = col + dc
                if not is_func[row][c]:
                    bit = bit_stream[bit_idx] if bit_idx < len(bit_stream) else 0
                    bit_idx += 1
                    matrix[row][c] = bit
        col -= 2
        upward = not upward

    def apply_mask_and_format(mask: int) -> list[list[int]]:
        grid = [[int(matrix[r][c] or 0) for c in range(size)] for r in range(size)]
        for r in range(size):
            for c in range(size):
                if is_func[r][c]:
                    continue
                invert = (
                    (mask == 0 and (r + c) % 2 == 0)
                    or (mask == 1 and r % 2 == 0)
                    or (mask == 2 and c % 3 == 0)
                    or (mask == 3 and (r + c) % 3 == 0)
                    or (mask == 4 and (r // 2 + c // 3) % 2 == 0)
                    or (mask == 5 and (r * c) % 2 + (r * c) % 3 == 0)
                    or (mask == 6 and ((r * c) % 2 + (r * c) % 3) % 2 == 0)
                    or (mask == 7 and ((r + c) % 2 + (r * c) % 3) % 2 == 0)
                )
                if invert:
                    grid[r][c] ^= 1

        fmt = _format_bits(mask)
        for i in range(6):
            grid[8][i] = (fmt >> (14 - i)) & 1
            grid[size - 1 - i][8] = (fmt >> (14 - i)) & 1
        grid[8][7] = (fmt >> 8) & 1
        grid[size - 7][8] = (fmt >> 8) & 1
        grid[8][8] = (fmt >> 7) & 1
        grid[7][8] = (fmt >> 6) & 1
        for i in range(6):
            grid[5 - i][8] = (fmt >> (5 - i)) & 1
        for i in range(8):
            grid[8][size - 8 + i] = (fmt >> (7 - i)) & 1
        return grid

    def penalty_score(grid: list[list[int]]) -> int:
        score = 0
        # Rule 1: 5+ consecutive same-color modules in rows/cols
        for r in range(size):
            run = 1
            for c in range(1, size):
                if grid[r][c] == grid[r][c - 1]:
                    run += 1
                else:
                    if run >= 5:
                        score += 3 + (run - 5)
                    run = 1
            if run >= 5:
                score += 3 + (run - 5)
        for c in range(size):
            run = 1
            for r in range(1, size):
                if grid[r][c] == grid[r - 1][c]:
                    run += 1
                else:
                    if run >= 5:
                        score += 3 + (run - 5)
                    run = 1
            if run >= 5:
                score += 3 + (run - 5)

        # Rule 2: 2x2 blocks
        for r in range(size - 1):
            for c in range(size - 1):
                v = grid[r][c]
                if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                    score += 3

        # Rule 3: finder-like 1:1:3:1:1 patterns
        p1 = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0]
        p2 = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]
        for r in range(size):
            for c in range(size - 10):
                sl = grid[r][c : c + 11]
                if sl == p1 or sl == p2:
                    score += 40
        for c in range(size):
            for r in range(size - 10):
                sl = [grid[r + k][c] for k in range(11)]
                if sl == p1 or sl == p2:
                    score += 40

        # Rule 4: dark module balance
        dark = sum(sum(row) for row in grid)
        pct = (dark * 100) // (size * size)
        prev5 = abs(pct - (pct % 5) - 50) // 5
        next5 = abs(pct + (5 - pct % 5) - 50) // 5
        score += min(prev5, next5) * 10
        return score

    best_grid: list[list[int]] | None = None
    best_score = 10**9
    for mask in range(8):
        cand = apply_mask_and_format(mask)
        sc = penalty_score(cand)
        if sc < best_score:
            best_score = sc
            best_grid = cand

    assert best_grid is not None
    return best_grid


@lru_cache(maxsize=128)
def encode_qr_matrix(text: str) -> tuple[tuple[int, ...], ...]:
    """Encode a UTF-8 string into an immutable 2D QR bit matrix."""
    payload = text.encode("utf-8")
    version = _select_version(len(payload))
    bits = _encode_data_bits(payload, version)
    grid = _build_matrix(version, bits)
    return tuple(tuple(row) for row in grid)


def render_qr_svg(
    text: str,
    dark_color: str = "#0B0E14",
    light_color: str = "#FFFFFF",
    quiet_zone: int = 3,
    label: str = "Kod QR",
) -> str:
    """Render a QR code for `text` as a crisp, scalable SVG string."""
    matrix = encode_qr_matrix(text)
    size = len(matrix)
    vb_size = size + quiet_zone * 2

    path_parts: list[str] = []
    for r, row in enumerate(matrix):
        c = 0
        while c < size:
            if row[c] == 1:
                start = c
                while c < size and row[c] == 1:
                    c += 1
                width = c - start
                path_parts.append(f"M{start + quiet_zone},{r + quiet_zone}h{width}v1h-{width}z")
            else:
                c += 1

    path_d = "".join(path_parts)
    safe_label = escape(label)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb_size} {vb_size}" '
        f'role="img" aria-label="{safe_label}" shape-rendering="crispEdges">'
        f'<rect width="{vb_size}" height="{vb_size}" fill="{light_color}"/>'
        f'<path d="{path_d}" fill="{dark_color}"/>'
        f"</svg>"
    )
