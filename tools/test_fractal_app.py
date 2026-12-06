# PC test of the Brain Slug Fractal app (fractal_app/): badge only, and badge + a fake
# TiDAL that runs the real script through Brain Slug's RUN (scripts.py). Checks both
# pictures equal the badge's own, the shares, the keys; draws previews.
#   python3 tools/test_fractal_app.py [out_dir]
import sys, os, types, time, math, shutil, tempfile, binascii, importlib

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
out_dir = sys.argv[1] if len(sys.argv) > 1 else None
time.ticks_ms = lambda: int(time.monotonic() * 1000)
time.ticks_add = lambda a, b: a + b
time.ticks_diff = lambda a, b: a - b
sys.modules["ubinascii"] = binascii

class Btn:
    def __init__(self, app): self.down, self.seen = set(), set()
    def pressed(self, b):
        if b in self.down and b not in self.seen:
            self.seen.add(b); return True
        if b not in self.down:
            self.seen.discard(b)
        return False
    def get(self, b): return b in self.down
BUTTONS = None
def make_buttons(a):
    global BUTTONS
    BUTTONS = Btn(a); return BUTTONS
appm = types.ModuleType("app")
class App:
    def __init__(self): pass
    def minimise(self): self.minimised = True
appm.App = App
sys.modules["app"] = appm
inp = types.ModuleType("events.input")
inp.BUTTON_TYPES = {n: n for n in ("UP", "DOWN", "LEFT", "RIGHT", "CONFIRM", "CANCEL")}
inp.Buttons = make_buttons
sys.modules["events"] = types.ModuleType("events"); sys.modules["events.input"] = inp

# the fake TiDAL: Brain Slug's scripts, the app's fractal.py installed by the app
sys.path[:0] = [os.path.join(root, "badge2022", "brain_slug"), root]
import slug_scripts as scripts
tidal = scripts.Scripts(tempfile.mkdtemp() + "/scripts")

class Later:                 # a posted command: answered after a few polls
    def __init__(self, line): self.line, self.n = line, 3
    def poll(self):
        self.n -= 1
        return tidal.handle(self.line.split()) if self.n <= 0 else None

class FakeSlug:
    def __init__(self, prefer="auto"): self.link = None; self.installed = 0; self.calls = 0
    @property
    def connected(self): return self.link is not None
    wants_pair = False
    def connect(self, pair=False):
        if FakeSlug.wants_pair and not pair:
            raise OSError("the TiDAL only answers paired badges: pair first")
        self.paired = pair
        self.link = object(); return "espnow"
    def close(self): self.link = None
    def install(self, local, name):
        shutil.copy(local, "%s/%s.py" % (tidal.dir, name)); tidal.forget(); self.installed += 1
        return iter([(1, 1)])
    def run(self, name, *args): return tidal.handle(["RUN", name] + [str(a) for a in args])
    def post(self, line, waits=None): self.calls += 1; return Later(line)

api = types.ModuleType("fractal_app.brainslug_api"); api.Slug = FakeSlug
sys.modules["fractal_app.brainslug_api"] = api
appmod = importlib.import_module("fractal_app.app")
fractal = appmod.fractal

class Ctx:                    # records, and paints into a PIL image when asked
    CENTER = MIDDLE = 0
    def __init__(self, im=None):
        self.im = im; self.c = (0, 0, 0); self.font_size = 16; self.rects = 0
    def rgb(self, r, g, b): self.c = (int(r * 255), int(g * 255), int(b * 255)); return self
    def rectangle(self, x, y, w, h): self.r = (x, y, w, h); return self
    def fill(self):
        if getattr(self, "path", None):
            if self.im is not None:
                from PIL import ImageDraw
                ImageDraw.Draw(self.im).polygon(self.path, fill=self.c)
            self.path = None
            return self
        self.rects += 1
        if self.im is not None:
            x, y, w, h = self.r
            if w > 0 and h > 0:
                from PIL import ImageDraw
                ImageDraw.Draw(self.im).rectangle((x + 120, y + 120, x + 120 + w - 1, y + 120 + h - 1), fill=self.c)
        return self
    def move_to(self, x, y): return self
    def text(self, s): return self
    def text_width(self, s): return len(s) * self.font_size * 0.55
    def save(self): pass
    def restore(self): pass
    def rotate(self, a): pass
    def begin_path(self): self.path = []; return self
    def arc(self, x, y, r, a0, a1, d):
        n = 24
        for k in range(n + 1):
            a = a0 + (a1 - a0) * k / n
            self.path.append((x + 120 + r * math.cos(a), y + 120 + r * math.sin(a)))
        return self

