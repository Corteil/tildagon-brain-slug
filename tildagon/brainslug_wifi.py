# Brain Slug over Wi-Fi, for a Tildagon on stock firmware. The TiDAL runs the Brain
# Slug app: its own access point (BrainSlug-XXXX, password "brainslug", 192.168.4.1)
# and UDP port 5005. J8 only powers the TiDAL.
#
#   import brainslug_wifi
#   slug = brainslug_wifi.Link()          # finds and joins the first BrainSlug-* network
#   slug.call("ADD 2 3")                  # -> "OK 5" (None on a timeout)
#   slug.close()
#
# Joining the TiDAL's network takes the badge off any other Wi-Fi network.
import network, socket, time

PORT = 5005
HOST = "192.168.4.1"
PASSWORD = "brainslug"
PREFIX = "BrainSlug-"


class Link:
    def __init__(self, ssid=None, password=PASSWORD, timeout_ms=15000):
        self.sta = network.WLAN(network.STA_IF)
        self.sta.active(True)
        if ssid is None:
            ssid = self.find()
        if self.sta.isconnected():
            self.sta.disconnect()
        self.sta.connect(ssid, password)
        end = time.ticks_add(time.ticks_ms(), timeout_ms)
        while not self.sta.isconnected():
            if time.ticks_diff(end, time.ticks_ms()) < 0:
                raise OSError("could not join " + ssid)
            time.sleep_ms(100)
        self.ssid = ssid
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addr = socket.getaddrinfo(HOST, PORT)[0][-1]
        self.sock.settimeout(0.5)

    def find(self):
        for net in self.sta.scan():
            name = net[0].decode()
            if name.startswith(PREFIX):
                return name
        raise OSError("no " + PREFIX + "* network found")

    def call(self, line, retries=2):
        """Send one command; return the reply text, or None after the retries."""
        for _ in range(retries + 1):
            self.sock.sendto(line.encode(), self.addr)
            try:
                data, _ = self.sock.recvfrom(256)
                return data.decode()
            except OSError:
                pass             # lost or late: send again
        return None

    def close(self):
        self.sock.close()
        self.sta.disconnect()
