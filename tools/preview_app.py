# Draw the Brain Slug badge app's screens to PNGs on a PC (PIL), rotation included.
#   python3 tools/preview_app.py out_dir
import sys, os, math, types, importlib
from PIL import Image, ImageDraw, ImageFont

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
out = sys.argv[1]
FONT = "DejaVuSans.ttf"


class PilCtx:
    LEFT, CENTER, MIDDLE = "l", "c", "m"

    def __init__(self):
        self.im = Image.new("RGB", (240, 240))
        self.d = ImageDraw.Draw(self.im)
        self.c = (255, 255, 255)
        self.font_size, self.text_align, self.text_baseline = 16, "c", "m"
        self.a, self.stack, self.pos = 0.0, [], (0, 0)

    def font(self):
        return ImageFont.truetype(FONT, max(1, int(self.font_size * 0.8)))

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
        self.im.paste(tile, (int(cx - tile.width / 2), int(cy - tile.height / 2)), tile)
        return self

    def save_png(self, name):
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
inp.Buttons = lambda a: None
sys.modules["events"] = types.ModuleType("events"); sys.modules["events.input"] = inp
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
                       (1, "put .bin files in /sdcard/brainslug/firmware", "status_long.png")):
    a.sel = sel
    a.say(msg, appmod.GREEN)
    c = PilCtx(); a.draw(c); c.save_png(name)
a.firmwares = ["micropython.bin", "espnow-1.bin"]
a.files = [("SD", "notes.txt", 1200), ("TiDAL", "slug.bin", 48004)]
for name in ("Files", "Firmware", "Debug"):
    a.screen, a.sel = appmod.SCREENS.index(name), 0
    a.say("", appmod.MUTED)
    c = PilCtx(); a.draw(c); c.save_png(name.lower() + ".png")
print("previews in", out)
