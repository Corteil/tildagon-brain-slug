# PC test of the Brain Slug badge app (tildagon_app/) against a fake TiDAL running
# Brain Slug's real updater.py + firmware.py in-process.   python3 tools/test_app.py
import sys, os, types, binascii, hashlib, random, tempfile, time

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.modules["ubinascii"] = binascii
time.ticks_ms = lambda: int(time.monotonic() * 1000)
time.ticks_add = lambda a, b: a + b
time.ticks_diff = lambda a, b: a - b

# --- badge stand-ins ---
class Btn:
    def __init__(self): self.down = set()
    def pressed(self, b):            # latched, as the firmware's: True once per press
        if b in self.down and b not in self.seen:
            self.seen.add(b)
            return True
        return False
    def clear(self): self.down = set()
    seen = set()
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
inp = types.ModuleType("events.input")
inp.BUTTON_TYPES = {k: k for k in ("UP", "DOWN", "LEFT", "RIGHT", "CONFIRM", "CANCEL")}
BUTTONS = Btn()
inp.Buttons = lambda app: BUTTONS
sys.modules["events"] = types.ModuleType("events"); sys.modules["events.input"] = inp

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
appmod.SD = sd = tempfile.mkdtemp() + "/brainslug"
appmod.FW_DIR = sd + "/firmware"
os.makedirs(appmod.FW_DIR)
open(sd + "/to_tidal.py", "wb").write(os.urandom(5000))
image = bytes(random.Random(5).randrange(256) for _ in range(20000))
open(appmod.FW_DIR + "/test.bin", "wb").write(image)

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
def press(*names):
    BUTTONS.down = set(names); BUTTONS.seen = set(); a.update(16); a.draw(ctx)
def run_job():
    for _ in range(10000):
        if a.job is None: return
        a.update(16); a.draw(ctx)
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
a.sel = names.index(("SD", "to_tidal.py")); press("CONFIRM"); run_job()
assert open(tidal_dir + "/to_tidal.py", "rb").read() == open(sd + "/to_tidal.py", "rb").read(), a.message
names = [(s, n) for s, n, _ in a.files]
a.sel = names.index(("TiDAL", "on_tidal.txt")); press("CONFIRM"); run_job()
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
print("app tests pass (%d calls)" % a.slug.calls)
