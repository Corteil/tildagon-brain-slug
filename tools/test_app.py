# PC test of the Brain Slug badge app (tildagon_app/) against a fake TiDAL running
# Brain Slug's real updater.py + firmware.py in-process.   python3 tools/test_app.py
import sys, os, types, binascii, hashlib, random, tempfile, time

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.modules["ubinascii"] = binascii
SKIP = [0]
time.ticks_ms = lambda: int(time.monotonic() * 1000) + SKIP[0]
time.ticks_add = lambda a, b: a + b
time.ticks_diff = lambda a, b: a - b

# --- badge stand-ins ---
app_mod = types.ModuleType("app")
class App:
    def __init__(self): pass
    def minimise(self): self.minimised = True
    def terminate(self): self.terminated = True
app_mod.App = App
sys.modules["app"] = app_mod
tokens = types.ModuleType("app_components.tokens"); tokens.clear_background = lambda ctx: None
sys.modules["app_components"] = types.ModuleType("app_components")
sys.modules["app_components.tokens"] = tokens
class Button:
    def __init__(self, name): self.name = name
    def __contains__(self, other): return other == self.name
    def find_parent_in_group(self, group): return None
class Event:
    def __init__(self, name): self.button = Button(name)
inp = types.ModuleType("events.input")
inp.BUTTON_TYPES = {k: k for k in ("UP", "DOWN", "LEFT", "RIGHT", "CONFIRM", "CANCEL")}
inp.ButtonDownEvent, inp.ButtonUpEvent = "down", "up"
HANDLERS = {}
bus = types.ModuleType("system.eventbus")
bus.eventbus = types.SimpleNamespace(on=lambda kind, do, app: HANDLERS.__setitem__(kind, do))
sys.modules.update({"events": types.ModuleType("events"), "events.input": inp,
                    "system": types.ModuleType("system"), "system.eventbus": bus})
CARDS = []                                         # the mounted cards; and their names
NAMES = {}
STORE = {}
sys.modules["vfs"] = types.SimpleNamespace(mount=lambda: [(None, "/")] + [(None, c) for c in CARDS])
sys.modules["settings"] = types.SimpleNamespace(get=STORE.get, set=STORE.__setitem__, save=lambda: None)

# fake esp32.Partition for firmware.py
class FakePart:
    def __init__(self, label): self.label, self.size, self.flash, self.boot = label, 0x200000, bytearray(b"\xff" * 0x200000), False
    def info(self): return (0, 0, 0, self.size, self.label, False)
    def get_next_update(self): return spare
    def writeblocks(self, n, buf): self.flash[n * 4096:(n + 1) * 4096] = buf
    def readblocks(self, n, buf): buf[:] = self.flash[n * 4096:n * 4096 + len(buf)]
    def set_boot(self): self.boot = True
running, spare = FakePart("ota_0"), FakePart("ota_1")
esp32 = types.ModuleType("esp32"); esp32.Partition = lambda w: running; esp32.Partition.RUNNING = 0
sys.modules["esp32"] = esp32

sys.path[:0] = [root, os.path.join(root, "badge2022", "brain_slug")]
import updater, firmware
tidal_dir = tempfile.mkdtemp(); updater.APP_DIR = tidal_dir
open(tidal_dir + "/on_tidal.txt", "wb").write(b"hello from the TiDAL\n" * 100)

class FakeTiDAL:
    """Answers like Brain Slug (the parts the app uses)."""
    chunk = 144
    def __init__(self): self.up, self.fw = updater.Updater(), firmware.Firmware()
    def call(self, line, timeout_ms=0):
        p = line.split()
        if p[0] == "PING": return "PONG"
        if p[0] == "LIMITS": return "OK frame 240 espnow 0"
        if p[0] == "WIFI": return "OK active True essid BrainSlug-4DB1 stations 0 sock True"
        if p[0] == "FW": return self.fw.handle(p)
        if p[0] == "RESET": return "OK"
        return self.up.handle(p) or "ERR unknown"
    def close(self): pass

import tildagon_app.app as appmod
import tildagon_app.label as label
CARD = tempfile.mkdtemp() + "/sdcard"
label.SD_PREFIX, label.device, label.read = CARD, lambda path, apps: path, lambda dev: NAMES.get(dev, "")
CARDS.append(CARD)
sd = CARD + "/brainslug"
os.makedirs(sd + "/firmware")
open(sd + "/to_tidal.py", "wb").write(os.urandom(5000))
image = bytes(random.Random(5).randrange(256) for _ in range(20000))
open(sd + "/firmware/test.bin", "wb").write(image)

WANTS_PAIR = [False]
def fake_connect(self, pair=False):
    if WANTS_PAIR[0] and not pair:
        raise OSError("the TiDAL only answers paired badges: pair first")
    self.paired = pair
    self.link, self.kind = FakeTiDAL(), "usb"
    self.limits = self.info()
    return self.kind
