"""Panel looks: 20 themes here (16 moving), 20 more in skins_more, and the gallery page that picks one.

Moving looks are drawn from the clock, not from stored frames, so they never
jump or repeat with a seam. Each frame is painted at twice the screen size and
scaled down, and the text and buttons sit on top as a separate sharp layer."""
import collections, ctypes, functools, math, os, sys, threading, time
import tkinter as tk
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk

SIZES = {"bar": (380, 56), "card": (210, 190), "dock": (68, 288)}
RADIUS = {"bar": 28, "card": 18, "dock": 34}
KEY = (255, 0, 255)
TAU = math.tau
ui_font = render_icon = None          # given by vexmate, see setup()


def setup(font, icon):
    global ui_font, render_icon
    ui_font, render_icon = font, icon


# name, moving, top, bottom, accent, soft button, edge
def _t(name, moving, top, bottom, accent, soft, edge, light=False):
    return dict(name=name, moving=moving, top=top, bottom=bottom, accent=accent,
                soft=soft, edge=edge, light=light)


THEMES = {
    "normal": _t("Normal", False, "#15161b", "#15161b", "#39ffb6", "#282b35", "#343846"),
    "galaxy": _t("Galaxy", True, "#1d1040", "#0c0a22", "#b48ac8", "#35265e", "#9a78c0"),
    "aurora": _t("Aurora", True, "#08192a", "#06101c", "#5cf2c4", "#16363f", "#2fbf9f"),
    "matrix": _t("Matrix", True, "#021006", "#000602", "#00ff5e", "#0b3016", "#12c455"),
    "lava": _t("Lava", True, "#330b04", "#170402", "#ff8246", "#561d0f", "#c4522a"),
    "ocean": _t("Deep Ocean", True, "#023a66", "#022647", "#45e0f0", "#0d4670", "#2aa6d0"),
    "cyberpunk": _t("Cyberpunk", True, "#1c0630", "#0e0320", "#ff2ebd", "#3d1152", "#8c9cff"),
    "gold": _t("Royal Gold", True, "#231c0f", "#100c06", "#e8c15c", "#40331c", "#c59358"),
    "sakura": _t("Sakura", True, "#ffe9f0", "#ffcfdd", "#e05a7e", "#fff6f9", "#eb93aa", True),
    "ice": _t("Ice", False, "#f6fbff", "#d6e9f8", "#1c84c6", "#ffffff", "#8fc3e6", True),
    "carbon": _t("Carbon Red", False, "#232327", "#0e0e10", "#ff3d49", "#37373e", "#c4353d"),
    "snowfall": _t("Snowfall", True, "#233a5e", "#0e1830", "#9ad4f5", "#304a70", "#7fb0d8"),
    "fireflies": _t("Fireflies", True, "#0b2418", "#04100a", "#c4ff58", "#1b3d2a", "#86c258"),
    "synthwave": _t("Synthwave", True, "#33094e", "#0e0326", "#e58090", "#521870", "#e0629c"),
    "storm": _t("Thunderstorm", True, "#232a3a", "#0e121c", "#98baff", "#353e54", "#7896d0"),
    "bubbles": _t("Bubbles", True, "#067f94", "#02405c", "#96ffe8", "#0c6478", "#62d8d0"),
    "hologram": _t("Hologram", True, "#241a44", "#141030", "#78f4ff", "#2d2a44", "#78e8f4"),
    "circuit": _t("Circuit", True, "#03201a", "#010d0b", "#38ecb8", "#0c4436", "#20b890"),
    "blackhole": _t("Black Hole", True, "#07050c", "#010102", "#eaa55c", "#251f34", "#c08048"),
    "party": _t("Party", True, "#2a1c48", "#150e28", "#ffcf40", "#46356e", "#e0a848"),
    "walnut": _t("Walnut Wood", False, "#6a4022", "#3a2010", "#e2c49c", "#55321c", "#c09060"),
}


