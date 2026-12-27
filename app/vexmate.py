"""Vexmate: screen chess coach for practice games against bots.
Install:  pip install mss opencv-python numpy chess
Put the Stockfish program in this folder (stockfishchess.org/download).
Run:      python vexmate.py
"""
import ctypes, traceback, glob, math, os, queue, shutil, sys, threading, time
import importlib.util
import subprocess
import functools
import platform
import urllib.request
import wave
import tkinter as tk
import chess, chess.engine
import cv2, mss, numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk
import skins
import skins_more  # noqa: F401  (adds 20 looks to skins)


APP = os.path.dirname(os.path.abspath(__file__))       # the program
ROOT = os.path.dirname(APP)                              # the folder with start.bat
DATA = os.path.join(ROOT, "data")                        # pieces and openings
USER = os.path.join(ROOT, "user")                        # settings, logs, your files
os.makedirs(USER, exist_ok=True)


def find_engine():
    found = shutil.which("stockfish")
    if found:
        return found
    here = ROOT
    for p in glob.glob(os.path.join(here, "**", "stockfish*"), recursive=True):
        if os.path.isfile(p) and (p.lower().endswith(".exe") or
                                  (os.name != "nt" and os.access(p, os.X_OK))):
            return p
    sys.exit("Stockfish not found. Put it in the same folder as this script.")


def grab(sct, area=None):
    return np.array(sct.grab(area or sct.monitors[1]))[:, :, :3]


def select_board(root):
    """Dim the screen and let the user drag around the board."""
    top = tk.Toplevel(root)
    w, h = root.winfo_screenwidth(), root.winfo_screenheight()
    top.overrideredirect(True)
    top.geometry(f"{w}x{h}+0+0")
    top.attributes("-topmost", True)
    top.attributes("-alpha", 0.25)
    canvas = tk.Canvas(top, bg="black", cursor="crosshair", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    start, area = [0, 0], {}

    def box(e):
        side = max(abs(e.x - start[0]), abs(e.y - start[1]))   # board is square
        x = start[0] if e.x >= start[0] else start[0] - side
        y = start[1] if e.y >= start[1] else start[1] - side
        return x, y, side

    def press(e):
        start[:] = e.x, e.y

    def drag(e):
        x, y, side = box(e)
        canvas.delete("all")
        canvas.create_rectangle(x, y, x+side, y+side, outline="lime", width=3)

    def release(e):
        x, y, side = box(e)
        if side > 100:
            area.update(left=x, top=y, width=side, height=side)
            top.destroy()

    canvas.bind("<ButtonPress-1>", press)
    canvas.bind("<B1-Motion>", drag)
    canvas.bind("<ButtonRelease-1>", release)
    top.bind("<Escape>", lambda e: top.destroy())
    top.focus_force()
    root.wait_window(top)
    return area or None


BADGES = {"Brilliant": "#26a69a", "Great": "#5b80b0", "Best": "#81b64c",
          "Excellent": "#81b64c", "Good": "#8aa37f", "Book": "#a88865",
          "Inaccuracy": "#f0b429", "Mistake": "#e6812f", "Miss": "#f0616d",
          "Blunder": "#ca3431"}
TEXT = {"Brilliant": "!!", "Great": "!", "Inaccuracy": "?!", "Mistake": "?", "Blunder": "??"}


def load_book():
    path = os.path.join(DATA, "openings.txt")
    try:
        with open(path) as f:
            return set(f.read().splitlines())
    except OSError:
        return set()


@functools.lru_cache(maxsize=64)
def render_icon(label, size, shadow=True):
    """Smooth icon: drawn 8x larger, then scaled down."""
    own = os.path.join(USER, "icons", label.lower() + ".png")
    if os.path.isfile(own):
        return Image.open(own).convert("RGBA").resize((size, size), Image.LANCZOS)
    big = size * 8
    u = big / 20
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    with_shadow, shadow = shadow, Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse([u, 1.6*u, 19*u, 19.6*u], fill=(0, 0, 0, 110))
    if with_shadow:
        img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(0.5*u)))
    d = ImageDraw.Draw(img)
    d.ellipse([u, u, 19*u, 19*u], fill=BADGES[label])
    pts = lambda *p: [v * u for v in p]
    if label in TEXT:
        try:
            font = ImageFont.truetype("segoeuib.ttf", int(big * 0.6))
        except OSError:
            font = ImageFont.load_default(int(big * 0.6))
        d.text((big/2, big*0.49), TEXT[label], font=font, fill="white", anchor="mm")
    elif label == "Best":
        d.polygon(pts(10, 4, 11.7, 8.2, 16.2, 8.5, 12.8, 11.5, 13.9, 15.9,
                      10, 13.5, 6.1, 15.9, 7.2, 11.5, 3.8, 8.5, 8.3, 8.2), fill="white")
    elif label == "Excellent":
        d.rounded_rectangle(pts(4.5, 9, 6.8, 15), radius=0.5*u, fill="white")
        d.polygon(pts(7.6, 9.2, 9.8, 4.8, 11.3, 4.6, 12, 5.8, 11.4, 8.4, 14.8, 8.6,
                      15.7, 9.8, 14.4, 14.4, 13.2, 15, 7.6, 14.6), fill="white")
    elif label == "Good":
        d.line(pts(5.5, 10.2, 8.7, 13.4, 14.5, 7.3), fill="white",
               width=int(2.6*u), joint="curve")
    elif label == "Miss":
        d.line(pts(6.5, 6.5, 13.5, 13.5), fill="white", width=int(2.8*u))
        d.line(pts(13.5, 6.5, 6.5, 13.5), fill="white", width=int(2.8*u))
    elif label == "Book":
        d.polygon(pts(4, 6, 7, 5.3, 9.5, 6.8, 9.5, 15, 7, 13.7, 4, 14.3), fill="white")
        d.polygon(pts(16, 6, 13, 5.3, 10.5, 6.8, 10.5, 15, 13, 13.7, 16, 14.3), fill="white")
    return img.resize((size, size), Image.LANCZOS)


