"""Brain Slug Fractal: Mandelbrot and Julia sets (and the Koch snowflake, Sierpinski
triangle and Cantor set) on the Tildagon, worked out by the badge
alone or by the badge and a TiDAL (Brain Slug) together.

Menu (UP/DOWN, CONFIRM):
  Start                      draw the picture
  Mode   BADGE               the badge does every row
         BADGE + BRAIN SLUG  the badge works down from the top while the TiDAL works up
                             from the bottom (RUN fractal, a script this app puts on the
                             TiDAL); where they meet shows each one's share
  Fractal MANDELBROT / JULIA / KOCH / SIERPINSKI / CANTOR (CONFIRM: the next one)
  Exit
Picture: UP/DOWN/LEFT/RIGHT pan, CONFIRM zooms in, CANCEL (F) zooms out (at full size:
back to the menu); hold CANCEL to go straight back to the menu. When a picture is done, the time it took and the shares show at the bottom.

The picture is drawn into the screen as rows arrive and left there (the display keeps
what was drawn), so a frame only draws new rows.

License: MIT
"""
import time, math
import app

from events.input import Buttons, BUTTON_TYPES

from . import fractal
from .brainslug_api import Slug

HERE = __file__.rsplit("/", 1)[0]
SCRIPT = HERE + "/fractal.py"     # copied to the TiDAL as scripts/fractal.py
N = 120                           # cells across and down
CELL = 240 // N                   # pixels a cell
ROW_BYTES = N // 2                # two cells a byte
BAND = 4                          # rows the TiDAL works out per request
WORK_MS = 50                      # time worked out per frame
JULIA_C = (-0.8, 0.156)
VIEWS = {fractal.MANDEL: (-0.6, 0.0, 3.0), fractal.JULIA: (0.0, 0.0, 3.2),    # centre, width
         fractal.KOCH: (0.0, 0.0, 2.6), fractal.SIERPINSKI: (0.0, 0.333, 2.8),
         fractal.CANTOR: (0.0, 0.0, 3.2)}
TIDAL_MHZ = 240                   # the TiDAL's clock while connected (it runs at 160)
HOLD_MS = 600                     # CANCEL held this long: back to the menu
MAX_LEVEL = 8                     # zoom x256: a cell is then ~1/16384 (fixed point limit)

GREEN = (0.2, 0.95, 0.4)
TEXT = (1, 1, 1)
MUTED = (0.6, 0.6, 0.66)
BAD = (1.0, 0.35, 0.3)
WARN = (1.0, 0.75, 0.15)
MODES = ("BADGE", "BADGE + BRAIN SLUG")
KINDS = ("MANDELBROT", "JULIA", "KOCH", "SIERPINSKI", "CANTOR")   # fractal.MANDEL ... CANTOR


def palette():
    """16 colours: 0 black (inside the set), then deep blue through green to white."""
    stops = ((0.0, (0.02, 0.02, 0.25)), (0.35, (0.0, 0.45, 0.8)), (0.6, (0.2, 0.95, 0.4)),
             (0.85, (1.0, 0.9, 0.3)), (1.0, (1.0, 1.0, 1.0)))
    out = [(0, 0, 0)]
    for i in range(15):
        t = i / 14
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t <= t1:
                k = (t - t0) / (t1 - t0) if t1 > t0 else 0
                out.append(tuple(a + (b - a) * k for a, b in zip(c0, c1)))
                break
    return out


PALETTE = palette()


