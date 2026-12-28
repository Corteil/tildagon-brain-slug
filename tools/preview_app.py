# Draw the Brain Slug badge app's screens to PNGs on a PC (PIL), rotation included.
#   python3 tools/preview_app.py out_dir
import sys, os, math, time, types, importlib
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
out = sys.argv[1]
FONT = "DejaVuSans.ttf"
CLASHES = []


class PilCtx:
    LEFT, CENTER, MIDDLE = "l", "c", "m"

    def __init__(self):
        self.im = Image.new("RGB", (240, 240))
        self.d = ImageDraw.Draw(self.im)
        self.c = (255, 255, 255)
        self.font_size, self.text_align, self.text_baseline = 16, "c", "m"
        self.a, self.stack, self.pos = 0.0, [], (0, 0)
        self.arcs = {}
        self.flat, self.curved, self.bad = Image.new("L", (240, 240)), Image.new("L", (240, 240)), []

    def font(self):
        return ImageFont.truetype(FONT, max(1, int(self.font_size * 0.92)))

    def rgb(self, r, g, b): self.c = (int(r * 255), int(g * 255), int(b * 255)); return self
    def rectangle(self, x, y, w, h): self._r = (x + 120, y + 120, x + 120 + w, y + 120 + h); return self
    def fill(self):
        if self._r[2] > self._r[0]:
            self.d.rectangle(self._r, fill=self.c)
        return self
    def save(self): self.stack.append(self.a)
    def restore(self): self.a = self.stack.pop()
    def rotate(self, a): self.a += a
    def move_to(self, x, y): self.pos = (x, y); return self

    def image(self, path, x, y, w, h):
        im = Image.open(path).convert("RGB").resize((w, h))
        self.im.paste(im, (x + 120, y + 120))
    def text_width(self, s): return self.d.textlength(s, font=self.font())

    def text(self, s):
        x, y = self.pos
        w = self.text_width(s)
        if self.text_align == "l":
            x += w / 2                   # draw around the text's centre
        ca, sa = math.cos(self.a), math.sin(self.a)
        cx, cy = x * ca - y * sa + 120, x * sa + y * ca + 120   # y down: +a turns clockwise
        tile = Image.new("RGBA", (int(w) + 8, int(self.font_size * 1.4) + 4), (0, 0, 0, 0))
        ImageDraw.Draw(tile).text((tile.width / 2, tile.height / 2), s, fill=self.c + (255,),
                                  font=self.font(), anchor="mm")
        tile = tile.rotate(-math.degrees(self.a), expand=True, resample=Image.BICUBIC)
        # words that touch other words, or run off the round screen
        ink = Image.new("L", (240, 240), 0)
        ink.paste(tile.getchannel("A"), (int(cx - tile.width / 2), int(cy - tile.height / 2)))
        ink = ink.point(lambda v: 255 if v > 90 else 0)
        near = ink.filter(ImageFilter.MaxFilter(3)) if abs(self.a) < 0.001 else ink
        edge = Image.new("L", (240, 240), 255); ImageDraw.Draw(edge).ellipse((1, 1, 238, 238), fill=0)
        turned = abs(self.a) > 0.001 or bool(self.stack)      # curved text: its letters may touch each other
        if ImageChops.multiply(near, self.flat if turned else ImageChops.lighter(self.flat, self.curved)).getbbox():
            self.bad.append(s)
        if ImageChops.multiply(ink, edge).getbbox():
            self.bad.append("off the edge: " + s)
        if turned: self.curved = ImageChops.lighter(self.curved, ink)
        else: self.flat = ImageChops.lighter(self.flat, ink)
        if self.stack and self.a:      # a curved line: how wide it is, by its distance from the middle
            line = round(math.hypot(x, y))
            self.arcs[line] = self.arcs.get(line, 0) + w
        self.im.paste(tile, (int(cx - tile.width / 2), int(cy - tile.height / 2)), tile)
        return self

    def save_png(self, name):
        if self.arcs.get(92, 0) > self.arcs.get(106, 0):
            self.bad.append("the inner line is the longer one")
        if self.bad:
            CLASHES.append((name, self.bad))
        mask = Image.new("L", (240, 240), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, 239, 239), fill=255)
        bg = Image.new("RGB", (240, 240), (40, 40, 40))
        bg.paste(self.im, (0, 0), mask)
        bg.resize((480, 480), Image.LANCZOS).save(os.path.join(out, name))


# badge stand-ins (as tools/test_app.py)
appm = types.ModuleType("app")
class App:
    def __init__(self): pass
appm.App = App
sys.modules["app"] = appm
tok = types.ModuleType("app_components.tokens"); tok.clear_background = lambda ctx: None
sys.modules["app_components"] = types.ModuleType("app_components"); sys.modules["app_components.tokens"] = tok
inp = types.ModuleType("events.input"); inp.BUTTON_TYPES = {}
inp.ButtonDownEvent = inp.ButtonUpEvent = None
bus = types.ModuleType("system.eventbus"); bus.eventbus = types.SimpleNamespace(on=lambda *a: None)
CARDS, STORE = [], {}
sys.modules.update({"events": types.ModuleType("events"), "events.input": inp,
                    "system": types.ModuleType("system"), "system.eventbus": bus,
                    "vfs": types.SimpleNamespace(mount=lambda: [(None, c) for c in CARDS]),
                    "settings": types.SimpleNamespace(get=STORE.get, set=STORE.__setitem__, save=lambda: None)})
