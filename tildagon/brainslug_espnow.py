# Brain Slug over ESP-NOW, for a Tildagon (stock firmware) and a TiDAL with the rebuilt
# firmware (ESP-NOW). No network to join: the badge finds the TiDAL on its channel and
# sends it commands directly; the radio acknowledges each packet.
#
#   import brainslug_espnow
#   slug = brainslug_espnow.Link()        # finds a TiDAL (a paired one first)
#   slug.call("ADD 2 3")                  # -> "OK 5" (None on a timeout)
#   job = slug.post("FRACTAL ...")        # send without waiting; job.poll() -> reply or
#                                         # None while it's still coming (busy badges)
#   slug.close()                          # gives the radio back to the firmware
#
# Packets as in Brain Slug's espnow_link.py: b"BS", kind, seq, part, parts, data.
# Channels: a badge not on a Wi-Fi network hunts (the last channel it found a TiDAL on
# first); one on a network stays on that network's channel, so the TiDAL's
# "brain_slug_channel" setting must match it, or use Link(leave_wifi=True).
# Pairing works as over Wi-Fi (brainslug_wifi): keys in /brainslug_pairs.json under
# the TiDAL's network name, HELLO after finding it, Link(pair=True) to pair.
import time, json

try:
    from . import espnow_radio as radio
    from .brainslug_wifi import badge_id, load_pairs, PAIRS, PREFIX
except ImportError:
    import espnow_radio as radio
    from brainslug_wifi import badge_id, load_pairs, PAIRS, PREFIX

MAGIC = b"BS"
ASK, HERE, REQ, REP = 0x3F, 0x21, 0x51, 0x52
HEAD = 6
PART = 250 - HEAD
HUNT = (1, 6, 11, 2, 3, 4, 5, 7, 8, 9, 10, 12, 13)
RATE = 0x0B              # WIFI_PHY_RATE_6M (802.11g): the TiDAL hardly hears the default
                         # 1 Mbit/s (11b): 1 broadcast in 100 vs all at 6 Mbit/s (2026-12-05)
LISTEN_MS = 120          # time to wait for TiDALs to answer on each channel
SAVED = "/brainslug_espnow.json"


def packet(kind, seq, part, parts, data=b""):
    return MAGIC + bytes((kind, seq, part, parts)) + data


def saved_channel():
    try:
        with open(SAVED) as f:
            return int(json.load(f)["channel"])
    except Exception:
        return HUNT[0]


