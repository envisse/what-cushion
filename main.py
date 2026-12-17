"""Draws one editorial cartoon: a golden retriever who has no idea what cushion you mean.

Standard library only. A small scanline rasteriser (non-zero winding, anti-aliased)
paints flat shapes and brush-like ink lines, then writes /output/entry.png.
"""
import math
import os
import random
import struct
import zlib

SIZE = 1024
SUB = 5  # sub-scanlines per pixel row

INK = (29, 24, 43)
WALL = (62, 158, 152)
WALL_LIGHT = (84, 178, 170)
FLOOR = (36, 92, 99)
SOFA = (201, 66, 58)
SOFA_DARK = (158, 44, 48)
CUSHION = (58, 104, 190)
CUSHION_DARK = (38, 72, 146)
LINING = (142, 182, 236)
HOLE = (24, 26, 66)
GOLD = (247, 178, 66)
GOLD_DARK = (222, 136, 42)
CREAM = (255, 229, 170)
WHITE = (255, 255, 255)
FLUFF_SHADE = (205, 224, 236)

canvas = bytearray(bytes(WALL) * (SIZE * SIZE))


# ---------- rasteriser ----------

def spans_of(contours):
    """Map each sub-scanline to its filled [x0, x1] spans under the non-zero rule."""
    rows = {}
    for pts in contours:
        n = len(pts)
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            if y0 == y1:
                continue
            wind = 1
            if y0 > y1:
                x0, y0, x1, y1, wind = x1, y1, x0, y0, -1
            first = max(0, math.ceil(y0 * SUB - 0.5))
            last = min(SIZE * SUB - 1, math.ceil(y1 * SUB - 0.5) - 1)
            slope = (x1 - x0) / (y1 - y0)
            for s in range(first, last + 1):
                rows.setdefault(s, []).append((x0 + ((s + 0.5) / SUB - y0) * slope, wind))
    out = {}
    for s, hits in rows.items():
        hits.sort()
        spans, level, start = [], 0, 0.0
        for x, wind in hits:
            if level == 0:
                start = x
            level += wind
            if level == 0 and x > start:
                a, b = max(0.0, start), min(float(SIZE), x)
                if b > a:
                    spans.append((a, b))
        out[s] = spans
    return out


def intersect(a, b):
    out = {}
    for s, left in a.items():
        right = b.get(s)
        if right:
            hit = [(max(p, r), min(q, t)) for p, q in left for r, t in right if min(q, t) > max(p, r)]
            if hit:
                out[s] = hit
    return out


