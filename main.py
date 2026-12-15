#!/usr/bin/env python3
"""Deny Everything: a golden retriever, an exploded sofa cushion, no regrets.

Deterministic pure-stdlib cartoon renderer. Draws at 2x and box-downsamples
to a 1024x1024 PNG at /output/entry.png (falls back to ./entry.png locally).
No network, no randomness, no clock, no model calls.
"""
import math
import os
import struct
import zlib

SS = 2                 # supersampling factor
W = H = 1024 * SS      # internal canvas

# ---- palette -------------------------------------------------------------
INK    = (38, 34, 40)      # confident cartoon outline
WALL   = (246, 231, 200)
WALL_D = (238, 216, 176)
FLOOR  = (198, 138, 84)
FLOOR_D = (176, 116, 66)
RUG    = (190, 82, 58)
RUG_D  = (164, 64, 44)
SOFA   = (23, 126, 122)
SOFA_L = (35, 154, 146)
SOFA_D = (15, 92, 90)
SOFA_X = (10, 64, 64)      # torn cavity
GOLD   = (232, 163, 61)
GOLD_L = (247, 200, 115)
GOLD_D = (185, 111, 36)
CREAM  = (255, 240, 208)
BROWN  = (74, 42, 18)
FLUFF  = (255, 255, 255)
FLUFF_S = (216, 228, 236)  # fluff shadow
FLUFF_O = (146, 170, 182)  # fluff outline
RED    = (214, 69, 65)
TAG    = (250, 204, 64)

fb = bytearray(W * H * 3)


def _span(y, x0, x1, c):
    if y < 0 or y >= H:
        return
    x0 = max(0, int(x0)); x1 = min(W, int(x1))
    if x1 <= x0:
        return
    i = (y * W + x0) * 3
    fb[i:i + (x1 - x0) * 3] = bytes(c) * (x1 - x0)


def rect(x, y, w, h, c):
    x, y, w, h = x * SS, y * SS, w * SS, h * SS
    for yy in range(int(y), int(y + h)):
        _span(yy, x, x + w, c)


def ellipse(cx, cy, rx, ry, c):
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    for yy in range(int(cy - ry), int(cy + ry) + 1):
        t = (yy - cy) / ry
        if abs(t) >= 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        _span(yy, cx - dx, cx + dx, c)


def poly(pts, c):
    p = [(x * SS, y * SS) for x, y in pts]
    ys = [q[1] for q in p]
    for yy in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        for i in range(len(p)):
            x1, y1 = p[i]; x2, y2 = p[(i + 1) % len(p)]
            if (y1 <= yy < y2) or (y2 <= yy < y1):
                xs.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            _span(yy, xs[i], xs[i + 1], c)


def rrect(x, y, w, h, r, c):
    rect(x + r, y, w - 2 * r, h, c)
    rect(x, y + r, w, h - 2 * r, c)
    for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                   (x + r, y + h - r), (x + w - r, y + h - r)):
        ellipse(cx, cy, r, r, c)


def line(x1, y1, x2, y2, wdt, c):
    n = max(2, int(math.hypot(x2 - x1, y2 - y1) / max(1.0, wdt * 0.35)))
    for i in range(n + 1):
        t = i / n
        ellipse(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, wdt / 2, wdt / 2, c)


def stroke(pts, wdt, c, closed=False):
    seq = list(pts) + ([pts[0]] if closed else [])
    for a, b in zip(seq, seq[1:]):
        line(a[0], a[1], b[0], b[1], wdt, c)


def curve(p0, p1, p2, wdt, c, n=28):
    pts = []
    for i in range(n + 1):
        t = i / n
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    stroke(pts, wdt, c)
    return pts


def outlined_ellipse(cx, cy, rx, ry, fill, ow=5, oc=INK):
    ellipse(cx, cy, rx + ow, ry + ow, oc)
    ellipse(cx, cy, rx, ry, fill)


def outlined_rrect(x, y, w, h, r, fill, ow=5, oc=INK):
    rrect(x - ow, y - ow, w + 2 * ow, h + 2 * ow, r + ow, oc)
    rrect(x, y, w, h, r, fill)


# ---- fluff ---------------------------------------------------------------
_PUFF = [(-0.75, 0.15, 0.42), (-0.35, -0.28, 0.55), (0.15, -0.38, 0.62),
         (0.62, -0.12, 0.5), (0.85, 0.22, 0.38), (0.3, 0.28, 0.55),
         (-0.25, 0.32, 0.5)]


