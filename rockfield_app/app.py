"""Brain Slug Rock Field: fly through a field of tumbling, lumpy rocks, ray-marched cell
by cell, by the badge alone or by the badge and a TiDAL (Brain Slug) together.

Menu (UP/DOWN, CONFIRM):
  Start                      fly
  Mode   BADGE               the badge works out every row
         BADGE + BRAIN SLUG  the TiDAL works out the bottom rows of each picture (RUN rays,
                             a script this app puts on the TiDAL) while the badge does the
                             top ones; the split moves so both finish together
  Rocks  60 / 120 / 200
  Exit
Flying: UP/DOWN pitch (UP nose down, as a plane), LEFT/RIGHT turn (held), CONFIRM faster, CANCEL (F) slower (from a
stop: back to the menu); hold CANCEL to go straight back to the menu. Frames a second
and each side's share show along the bottom.

Needs badge firmware whose ctx.texture works (with the texture name argument): the
picture goes to the screen in one piece. Older firmware: the app says so.

License: MIT
"""
import time, math
import app

from events.input import Buttons, BUTTON_TYPES

from . import rays
from .brainslug_api import Slug

HERE = __file__.rsplit("/", 1)[0]
SCRIPT = HERE + "/rays.py"        # copied to the TiDAL as scripts/rays.py
N = rays.N                        # cells across and down
CELL = 240 // N
ROW_BYTES = N // 2
SEED = 2026
COUNTS = (60, 120, 200)
SPEEDS = (0, 200, 450, 800, 1300)  # field units a second (the field is 8192 across)
TURN = 1.2                        # radians a second
TIDAL_MHZ = 240
HOLD_MS = 600
MAX_TIDAL_ROWS = 52               # a reply must fit one Brain Slug frame (3000)
MIN_BADGE_ROWS = 8

GREEN = (0.2, 0.95, 0.4)
TEXT = (1, 1, 1)
MUTED = (0.6, 0.6, 0.66)
BAD = (1.0, 0.35, 0.3)
WARN = (1.0, 0.75, 0.15)
MODES = ("BADGE", "BADGE + BRAIN SLUG")


def palette():
    """16 colours as RGBA8 words (r, g, b, 255 in memory): 0 sky, 1 star, 2..15 rock."""
    # RGBA, not RGB565: ctx reads an RGB565 texture wrongly (measured off-screen on
    # dev: black see-through, mid grey nearly white, dark colours half see-through),
    # which left the menu fading behind the rocks and old rock pixels as tails
    cols = [(0, 0, 0), (255, 255, 255)]
    for i in range(14):
        t = i / 13
        cols.append((int(28 + 210 * t), int(24 + 190 * t), int(22 + 160 * t)))
    return [r | g << 8 | b << 16 | 255 << 24 for r, g, b in cols]


SRCRGBA = """
@VIPER
def to_rgba(img, tex, lut) -> int:
    s = ptr8(img)
    d = ptr32(tex)
    l = ptr32(lut)
    for i in range(6400):
        d[i] = l[(s[i >> 1] >> ((i & 1) << 2)) & 15]
    return 0
"""
try:
    import micropython
    exec(SRCRGBA.replace("@VIPER", "@micropython.viper"))
except Exception:
    def to_rgba(img, tex, lut):
        for i in range(N * N):
            v = lut[(img[i >> 1] >> ((i & 1) << 2)) & 15]
            tex[4 * i:4 * i + 4] = v.to_bytes(4, "little")
        return 0


def fit(s, y, size):
    s = str(s)
    h = abs(y) + size * 0.5
    if h >= 116:
        return ""
    room = int(2 * math.sqrt(116 * 116 - h * h) / (size * 0.55))
    return s if len(s) <= room else s[:max(room - 2, 1)] + ".."


def decode(text):
    try:
        import ubinascii as b
    except ImportError:
        import binascii as b
    try:
        return b.a2b_base64(text)
    except Exception:
        return b""