class Badge:
    """One icon window that is moved and repainted, never re-created."""
    def __init__(self, root):
        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.geometry("1x1+-100+-100")
        self.canvas = tk.Canvas(self.top, bg="#ff00ff", highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.shown = None
        if os.name == "nt":
            self.top.attributes("-transparentcolor", "#ff00ff")
            self.top.update_idletasks()
            u32 = ctypes.windll.user32
            hwnd = u32.GetParent(self.top.winfo_id())
            style = u32.GetWindowLongW(hwnd, -20)
            u32.SetWindowLongW(hwnd, -20, style | 0x80000 | 0x20 | 0x80 | 0x08000000)
            u32.SetWindowDisplayAffinity(hwnd, 0x11)

    def show(self, area, white, square, label):
        key = (area["left"], area["top"], white, square, label)
        if key == self.shown:
            return
        col, row = chess.square_file(square), 7 - chess.square_rank(square)
        if not white:
            col, row = 7 - col, 7 - row
        cell = area["width"] / 8
        size = max(24, int(cell * 0.42))
        x = int(area["left"] + (col+1) * cell - size * 0.68)
        y = int(area["top"] + row * cell - size * 0.32)
        img = render_icon(label, size)
        self.top.geometry(f"{size}x{size}+{x}+{y}")
        self.top.deiconify()
        icon = render_icon(label, size, shadow=False)
        flat = Image.new("RGBA", icon.size, BADGES[label])
        flat.alpha_composite(icon)                       # smooth symbol
        out = Image.new("RGB", icon.size, (255, 0, 255))
        out.paste(flat, mask=icon.getchannel("A").point(lambda v: 255 if v > 127 else 0))
        self.photo = ImageTk.PhotoImage(out, master=self.top)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        self.shown = key

    def hide(self):
        self.top.withdraw()
        self.shown = None


def grid_fit(gray):
    """Find the 9x9 grid lines, even if the drag was much too big or small."""
    pad = gray.shape[0] // 6                     # margin grabbed around the drag
    side = gray.shape[0] - 2 * pad
    profiles = []
    for axis in (1, 0):
        diff = np.abs(np.diff(gray.astype(np.float32), axis=axis))
        inner = diff[pad:-pad, :] if axis == 1 else diff[:, pad:-pad]
        line = np.minimum(inner.mean(axis=0 if axis == 1 else 1), 40)
        near = np.maximum(np.maximum(line, np.roll(line, 1)), np.roll(line, -1))
        profiles.append(line + 0.3 * near)       # favour an exact hit
    best = (-1.0, pad, pad, side)
    for size in range(int(side * 0.72), int(side * 1.3) + 1):
        total, offsets = 0.0, []
        for prof in profiles:
            last = len(prof) - size
            if last < 0:
                break
            starts = np.arange(last + 1)
            at = np.clip(np.rint(starts[:, None] + np.arange(9) * size / 8).astype(int) - 1,
                         0, len(prof) - 1)
            values = np.sort(prof[at][:, 1:8], axis=1)      # the 7 inner lines
            scores = values.sum(axis=1) + 2 * values[:, 1]
            top = int(np.argmax(scores))
            total += float(scores[top])
            offsets.append(top)
        if len(offsets) == 2 and total > best[0] * 1.001:
            best = (total, offsets[0], offsets[1], size)
    return settle_grid(gray, best[1], best[2], best[3])


def settle_grid(gray, x, y, size):
    """The lines repeat, so the grid may be a square or two off. Pick the shift
    where all 64 squares really look like a checkerboard."""
    cell = size / 8
    inset, patch = int(cell * 0.06) + 1, max(2, int(cell * 0.1))
    height, width = gray.shape

    def misfit(left, top):
        if left < -2 or top < -2 or left + size > width + 2 or top + size > height + 2:
            return float("inf")
        colors = [[], []]
        for row in range(8):
            for col in range(8):
                x0, y0 = int(left + col*cell) + inset, int(top + row*cell) + inset
                x1, y1 = int(left + (col+1)*cell) - inset, int(top + (row+1)*cell) - inset
                corners = [gray[b:b+patch, a:a+patch] for a in (x0, x1-patch)
                           for b in (y0, y1-patch)]
                colors[(row+col) % 2].append(np.median(np.concatenate(
                    [c.ravel() for c in corners if c.size] or [np.zeros(1)])))
        return sum(np.minimum(np.abs(np.array(c) - np.median(c)), 60).sum() for c in colors)

    shifts = [(x + int(round(i*cell)), y + int(round(j*cell)))
              for i in range(-2, 3) for j in range(-2, 3)]
    left, top = min(shifts, key=lambda p: misfit(*p))
    return max(0, left), max(0, top), size


def snap(sct, area):
    """Correct an inexact drag so the squares line up exactly."""
    pad = area["width"] // 4
    big = {"left": area["left"] - pad, "top": area["top"] - pad,
           "width": area["width"] + 2*pad, "height": area["height"] + 2*pad}
    try:
        screen = sct.monitors[1] if sct is not None else None
        if screen:                # do not reach past the edge of the monitor
            right = min(big["left"] + big["width"], screen["left"] + screen["width"])
            bottom = min(big["top"] + big["height"], screen["top"] + screen["height"])
            left = max(big["left"], screen["left"])
            top = max(big["top"], screen["top"])
            big = {"left": left, "top": top, "width": right - left, "height": bottom - top}
        gray = cv2.cvtColor(grab(sct, big), cv2.COLOR_BGR2GRAY)
        ratio = gray.shape[1] / big["width"]
        want_w, want_h = area["width"] + 2*pad, area["height"] + 2*pad
        full = np.zeros((int(want_h*ratio), int(want_w*ratio)), np.uint8)
        dx = int((big["left"] - (area["left"] - pad)) * ratio)
        dy = int((big["top"] - (area["top"] - pad)) * ratio)
        part = gray[:full.shape[0]-dy, :full.shape[1]-dx]
        full[dy:dy+part.shape[0], dx:dx+part.shape[1]] = part
        x, y, size = grid_fit(full)
        big = {"left": area["left"] - pad, "top": area["top"] - pad}
        return {"left": big["left"] + int(round(x / ratio)),
                "top": big["top"] + int(round(y / ratio)),
                "width": int(round(size / ratio)), "height": int(round(size / ratio))}
    except Exception as e:
        log(e)
        return area


def squares(img, white_bottom):
    """Each square as a shape with its background colour removed."""
    img = cv2.cvtColor(cv2.resize(img, (512, 512)), cv2.COLOR_BGR2GRAY)
    out = {}
    for row in range(8):
        for col in range(8):
            sq = img[row*64+8:row*64+56, col*64+8:col*64+56].astype(np.int16)
            edge = np.concatenate([sq[0], sq[-1], sq[:, 0], sq[:, -1]])
            # Background = square-coloured pixels connected to the border. The
            # rest is the piece, kept in its own brightness, so a piece looks
            # the same on a light square and on a dark one.
            plain = (np.abs(sq - int(np.median(edge))) < 12).astype(np.uint8)
            _, areas = cv2.connectedComponents(plain, connectivity=4)
            outer = np.concatenate([areas[0], areas[-1], areas[:, 0], areas[:, -1]])
            background = (plain == 1) & np.isin(areas, outer)
            solid = cv2.morphologyEx((~background).astype(np.uint8), cv2.MORPH_OPEN,
                                     np.ones((3, 3), np.uint8))
            background = solid == 0
            diff = sq - 128
            diff[diff == 0] = 1
            diff[background] = 0
            s = chess.square(col, 7-row) if white_bottom else chess.square(7-col, row)
            out[s] = diff
    return out


def yellow_squares(img, white_bottom):
    """Squares carrying the last-move highlight, whatever its colour."""
    img = cv2.resize(img, (512, 512)).astype(np.float32)
    colors = {}
    for row in range(8):
        for col in range(8):
            sq = img[row*64+4:row*64+60, col*64+4:col*64+60]
            edge = np.concatenate([sq[:3].reshape(-1, 3), sq[-3:].reshape(-1, 3),
                                   sq[:, :3].reshape(-1, 3), sq[:, -3:].reshape(-1, 3)])
            s = chess.square(col, 7-row) if white_bottom else chess.square(7-col, row)
            colors[s] = ((row+col) % 2, np.median(edge, axis=0))
    usual = [np.median([c for k, c in colors.values() if k == i], axis=0) for i in (0, 1)]
    off = {s: float(np.abs(c - usual[k]).max()) for s, (k, c) in colors.items()}
    return set(sorted((s for s in off if off[s] > 22), key=off.get, reverse=True)[:3])


def rewind(board, seen):
    """An earlier position from this game that matches the screen, or None."""
    old = board.copy()
    while old.move_stack:
        old.pop()
        if mismatches(old, seen) == 0:
            return old
    start = chess.Board()
    return start if mismatches(start, seen) == 0 else None


def highlight_move(board, seen, lit):
    """Trust the two yellow squares even if a piece or two is misread."""
    if len(lit) != 2:
        return []
    def side(symbol):
        return symbol.isupper() if symbol else None
    for move in sorted(board.legal_moves, key=lambda m: m.promotion not in (None, chess.QUEEN)):
        if {move.from_square, move.to_square} != lit:
            continue
        after = board.copy()
        after.push(move)
        wrong = sum((after.color_at(x) if after.piece_at(x) else None) != side(seen[x])
                    for x in chess.SQUARES)
        if wrong <= 2:
            return [move]
    return []


def adapt(templates, board, img, white_bottom, seen):
    """Learn how a misread piece really looks, so it is not misread again."""
    wrong = [x for x in chess.SQUARES if board.piece_at(x)
             and board.piece_at(x).symbol() != seen[x]]
    if not wrong or len(wrong) > 2 or len(templates) > 160:
        return
    shapes = squares(img, white_bottom)
    for x in wrong:
        if np.count_nonzero(shapes[x]) >= shapes[x].size * 0.08:
            templates.append((board.piece_at(x).symbol(), shapes[x]))
            np.savez(templates_file(), names=[t[0] for t in templates],
                     shapes=[t[1] for t in templates])


def relocate(sct, area, good):
    """The board moved or was resized: find it anywhere on the screen."""
    mon = sct.monitors[1]
    full = cv2.cvtColor(grab(sct), cv2.COLOR_BGR2GRAY)
    ratio = full.shape[1] / mon["width"]
    small = cv2.resize(full, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    pattern = cv2.cvtColor(good, cv2.COLOR_BGR2GRAY)
    best = (0.6, None, 0)
    for scale in (1, .97, 1.03, .92, 1.08, .85, 1.15, .75, 1.3):
        side = int(area["width"] * ratio * 0.25 * scale)
        if side < 60 or side > min(small.shape):
            continue
        found = cv2.matchTemplate(small, cv2.resize(pattern, (side, side)),
                                  cv2.TM_CCOEFF_NORMED)
        _, value, _, at = cv2.minMaxLoc(found)
        if value > best[0]:
            best = (value, at, side)
    if best[1] is None:
        return False
    x, y, side = best[1][0] * 4 / ratio, best[1][1] * 4 / ratio, best[2] * 4 / ratio
    new = snap(sct, {"left": mon["left"] + int(x), "top": mon["top"] + int(y),
                     "width": int(side), "height": int(side)})
    if all(abs(new[k] - area[k]) < 4 for k in ("left", "top", "width")):
        return False
    area.update(new)          # the icons and arrow follow the same area
    return True


def position(seen, turn):
    board = chess.Board(None)
    board.set_piece_map({s: chess.Piece.from_symbol(p) for s, p in seen.items() if p})
    board.turn = turn
    board.castling_rights = chess.BB_CORNERS
    board.castling_rights = board.clean_castling_rights()
    return board


def last_move(seen, lit):
    """(position before, move) worked out from the two yellow squares."""
    full = [s for s in lit if seen[s]]
    empty = [s for s in lit if not seen[s]]
    pairs = [(to, frm) for to in full for frm in empty]
    for rank in (0, 7):               # castling shown as king square + rook square
        home = chess.square(4, rank)
        for file, corner in ((6, 7), (2, 0)):
            to = chess.square(file, rank)
            if home in empty and chess.square(corner, rank) in empty \
                    and (seen[to] or "").upper() == "K":
                pairs.append((to, home))
    for to, frm in pairs:
        found = undo_move(seen, to, frm)
        if found:
            return found
    return None


def undo_move(seen, to, frm):
    """The position before the piece on `to` came from `frm`."""
    white_moved = seen[to].isupper()
    before = dict(seen)          # a captured piece cannot be seen, so none is assumed
    before[frm], before[to] = before[to], None
    if seen[to].upper() == "P" and chess.square_file(to) != chess.square_file(frm):
        # guess the captured piece: first one the other side is actually missing
        other = [v for v in seen.values() if v and v.isupper() != white_moved]
        usual = {"q": 1, "r": 2, "b": 2, "n": 2, "p": 8}
        kind = next((k for k, n in usual.items()
                     if sum(v.lower() == k for v in other) < n), "p")
        before[to] = kind if white_moved else kind.upper()
    if seen[to].upper() == "K" and abs(chess.square_file(to) - chess.square_file(frm)) == 2:
        rank = chess.square_rank(to)
        short = chess.square_file(to) == 6
        corner = chess.square(7 if short else 0, rank)
        beside = chess.square(5 if short else 3, rank)
        before[corner], before[beside] = before[beside], None
    board = position(before, white_moved)
    move = chess.Move(frm, to)
    if board.is_valid() and move in board.legal_moves:
        return board, move
    return None


def eval_text(score):
    """score is from White's side."""
    mate = score.mate()
    if mate is not None:
        if mate == 0:
            return "1-0" if score.score(mate_score=10000) > 0 else "0-1"
        return f"M{abs(mate)}"
    return f"{abs(score.score()) / 100:.1f}"


def templates_file():
    base = os.environ.get("LOCALAPPDATA")
    if base:
        folder = os.path.join(base, "Vexmate")
        try:
            os.makedirs(folder, exist_ok=True)
            return os.path.join(folder, "pieces2.npz")
        except OSError:
            pass
    return os.path.join(USER, "pieces2.npz")


def learn(img):
    """If the screen shows a starting position, learn the piece shapes."""
    shapes = squares(img, True)
    used = {s for s, q in shapes.items() if np.count_nonzero(q) >= q.size * 0.08}
    if used != set(chess.SquareSet(chess.BB_RANK_1 | chess.BB_RANK_2 |
                                   chess.BB_RANK_7 | chess.BB_RANK_8)):
        return None
    def light(rank):             # brightness of the pieces on one screen row
        return sum(float(shapes[chess.square(f, rank)].mean()) for f in range(8))
    white_bottom = light(0) + light(1) > light(6) + light(7)
    start = chess.Board()
    templates = [(start.piece_at(s).symbol(), q)
                 for s, q in squares(img, white_bottom).items() if start.piece_at(s)]
    np.savez(templates_file(), names=[t[0] for t in templates],
             shapes=[t[1] for t in templates])
    return templates


def features(square):
    """Outline of a piece (independent of colour and theme) and how tall it is."""
    mask = (square != 0).astype(np.uint8)
    outside = cv2.copyMakeBorder(mask, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    cv2.floodFill(outside, None, (0, 0), 2)
    solid = (outside[1:-1, 1:-1] != 2).astype(np.uint8)         # holes filled in
    ys, xs = np.nonzero(solid)
    if not len(ys):
        return np.zeros((32, 32), np.float32), 0.0
    cut = solid[ys.min():ys.max()+1, xs.min():xs.max()+1].astype(np.float32)
    side = max(cut.shape)
    frame = np.zeros((side, side), np.float32)
    left = (side - cut.shape[1]) // 2
    frame[side-cut.shape[0]:, left:left+cut.shape[1]] = cut
    return cv2.resize(frame, (32, 32), interpolation=cv2.INTER_AREA), cut.shape[0] / 48


def plausible(seen):
    """Could this be a real chess position?"""
    values = list(seen.values())
    if values.count("K") != 1 or values.count("k") != 1:
        return False
    for pieces in (values.count, ):
        white = sum(1 for v in values if v and v.isupper())
        black = sum(1 for v in values if v and v.islower())
        if white > 16 or black > 16 or pieces("P") > 8 or pieces("p") > 8:
            return False
    return not any(seen[x] in ("P", "p") for x in chess.SquareSet(chess.BB_BACKRANKS))


def recognise(img):
    """Read a board never seen before (mid-game) using general piece outlines,
    then keep this theme's own shapes for exact matching."""
    try:
        data = np.load(os.path.join(DATA, "generic.npz"))
    except OSError:
        return None
    names, outlines, talls = data["names"], data["shapes"], data["talls"]
    shapes = squares(img, True)                      # screen order
    heights = [features(q)[1] for q in shapes.values()
               if np.count_nonzero(q) >= q.size * 0.08]
    highest = max(heights, default=1) or 1          # sizes relative to the tallest
    seen, found = {}, []
    for where, square in shapes.items():
        if np.count_nonzero(square) < square.size * 0.08:
            seen[where] = None
            continue
        outline, tall = features(square)
        inside = cv2.erode((square != 0).astype(np.uint8), np.ones((5, 5), np.uint8))
        values = square[inside > 0] if inside.any() else square[square != 0]
        white = np.median(values) > 0
        scores = [np.abs(outline - o).mean() + abs(tall / highest - t / talls.max()) if str(n).isupper() == white
                  else 9 for n, o, t in zip(names, outlines, talls)]
        best = int(np.argmin(scores))
        seen[where] = str(names[best])
        found.append((scores[best], str(names[best]), square))
    # exactly one king each: keep the most king-like, rename the other to a queen
    for king, queen in (("K", "Q"), ("k", "q")):
        kings = [w for w, v in seen.items() if v == king]
        if len(kings) > 1:
            keep = min(kings, key=lambda w: np.abs(
                features(shapes[w])[0] - outlines[list(names).index(king)]).mean())
            for w in kings:
                if w != keep:
                    seen[w] = queen
    if not plausible(seen):
        return None
    return [(seen[w], shapes[w]) for w in shapes if seen[w]]


def known_style(img):
    """The built-in piece style that fits this board best."""
    try:
        data = np.load(os.path.join(DATA, "themes.npz"))
    except OSError:
        return None
    pieces = [q for q in squares(img, True).values()
              if np.count_nonzero(q) >= q.size * 0.08]
    best = (1800, None)                  # worse than this is not the same style
    for i in range(len(data.files) // 2):
        templates = [(str(n), q) for n, q in zip(data[f"names{i}"], data[f"shapes{i}"])]
        errors = []
        for q in pieces:
            window = cv2.copyMakeBorder(q.astype(np.float32), 4, 4, 4, 4,
                                        cv2.BORDER_CONSTANT, value=0)
            errors.append(min(cv2.matchTemplate(
                window, t.astype(np.float32), cv2.TM_SQDIFF).min()
                for _, t in templates) / q.size)
        if errors and np.mean(errors) < best[0] and plausible(
                read_board(img, True, templates)):
            best = (np.mean(errors), templates)
    return best[1]


def write_report(img, seen, lit, note):
    """board.png and debug.txt show what the program sees."""
    try:
        here = USER
        cv2.imwrite(os.path.join(here, "board.png"), img)
        rows = ["".join(seen.get(chess.square(f, r)) or "." for f in range(8))
                for r in range(7, -1, -1)] if seen else []
        with open(os.path.join(here, "debug.txt"), "w") as f:
            f.write(f"{note}\nsize {img.shape}\nhighlight "
                    f"{[chess.square_name(x) for x in lit]}\n" + "\n".join(rows))
    except Exception as e:
        log(e)


def find_templates(img):
    """Shapes that make sense of what is on screen right now."""
    fresh = known_style(img)
    if fresh is None:
        saved = load_templates()
        if saved and plausible(read_board(img, True, saved)):
            return saved
        fresh = recognise(img)
    if fresh:
        np.savez(templates_file(), names=[t[0] for t in fresh],
                 shapes=[t[1] for t in fresh])
    return fresh


def load_templates():
    try:
        data = np.load(templates_file())
        return list(zip([str(n) for n in data["names"]], data["shapes"]))
    except OSError:
        return None


def facing(img, templates):
    """True if White is at the bottom of the screen."""
    seen = read_board(img, True, templates)
    white = [chess.square_rank(s) for s, p in seen.items() if p and p.isupper()]
    black = [chess.square_rank(s) for s, p in seen.items() if p and p.islower()]
    return bool(not white or not black or np.mean(white) <= np.mean(black))


def read_board(img, white_bottom, templates):
    result = {}
    for s, sq in squares(img, white_bottom).items():
        if np.count_nonzero(sq) < sq.size * 0.08:
            result[s] = None
        else:
            window = cv2.copyMakeBorder(sq.astype(np.float32), 4, 4, 4, 4,
                                        cv2.BORDER_CONSTANT, value=0)
            result[s] = min(templates, key=lambda t: cv2.matchTemplate(
                window, t[1].astype(np.float32), cv2.TM_SQDIFF).min())[0]
    return result


def mismatches(board, seen):
    total = 0
    for s in chess.SQUARES:
        p = board.piece_at(s)
        total += (p.symbol() if p else None) != seen[s]
    return total


def find_moves(board, seen):
    """The 1 or 2 legal moves that explain what is on screen."""
    if mismatches(board, seen) == 0:
        return []
    firsts = list(board.legal_moves)
    for m in firsts:
        board.push(m)
        ok = mismatches(board, seen) == 0
        board.pop()
        if ok:
            return [m]
    for a in firsts:
        board.push(a)
        for b in list(board.legal_moves):
            board.push(b)
            ok = mismatches(board, seen) == 0
            board.pop()
            if ok:
                board.pop()
                return [a, b]
        board.pop()
    return []


def win_chance(score):
    cp = max(-2000, min(2000, score.score(mate_score=2000)))
    return 100 / (1 + math.exp(-0.00368 * cp))


def open_engine(path, threads):
    engine = chess.engine.SimpleEngine.popen_uci(
        path, **({"creationflags": 0x08000000} if os.name == "nt" else {}))
    engine.configure({"Threads": threads, "Hash": 256})
    return engine


def quiet_threads():
    """A third of the cores, at most 4: strong enough, and the fan stays calm."""
    return max(1, min(4, (os.cpu_count() or 4) // 3))


class Brain:
    """One strong Stockfish on all cores. The bar, the hint and the ratings all
    read the same analysis, so they cannot contradict each other."""
    def __init__(self, path, send):
        self.path, self.send, self.spare = path, send, 0
        self.target, self.queue, self.results = None, [], {}
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.work, daemon=True)
        self.thread.start()

    def set(self, board):
        if self.target is None or board.fen() != self.target.fen():
            self.target = board.copy()

    def want(self, board):
        """Make sure this position gets at least a short look."""
        if not board.is_game_over():
            self.queue.append(board.copy())

    def get(self, board):
        return self.results.get(board.fen(), {"lines": None, "depth": 0, "time": 0})

    def work(self):
        engine, run, fen, sent, last = None, None, None, None, 0
        while not self.done.is_set():
            time.sleep(0.05)
            try:
                if engine is None:
                    engine = open_engine(self.path, quiet_threads())
                while self.queue and self.get(self.queue[0])["time"] >= 0.9:
                    self.queue.pop(0)
                board = self.queue[0] if self.queue else self.target
                if board is None:
                    continue
                if board.fen() != fen:
                    if run:
                        run.stop()
                    run, fen, last = None, board.fen(), time.time()
                    if not board.is_game_over():
                        run = engine.analysis(board, chess.engine.Limit(time=3.5),
                                              multipv=min(2, board.legal_moves.count()))
                if run:
                    entry = self.results.setdefault(fen, {"lines": None, "depth": 0, "time": 0})
                    now = time.time()
                    entry["time"] += now - last
                    last = now
                    lines = [dict(i) for i in run.multipv]
                    if lines and all("pv" in i and "score" in i and not i.get("lowerbound")
                                     and not i.get("upperbound") for i in lines):
                        depth = min(i.get("depth", 0) for i in lines)
                        if depth >= entry["depth"]:
                            entry["lines"], entry["depth"] = lines, depth
                shown = self.target
                if shown is None:
                    continue
                end = shown.outcome()
                if end:
                    score = chess.engine.Cp(0) if end.winner is None else \
                        chess.engine.MateGiven if end.winner else chess.engine.Mate(-0)
                else:
                    entry = self.get(shown)
                    if not entry["lines"]:
                        continue
                    score = entry["lines"][0]["score"].white()
                    if entry["depth"] < 10 and score.mate() is None:
                        continue          # too shallow: the number would jump
                if (shown.fen(), str(score)) != sent:
                    sent = (shown.fen(), str(score))
                    self.send(score)
            except Exception as e:        # engine stopped: start a fresh one
                log(e)
                engine, run, fen = None, None, None
                time.sleep(1)
        if engine:
            engine.close()

    def quit(self):
        self.done.set()


def log(error):
    try:
        with open(os.path.join(USER, "error.log"), "a") as f:
            f.write(f"{time.ctime()}  {error!r}\n{traceback.format_exc()}\n")
    except OSError:
        pass


def rate(lines, board, move, book, last_loss):
    side = board.turn
    best = lines[0]
    best_move = best["pv"][0]
    best_name = board.san(best_move)
    name = board.san(move)
    value = {1: 1, 2: 3, 3: 3, 4: 5, 5: 9, 6: 0}
    victim = board.piece_type_at(move.to_square)
    gained = value[victim] if victim else 0
    moved = value[board.piece_type_at(move.from_square)]
    after = board.copy()
    after.push(move)
    score = next((i["score"].pov(side) for i in lines if i["pv"][0] == move),
                 lines[-1]["score"].pov(side))
    loss = max(0, win_chance(best["score"].pov(side)) - win_chance(score))
    # Simple "brilliant" test: a sound piece sacrifice
    sacrifice = moved >= 3 and moved - gained >= 2 and any(
        m.to_square == move.to_square for m in after.legal_moves) and (
        not after.is_attacked_by(side, move.to_square) or any(
            value[after.piece_type_at(a)] < moved
            for a in after.attackers(not side, move.to_square)))
    after_book = after.epd() in book
    if after_book and loss < 10:
        label = "Book"
    elif loss < 2 and sacrifice and 45 < win_chance(score) and (
            score.is_mate() or win_chance(score) < 97):
        label = "Brilliant !!"
    elif (move == best_move and len(lines) > 1 and win_chance(best["score"].pov(side))
          - win_chance(lines[1]["score"].pov(side)) >= 10 and not victim):
        label = "Great !"
    elif move == best_move:
        label = "Best move"
    elif loss < 2:
        label = "Excellent"
    elif loss < 5:
        label = "Good"
    elif loss >= 10 and last_loss >= 10 and win_chance(score) >= 40:
        label = "Miss"      # the opponent erred and it was not punished
    elif loss < 10:
        label = "Inaccuracy ?!"
    elif loss < 20:
        label = "Mistake ?"
    else:
        label = "Blunder ??"
    drop = best["score"].pov(side).score(mate_score=10000) - score.score(mate_score=10000)
    if drop >= 250 and label.split()[0] in ("Excellent", "Good", "Book", "Inaccuracy"):
        label, loss = "Mistake ?", max(loss, 10)
    tip = f"  (better was {best_name})" if loss >= 5 else ""
    return f"{name}: {label}{tip}", loss


HERE = APP


PY312_URL = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-{}.exe"


def data_folder():
    base = os.environ.get("LOCALAPPDATA")
    folder = os.path.join(base, "Vexmate") if base else USER
    os.makedirs(folder, exist_ok=True)
    return folder


def maia_marker():
    return os.path.join(data_folder(), "maia.ok")


def python_exe():
    """PyTorch has no build for the newest Python, so Maia may use its own 3.12."""
    if (3, 10) <= sys.version_info[:2] <= (3, 12):
        return sys.executable.replace("pythonw.exe", "python.exe")
    local = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python")
    for path in (os.path.join(data_folder(), "py312", "python.exe"),
                 os.path.join(HERE, "py312", "python.exe"),
                 os.path.join(local, "Python312-arm64", "python.exe"),
                 os.path.join(local, "Python312", "python.exe")):
        if os.path.isfile(path):
            return path
    return None


def install_python(tell):
    """A private Python 3.12 inside this folder. Your own Python is not touched."""
    kind = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "amd64"
    setup = os.path.join(USER, "python312-setup.exe")
    tell("Downloading Python 3.12 for Maia (about 25 MB)...")
    urllib.request.urlretrieve(PY312_URL.format(kind), setup)
    tell("Installing Python 3.12 into the coach folder...")
    done = subprocess.run([
        setup, "/quiet", "InstallAllUsers=0", "TargetDir=" + os.path.join(data_folder(), "py312"),
        "PrependPath=0", "AssociateFiles=0", "Include_launcher=0", "Shortcuts=0",
        "Include_test=0", "Include_doc=0", "Include_tcltk=0", "Include_pip=1"])
    os.remove(setup)
    if done.returncode or not python_exe():
        raise RuntimeError(f"Python 3.12 installer failed (code {done.returncode}).")


def maia_env():
    """Maia's code ships inside this folder (maia3/)."""
    return dict(os.environ, PYTHONPATH=HERE)


def own_model():
    """A model file the user downloaded by hand into maia_model/."""
    found = sorted(glob.glob(os.path.join(USER, "maia_model", "*.pt")))
    return found[0] if found else None


def maia_command():
    command = [python_exe(), "-m", "maia3.uci", "--model", "maia3-5m", "--device", "cpu",
               "--no-use-amp", "--use-uci-history", "--temperature", "0"]
    model = own_model()
    if model:
        command += ["--checkpoint-path", model]
    return command


def install_maia(tell):
    """Does the real setup only once; afterwards it returns immediately."""
    if python_exe() and os.path.isfile(maia_marker()):
        return
    set_up_maia(tell)
    with open(maia_marker(), "w") as f:
        f.write("ok")


def set_up_maia(tell):
    """One-time download of PyTorch and, unless supplied, the Maia model."""
    if not python_exe():
        install_python(tell)
    hidden = {"creationflags": 0x08000000} if os.name == "nt" else {}

    def run(*args):
        done = subprocess.run([python_exe(), *args], capture_output=True, text=True,
                              env=maia_env(), **hidden)
        if done.returncode:
            raise RuntimeError(done.stderr[-700:])

    def has(module):
        try:
            run("-c", "import " + module)
            return True
        except RuntimeError:
            return False

    if not has("torch"):
        tell("Downloading PyTorch (large, a few minutes)...")
        run("-m", "pip", "install", "torch",
            "--index-url", "https://download.pytorch.org/whl/cpu")
    if not (has("chess") and has("numpy") and has("huggingface_hub")):
        tell("Installing helper libraries...")
        run("-m", "pip", "install", "chess==1.11.2", "numpy", "huggingface-hub")
    run("-c", "import torch")        # show the real reason if it cannot load
    if not own_model():
        tell("Downloading the Maia brain...")
        run("-m", "maia3.cache", "--model", "maia3-5m")


MAIA_LOG = os.path.join(USER, "maia.log")


def maia_error(e):
    """The last lines Maia wrote, so the real reason is visible."""
    try:
        with open(MAIA_LOG, errors="replace") as f:
            tail = f.read()[-600:]
    except OSError:
        tail = ""
    return f"Maia failed: {type(e).__name__} {e}\n{tail}"


def maia_threads():
    return max(1, min(2, (os.cpu_count() or 4) // 4))


def start_maia():
    """Few threads (more would fight with Stockfish and crawl); the model is read
    from disk without asking the internet first."""
    n = str(maia_threads())
    for offline in ("1", "0"):
        env = dict(maia_env(), OMP_NUM_THREADS=n, MKL_NUM_THREADS=n,
                   OMP_WAIT_POLICY="PASSIVE", HF_HUB_OFFLINE=offline)
        try:
            # Without a console the child has no error output: give it a file.
            with open(MAIA_LOG, "w") as errors:
                engine = chess.engine.SimpleEngine.popen_uci(
                    maia_command(), timeout=180, env=env, stderr=errors,
                    **({"creationflags": 0x08000000} if os.name == "nt" else {}))
            engine.ping()
            engine.configure({"SelfElo": 1400, "OppoElo": 1400})
            engine.play(chess.Board(), chess.engine.Limit(nodes=1))   # loads the model
            return engine
        except Exception:
            if offline == "0":
                raise


class Maia:
    """Asks Maia what a human of the chosen rating would play, in the background.
    One instance lives as long as the program, so the model loads only once."""
    instance = None

    @classmethod
    def get(cls):
        if cls.instance is None:
            cls.instance = cls()
        return cls.instance

    def __init__(self):
        self.wanted, self.answers = queue.Queue(), {}
        threading.Thread(target=self.work, daemon=True).start()

    def ask(self, board, elo):
        """The move, an error text, or None while still thinking."""
        key = (board.fen(), elo)
        if key not in self.answers:
            self.answers[key] = None
            self.wanted.put((key, board.copy()))
        answer = self.answers[key]
        if isinstance(answer, str):
            del self.answers[key]          # try again next time
        return answer

    def work(self):
        engine = None
        while True:
            (fen, elo), board = self.wanted.get()
            while not self.wanted.empty():          # skip positions already gone
                self.answers.pop((fen, elo), None)
                (fen, elo), board = self.wanted.get()
            try:
                if engine is None:
                    engine = start_maia()
                engine.configure({"SelfElo": elo, "OppoElo": elo})
                self.answers[(fen, elo)] = engine.play(
                    board, chess.engine.Limit(nodes=1)).move
            except Exception as e:
                log(e)
                self.answers[(fen, elo)] = maia_error(e)
                if engine is None and os.path.isfile(maia_marker()):
                    os.remove(maia_marker())      # something is missing: check next time
                if engine:
                    engine.close()
                engine = None


def watch(area, path, events, stop, ask):
    while not stop.is_set():
        opened = []
        try:
            follow(area, path, events, stop, ask, opened)
        except Exception as e:
            log(e)
            events.put(("status", f"Restarting after an error: {e}", stop))
            time.sleep(0.2)
        finally:
            for item in opened:
                try:
                    item.quit()
                except Exception:
                    pass


class Predictor:
    """Scores EVERY legal move while the player is still thinking, so the icon
    is ready the moment a piece lands."""
    def __init__(self, path):
        self.path, self.target, self.tables = path, None, {}
        self.done = threading.Event()
        threading.Thread(target=self.work, daemon=True).start()

    def set(self, board):
        if self.target is None or board.fen() != self.target.fen():
            self.target = board.copy()

    def get(self, board):
        return self.tables.get(board.fen(), (0, None))     # (depth, lines)

    def work(self):
        engine, run, fen, count = None, None, None, 0
        while not self.done.is_set():
            time.sleep(0.08)
            board = self.target
            if board is None:
                continue
            try:
                if engine is None:
                    engine = open_engine(self.path, 1)
                if board.fen() != fen:
                    if run:
                        run.stop()
                    run, fen = None, board.fen()
                    count = board.legal_moves.count()
                    if not board.is_game_over():
                        run = engine.analysis(board, chess.engine.Limit(time=2.0),
                                              multipv=count)
                if run:
                    lines = [dict(i) for i in run.multipv]
                    if len(lines) == count and all("pv" in i and "score" in i for i in lines):
                        depth = min(i.get("depth", 0) for i in lines)
                        if depth >= self.tables.get(fen, (0, None))[0]:
                            self.tables[fen] = (depth, lines)
            except Exception as e:
                log(e)
                engine, run, fen = None, None, None
                time.sleep(1)
        if engine:
            engine.close()

    def quit(self):
        self.done.set()


def follow(area, path, events, stop, ask, opened):
    def say(text):
        events.put(("status", text, stop))

    with mss.mss() as sct:
        img = grab(sct, area)
        templates = learn(img) or find_templates(img)
        started = time.time()
        while templates is None and not stop.is_set():
            if time.time() - started > 3:
                write_report(img, None, [], "pieces not recognised")
                say("I can't read the pieces. Press Board and drag again.")
            time.sleep(0.3)
            area["beat"] = time.time()
            img = grab(sct, area)
            templates = learn(img) or find_templates(img)
            if templates is None and time.time() - started > 4:
                templates = load_templates()        # last resort: what we knew
        if stop.is_set():
            return
        white = facing(img, templates)
        brain = Brain(path, lambda score: events.put(("eval", (white, score), stop)))
        brain.spare = maia_threads() + 1 if area.get("maia") else 0
        opened.append(brain)
        predictor = Predictor(path)
        opened.append(predictor)
        book = load_book()
        board, last_loss = None, 0
        last, since, tried = None, 0, 0
        cache = {}       # first rating of a move is final: it never changes later
        hinted = {}      # moves the lamp suggested
        pending = []     # moves waiting for their rating
        wanted = 0       # time the lamp was pressed
        choice = ("stockfish", 0)   # which brain gives the hint
        waiting_said, prepared, restyled = 0, None, 0
        previous, reading = None, None
        reported = False
        hint_lit = None  # highlight on screen when the arrow was drawn
        say("On. Watching the board.")
        settled = time.time()
        good, matched, looked = area.get("good"), time.time(), 0
        kept = area.get("board")
        show_last = False
        if (kept is not None and kept.move_stack
                and not mismatches(kept, read_board(img, white, templates))):
            show_last = True
            board = kept.copy()

        def add(before, move, mine):
            pending.append((before.copy(), move, mine, time.time()))

        if show_last:                       # icon for the move already played
            earlier = board.copy()
            move = earlier.pop()
            add(earlier, move, earlier.turn == white)

        def settle():
            nonlocal last_loss
            while pending:
                before, move, mine, since_added = pending[0]
                key = (before.epd(), move)
                if key not in cache:
                    depth, table = predictor.get(before)
                    if depth < 8 and not (table and time.time() - since_added > 2):
                        if table is None and time.time() - since_added > 6:
                            pending.pop(0)
                            continue
                        predictor.set(before)      # finish this position first
                        return
                    lines = list(table)
                    deep = brain.get(before)["lines"]
                    engine_choice = deep and deep[0]["pv"][0]
                    if move in (hinted.get(before.fen()), engine_choice):
                        own = next(i for i in lines if i["pv"][0] == move)
                        top = {"pv": [move], "score": lines[0]["score"]}
                        lines = [top] + [i for i in lines if i is not own]
                    text, loss = rate(lines, before, move, book, last_loss)
                    label = text.split(": ", 1)[1].split()[0]
                    cache[key] = (label, f"{'You' if mine else 'Bot'} {text}", loss)
                label, message, last_loss = cache[key]
                pending.pop(0)
                if not pending:
                    events.put(("move", (white, move.to_square, label, message), stop))

        def position_now(seen, lit):
            movers = {seen[x].isupper() for x in lit if seen[x]}
            same = board is not None and not mismatches(board, seen)
            if len(movers) == 1:
                turn = not movers.pop()
            elif same:
                turn = board.turn
            elif not mismatches(chess.Board(), seen):
                turn = chess.WHITE
            else:
                turn = white
            if same and board.turn == turn:
                return board.copy()
            fresh = position(seen, turn)
            return fresh if fresh.is_valid() else None

        def hint(now):
            """Show the arrow once the strong engine is sure enough."""
            nonlocal wanted, waiting_said
            brain.set(now)
            entry = brain.get(now)
            if choice[0] == "maia":
                maia = Maia.get()
                answer = maia.ask(now, choice[1])
                if answer is None:
                    if waiting_said != wanted:
                        waiting_said = wanted
                        say("Maia is thinking (first time is slow)...")
                    return False
                if isinstance(answer, str):
                    wanted = 0
                    say(answer)
                    return False
                name = chess.piece_name(now.piece_type_at(answer.from_square))
                text = (f"Maia {'White' if now.turn else 'Black'} {name} "
                        f"{chess.square_name(answer.from_square)} \u2192 "
                        f"{chess.square_name(answer.to_square)}")
                events.put(("hint", (white, answer.from_square, answer.to_square, text), stop))
                wanted = 0          # not marked "best": Stockfish still judges it
                return True
            if not entry["lines"]:
                return False
            if entry["depth"] < 18 and entry["time"] < 1.5 and time.time() - wanted < 3:
                return False
            move = entry["lines"][0]["pv"][0]
            hinted[now.fen()] = move
            name = chess.piece_name(now.piece_type_at(move.from_square))
            text = (f"{'White' if now.turn else 'Black'} {name} {chess.square_name(move.from_square)}"
                    f" \u2192 {chess.square_name(move.to_square)}")
            if move.promotion:
                text += f" = {chess.piece_name(move.promotion)}"
            events.put(("hint", (white, move.from_square, move.to_square, text), stop))
            wanted = 0
            brain.queue.clear()
            with open(os.path.join(USER, "last_position.txt"), "w") as f:
                f.write(f"{now.fen()}\nhint: {move}  depth: {entry['depth']}\n")
            return True

        while not stop.is_set():
            time.sleep(0.01)
            area["beat"] = time.time()
            if board is not None:
                area["board"] = board
            settle()
            if board is not None:
                if not wanted:
                    brain.set(board)
                if not pending:
                    predictor.set(board)
            img = grab(sct, area)
            look = (id(templates), len(templates), white)
            if (previous is not None and previous[0] == look and previous[1].shape == img.shape
                    and cv2.norm(img, previous[1], cv2.NORM_INF) <= 8):
                seen, lit = reading
                if time.time() - since > 1:
                    time.sleep(0.07)          # nothing is happening: rest
            else:
                seen = read_board(img, white, templates)
                lit = yellow_squares(img, white)
                previous, reading = (look, img), (seen, lit)
            kings = {"K", "k"} <= set(seen.values())
            if (kings if board is None else not mismatches(board, seen)):
                if board is not None:
                    good, matched = img, time.time()
                    area["good"] = img       # lets Reload find the board again
            elif (good is not None and time.time() - matched > 1.2
                  and time.time() - looked > 1.5):
                looked = time.time()
                if not kings:
                    if relocate(sct, area, good):
                        events.put(("clear", None, stop))
                        say("Found the board again.")
                        continue
            if (seen, lit) != last:            # something is still moving
                last, since, tried = (seen, lit), time.time(), 0
                if time.time() - settled < 1.5:
                    continue
                still = 0.3                    # flickering too long: read it anyway
            else:
                still = time.time() - since
                if still >= 0.15:
                    settled = time.time()
            if not ask.empty():
                while not ask.empty():
                    choice = ask.get()
                wanted = wanted or time.time()
            if still >= 0.4 and len(lit) == 0 and (
                    board is None or board.fen() != chess.Board().fen()):
                fresh = learn(img)
                if fresh:
                    templates, white = fresh, facing(img, fresh)
                    board, last_loss, wanted, hint_lit = chess.Board(), 0, 0, None
                    pending.clear()
                    cache.clear()
                    hinted.clear()
                    events.put(("clear", None, stop))
                    say("New game.")
                    continue
            if still >= 1.0 and time.time() - restyled > 3 and (
                    board is None or mismatches(board, seen) > 6):
                restyled = time.time()
                other = known_style(img)
                if other and plausible(read_board(img, white, other)):
                    templates, board = other, None
                    continue
            if not reported and still >= 1.2:       # tell the player it is working
                reported = True
                count = sum(v is not None for v in seen.values())
                good_read = board is not None and not mismatches(board, seen)
                write_report(img, seen, lit, "ok" if good_read else "position not valid")
                say(f"Seeing {count} pieces" if good_read else
                    "I can't read the position. Send board.png and debug.txt.")
            level = area.get("maia")
            if level and board is not None and not mismatches(board, seen):
                if prepared != (board.fen(), level):
                    prepared = (board.fen(), level)
                    Maia.get().ask(board, level)
            if wanted and still >= 0.15:
                now = position_now(seen, lit)
                if now is None:
                    if time.time() - wanted > 2:
                        wanted = 0
                        cv2.imwrite(os.path.join(USER, "board.png"), img)
                        say("I can't read the pieces clearly. Send me board.png.")
                elif now.is_game_over():
                    wanted = 0
                    say("The game is over.")
                elif hint(now):
                    hint_lit = set(lit)
                    cv2.imwrite(os.path.join(USER, "board.png"), img)
            if board is not None and not mismatches(board, seen):
                continue
            if hint_lit:
                if lit == hint_lit:
                    continue      # no new move yet: keep the arrow on screen
                events.put(("clear", None, stop))     # new move: remove the arrow,
                hint_lit, last = None, None           # then read a clean screen
                time.sleep(0.12)
                continue
            if board is not None:
                moves = find_moves(board, seen)
                if not moves and still >= 0.25:
                    moves = highlight_move(board, seen, lit)
                if moves:
                    marked = {moves[-1].from_square, moves[-1].to_square} <= lit
                    # highlighted squares confirm the move: no need to wait
                    if (not marked and len(lit) >= 2 and still < 0.6) or (
                            not marked and still < 0.15):
                        continue
                    wanted = 0
                    events.put(("clear", None, stop))
                    for move in moves:
                        add(board, move, board.turn == white)
                        board.push(move)
                    if lit:
                        adapt(templates, board, img, white, seen)
                    settle()
                    continue
                if still < 0.12:
                    continue
                old = rewind(board, seen)
                if old is not None:
                    board, last_loss, wanted = old, 0, 0
                    pending.clear()
                    events.put(("clear", None, stop))
                    if board.move_stack:
                        before = board.copy()
                        move = before.pop()
                        add(before, move, before.turn == white)
                    continue
                if still < 0.25:
                    continue
            elif still < 0.15:
                continue
            if time.time() - tried < 0.3:
                continue
            tried = time.time()
            found = last_move(seen, lit)       # joined mid-game, or lost track
            if found:
                new, move = found
                pending.clear()
                events.put(("clear", None, stop))
                add(new, move, new.turn == white)
                new.push(move)
                board, last_loss = new, 0
            elif not mismatches(chess.Board(), seen):
                pending.clear()
                events.put(("clear", None, stop))
                board, last_loss = chess.Board(), 0
            elif still >= 0.7 and (          # repair from the pieces alone
                    board is None or still >= 2.5 or
                    (len(lit) <= 2 and sum(v is not None for v in seen.values())
                     <= len(board.piece_map()))):
                movers = {seen[x].isupper() for x in lit if seen[x]}
                turn = not movers.pop() if len(movers) == 1 else \
                    (not board.turn if board is not None else white)
                new = position(seen, turn)
                if not new.is_valid():
                    new = position(seen, not turn)
                if new.is_valid():
                    pending.clear()
                    events.put(("clear", None, stop))
                    board, last_loss = new, 0
                    say("Position repaired. Carry on.")
                elif still >= 3:
                    say("I can't see the whole board. Is something covering it?")


def draw_bar(canvas, width, height, white_bottom, score):
    cp = score.score(mate_score=10000)
    share = 1 / (1 + math.exp(-0.00368 * max(-10000, min(10000, cp))))
    if score.mate() is not None:
        share = 1.0 if cp > 0 else 0.0
    h = int(height * share)
    canvas.delete("all")
    canvas.create_rectangle(0, 0, width, height, fill="#403d39", width=0)
    y = height - h if white_bottom else 0
    canvas.create_rectangle(0, y, width, y + h, fill="#f4f4f4", width=0)
    at_bottom = (cp >= 0) == white_bottom
    canvas.create_text(width/2, height - 12 if at_bottom else 12, text=eval_text(score),
                       fill="#222222" if cp >= 0 else "white",
                       font=("Segoe UI", -13, "bold"))


def make_bar(root, area, place):
    width, height = 36, area["height"]
    top = tk.Toplevel(root)
    top.overrideredirect(True)
    top.geometry(f"{width}x{height}+{max(0, area['left'] - width - 8)}+{area['top']}")
    top.attributes("-topmost", True)
    canvas = tk.Canvas(top, width=width, height=height, highlightthickness=0, bg="#403d39")
    canvas.pack()
    if place:
        top.geometry(f"+{place[0]}+{place[1]}")
    grip = [0, 0]

    def press(e):
        grip[:] = e.x, e.y

    def drag(e):              # drag the bar anywhere; the spot is remembered
        place[:] = e.x_root - grip[0], e.y_root - grip[1]
        top.geometry(f"+{place[0]}+{place[1]}")

    canvas.config(cursor="fleur")
    canvas.bind("<ButtonPress-1>", press)
    canvas.bind("<B1-Motion>", drag)
    if os.name == "nt":
        top.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(top.winfo_id())
        ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, 0x11)
    return top, canvas, width, height


class Arrow:
    """A steady light-green arrow from the piece to where it should go."""
    def __init__(self, root):
        self.root, self.top = root, None

    def show(self, area, white, squares):
        self.hide()
        cell = area["width"] / 8

        def centre(square):
            col, row = chess.square_file(square), 7 - chess.square_rank(square)
            if not white:
                col, row = 7 - col, 7 - row
            return (col + 0.5) * cell, (row + 0.5) * cell

        side = area["width"]
        top = self.top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.geometry(f"{side}x{side}+{area['left']}+{area['top']}")
        canvas = tk.Canvas(top, width=side, height=side, bg="#ff00ff",
                           highlightthickness=0, bd=0)
        canvas.pack()
        (x1, y1), (x2, y2) = centre(squares[0]), centre(squares[1])
        points = [(x1, y1), (x2, y2)]
        dx, dy = abs(x2 - x1) / cell, abs(y2 - y1) / cell
        if {round(dx), round(dy)} == {1, 2}:      # knight: an L, long side first
            points.insert(1, (x2, y1) if dx > dy else (x1, y2))
        canvas.create_line(*[v for point in points for v in point], fill="#5ec8ff",
                           joinstyle="miter",
                           width=max(6, int(cell * 0.18)), arrow="last",
                           arrowshape=(cell*0.45, cell*0.48, cell*0.18), capstyle="round")
        if os.name == "nt":
            top.attributes("-transparentcolor", "#ff00ff")
            top.attributes("-alpha", 0.8)
            top.update_idletasks()
            u32 = ctypes.windll.user32
            hwnd = u32.GetParent(top.winfo_id())
            style = u32.GetWindowLongW(hwnd, -20)
            u32.SetWindowLongW(hwnd, -20, style | 0x80000 | 0x20 | 0x80 | 0x08000000)
            u32.SetWindowDisplayAffinity(hwnd, 0x11)

    def hide(self):
        if self.top:
            self.top.destroy()
            self.top = None


SIZES = {"bar": (380, 56), "card": (210, 190), "dock": (68, 288)}
NAMES = {"bar": "Slim bar", "card": "Mini card", "dock": "Side dock"}
KEY = (255, 0, 255)     # this colour is see-through on Windows


def ui_font(size):
    for name in ("segoeuib.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def make_sounds(folder):
    """Soft, close-up ASMR clicks: one for pressing down, one for letting go."""
    rate = 44100
    noise = np.random.default_rng(11)

    def stroke(length, snap, body, level):
        t = np.arange(int(rate * length)) / rate
        crisp = np.diff(noise.standard_normal(len(t) + 1))           # airy tick
        crisp = np.convolve(crisp, np.ones(4)/4, "same") * np.exp(-t * snap)
        thock = np.sin(2*np.pi*body*t) * np.exp(-t * 120)           # soft key body
        return level * (0.55 * crisp + thock) * np.minimum(1, t / 0.0008)

    def click(body, gap):
        down = stroke(0.05, 420, body, 1.0)
        up = stroke(0.05, 560, body * 1.7, 0.55)
        return np.concatenate([down, np.zeros(int(rate * gap)), up, np.zeros(2000)])

    sounds = {"on": click(230, 0.06), "off": click(160, 0.06),
              "lamp": click(200, 0.07), "hint": click(260, 0.045)}
    os.makedirs(folder, exist_ok=True)
    for name, data in sounds.items():
        path = os.path.join(folder, name + ".wav")
        if not os.path.isfile(path):
            pcm = (data / np.abs(data).max() * 11000).astype(np.int16)
            with wave.open(path, "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(rate)
                f.writeframes(pcm.tobytes())


def play(folder, name):
    try:
        import winsound
        winsound.PlaySound(os.path.join(folder, name + ".wav"),
                           winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except (ImportError, RuntimeError):
        pass


def press_down(img, style, z, name, t):
    """Shrink, lower and shade one button while it is being pressed."""
    hit = next((h for h in HITS[style] if h[4] == name), None)
    if hit is None or name == "fix":
        return
    depth = math.sin(math.pi * min(1, t))
    area = (int((hit[0]-2) * z), int((hit[1]-2) * z),
            int((hit[2]+2) * z), int((hit[3]+2) * z))
    key = img.crop(area)
    background = {"bar": "#15161b", "card": "#fbfbfd", "dock": "#101218"}[style]
    # keep only the button itself, so the panel around it does not get shaded
    rgb = np.array(key)[:, :, :3].astype(np.int16)
    plain = np.array([int(background[i:i+2], 16) for i in (1, 3, 5)])
    button = (np.abs(rgb - plain).max(axis=2) > 6).astype(np.uint8) * 255
    key.putalpha(Image.fromarray(button))
    size = tuple(max(1, int(v * (1 - 0.13 * depth))) for v in key.size)
    small = key.resize(size, Image.LANCZOS)
    alpha = small.getchannel("A")
    small = Image.alpha_composite(small, Image.new("RGBA", size, (0, 0, 0, int(65 * depth))))
    small.putalpha(alpha)
    img.paste(background, area)
    img.alpha_composite(small, (area[0] + (key.width - size[0]) // 2,
                                area[1] + (key.height - size[1]) // 2 + int(2*z*depth)))


def draw_panel(style, k, view):
    """The whole panel as one picture, drawn large and scaled down."""
    width, height = SIZES[style]
    z = k * 3
    img = Image.new("RGBA", (int(width*z), int(height*z)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    light = style == "card"
    ink, dim = ("#1b1d24", "#70757f") if light else ("#ffffff", "#9aa0ad")
    soft = "#e6e8ee" if light else "#282b35"

    def box(x, y, w, h, r, fill, line=None):
        d.rounded_rectangle([x*z, y*z, (x+w)*z - 1, (y+h)*z - 1], radius=r*z,
                            fill=fill, outline=line, width=int(z))

    def text(x, y, value, size, color=ink, anchor="mm"):
        d.text((x*z, y*z), value, font=ui_font(int(size*z)), fill=color, anchor=anchor)

    def disc(x, y, r, fill):
        d.ellipse([(x-r)*z, (y-r)*z, (x+r)*z, (y+r)*z], fill=fill)

    def icon(x, y, size):
        name = "Blunder" if view["problem"] else view["icon"]
        if name:
            art = render_icon(name, int(size*z))
            img.alpha_composite(art, (int((x - size/2)*z), int((y - size/2)*z)))
        else:
            disc(x, y, size/2 - 1, soft)

    def cross(x, y, r, color):       # drawn, so no font can leave it blank
        for dx in (-r, r):
            d.line([(x-dx)*z, (y-r)*z, (x+dx)*z, (y+r)*z], fill=color, width=int(2.2*z))

    def lamp(x, y, r):
        disc(x, y, r, "#ffc83d")
        u, dark = r / 24, "#2b2100"
        d.ellipse([(x-9*u)*z, (y-14*u)*z, (x+9*u)*z, (y+4*u)*z],
                  outline=dark, width=int(3*u*z))
        d.polygon([v*z for v in (x-5*u, y+2*u, x+5*u, y+2*u, x+4*u, y+9*u,
                                 x-4*u, y+9*u)], fill=dark)
        box(x-4*u, y+11*u, 8*u, 3.5*u, u, dark)

    on = view["on"]
    green = "#39ffb6" if not light else "#1b1d24"
    on_ink = "#06140e" if not light else "#ffffff"
    value = view["eval"]
    if style == "bar":
        box(0, 0, width, height, 28, "#15161b", "#343846")
        box(10, 10, 58, 36, 18, "#f4f4f4")
        text(39, 28, value, 14, "#111111")
        icon(94, 28, 30)
        text(116, 20, view["title"], 13, view["color"] or ink, "lm")
        text(116, 38, view["detail"], 11, dim, "lm")
        lamp(231, 28, 21)
        box(262, 14, 48, 28, 14, soft)
        text(286, 28, "BOARD", 9)
        box(316, 14, 38, 28, 14, green if on else soft)
        text(335, 28, "ON" if on else "OFF", 10, on_ink if on else ink)
        cross(367, 28, 5, dim)
    elif style == "card":
        box(0, 0, width, height, 18, "#fbfbfd", "#cdd1da")
        text(16, 20, "Vexmate", 12, ink, "lm")
        cross(194, 20, 4.5, dim)
        text(16, 57, value, 30, ink, "lm")
        lamp(176, 59, 22)
        box(12, 90, 186, 46, 12, "#eef0f4")
        icon(36, 113, 30)
        text(60, 104, view["title"], 13, view["color"] or ink, "lm")
        text(60, 122, view["detail"], 10, dim, "lm")
        box(12, 148, 90, 30, 10, soft)
        text(57, 163, "Board", 11)
        box(108, 148, 90, 30, 10, green if on else soft)
        text(153, 163, "On" if on else "Off", 11, on_ink if on else ink)
    else:
        box(0, 0, width, height, 34, "#101218", "#2c3140")
        disc(34, 36, 23, "#f4f4f4")
        text(34, 36, value, 14, "#111111")
        icon(34, 86, 36)
        lamp(34, 138, 24)
        disc(34, 188, 17, soft)
        for gx in (26, 35):          # little grid: choose the board
            for gy in (180, 189):
                box(gx, gy, 7, 7, 1, "#ffffff")
        disc(34, 229, 17, "#81b64c" if on else soft)
        text(34, 229, "ON" if on else "OFF", 10)
        cross(34, 265, 6, dim)
    if view.get("press"):
        press_down(img, style, z, *view["press"])
    img = img.resize((int(width*k), int(height*k)), Image.LANCZOS)
    out = Image.new("RGB", img.size, KEY)
    solid = Image.new("RGBA", img.size, "#15161b" if not light else "#fbfbfd")
    solid.alpha_composite(img)
    out.paste(solid, mask=img.getchannel("A").point(lambda v: 255 if v > 127 else 0))
    return out


HITS = {   # x0, y0, x1, y1, what a click does
    "bar": [(210, 7, 252, 49, "lamp"), (262, 14, 310, 42, "board"),
            (316, 14, 354, 42, "power"), (356, 14, 378, 42, "close"),
            (78, 6, 206, 50, "fix")],
    "card": [(154, 37, 198, 81, "lamp"), (12, 148, 102, 178, "board"),
             (108, 148, 198, 178, "power"), (182, 8, 208, 32, "close"),
             (12, 90, 198, 136, "fix")],
    "dock": [(10, 114, 58, 162, "lamp"), (17, 171, 51, 205, "board"),
             (17, 212, 51, 246, "power"), (20, 252, 48, 280, "close"),
             (14, 66, 54, 106, "fix")],
}


skins.setup(ui_font, render_icon)
skins.HITS.update(HITS)


class Windows:
    """The few Windows calls needed to stick the coach to another app."""
    SYSTEM = ("program manager", "click to do", "windows input experience")

    def __init__(self):
        from ctypes import wintypes
        self.w = wintypes
        self.u = ctypes.windll.user32
        for name in ("IsWindow", "IsWindowVisible", "IsIconic", "GetWindowTextLengthW"):
            getattr(self.u, name).argtypes = [wintypes.HWND]
        self.u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.u.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                                    ctypes.POINTER(wintypes.DWORD)]
        self.u.GetForegroundWindow.restype = wintypes.HWND
        self.u.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
        self.u.GetAncestor.restype = wintypes.HWND

    def process(self, hwnd):
        number = self.w.DWORD()
        self.u.GetWindowThreadProcessId(hwnd, ctypes.byref(number))
        return number.value

    def cloaked(self, hwnd):          # listed by Windows but not really on screen
        value = ctypes.c_int(0)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(
            ctypes.c_void_p(hwnd), 14, ctypes.byref(value), 4)
        return value.value != 0

    def apps(self):
        """(title, window) for the open apps."""
        found = []

        def visit(hwnd, _):
            size = self.u.GetWindowTextLengthW(hwnd)
            if size and self.u.IsWindowVisible(hwnd) and self.process(hwnd) != os.getpid():
                title = ctypes.create_unicode_buffer(size + 1)
                self.u.GetWindowTextW(hwnd, title, size + 1)
                if not self.cloaked(hwnd) and not any(
                        x in title.value.lower() for x in self.SYSTEM):
                    found.append((title.value, hwnd))
            return True

        kind = ctypes.WINFUNCTYPE(self.w.BOOL, self.w.HWND, self.w.LPARAM)
        self.u.EnumWindows(kind(visit), 0)
        return found[:20]

    def look(self, hwnd):
        """'gone' (closed), 'away' (minimised or another window in front) or 'here'."""
        if not self.u.IsWindow(hwnd):
            return "gone"
        if self.u.IsIconic(hwnd) or not self.u.IsWindowVisible(hwnd):
            return "away"
        front = self.u.GetForegroundWindow()
        if (front and self.process(front) != os.getpid()
                and self.u.GetAncestor(front, 3) != hwnd):
            return "away"
        return "here"


class StyledMenu:
    """The right-click menu in the panel's own dark style. It reads its rows
    from an ordinary tk.Menu, so every option keeps working as before."""
    W, ROW, PAD = 164, 21, 5

    def __init__(self, root, model, k):
        self.root, self.model, self.k = root, model, k
        self.top, self.job = None, None

    def px(self, v):
        return int(v * self.k)

    def show(self, x, y, menu=None, trail=()):
        self.close()
        menu = menu or self.model
        post = str(menu.cget("postcommand"))
        if post:
            menu.tk.call(post)               # e.g. refresh the list of open apps
        rows = [("back", None)] if trail else []
        last = menu.index("end")
        for i in range(0 if last is None else last + 1):
            rows.append((menu.type(i), i))
        px = self.px
        heights = [px(7) if kind == "separator" else px(self.ROW) for kind, _ in rows]
        width, height = px(self.W), sum(heights) + 2 * px(self.PAD)
        x = max(0, min(x, self.root.winfo_screenwidth() - width - 4))
        y = max(0, min(y, self.root.winfo_screenheight() - height - 4))
        self.place = (x, y)
        top = self.top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.geometry(f"{width}x{height}+{x}+{y}")
        canvas = self.canvas = tk.Canvas(top, width=width, height=height, bg="#ff00ff",
                                         highlightthickness=0, bd=0, cursor="hand2")
        canvas.pack()
        big = Image.new("RGB", (width * 3, height * 3), (255, 0, 255))
        ImageDraw.Draw(big).rounded_rectangle(
            [0, 0, width*3 - 1, height*3 - 1], radius=px(9)*3,
            fill="#15161b", outline="#3a4050", width=3)
        smooth = big.resize((width, height), Image.LANCZOS)
        inside = Image.new("L", big.size, 0)
        ImageDraw.Draw(inside).rounded_rectangle(
            [0, 0, width*3 - 1, height*3 - 1], radius=px(9)*3, fill=255)
        back = Image.new("RGB", (width, height), (255, 0, 255))
        back.paste(smooth, mask=inside.resize((width, height)).point(
            lambda v: 255 if v > 127 else 0))
        self.art = ImageTk.PhotoImage(back, master=top)
        canvas.create_image(0, 0, anchor="nw", image=self.art)
        hover = canvas.create_rectangle(0, 0, 0, 0, fill="#282b37", width=0, state="hidden")
        font = ("Segoe UI", -px(11))
        spans, at = [], px(self.PAD)
        for (kind, i), h in zip(rows, heights):
            middle = at + h // 2
            if kind == "separator":
                canvas.create_line(px(9), middle, width - px(9), middle, fill="#2c3040")
            else:
                label = "\u2039  Back" if kind == "back" else menu.entrycget(i, "label")
                off = kind != "back" and str(menu.entrycget(i, "state")) == "disabled"
                on = False
                if kind in ("radiobutton", "checkbutton"):
                    value = str(menu.getvar(str(menu.entrycget(i, "variable"))))
                    on = (value == str(menu.entrycget(i, "value")) if kind == "radiobutton"
                          else value.lower() in ("1", "true"))
                    canvas.create_oval(px(10), middle - px(3), px(16), middle + px(3),
                                       outline="#39ffb6" if on else "#565c70",
                                       fill="#39ffb6" if on else "", width=2)
                left = px(23) if kind in ("radiobutton", "checkbutton") else px(10)
                canvas.create_text(left, middle, text=label[:30], anchor="w", font=font,
                                   fill="#5d6272" if off else "#39ffb6" if on else "#f2f4fa")
                if kind == "cascade":
                    canvas.create_text(width - px(11), middle, text="\u203a",
                                       fill="#9aa0ad", font=("Segoe UI", -px(13), "bold"))
                if not off:
                    spans.append((at, at + h, kind, i))
            at += h

        def under(e):
            return next((row for row in spans if row[0] <= e.y < row[1]
                         and 0 <= e.x < width), None)

        def move(e):
            row = under(e)
            if row:
                canvas.coords(hover, px(4), row[0] + 1, width - px(4), row[1] - 1)
                canvas.itemconfig(hover, state="normal")
                canvas.tag_raise(hover, 1)          # above the background, below text
            else:
                canvas.itemconfig(hover, state="hidden")

        def click(e):
            row = under(e)
            if not row:
                return
            kind, i = row[2], row[3]
            if kind == "back":
                self.show(x, y, trail[-1], trail[:-1])
            elif kind == "cascade":
                sub = menu.nametowidget(menu.entrycget(i, "menu"))
                self.show(x, y, sub, trail + (menu,))
            else:
                self.close()
                menu.invoke(i)

        canvas.bind("<Motion>", move)
        canvas.bind("<Leave>", lambda e: canvas.itemconfig(hover, state="hidden"))
        canvas.bind("<ButtonRelease-1>", click)
        top.bind("<Escape>", lambda e: self.close())
        if os.name == "nt":
            top.attributes("-transparentcolor", "#ff00ff")
            top.update_idletasks()
            u32 = ctypes.windll.user32
            u32.SetWindowDisplayAffinity(u32.GetParent(top.winfo_id()), 0x11)
        top.focus_force()
        self.watch_outside(time.time())

    def watch_outside(self, seen):
        """Close on a click elsewhere, or when left alone for a while."""
        if not self.top:
            return
        x, y = self.root.winfo_pointerxy()
        inside = (0 <= x - self.top.winfo_x() < self.top.winfo_width()
                  and 0 <= y - self.top.winfo_y() < self.top.winfo_height())
        pressed = os.name == "nt" and any(
            ctypes.windll.user32.GetAsyncKeyState(b) & 0x8000 for b in (1, 2))
        if inside:
            seen = time.time()
        elif (pressed and time.time() - seen > 0.3) or time.time() - seen > 5:
            self.close()
            return
        self.job = self.root.after(60, self.watch_outside, seen)

    def close(self):
        if self.job:
            self.root.after_cancel(self.job)
            self.job = None
        if self.top:
            self.top.destroy()
            self.top = None


def main():
    if os.name == "nt":
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # real screen pixels
    path = find_engine()
    settings = os.path.join(USER, "settings.txt")
    try:
        with open(settings) as f:
            saved = f.read().strip().split(",")
        chosen, sound, engine_name, level = (saved + ["1", "stockfish", "1400"])[:4]
        kept = saved[4:7]
    except OSError:
        chosen, sound, engine_name, level = "bar", "1", "stockfish", "1400"
        kept = []
    sounds = os.path.join(USER, "clicks")
    try:
        make_sounds(sounds)
    except OSError as e:
        log(e)
    root = tk.Tk()
    root.title("Vexmate")
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Vexmate.App")
            root.iconbitmap(default=os.path.join(ROOT, "installer", "vexmate.ico"))
        except Exception as e:
            log(e)
    root.report_callback_exception = lambda kind, value, trace: log(value)
    k = max(1.0, root.winfo_screenheight() / 1080)
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    canvas = tk.Canvas(root, highlightthickness=0, bd=0, cursor="hand2")
    canvas.pack()
    picture_item = canvas.create_image(0, 0, anchor="nw")
    if os.name == "nt":
        root.attributes("-transparentcolor", "#ff00ff")

    events, badge, bar, bar_at = queue.Queue(), Badge(root), [], []
    flash, ask = Arrow(root), queue.Queue()
    state = {"area": None, "stop": None, "clicked": 0, "asked": None}
    # one look for every panel shape; an older file may hold one per shape
    theme = next((t for t in kept if t != "normal" and t in skins.THEMES), "normal")
    view = {"style": chosen if chosen in SIZES else "bar", "on": False, "eval": "0.0",
            "icon": None, "title": "Ready", "detail": "Choose board", "color": None,
            "flash": False, "problem": False, "theme": theme}
    style_var = tk.StringVar(value=view["style"])
    photo = {}
    sound_on = tk.BooleanVar(value=sound != "0")
    brain_var = tk.StringVar(value=engine_name if engine_name == "maia" else "stockfish")
    level_var = tk.IntVar(value=int(level) if level.isdigit() else 1400)
    maia_news, maia_state = queue.Queue(), {"ready": False, "busy": False}

    def beep(name):
        if sound_on.get():
            play(sounds, name)

    def save():
        try:
            with open(settings, "w") as f:
                f.write(f"{view['style']},{int(sound_on.get())},"
                        f"{brain_var.get()},{level_var.get()},{view['theme']}")
        except OSError:
            pass

    def animate(name, started=None):
        started = started or time.time()
        t = (time.time() - started) / 0.2
        view["press"] = (name, t) if t < 1 else None
        paint()
        if t < 1:
            root.after(12, animate, name, started)

    look, gallery = skins.Look(), []

    def paint():
        theme, style = view["theme"], view["style"]
        if theme == "normal":
            picture = draw_panel(style, k, view)
        else:
            picture = skins.for_window(*look.frame(theme, style, k, view, time.time()))
        # reuse one picture: a new one for every frame would flicker
        shown = photo.get("now")
        if shown is None or (shown.width(), shown.height()) != picture.size:
            photo["now"] = ImageTk.PhotoImage(picture, master=root)
            canvas.itemconfig(picture_item, image=photo["now"])
        else:
            shown.paste(picture)

    def keep_moving():
        """Redraw a moving look, up to 60 times a second."""
        start = time.time()
        moving = skins.THEMES[view["theme"]]["moving"] and root.state() != "withdrawn"
        if moving:
            try:
                paint()
            except Exception as e:          # never let a picture stop the coach
                log(e)
                view["theme"] = "normal"
                paint()
        spent = int((time.time() - start) * 1000)
        # rest at least as long as the drawing took, so the engine is not starved
        slowest = 33 if gallery and gallery[0].alive() else 16
        root.after(max(slowest - spent, spent, 1) if moving else 200, keep_moving)

    def use_theme(name):
        view["theme"] = name
        save()
        paint()

    def open_gallery():
        if gallery and gallery[0].alive():
            gallery[0].close()
        gallery[:] = [skins.Gallery(root, k, view["style"], view["theme"], use_theme,
                                    lambda v, size: draw_panel(v["style"], size, v))]

    def show(title, detail, icon=None, color=None, problem=False):
        view.update(title=title, detail=detail, icon=icon, problem=problem,
                    color="#ff5d5d" if problem else color)
        paint()

    def place(first=False):
        width, height = (int(v*k) for v in SIZES[view["style"]])
        screen = root.winfo_screenwidth()
        x = screen - width - 20 if first else min(root.winfo_x(), screen - width)
        y = 60 if first else root.winfo_y()
        canvas.config(width=width, height=height)
        root.geometry(f"{width}x{height}+{x}+{y}")
        paint()
        if os.name == "nt":      # keep the panel out of our screenshots
            root.update()
            u32 = ctypes.windll.user32
            u32.SetWindowDisplayAffinity(u32.GetParent(root.winfo_id()), 0x11)

    def change_style():
        view["style"] = style_var.get()
        save()
        place()
        if gallery and gallery[0].alive():      # show the looks in the new shape
            open_gallery()

    def clear():
        badge.hide()
        flash.hide()

    def off():
        if state["stop"]:
            state["stop"].set()
            state["stop"] = None
        clear()
        while bar:
            bar.pop()[0].destroy()
        view["on"] = False
        paint()

    def set_maia():
        if state["area"]:
            state["area"]["maia"] = level_var.get() if (
                brain_var.get() == "maia" and maia_state["ready"]) else 0

    def on():
        view["icon"] = None
        if not state["area"]:
            show("No board", "Choose board")
            return
        off()
        state["stop"] = threading.Event()
        state["area"]["beat"] = time.time()
        set_maia()
        while not ask.empty():
            ask.get()
        threading.Thread(target=watch, daemon=True,
                         args=(state["area"], path, events, state["stop"], ask)).start()
        view["on"] = True
        paint()

    def select():
        off()
        root.withdraw()
        area = select_board(root)        # a fresh dict: nothing carried over
        if area:
            root.update()
            time.sleep(0.4)
            with mss.mss() as sct:
                area = snap(sct, area)
            state["area"] = area
        root.deiconify()
        if area:
            show("Board set", "now switch ON")

    def reload():
        """Fix "I can't see": look for the board again and restart."""
        if not state["area"]:
            select()
            return
        off()
        show("Reloading", "one moment")
        root.update()
        on()
        show("Watching", "reloaded")

    def lamp():
        if not state["stop"]:
            on()
        if not state["stop"]:
            return
        if brain_var.get() == "maia" and not maia_state["ready"]:
            prepare_maia()
            show("Maia", "installing, wait...")
            return
        ask.put((brain_var.get(), level_var.get()))
        state["asked"] = time.time()
        beep("lamp")
        show("Thinking", "best move...")

    def close():
        if gallery:
            gallery[0].close()
        off()
        root.destroy()

    def fix():
        if view["problem"]:
            reload()

    def power():
        if state["stop"]:
            off()
            beep("off")
            show("Off", "tap to turn on")
        else:
            on()
            if state["stop"]:
                beep("on")

    actions = {"lamp": lamp, "board": select, "power": power, "close": close, "fix": fix}

    menu = tk.Menu(root, tearoff=0)
    for style, label in NAMES.items():
        menu.add_radiobutton(label=label, value=style, variable=style_var,
                             command=change_style)
    menu.add_separator()
    menu.add_command(label="On / Off", command=power)
    def prepare_maia():
        if maia_state["ready"] or maia_state["busy"]:
            return
        maia_state["busy"] = True

        def work():
            try:
                install_maia(maia_news.put)
                maia_news.put("READY")
            except Exception as e:
                log(e)
                maia_news.put(f"FAILED:{str(e)[-500:]}")
        threading.Thread(target=work, daemon=True).start()

    def refresh_hint():
        """If an arrow is on screen, redo it with the new setting."""
        set_maia()
        if state["stop"] and flash.top:
            flash.hide()
            ask.put((brain_var.get(), level_var.get()))

    def change_level():
        save()
        refresh_hint()
        if brain_var.get() == "maia":
            show("Maia", f"level {level_var.get()}")

    def pick_brain():
        save()
        if brain_var.get() != "maia" or maia_state["ready"]:
            refresh_hint()
        if brain_var.get() == "maia":
            prepare_maia()
            show("Maia", "getting ready...")
        else:
            show("Stockfish", "full strength")

    setup_window = []

    def setup_text(message):
        """A clear window, so the setup is visible with every panel shape."""
        if not setup_window or not setup_window[0].winfo_exists():
            top = tk.Toplevel(root)
            top.title("Maia setup")
            top.attributes("-topmost", True)
            top.geometry("+200+200")
            label_ = tk.Label(top, wraplength=420, justify="left", padx=24, pady=20,
                              font=("Segoe UI", 11))
            label_.pack()
            setup_window[:] = [top, label_]
        setup_window[1].config(text=message)

    def show_maia_news():
        root.after(300, show_maia_news)
        while not maia_news.empty():
            news = maia_news.get()
            if news == "READY":
                maia_state.update(busy=False, ready=True)
                set_maia()
                Maia.get().ask(chess.Board(), level_var.get())     # warm up
                show("Maia", "ready")
                if setup_window and setup_window[0].winfo_exists():
                    setup_text("Maia is ready. Press the lamp.")
                    root.after(3000, setup_window[0].destroy)
            elif news.startswith("FAILED:"):
                maia_state.update(busy=False, ready=False)
                show("Maia", "failed")
                setup_text(f"Maia could not be set up (Python {sys.version.split()[0]}).\n\n"
                           f"{news[7:]}\n\nSend this message or error.log for help.")
            else:
                show("Maia", "installing...")
                setup_text(news)

    brains = tk.Menu(menu, tearoff=0)
    brains.add_radiobutton(label="Stockfish (strongest)", value="stockfish",
                           variable=brain_var, command=pick_brain)
    brains.add_radiobutton(label="Maia (human-like)", value="maia",
                           variable=brain_var, command=pick_brain)
    levels = tk.Menu(menu, tearoff=0)
    for elo in (600, 1000, 1400, 1800, 2200, 2600):
        levels.add_radiobutton(label=str(elo), value=elo, variable=level_var,
                               command=change_level)
    menu.add_cascade(label="Hint brain", menu=brains)
    menu.add_cascade(label="Maia Elo", menu=levels)
    menu.add_command(label="Version 3 (with Maia)", state="disabled")
    show_maia_news()
    if brain_var.get() == "maia":
        prepare_maia()
    menu.add_checkbutton(label="Sound", variable=sound_on,
                         command=lambda: (save(), beep("on")))
    menu.add_command(label="\u21bb  Reload", command=reload)
    menu.add_command(label="Choose board", command=select)

    system = Windows() if os.name == "nt" else None
    pin = {"app": None, "hidden": False, "resume": False}

    def stick(hwnd):
        pin.update(app=hwnd, hidden=False)
        show("Stuck", "hides with app")

    def come_back():
        pin["hidden"] = False
        root.deiconify()
        root.attributes("-topmost", True)
        if pin["resume"]:
            on()

    def unstick():
        if pin["hidden"]:
            come_back()
        pin["app"] = None

    def follow_app():
        root.after(150, follow_app)
        if pin["app"] is None:
            return
        where = system.look(pin["app"])
        if where == "gone":                  # the app was closed: close with it
            pin["app"] = None
            close()
        elif where == "away" and not pin["hidden"]:
            pin.update(hidden=True, resume=state["stop"] is not None)
            off()                            # removes icon, arrow and bar
            root.withdraw()
        elif where == "here" and pin["hidden"]:
            come_back()

    if system:
        apps = tk.Menu(menu, tearoff=0)

        def list_apps():
            apps.delete(0, "end")
            for title, hwnd in system.apps():
                apps.add_command(label=title[:45], command=lambda h=hwnd: stick(h))

        apps.config(postcommand=list_apps)
        menu.add_separator()
        menu.add_cascade(label="Stick to app", menu=apps)
        menu.add_command(label="Unstick", command=unstick)
        follow_app()

    grip = []

    def press(e):
        grip.clear()
        x, y = e.x / k, e.y / k
        for x0, y0, x1, y1, name in HITS[view["style"]]:
            if x0 <= x <= x1 and y0 <= y <= y1 and (name != "fix" or view["problem"]):
                if time.time() - state["clicked"] < 0.35:
                    return                       # ignore rapid repeat clicks
                state["clicked"] = time.time()
                animate(name)
                if name in ("close", "board"):      # let the animation be seen
                    root.after(220, actions[name])
                else:
                    actions[name]()
                return
        grip.extend((e.x, e.y))          # anywhere else drags the panel

    def drag(e):
        if grip:
            root.geometry(f"+{e.x_root - grip[0]}+{e.y_root - grip[1]}")

    canvas.bind("<ButtonPress-1>", press)
    canvas.bind("<B1-Motion>", drag)
    menu.add_separator()
    menu.add_command(label="Close", command=close)
    menu.add_separator()
    menu.add_command(label="Panel look...", command=open_gallery)
    styled = StyledMenu(root, menu, k)
    canvas.bind("<Button-3>", lambda e: styled.show(e.x_root, e.y_root))

    def watchdog():
        root.after(1000, watchdog)
        if state["stop"] and time.time() - state["area"]["beat"] > 6:
            reload()

    def poll():
        root.after(30, poll)
        while not events.empty():
            kind, data, stop = events.get()
            if stop is not state["stop"]:
                continue          # left over from before it was switched off
            if kind == "status" and data.startswith("Maia failed"):
                show("Maia", "failed")
                setup_text(data)
            elif kind == "status" and data.startswith("Maia"):
                show("Maia", "thinking...")
            elif kind == "status" and data.startswith("Seeing"):
                if view["icon"] is None:
                    show("Watching", data[7:] + " seen")
            elif kind == "status":
                if any(w in data for w in ("can't", "lost", "error", "Waiting")):
                    if not view["problem"]:
                        show("Can't see", "click to fix", problem=True)
                elif "New game" in data:
                    show("New game", "good luck")
                elif "learn" in data:
                    show("First time", "show a new game")
            elif kind == "clear":
                clear()
                if view["problem"]:
                    show("Watching", "")
            elif kind == "hint":
                white, source, target, move_text = data
                flash.show(state["area"], white, (source, target))
                if state["asked"] and time.time() - state["asked"] > 0.5:
                    beep("hint")
                state["asked"] = None
                if move_text.startswith("Maia "):
                    show("Maia move", " ".join(move_text.split()[2:]))
                else:
                    show("Best move", " ".join(move_text.split()[1:]))
            elif kind == "eval":
                white, score = data
                view["eval"] = eval_text(score)
                paint()
                if not bar:
                    bar.append(make_bar(root, state["area"], bar_at))
                draw_bar(bar[0][1], bar[0][2], bar[0][3], white, score)
            else:
                flash.hide()
                white, square, name, message = data
                badge.show(state["area"], white, square, name)
                who, rest = message.split(" ", 1)
                show(name, f"{who}  {rest.split(': ', 1)[0]}", name, BADGES[name])

    if os.name == "nt":
        ctypes.windll.winmm.timeBeginPeriod(1)     # accurate timing for smooth motion
    place(first=True)
    keep_moving()
    poll()
    watchdog()
    root.mainloop()


if __name__ == "__main__":
    main()
