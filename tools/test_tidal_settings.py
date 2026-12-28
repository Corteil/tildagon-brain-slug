# PC test of Brain Slug's TiDAL settings: the settings screen (slug_settings.py) and
# AUTO START (autostart.py: the /emf_png.py hook, run here against a fake launcher).
#   python3 tools/test_tidal_settings.py
import sys, os, types, tempfile, binascii, json, time
sys.modules["ubinascii"] = binascii
time.ticks_ms = lambda: int(time.monotonic() * 1000)
time.ticks_add = lambda a, b: a + b
time.ticks_diff = lambda a, b: a - b
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(root, "badge2022", "brain_slug"))
tmp = tempfile.mkdtemp()

class Pin:
    def __init__(self): self.down = False
    def value(self): return 0 if self.down else 1
tidal = types.ModuleType("tidal")
for n in ("JOY_UP", "JOY_DOWN", "JOY_LEFT", "JOY_RIGHT", "JOY_CENTRE", "BUTTON_A"):
    setattr(tidal, n, Pin())
sys.modules["tidal"] = tidal
store = {}
settings = types.ModuleType("settings")
settings.get = lambda k, d=None: store.get(k, d)
settings.set = lambda k, v: store.__setitem__(k, v)
settings.save = lambda: store.__setitem__("_saved", True)
sys.modules["settings"] = settings

import autostart, pairing, slug_settings
autostart.PATH = os.path.join(tmp, "emf_png.py")
pairing.PAIRS = os.path.join(tmp, "pairs.json")

class Display:
    def __init__(self): self.lines = {}
    def fill_rect(self, *a): self.lines = {}
    def text(self, font, s, x, y, fg, bg): self.lines[y] = (s, bg != 0)
    def selected(self): return [s for s, inv in self.lines.values() if inv]
disp = Display()

class Slug:
    pass
slug = Slug()
slug.pairing = pairing.Pairing()
slug.protect_espnow, slug.protect_wifi = slug_settings.protected()
assert (slug.protect_espnow, slug.protect_wifi) == (False, False)
store["brain_slug_pairing"] = True                    # the old switch turns both on
assert slug_settings.protected() == (True, True)
del store["brain_slug_pairing"]

def press(name):
    pin = getattr(tidal, "JOY_" + name.upper())
    pin.down = True; r = menu.keys(); pin.down = False; menu.keys()
    menu.draw(disp, None, 1, 0)
    return r

menu = slug_settings.SettingsScreen(slug)
menu.draw(disp, None, 1, 0)
assert disp.selected() == ["AUTO START   OFF"], disp.selected()
press("centre")                                       # AUTO START on
assert autostart.enabled() and disp.selected() == ["AUTO START    ON"], disp.selected()
press("down"); press("right")                          # PROTECT ESPN on
assert slug.protect_espnow and not slug.protect_wifi and store["brain_slug_protect_espnow"] is True
press("down"); press("left")                           # PROTECT WIFI on
assert slug.protect_wifi and store["brain_slug_protect_wifi"] is True and store["_saved"]
assert slug_settings.protected() == (True, True)
slug.pairing.pairs = {"7C4F": "k1", "64E8": "k2"}
press("down")
assert disp.selected() == ["FORGET PAIRS   2"], disp.selected()
press("centre"); assert disp.selected() == ["PRESS TO FORGET "], disp.selected()
assert slug.pairing.pairs                              # not yet
press("centre"); assert slug.pairing.pairs == {} and "PAIRS FORGOTTEN" in str(disp.lines)
press("down"); assert press("centre") == "close"
press("up"); press("up"); press("up"); press("up")     # back round to AUTO START
assert menu.sel == 0
press("centre"); assert not autostart.enabled() and not os.path.exists(autostart.PATH)

# someone else's /emf_png.py is left alone
open(autostart.PATH, "w").write("DATA = b'mine'\n")
try:
    autostart.enable(); raise AssertionError("overwrote it")
except OSError:
    pass
autostart.disable()
assert open(autostart.PATH).read() == "DATA = b'mine'\n"
os.remove(autostart.PATH)

# the hook itself, against a fake launcher (no real emf_png here: the black pixel)
autostart.enable()
launched = []
class Launcher:
    def __init__(self): self.timers = []
    def on_activate(self): self.activated = True
    def after(self, ms, cb): self.timers.append(cb)
    def launch(self, module, fn): launched.append((module, fn))
appl = types.ModuleType("app_launcher"); appl.Launcher = Launcher
sys.modules["app_launcher"] = appl
path_before = sys.path[:]
g = {"__name__": "emf_png"}
exec(compile(open(autostart.PATH).read(), autostart.PATH, "exec"), g)
assert sys.path == path_before, "the hook left sys.path changed"
assert g["DATA"] == autostart.BLACK_PIXEL
L = Launcher()
L.on_activate()
assert L.activated and len(L.timers) == 1
assert "self.after(%d, go)" % autostart.START_MS in open(autostart.PATH).read()
L.timers[0](); assert launched == [("brain_slug", "main")]
L.on_activate(); assert len(L.timers) == 1            # only once, not on every return to the menu
L2 = Launcher(); tidal.BUTTON_A.down = True; L2.on_activate(); L2.timers[0]()
assert launched == [("brain_slug", "main")]            # A held: skipped
tidal.BUTTON_A.down = False
print("tidal settings tests pass")