def puff(cx, cy, s, outline=True):
    """One cloud of cushion stuffing, s = rough radius."""
    if outline:
        for dx, dy, r in _PUFF:
            ellipse(cx + dx * s, cy + dy * s + 3, r * s + 4, r * s * 0.92 + 4, FLUFF_O)
    for dx, dy, r in _PUFF:
        ellipse(cx + dx * s, cy + dy * s + s * 0.16, r * s, r * s * 0.92, FLUFF_S)
    for dx, dy, r in _PUFF:
        ellipse(cx + dx * s, cy + dy * s, r * s, r * s * 0.92, FLUFF)


def speck(cx, cy, s):
    """Small airborne tuft."""
    puff(cx, cy, s)


# ---- tiny bitmap lettering (speech bubble) -------------------------------
_FONT = {
    'W': ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    'H': ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    'A': ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    'T': ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    'C': ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    'U': ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    'S': ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    'I': ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    'O': ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    'N': ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    '?': ["01110", "10001", "00001", "00010", "00100", "00000", "00100"],
    ' ': ["00000"] * 7,
}


def text(cx, cy, s, scale, c=INK):
    w = len(s) * 6 * scale - scale
    x = cx - w / 2
    for ch in s:
        glyph = _FONT[ch]
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == '1':
                    rect(x + gx * scale, cy + gy * scale,
                         scale + 1, scale + 1, c)
        x += 6 * scale