class RockFieldApp(app.App):
    def __init__(self):
        super().__init__()
        self.buttons = Buttons(self)
        self.slug = Slug()
        self.screen = "menu"
        self.sel = 0
        self.mode = 0
        self.count_i = 1
        self.message, self.message_rgb = "", MUTED
        self.pending_start = 0
        self.img = bytearray(N * ROW_BYTES)
        self.tex = bytearray(N * N * 4)
        try:
            from array import array
            self.lut = array("I", palette())
        except ImportError:
            self.lut = palette()
        self.tidal_was_mhz = None
        self.pair_next = False
        self.cancel_at = None
        self.no_texture = False
        self.split = N // 2            # badge rows 0..split, the TiDAL's split..N
        self.reset_flight()

    # --- flight ---

    def reset_flight(self):
        self.pos = [4096.0, 4096.0, 4096.0]
        self.rot = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]   # rows: right, down, forward
        self.speed_i = 2
        self.t0 = time.ticks_ms()
        self.last = None
        self.fps = 0.0
        self.frames = 0
        self.fps_at = time.ticks_ms()
        self.badge_rows = self.slug_rows = 0
        self.ready = False
        self.job = None
        self.strip_shown = None       # the strip's text on the screen now
        self.band = None

    def turn(self, axis, a):
        """Turn the camera by a radians round its own axis (0 right: pitch, 1 down: yaw)."""
        m = self.rot
        c, s = math.cos(a), math.sin(a)
        if axis == 0:                  # pitch: forward and down turn round right
            i, j = 1, 2
        else:                          # yaw: right and forward turn round down
            i, j = 2, 0
        for k in range(3):
            p, q = m[i * 3 + k], m[j * 3 + k]
            m[i * 3 + k], m[j * 3 + k] = c * p - s * q, s * p + c * q
        self.orthonormal()

    def orthonormal(self):
        m = self.rot
        f = m[6:9]
        lf = math.sqrt(sum(v * v for v in f)) or 1
        f = [v / lf for v in f]
        r = m[0:3]
        d = sum(a * b for a, b in zip(r, f))
        r = [a - d * b for a, b in zip(r, f)]
        lr = math.sqrt(sum(v * v for v in r)) or 1
        r = [v / lr for v in r]
        dn = [f[1] * r[2] - f[2] * r[1], f[2] * r[0] - f[0] * r[2], f[0] * r[1] - f[1] * r[0]]
        self.rot = r + dn + f

    def fly(self, dt):
        b = self.buttons
        g = lambda n: b.get(BUTTON_TYPES[n])
        a = TURN * dt
        if g("UP"):                    # nose down, as a plane's stick
            self.turn(0, -a)
        if g("DOWN"):
            self.turn(0, a)
        if g("LEFT"):
            self.turn(1, a)
        if g("RIGHT"):
            self.turn(1, -a)
        v = SPEEDS[self.speed_i] * dt
        for k in range(3):
            self.pos[k] = (self.pos[k] + self.rot[6 + k] * v) % rays.SIDE

    def cam(self):
        return [int(v * 16384) for v in self.rot]

    # --- one picture ---
    # Pipelined: start_job() fixes the next picture's view and asks the TiDAL for its
    # rows at once; finish_job() (next update) does the badge's rows and collects the
    # TiDAL's. So the TiDAL works while the badge paints the last picture.

    def start_job(self):
        cam = self.cam()
        x, y, z = (int(v) for v in self.pos)
        tms = time.ticks_diff(time.ticks_ms(), self.t0)
        count = COUNTS[self.count_i]
        split = self.split if (self.mode == 1 and self.slug.connected) else N
        post = None
        if split < N:
            line = "RUN rays FRAME %d %d %d %d %d %d %s %d %d" % (
                split, N, tms, x, y, z, " ".join(str(c) for c in cam), count, SEED)
            try:
                post = self.slug.post(line, waits=(2000, 3000))
            except OSError as e:
                self.tidal_failed(str(e))
                split = N
        self.job = (cam, x, y, z, tms, count, split, post)

    def finish_job(self):
        cam, x, y, z, tms, count, split, post = self.job
        self.job = None
        rays.make_field(SEED, count)
        rays.set_frame(cam, x, y, z, tms)
        self.last_frame = (cam, x, y, z, tms, count)   # (tests: the same picture again)
        t = time.ticks_ms()
        rays.render(memoryview(self.img)[:split * ROW_BYTES], 0, split)
        badge_ms = time.ticks_diff(time.ticks_ms(), t)
        self.badge_rows += split
        if post is not None:
            t = time.ticks_ms()
            reply = None
            while reply is None:
                try:
                    reply = post.poll()
                except OSError:
                    reply = "ERR no reply"
            waited = time.ticks_diff(time.ticks_ms(), t)
            data = decode(reply[3:]) if reply.startswith("OK ") else b""
            if len(data) == (N - split) * ROW_BYTES:
                self.img[split * ROW_BYTES:] = data
                self.slug_rows += N - split
                self.balance(split, badge_ms, waited)
            else:
                self.tidal_failed(reply[:30])
                rays.render(memoryview(self.img)[split * ROW_BYTES:], split, N)
                self.badge_rows += N - split
        to_rgba(self.img, self.tex, self.lut)
        self.ready = True

    def balance(self, split, badge_ms, waited):
        """Move the split so the badge and the TiDAL finish together: the badge waited for
        the TiDAL -> the badge takes more rows; the reply was already there -> fewer."""
        if waited > 8:
            step = 1 + waited * split // max(badge_ms, 1) // 3
            split += min(step, 6)
        else:
            split -= 1
        self.split = max(N - MAX_TIDAL_ROWS, min(N - 1, max(MIN_BADGE_ROWS, split)))

    def tidal_failed(self, why):
        self.say("TiDAL: %s" % why, BAD)
        self.mode = 0
        self.disconnect()

    def count_fps(self):
        self.frames += 1
        now = time.ticks_ms()
        dt = time.ticks_diff(now, self.fps_at)
        if dt >= 1000:
            self.fps = self.frames * 1000 / dt
            self.frames = 0
            self.fps_at = now
            total = self.badge_rows + self.slug_rows
            s = "%.1f fps" % self.fps
            if self.slug_rows:
                s += "  badge %d%%  slug %d%%" % (100 * self.badge_rows // total, 100 * self.slug_rows // total)
            else:
                s += "  badge"
            self.badge_rows = self.slug_rows = 0
            if not self.message_rgb == BAD:
                self.say(s, TEXT)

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
                self.say("press the joystick on the TiDAL to pair", WARN)
                self.pair_next = True
                self.pending_start = 2
                return False
            for _ in self.slug.install(SCRIPT, "rays"):
                pass
            info = self.slug.run("rays", "INFO") or ""
            if not info.startswith("OK viper"):
                raise OSError(info or "no reply")
            was = self.slug.run("rays", "FREQ", TIDAL_MHZ) or ""
            if was.startswith("OK ") and was[3:] != str(TIDAL_MHZ):
                self.tidal_was_mhz = was[3:]
            return True
        except Exception as e:
            self.slug.close()
            self.say("Brain Slug: %s" % (str(e) or repr(e)), BAD)
            return False

    def disconnect(self):
        if self.slug.connected and self.tidal_was_mhz:
            try:
                self.slug.run("rays", "FREQ", self.tidal_was_mhz)
            except Exception:
                pass
        self.tidal_was_mhz = None
        self.slug.close()

    def say(self, text, rgb=MUTED):
        self.message, self.message_rgb = str(text), rgb

    # --- buttons ---

    def update(self, delta):
        if self.pending_start:
            self.pending_start -= 1
            if not self.pending_start and self.connect():
                self.enter_view()
            return
        if self.screen == "view":
            press = self.cancel_key() or self.read_keys(("CONFIRM",))
            if press:
                self.view_key(press)
            if self.screen == "view":
                now = time.ticks_ms()
                dt = 0 if self.last is None else min(0.5, time.ticks_diff(now, self.last) / 1000)
                self.last = now
                if self.job is not None:
                    self.finish_job()
                    self.count_fps()
                if self.screen == "view":
                    self.fly(dt)
                    self.start_job()
                    if not self.ready:          # the first picture: no waiting a frame
                        self.finish_job()
        else:
            self.menu_key(self.read_keys(("UP", "DOWN", "CONFIRM", "CANCEL")))

    def read_keys(self, names):
        for name in names:
            if self.buttons.pressed(BUTTON_TYPES[name]):
                return name
        return None

    def cancel_key(self):
        b = self.buttons
        down = b.get(BUTTON_TYPES["CANCEL"])
        now = time.ticks_ms()
        if down:
            if self.cancel_at is None:
                self.cancel_at = now
            elif self.cancel_at != -1 and time.ticks_diff(now, self.cancel_at) >= HOLD_MS:
                self.cancel_at = -1
                b.pressed(BUTTON_TYPES["CANCEL"])
                return "MENU"
            return None
        was, self.cancel_at = self.cancel_at, None
        b.pressed(BUTTON_TYPES["CANCEL"])
        return "CANCEL" if was not in (None, -1) else None

    def menu_key(self, press):
        if press == "UP":
            self.sel = (self.sel - 1) % 4
        elif press == "DOWN":
            self.sel = (self.sel + 1) % 4
        elif press == "CONFIRM":
            if self.sel == 0:
                if self.no_texture:
                    self.say("needs firmware with the ctx.texture fix", BAD)
                elif self.mode == 1 and not self.slug.connected:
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
                self.count_i = (self.count_i + 1) % len(COUNTS)
            else:
                self.exit()
        elif press == "CANCEL":
            self.exit()

    def enter_view(self):
        self.screen = "view"
        self.say("")
        self.reset_flight()
        self.split = N // 2

    def view_key(self, press):
        if press == "CONFIRM":
            self.speed_i = min(len(SPEEDS) - 1, self.speed_i + 1)
        elif press == "MENU" or (press == "CANCEL" and self.speed_i == 0):
            self.screen = "menu"
            self.say("")
            self.job = None
        elif press == "CANCEL":
            self.speed_i -= 1

    def exit(self):
        self.disconnect()
        self.minimise()

    # --- drawing ---

    def draw(self, ctx):
        if self.screen == "menu" or not self.ready:
            self.draw_menu(ctx)
            self.strip_shown = None
            return
        ctx.save()
        ctx.translate(-120, -120)
        ctx.scale(CELL, CELL)
        try:
            ctx.image_smoothing = 0
        except Exception:
            pass
        try:
            # the name makes ctx update one texture in place; firmware without the fix
            # takes no name and says so with a TypeError (instead of its crash)
            ctx.texture(self.tex, ctx.RGBA8, N, N, N * 4, "!rockfield")
        except TypeError:
            ctx.restore()
            self.no_texture = True
            self.screen = "menu"
            self.say("needs firmware with the ctx.texture fix", BAD)
            self.draw_menu(ctx)
            return
        # the picture everywhere but the strip along the bottom: the strip (32 ms of
        # turned letters) is drawn only when its text changes, and the screen keeps it
        band = self.band if self.strip_shown == self.message else None
        if band:
            r, pad, mid, h = band
            ctx.begin_path()
            ctx.rectangle(0, 0, N, N)
            ctx.arc(N / 2, N / 2, (r + pad + 2) / CELL, mid - h, mid + h, 0)
            ctx.arc(N / 2, N / 2, (r - pad) / CELL, mid + h, mid - h, 1)
            ctx.close_path()
            ctx.fill_rule = ctx.EVEN_ODD
            ctx.fill()
            ctx.fill_rule = ctx.WINDING
        else:
            ctx.rectangle(0, 0, N, N).fill()
        ctx.restore()
        if self.strip_shown != self.message:
            self.band = None
            if self.message:
                self.arc_text(ctx, self.message, self.message_rgb, r=113, backing=True)
            self.strip_shown = self.message
        # speed: a bar of dots top centre
        for k in range(1, len(SPEEDS)):
            ctx.rgb(*(GREEN if k <= self.speed_i else (0.25, 0.25, 0.25)))
            ctx.rectangle(-22 + k * 8, -112, 5, 5).fill()

    def draw_menu(self, ctx):
        ctx.rgb(0, 0, 0).rectangle(-120, -120, 240, 240).fill()
        self.arc_text(ctx, "ROCK FIELD", GREEN, r=100, size=22, top=True)
        labels = ("Start", "Mode: " + MODES[self.mode], "Rocks: %d" % COUNTS[self.count_i], "Exit")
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
        """s along the bottom (or top) edge of the round screen (as in the fractal app)."""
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
            mid = -math.pi / 2 if top else math.pi / 2
            h = half + 5 / r
            pad = 121 - r
            self.band = (r, pad, mid, h)  # (the picture leaves this ring alone)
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


__app_export__ = RockFieldApp
