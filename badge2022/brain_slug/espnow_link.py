# Brain Slug over ESP-NOW (TiDAL side; needs the rebuilt firmware with _espnow).
#
# Every packet: b"BS", kind, seq, part, parts, then up to PART bytes.
#   kind "?"  a badge looking for TiDALs (broadcast); answered "!" with this TiDAL's id
#   kind "Q"  a command, in one or more parts; answered "R" with the reply, in parts
# A command is the same text as over USB or Wi-Fi, up to MAX_MSG bytes. Replies go
# straight back to the sender (a unicast, which the radio acknowledges and retries).
# A badge resending a command uses the same seq: the saved reply is sent again rather
# than running the command twice.
#
# ESP-NOW works on the access point's channel (Brain Slug's AP, set from the
# "brain_slug_channel" setting, default 1): a badge on another Wi-Fi network is stuck
# on that network's channel, so either it leaves that network or the setting matches it.
import time, network

MAGIC = b"BS"
ASK, HERE, REQ, REP = 0x3F, 0x21, 0x51, 0x52     # "?", "!", "Q", "R"
HEAD = 6
PART = 250 - HEAD
MAX_MSG = 3000
MAX_PEERS = 12           # the radio holds 20; forget the oldest badge past this
STALE_MS = 2000          # a command whose parts stop arriving is dropped


def packet(kind, seq, part, parts, data=b""):
    return MAGIC + bytes((kind, seq, part, parts)) + data


def split(data):
    """Parts of at most PART bytes (one empty part for an empty message)."""
    return [data[i:i + PART] for i in range(0, len(data), PART)] or [b""]


class EspNowServer:
    def __init__(self, tag):
        import espnow
        self.e = espnow.ESPNow()
        try:
            self.e.active(False)
        except Exception:
            pass
        try:
            self.e.config(rxbuf=8192)    # only applies when it starts
        except Exception:
            pass
        self.e.active(True)
        # Replies at 6 Mbit/s too (the backport sets the rate on both interfaces; the
        # station's may refuse while it is off, hence the try)
        try:
            self.e.config(rate=0x0B)
            self.rate = "6M"
        except Exception as e:
            self.rate = "err %s" % e
        self.tag = tag.encode()
        # Our own buffers for recvinto(): with RSSI off (the IDF 4 backport) it writes
        # the sender into the first one, and espnow.irecv()'s own list has None there,
        # so every irecv() failed (2026-12-05).
        self.rx = [bytearray(6), bytearray(250)]
        self.errors = 0          # reads that failed (the radio is then restarted)
        self.seen = self.e.stats()[3]   # packets the radio has finished writing so far
        self.ready = 0           # of those, not yet read
        self.peers = []          # badges we can answer, oldest first
        self.parts = {}          # mac -> [seq, parts, {part: data}, started]
        self.last = {}           # mac -> (seq, command, reply): for resends
        self.count = 0
        self.fails = 0           # replies the radio couldn't deliver

    def close(self):
        try:
            self.e.active(False)
        except Exception:
            pass

    def channel(self):
        try:
            return network.WLAN(network.AP_IF).config("channel")
        except Exception:
            return 0

    def peer(self, mac):
        if mac in self.peers:
            return
        if len(self.peers) >= MAX_PEERS:
            old = self.peers.pop(0)
            try:
                self.e.del_peer(old)
            except Exception:
                pass
            self.last.pop(old, None)
        try:
            self.e.add_peer(mac, ifidx=network.AP_IF)   # send on the AP: the station is off
        except OSError:
            pass                 # already there
        self.peers.append(mac)

    def send(self, mac, kind, seq, data):
        """Every part, even after one isn't acknowledged: the badge keeps the parts it
        has, and a resend of the command gets the saved reply again to fill the gaps."""
        parts = split(data)
        ok = True
        for i, p in enumerate(parts):
            try:
                if not self.e.send(mac, packet(kind, seq, i, len(parts), p), True):
                    self.fails += 1
                    ok = False
            except OSError:
                self.fails += 1
                ok = False
        return ok

    def poll(self, handle):
        """Answer what has arrived. handle(line, addr) -> reply text. Returns the number
        of commands answered."""
        done = 0
        now = time.ticks_ms()
        while True:
            # Read only packets the radio has counted (stats()[3] goes up once a packet
            # is all written): the radio writes header, sender and message separately,
            # and a read between them breaks the buffer (espnow-bridge radio.py).
            if self.ready <= 0:
                if not self.e.any():
                    break
                n = self.e.stats()[3]
                self.ready, self.seen = n - self.seen, n
                if self.ready <= 0:
                    self.ready = 0
                    break
            self.ready -= 1
            try:
                n = self.e.recvinto(self.rx, 0)
            except Exception:
                # "buffer error": read between the radio's three writes of a packet;
                # the buffer is then out of step for good, so start it afresh
                # (as espnow-bridge's radio.py does on the badge)
                self.errors += 1
                self.e.active(False)
                self.e.active(True)
                self.peers, self.parts = [], {}
                self.seen, self.ready = self.e.stats()[3], 0
                break
            if not n:
                break
            mac, msg = self.rx
            if len(msg) < HEAD or msg[0:2] != MAGIC:
                continue
            mac = bytes(mac)
            kind, seq, part, parts = msg[2], msg[3], msg[4], msg[5]
            if kind == ASK:
                self.peer(mac)
                self.send(mac, HERE, seq, self.tag)
                continue
            if kind != REQ or not 0 < parts <= MAX_MSG // PART + 1 or part >= parts:
                continue
            got = self.parts.get(mac)
            if got is None or got[0] != seq or got[1] != parts or time.ticks_diff(now, got[3]) > STALE_MS:
                got = [seq, parts, {}, now]
                self.parts[mac] = got
            got[2][part] = bytes(msg[HEAD:])
            if len(got[2]) < parts:
                continue
            del self.parts[mac]
            line = b"".join(got[2][i] for i in range(parts))
            self.peer(mac)
            last = self.last.get(mac)
            if last and last[0] == seq and last[1] == line:
                reply = last[2]          # a resend: same answer, not run again
            else:
                try:
                    text = line.decode()
                except Exception:
                    text = ""
                reply = handle(text, mac).encode()
                self.last[mac] = (seq, line, reply)
            self.send(mac, REP, seq, reply)
            self.count += 1
            done += 1
        return done
