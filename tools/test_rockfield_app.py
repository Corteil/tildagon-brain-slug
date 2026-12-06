# PC test of the Brain Slug Rock Field app (rockfield_app/): badge only, and badge + a
# fake TiDAL that runs the real rays.py through Brain Slug's RUN. Checks a shared
# picture equals the badge's own, that the split moves, flying, the keys, old firmware.
#   python3 tools/test_rockfield_app.py [out_dir]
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

sys.path[:0] = [os.path.join(root, "badge2022", "brain_slug"), root]
import slug_scripts as scripts
tidal = scripts.Scripts(tempfile.mkdtemp() + "/scripts")
DELAY = [2]                  # polls before a posted command answers

class Later:                 # works at once (the real TiDAL works while the badge does),
    def __init__(self, line):  # answers after DELAY polls
        self.reply, self.n = tidal.handle(line.split()), DELAY[0]
    def poll(self):
        self.n -= 1
        if self.n > 0:
            time.sleep(0.005)
            return None
        return self.reply

class FakeSlug:
    def __init__(self, prefer="auto"): self.link = None; self.lines = []
    @property
    def connected(self): return self.link is not None
    def connect(self, pair=False): self.link = object(); return "espnow"
    def close(self): self.link = None
    def install(self, local, name):
        shutil.copy(local, "%s/%s.py" % (tidal.dir, name)); tidal.forget()
        return iter([(1, 1)])
    def run(self, name, *args): return tidal.handle(["RUN", name] + [str(a) for a in args])
    def post(self, line, waits=None): self.lines.append(line); return Later(line)

api = types.ModuleType("rockfield_app.brainslug_api"); api.Slug = FakeSlug
sys.modules["rockfield_app.brainslug_api"] = api
appmod = importlib.import_module("rockfield_app.app")
rays = appmod.rays
N = appmod.N

class Ctx:
    CENTER = MIDDLE = 0
    RGB565_BYTESWAPPED = 7
    old_firmware = False
    def __init__(self): self.font_size = 16; self.textures = 0
    def rgb(self, r, g, b): return self
    def rectangle(self, x, y, w, h): return self
    def fill(self): return self
    def move_to(self, x, y): return self
    def text(self, s): return self
    def text_width(self, s): return len(s) * self.font_size * 0.55
    def save(self): pass
    def restore(self): pass
    def rotate(self, a): pass
    def translate(self, x, y): pass
    def scale(self, x, y): pass
    EVEN_ODD, WINDING = 1, 0
    fill_rule = 0
    def begin_path(self): return self
    def close_path(self): return self
    def arc(self, *a): self.arcs = getattr(self, "arcs", 0) + 1; return self
    def texture(self, buf, fmt, w, h, stride, *eid):
        if self.old_firmware and eid:
            raise TypeError("function expected at most 6 arguments, got 7")
        assert len(buf) == w * h * 2 and stride == w * 2 and eid == ("!rockfield",)
        self.textures += 1; self.last = bytes(buf)
        return self

def press(a, ctx, *keys):
    BUTTONS.down = set(keys); a.update(16); a.draw(ctx)
    BUTTONS.down = set(); a.update(16); a.draw(ctx)

def expected(a):
    cam, x, y, z, tms, count = a.last_frame
    rays.make_field(appmod.SEED, count)
    rays.set_frame(cam, x, y, z, tms)
    want = bytearray(N * N // 2)
    rays.render(want, 0, N)
    return want

ctx = Ctx()
a = appmod.RockFieldApp()
assert a.screen == "menu"
press(a, ctx, "CONFIRM")                           # Start, badge only
assert a.screen == "view" and a.ready and ctx.textures > 0
assert a.img == expected(a)
assert sum(1 for i in range(N * N) if (a.img[i >> 1] >> ((i & 1) * 4)) & 15) > 50   # rocks or stars
# flying moves the camera; turning changes it and keeps it a rotation
p0, r0 = list(a.pos), list(a.rot)
BUTTONS.down = {"LEFT", "UP"}
for _ in range(5):
    a.update(16); a.draw(ctx)
BUTTONS.down = set()
assert a.pos != p0 and a.rot != r0
m = a.rot
for i in range(3):
    for j in range(3):
        d = sum(m[i * 3 + k] * m[j * 3 + k] for k in range(3))
        assert abs(d - (1 if i == j else 0)) < 1e-6, (i, j, d)
# speed: CONFIRM up, CANCEL down, CANCEL from a stop = menu
s = a.speed_i
press(a, ctx, "CONFIRM"); assert a.speed_i == s + 1
while a.speed_i:
    press(a, ctx, "CANCEL")
assert a.screen == "view"
press(a, ctx, "CANCEL"); assert a.screen == "menu"

# BADGE + BRAIN SLUG: the TiDAL's rows make the same picture; the split moves
press(a, ctx, "DOWN"); press(a, ctx, "CONFIRM"); assert a.mode == 1
press(a, ctx, "UP"); press(a, ctx, "CONFIRM")      # Start: connects (two frames later)
for _ in range(4):
    press(a, ctx)
assert a.screen == "view" and a.slug.connected, a.message
assert a.slug.lines and a.slug.lines[-1].startswith("RUN rays FRAME")
assert a.img == expected(a)
splits = set()
for _ in range(15):
    press(a, ctx); splits.add(a.split)
    assert a.img == expected(a)
assert len(splits) > 1 and min(splits) >= N - appmod.MAX_TIDAL_ROWS, splits
DELAY[0] = 0                                       # a fast TiDAL gets more rows
a.split = 60
s0 = a.split
for _ in range(6):
    press(a, ctx)
assert a.split < s0, (a.split, s0)
# the TiDAL fails: the badge carries on alone, same picture
DELAY[0] = 1
tidal.handle_orig = tidal.handle
tidal.handle = lambda args: "ERR broken"
press(a, ctx)
assert a.mode == 0 and not a.slug.connected and a.img == expected(a)
tidal.handle = tidal.handle_orig
# old firmware: no crash, a message, back to the menu
old = Ctx(); old.old_firmware = True
BUTTONS.down = {"CANCEL"}
time.sleep(appmod.HOLD_MS / 1000 + 0.05)
a.update(16); a.update(16)
BUTTONS.down = set(); a.update(16)
a.screen = "view"; a.ready = True
a.draw(old)
assert a.no_texture and a.screen == "menu" and "texture" in a.message
press(a, ctx, "CONFIRM")
assert a.screen == "menu"
if out_dir:
    from PIL import Image
    im = Image.new("RGB", (N, N))
    for i in range(N * N):
        v = int.from_bytes(ctx.last[2 * i:2 * i + 2], "little")
        c = ((v & 255) << 8) | (v >> 8)
        im.putpixel((i % N, i // N), ((c >> 11) << 3, ((c >> 5) & 63) << 2, (c & 31) << 3))
    im.resize((240, 240)).save(os.path.join(out_dir, "rockfield.png"))
# ctx draws a texture pixel of pure black (0) as see-through: no colour may be 0
assert 0 not in appmod.palette()

print("rock field app tests pass")