class Link:
    kind = "espnow"

    def __init__(self, tag=None, pair=False, leave_wifi=False):
        """tag: a TiDAL's 4-character id (the end of BrainSlug-XXXX), else the first
        paired TiDAL heard, else the first heard."""
        self.r = radio.Link(saved_channel())
        if leave_wifi and self.r.on_wifi():
            self.r.leave_wifi()
        try:
            self.r.e.config(rate=RATE)
        except Exception:
            pass
        self.seq = 0
        self.rejoins = 0         # (Wi-Fi's name for it; unused here)
        self.mac = None
        self.chunk = 144
        self.read_block = 768    # READ size for downloads
        self.max_frame = 240
        self.pairs = load_pairs()
        try:
            self.find(tag)
            self.ssid = PREFIX + self.tag
            self.key = self.pairs.get(self.ssid)
            if self.key:
                try:
                    self.hello()
                except OSError:
                    if not pair:
                        raise
                    self.key = None  # the TiDAL forgot this badge: pair again
            if pair and self.key is None:
                self.pair()
            self.limits()
        except Exception:
            self.close()
            raise

    # --- finding ---

    def heard(self, ms):
        """TiDALs answering within ms: {mac: tag}."""
        found = {}
        end = time.ticks_add(time.ticks_ms(), ms)
        while time.ticks_diff(end, time.ticks_ms()) > 0:
            who, msg = self.r.recv()
            if who is None:
                time.sleep_ms(2)
                continue
            if len(msg) > HEAD and msg[0:2] == MAGIC and msg[2] == HERE:
                found[bytes(who)] = bytes(msg[HEAD:]).decode()
        return found

    def find(self, tag=None):
        if self.r.on_wifi():
            channels = [self.r.current_channel()]
        else:
            first = saved_channel()
            channels = [first] + [c for c in HUNT if c != first]
        for ch in channels:
            if not self.r.on_wifi():
                self.r.set_channel(ch)
            found = {}
            for _ in range(2):
                self.r.send(packet(ASK, 0, 0, 1))
                found.update(self.heard(LISTEN_MS))
            if not found:
                continue
            picks = [m for m, t in found.items() if tag and t == tag]
            picks = picks or [m for m, t in found.items() if not tag and PREFIX + t in self.pairs]
            picks = picks or ([m for m in found] if not tag else [])
            if not picks:
                continue
            self.mac = picks[0]
            self.tag = found[self.mac]
            self.channel = ch
            try:
                self.r.e.add_peer(self.mac)
            except OSError:
                pass             # already a peer
            try:
                with open(SAVED, "w") as f:
                    json.dump({"channel": ch}, f)
            except OSError:
                pass
            return self.tag
        where = "Wi-Fi channel %d" % channels[0] if self.r.on_wifi() else "any channel"
        raise OSError("no Brain Slug TiDAL%s heard on %s" % (" " + tag if tag else "", where))

    def limits(self):
        """Bigger pieces when the TiDAL takes them (as UsbLink does)."""
        reply = self.call("LIMITS") or ""
        if reply.startswith("OK frame"):
            self.max_frame = int(reply.split()[2])
            if self.max_frame > 240:
                # DATA <offset> <base64>: 4/3 of the piece plus ~20; ESP-NOW splits it anyway
                self.chunk = min(1536, (self.max_frame - 32) * 3 // 4 // 3 * 3)
                self.read_block = 2048   # the reply: 2732 base64 characters, in 12 parts

    # --- pairing (as brainslug_wifi) ---

    def hello(self):
        reply = self.send("HELLO %s %s" % (badge_id(), self.key))
        if reply == "ERR not paired":
            raise OSError("%s has forgotten this badge: pair again" % self.ssid)
        return reply

    def pair(self, timeout_ms=35000):    # the TiDAL asks its owner for 30 s
        end = time.ticks_add(time.ticks_ms(), timeout_ms)
        while time.ticks_diff(end, time.ticks_ms()) > 0:
            reply = self.send("PAIR " + badge_id())
            if reply and reply.startswith("OK "):
                self.key = reply[3:]
                self.pairs[self.ssid] = self.key
                with open(PAIRS, "w") as f:
                    json.dump(self.pairs, f)
                self.hello()
                return
            if reply and reply.startswith("ERR"):
                raise OSError("pairing refused: " + reply)
            time.sleep_ms(1000)
        raise OSError("nobody pressed the joystick on " + self.ssid)

    # --- commands ---

    def call(self, line, timeout_ms=3000):
        reply = self.send(line, timeout_ms)
        if reply == "ERR not paired":
            if not getattr(self, "key", None):
                raise OSError("%s wants pairing: Link(pair=True)" % self.ssid)
            self.hello()         # the TiDAL reloaded and forgot the session
            reply = self.send(line, timeout_ms)
        return reply

    def send(self, line, timeout_ms=3000, tries=3):
        """One command, sent up to tries times with the same seq (the TiDAL answers a
        resend from its saved reply). The reply text, or None."""
        self.seq = (self.seq + 1) & 0xFF
        seq = self.seq
        data = line.encode()
        parts = [data[i:i + PART] for i in range(0, len(data), PART)] or [b""]
        # Short first wait: a resend is answered from the TiDAL's saved reply, so a lost
        # packet costs 300 ms, not a third of the timeout; later waits allow for a
        # slow command (closing a file on the TiDAL can take a few seconds)
        waits = (300, 900, max(timeout_ms - 1200, 1000))[:tries]
        for wait in waits:
            sent = True
            for i, p in enumerate(parts):
                if not self.unicast(packet(REQ, seq, i, len(parts), p)):
                    sent = False         # not acknowledged: the TiDAL didn't get it
                    break
            if not sent:
                time.sleep_ms(20)
                continue
            reply = self.collect(seq, wait)
            if reply is not None:
                return reply
        return None

    def post(self, line, waits=(2000, 3000, 4000)):
        """Send a command and return at once: a Pending, whose poll() gives the reply
        text once it is all in (None until then). One at a time: other replies that
        arrive meanwhile are dropped."""
        return Pending(self, line, waits)

    def unicast(self, pkt):
        """Send to the TiDAL; True if the radio acknowledged it. The radio restarts
        itself after a receive buffer error (espnow_radio), which empties its peer list:
        the TiDAL is then added again (seen on the stock badge, 2026-12-05: every send
        failed after one, until a new Link)."""
        for _ in range(2):
            try:
                return self.r.e.send(self.mac, pkt, True) is not False
            except OSError:
                try:
                    self.r.e.add_peer(self.mac)
                except OSError:
                    pass
        return False

    def collect(self, seq, ms):
        got, total = {}, None
        end = time.ticks_add(time.ticks_ms(), ms)
        while time.ticks_diff(end, time.ticks_ms()) > 0:
            who, msg = self.r.recv()
            if who is None:
                time.sleep_ms(1)
                continue
            if (len(msg) < HEAD or msg[0:2] != MAGIC or msg[2] != REP or msg[3] != seq
                    or bytes(who) != self.mac):
                continue             # someone else's, or an old reply
            total = msg[5]
            got[msg[4]] = bytes(msg[HEAD:])
            if len(got) == total:
                try:
                    return b"".join(got[i] for i in range(total)).decode()
                except (KeyError, UnicodeError):
                    return None
        return None

    def rejoin(self, timeout_ms=0):
        pass                     # nothing to join (slug_update.wait_back asks)

    def close(self):
        if self.r:
            try:
                if self.mac:
                    self.r.e.del_peer(self.mac)
            except Exception:
                pass
            self.r.close()
            self.r = None


class Pending:
    """A command sent by Link.post(). poll() reads what has arrived without waiting;
    a reply not complete within each wait sends the command again (same seq, so the
    TiDAL answers from its saved reply rather than running it twice); after the last
    wait poll() raises OSError."""

    def __init__(self, link, line, waits):
        link.seq = (link.seq + 1) & 0xFF
        self.link, self.seq = link, link.seq
        data = line.encode()
        self.parts = [data[i:i + PART] for i in range(0, len(data), PART)] or [b""]
        self.waits = list(waits)
        self.got = {}
        self.sends = 0
        self.send()

    def send(self):
        self.deadline = time.ticks_add(time.ticks_ms(), self.waits.pop(0))
        self.sends += 1
        # Every part, even after one isn't acknowledged: the TiDAL keeps the parts it
        # has, so a resend fills the gaps rather than starting again
        for i, p in enumerate(self.parts):
            self.link.unicast(packet(REQ, self.seq, i, len(self.parts), p))

    def poll(self):
        link = self.link
        while True:
            who, msg = link.r.recv()
            if who is None:
                break
            if (len(msg) < HEAD or msg[0:2] != MAGIC or msg[2] != REP or msg[3] != self.seq
                    or bytes(who) != link.mac):
                continue
            self.got[msg[4]] = bytes(msg[HEAD:])
            total = msg[5]
            if len(self.got) == total:
                try:
                    return b"".join(self.got[i] for i in range(total)).decode()
                except (KeyError, UnicodeError):
                    self.got = {}
        if time.ticks_diff(time.ticks_ms(), self.deadline) >= 0:
            if not self.waits:
                raise OSError("no reply from the TiDAL")
            self.send()
        return None