def frame(a, ctx, *keys):
    """A press: keys down for one frame, then up for one (latched as on the badge)."""
    BUTTONS.down = set(keys); a.update(16); a.draw(ctx)
    BUTTONS.down = set(); a.update(16); a.draw(ctx)

def hold(a, ctx, key, ms):
    BUTTONS.down = {key}
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        a.update(16); a.draw(ctx)
    BUTTONS.down = set(); a.update(16); a.draw(ctx)

def render(a, ctx):
    for _ in range(100000):
        frame(a, ctx)
        if a.job and a.job["ms"] is not None:
            frame(a, ctx); return a.job
    raise AssertionError("never finished")

def expected(a):
    want = bytearray(appmod.N * appmod.ROW_BYTES)
    x0, y0 = a.origin()
    j = a.job
    fractal.rows(want, a.kind, x0, y0, a.step, appmod.N, appmod.N, a.iters(), j["jx"], j["jy"])
    return want

try:
    from PIL import Image
    im = Image.new("RGB", (240, 240))
except ImportError:
    im = None
ctx = Ctx(im)
a = appmod.FractalApp()
assert a.screen == "menu"
frame(a, ctx, "CONFIRM")                          # Start, badge only
assert a.screen == "view"
j = render(a, ctx)
assert a.img == expected(a) and j["slug_rows"] == 0 and j["badge_rows"] == appmod.N
assert a.message.endswith("badge"), a.message
frame(a, ctx, "CANCEL"); assert a.screen == "menu"
frame(a, ctx, "DOWN"); frame(a, ctx, "CONFIRM")   # Mode -> BADGE + BRAIN SLUG
assert a.mode == 1
frame(a, ctx, "UP"); frame(a, ctx, "CONFIRM"); frame(a, ctx); frame(a, ctx)   # Start: connects
assert a.slug.connected and a.slug.installed == 1 and a.screen == "view", a.message
assert a.tidal_was_mhz is None             # the PC has no clock to set: nothing to undo
j = render(a, ctx)
assert a.img == expected(a), "shared picture differs"
assert j["slug_rows"] > 0 and j["badge_rows"] > 0 and j["slug_rows"] + j["badge_rows"] == appmod.N, (j["badge_rows"], j["slug_rows"])
assert "slug" in a.message, a.message
print("shared:", a.message, "TiDAL bands", a.slug.calls)
if im is not None and out_dir:
    mask = Image.new("L", (240, 240), 0)
    from PIL import ImageDraw
    ImageDraw.Draw(mask).ellipse((0, 0, 239, 239), fill=255)
    bg = Image.new("RGB", (240, 240), (40, 40, 40)); bg.paste(im, (0, 0), mask)
    bg.resize((360, 360)).save(os.path.join(out_dir, "mandel_shared.png"))
frame(a, ctx, "CONFIRM"); j = render(a, ctx)      # zoom in
assert a.level == 1 and a.img == expected(a) and "x2" in a.message
frame(a, ctx, "RIGHT"); j = render(a, ctx)        # pan
assert a.img == expected(a)
for _ in range(12):
    frame(a, ctx, "CONFIRM")
assert a.level == appmod.MAX_LEVEL
j = render(a, ctx); assert a.img == expected(a)
frame(a, ctx, "CANCEL"); assert a.level == appmod.MAX_LEVEL - 1 and a.screen == "view"   # short: zoom out
hold(a, ctx, "CANCEL", appmod.HOLD_MS + 800)       # held: straight to the menu
assert a.screen == "menu" and not getattr(a, "minimised", False), a.screen
frame(a, ctx, "CONFIRM"); assert a.screen == "view" and a.level == appmod.MAX_LEVEL - 1
for _ in range(appmod.MAX_LEVEL - 1):
    frame(a, ctx, "CANCEL")
assert a.level == 0
frame(a, ctx, "CANCEL"); assert a.screen == "menu"
frame(a, ctx, "DOWN"); frame(a, ctx, "DOWN"); frame(a, ctx, "CONFIRM")    # Julia
assert a.kind == fractal.JULIA
frame(a, ctx, "UP"); frame(a, ctx, "UP"); frame(a, ctx, "CONFIRM")
j = render(a, ctx); assert a.img == expected(a) and j["slug_rows"] > 0