def chord(r):
    """First and last+1 cell of row r inside the round screen."""
    y = (r + 0.5) * CELL - 120
    half = math.sqrt(max(0, 120 * 120 - y * y))
    first = max(0, int((120 - half) // CELL))
    return first, min(N, N - first)


CHORDS = [chord(r) for r in range(N)]


def fit(s, y, size):
    s = str(s)
    h = abs(y) + size * 0.5
    if h >= 116:
        return ""
    room = int(2 * math.sqrt(116 * 116 - h * h) / (size * 0.55))
    return s if len(s) <= room else s[:max(room - 2, 1)] + ".."


class FractalApp(app.App):
    def __init__(self):
        super().__init__()
        self.buttons = Buttons(self)
        self.slug = Slug()
        self.screen = "menu"
        self.sel = 0
        self.mode = 0                 # index in MODES
        self.kind = fractal.MANDEL
        self.message, self.message_rgb = "", MUTED
        self.pending_start = 0        # frames before starting (so "connecting..." shows)
        self.img = bytearray(N * ROW_BYTES)
        self.reset_view()
        self.job = None
        self.redraw_all = True
        self.last_draw = None
        self.tidal_was_mhz = None     # to put the TiDAL's clock back
        self.pair_next = False        # the TiDAL wants pairing: the next connect pairs
        self.cancel_at = None         # ticks CANCEL went down (picture): hold or press

    # --- view ---

    def reset_view(self):
        cx, cy, width = VIEWS[self.kind]
        self.level = 0
        self.step = int(width / N * fractal.ONE)
        self.cx, self.cy = int(cx * fractal.ONE), int(cy * fractal.ONE)

    def iters(self):
        return min(800, 64 + 48 * self.level)

    def origin(self):
        return self.cx - self.step * N // 2, self.cy - self.step * N // 2

    # --- work ---

    def start_render(self):
        x0, y0 = self.origin()
        jx = int(JULIA_C[0] * fractal.ONE) if self.kind == fractal.JULIA else 0
        jy = int(JULIA_C[1] * fractal.ONE) if self.kind == fractal.JULIA else 0
        self.job = {
            "x0": x0, "y0": y0, "jx": jx, "jy": jy, "iters": self.iters(),
            "top": 0, "bottom": N,     # badge rows come from the top, TiDAL bands from the bottom
            "post": None, "band": None, "badge_rows": 0, "slug_rows": 0,
            "t0": time.ticks_ms(), "ms": None, "dirty": [], "done": bytearray(N),
            "use_slug": self.mode == 1 and self.slug.connected,
        }
        self.redraw_all = True

    def tidal_line(self, j, row, rows):
        return "RUN fractal %d %d %d %d %d %d %d %d %d" % (
            self.kind, j["x0"], j["y0"] + row * self.step, self.step, N, rows, j["iters"], j["jx"], j["jy"])

    def work(self):
        j = self.job
        if j is None or j["ms"] is not None:
            return
        end = time.ticks_add(time.ticks_ms(), WORK_MS)
        mv = memoryview(self.img)
        while True:
            if j["use_slug"]:
                self.tidal_step(j)
            if j["top"] < j["bottom"]:
                r = j["top"]
                j["top"] += 1
                fractal.rows(mv[r * ROW_BYTES:(r + 1) * ROW_BYTES], self.kind, j["x0"],
                             j["y0"] + r * self.step, self.step, N, 1, j["iters"], j["jx"], j["jy"])
                j["badge_rows"] += 1
                j["done"][r] = 1
                j["dirty"].append(r)
            elif j["post"] is None:
                j["ms"] = time.ticks_diff(time.ticks_ms(), j["t0"])
                j["meet"] = j["top"]
                self.say(self.summary(j), TEXT)
                return
            if time.ticks_diff(end, time.ticks_ms()) <= 0:
                return

    def tidal_step(self, j):
        if j["post"] is not None:
            try:
                reply = j["post"].poll()
            except OSError:
                reply = "ERR no reply"
            if reply is None:
                return
            r0, rows = j["band"]
            j["post"] = None
            if reply.startswith("OK "):
                data = fractal_decode(reply[3:])
                if len(data) == rows * ROW_BYTES:
                    self.img[r0 * ROW_BYTES:(r0 + rows) * ROW_BYTES] = data
                    j["slug_rows"] += rows
                    for r in range(r0, r0 + rows):
                        j["done"][r] = 2
                    j["dirty"].extend(range(r0, r0 + rows))
                    reply = None
            if reply is not None:          # the TiDAL failed: the badge does the rest
                j["use_slug"] = False
                j["bottom"] = max(j["bottom"], r0 + rows)
                self.say("TiDAL: %s" % reply[:30], BAD)
                return
        rows = min(BAND, j["bottom"] - j["top"])
        if rows <= 0:
            return
        r0 = j["bottom"] - rows
        j["bottom"] = r0
        j["band"] = (r0, rows)
        try:
            j["post"] = self.slug.post(self.tidal_line(j, r0, rows), waits=(3000, 4000, 5000))
        except OSError as e:
            j["use_slug"] = False
            j["bottom"] = r0 + rows
            self.say("TiDAL: %s" % e, BAD)

    def summary(self, j):
        s = "%.1f s" % (j["ms"] / 1000)
        if self.mode == 1 and j["slug_rows"]:
            total = j["badge_rows"] + j["slug_rows"]
            s += "  badge %d%%  slug %d%%" % (100 * j["badge_rows"] // total, 100 * j["slug_rows"] // total)
        else:
            s += "  badge"
        if self.level:
            s += "  x%d" % (1 << self.level)
        return s

    # --- connecting (BADGE + BRAIN SLUG) ---

    def connect(self):
        if self.slug.connected:
            return True
        pair, self.pair_next = self.pair_next, False
        try:
            try:
                self.slug.connect(pair=pair)
            except OSError as e:
                if pair or "pair" not in str(e):
                    raise
                # a protected TiDAL: ask its owner, then try again pairing (drawn first)
                self.say("press the joystick on the TiDAL to pair", WARN)
                self.pair_next = True
                self.pending_start = 2
                return False
            for _ in self.slug.install(SCRIPT, "fractal"):
                pass
            info = self.slug.run("fractal", "INFO") or ""
            if not info.startswith("OK viper"):
                raise OSError(info or "no reply")
            was = self.slug.run("fractal", "FREQ", TIDAL_MHZ) or ""
            if was.startswith("OK ") and was[3:] != str(TIDAL_MHZ):
                self.tidal_was_mhz = was[3:]
            return True
        except Exception as e:
            self.slug.close()
            self.say("Brain Slug: %s" % (str(e) or repr(e)), BAD)
            return False

    def say(self, text, rgb=MUTED):
        self.message, self.message_rgb = str(text), rgb

    # --- buttons ---

    def update(self, delta):
        b = self.buttons
        if self.pending_start:
            self.pending_start -= 1
            if not self.pending_start:
                if self.connect():
                    self.enter_view()
            return
        if self.screen == "view":
            press = self.cancel_key() or self.read_keys(("UP", "DOWN", "LEFT", "RIGHT", "CONFIRM"))
            if press:
                self.view_key(press)
            if self.screen == "view":
                self.work()
        else:
            self.menu_key(self.read_keys(("UP", "DOWN", "CONFIRM", "CANCEL")))

    def read_keys(self, names):
        for name in names:
            if self.buttons.pressed(BUTTON_TYPES[name]):
                return name               # pressed() is latched: one read per button
        return None

    def cancel_key(self):
        """CANCEL in the picture: "CANCEL" for a short press (on letting go), "MENU" once
        it has been held HOLD_MS."""
        b = self.buttons
        down = b.get(BUTTON_TYPES["CANCEL"])
        now = time.ticks_ms()
        if down:
            if self.cancel_at is None:
                self.cancel_at = now
            elif self.cancel_at != -1 and time.ticks_diff(now, self.cancel_at) >= HOLD_MS:
                self.cancel_at = -1       # done: ignore the rest of this hold
                b.pressed(BUTTON_TYPES["CANCEL"])   # latch it, so the menu doesn't see it
                return "MENU"
            return None
        was, self.cancel_at = self.cancel_at, None
        b.pressed(BUTTON_TYPES["CANCEL"])  # (clears the latch once it's up)
        return "CANCEL" if was not in (None, -1) else None

    def menu_key(self, press):
        if press == "UP":
            self.sel = (self.sel - 1) % 4
        elif press == "DOWN":
            self.sel = (self.sel + 1) % 4
        elif press == "CONFIRM":
            if self.sel == 0:
                if self.mode == 1 and not self.slug.connected:
                    self.say("connecting...", WARN)
                    self.pending_start = 2
                else:
                    self.enter_view()
            elif self.sel == 1:
                self.mode = 1 - self.mode
                if self.mode == 0:
                    self.disconnect()
                self.say("")
            elif self.sel == 2:
                self.kind = (self.kind + 1) % len(KINDS)
                self.reset_view()
            else:
                self.exit()
        elif press == "CANCEL":
            self.exit()

    def enter_view(self):
        self.screen = "view"
        self.say("")
        self.start_render()

    def view_key(self, press):
        quarter = self.step * N // 4
        if press == "UP":
            self.cy -= quarter
        elif press == "DOWN":
            self.cy += quarter
        elif press == "LEFT":
            self.cx -= quarter
        elif press == "RIGHT":
            self.cx += quarter
        elif press == "CONFIRM":
            if self.level >= MAX_LEVEL:
                return
            self.level += 1
            self.step //= 2
        elif press == "MENU" or (press == "CANCEL" and self.level == 0):
            self.screen = "menu"
            self.job = None
            self.say("")
            return
        elif press == "CANCEL":
            self.level -= 1
            self.step *= 2
        self.say("")
        self.start_render()

    def disconnect(self):
        """Leave the TiDAL as it was (its clock), then let go of the link."""
        if self.slug.connected and self.tidal_was_mhz:
            try:
                self.slug.run("fractal", "FREQ", self.tidal_was_mhz)
            except Exception:
                pass
        self.tidal_was_mhz = None
        self.slug.close()

    def exit(self):
        self.disconnect()
        self.minimise()

    # --- drawing ---

    def draw(self, ctx):
        now = time.ticks_ms()
        if self.last_draw is None or time.ticks_diff(now, self.last_draw) > 500:
            self.redraw_all = True        # just opened, or back from the background
        self.last_draw = now
        if self.screen == "menu":
            self.draw_menu(ctx)
            return
        j = self.job
        if j is None:
            return
        if self.redraw_all:
            ctx.rgb(0, 0, 0).rectangle(-120, -120, 240, 240).fill()
            j["dirty"] = [r for r in range(N) if j["done"][r]]
            self.redraw_all = False
            self.shown_summary = False
        rows, j["dirty"] = j["dirty"], []
        for r in rows:
            self.draw_row(ctx, r)
        if j["ms"] is not None and not self.shown_summary:
            if j.get("meet") is not None and j["slug_rows"]:
                y = j["meet"] * CELL - 120
                first, last = CHORDS[min(j["meet"], N - 1)]
                ctx.rgb(*GREEN).rectangle(first * CELL - 120, y - 1, 8, 2).fill()
                ctx.rgb(*GREEN).rectangle(last * CELL - 128, y - 1, 8, 2).fill()
            self.arc_text(ctx, self.message, self.message_rgb, r=113, backing=True)
            self.shown_summary = True

    def draw_row(self, ctx, r):
        img = self.img
        base = r * N
        first, last = CHORDS[r]
        y = r * CELL - 120
        c = first
        while c < last:
            i = base + c
            v = (img[i >> 1] >> ((i & 1) << 2)) & 15
            c0 = c
            c += 1
            while c < last:
                i = base + c
                if (img[i >> 1] >> ((i & 1) << 2)) & 15 != v:
                    break
                c += 1
            ctx.rgb(*PALETTE[v]).rectangle(c0 * CELL - 120, y, (c - c0) * CELL, CELL).fill()

    def draw_menu(self, ctx):
        ctx.rgb(0, 0, 0).rectangle(-120, -120, 240, 240).fill()
        self.arc_text(ctx, "FRACTAL", GREEN, r=100, size=22, top=True)
        labels = ("Start", "Mode: " + MODES[self.mode], "Fractal: " + KINDS[self.kind], "Exit")
        ctx.text_align = ctx.CENTER
        ctx.text_baseline = ctx.MIDDLE
        for i, label in enumerate(labels):
            y = -36 + 24 * i
            size = 18 if i == self.sel else 16
            ctx.font_size = size
            ctx.rgb(*(TEXT if i == self.sel else MUTED)).move_to(0, y).text(fit(label, y, size))
        if self.message:
            self.arc_text(ctx, self.message, self.message_rgb)
        else:
            self.arc_text(ctx, "BRAIN SLUG", MUTED, size=13)

    def arc_text(self, ctx, s, rgb, r=106, size=13, max_deg=70, min_size=10, top=False,
                 backing=False):
        """s along the bottom (or top) edge of the round screen, one character at a time
        turned to follow the circle; smaller text for a long one, cut with .. last.
        backing: a black band behind it, so it stands out on the picture."""
        ctx.text_align = ctx.CENTER
        ctx.text_baseline = ctx.MIDDLE

        def width(c):
            try:
                w = ctx.text_width(c)
                if isinstance(w, (int, float)):
                    return w
            except Exception:
                pass
            return ctx.font_size * 0.55

        room = r * math.radians(2 * max_deg)
        s = str(s)
        ctx.font_size = size
        widths = [width(c) for c in s]
        if sum(widths) > room:
            size = max(min_size, int(size * room / sum(widths)))
            ctx.font_size = size
            widths = [width(c) for c in s]
        if sum(widths) > room:
            dots = 2 * width(".")
            while s and sum(widths) + dots > room:
                s, widths = s[:-1], widths[:-1]
            s, widths = s + "..", widths + [width(".")] * 2
        step = -1 if top else 1
        half = sum(widths) / 2 / r
        if backing and s:
            # a ring piece around the text: angles from +x, clockwise (y points down)
            mid = -math.pi / 2 if top else math.pi / 2
            h = half + 5 / r
            pad = 121 - r                # out to the screen's edge, the text on its middle line
            try:
                ctx.rgb(0, 0, 0).begin_path()
                ctx.arc(0, 0, r + pad, mid - h, mid + h, 0)
                ctx.arc(0, 0, r - pad, mid + h, mid - h, 1)
                ctx.fill()
            except Exception:
                pass
        angle = step * half
        ctx.rgb(*rgb)
        for c, w in zip(s, widths):
            a = angle - step * w / 2 / r
            ctx.save()
            ctx.rotate(a)
            ctx.move_to(0, -r if top else r).text(c)
            ctx.restore()
            angle -= step * w / r


def fractal_decode(text):
    try:
        import ubinascii as b
    except ImportError:
        import binascii as b
    try:
        return b.a2b_base64(text)
    except Exception:
        return b""


__app_export__ = FractalApp
