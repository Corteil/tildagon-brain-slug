# Brain Slug over Wi-Fi, for a Tildagon on stock firmware. The TiDAL runs the Brain
# Slug app: its own access point (BrainSlug-XXXX, password "brainslug", 192.168.4.1)
# and UDP port 5005. J8 only powers the TiDAL.
#
#   import brainslug_wifi
#   slug = brainslug_wifi.Link()          # finds and joins the first BrainSlug-* network
#   slug.call("ADD 2 3")                  # -> "OK 5" (None on a timeout)
#   slug.close()
#
# Pairing (only if the TiDAL has its "brain_slug_pairing" setting on): the first time,
# Link(pair=True) asks the TiDAL, whose owner accepts with a joystick press; the key
# is kept in /brainslug_pairs.json and sent (HELLO) whenever the badge joins.
# Link() then prefers a TiDAL it is paired with over any other BrainSlug-* network.
#
# Joining the TiDAL's network takes the badge off any other Wi-Fi network.
import network, socket, time, json, machine, ubinascii

PORT = 5005
HOST = "192.168.4.1"
PASSWORD = "brainslug"
PREFIX = "BrainSlug-"
PAIRS = "/brainslug_pairs.json"    # TiDAL network name -> key


def badge_id():
    return ubinascii.hexlify(machine.unique_id()).decode()[-4:].upper()


def load_pairs():
    try:
        with open(PAIRS) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


class Link:
    def __init__(self, ssid=None, password=PASSWORD, timeout_ms=15000, pair=False):
        self.sta = network.WLAN(network.STA_IF)
        self.sta.active(True)
        self.pairs = load_pairs()
        if ssid is None:
            ssid = self.find()
        self.ssid, self.password = ssid, password
        self.key = self.pairs.get(ssid)
        self.rejoins = 0
        self.sock = None
        try:
            self.join(timeout_ms)
        except OSError as e:
            if not (pair and "forgotten" in str(e)):
                raise
            self.key = None      # joined, but the TiDAL forgot this badge: pair again
        if pair and self.key is None:
            self.pair()

    def join(self, timeout_ms=15000):
        if self.sta.isconnected():
            self.sta.disconnect()
        self.sta.connect(self.ssid, self.password)
        end = time.ticks_add(time.ticks_ms(), timeout_ms)
        while not self.sta.isconnected():
            if time.ticks_diff(end, time.ticks_ms()) < 0:
                raise OSError("could not join " + self.ssid)
            time.sleep_ms(100)
        if self.sock is None:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.addr = socket.getaddrinfo(HOST, PORT)[0][-1]
            self.sock.settimeout(0.5)
        if self.key:
            self.hello()

    def hello(self):
        """Start a session with the key (the TiDAL forgets sessions on RELOAD)."""
        reply = self.send("HELLO %s %s" % (badge_id(), self.key), 2)
        if reply == "ERR not paired":
            raise OSError("%s has forgotten this badge: pair again" % self.ssid)
        return reply             # "OK", or "ERR unknown" when pairing is off there

    def pair(self, timeout_ms=35000):    # the TiDAL asks its owner for 30 s
        """Ask the TiDAL to pair; its owner accepts with a joystick press."""
        end = time.ticks_add(time.ticks_ms(), timeout_ms)
        while time.ticks_diff(end, time.ticks_ms()) > 0:
            reply = self.send("PAIR " + badge_id(), 2)
            if reply and reply.startswith("OK "):
                self.key = reply[3:]
                self.pairs[self.ssid] = self.key
                with open(PAIRS, "w") as f:
                    json.dump(self.pairs, f)
                self.hello()
                return
            if reply and reply.startswith("ERR"):
                raise OSError("pairing refused: " + reply)   # "ERR unknown": pairing is off
            time.sleep_ms(1000)  # "WAIT" (or no reply): ask again
        raise OSError("nobody pressed the joystick on " + self.ssid)

    def rejoin(self, timeout_ms=15000):
        """Join again if the TiDAL's network went away (its RELOAD restarts it)."""
        if not self.sta.isconnected():
            self.join(timeout_ms)

    def find(self):
        """A paired TiDAL if one is in range, else the strongest BrainSlug-* network."""
        nets = sorted((n for n in self.sta.scan() if n[0].decode().startswith(PREFIX)),
                      key=lambda n: -n[3])
        names = [n[0].decode() for n in nets]
        for name in names:
            if name in self.pairs:
                return name
        if names:
            return names[0]
        raise OSError("no " + PREFIX + "* network found")

    def call(self, line, retries=2):
        """Send one command; return the reply text, or None after the retries. If the
        badge has dropped off the TiDAL's network (weak signal), join again and retry."""
        reply = self.send(line, retries)
        if reply is None and not self.sta.isconnected():
            self.rejoins += 1
            try:
                self.join(15000)
            except OSError:
                return None
            reply = self.send(line, retries)
        if reply == "ERR not paired":
            if not self.key:
                raise OSError("%s wants pairing: Link(pair=True)" % self.ssid)
            self.hello()         # the TiDAL reloaded and forgot the session
            reply = self.send(line, retries)
        return reply

    def send(self, line, retries):
        for _ in range(retries + 1):
            try:
                self.sock.sendto(line.encode(), self.addr)
                data, _ = self.sock.recvfrom(1500)
                return data.decode()
            except OSError:
                pass             # lost, late, or the network is down: try again
        return None

    def close(self):
        self.sock.close()
        self.sta.disconnect()
