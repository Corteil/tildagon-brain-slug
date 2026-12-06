# PC test of Brain Slug over ESP-NOW: the badge's brainslug_espnow.Link and the TiDAL's
# espnow_link.EspNowServer (with the real updater) through a fake radio that can lose
# packets.   python3 tools/test_espnow.py
import sys, os, types, time, random, tempfile, binascii

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
time.ticks_ms = lambda: int(time.monotonic() * 1000)
time.ticks_add = lambda a, b: a + b
time.ticks_diff = lambda a, b: a - b
time.sleep_ms = lambda ms: (pump(), time.sleep(ms / 10000))[0]
sys.modules["ubinascii"] = binascii

BADGE, TIDAL = b"\x0b" * 6, b"\x0d" * 6
BROADCAST = b"\xff" * 6
LOSS = 0.0
rng = random.Random(1)
radios = {}
channel = {"badge": 1, "tidal": 6}       # the TiDAL's AP is on 6: the badge must hunt


class FakeESPNow:
    _data = [None, bytearray(250)]

    def __init__(self, me):
        self.me, self.inbox, self.peers, self.on, self.got = me, [], set(), False, 0
        radios[me] = self

    def active(self, on=None):
        if on is not None:
            self.on = on
            self.inbox = []
        return self.on

    def config(self, **kw): pass
    def any(self): return len(self.inbox)
    def stats(self): return (0, 0, 0, self.got, 0)

    def add_peer(self, mac, **kw):
        if mac in self.peers:
            raise OSError("exists")
        self.peers.add(mac)

    def del_peer(self, mac): self.peers.discard(mac)

    def recvinto(self, bufs, timeout=0):
        if not self.inbox:
            return 0
        mac, msg = self.inbox.pop(0)
        bufs[0][:] = mac
        bufs[1][:] = msg
        return len(msg)

    def irecv(self, timeout=0):
        if not self.inbox:
            return (None, None)
        return self.inbox.pop(0)

    def send(self, mac, msg, sync=True):
        assert len(msg) <= 250, len(msg)
        if mac != BROADCAST and mac not in self.peers:
            raise OSError("ESP_ERR_ESPNOW_NOT_FOUND")
        me_ch = channel["badge" if self.me == BADGE else "tidal"]
        other_ch = channel["tidal" if self.me == BADGE else "badge"]
        for addr, r in radios.items():
            if addr == self.me or (mac != BROADCAST and addr != mac) or not r.on or me_ch != other_ch:
                continue
            if rng.random() < LOSS:
                return False if mac != BROADCAST else True     # unicast: no ack
            r.inbox.append((self.me, bytearray(msg)))
            r.got += 1
        return True if mac == BROADCAST or me_ch == other_ch else False


# fake espnow + network modules: which radio depends on who imports
who = {"me": None}
espnow = types.ModuleType("espnow")
espnow.ESPNow = lambda: radios.get(who["me"]) or FakeESPNow(who["me"])
sys.modules["espnow"] = espnow

class WLAN:
    def __init__(self, i): self.i = i
    def active(self, *a): return True
    def isconnected(self): return False
    def disconnect(self): pass
    def config(self, *a, **kw):
        side = "badge" if who["me"] == BADGE else "tidal"
        if "channel" in kw: channel[side] = kw["channel"]
        if a == ("channel",): return channel[side]
        if a == ("mac",): return who["me"]
    PM_NONE = 0
network = types.ModuleType("network"); network.WLAN = WLAN; network.STA_IF, network.AP_IF = 0, 1
sys.modules["network"] = network
machine = types.ModuleType("machine"); machine.unique_id = lambda: b"\x12\x34\x56\x78"
sys.modules["machine"] = machine

# --- the TiDAL ---
sys.path[:0] = [os.path.join(root, "tildagon"), os.path.join(root, "badge2022", "brain_slug")]
who["me"] = TIDAL
import espnow_link, updater
tidal_dir = tempfile.mkdtemp(); updater.APP_DIR = tidal_dir
server = espnow_link.EspNowServer("4DB1")
up = updater.Updater()
ran = []

def handle(line, addr):
    ran.append(line.split()[0] if line else "")
    p = line.split()
    if p[0] == "PING": return "PONG"
    if p[0] == "LIMITS": return "OK frame 3000 espnow 1"
    if p[0] == "ECHO": return "OK " + p[1]
    return up.handle(p) or "ERR unknown"

def pump():
    saved = who["me"]; who["me"] = TIDAL
    server.poll(handle)
    who["me"] = saved

# --- the badge ---
who["me"] = BADGE
import brainslug_espnow, slug_push
brainslug_espnow.SAVED = tempfile.mktemp()
brainslug_espnow.PAIRS = tempfile.mktemp()
link = brainslug_espnow.Link()
assert link.tag == "4DB1" and link.channel == 6, (link.tag, link.channel)
assert link.chunk == 1536 and link.max_frame == 3000, link.chunk
assert brainslug_espnow.saved_channel() == 6
assert link.call("PING") == "PONG"
big = "x" * 2500                           # 11 parts each way
assert link.call("ECHO " + big) == "OK " + big

# upload + download through the real updater
local = tempfile.mktemp(); data = os.urandom(20000); open(local, "wb").write(data)
for _ in slug_push.push_steps(link.call, local, "test.bin", chunk=link.chunk): pass
assert open(tidal_dir + "/test.bin", "rb").read() == data
back = tempfile.mktemp()
for _ in slug_push.pull_steps(link.call, "test.bin", back): pass
assert open(back, "rb").read() == data

# 10% of packets lost: still right, and a resent command is not run twice
LOSS = 0.10
n_before = len(ran)
for i in range(30):
    assert link.call("ECHO %d%s" % (i, "y" * 600)) == "OK %d%s" % (i, "y" * 600), i
data2 = os.urandom(8000); open(local, "wb").write(data2)
for _ in slug_push.push_steps(link.call, local, "lossy.bin", chunk=link.chunk): pass
assert open(tidal_dir + "/lossy.bin", "rb").read() == data2
LOSS = 0.0
echoes = ran[n_before:].count("ECHO")
assert echoes == 30, echoes                # each ECHO ran once, resends answered from the saved reply
# post(): send, do other work, collect; with losses it resends by itself
def wait(job):
    end = time.time() + 10
    while time.time() < end:
        pump()
        r = job.poll()
        if r is not None:
            return r
    raise AssertionError("no reply")
assert wait(link.post("ECHO " + big)) == "OK " + big
LOSS = 0.10
for i in range(20):
    assert wait(link.post("ECHO p%d%s" % (i, "z" * 1500), waits=(300,) * 10)) == "OK p%d%s" % (i, "z" * 1500), i
LOSS = 0.0

# the badge radio restarts (as after a receive buffer error): its peers are gone
radios[BADGE].peers.clear()
assert link.call("PING") == "PONG"
link.close()
print("espnow tests pass (%d commands on the TiDAL, %d send fails there)" % (server.count, server.fails))