def rgb(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def noise(n, seed):
    """n stable random numbers from 0 to 1."""
    return np.random.default_rng(seed).random(n)


# ---------------------------------------------------------------- backgrounds
class Paint:
    """One frame being painted, in panel units. Soft shapes are blended on a small
    picture, which is scaled up once before the sharp shapes are drawn."""

    def __init__(self, theme, big, w, h, s):
        self.w, self.h, self.s, self.big = w, h, s, big
        self.small = (max(48, int(w * .7)), max(32, int(h * .7)))
        self.low, self.full = gradient(theme, *self.small).copy(), None

    @property
    def img(self):
        if self.full is None:
            self.full = cv2.resize(self.low, self.big, interpolation=cv2.INTER_LINEAR)
        return self.full

    def grid(self):
        x, y = np.meshgrid(np.linspace(0, self.w, self.small[0], dtype=np.float32),
                           np.linspace(0, self.h, self.small[1], dtype=np.float32))
        return x, y

    def soft(self, alpha, colour):
        a = np.clip(alpha.astype(np.float32), 0, 1)[..., None]
        if self.full is not None:
            a = cv2.resize(a, self.big, interpolation=cv2.INTER_LINEAR)[..., None]
        target = self.low if self.full is None else self.full
        target += (np.array(rgb(colour), np.float32) - target) * a

    def layer(self):
        return np.zeros((self.big[1], self.big[0]), np.uint8)

    def put(self, mask, colour, strength=1.0):
        x, y, w, h = cv2.boundingRect(mask)          # only touch what was drawn
        if not w:
            return
        part = self.img[y:y + h, x:x + w]
        a = cv2.multiply(mask[y:y + h, x:x + w], strength / 255, dtype=cv2.CV_32F)
        keep = 1 - a
        colour = np.float32(rgb(colour))
        cv2.blendLinear(part, np.full_like(part, colour), keep, a, dst=part)

    def pt(self, x, y):                       # sub-pixel position for OpenCV
        return int(round(float(x) * self.s * 16)), int(round(float(y) * self.s * 16))

    def dot(self, mask, x, y, r, level=255, width=-1):
        cv2.circle(mask, self.pt(x, y), int(round(r * self.s * 16)), int(level),
                   width, cv2.LINE_AA, 4)

    def line(self, mask, a, b, width=1.0, level=255):
        cv2.line(mask, self.pt(*a), self.pt(*b), int(level),
                 max(1, int(round(width * self.s))), cv2.LINE_AA, 4)

    def oval(self, mask, x, y, rx, ry, angle, level=255):
        cv2.ellipse(mask, ((x * self.s, y * self.s), (2 * rx * self.s, 2 * ry * self.s), angle),
                    int(level), -1, cv2.LINE_AA)

    def glow(self, mask, colour, radius, strength=1.0):
        small = cv2.resize(mask, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA)
        small = cv2.GaussianBlur(small, (0, 0), max(.6, radius * self.s / 4))
        self.put(cv2.resize(small, (mask.shape[1], mask.shape[0])), colour, strength)

    def count(self, per_card):
        """Keep the same density on every panel shape."""
        return max(6, int(per_card * self.w * self.h / (210 * 190)))


def stars(p, t, n, seed, colour, speed):
    x, y, v, q = (noise(n, seed + i) for i in range(4))
    m = p.layer()
    for i in range(n):
        twinkle = .55 + .45 * math.sin(t * (.6 + 1.6 * v[i]) + q[i] * TAU)
        p.dot(m, (x[i] * p.w + t * speed * (.3 + v[i])) % p.w, y[i] * p.h,
              .35 + .8 * q[i] ** 3, 255 * twinkle)
    p.glow(m, colour, 2, .8)
    p.put(m, colour)


def galaxy(p, t):
    x, y = p.grid()
    for cx, cy, r, colour, phase in ((.3, .35, 55, "#6a2a9a", 0), (.75, .7, 60, "#144a8a", 2),
                                     (.6, .2, 40, "#8a2a78", 4)):
        dx = x - p.w * cx - 14 * math.sin(t * .21 + phase)
        dy = y - p.h * cy - 9 * math.cos(t * .17 + phase)
        p.soft(np.exp(-(dx * dx + dy * dy) / (r * r)) * .85, colour)
    stars(p, t, p.count(90), 1, "#ffffff", 1.4)


def aurora(p, t):
    x, y = p.grid()
    for level, amp, width, colour, speed in ((.28, .16, .17, "#18c878", .5),
                                             (.55, .20, .15, "#1590a0", -.37),
                                             (.82, .14, .2, "#2848b0", .29)):
        wave = p.h * (level + amp * np.sin(x / 47 + t * speed) +
                      amp * .5 * np.sin(x / 23 - t * speed * 1.7))
        ripple = .8 + .2 * np.sin(x / 9 + t * speed * 2)
        p.soft(np.exp(-((y - wave) / (p.h * width + 3)) ** 2) * ripple * .72, colour)


def matrix(p, t):
    columns = int(p.w // 9)
    speed, start, length = noise(columns, 2), noise(columns, 3), noise(columns, 4)
    m, head = p.layer(), p.layer()
    for i in range(columns):
        x, tail = 5 + i * 9, 25 + 50 * length[i]
        travel = p.h + tail + 20
        y = (start[i] * travel + t * (16 + 26 * speed[i])) % travel
        for j in range(int(tail // 7)):
            top = y - j * 7
            if -6 < top < p.h:
                p.line(m, (x, top), (x, top + 4), 1.6, 210 * (1 - j / (tail / 7)) ** 1.3)
        if -6 < y < p.h:
            p.line(head, (x, y), (x, y + 4), 1.6)
    p.glow(m, "#00ff5e", 2.5, .6)
    p.put(m, "#00f25a", .85)
    p.put(head, "#c8ffd8", .9)


def lava(p, t):
    x, y = p.grid()
    n = max(5, p.count(8))
    a, b, c, d = (noise(n, 10 + i) for i in range(4))
    field = np.zeros_like(x)
    for i in range(n):
        cx = p.w * a[i] + 16 * np.sin(t * (.18 + .2 * c[i]) + d[i] * TAU)
        cy = p.h * (.5 + .58 * math.sin(t * (.12 + .16 * b[i]) + c[i] * TAU))
        r = 10 + 14 * d[i]
        field += np.exp(-(((x - cx) / r) ** 2 + ((y - cy) / (r * 1.15)) ** 2))
    p.soft(np.clip((field - .25) * 1.5, 0, 1) * .75, "#8c2410")
    p.soft(np.clip((field - .75) * 1.6, 0, 1) * .8, "#d2561e")


def ocean(p, t):
    x = np.linspace(-2, p.w + 2, 90)
    for level, amp, colour, speed, length in ((.5, 4.5, "#075084", .8, 31), (.68, 5, "#0c5a8e", -1.0, 24),
                                              (.84, 3.5, "#126a9c", 1.3, 19)):
        y = p.h * level + amp * np.sin(x / length + t * speed) + 2 * np.sin(x / 11 - t * speed * .8)
        points = np.array([p.pt(a, b) for a, b in zip(x, y)] +
                          [p.pt(p.w + 2, p.h + 2), p.pt(-2, p.h + 2)], np.int32)
        m, crest = p.layer(), p.layer()
        cv2.fillPoly(m, [points], 255, cv2.LINE_AA, 4)
        cv2.polylines(crest, [points[:len(x)]], False, 255, max(1, int(p.s * .8)), cv2.LINE_AA, 4)
        p.put(m, colour, .7)
        p.put(crest, "#3ab8dc", .35)


def cyberpunk(p, t):
    x, y = p.grid()
    p.soft(np.exp(-((y - (t * 22) % (p.h + 60) + 30) / 16) ** 2) * .16, "#7a2cd0")


def gold(p, t):
    x, y = p.grid()
    travel = p.w + p.h + 200
    where = (t * 62) % travel - 100
    d = x + y * .8 - where
    p.soft(np.exp(-(d / 20) ** 2) * .28, "#d8aa50")
    p.soft(np.exp(-((d + 27) / 5) ** 2) * .2, "#ffe2a0")


def sakura(p, t):
    n = p.count(22)
    a, b, c, d = (noise(n, 20 + i) for i in range(4))
    pale, deep = p.layer(), p.layer()
    for i in range(n):
        y = (b[i] * (p.h + 16) + t * (7 + 9 * c[i])) % (p.h + 16) - 8
        x = (a[i] * p.w + t * 5 + 8 * math.sin(t * (.6 + d[i]) + c[i] * TAU)) % (p.w + 16) - 8
        flip = .45 + .55 * abs(math.sin(t * (.8 + c[i]) + d[i] * TAU))
        p.oval(pale if i % 3 else deep, x, y, 3.4 + d[i], (1.8 + d[i]) * flip,
               (t * 40 * (c[i] - .5) + a[i] * 360) % 360)
    p.put(pale, "#f493ad", .7)
    p.put(deep, "#e4688b", .7)


def ice(p, t):
    x, y = p.grid()
    p.soft(np.exp(-((x * .5 + y - p.h * .5) / 30) ** 2) * .7, "#ffffff")


def carbon(p, t):
    m = p.layer()
    for i in range(int(-p.h // 6), int(p.w // 6) + 1):
        p.line(m, (i * 6, p.h), (i * 6 + p.h, 0), 1.2)
    p.put(m, "#ffffff", .025)


def snowfall(p, t):
    n = p.count(55)
    a, b, c, d = (noise(n, 30 + i) for i in range(4))
    m = p.layer()
    for i in range(n):
        y = (b[i] * (p.h + 10) + t * (6 + 16 * c[i])) % (p.h + 10) - 5
        x = (a[i] * p.w + 6 * math.sin(t * (.4 + d[i]) + c[i] * TAU)) % p.w
        p.dot(m, x, y, .6 + 1.3 * c[i], 120 + 135 * c[i])
    p.glow(m, "#cfe8ff", 1.6, .5)
    p.put(m, "#ffffff", .9)


def fireflies(p, t):
    n = p.count(20)
    a, b, c, d = (noise(n, 40 + i) for i in range(4))
    m = p.layer()
    for i in range(n):
        x = a[i] * p.w + 13 * math.sin(t * (.2 + .3 * c[i]) + d[i] * TAU)
        y = b[i] * p.h + 10 * math.sin(t * (.25 + .3 * d[i]) + c[i] * TAU)
        light = (.5 + .5 * math.sin(t * (.7 + c[i]) + a[i] * TAU)) ** 2
        p.dot(m, x, y, 1.3, 40 + 215 * light)
    p.glow(m, "#b4ff30", 4.5, 1.0)
    p.glow(m, "#d8ff70", 1.8, .9)
    p.put(m, "#f4ffc0")


def synthwave(p, t):
    horizon = p.h * .52
    x, y = p.grid()
    p.soft(np.exp(-((y - horizon) / 13) ** 2) * .5, "#a01878")
    depth = p.h - horizon
    m = p.layer()
    for i in range(9):
        f = ((i + t * .55) % 9) / 9
        yy = horizon + depth * f * f
        p.line(m, (0, yy), (p.w, yy), .8, 60 + 195 * f)
    spread = max(16, p.w / 13)
    for i in range(-14, 15):
        p.line(m, (p.w / 2 + i * spread * .28, horizon), (p.w / 2 + i * spread * 1.5, p.h), .7, 170)
    p.glow(m, "#ff3ca8", 2.5, .55)
    p.put(m, "#ff6cc0", .8)


def storm(p, t):
    n = p.count(65)
    a, b, c = (noise(n, 50 + i) for i in range(3))
    m = p.layer()
    for i in range(n):
        span = p.h + 24
        y = (b[i] * span + t * (90 + 70 * c[i])) % span - 12
        x = (a[i] * p.w - t * 22) % (p.w + 12) - 6
        p.line(m, (x, y), (x - 2.2, y + 8 + 3 * c[i]), .6, 90 + 130 * c[i])
    since = t % 6.5                              # one gentle flash now and then
    flash = math.exp(-since * 7) + .6 * math.exp(-((since - .28) * 18) ** 2)
    x, y = p.grid()
    p.soft(np.exp(-y / (p.h * .8)) * min(1, flash) * .32, "#aec4ff")
    p.put(m, "#9ec0ff", .7)


def bubbles(p, t):
    n = p.count(24)
    a, b, c, d = (noise(n, 60 + i) for i in range(4))
    ring, fill = p.layer(), p.layer()
    for i in range(n):
        r = 1.6 + 5 * d[i] ** 2
        span = p.h + 2 * r + 6
        y = p.h + r + 3 - (b[i] * span + t * (8 + 14 * c[i])) % span
        x = a[i] * p.w + 4 * math.sin(t * (.8 + c[i]) + d[i] * TAU)
        p.dot(fill, x, y, r)
        p.dot(ring, x, y, r, 255, max(1, int(p.s * .8)))
        p.dot(ring, x - r * .35, y - r * .35, r * .2)
    p.put(fill, "#b8fff4", .14)
    p.put(ring, "#d8fffa", .7)


def hologram(p, t):
    x, y = p.grid()
    hue = ((x + y) / 190 - t * .09) % 1
    hsv = np.dstack([hue * 360, np.full_like(x, .72), np.full_like(x, .4)]).astype(np.float32)
    colours = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB) * 255
    p.low[:] = colours
    p.soft(np.exp(-(((x - y * .6 - (t * 45) % (p.w + 220) + 80) / 13) ** 2)) * .16, "#ffffff")


def circuit(p, t):
    n = p.count(17)
    a, b, c, d = (noise(n, 70 + i) for i in range(4))
    wires, pulses = p.layer(), p.layer()
    for i in range(n):
        x, y = round(a[i] * p.w / 12) * 12, round(b[i] * p.h / 12) * 12 + 4
        run, rise = 24 + 36 * c[i], (12 if d[i] > .5 else -12)
        path = [(x, y), (x + run, y), (x + run + 12, y + rise), (x + run + 30, y + rise)]
        for u, v in zip(path, path[1:]):
            p.line(wires, u, v, .7)
        p.dot(wires, *path[0], 1.7)
        p.dot(wires, *path[-1], 1.7)
        lengths = [math.dist(u, v) for u, v in zip(path, path[1:])]
        along = (t * (24 + 22 * d[i]) + c[i] * 300) % (sum(lengths) + 40)
        for u, v, size in zip(path, path[1:], lengths):
            if along <= size:
                f = along / size
                p.dot(pulses, u[0] + (v[0] - u[0]) * f, u[1] + (v[1] - u[1]) * f, 1.6)
                break
            along -= size
    p.put(wires, "#1fae88", .5)
    p.glow(pulses, "#40ffc8", 3, 1.0)
    p.put(pulses, "#d0fff0")


def blackhole(p, t):
    n = max(150, p.count(250))
    a, b, c = (noise(n, 80 + i) for i in range(3))
    cx, cy = p.w * .5, p.h * .5
    reach = math.hypot(p.w, p.h) * .52
    warm, cool = p.layer(), p.layer()
    for i in range(n):
        r = 9 + reach * a[i]
        angle = b[i] * TAU + t * 9 / (r ** .75)
        squash = .5 if p.w > p.h * 1.5 else .72
        x, y = cx + r * math.cos(angle), cy + r * squash * math.sin(angle)
        m = warm if c[i] < .65 else cool
        tail = angle - min(.34, 5 / r)                 # a short streak along the orbit
        p.line(m, (cx + r * math.cos(tail), cy + r * squash * math.sin(tail)), (x, y),
               .7, 150 - 70 * a[i])
        p.dot(m, x, y, .45 + .65 * c[i] ** 2, 255 - 100 * a[i])
    p.glow(warm, "#ff9a30", 2, .7)
    p.put(warm, "#ffc070", .9)
    p.put(cool, "#a8b8ff", .8)


def party(p, t):
    n = p.count(42)
    a, b, c, d = (noise(n, 90 + i) for i in range(4))
    colours = ("#ffcf40", "#ff6c9c", "#58d8ff", "#7cf09c", "#c49cff")
    masks = [p.layer() for _ in colours]
    for i in range(n):
        y = (b[i] * (p.h + 14) + t * (10 + 16 * c[i])) % (p.h + 14) - 7
        x = a[i] * p.w + 7 * math.sin(t * (.5 + d[i]) + c[i] * TAU)
        angle = t * (1 + 2 * c[i]) * (1 if d[i] > .5 else -1) + a[i] * TAU
        half = 2.8 * (.35 + .65 * abs(math.cos(t * 2 * d[i] + b[i] * TAU)))
        dx, dy = half * math.cos(angle), half * math.sin(angle)
        p.line(masks[i % 5], (x - dx, y - dy), (x + dx, y + dy), 1.9)
    for m, colour in zip(masks, colours):
        p.put(m, colour, .92)


def walnut(p, t):
    x, y = p.grid()
    bend = y + 5 * np.sin(x / 37) + 3 * np.sin(x / 13 + y / 29)
    p.soft((.5 + .5 * np.sin(bend / 2.6 + 2 * np.sin(bend / 11))) ** 3 * .55, "#2c1608")
    p.soft((.5 + .5 * np.sin(bend / 5.3 + x / 80)) ** 4 * .3, "#9a6438")


ART = {name: globals()[name] for name in THEMES if name != "normal"}


@functools.lru_cache(maxsize=16)
def gradient(theme, w, h):
    t = THEMES[theme]
    f = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    column = np.float32(rgb(t["top"])) * (1 - f) + np.float32(rgb(t["bottom"])) * f
    return np.repeat(column, w, axis=1)


def background(theme, style, k, now):
    w, h = SIZES[style]
    out = (int(w * k), int(h * k))
    big = (int(out[0] * 1.5), int(out[1] * 1.5))     # drawn larger, then scaled down
    paint = Paint(theme, big, w, h, big[0] / w)
    ART[theme](paint, now)
    img = cv2.resize(paint.img, out, interpolation=cv2.INTER_AREA)
    return cv2.convertScaleAbs(img)


# ------------------------------------------------------- text and buttons layer
def overlay(theme, style, k, view):
    """Everything that stays still, with a see-through background."""
    th = THEMES[theme]
    width, height = SIZES[style]
    z = k * 3
    size = (int(width * z), int(height * z))
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    light = th["light"]
    ink, dim = ("#1b1d24", "#555b68") if light else ("#ffffff", "#c4c8d4")
    soft, accent = th["soft"], th["accent"]
    on_ink = "#ffffff" if theme in ("ice", "sakura") else "#0c0e14"

    def box(x, y, w, h, r, fill):
        d.rounded_rectangle([x*z, y*z, (x+w)*z - 1, (y+h)*z - 1], radius=r*z, fill=fill)

    def text(x, y, value, size_, color=ink, anchor="mm"):
        d.text((x*z, y*z), value, font=ui_font(int(size_*z)), fill=color, anchor=anchor)

    def words(items):
        """Text straight on the moving picture gets a soft shadow, so it stays clear."""
        nonlocal img, d
        shade = Image.new("L", (size[0] // 3, size[1] // 3), 0)
        sd = ImageDraw.Draw(shade)
        for x, y, value, pt, _, anchor in items:
            sd.text((x*k, y*k), value, font=ui_font(int(pt*k)), fill=255, anchor=anchor,
                    stroke_width=max(1, int(2*k)), stroke_fill=255)
        shade = shade.filter(ImageFilter.GaussianBlur(3 * k)).resize(size, Image.BILINEAR)
        halo = Image.new("RGBA", size, (255, 255, 255, 0) if light else (0, 0, 0, 0))
        halo.putalpha(shade.point(lambda v: int(v * .7)))
        img = Image.alpha_composite(img, halo)
        d = ImageDraw.Draw(img)
        for item in items:
            text(*item)

    def disc(x, y, r, fill):
        d.ellipse([(x-r)*z, (y-r)*z, (x+r)*z, (y+r)*z], fill=fill)

    def icon(x, y, size_):
        name = "Blunder" if view["problem"] else view["icon"]
        if name:
            art = render_icon(name, int(size_*z))
            img.alpha_composite(art, (int((x - size_/2)*z), int((y - size_/2)*z)))
        else:
            disc(x, y, size_/2 - 1, dim)

    def cross(x, y, r, color):
        for dx in (-r, r):
            d.line([(x-dx)*z, (y-r)*z, (x+dx)*z, (y+r)*z], fill=color, width=int(2.2*z))

    def lamp(x, y, r):
        nonlocal img, d
        halo = Image.new("RGBA", size, (255, 200, 61, 0))
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).ellipse([(x-r-2)*z, (y-r-2)*z, (x+r+2)*z, (y+r+2)*z], fill=130)
        halo.putalpha(mask.filter(ImageFilter.GaussianBlur(3 * z)))
        img = Image.alpha_composite(img, halo)
        d = ImageDraw.Draw(img)
        disc(x, y, r, "#ffc83d")
        u, dark = r / 24, "#2b2100"
        d.ellipse([(x-9*u)*z, (y-14*u)*z, (x+9*u)*z, (y+4*u)*z], outline=dark, width=int(3*u*z))
        d.polygon([v*z for v in (x-5*u, y+2*u, x+5*u, y+2*u, x+4*u, y+9*u, x-4*u, y+9*u)],
                  fill=dark)
        box(x-4*u, y+11*u, 8*u, 3.5*u, u, dark)

    on, value = view["on"], view["eval"]
    title_ink = view["color"] or ink
    if style == "bar":
        box(10, 10, 58, 36, 18, "#f4f4f4")
        text(39, 28, value, 14, "#111111")
        icon(94, 28, 30)
        words([(116, 20, view["title"], 13, title_ink, "lm"),
               (116, 38, view["detail"], 11, dim, "lm")])
        lamp(231, 28, 21)
        box(262, 14, 48, 28, 14, soft)
        text(286, 28, "BOARD", 9)
        box(316, 14, 38, 28, 14, accent if on else soft)
        text(335, 28, "ON" if on else "OFF", 10, on_ink if on else ink)
        cross(367, 28, 5, ink)
    elif style == "card":
        words([(16, 20, "Vexmate", 12, ink, "lm"), (16, 57, value, 30, ink, "lm")])
        cross(194, 20, 4.5, ink)
        lamp(176, 59, 22)
        box(12, 90, 186, 46, 12, soft)
        icon(36, 113, 30)
        text(60, 104, view["title"], 13, view["color"] or accent, "lm")
        text(60, 122, view["detail"], 10, ink, "lm")
        box(12, 148, 90, 30, 10, soft)
        text(57, 163, "Board", 11)
        box(108, 148, 90, 30, 10, accent if on else soft)
        text(153, 163, "On" if on else "Off", 11, on_ink if on else ink)
    else:
        disc(34, 36, 23, "#f4f4f4")
        text(34, 36, value, 14, "#111111")
        icon(34, 86, 36)
        lamp(34, 138, 24)
        disc(34, 188, 17, soft)
        for gx in (26, 35):
            for gy in (180, 189):
                box(gx, gy, 7, 7, 1, ink)
        disc(34, 229, 17, accent if on else soft)
        text(34, 229, "ON" if on else "OFF", 10, on_ink if on else ink)
        cross(34, 265, 6, ink)
    return img


def outline(style, k):
    """Smooth coverage of the panel shape (0 to 255), at screen size."""
    w, h = SIZES[style]
    big = Image.new("L", (int(w * k * 4), int(h * k * 4)), 0)
    ImageDraw.Draw(big).rounded_rectangle([0, 0, big.width - 1, big.height - 1],
                                          radius=RADIUS[style] * k * 4, fill=255)
    return np.array(big.resize((int(w * k), int(h * k)), Image.LANCZOS))


def ring(style, k, inset, width):
    """A smooth edge line just inside the shape."""
    w, h = SIZES[style]
    big = Image.new("L", (int(w * k * 4), int(h * k * 4)), 0)
    a = inset * k * 4
    ImageDraw.Draw(big).rounded_rectangle(
        [a, a, big.width - 1 - a, big.height - 1 - a], radius=(RADIUS[style] - inset) * k * 4,
        outline=255, width=max(1, int(width * k * 4)))
    return np.array(big.resize((int(w * k), int(h * k)), Image.LANCZOS))


class Look:
    """Makes frames of one theme, keeping the still parts ready."""

    def __init__(self):
        self.still, self.shapes = {}, {}

    def layer(self, theme, style, k, view, pressed):
        keys = ("on", "eval", "icon", "title", "detail", "color", "problem")
        key = (theme, style, k) + tuple(view[n] for n in keys)
        entry = self.still.get(key)
        if entry is None:
            if len(self.still) > 64:
                self.still.clear()
            entry = self.still[key] = [overlay(theme, style, k, view), None]
        img, ready = entry
        if pressed:
            img, ready = press(img.copy(), style, k * 3, *pressed), None
        if ready is None:
            small = np.array(img.resize((int(SIZES[style][0] * k), int(SIZES[style][1] * k)),
                                        Image.LANCZOS))
            a = small[..., 3].astype(np.float32) / 255
            ready = (small[..., :3].copy(), a, 1 - a)
            if not pressed:
                entry[1] = ready
        return ready

    def frame(self, theme, style, k, view, now):
        """Returns the picture (RGB array) and the smooth outline of the panel."""
        if (style, k) not in self.shapes:
            soft = lambda m: m.astype(np.float32) / 255
            self.shapes[style, k] = (outline(style, k), soft(ring(style, k, 0, 1.2)),
                                     soft(ring(style, k, 1.2, 2.2)))
        shape, edge, inner = self.shapes[style, k]
        img = background(theme, style, k, now)
        line = np.empty_like(img)
        line[:] = rgb(THEMES[theme]["edge"])
        if theme == "cyberpunk":                  # a neon edge that changes colour
            mix = .5 + .5 * np.sin(np.linspace(0, TAU, img.shape[1]) - now * 2.2)[None, :, None]
            line[:] = np.float32(rgb("#ff2ebd")) * mix + np.float32(rgb("#40d8ff")) * (1 - mix)
            img = cv2.blendLinear(img, line, 1 - inner * .55, inner * .55)
        img = cv2.blendLinear(img, line, 1 - edge, edge)
        top, a, keep = self.layer(theme, style, k, view, view.get("press"))
        return cv2.blendLinear(img, top, keep, a), shape


HITS = {}


def press(img, style, z, name, t):
    """Shrink, lower and shade one button while it is being pressed."""
    hit = next((h for h in HITS.get(style, ()) if h[4] == name), None)
    if hit is None or name == "fix":
        return img
    depth = math.sin(math.pi * min(1, t))
    area = tuple(int(v * z) for v in (hit[0] - 2, hit[1] - 2, hit[2] + 2, hit[3] + 2))
    key = img.crop(area)
    size = tuple(max(1, int(v * (1 - .13 * depth))) for v in key.size)
    small = key.resize(size, Image.LANCZOS)
    alpha = small.getchannel("A")
    small = Image.alpha_composite(small, Image.new("RGBA", size, (0, 0, 0, int(65 * depth))))
    small.putalpha(alpha)
    img.paste((0, 0, 0, 0), area)
    img.alpha_composite(small, (area[0] + (key.width - size[0]) // 2,
                                area[1] + (key.height - size[1]) // 2 + int(2 * z * depth)))
    return img


def for_window(picture, shape):
    """Windows can only cut a window out with one exact see-through colour."""
    out = picture.copy()
    out[shape <= 127] = KEY
    return Image.fromarray(out)


# ----------------------------------------------------------------- the gallery
SAMPLE = dict(on=True, eval="+1.7", icon="Brilliant", title="Brilliant", detail="You  Qg8+",
              color=None, problem=False)


class Wheel:
    """Two-finger touchpad and mouse wheel, both directions. Tk on Windows misses
    sideways scrolling, so this listens to Windows itself while the page is open."""

    def __init__(self):
        self.moves, self.area, self.ok, self.thread_id = collections.deque(), (0, 0, 0, 0), False, 0
        ready = threading.Event()
        self.thread = threading.Thread(target=self.listen, args=(ready,), daemon=True)
        self.thread.start()
        ready.wait(1)

    def listen(self, ready):
        try:
            from ctypes import wintypes as w

            class Info(ctypes.Structure):
                _fields_ = [("pt", w.POINT), ("data", w.DWORD), ("flags", w.DWORD),
                            ("time", w.DWORD), ("extra", ctypes.c_size_t)]

            user = ctypes.WinDLL("user32", use_last_error=True)
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            proc_type = ctypes.WINFUNCTYPE(w.LPARAM, ctypes.c_int, w.WPARAM, w.LPARAM)
            user.SetWindowsHookExW.argtypes = [ctypes.c_int, proc_type, w.HINSTANCE, w.DWORD]
            user.SetWindowsHookExW.restype = w.HHOOK
            user.CallNextHookEx.argtypes = [w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM]
            user.CallNextHookEx.restype = w.LPARAM
            user.UnhookWindowsHookEx.argtypes = [w.HHOOK]
            kernel.GetModuleHandleW.argtypes = [w.LPCWSTR]
            kernel.GetModuleHandleW.restype = w.HMODULE

            def heard(code, message, pointer):
                if code == 0 and message in (0x020A, 0x020E):   # wheel, sideways wheel
                    info = ctypes.cast(pointer, ctypes.POINTER(Info)).contents
                    left, top, right, bottom = self.area
                    if left <= info.pt.x < right and top <= info.pt.y < bottom:
                        delta = ctypes.c_short(info.data >> 16).value
                        self.moves.append(delta if message == 0x020E else -delta)
                return user.CallNextHookEx(None, code, message, pointer)

            keep = proc_type(heard)
            hook = user.SetWindowsHookExW(14, keep, kernel.GetModuleHandleW(None), 0)
            if not hook:
                return
            self.thread_id, self.ok = kernel.GetCurrentThreadId(), True
            ready.set()
            message = w.MSG()
            while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                pass
            user.UnhookWindowsHookEx(hook)
        finally:
            ready.set()

    def stop(self):
        if self.thread_id:
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)


@functools.lru_cache(maxsize=64)
def face(size, kind):
    names = {"heavy": ("seguibli.ttf", "DejaVuSansCondensed-BoldOblique.ttf"),
             "plain": ("segoeui.ttf", "DejaVuSans.ttf")}[kind]
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ui_font(size)


class Sheet:
    """A still picture drawn in page units, twice as large, then scaled down."""

    def __init__(self, x, y, w, h, g, back="#07080b"):
        self.x, self.y, self.w, self.h, self.g = x, y, w, h, g
        self.size = (int(round(w * g)), int(round(h * g)))
        self.img = Image.new("RGB", (self.size[0] * 2, self.size[1] * 2), rgb(back))
        self.d = ImageDraw.Draw(self.img)

    def p(self, x, y):
        return (x - self.x) * self.g * 2, (y - self.y) * self.g * 2

    def poly(self, points, fill=None, line=None, width=1):
        pts = [self.p(*q) for q in points]
        if fill:
            self.d.polygon(pts, fill=fill)
        if line:
            self.d.line(pts + pts[:2], fill=line, width=max(1, int(width * self.g * 2)),
                        joint="curve")

    def cut(self, x, y, w, h, c, **kw):           # a box with two cut corners
        self.poly([(x+c, y), (x+w, y), (x+w, y+h-c), (x+w-c, y+h), (x, y+h), (x, y+c)], **kw)

    def rect(self, x, y, w, h, fill):
        self.d.rectangle([*self.p(x, y), *self.p(x + w, y + h)], fill=fill)

    def text(self, x, y, value, size, colour, kind="heavy", anchor="lm"):
        self.d.text(self.p(x, y), value, font=face(int(size * self.g * 2), kind), fill=colour,
                    anchor=anchor)

    def glow(self, x, y, w, h, colour, alpha, blur):
        s = self.g * 2 / 8                        # blurred small, so it is quick
        small = Image.new("L", (max(1, self.img.width // 8), max(1, self.img.height // 8)), 0)
        ImageDraw.Draw(small).rectangle(
            [(x - self.x) * s, (y - self.y) * s, (x + w - self.x) * s, (y + h - self.y) * s],
            fill=alpha)
        mask = small.filter(ImageFilter.GaussianBlur(blur * s)).resize(self.img.size,
                                                                        Image.BILINEAR)
        self.img.paste(rgb(colour), (0, 0), mask)
        self.d = ImageDraw.Draw(self.img)

    def done(self):
        return np.array(self.img.resize(self.size, Image.LANCZOS))


def lay(under, picture, shape, x, y):
    """Put a panel picture, with its smooth outline, onto a still picture."""
    h, w = shape.shape
    h, w = min(h, under.shape[0] - y), min(w, under.shape[1] - x)
    a = shape[:h, :w].astype(np.float32) / 255
    part = under[y:y + h, x:x + w]
    under[y:y + h, x:x + w] = cv2.blendLinear(picture[:h, :w], part.copy(), a, 1 - a)


class Gallery:
    """The page of looks, shown in the current panel shape: a big preview and two rows to scroll.

    Previews are drawn by worker threads. Each card is its own picture on an
    inner canvas, so scrolling only slides them and nothing has to be redrawn."""
    W, H = 1352, 640
    VIEW = (426, 92, 896, 528)                   # where the two rows are
    TILE = {"bar": (433, 248, 1.0), "card": (206, 248, .87), "dock": (135, 248, .64)}
    HERO = {"bar": .9, "card": 1.6, "dock": 1.2}
    PAD = 8

    def __init__(self, root, k, style, current, choose, normal):
        self.style, self.current = style, current
        self.choose, self.normal = choose, normal
        self.names = list(THEMES)
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        g = self.g = min(screen_w * .96 / self.W, screen_h * .9 / self.H)
        self.tw, self.th, self.pk = self.TILE[style]
        self.step = self.tw + 14
        columns = (len(self.names) + 1) // 2
        self.limit = max(0, columns * self.step - 14 - (self.VIEW[2] - 2 * self.PAD))
        index = self.names.index(current)
        self.pos = self.target = self.centred(index)
        self.look = Look()
        self.lock = threading.Lock()
        self.tiles = {}
        self.ready, self.hero_ready, self.drawn_at, self.busy = {}, None, {}, set()
        self.fresh, self.offset, self.hero_shown, self.moving = set(), 0, None, False
        self.generation, self.running, self.visible = 0, True, []

        top = self.top = tk.Toplevel(root)
        top.overrideredirect(True)                 # no white Windows title bar
        top.attributes("-topmost", True)
        self.size = (int(self.W * g), int(self.H * g))
        self.at = [(screen_w - self.size[0]) // 2, max(0, (screen_h - self.size[1]) // 2)]
        top.geometry(f"{self.size[0]}x{self.size[1]}+{self.at[0]}+{self.at[1]}")
        c = self.c = tk.Canvas(top, width=self.size[0], height=self.size[1], bg="#07080b",
                               highlightthickness=0, bd=0, cursor="hand2")
        c.pack()
        self.page = c.create_image(0, 0, anchor="nw")
        vx, vy, vw, vh = self.VIEW
        self.view_size = (int(round(vw * g)), int(round(vh * g)))
        view = self.view = tk.Canvas(top, width=self.view_size[0], height=self.view_size[1],
                                     bg="#07080b", highlightthickness=0, bd=0, cursor="hand2")
        view.place(x=int(vx * g), y=int(vy * g))
        self.cards, self.photos = {}, {}
        for i, name in enumerate(self.names):
            column, row = divmod(i, 2)
            size = (int(round((self.tw + 2*self.PAD) * g)), int(round((self.th + 2*self.PAD) * g)))
            self.photos[name] = ImageTk.PhotoImage("RGB", size, master=top)
            self.cards[name] = int(round(column * self.step * g))       # left edge
            view.create_image(self.cards[name], int(round(row * (self.th + 16) * g)),
                              anchor="nw", image=self.photos[name])
        self.hero_item = c.create_image(0, int(80 * g), anchor="nw")
        self.track = c.create_rectangle(0, 0, 0, 0, fill="#1b1f29", width=0)
        self.thumb = c.create_rectangle(0, 0, 0, 0, width=0)
        self.restyle()

        self.drag, self.velocity, self.job, self.last = None, 0.0, None, time.perf_counter()
        for surface in (c, self.view):
            surface.bind("<ButtonPress-1>", self.down)
            surface.bind("<B1-Motion>", self.move)
            surface.bind("<ButtonRelease-1>", self.up)
        top.bind("<Left>", lambda e: self.scroll(-self.step))
        top.bind("<Right>", lambda e: self.scroll(self.step))
        top.bind("<Escape>", lambda e: self.close())
        self.wheel = Wheel() if os.name == "nt" else None
        if not (self.wheel and self.wheel.ok):     # plain Tk scrolling as the fallback
            top.bind("<MouseWheel>", lambda e: self.scroll(-e.delta * 1.6))
            top.bind("<Shift-MouseWheel>", lambda e: self.scroll(-e.delta * 1.6))
            top.bind("<Button-4>", lambda e: self.scroll(-190))
            top.bind("<Button-5>", lambda e: self.scroll(190))
        top.focus_force()
        if os.name == "nt":                        # keep it out of our screenshots
            top.update_idletasks()
            u32 = ctypes.windll.user32
            u32.SetWindowDisplayAffinity(u32.GetParent(top.winfo_id()), 0x11)

        self.threads_before = cv2.getNumThreads()
        cv2.setNumThreads(1)                       # one core per worker is enough
        self.switch_before = sys.getswitchinterval()
        sys.setswitchinterval(.002)
        self.workers = [threading.Thread(target=self.work, daemon=True)
                        for _ in range(max(2, min(4, (os.cpu_count() or 4) - 2)))]
        for worker in self.workers:
            worker.start()
        self.tick()

    # ------------------------------------------------------------ still parts
    def restyle(self):
        """Draw everything that only changes when another look is picked."""
        g, name = self.g, self.current
        accent = THEMES[name]["accent"]
        page = Sheet(0, 0, self.W, self.H, g)
        for i in range(6):
            x = 1150 + i * 34
            page.poly([(x, 0), (x+16, 0), (x-34, 76), (x-50, 76)], fill="#14171e")
        page.rect(0, 76, self.W, 2, "#1b1f29")
        page.rect(0, 76, 300, 3, accent)
        page.text(32, 40, "PANEL LOOK", 30, "#ffffff")
        page.text(292, 44, f"{len(self.names)} styles", 13, "#737b8e", "plain")
        page.cut(1290, 22, 32, 32, 8, fill="#161a23", line="#353c4b")
        for a in (-1, 1):
            page.d.line([page.p(1306 - 6*a, 32), page.p(1306 + 6*a, 44)], fill="#ffffff",
                        width=int(3 * g * 2))
        for x, mark in ((412, "\u2039"), (1334, "\u203a")):
            page.cut(x - 12, 326, 24, 60, 8, fill="#1a1f2a", line="#3a4252")
            page.text(x, 353, mark, 24, "#ffffff", "plain", "mm")
        self.page_photo = ImageTk.PhotoImage(Image.fromarray(page.done()), master=self.top)
        self.c.itemconfig(self.page, image=self.page_photo)

        hero = Sheet(0, 80, 398, 560, g)
        hero.glow(75, 165, 266, 370, accent, 46, 34)
        hero.cut(24, 100, 368, 512, 26, line=accent, width=2)
        hero.text(46, 500, THEMES[name]["name"].upper(), 32, "#ffffff")
        hero.text(46, 530, "Moving" if THEMES[name]["moving"] else "Still", 13, "#9aa2b5", "plain")
        hero.cut(46, 550, 324, 44, 12, fill=accent)
        hero.text(208, 572, "IN USE", 18, "#0a0b0f", anchor="mm")
        hero_still = hero.done()

        stills = {}
        for n in self.names:
            chosen = n == name
            if (n, chosen) not in self.tiles:
                self.tiles[n, chosen] = self.tile(n, chosen)
            stills[n] = self.tiles[n, chosen]
        with self.lock:
            self.hero_still, self.stills = hero_still, stills
            self.generation += 1
            self.ready, self.hero_ready, self.drawn_at = {}, None, {}
        for n in self.names:
            self.photos[n].paste(Image.fromarray(stills[n]))
        self.c.itemconfig(self.thumb, fill=accent)

    def tile(self, name, chosen):
        theme, p, w, h = THEMES[name], self.PAD, self.tw, self.th
        t = Sheet(0, 0, w + 2*p, h + 2*p, self.g)
        if chosen:
            t.glow(p + 1, p + 1, w - 2, h - 2, theme["accent"], 165, 3)
        t.cut(p, p, w, h, 16, fill="#1b1712" if chosen else "#11141b",
              line=theme["accent"] if chosen else "#262c39", width=2.5 if chosen else 1)
        t.text(p + 14, p + h - 33, theme["name"].upper(), 13 if w < 160 else 15, "#ffffff")
        t.rect(p + 14, p + h - 18, 28, 3, theme["accent"])
        return t.done()

    # ------------------------------------------------------- drawing previews
    def preview(self, name, k):
        view = dict(SAMPLE, style=self.style)
        if name == "normal":
            picture = np.array(self.normal(view, k).convert("RGB"))
            return picture, outline(self.style, k)
        return self.look.frame(name, self.style, k, view, time.time())

    def next_job(self):
        """The preview that is most overdue: the big one, then what is on screen."""
        now, best, most = time.perf_counter(), None, 0.0
        jobs = [("hero", self.current, 1 / 15 if self.moving else 1 / 60)]
        jobs += [("tile", n, 1 / 6 if self.moving else 1 / 30) for n in self.visible]
        jobs += [("tile", n, None) for n in self.names if n not in self.visible]
        for kind, name, every in jobs:
            key = (kind, name)
            if key in self.busy:
                continue
            last = self.drawn_at.get(key)
            if last is None:
                late = 100 if kind == "hero" else 50 if every else 1
            elif every is None or not THEMES[name]["moving"]:
                continue
            else:
                late = (now - last) / every
                if late < 1:
                    continue
            if late > most:
                best, most = key, late
        return best

    def work(self):
        while self.running:
            with self.lock:
                job = self.next_job()
                if job:
                    self.busy.add(job)
                    generation = self.generation
                    under = self.hero_still if job[0] == "hero" else self.stills[job[1]]
            if not job:
                time.sleep(.004)
                continue
            started = time.perf_counter()
            try:
                g, (kind, name) = self.g, job
                k = (self.HERO if kind == "hero" else {self.style: self.pk})[self.style] * g
                picture, shape = self.preview(name, k)
                out = under.copy()
                if kind == "hero":
                    room = 350 if self.style == "dock" else 340
                    x = int(208 * g - shape.shape[1] / 2)
                    y = int((118 - 80) * g + max(0, room * g - shape.shape[0]) / 2)
                else:
                    x = int((self.PAD + self.tw / 2) * g - shape.shape[1] / 2)
                    y = int((self.PAD + 12) * g + max(0, 188 * g - shape.shape[0]) / 2)
                lay(out, picture, shape, x, y)
                with self.lock:
                    if generation == self.generation:
                        if kind == "hero":
                            self.hero_ready = out
                        else:
                            self.ready[name] = out
                            self.fresh.add(name)
                        self.drawn_at[job] = started
            except Exception:                       # one bad picture must not stop the page
                time.sleep(.1)
            finally:
                with self.lock:
                    self.busy.discard(job)
            if self.moving:
                time.sleep(.02)

    # -------------------------------------------------------------- scrolling
    def centred(self, i):
        middle = (i // 2) * self.step + self.tw / 2
        return float(min(self.limit, max(0, middle - (self.VIEW[2] - 2 * self.PAD) / 2)))

    def scroll(self, amount):
        self.velocity = 0.0
        self.target = float(min(self.limit, max(0, self.target + amount)))

    def slide(self):
        """Move the cards to the scroll position. Nothing is redrawn for this."""
        g = self.g
        offset = int(round(self.pos * g))
        if offset != self.offset:
            self.view.move("all", self.offset - offset, 0)
            self.offset = offset
        width = int((self.tw + 2 * self.PAD) * g)
        self.visible = [n for n, x in self.cards.items()
                        if x + width > offset and x < offset + self.view_size[0]]
        x0, y0, full = 434, 626, 880
        size = full * self.VIEW[2] / (self.VIEW[2] + self.limit)
        left = x0 + (full - size) * (self.pos / self.limit if self.limit else 0)
        self.c.coords(self.track, x0*g, y0*g, (x0+full)*g, (y0+5)*g)
        self.c.coords(self.thumb, left*g, y0*g, (left+size)*g, (y0+5)*g)

    def show_previews(self):
        """Copy newly drawn pictures in: only a few per frame while scrolling."""
        budget = 2 if self.moving else len(self.names)
        with self.lock:
            waiting = [n for n in self.visible if n in self.fresh][:budget]
            pictures = [(n, self.ready[n]) for n in waiting if n in self.ready]
            self.fresh.difference_update(waiting)
        for name, picture in pictures:
            self.photos[name].paste(Image.fromarray(picture))

    def tick(self):
        start = time.perf_counter()
        passed, self.last = min(.05, start - self.last), start
        if self.wheel:
            self.wheel.area = (self.at[0], self.at[1], self.at[0] + self.size[0],
                               self.at[1] + self.size[1])
            while self.wheel.moves:                # touchpads send many small steps
                self.scroll(self.wheel.moves.popleft() * 1.6)
        if self.velocity and not self.drag:        # keeps gliding after a flick
            self.target += self.velocity * passed
            self.velocity *= math.exp(-passed * 4)
            if not 0 < self.target < self.limit or abs(self.velocity) < 8:
                self.velocity = 0.0
            self.target = float(min(self.limit, max(0, self.target)))
        self.pos += (self.target - self.pos) * (1 - math.exp(-passed * 16))
        if abs(self.target - self.pos) < .3:
            self.pos = self.target
        self.moving = self.pos != self.target or bool(self.drag and self.drag["moved"])
        self.slide()
        self.show_previews()
        hero = self.hero_ready
        if hero is None:
            hero = self.hero_still
        if hero is not self.hero_shown:
            self.hero_shown = hero
            picture = Image.fromarray(hero)
            old = getattr(self, "hero_photo", None)
            if old is None:
                self.hero_photo = ImageTk.PhotoImage(picture, master=self.top)
                self.c.itemconfig(self.hero_item, image=self.hero_photo)
            else:
                old.paste(picture)
        spent = int((time.perf_counter() - start) * 1000)
        self.job = self.top.after(max(4, 14 - spent), self.tick)

    # ------------------------------------------------------- mouse and picking
    def where(self, e):
        """A click's place on the page, in page units, from either canvas."""
        return ((e.x_root - self.c.winfo_rootx()) / self.g,
                (e.y_root - self.c.winfo_rooty()) / self.g)

    def down(self, e):
        x, y = self.where(e)
        self.velocity = 0.0
        self.target = self.pos                      # a touch stops the glide
        self.drag = {"x": e.x_root, "y": e.y_root, "root": (e.x_root, e.y_root), "pos": self.pos,
                     "moved": False, "header": y < 76 and x < 1280, "bar": y > 616 and x > 420,
                     "trail": [(time.perf_counter(), self.pos)]}
        if self.drag["bar"]:
            self.move(e)

    def move(self, e):
        d = self.drag
        if not d:
            return
        d["moved"] = d["moved"] or abs(e.x_root - d["x"]) > 6 or abs(e.y_root - d["y"]) > 6
        if d["header"]:                             # drag the page by its top
            self.at[0] += e.x_root - d["root"][0]
            self.at[1] += e.y_root - d["root"][1]
            d["root"] = (e.x_root, e.y_root)
            self.top.geometry(f"+{self.at[0]}+{self.at[1]}")
            return
        if d["bar"]:
            wanted = (self.where(e)[0] - 434) / 880 * self.limit
        elif d["moved"]:
            wanted = d["pos"] - (e.x_root - d["x"]) / self.g
        else:
            return
        self.pos = self.target = float(min(self.limit, max(0, wanted)))
        d["trail"] = d["trail"][-4:] + [(time.perf_counter(), self.pos)]

    def up(self, e):
        d, self.drag = self.drag, None
        if not d or d["header"] or d["bar"]:
            return
        if d["moved"]:
            (t0, p0), (t1, p1) = d["trail"][0], d["trail"][-1]
            if t1 > t0 and time.perf_counter() - t1 < .08:
                self.velocity = max(-3000.0, min(3000.0, (p1 - p0) / (t1 - t0)))
            return
        x, y = self.where(e)
        vx, vy = self.VIEW[:2]
        if x > 1286 and y < 60:
            self.close()
        elif 398 <= x < vx and 320 <= y <= 390:
            self.scroll(-2 * self.step)
        elif x >= 1322 and 320 <= y <= 390:
            self.scroll(2 * self.step)
        elif vx <= x < vx + self.VIEW[2] and vy <= y < vy + self.VIEW[3]:
            column, rest = divmod(x - vx - self.PAD + self.pos, self.step)
            row = int((y - vy - self.PAD) // (self.th + 16))
            i = int(column) * 2 + row
            if rest <= self.tw and row in (0, 1) and 0 <= i < len(self.names):
                self.pick(i)

    def pick(self, i):
        if self.names[i] != self.current:
            self.current = self.names[i]
            self.restyle()
            self.choose(self.current)

    def close(self):
        if not self.running:
            return
        self.running = False
        if self.job:
            self.top.after_cancel(self.job)
            self.job = None
        if self.wheel:
            self.wheel.stop()
        for worker in self.workers:
            worker.join(.5)
        cv2.setNumThreads(self.threads_before)
        sys.setswitchinterval(self.switch_before)
        self.top.destroy()

    def alive(self):
        return self.running and bool(self.top.winfo_exists())