time.ticks_ms = lambda: int(time.monotonic() * 1000)
time.ticks_diff = lambda a, b: a - b
sys.path.insert(0, root)
appmod = importlib.import_module("tildagon_app.app")

a = appmod.BrainSlugApp()
c = PilCtx(); a.draw(c); c.save_png("title.png")               # not connected
a.slug.kind, a.slug.link = "espnow", object()
c = PilCtx(); a.draw(c); c.save_png("title_connected.png")
a.screen = appmod.SCREENS.index("Status")
a.status = {"essid": "BrainSlug-4DB1", "ping_ms": 6, "frame": 3000, "espnow": True,
            "running": "ota_1", "spare": "ota_0", "ap": True, "stations": 0, "channel": 1}
a.slug.kind, a.slug.link = "espnow", object()
for sel, msg, name in ((0, "connected over espnow", "status.png"),
                       (1, "SD card: no .bin files in brainslug/firmware", "status_long.png")):
    a.sel = sel
    a.say(msg, appmod.GREEN)
    c = PilCtx(); a.draw(c); c.save_png(name)
a.firmwares = ["micropython.bin", "espnow-1.bin"]
a.files = [("SD", "notes.txt", 1200), ("TiDAL", "slug.bin", 48004)]
for name in ("Files", "Firmware", "Debug"):
    a.screen, a.sel = appmod.SCREENS.index(name), 0
    a.say("", appmod.MUTED)
    c = PilCtx(); a.draw(c); c.save_png(name.lower() + ".png")
a.screen = appmod.SCREENS.index("Files")
for i, (sel, msg) in enumerate(((1, ""), (0, "this card is new: copy a file from the TiDAL first"), (0, "brainslug_settings.py to SD card: OK"))):
    a.sel = sel
    a.say(msg, appmod.WARN)
    c = PilCtx(); a.draw(c); c.save_png("files_%d.png" % i)
a.inputs.keyboard, a.files, link, a.slug.link = True, [], a.slug.link, None
a.say("")
c = PilCtx(); a.draw(c); c.save_png("files_none.png")
a.inputs.keyboard, a.slug.link = False, link
# two SD cards in: the page to pick one, and the line on Status
import tildagon_app.label as label
label.device, label.read = lambda path, apps: path, lambda dev: {"/sdcard": "HOLIDAYPICS", "/sdcard_6": "BLUE"}[dev]
CARDS += ["/sdcard", "/sdcard_6"]
a.screen, a.sel = appmod.SCREENS.index("Status"), 3
for name in ("status_choose.png", "status_card.png"):
    a.choice.look(True)
    c = PilCtx(); a.draw(c); c.save_png(name)
    a.ask_card()
    c = PilCtx(); a.draw(c); c.save_png(name.replace("status", "select"))
    a.sel = 1; a.card_key("CONFIRM")
# as in Brian's photo, then a job with a long name and the longest messages
a.screen, a.sel = appmod.SCREENS.index("Status"), 0
for i, msg in enumerate(("connected over espnow", "choose Connect to use it", "SD card: HOLIDAYPICS (6)")):
    a.choice.use(a.choice.look()[0][i // 2 ^ 1])
    a.say(msg, appmod.GREEN)
    c = PilCtx(); a.draw(c); c.save_png("status_msg%d.png" % i)
a.screen, a.sel = appmod.SCREENS.index("Files"), 0
a.files = [("SD", "file_number_%d.py" % i, 12345) for i in range(8)]
a.job, a.job_done, a.job_total = iter(()), 30000, 48004
a.say("file_number_1.py to SD card...", appmod.WARN)
c = PilCtx(); a.draw(c); c.save_png("job.png")
# every page with the longest messages there are, and one that is too long for anything
a.job = None
a.slug.calls, a.slug.errors, a.slug.last_ms = 6, 1, 753
a.slug.log = [(0, l, r, m) for l, r, m in (("PING", "PONG", 6), ("LIMITS", "OK frame 3000", 6), ("FW INFO", "OK running", 7),
              ("ESPNOW", "OK channel 1", 6), ("WIFI", "OK active", 8), ("LS", None, 753))]
a.firmwares = ["firmware_number_%d.bin" % i for i in range(8)]
LONG = ("the TiDAL stopped answering. Is its battery low?",
        "HOLIDAYPICS (6): no .bin files in brainslug/firmware", "the TiDAL didn't answer. Enter: try again",
        "press the joystick on the TiDAL to pair", "dry run OK. CONFIRM again to write it",
        "no Brain Slug TiDAL heard on any channel; no BrainSlug-* network found; no TiDAL in J8")
for name in ("Status", "Files", "Firmware", "Debug"):
    a.screen = appmod.SCREENS.index(name)
    for i, msg in enumerate(LONG):
        a.say(msg, appmod.WARN)
        c = PilCtx(); a.draw(c); c.save_png("long_%s_%d.png" % (name.lower(), i))
print("previews in", out)
for name, bad in CLASHES:
    print("TOUCHING", name, bad)
sys.exit(1 if CLASHES else 0)