# the shapes: each one a menu press on, shared with the TiDAL like the sets
def cell(kind, gx, gy, step=355):
    out = bytearray(1)
    fractal.rows(out, kind, int(gx * 16384), int(gy * 16384), step, 2, 1, 64)
    return out[0] & 15
assert cell(fractal.KOCH, 0, 0) == 6 and cell(fractal.KOCH, 0, 0.777) == 7      # triangle, bump
assert cell(fractal.KOCH, -0.667, 0.6) == 8 and cell(fractal.KOCH, 0, 1.3) == 0  # level 2, outside
assert cell(fractal.KOCH, -0.673, -0.389) == 7 and cell(fractal.KOCH, 0.673, -0.389) == 7  # all 3 sides
assert cell(fractal.SIERPINSKI, 0, -0.95) == 12 and cell(fractal.SIERPINSKI, 0, 0.3) == 1  # rim, middle hole
assert cell(fractal.SIERPINSKI, 0, -1.1) == 0 and cell(fractal.SIERPINSKI, -0.577, 0.8) == 2   # above; the bottom-left hole
assert cell(fractal.CANTOR, 0, -0.95) == 4 and cell(fractal.CANTOR, 0, -0.75) == 0       # bar 0; bar 1's gap
assert cell(fractal.CANTOR, -1.0, -0.75) == 5 and cell(fractal.CANTOR, 0, -0.85) == 0    # bar 1; between bars
for kind in (fractal.KOCH, fractal.SIERPINSKI, fractal.CANTOR):
    frame(a, ctx, "CANCEL"); frame(a, ctx, "DOWN"); frame(a, ctx, "DOWN"); frame(a, ctx, "CONFIRM")
    assert a.kind == kind, (a.kind, kind)
    frame(a, ctx, "UP"); frame(a, ctx, "UP"); frame(a, ctx, "CONFIRM")
    j = render(a, ctx); assert a.img == expected(a) and j["slug_rows"] > 0, kind
    assert len(set(a.img)) > 3, kind                   # a picture, not one colour
frame(a, ctx, "CANCEL"); frame(a, ctx, "DOWN"); frame(a, ctx, "DOWN"); frame(a, ctx, "CONFIRM")
assert a.kind == fractal.MANDEL                        # round to the start
frame(a, ctx, "CONFIRM"); frame(a, ctx, "UP"); frame(a, ctx, "UP")
frame(a, ctx, "CONFIRM")                               # back to JULIA, the picture the rest expects
assert a.kind == fractal.JULIA and a.screen == "view"
j = render(a, ctx); assert a.img == expected(a)
if im is not None and out_dir:
    bg = Image.new("RGB", (240, 240), (40, 40, 40)); bg.paste(im, (0, 0), mask)
    bg.resize((360, 360)).save(os.path.join(out_dir, "julia_shared.png"))

# a protected TiDAL: the app asks for the joystick, then pairs
frame(a, ctx, "CANCEL"); frame(a, ctx, "DOWN"); frame(a, ctx, "CONFIRM"); frame(a, ctx, "CONFIRM")   # BADGE, BADGE + SLUG
assert a.mode == 1 and not a.slug.connected
FakeSlug.wants_pair = True
frame(a, ctx, "UP"); frame(a, ctx, "CONFIRM")      # Start: "connecting..." drawn
assert a.message == "connecting...", a.message
frame(a, ctx)                                      # connect is refused: ask for the joystick
assert "joystick" in a.message and not a.slug.connected, a.message
frame(a, ctx)                                      # then it connects pairing
assert a.slug.connected and a.slug.paired and a.screen == "view", a.message
FakeSlug.wants_pair = False

# the TiDAL failing half way: the badge finishes the picture
frame(a, ctx, "CANCEL")
tidal.loaded["fractal"]["run"] = lambda args: "ERR broken"
frame(a, ctx, "CONFIRM")
j = render(a, ctx)
assert a.img == expected(a) and j["slug_rows"] == 0, j["slug_rows"]
frame(a, ctx, "CANCEL"); frame(a, ctx, "DOWN"); frame(a, ctx, "DOWN"); frame(a, ctx, "DOWN"); frame(a, ctx, "CONFIRM")
assert getattr(a, "minimised", False) and not a.slug.connected
print("fractal app tests pass")
