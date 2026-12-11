#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

A pure-stdlib raster illustration, drawn at 2x and box-downscaled for
anti-aliasing, then encoded as a 1024x1024 PNG with a hand-written encoder.

The scene: inside a dark fridge lit by its bulb, the leftovers hold their
secret 3 a.m. meeting. A tub of leftover spaghetti presides with a gavel,
a milk carton stands guard with a flashlight, and the beam catches a cake
slice -- bite already taken, sunglasses on, crumbs trailing -- trying to
sneak away. Eggs watch from their carton like an audience.
"""
import math
import os
import struct
import zlib

SIZE = 1024
SS = 2                      # supersampling factor
W = SIZE * SS
H = SIZE * SS


def C(hexstr):
    h = hexstr.lstrip('#')
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self):
        self.px = bytearray(W * H * 3)

    def blend(self, x, y, color, alpha=1.0):
        if 0 <= x < W and 0 <= y < H:
            i = (y * W + x) * 3
            if alpha >= 1.0:
                self.px[i:i + 3] = bytes(color)
            elif alpha > 0.0:
                a = alpha
                b = 1.0 - a
                self.px[i] = int(color[0] * a + self.px[i] * b)
                self.px[i + 1] = int(color[1] * a + self.px[i + 1] * b)
                self.px[i + 2] = int(color[2] * a + self.px[i + 2] * b)

    def vgradient(self, x0, y0, x1, y1, top, bottom):
        x0, y0, x1, y1 = (int(v * SS) for v in (x0, y0, x1, y1))
        span = max(1, y1 - y0)
        for y in range(max(0, y0), min(H, y1)):
            t = (y - y0) / span
            col = bytes(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
            row = col * (min(W, x1) - max(0, x0))
            i = (y * W + max(0, x0)) * 3
            self.px[i:i + len(row)] = row

    def rect(self, x0, y0, x1, y1, color, alpha=1.0):
        x0, y0, x1, y1 = (int(round(v * SS)) for v in (x0, y0, x1, y1))
        if alpha >= 1.0:
            col = bytes(color) * (x1 - x0)
            for y in range(y0, y1):
                i = (y * W + x0) * 3
                self.px[i:i + len(col)] = col
        else:
            for y in range(y0, y1):
                for x in range(x0, x1):
                    self.blend(x, y, color, alpha)

    def rrect(self, x0, y0, x1, y1, r, color, alpha=1.0):
        """Rounded rectangle via signed-distance test in its bbox."""
        X0, Y0, X1, Y1 = (int(round(v * SS)) for v in (x0, y0, x1, y1))
        R = r * SS
        cx0, cy0, cx1, cy1 = X0 + R, Y0 + R, X1 - R, Y1 - R
        for y in range(Y0, Y1):
            for x in range(X0, X1):
                dx = max(cx0 - x, 0, x - cx1)
                dy = max(cy0 - y, 0, y - cy1)
                if dx * dx + dy * dy <= R * R:
                    self.blend(x, y, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        CX, CY, RX, RY = cx * SS, cy * SS, rx * SS, ry * SS
        for y in range(int(CY - RY), int(CY + RY) + 1):
            t = (y - CY) / RY
            if abs(t) > 1:
                continue
            half = RX * math.sqrt(1 - t * t)
            xa, xb = int(CX - half), int(CX + half)
            if alpha >= 1.0:
                col = bytes(color) * (xb - xa + 1)
                i = (y * W + xa) * 3
                self.px[i:i + len(col)] = col
            else:
                for x in range(xa, xb + 1):
                    self.blend(x, y, color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def ring(self, cx, cy, r, width, color, alpha=1.0):
        CX, CY, R, WD = cx * SS, cy * SS, r * SS, width * SS
        for y in range(int(CY - R - WD), int(CY + R + WD) + 1):
            for x in range(int(CX - R - WD), int(CX + R + WD) + 1):
                d = math.hypot(x - CX, y - CY)
                if abs(d - R) <= WD / 2:
                    self.blend(x, y, color, alpha)

    def polygon(self, pts, color, alpha=1.0):
        P = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in P]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            for i in range(len(P)):
                x1, y1 = P[i]
                x2, y2 = P[(i + 1) % len(P)]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    nodes.append(x1 + (y - y1) / (y2 - y1) * (x2 - x1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                xa, xb = int(nodes[i]), int(nodes[i + 1])
                if alpha >= 1.0:
                    col = bytes(color) * (xb - xa + 1)
                    j = (y * W + xa) * 3
                    self.px[j:j + len(col)] = col
                else:
                    for x in range(xa, xb + 1):
                        self.blend(x, y, color, alpha)

    def line(self, x0, y0, x1, y1, width, color, alpha=1.0):
        """Thick line with round caps (a capsule)."""
        X0, Y0, X1, Y1 = x0 * SS, y0 * SS, x1 * SS, y1 * SS
        R = width * SS / 2
        dx, dy = X1 - X0, Y1 - Y0
        length2 = dx * dx + dy * dy or 1
        for y in range(int(min(Y0, Y1) - R), int(max(Y0, Y1) + R) + 1):
            for x in range(int(min(X0, X1) - R), int(max(X0, X1) + R) + 1):
                t = max(0.0, min(1.0, ((x - X0) * dx + (y - Y0) * dy) / length2))
                if math.hypot(x - (X0 + t * dx), y - (Y0 + t * dy)) <= R:
                    self.blend(x, y, color, alpha)

    def arc(self, cx, cy, r, a0, a1, width, color, alpha=1.0):
        steps = max(8, int(abs(a1 - a0) * r / 4))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + r * math.cos(a), cy + r * math.sin(a))
            if prev:
                self.line(prev[0], prev[1], p[0], p[1], width, color, alpha)
            prev = p

    def glow(self, cx, cy, r, color, strength):
        CX, CY, R = cx * SS, cy * SS, r * SS
        for y in range(int(CY - R), int(CY + R) + 1):
            for x in range(int(CX - R), int(CX + R) + 1):
                d = math.hypot(x - CX, y - CY) / R
                if d < 1:
                    self.blend(x, y, color, strength * (1 - d) ** 2)


# ---------------------------------------------------------------- helpers
INK = C('#14202e')


def eyes(cv, cx, cy, dx, r, look_x=0, look_y=0, closed=False):
    for s in (-1, 1):
        ex = cx + s * dx
        if closed:
            cv.arc(ex, cy, r, math.radians(15), math.radians(165), 5, INK)
        else:
            cv.ellipse(ex, cy, r, r * 1.18, C('#ffffff'))
            cv.circle(ex + look_x, cy + look_y, r * 0.46, INK)
            cv.circle(ex + look_x + r * 0.16, cy + look_y - r * 0.16,
                      r * 0.15, C('#ffffff'))


def smile(cv, cx, cy, r, width=6, color=INK):
    cv.arc(cx, cy, r, math.radians(25), math.radians(155), width, color)


def frown(cv, cx, cy, r, width=6, color=INK):
    cv.arc(cx, cy + r * 0.9, r, math.radians(205), math.radians(335), width, color)


def o_mouth(cv, cx, cy, r):
    cv.ellipse(cx, cy, r * 0.8, r, INK)
    cv.ellipse(cx, cy + r * 0.35, r * 0.45, r * 0.4, C('#c94f5e'))


def shadow(cv, cx, cy, rx):
    cv.ellipse(cx, cy, rx, rx * 0.16, C('#060d18'), alpha=0.45)


def shelf(cv, y):
    cv.rect(128, y, 896, y + 10, C('#9fd4e8'), alpha=0.55)
    cv.rect(128, y + 10, 896, y + 18, C('#5b93ad'), alpha=0.8)
    cv.rect(128, y, 896, y + 3, C('#e8fbff'), alpha=0.9)


# ---------------------------------------------------------------- scene
def draw(cv):
    # dark kitchen around the fridge
    cv.vgradient(0, 0, 1024, 1024, C('#0a1122'), C('#05080f'))
    for (x, y) in [(46, 120), (978, 200), (36, 700), (986, 820), (60, 420)]:
        cv.circle(x, y, 3, C('#8fb6d9'), alpha=0.7)   # faint night specks

    # fridge body + open cavity
    cv.rrect(64, 34, 960, 990, 36, C('#c9d8e2'))
    cv.rrect(64, 34, 960, 990, 36, C('#000000'), alpha=0.0)
    cv.rrect(104, 74, 920, 950, 26, C('#17334d'))
    cv.vgradient(104, 74, 920, 950, C('#21486a'), C('#102539'))
    # side-wall shading for depth
    cv.polygon([(104, 74), (150, 120), (150, 904), (104, 950)], C('#0d2236'), alpha=0.65)
    cv.polygon([(920, 74), (874, 120), (874, 904), (920, 950)], C('#0d2236'), alpha=0.65)
    # door edge hint on the right
    cv.rrect(920, 60, 958, 964, 18, C('#aebfca'))
    cv.rrect(930, 300, 946, 560, 8, C('#7e95a5'))

    # bulb + warm glow + spotlight cone onto the meeting shelf
    cv.glow(512, 150, 430, C('#ffd98a'), 0.34)
    cv.polygon([(470, 150), (554, 150), (800, 700), (224, 700)],
               C('#ffdf9e'), alpha=0.13)
    cv.rect(486, 84, 538, 118, C('#5b6b78'))
    cv.circle(512, 148, 40, C('#ffe9b0'))
    cv.circle(512, 148, 27, C('#fff7dd'))
    for ang in (35, 75, 105, 145):
        a = math.radians(ang)
        cv.line(512 + 54 * math.cos(a), 148 + 54 * math.sin(a),
                512 + 76 * math.cos(a), 148 + 76 * math.sin(a),
                7, C('#ffd98a'), alpha=0.85)

    # wall clock: exactly 3:00
    cv.circle(798, 196, 62, C('#0d2236'))
    cv.circle(798, 196, 54, C('#f4f8fb'))
    for k in range(12):
        a = math.radians(k * 30)
        r1 = 42 if k % 3 == 0 else 46
        cv.line(798 + r1 * math.sin(a), 196 - r1 * math.cos(a),
                798 + 50 * math.sin(a), 196 - 50 * math.cos(a), 5, INK)
    cv.line(798, 196, 798, 158, 9, INK)          # minute hand up
    cv.line(798, 196, 830, 196, 11, C('#d64550'))  # hour hand at 3
    cv.circle(798, 196, 8, INK)

    # ---------------- top shelf: sleepy onlookers ----------------
    shelf(cv, 368)
    # two soda cans, one tipped over after the party
    for cx, body, band in [(196, '#e05260', '#ffd166'), (282, '#3f9db8', '#eaf6ff')]:
        shadow(cv, cx, 366, 44)
        cv.rrect(cx - 38, 238, cx + 38, 368, 12, C(body))
        cv.ellipse(cx, 240, 38, 11, C('#d9e6ee'))
        cv.rect(cx - 38, 292, cx + 38, 322, C(band))
        eyes(cv, cx, 272, 15, 10, look_x=3, look_y=2)
    # pickle jar with pickles peering out
    shadow(cv, 452, 366, 62)
    cv.rrect(396, 216, 508, 368, 16, C('#bfe6d8'), alpha=0.5)
    for px in (424, 452, 480):
        cv.rrect(px - 13, 252, px + 13, 360, 13, C('#4e9b47'))
        cv.circle(px - 4, 286, 3, C('#79c26e'))
        cv.circle(px + 5, 322, 3, C('#79c26e'))
    cv.rrect(390, 196, 514, 224, 10, C('#d64550'))
    eyes(cv, 452, 300, 17, 11, look_x=4)
    # jam jar, lid ajar, one eye open
    shadow(cv, 618, 366, 52)
    cv.rrect(570, 248, 666, 368, 16, C('#a4133c'))
    cv.rrect(570, 248, 666, 300, 16, C('#c9184a'))
    cv.polygon([(566, 252), (640, 222), (676, 240), (604, 268)], C('#ffd166'))
    eyes(cv, 618, 322, 16, 10, look_x=-3, look_y=2)

    # ---------------- hero shelf: the meeting ----------------
    shelf(cv, 700)

    # flashlight beam (behind the cast, over the back wall)
    cv.polygon([(720, 542), (338, 478), (338, 646)], C('#ffd76a'), alpha=0.22)
    cv.ellipse(336, 562, 18, 86, C('#ffe9a8'), alpha=0.20)

    # --- cake slice, caught sneaking (left) ---
    shadow(cv, 238, 698, 104)
    # crumb trail behind it
    for (x, y, r) in [(352, 690, 7), (386, 682, 5), (414, 692, 6), (448, 684, 4)]:
        cv.circle(x, y, r, C('#e8b06a'))
    # sponge wedge with a bite taken out of the top corner
    cv.polygon([(146, 700), (146, 520), (332, 612), (332, 700)], C('#f6c177'))
    cv.polygon([(146, 700), (146, 520), (332, 612), (332, 700)], C('#000000'), alpha=0.0)
    cv.polygon([(146, 600), (332, 660), (332, 700), (146, 700)], C('#e89b4e'))
    cv.polygon([(146, 556), (332, 636), (332, 660), (146, 600)], C('#fff1d6'))
    # frosting cap + cherry, bite scallops cut into the tall edge
    cv.polygon([(146, 520), (332, 612), (332, 640), (146, 552)], C('#ff8fab'))
    # bite scallops centred inside the frosting edge, painted wall-colour
    for (bx, by, br) in [(172, 556, 20), (198, 568, 15), (160, 582, 14)]:
        cv.circle(bx, by, br, C('#43586c'))
    cv.circle(268, 586, 24, C('#d90429'))
    cv.circle(260, 578, 7, C('#ff8fa3'))
    cv.line(268, 564, 284, 540, 6, C('#2d6a4f'))
    # sunglasses + guilty grin, arms up
    cv.line(168, 640, 128, 576, 13, INK)
    cv.line(308, 656, 348, 592, 13, INK)
    cv.circle(126, 572, 13, C('#f6c177'))
    cv.circle(350, 588, 13, C('#f6c177'))
    cv.rrect(176, 612, 228, 644, 12, INK)
    cv.rrect(240, 624, 292, 656, 12, INK)
    cv.line(228, 626, 240, 634, 8, INK)
    cv.line(186, 620, 206, 620, 6, C('#9fd4e8'))
    cv.line(250, 632, 270, 632, 6, C('#9fd4e8'))
    smile(cv, 238, 656, 17, width=7)

    # --- chairman: tub of leftover spaghetti with a gavel (centre) ---
    shadow(cv, 512, 698, 118)
    # raised gavel arm (behind tub rim)
    cv.line(606, 566, 668, 486, 16, C('#e8b06a'))
    cv.line(668, 486, 700, 438, 13, C('#8a5a33'))
    cv.rrect(664, 398, 736, 442, 12, C('#a9713f'))
    cv.rect(664, 412, 736, 428, C('#8a5a33'))
    # tub body, slightly translucent, spaghetti inside
    cv.polygon([(420, 540), (604, 540), (584, 700), (440, 700)], C('#dceef5'))
    cv.polygon([(432, 572), (592, 572), (580, 700), (444, 700)], C('#f2c14e'))
    for i in range(9):  # noodle strands
        x = 452 + i * 15
        cv.arc(x, 640, 26, math.radians(200), math.radians(340), 6, C('#e8a93c'))
    cv.circle(472, 672, 13, C('#c0392b'))   # meatballs, low in the tub
    cv.circle(556, 680, 11, C('#c0392b'))
    cv.rrect(408, 518, 616, 552, 14, C('#ff8fab'))  # lid pushed up like a hat brim
    # spaghetti hair spilling over the rim
    for i, x in enumerate(range(438, 596, 22)):
        drop = 34 + (18 if i % 2 else 0)
        cv.arc(x, 540, 12, math.radians(0), math.radians(180), 7, C('#f6d365'))
        cv.line(x - 12, 540, x - 12, 540 + drop, 7, C('#f6d365'))
    # bossy face
    eyes(cv, 512, 600, 30, 17, look_x=-5, look_y=1)
    cv.line(462, 566, 496, 578, 9, INK)     # angled brows
    cv.line(562, 566, 528, 578, 9, INK)
    frown(cv, 512, 648, 20, width=8)
    # other arm pointing at the cake
    cv.line(424, 596, 366, 560, 16, C('#e8b06a'))
    cv.circle(362, 558, 13, C('#e8b06a'))

    # --- milk carton guard with flashlight (right) ---
    shadow(cv, 796, 698, 88)
    cv.polygon([(724, 700), (724, 508), (796, 446), (868, 508), (868, 700)],
               C('#f4f8fb'))
    cv.polygon([(724, 508), (796, 446), (868, 508)], C('#dbe9f2'))
    cv.rect(760, 442, 832, 466, C('#3f7fbf'))          # cap / seal
    cv.rect(724, 596, 868, 652, C('#3f7fbf'))          # label band
    cv.circle(796, 624, 19, C('#ffffff'))
    cv.ellipse(796, 628, 10, 8, C('#3f7fbf'))          # cow spot on the label
    # guard cap brim + stern face
    cv.rrect(736, 492, 856, 516, 10, C('#274b73'))
    eyes(cv, 796, 552, 27, 15, look_x=-6)
    cv.line(752, 524, 782, 534, 8, INK)
    cv.line(840, 524, 810, 534, 8, INK)
    cv.line(776, 584, 816, 584, 8, INK)                # flat, unimpressed mouth
    # arm + flashlight aimed at the cake
    cv.line(732, 592, 706, 560, 17, C('#dbe9f2'))
    cv.polygon([(676, 522), (726, 536), (718, 574), (670, 560)], C('#37474f'))
    cv.polygon([(676, 522), (692, 526), (686, 564), (670, 560)], C('#546e7a'))
    cv.ellipse(674, 541, 9, 19, C('#fff3c4'))
    cv.circle(712, 566, 12, C('#dbe9f2'))
    cv.line(862, 600, 892, 648, 17, C('#dbe9f2'))      # other arm akimbo-ish

    # ---------------- bottom shelf: the audience ----------------
    shelf(cv, 916)
    # cheese wedge in a party hat (left)
    shadow(cv, 218, 914, 76)
    cv.polygon([(146, 916), (146, 812), (292, 916)], C('#ffd23f'))
    cv.polygon([(146, 916), (292, 916), (292, 884), (146, 812)], C('#f4b942'))
    for (hx, hy, hr) in [(172, 888, 11), (268, 902, 9), (196, 906, 7)]:
        cv.circle(hx, hy, hr, C('#e09f3e'))
    cv.polygon([(150, 832), (184, 748), (218, 852)], C('#e05260'))  # party hat
    cv.circle(184, 744, 13, C('#ffd166'))
    eyes(cv, 230, 868, 17, 11, look_x=4, look_y=-3)
    o_mouth(cv, 230, 898, 9)

    # egg carton audience (centre)
    shadow(cv, 512, 914, 170)
    for i in range(6):
        ex = 392 + i * 48
        bob = -8 if i % 2 else 0
        cv.ellipse(ex, 838 + bob, 27, 34, C('#fdf6ec'))
        eyes(cv, ex, 834 + bob, 11, 7.5, look_x=-2, look_y=-3)
        if i in (1, 4):
            o_mouth(cv, ex, 856 + bob, 6)
    cv.polygon([(348, 862), (676, 862), (656, 916), (368, 916)], C('#c8a165'))
    for i in range(6):
        cv.line(392 + i * 48, 868, 392 + i * 48, 910, 5, C('#a97f4c'))

    # carrot asleep on the job (right), dreaming of the sun
    shadow(cv, 806, 914, 70)
    cv.polygon([(762, 816), (850, 816), (806, 916)], C('#f4842c'))
    for (lx, ly, lw) in [(778, 852, 26), (792, 880, 20)]:
        cv.line(lx, ly, lx + lw, ly, 6, C('#d96a1e'))
    for dx in (-22, 0, 22):   # leafy top
        cv.line(806, 818, 806 + dx, 764, 11, C('#43aa5b'))
        cv.circle(806 + dx, 760, 12, C('#43aa5b'))
    eyes(cv, 806, 846, 15, 9, closed=True)
    smile(cv, 806, 856, 12, width=5)
    # floating Zzz as simple strokes
    for (zx, zy, s) in [(856, 812, 10), (872, 782, 13), (884, 744, 16)]:
        cv.line(zx - s, zy - s, zx + s, zy - s, 6, C('#9fd4e8'), alpha=0.9)
        cv.line(zx + s, zy - s, zx - s, zy + s, 6, C('#9fd4e8'), alpha=0.9)
        cv.line(zx - s, zy + s, zx + s, zy + s, 6, C('#9fd4e8'), alpha=0.9)

    # crisper drawer line under the bottom shelf
    cv.rrect(150, 928, 874, 944, 8, C('#0d2236'), alpha=0.55)


# ---------------------------------------------------------------- output
def downscale(px):
    out = bytearray(SIZE * SIZE * 3)
    stride = W * 3
    for y in range(SIZE):
        r0 = (2 * y) * stride
        r1 = r0 + stride
        o = y * SIZE * 3
        for x in range(SIZE):
            i0 = r0 + x * 6
            i1 = r1 + x * 6
            j = o + x * 3
            out[j] = (px[i0] + px[i0 + 3] + px[i1] + px[i1 + 3]) >> 2
            out[j + 1] = (px[i0 + 1] + px[i0 + 4] + px[i1 + 1] + px[i1 + 4]) >> 2
            out[j + 2] = (px[i0 + 2] + px[i0 + 5] + px[i1 + 2] + px[i1 + 5]) >> 2
    return out


def encode_png(rgb):
    def chunk(tag, data):
        return (struct.pack('>I', len(data)) + tag + data
                + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff))
    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    ihdr = struct.pack('>IIBBBBB', SIZE, SIZE, 8, 2, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr)
            + chunk(b'IDAT', zlib.compress(bytes(raw), 9))
            + chunk(b'IEND', b''))


def main():
    cv = Canvas()
    draw(cv)
    png = encode_png(downscale(cv.px))

    # self-check against the gate: signature, 1024x1024 IHDR, <= 1 MiB
    assert png[:8] == b'\x89PNG\r\n\x1a\n', 'not a PNG'
    w, h = struct.unpack('>II', png[16:24])
    assert (w, h) == (SIZE, SIZE), f'wrong size {w}x{h}'
    assert len(png) <= 1024 * 1024, f'too large: {len(png)} bytes'

    out_dir = os.environ.get('MAKEFUN_OUTPUT_DIR', '/output')
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, 'entry.png')
    with open(path, 'wb') as f:
        f.write(png)
    os.chmod(path, 0o644)
    print(f'wrote {path}: {w}x{h}, {len(png)} bytes')


if __name__ == '__main__':
    main()