# ---- scene ---------------------------------------------------------------
def draw():
    # room
    rect(0, 0, 1024, 1024, WALL)
    for i in range(6):  # faint wallpaper stripes
        rect(40 + i * 170, 0, 46, 800, WALL_D)
    rect(0, 800, 1024, 224, FLOOR)
    for i in range(5):
        line(0, 838 + i * 44, 1024, 838 + i * 44, 4, FLOOR_D)
    rect(0, 786, 1024, 16, CREAM)                     # skirting board
    ellipse(512, 946, 470, 86, RUG_D)                 # rug
    ellipse(512, 940, 452, 78, RUG)
    ellipse(512, 940, 380, 58, RUG_D)
    ellipse(512, 940, 368, 52, RUG)

    # crooked picture frame, knocked askew by the blast
    poly([(92, 96), (252, 66), (282, 212), (120, 244)], BROWN)
    poly([(112, 112), (240, 88), (264, 200), (134, 226)], (250, 244, 224))
    ellipse(164, 150, 13, 30, GOLD_D)                 # portrait: the suspect,
    ellipse(216, 150, 13, 30, GOLD_D)                 # in better days
    ellipse(190, 148, 34, 32, GOLD)
    ellipse(178, 144, 5, 6, INK)
    ellipse(202, 144, 5, 6, INK)
    ellipse(190, 160, 10, 7, INK)
    speck(258, 92, 20)

    # sofa back + intact side back-cushions
    outlined_rrect(118, 306, 788, 380, 64, SOFA, 6)
    outlined_rrect(152, 338, 238, 300, 44, SOFA_L, 5)
    outlined_rrect(634, 338, 238, 300, 44, SOFA_L, 5)
    for cx in (271, 753):                             # tufting buttons
        for cy in (420, 520):
            ellipse(cx, cy, 10, 10, SOFA_D)
    # centre back cushion: burst open, dark cavity + jagged torn flaps
    # flaring out past the dog so the wreckage reads at a glance
    poly([(368, 344), (656, 344), (692, 648), (332, 648)], SOFA_X)
    poly([(368, 344), (452, 420), (392, 462), (470, 536), (388, 578),
          (440, 648), (332, 648), (318, 480)], SOFA_D)   # left torn flap
    poly([(656, 344), (572, 420), (632, 462), (554, 536), (636, 578),
          (584, 648), (692, 648), (706, 480)], SOFA_D)   # right torn flap
    stroke([(368, 344), (452, 420), (392, 462), (470, 536), (388, 578),
            (440, 648)], 6, INK)
    stroke([(656, 344), (572, 420), (632, 462), (554, 536), (636, 578),
            (584, 648)], 6, INK)
    for i in range(7):                                # burst seam stitches
        y = 368 + i * 40
        line(392, y, 420, y + 18, 6, CREAM)
        line(632, y, 604, y + 18, 6, CREAM)

    # seat base + intact side seat cushions
    outlined_rrect(150, 672, 724, 168, 36, SOFA_D, 6)
    outlined_rrect(176, 640, 216, 104, 34, SOFA_L, 5)
    outlined_rrect(632, 640, 216, 104, 34, SOFA_L, 5)
    ellipse(512, 712, 168, 58, SOFA_X)                # exploded seat cavity

    # arms
    outlined_rrect(74, 520, 148, 330, 58, SOFA, 6)
    outlined_rrect(802, 520, 148, 330, 58, SOFA, 6)
    ellipse(148, 540, 66, 34, SOFA_L)
    ellipse(876, 540, 66, 34, SOFA_L)
    rect(150, 842, 26, 52, BROWN)                     # legs
    rect(848, 842, 26, 52, BROWN)

    # fluff already settled on arms / side cushions
    puff(150, 512, 52)
    puff(884, 500, 58)
    puff(268, 646, 62)
    puff(756, 640, 66)
    puff(330, 560, 44)
    puff(700, 548, 46)
    # a torn-off fabric scrap draped over the left arm, stitching showing
    poly([(84, 552), (150, 534), (216, 554), (206, 634), (176, 608),
          (156, 652), (130, 612), (102, 644), (86, 606)], SOFA_D)
    stroke([(84, 552), (150, 534), (216, 554), (206, 634), (176, 608),
            (156, 652), (130, 612), (102, 644), (86, 606)], 5, INK,
           closed=True)
    for i in range(4):
        line(112 + i * 24, 574, 124 + i * 24, 590, 5, CREAM)

    # airborne stuffing, still drifting down
    for cx, cy, s in ((150, 330, 30), (250, 250, 24), (360, 180, 20),
                      (700, 200, 22), (820, 300, 30), (910, 420, 26),
                      (96, 470, 22), (640, 120, 18), (300, 420, 20),
                      (742, 430, 20)):
        speck(cx, cy, s)

    # ---- the dog, planted proudly in the wreckage ----
    # tail curling out to the right, wagging with pride
    curve((640, 760), (790, 800), (846, 700), 64, INK)
    curve((640, 760), (790, 800), (846, 700), 50, GOLD)
    curve((700, 782), (800, 786), (842, 716), 26, GOLD_L)
    for i, r in enumerate((26, 42, 58)):              # wag arcs
        pts = [(838 + r * math.cos(a), 694 + r * math.sin(a))
               for a in [x / 10 for x in range(-12, 3)]]
        stroke(pts, 6, GOLD_D)

    # haunches + torso
    outlined_ellipse(388, 742, 118, 104, GOLD, 6)
    outlined_ellipse(636, 742, 118, 104, GOLD, 6)
    outlined_ellipse(512, 618, 168, 196, GOLD, 6)
    ellipse(512, 648, 100, 152, CREAM)                # chest
    curve((452, 540), (512, 590), (572, 540), 8, GOLD_D)   # chest feathering
    curve((446, 610), (512, 662), (578, 610), 8, GOLD_D)

    # front legs, ramrod straight, paws planted
    outlined_rrect(420, 616, 62, 208, 30, GOLD, 6)
    outlined_rrect(542, 616, 62, 208, 30, GOLD, 6)
    outlined_ellipse(451, 830, 52, 30, GOLD_L, 5)
    outlined_ellipse(573, 830, 52, 30, GOLD_L, 5)
    for px in (451, 573):
        line(px - 18, 816, px - 18, 838, 5, BROWN)
        line(px + 18, 816, px + 18, 838, 5, BROWN)

    # ears, long and unbothered
    outlined_ellipse(366, 398, 60, 132, GOLD_D, 6)
    outlined_ellipse(658, 398, 60, 132, GOLD_D, 6)
    curve((366, 320), (340, 420), (372, 500), 8, BROWN)
    curve((658, 320), (684, 420), (652, 500), 8, BROWN)

    # head
    outlined_ellipse(512, 368, 158, 142, GOLD, 6)
    ellipse(512, 300, 120, 74, GOLD_L)                # forehead light
    # muzzle
    ellipse(512, 440, 92, 64, CREAM)
    outlined_ellipse(512, 408, 40, 28, INK, 0)        # nose
    ellipse(498, 398, 13, 8, (120, 118, 128))         # nose shine
    line(512, 434, 512, 456, 6, BROWN)
    curve((512, 456), (486, 474), (458, 464), 7, BROWN)   # flat, smug mouth
    curve((512, 456), (540, 476), (570, 458), 7, BROWN)   # ...with a smirk

    # deadpan half-lidded side-eye, staring down the viewer
    for ex in (448, 576):
        ellipse(ex, 352, 27, 31, (255, 255, 255))
        ellipse(ex + 9, 356, 15, 19, INK)            # pupils slid sideways
        ellipse(ex + 14, 348, 5, 6, FLUFF)
        poly([(ex - 30, 316), (ex + 30, 316), (ex + 30, 344),
              (ex - 30, 344)], GOLD_L)                # heavy lids
        line(ex - 30, 344, ex + 30, 344, 8, BROWN)    # lid line
    curve((414, 300), (448, 282), (484, 298), 9, BROWN)   # innocent brows
    curve((540, 298), (576, 282), (610, 300), 9, BROWN)

    # collar + tag
    curve((424, 500), (512, 548), (600, 500), 30, RED)
    outlined_ellipse(512, 544, 22, 22, TAG, 4)

    # evidence: fluff worn as a hat, fluff on one ear
    puff(468, 228, 54)
    puff(656, 300, 34)

    # exploded cushion petals flaring out either side of the dog, burst
    # seam stitching on show -- the wreckage he is sitting in, unmissable
    for sgn in (-1, 1):
        cx = 512 + sgn * 196
        petal = [(cx, 540), (cx + sgn * 74, 596), (cx + sgn * 30, 622),
                 (cx + sgn * 88, 682), (cx + sgn * 26, 700),
                 (cx + sgn * 62, 762), (cx - sgn * 30, 742),
                 (cx - sgn * 44, 620)]
        poly(petal, SOFA_D)
        stroke(petal, 6, INK, closed=True)
        for i in range(4):
            y = 584 + i * 44
            line(cx + sgn * 6, y, cx + sgn * 34, y + 20, 6, CREAM)
        puff(cx + sgn * 52, 560, 40)                  # stuffing spilling out

    # front drift of stuffing burying the seat, paw resting on a trophy puff
    puff(352, 812, 78)
    puff(512, 848, 92)
    puff(676, 812, 78)
    puff(573, 792, 46)                                # under the right paw
    outlined_ellipse(573, 772, 50, 28, GOLD_L, 5)     # paw on top, claiming it
    line(555, 758, 555, 780, 5, BROWN)
    line(591, 758, 591, 780, 5, BROWN)
    outlined_ellipse(451, 806, 50, 28, GOLD_L, 5)     # left paw, planted too
    line(433, 792, 433, 814, 5, BROWN)
    line(469, 792, 469, 814, 5, BROWN)

    # floor drifts framing the scene
    puff(120, 930, 96)
    puff(300, 972, 72)
    puff(724, 972, 76)
    puff(908, 926, 100)
    speck(512, 972, 30)
    speck(196, 850, 26)
    speck(836, 856, 28)

    # the denial, delivered flat
    poly([(648, 196), (700, 252), (596, 214)], FLUFF)       # bubble tail
    stroke([(648, 196), (700, 252)], 6, INK)
    stroke([(596, 214), (648, 196)], 6, INK)
    outlined_rrect(600, 52, 372, 156, 52, FLUFF, 6)
    text(786, 78, "WHAT", 7)
    text(786, 140, "CUSHION?", 7)


def write_png(path):
    # box downsample 2x2
    out = bytearray(1024 * 1024 * 3)
    for y in range(1024):
        r0 = (2 * y) * W * 3
        r1 = (2 * y + 1) * W * 3
        o = y * 1024 * 3
        for x in range(1024):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            out[o] = (fb[i0] + fb[i0 + 3] + fb[i1] + fb[i1 + 3]) >> 2
            out[o + 1] = (fb[i0 + 1] + fb[i0 + 4] + fb[i1 + 1] + fb[i1 + 4]) >> 2
            out[o + 2] = (fb[i0 + 2] + fb[i0 + 5] + fb[i1 + 2] + fb[i1 + 5]) >> 2
            o += 3
    raw = b"".join(b"\x00" + bytes(out[y * 3072:(y + 1) * 3072])
                   for y in range(1024))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def main():
    draw()
    try:
        os.makedirs("/output", exist_ok=True)
        out_dir = "/output"
    except OSError:
        out_dir = "."
    write_png(os.path.join(out_dir, "entry.png"))


if __name__ == "__main__":
    main()