def fill(contours, color, alpha=1.0, clip=None):
    spans = spans_of(contours)
    if clip is not None:
        spans = intersect(spans, spans_of(clip))
    lines = {}
    for s, items in spans.items():
        lines.setdefault(s // SUB, []).extend(items)
    solid = bytes(color)
    for y, items in lines.items():
        step, part = {}, {}
        for a, b in items:
            ia, ib = int(a), int(b)
            if ia == ib:
                part[ia] = part.get(ia, 0.0) + b - a
                continue
            part[ia] = part.get(ia, 0.0) + ia + 1 - a
            part[ib] = part.get(ib, 0.0) + b - ib
            step[ia + 1] = step.get(ia + 1, 0) + 1
            step[ib] = step.get(ib, 0) - 1
        marks = set(step) | set(part) | {x + 1 for x in part}
        marks = sorted(marks)
        level = 0
        for i, x in enumerate(marks):
            level += step.get(x, 0)
            end = marks[i + 1] if i + 1 < len(marks) else x + 1
            cover = min(1.0, (level + part.get(x, 0.0)) / SUB) * alpha
            if x >= SIZE or cover <= 0.002:
                continue
            end = min(end, SIZE)
            base = (y * SIZE + x) * 3
            if cover > 0.998:
                canvas[base:base + (end - x) * 3] = solid * (end - x)
                continue
            for p in range(base, base + (end - x) * 3, 3):
                for c in range(3):
                    canvas[p + c] = int(canvas[p + c] + (color[c] - canvas[p + c]) * cover + 0.5)


# ---------- geometry ----------

def smooth(points, closed=True, steps=10):
    """Catmull-Rom curve through the points."""
    n = len(points)
    out = []
    for i in range(n if closed else n - 1):
        if closed:
            p = [points[(i + k) % n] for k in (-1, 0, 1, 2)]
        else:
            p = [points[min(max(i + k, 0), n - 1)] for k in (-1, 0, 1, 2)]
        for j in range(steps):
            t = j / steps
            out.append(tuple(
                0.5 * (2 * p[1][d] + (p[2][d] - p[0][d]) * t
                       + (2 * p[0][d] - 5 * p[1][d] + 4 * p[2][d] - p[3][d]) * t * t
                       + (3 * p[1][d] - p[0][d] - 3 * p[2][d] + p[3][d]) * t ** 3)
                for d in (0, 1)))
    if not closed:
        out.append(points[-1])
    return out


def ellipse(cx, cy, rx, ry, turn=0.0, n=40):
    c, s = math.cos(turn), math.sin(turn)
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((cx + x * c - y * s, cy + x * s + y * c))
    return out


def rounded(x0, y0, x1, y1, r):
    out = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(9):
            a = math.radians(a0 + i * 90 / 8)
            out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return out


def mirror(points, axis=512):
    return [(2 * axis - x, y) for x, y in points]


def area(pts):
    return sum(pts[i - 1][0] * pts[i][1] - pts[i][0] * pts[i - 1][1] for i in range(len(pts)))


def brush(path, widths, closed=False):
    """Contours of a stroke whose width changes along the path, all wound the same way."""
    out = []
    n = len(path)
    for i in range(n if closed else n - 1):
        (x0, y0), (x1, y1) = path[i], path[(i + 1) % n]
        w0, w1 = widths[i] / 2, widths[(i + 1) % n] / 2
        d = math.hypot(x1 - x0, y1 - y0)
        if d < 1e-6:
            continue
        nx, ny = (y0 - y1) / d, (x1 - x0) / d
        quad = [(x0 + nx * w0, y0 + ny * w0), (x1 + nx * w1, y1 + ny * w1),
                (x1 - nx * w1, y1 - ny * w1), (x0 - nx * w0, y0 - ny * w0)]
        out.append(quad if area(quad) > 0 else quad[::-1])
    for (x, y), w in zip(path, widths):
        if w > 1.5:
            out.append(ellipse(x, y, w / 2, w / 2, n=10))
    return out


def outline(path, w=8.0, color=INK):
    """Closed ink line, heavier on the lower right the way a brush pen would leave it."""
    sign = 1 if area(path) > 0 else -1
    n = len(path)
    widths = []
    for i in range(n):
        dx, dy = path[(i + 1) % n][0] - path[i - 1][0], path[(i + 1) % n][1] - path[i - 1][1]
        d = math.hypot(dx, dy) or 1.0
        facing = sign * (dy * 0.5 - dx * 0.85) / d
        widths.append(w * (1 + 0.3 * facing))
    fill(brush(path, widths, True), color)


def line(points, w=7.0, color=INK, taper=True, curve=True):
    path = smooth(points, False) if curve else points
    n = len(path) - 1
    widths = [w * (0.3 + 0.7 * math.sin(math.pi * i / n) ** 0.6 if taper and 0 < i < n else (0.3 if taper else 1))
              for i in range(n + 1)]
    fill(brush(path, widths), color)


def shape(path, color, w=8.0, shade=None, shade_color=None):
    fill([path], color)
    if shade:
        fill(shade, shade_color, clip=[path])
    if w:
        outline(path, w)


def tufted(points, depth, every=3):
    """Closed curve whose edge breaks into pointed locks of fur."""
    path = smooth(points, True, 9)
    sign = 1 if area(path) > 0 else -1
    n = len(path)
    out = []
    for i in range(0, n):
        x, y = path[i]
        if i % every == 0:
            dx, dy = path[(i + 1) % n][0] - path[i - 1][0], path[(i + 1) % n][1] - path[i - 1][1]
            d = math.hypot(dx, dy) or 1.0
            x, y = x + sign * dy / d * depth, y - sign * dx / d * depth + depth * 0.5
        out.append((x, y))
    return out


def fluff(puffs, w=6.0, marks=False):
    """A cloud of stuffing: ink silhouette, white puffs, one cool shade along the underside."""
    fill([ellipse(x, y, r + w, r + w, n=28) for x, y, r in puffs], INK)
    body = [ellipse(x, y, r, r, n=28) for x, y, r in puffs]
    lift = 0.3 * sum(r for _, _, r in puffs) / len(puffs)
    fill(body, FLUFF_SHADE)
    fill([ellipse(x - lift * 0.4, y - lift, r, r, n=28) for x, y, r in puffs], WHITE, clip=body)
    if marks:
        for x, y, r in puffs[::3]:
            line([(x - r * 0.5, y - r * 0.1), (x - r * 0.1, y - r * 0.45), (x + r * 0.4, y - r * 0.25)], 4)


def tuft(rng, x, y, r):
    """One loose scrap of stuffing in mid-air, with a few pulled threads."""
    turn = rng.uniform(0, 6.28)
    for k in range(3):
        a = turn + k * 2.1 + rng.uniform(-0.4, 0.4)
        line([(x, y), (x + math.cos(a) * r * 1.6, y + math.sin(a) * r * 1.6),
              (x + math.cos(a + 0.35) * r * 2.3, y + math.sin(a + 0.35) * r * 2.3)], 4.5, taper=False)
    puffs = [(x, y, r)]
    for k in range(5):
        a = turn + k * 1.257
        d = r * rng.uniform(0.6, 1.05)
        puffs.append((x + math.cos(a) * d, y + math.sin(a) * d * 0.8, r * rng.uniform(0.45, 0.75)))
    fluff(puffs, 5)


def heap(rng, x0, x1, base, height, count):
    """A drift: big soft lumps that pile up in the middle and thin out at the ends."""
    puffs = []
    for i in range(count):
        t = (i + 0.5) / count
        rise = math.sin(math.pi * t) ** 0.8
        r = rng.uniform(26, 36) + 12 * rise
        x = x0 + (x1 - x0) * t
        puffs.append((x, base - r * 0.5, r))
        puffs.append((x + rng.uniform(-14, 14), base - r * 0.5 - height * rise * rng.uniform(0.6, 1.0), r * 0.9))
    return puffs


# ---------- the scene ----------

def room():
    fill([ellipse(512, 330, 430, 390, n=80)], WALL_LIGHT)
    fill([[(0, 870), (SIZE, 870), (SIZE, SIZE), (0, SIZE)]], FLOOR)
    line([(0, 870), (SIZE, 870)], 7, taper=False, curve=False)


def sofa():
    for x in (110, 860):
        shape(rounded(x, 900, x + 54, 965, 10), INK, 0)
    back = smooth([(110, 470), (150, 405), (300, 385), (512, 392), (724, 385), (874, 405), (914, 470),
                   (920, 760), (512, 790), (104, 760)])
    shape(back, SOFA, 9, [[(90, 640), (940, 640), (940, 800), (90, 800)]], SOFA_DARK)
    shape(rounded(96, 800, 928, 922, 22), SOFA, 9, [[(90, 880), (940, 880), (940, 930), (90, 930)]], SOFA_DARK)
    for side in (lambda p: p, mirror):
        seat = side(smooth([(170, 700), (250, 688), (350, 700), (358, 765), (340, 822), (250, 830), (170, 822)]))
        shape(seat, CUSHION, 8)
        arm = side(smooth([(52, 560), (90, 520), (150, 520), (190, 560), (196, 700), (192, 905), (120, 925), (56, 905),
                           (46, 700)]))
        shape(arm, SOFA, 9, [side([(150, 500), (220, 500), (220, 940), (150, 940)])], SOFA_DARK)


def spring():
    coil = []
    for i in range(90):
        t = i / 89
        a = t * 2 * math.pi * 5
        coil.append((318 - 62 * t + math.cos(a) * 25, 742 - 210 * t + math.sin(a) * 9))
    line(coil, 13, taper=False, curve=False)
    line(coil, 5, WHITE, taper=False, curve=False)


def cushion():
    body = smooth([(262, 752), (310, 722), (512, 708), (714, 722), (762, 752), (778, 820), (756, 888), (640, 906),
                   (512, 910), (384, 906), (268, 888), (246, 820)])
    shape(body, CUSHION, 10, [[(220, 874), (800, 874), (800, 930), (220, 930)]], CUSHION_DARK)
    line([(266, 782), (340, 772), (512, 768), (684, 772), (758, 782)], 5)
    # The burst: lining peeled outwards all round a ragged black hole.
    for flap in ([(352, 822), (300, 786), (290, 826), (340, 858)], [(672, 822), (726, 784), (738, 828), (684, 858)],
                 [(372, 862), (322, 884), (350, 922), (424, 884)], [(652, 862), (702, 884), (676, 924), (600, 884)]):
        shape(flap, LINING, 7)
    hole = [(338, 826), (372, 806), (384, 786), (420, 800), (452, 780), (486, 798), (520, 780), (554, 800), (590, 780),
            (622, 800), (648, 786), (658, 808), (690, 826), (662, 846), (670, 872), (630, 872), (600, 896), (556, 884),
            (512, 900), (466, 884), (424, 896), (398, 872), (356, 872), (366, 846)]
    shape(hole, HOLE, 8)


def scraps():
    """Torn upholstery lying about, the same blue as the piece in the dog's mouth."""
    for pts, thread in (([(232, 944), (276, 930), (298, 956), (270, 976), (240, 970)], [(298, 956), (318, 950), (330, 964)]),
                        ([(742, 946), (782, 934), (806, 960), (770, 980)], [(742, 946), (726, 938), (718, 950)]),
                        ([(716, 500), (742, 486), (756, 508), (730, 522)], [(730, 522), (724, 538), (734, 548)])):
        line(thread, 5, CUSHION_DARK, taper=False)
        shape(pts, CUSHION, 6)


def dog_body():
    tail = tufted([(640, 690), (720, 668), (782, 600), (806, 520), (850, 492), (868, 550), (846, 640), (780, 716),
                   (690, 744)], 15, 9)
    shape(tail, GOLD, 8, [smooth([(700, 760), (800, 700), (860, 600), (900, 620), (820, 780)])], GOLD_DARK)

    body = tufted([(436, 420), (398, 500), (380, 590), (366, 680), (384, 752), (512, 764), (640, 752), (658, 680),
                   (644, 590), (626, 500), (588, 420)], 13, 9)
    shape(body, GOLD, 9)
    for side in (lambda p: p, mirror):
        haunch = side(smooth([(392, 628), (344, 650), (322, 706), (340, 756), (400, 766), (446, 744), (448, 680)]))
        shape(haunch, GOLD, 8, [side(ellipse(384, 762, 70, 26))], GOLD_DARK)
        leg = side(smooth([(440, 560), (430, 650), (424, 728), (440, 760), (484, 760), (498, 728), (500, 650),
                           (500, 570)]))
        shape(leg, GOLD, 8, [side([(484, 560), (520, 560), (520, 770), (478, 770)])], GOLD_DARK)
        paw = side(smooth([(410, 752), (424, 728), (460, 720), (496, 730), (506, 756), (484, 774), (430, 774)]))
        shape(paw, CREAM, 8)
        for x in (444, 472):
            line(side([(x, 752), (x + 1, 772)]), 5)

    bib = [(440, 380), (424, 490), (438, 486), (436, 540), (456, 530), (460, 590), (480, 572), (494, 628),
           (512, 600), (530, 628), (544, 572), (564, 590), (568, 530), (588, 540), (586, 486), (600, 490), (584, 380)]
    shape(bib, CREAM, 6)
    for x, y in ((478, 492), (540, 500), (510, 540)):
        line([(x - 12, y), (x, y + 13), (x + 12, y - 2)], 5)


def dog_head():
    head = smooth([(512, 196), (584, 212), (630, 268), (640, 340), (604, 404), (512, 432), (420, 404), (384, 340),
                   (394, 268), (440, 212)])
    shape(head, GOLD, 9)
    crown = [(476, 206), (484, 176), (500, 194), (514, 164), (526, 194), (546, 178), (550, 208), (512, 222)]
    fill([crown], GOLD)
    line(crown[:7], 7, taper=False, curve=False)

    blaze = smooth([(512, 236), (530, 280), (556, 324), (602, 358), (590, 402), (512, 424), (434, 402), (422, 358),
                    (468, 324), (494, 280)])
    fill([blaze], CREAM)

    for side in (lambda p: p, mirror):
        ear = side(smooth([(438, 216), (388, 226), (346, 276), (334, 340), (342, 392), (356, 386), (366, 414), (384, 402),
                           (398, 412), (412, 370), (418, 310), (432, 262)]))
        shape(ear, GOLD_DARK, 9)

    # Half-closed lids and a glance to the side: nothing to see here.
    for cx in (460, 564):
        eye = ellipse(cx, 296, 31, 28)
        fill([eye], WHITE)
        fill([ellipse(cx - 13, 302, 15, 17)], INK, clip=[eye])
        fill([ellipse(cx - 18, 298, 4.5, 4.5)], WHITE)
        fill([[(cx - 40, 260), (cx + 40, 260), (cx + 40, 293), (cx - 40, 290)]], GOLD_DARK, clip=[eye])
        outline(eye, 6)
        line([(cx - 33, 290), (cx, 291), (cx + 34, 294)], 9, taper=False)
    line([(428, 252), (456, 242), (488, 250)], 13)
    line([(536, 232), (566, 212), (600, 228)], 13)

    nose = smooth([(474, 336), (494, 322), (530, 322), (550, 336), (540, 360), (512, 374), (484, 360)])
    fill([nose], INK)
    fill([ellipse(498, 335, 11, 5, -0.2)], WHITE)
    line([(512, 372), (512, 388)], 7, taper=False)
    line([(512, 388), (484, 404), (446, 392)], 8, taper=False)
    line([(512, 388), (556, 406), (598, 366)], 8, taper=False)
    line([(586, 358), (600, 364), (610, 376)], 7)
    for x, y in ((452, 366), (442, 378), (572, 372), (584, 384)):
        fill([ellipse(x, y, 3.5, 3.5, n=12)], INK)


def evidence():
    """The scrap of cushion it would rather you did not mention."""
    scrap = [(444, 392), (500, 398), (506, 432), (494, 446), (498, 468), (478, 458), (466, 482), (452, 460),
             (432, 470), (436, 436), (430, 420)]
    shape(scrap, CUSHION, 7)
    line([(452, 410), (474, 414), (494, 412)], 4, LINING)
    line([(466, 486), (460, 506), (474, 522)], 5, CUSHION_DARK, taper=False)


def halo():
    puffs = []
    for i in range(18):
        a = 2 * math.pi * i / 18
        puffs.append((512 + 92 * math.cos(a), 124 + 25 * math.sin(a), 15 + 3 * math.sin(a) + (i % 3)))
    fluff(puffs, 6)


LETTERS = {
    'W': [[(0, 0), (.22, 1), (.5, .35), (.78, 1), (1, 0)]],
    'H': [[(.1, 0), (.1, 1)], [(.9, 0), (.9, 1)], [(.1, .5), (.9, .5)]],
    'A': [[(0, 1), (.5, 0), (1, 1)], [(.2, .65), (.8, .65)]],
    'T': [[(0, 0), (1, 0)], [(.5, 0), (.5, 1)]],
    'C': [[(.95, .18), (.6, 0), (.2, .12), (.03, .5), (.2, .88), (.6, 1), (.95, .82)]],
    'U': [[(.08, 0), (.08, .65), (.25, .95), (.5, 1), (.75, .95), (.92, .65), (.92, 0)]],
    'S': [[(.92, .14), (.5, 0), (.12, .14), (.14, .4), (.5, .5), (.88, .62), (.88, .88), (.5, 1), (.06, .86)]],
    'I': [[(.5, 0), (.5, 1)]],
    'O': [[(.5, 0), (.15, .15), (.02, .5), (.15, .85), (.5, 1), (.85, .85), (.98, .5), (.85, .15), (.5, 0)]],
    'N': [[(.08, 1), (.08, 0), (.92, 1), (.92, 0)]],
    '?': [[(.1, .2), (.35, 0), (.75, .05), (.88, .28), (.5, .52), (.5, .7)], [(.5, .97), (.5, 1)]],
}


def lettering(text, cx, y, w, h, gap, weight):
    total = sum(w * (0.35 if c == 'I' else 1) + gap for c in text) - gap
    x = cx - total / 2
    for c in text:
        cw = w * (0.35 if c == 'I' else 1)
        for stroke in LETTERS[c]:
            line([(x + px * cw, y + py * h) for px, py in stroke], weight, taper=False, curve=c in 'CSUO?')
        x += cw + gap


def bubble():
    body = smooth([(690, 120), (720, 62), (830, 42), (940, 62), (978, 130), (944, 200), (830, 220), (770, 214),
                   (668, 262), (712, 190)], True, 12)
    shape(body, WHITE, 8)
    lettering('WHAT', 836, 80, 36, 44, 13, 10)
    lettering('CUSHION?', 836, 146, 23, 38, 9, 8)


def build():
    rng = random.Random(11)
    room()
    sofa()
    cushion()
    spring()
    fluff(heap(rng, 222, 440, 764, 44, 4), 6, True)
    fluff(heap(rng, 600, 800, 764, 40, 4), 6, True)
    dog_body()
    dog_head()
    evidence()
    halo()
    # Stuffing pours out of the hole and down to the floor.
    fluff([(430, 846, 22), (462, 830, 27), (505, 836, 33), (552, 828, 29), (592, 846, 24), (480, 872, 35),
           (540, 876, 37), (505, 915, 40), (560, 925, 34), (455, 930, 30)], 6, True)
    fluff(heap(rng, 330, 700, 1000, 48, 6), 6, True)
    fluff(heap(rng, 40, 200, 1004, 22, 3))
    fluff(heap(rng, 840, 1000, 1002, 26, 3))
    scraps()
    for x, y, r in ((120, 150, 20), (250, 84, 13), (268, 250, 17), (78, 330, 14), (205, 345, 20), (752, 340, 16),
                    (912, 310, 20), (960, 430, 12), (46, 470, 11), (244, 470, 13)):
        tuft(rng, x, y, r)
    fluff([(618, 232, 13), (634, 240, 11), (606, 242, 10)], 5)
    bubble()


def write_png(path):
    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        row = canvas[y * stride:(y + 1) * stride]
        raw.append(1)
        raw += row[:3]
        raw += bytes((row[i] - row[i - 3]) & 255 for i in range(3, stride))

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', SIZE, SIZE, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(bytes(raw), 9)) + chunk(b'IEND', b''))


if __name__ == '__main__':
    out = os.environ.get('MAKEFUN_OUTPUT_DIR', '/output')
    os.makedirs(out, exist_ok=True)
    build()
    write_png(os.path.join(out, 'entry.png'))
