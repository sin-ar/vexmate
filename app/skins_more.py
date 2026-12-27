"""20 more panel looks. Importing this adds them to skins."""
import math, numpy as np, cv2
import skins
from skins import TAU, noise, rgb, _t

def field(p, detail=1.6):
    """A finer grid than p.grid(), for shapes that need crisp detail."""
    p.small = (int(p.w * detail), int(p.h * detail))
    p.low = cv2.resize(p.low, p.small)
    return p.grid()

def ramp(p, v, stops):
    """Colour a 0..1 field through a list of (position, colour)."""
    pos = [s[0] for s in stops]
    cols = np.array([rgb(s[1]) for s in stops], np.float32)
    p.low[:] = np.dstack([np.interp(v, pos, cols[:, i]) for i in range(3)]).astype(np.float32)

def poly(p, m, pts, width=1.0, level=255, closed=False):
    a = np.array([p.pt(*q) for q in pts], np.int32)
    cv2.polylines(m, [a], closed, int(level), max(1, int(round(width * p.s))), cv2.LINE_AA, 4)

def supernova(p, t):
    cx, cy = p.w * .72, p.h * .38
    x, y = p.grid(); r = np.hypot(x - cx, y - cy)
    p.soft(np.exp(-(r / 34) ** 2) * (.75 + .2 * math.sin(t * 3)), "#ff6a20")
    p.soft(np.exp(-(r / 12) ** 2), "#fff0c0")
    m = p.layer()
    reach = math.hypot(p.w, p.h)
    for i in range(3):
        f = (t * .32 + i / 3) % 1
        p.dot(m, cx, cy, 6 + reach * f, 255 * (1 - f) ** 1.4, max(1, int(p.s * 1.4)))
    n = p.count(70); a, b = noise(n, 101), noise(n, 102)
    for i in range(n):
        f = (t * (.25 + .35 * b[i]) + a[i] * 7) % 1
        ang, d = a[i] * TAU, 8 + reach * f
        p.line(m, (cx + math.cos(ang) * d, cy + math.sin(ang) * d),
               (cx + math.cos(ang) * (d + 2 + 7 * f), cy + math.sin(ang) * (d + 2 + 7 * f)), .7, 220 * (1 - f))
    p.glow(m, "#ff8a30", 3, .9); p.put(m, "#ffd9a0", .9)

def warp(p, t):
    cx, cy = p.w / 2, p.h / 2
    reach = math.hypot(p.w, p.h) * .6
    n = p.count(90); a, b = noise(n, 103), noise(n, 104)
    m = p.layer()
    for i in range(n):
        f = (t * (.35 + .4 * b[i]) + b[i] * 9) % 1
        d, tail = 4 + reach * f * f, 1 + 30 * f * f
        c, s = math.cos(a[i] * TAU), math.sin(a[i] * TAU)
        p.line(m, (cx + c * d, cy + s * d), (cx + c * (d + tail), cy + s * (d + tail)), .5 + f, 60 + 195 * f)
    x, y = p.grid()
    p.soft(np.exp(-(np.hypot(x - cx, y - cy) / 30) ** 2) * .5, "#2a58ff")
    p.glow(m, "#4a8cff", 2.5, .9); p.put(m, "#e0eeff")

def dragonfire(p, t):
    x, y = field(p)
    n = (np.sin(x / 11 + 2.2 * np.sin(y / 17 + t * 2.1)) + np.sin(x / 5.3 - t * 1.7 + 1.5 * np.sin((y + t * 30) / 9))
         + np.sin((y + t * 46) / 7.5 + np.sin(x / 13 + t)) ) / 6 + .5
    height = np.clip((y / p.h - .42) * 1.75, 0, 1)
    v = np.clip(height * (.45 + n) - .04, 0, 1)
    ramp(p, v, [(0, "#120303"), (.28, "#5c0d04"), (.52, "#c83608"), (.75, "#ff8c10"), (1, "#ffe070")])
    k = p.count(24); a, b = noise(k, 105), noise(k, 106)
    m = p.layer()
    for i in range(k):
        f = (t * (.2 + .35 * b[i]) + b[i] * 5) % 1
        p.dot(m, a[i] * p.w + 7 * math.sin(t * 2 + i), p.h * (1 - f), .5 + .9 * (1 - f), 255 * (1 - f))
    p.glow(m, "#ff8010", 2, .9); p.put(m, "#ffe9a0")