appmod.Slug.connect = fake_connect

class Ctx:
    LEFT = CENTER = MIDDLE = 0
    def __getattr__(self, n): return lambda *a, **k: self
ctx = Ctx()

a = appmod.BrainSlugApp()
def frame(ms=50):
    SKIP[0] += ms; a.update(ms); a.draw(ctx)
def press(*names):
    for _ in range(12): 
        if a.job or a.connecting: break
        frame()                                    # as long as it takes C and F to count
    for n in names: HANDLERS["down"](Event(n))
    frame()
    for n in names: HANDLERS["up"](Event(n))
def run_job():
    for _ in range(10000):
        if a.job is None: return
        frame(16)
    raise AssertionError("job never ended")

assert appmod.SCREENS[a.screen] == "Title"
order = []
for _ in range(5):
    press("RIGHT"); order.append(appmod.SCREENS[a.screen])
assert order == ["Status", "Files", "Firmware", "Debug", "Title"], order
order = []
for _ in range(5):
    press("LEFT"); order.append(appmod.SCREENS[a.screen])
assert order == ["Debug", "Firmware", "Files", "Status", "Title"], order
WANTS_PAIR[0] = True                               # a protected TiDAL
press("CONFIRM"); press(); press()                 # refused: asks for the joystick
assert "joystick" in a.message and not a.slug.connected, a.message
press(); press()                                   # then connects pairing
assert a.slug.connected and a.slug.paired, a.message
WANTS_PAIR[0] = False
a.slug.close()
press("CONFIRM"); press(); press()                 # Title: connect (after drawing "connecting...")
assert a.slug.connected, a.message
press("CONFIRM")                                   # connected: on to Status
assert appmod.SCREENS[a.screen] == "Status"
press("CONFIRM")                                   # Status: refresh
assert a.slug.connected and a.status["ping_ms"] >= 0 and a.status["essid"] == "BrainSlug-4DB1", a.status
press("RIGHT")                                     # Files
names = [(s, n) for s, n, _ in a.files]
assert ("SD", "to_tidal.py") in names and ("TiDAL", "on_tidal.txt") in names, names
a.sel = names.index(("SD", "to_tidal.py"))
a.say(""); assert a.files_hint().startswith("C: copy to TiDAL, "), a.files_hint()
press("CONFIRM"); run_job()
assert a.message == "to_tidal.py to TiDAL: OK", a.message
assert open(tidal_dir + "/to_tidal.py", "rb").read() == open(sd + "/to_tidal.py", "rb").read(), a.message
names = [(s, n) for s, n, _ in a.files]
a.sel = names.index(("TiDAL", "on_tidal.txt")); press("CONFIRM"); run_job()
assert a.message == "on_tidal.txt to SD card: OK" and a.files[a.sel][:2] == ("TiDAL", "on_tidal.txt"), (a.message, a.sel)
press("DOWN"); press("UP")
assert a.message == "" and a.files_hint().startswith("C: copy to SD card, "), a.files_hint()
assert open(sd + "/on_tidal.txt", "rb").read() == open(tidal_dir + "/on_tidal.txt", "rb").read(), a.message
press("RIGHT")                                     # Firmware
assert a.firmwares == ["test.bin"]
press("CONFIRM"); run_job()                        # dry run
assert a.armed == "test.bin" and not spare.boot and spare.flash[:4] == b"\xff" * 4, a.message
press("CONFIRM"); run_job()                        # real update
assert spare.boot and bytes(spare.flash[:len(image)]) == image, a.message
a.sel = 1; press("CONFIRM")                        # RESET line
assert "RESET -> OK" in a.message and not a.slug.connected
press("RIGHT")                                     # Debug
assert a.slug.calls > 50 and a.slug.log, a.slug.calls
press("CANCEL")
assert getattr(a, "minimised", False)
press("RIGHT"); press("RIGHT")                     # back round (Title) to Status
assert appmod.SCREENS[a.screen] == "Status"
press("CONFIRM"); assert a.slug.connected          # Connect
press("DOWN"); press("CONFIRM")                    # Link: AUTO -> ESP-NOW
assert a.slug.prefer == "espnow" and not a.slug.connected, a.slug.prefer
for _ in range(3): press("CONFIRM")                # -> WI-FI -> USB DEBUG -> AUTO
assert a.slug.prefer == "auto"
press("CONFIRM"); press("UP"); press("CONFIRM")    # ESP-NOW, back to Connect, connect
assert a.slug.connected
press("DOWN"); press("DOWN"); press("CONFIRM")     # Exit
assert getattr(a, "terminated", False) and not a.slug.connected

# --- a held C does the dry run, and doesn't go on to write the firmware ---
a = appmod.BrainSlugApp()
a.slug.connect()
a.screen = appmod.SCREENS.index("Files"); spare.boot = False
press("RIGHT")
assert a.firmwares == ["test.bin"]
for _ in range(100):                               # the badge repeats a held button
    HANDLERS["down"](Event("CONFIRM")); frame(200)