def plasma(p, t):
    x, y = field(p)
    v = (np.sin(x / 23 + t) + np.sin(y / 17 - t * 1.3) + np.sin((x + y) / 29 + t * .7)
         + np.sin(np.hypot(x - p.w / 2 - 30 * math.sin(t * .6), y - p.h / 2) / 13 - t * 2)) / 8 + .5
    ramp(p, v, [(0, "#0a0440"), (.3, "#4410a0"), (.5, "#c0107c"), (.68, "#3018a8"), (.85, "#0890b8"), (1, "#20d8c0")])
    p.soft(np.full_like(x, .28), "#05020c")

def toxic(p, t):
    x, y = field(p)
    f = np.clip((11 + 4 * np.sin(x / 13) + 2.5 * np.sin(x / 5.7 + t) - y) / 2 + .5, 0, 1)
    n = max(5, int(p.w / 28)); a, b = noise(n, 107), noise(n, 108)
    for i in range(n):
        cx = (i + .5 + .5 * (a[i] - .5)) * p.w / n
        k = (t * (.16 + .2 * b[i]) + a[i]) % 1
        drop = 10 + (p.h + 12) * k * k
        d = np.hypot(x - cx, (y - drop) / 1.25)
        f = np.maximum(f, np.clip((3.4 + 1.6 * b[i] - d) / 1.4 + .5, 0, 1))
        stem = np.clip((1.7 * (1 - k) - np.abs(x - cx)) + .5, 0, 1) * (y < drop)
        f = np.maximum(f, stem)
    p.soft(f * .92, "#57d40c")
    p.soft(np.clip(f - np.roll(f, 2, axis=0), 0, 1) * .8, "#dcff80")

def tunnel(p, t):
    cx, cy = p.w / 2, p.h / 2
    a, b = p.layer(), p.layer()
    for i in range(12):
        f = ((i + t * 1.3) % 12) / 12
        size = 4 + max(p.w, p.h) * f ** 2.2
        ang = t * .5 + f * 2.2
        pts = [(cx + size * math.cos(ang + j * TAU / 4), cy + size * math.sin(ang + j * TAU / 4)) for j in range(4)]
        poly(p, a if i % 2 else b, pts, .5 + 1.3 * f, 70 + 185 * f, True)
    p.glow(a, "#ff20c0", 3, .9); p.glow(b, "#10e0ff", 3, .9)
    p.put(a, "#ff70d8", .9); p.put(b, "#80f4ff", .9)

def lightning(p, t):
    x, y = p.grid()
    p.soft(np.exp(-((y - p.h / 2) / (p.h * .5)) ** 2) * (.25 + .08 * math.sin(t * 9)), "#2830a0")
    m = p.layer()
    for j in range(3):
        seed = int(t * 14) + j * 977
        jit = noise(17, seed) - .5
        fine = noise(17, seed + 5000) - .5
        base = p.h * (.18 + .32 * j) + 8 * math.sin(t * 1.7 + j * 2)
        pts = [(i * p.w / 16, base + jit[i] * 17 + fine[i] * 6) for i in range(17)]
        poly(p, m, pts, .7 if j != 1 else 1.1, 255 if j == int(t * 3) % 3 else 140)
    p.glow(m, "#6a5cff", 5, 1.0); p.glow(m, "#80c8ff", 1.8, .9); p.put(m, "#f0f6ff")

def chrome(p, t):
    x, y = field(p)
    u = x + 18 * np.sin(y / 23 + t * .9) + 9 * np.sin((x + y) / 17 - t * 1.4)
    v = .5 + .5 * np.sin(u / 15 + 2.4 * np.sin(y / 29 - t * .6 + u / 60))
    ramp(p, v, [(0, "#07080c"), (.35, "#2a303c"), (.58, "#5a6474"), (.74, "#c8d4e4"), (.8, "#4a5466"), (1, "#14171f")])
    p.soft(np.full_like(x, .34), "#06070a")

def vortex(p, t):
    x, y = field(p)
    dx, dy = x - p.w * .5, (y - p.h * .5) * (1.6 if p.w > p.h * 1.5 else 1)
    r = np.hypot(dx, dy) + 1; a = np.arctan2(dy, dx)
    v = (.5 + .5 * np.sin(a * 3 + np.log(r) * 7 - t * 2.4)) ** 2 * np.exp(-r / (max(p.w, p.h) * .55))
    p.soft(v * .95, "#8a2cf0")
    p.soft(v ** 3, "#38d8ff")
    p.soft(np.exp(-(r / 12) ** 2), "#ffffff")
    skins.stars(p, t, p.count(45), 109, "#e8dcff", 1)

def lasers(p, t):
    colours = ("#ff1850", "#18ff90", "#2890ff", "#e030ff")
    for i, c in enumerate(colours):
        m = p.layer()
        ox = p.w * (i + .5) / 4
        oy = p.h + 4 if i % 2 == 0 else -4
        for j in (-1, 1):
            ang = (-math.pi / 2 if i % 2 == 0 else math.pi / 2) + .9 * math.sin(t * (.8 + .23 * i) + i) + j * .28
            far = p.w + p.h
            p.line(m, (ox, oy), (ox + math.cos(ang) * far, oy + math.sin(ang) * far), 1.3)
        p.glow(m, c, 3.5, .95); p.put(m, c, .8)

def equalizer(p, t):
    n = int(p.w // 7)
    for band, (lo, col) in enumerate((("#7a20ff", "#b060ff"), ("#ff2890", "#ff60b0"))):
        m, caps = p.layer(), p.layer()
        for i in range(band, n, 2):
            v = abs(math.sin(t * 3.1 + i * .7) * .5 + math.sin(t * 4.7 + i * 1.9) * .3 + math.sin(t * 1.9 + i * .31) * .2)
            h = 4 + v * min(p.h * .62, 80)
            x = 3.5 + i * p.w / n
            p.line(m, (x, p.h), (x, p.h - h), 4)
            p.line(caps, (x - 2, p.h - h - 3), (x + 2, p.h - h - 3), 1.4)
        p.glow(m, lo, 3, .6); p.put(m, lo, .6); p.put(caps, col)

def heartbeat(p, t):
    grid = p.layer()
    for i in range(0, int(p.w), 12): p.line(grid, (i, 0), (i, p.h), .5)
    for i in range(0, int(p.h), 12): p.line(grid, (0, i), (p.w, i), .5)
    p.put(grid, "#ff2850", .16)
    def wave(x):
        u = (x % 90) / 90
        return (-4 * math.exp(-((u - .2) / .04) ** 2) + 5 * math.exp(-((u - .37) / .015) ** 2)
                - 22 * math.exp(-((u - .42) / .018) ** 2) + 9 * math.exp(-((u - .47) / .017) ** 2)
                - 6 * math.exp(-((u - .7) / .06) ** 2))
    base = p.h * (.82 if p.h > p.w * .5 else .7)
    head = (t * 80) % (p.w + 60)
    m = p.layer()
    pts = [(x, base + wave(x)) for x in np.arange(0, p.w + 1.5, 1.5)]
    for u, v in zip(pts, pts[1:]):
        age = (head - u[0]) % (p.w + 60)
        p.line(m, u, v, 1.2, 255 * max(.1, 1 - age / (p.w * .9)))
    if head <= p.w: p.dot(m, head, base + wave(head), 2.6)
    p.glow(m, "#ff1848", 4, 1.0); p.put(m, "#ff8096")

def radar(p, t):
    x, y = field(p)
    cx, cy = p.w * .62, p.h * .5
    r = np.hypot(x - cx, y - cy); a = np.arctan2(y - cy, x - cx)
    lag = ((t * 2.0 - a) % TAU) / TAU
    p.soft((1 - lag) ** 4 * .55, "#10d060")
    m = p.layer()
    for k in range(1, 6): p.dot(m, cx, cy, k * 24, 255, max(1, int(p.s * .7)))
    p.line(m, (cx - p.w, cy), (cx + p.w, cy), .5); p.line(m, (cx, cy - p.h), (cx, cy + p.h), .5)
    p.put(m, "#30e080", .28)
    blips = p.layer()
    for i in range(7):
        d, b = 14 + 60 * noise(7, 110)[i], noise(7, 111)[i] * TAU
        fade = 1 - ((t * 2.0 - b) % TAU) / TAU
        p.dot(blips, cx + d * math.cos(b), cy + d * math.sin(b) * .6, 2.2, 255 * fade ** 2)
    p.line(blips, (cx, cy), (cx + 200 * math.cos(t * 2), cy + 200 * math.sin(t * 2)), 1.1)
    p.glow(blips, "#20ff70", 3, 1); p.put(blips, "#c0ffd8")

def helix(p, t):
    tall = p.h > p.w * 2
    length, span = (p.h, p.w) if tall else (p.w, p.h)
    at = (lambda u, v: (v, u)) if tall else (lambda u, v: (u, v))
    mid = span * (.5 if tall or span < 80 else .72); amp = min(17, span * .36)
    rung, a, b = p.layer(), p.layer(), p.layer()
    for u in np.arange(2, length, 8):
        ph = u / 17 - t * 2.2
        p.line(rung, at(u, mid + amp * math.sin(ph)), at(u, mid - amp * math.sin(ph)), .8)
    p.put(rung, "#8090ff", .35)
    for m, sign in ((a, 1), (b, -1)):
        for u in np.arange(0, length + 4, 4):
            ph = u / 17 - t * 2.2
            depth = .5 + .5 * sign * math.cos(ph)
            p.dot(m, *at(u, mid + sign * amp * math.sin(ph)), .9 + 1.6 * depth, 100 + 155 * depth)
    p.glow(a, "#00d8ff", 3, .9); p.glow(b, "#ff40a0", 3, .9)
    p.put(a, "#90f0ff"); p.put(b, "#ff98c8")

def hexcore(p, t):
    size = 11; hx, hy = size * 1.5, size * math.sqrt(3)
    lines, hot = p.layer(), p.layer()
    cx, cy = p.w / 2, p.h / 2
    for i in range(int(p.w / hx) + 2):
        for j in range(int(p.h / hy) + 2):
            x, y = i * hx, j * hy + (hy / 2 if i % 2 else 0)
            pts = [(x + (size - 1.2) * math.cos(k * TAU / 6), y + (size - 1.2) * math.sin(k * TAU / 6)) for k in range(6)]
            poly(p, lines, pts, .6, 255, True)
            pulse = max(0, math.sin(math.hypot(x - cx, y - cy) / 19 - t * 3.2)) ** 6
            if pulse > .05:
                cv2.fillPoly(hot, [np.array([p.pt(*q) for q in pts], np.int32)], int(255 * pulse), cv2.LINE_AA, 4)
    p.put(lines, "#d09020", .35)
    p.put(hot, "#ffae18", .5); p.glow(hot, "#ff9000", 4, .4)

def meteors(p, t):
    skins.stars(p, t, p.count(55), 112, "#c8d0ff", .6)
    n = p.count(9); a, b = noise(n, 113), noise(n, 114)
    for i in range(n):
        f = (t * (.35 + .3 * b[i]) + a[i] * 3) % 1
        x = a[i] * (p.w + 90) - 20 - f * 110
        y = -30 + (p.h + 70) * f + (b[i] - .5) * 20
        m = p.layer()
        for k in range(14):
            p.line(m, (x + k * 2.6, y - k * 1.7), (x + (k + 1) * 2.6, y - (k + 1) * 1.7),
                   2.4 * (1 - k / 15), 255 * (1 - k / 14) ** 1.6)
        p.glow(m, "#ff7830" if i % 3 else "#40a8ff", 3, .9)
        p.put(m, "#ffd8b0" if i % 3 else "#c8e8ff")
        head = p.layer(); p.dot(head, x, y, 1.7); p.glow(head, "#ffffff", 2, .8); p.put(head, "#ffffff")

def phoenix(p, t):
    x, y = p.grid()
    p.soft(np.exp(-((y - p.h) / (p.h * .45)) ** 2) * (.6 + .12 * math.sin(t * 2)), "#b03008")
    n = p.count(85); a, b, c = (noise(n, 115 + i) for i in range(3))
    m = p.layer()
    for i in range(n):
        def at(tt):
            f = (tt * (.14 + .22 * b[i]) + c[i]) % 1
            return (a[i] * p.w + 22 * math.sin(f * 7 + a[i] * 9 + tt * .7) * f, p.h * (1.05 - 1.15 * f)), f
        (p1, f), (p0, g) = at(t), at(t - .09)
        if g <= f: p.line(m, p0, p1, .5 + 1.4 * b[i] * (1 - f), 255 * (1 - f) ** .8)
    p.glow(m, "#ff6a10", 3, 1); p.put(m, "#ffd070")

def jellyfish(p, t):
    n = max(2, p.count(4)); a, b = noise(n, 120), noise(n, 121)
    cols = ("#ff70d0", "#60e8ff", "#a888ff")
    for i in range(n):
        beat = math.sin(t * 2 + i * 2)
        x = (i + .5) * p.w / n + 9 * math.sin(t * .5 + i)
        y = (a[i] * (p.h + 50) - t * (5 + 5 * b[i])) % (p.h + 50) - 18
        if p.h < 80: y = p.h * .42 + 7 * math.sin(t * .8 + i * 2)
        rx, ry = 10 + 2 * beat, 9 - 1.5 * beat
        body, tent = p.layer(), p.layer()
        dome = [(x + rx * math.cos(u), y + ry * math.sin(u)) for u in np.linspace(math.pi, TAU, 18)]
        cv2.fillPoly(body, [np.array([p.pt(*q) for q in dome], np.int32)], 255, cv2.LINE_AA, 4)
        for k in range(5):
            bx = x - rx * .75 + k * rx * .375
            poly(p, tent, [(bx + 3 * math.sin(t * 3 - s * .55 + k) * (s / 9), y + s * 2.6) for s in range(10)], .7)
        c = cols[i % 3]
        p.glow(body, c, 5, .9); p.put(body, c, .6); p.put(tent, c, .55)
    skins.stars(p, t, p.count(25), 122, "#90d8ff", .8)

def chessfloor(p, t):
    hor = p.h * .45
    x, y = field(p)
    d = np.maximum(y - hor, .5)
    u = (x - p.w / 2) / d * 2.4
    v = 90 / (d + 6) + t * 1.6
    soft = np.clip(np.sin(u * math.pi) * np.sin(v * math.pi) * 5, -1, 1) * .5 + .5
    fade = np.clip((y - hor) / (p.h - hor), 0, 1)
    p.soft(soft * fade ** .45 * .75, "#d8b878")
    p.soft((1 - soft) * fade ** .45 * .75, "#2a1a0c")
    p.soft(np.exp(-((y - hor) / 9) ** 2) * .8, "#ffb850")

def magma(p, t):
    x, y = field(p, 1.0)
    n = max(10, p.count(16)); a, b = noise(n, 123), noise(n, 124)
    first = np.full_like(x, 1e9); second = first.copy()
    for i in range(n):
        px = a[i] * p.w + 7 * math.sin(t * .6 + i); py = b[i] * p.h + 7 * math.cos(t * .5 + i * 2)
        d = np.hypot(x - px, y - py)
        second = np.minimum(second, np.maximum(first, d)); first = np.minimum(first, d)
    edge = second - first
    pulse = .75 + .25 * np.sin(t * 2.4 + x / 25 + y / 31)
    p.soft(np.exp(-(edge / 6) ** 2) * .85 * pulse, "#e03404")
    p.soft(np.exp(-(edge / 1.8) ** 2) * pulse, "#ffc040")

NEW = [
    ("supernova", "Supernova", "#2a0a14", "#0a0308", "#ffa050", "#4a1c14", "#e8742c"),
    ("warp", "Warp Speed", "#06102c", "#01040e", "#78b0ff", "#152452", "#4a7ce0"),
    ("dragonfire", "Dragon Fire", "#160404", "#3a0a04", "#ffa020", "#4c1508", "#e86010"),
    ("plasma", "Plasma", "#180850", "#100430", "#ff60c8", "#321862", "#c050e0"),
    ("toxic", "Toxic Slime", "#0c1606", "#030801", "#96f020", "#1e3a0c", "#70c818"),
    ("tunnel", "Neon Tunnel", "#14042a", "#05010e", "#40ecff", "#2c1250", "#c040e8"),
    ("lightning", "Lightning", "#0c0c30", "#04040f", "#a0a8ff", "#20205a", "#7068e8"),
    ("chrome", "Liquid Chrome", "#20242c", "#0c0e12", "#dce6f4", "#353c4a", "#aab6c8"),
    ("vortex", "Cosmic Vortex", "#0e0524", "#04010c", "#b488ff", "#291450", "#8a4ce8"),
    ("lasers", "Laser Show", "#0a0a12", "#020204", "#ff4878", "#22202e", "#a040d0"),
    ("equalizer", "Equalizer", "#160828", "#08020f", "#ff58ac", "#2e1448", "#c040b0"),
    ("heartbeat", "Heartbeat", "#20050c", "#0a0104", "#ff5878", "#421020", "#e03458"),
    ("radar", "Radar", "#03180e", "#010904", "#48f090", "#0c3822", "#20b060"),
    ("helix", "DNA Helix", "#0c0c2c", "#04040f", "#70e4ff", "#1c1c4c", "#8870e0"),
    ("hexcore", "Hex Core", "#1a1204", "#090601", "#ffbc30", "#3a2a0a", "#d09018"),
    ("meteors", "Meteor Shower", "#0a0c28", "#020310", "#ffa468", "#1c2048", "#6878d0"),
    ("phoenix", "Phoenix", "#1c0604", "#0c0201", "#ffb040", "#44150a", "#f06c18"),
    ("jellyfish", "Jellyfish", "#052448", "#010a1c", "#80ecff", "#0c365c", "#50b0e8"),
    ("chessfloor", "Royal Chessfloor", "#160e20", "#0a0604", "#f0c470", "#342430", "#d0a050"),
    ("magma", "Magma Cracks", "#1c0d0a", "#0e0504", "#ff8c38", "#3c1a12", "#d85018"),
]
for key, name, top, bottom, accent, soft, edge in NEW:
    skins.THEMES[key] = _t(name, True, top, bottom, accent, soft, edge)
    skins.ART[key] = globals()[key]