assert a.armed == "test.bin" and not spare.boot, a.message
HANDLERS["up"](Event("CONFIRM"))
press("CONFIRM"); run_job()
assert spare.boot, a.message

# --- two cards: asked which, and remembered ---
two = CARD + "_2"
os.makedirs(two + "/brainslug/firmware")
open(two + "/brainslug/blue.txt", "wb").write(b"blue")
CARDS[:] = [CARD, two]; NAMES.update({CARD: "RED", two: "BLUE"})
def go(name):
    while appmod.SCREENS[a.screen] != name: press("RIGHT")
def on_sd(): return [n for s, n, _ in a.files if s == "SD"]
a = appmod.BrainSlugApp()
a.slug.connect()
press("RIGHT")
assert a.lines() == 4 and not a.cards
press("RIGHT")                                     # Files: asks
assert [c.title for c in a.cards] == ["RED", "BLUE (2)"] and not STORE.get("brainslug_card")
press("CANCEL")
assert not a.cards and not a.files and "chosen" in a.message and not getattr(a, "minimised", False)
press("CONFIRM")                                   # asks again
press("DOWN"); press("CONFIRM")
assert not a.cards and on_sd() == ["blue.txt"] and STORE["brainslug_card"].startswith("BLUE@"), (a.files, a.message)
names = [(s, n) for s, n, _ in a.files]
a.sel = names.index(("TiDAL", "on_tidal.txt")); press("CONFIRM"); run_job()
assert os.path.exists(two + "/brainslug/on_tidal.txt"), a.message
press("RIGHT")                                     # Firmware: not asked, none on this card
assert not a.cards and not a.firmwares
go("Status")
for _ in range(2): press("DOWN")
press("CONFIRM")                                   # the SD card line
assert a.cards and a.sel == 1
press("UP"); press("CONFIRM")
assert STORE["brainslug_card"].startswith("RED@") and a.sel == 2
press("DOWN"); press("CONFIRM")                    # Exit is last
assert getattr(a, "terminated", False) and not a.slug.connected
a.slug.connect()
go("Files")
assert "to_tidal.py" in on_sd()
# the card is swapped for another before a download: nothing goes to it unasked
names = [(s, n) for s, n, _ in a.files]
NAMES[CARD] = "GREEN"; os.remove(sd + "/on_tidal.txt")
a.sel = names.index(("TiDAL", "on_tidal.txt")); press("CONFIRM")
assert a.cards and a.job is None and not os.path.exists(sd + "/on_tidal.txt")
press("CANCEL")
CARDS[:] = [two]                                   # one card: used, not asked
a.refresh_files()
assert not a.cards and "blue.txt" in on_sd()
new = CARD + "_3"; os.mkdir(new)                    # a card with no brainslug folder yet
CARDS[:] = [new]; NAMES[new] = "NEW"
a.refresh_files()
assert "copy a file from the TiDAL" in a.message and not on_sd(), a.message
names = [(s, n) for s, n, _ in a.files]
a.sel = names.index(("TiDAL", "on_tidal.txt")); press("CONFIRM"); run_job()
assert on_sd() == ["on_tidal.txt"], (a.files, a.message)
CARDS[:] = []
a.refresh_files()
assert a.message == "no SD card" and not on_sd()
# --- the TiDAL stops answering (its battery was low): "?" is not "no" or "down" ---
real = FakeTiDAL.call
FakeTiDAL.call = lambda self, line, timeout_ms=0: None
go("Status"); a.sel = 0; press("CONFIRM")
assert "stopped answering" in a.message, a.message
drawn = []
a.text = lambda ctx, s, *r, **k: drawn.append(s)
frame()
del a.text
assert "ESP-NOW ?" in drawn and "Wi-Fi ?" in drawn and not any("down" in s for s in drawn), drawn
FakeTiDAL.call = real
press("CONFIRM")
assert a.message == "connected over usb", a.message
# --- the TiDAL doesn't answer LS: it says so, and CONFIRM asks again ---
CARDS[:] = [two]
real = FakeTiDAL.call
FakeTiDAL.call = lambda self, line, timeout_ms=0: None if line == "LS" else real(self, line, timeout_ms)
go("Status"); press("RIGHT")
assert a.no_answer and "didn't answer" in a.message and on_sd() and a.slug.connected, a.message
press("CONFIRM")
assert a.no_answer and a.job is None               # not a copy of the picked file
FakeTiDAL.call = real
press("CONFIRM")
assert not a.no_answer and a.message == "" and any(s == "TiDAL" for s, _, _ in a.files), a.message
press("RIGHT")
assert a.message.startswith("BLUE (2): no .bin"), a.message
press("RIGHT")                                     # Debug: Firmware's message has gone
assert a.message == ""
a.dev_stop()
assert not a.slug.connected
print("app tests pass (%d calls)" % a.slug.calls)
