# Brain Slug: a TiDAL (2022 EMF badge) launcher app that answers line commands for a
# Tildagon. Same commands as ../responder.py, on two links at once:
# - USB serial, for a Tildagon with the usbhost firmware (TiDAL in its J8 port);
# - UDP on its own Wi-Fi access point, for a Tildagon on stock firmware (J8 then only
#   powers the TiDAL). Network BrainSlug-XXXX (last MAC bytes), password PASSWORD,
#   the TiDAL at 192.168.4.1, port PORT; one command per datagram, reply to the sender.
# Commands: PING, ADD a b, TICKS; PUT / DATA / END / ABORT send it new files
# (updater.py); RELOAD restarts the app from its files, RESET restarts the TiDAL;
# WIFI reports the access point, WIFI UP restarts it.
from tidal import *
from app import TextApp
from scheduler import get_scheduler
import sys, time, uselect, network, socket, ubinascii
from . import slug_art as art
from .updater import Updater
try:
    import vga2_8x8 as SMALL
except ImportError:
    import vga1_8x8 as SMALL
import tidal_helpers, settings

QUIET_MS = 250    # redraw the screen only after this long without a command
HEARD_MS = 5000   # an icon stays bright this long after its link last carried a command
ROTATION = 180    # portrait with the USB-C plug at the bottom (checked on the TiDAL): drips point at it
PORT = 5005
PASSWORD = "brainslug"   # WPA2 needs 8 or more characters
MAX_LINE = 1100   # longest line kept; USB input itself only buffers ~256 characters


def handle(parts):
    if parts[0] == "PING":
        return "PONG"
    if parts[0] == "ADD" and len(parts) == 3:
        try:
            return "OK %d" % (int(parts[1]) + int(parts[2]))
        except ValueError:
            return "ERR number"
    if parts[0] == "TICKS":
        return "OK %d" % time.ticks_ms()
    return "ERR unknown"


class BrainSlug(TextApp):
    """Serves commands in its own loop while it is on screen; Back (front button) leaves.

    Not on a scheduler periodic timer: run that way (2026-12-05) it answered two
    commands, then the whole badge wedged (no Ctrl-C) on the third. The same tick
    in a plain loop at the REPL answered everything, so the loop is ours.
    """
    TITLE = "Brain Slug"
    BG = BLACK
    FG = GREEN

    def on_start(self):
        super().on_start()
        self.buf = ""
        self.count = 0
        self.last = ""
        self.poll = uselect.poll()
        self.poll.register(sys.stdin, uselect.POLLIN)
        self.ap = network.WLAN(network.AP_IF)
        mac = ubinascii.hexlify(self.ap.config("mac")).decode()
        self.ssid = "BrainSlug-" + mac[-4:].upper()
        self.sock = None
        self.udp = 0
        self.usb_at = None       # ticks of the last command on each link
        self.udp_at = None
        self.shown = None        # icon state on screen, to redraw only on a change
        self.updater = Updater()
        self.after = None        # "reload" or "reset" once the reply has gone

    def start_ap(self):
        if self.ap.active() and self.ap.config("essid") == self.ssid:
            # Left running by RELOAD: restarting it can leave the network invisible
            # for a minute or more (2026-12-05), so only open a new socket.
            self.open_socket()
            return
        self.ap.active(True)
        # The TiDAL can't transmit above ~8 dBm (it upsets its crystal): cap it as the
        # firmware's wifi.connect() does (20 = 5 dBm). Without this the network is
        # up but nobody sees it (2026-12-05). Set again after config(), in case that
        # restarts the access point at full power (seen after a RELOAD, 2026-12-05).
        power = settings.get("wifi_tx_power", 20)
        tidal_helpers.esp_wifi_set_max_tx_power(power)
        self.ap.config(essid=self.ssid, password=PASSWORD, authmode=network.AUTH_WPA2_PSK)
        time.sleep_ms(100)
        tidal_helpers.esp_wifi_set_max_tx_power(power)
        self.open_socket()

    def open_socket(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", PORT))
        self.sock.setblocking(False)

    def stop_ap(self, keep_network=False):
        if self.sock:
            self.sock.close()
            self.sock = None
        if not keep_network:
            self.ap.active(False)

    def on_activate(self):
        super().on_activate()
        sched = get_scheduler()
        was = sched.sleep_enabled
        sched.sleep_enabled = False  # not set_sleep_enabled(): it prints on our serial line
        self.start_ap()
        turned_from = self.get_rotation()
        self.set_rotation(ROTATION, redraw=False)
        display.fill(BLACK)
        if art.draw_image(display, __file__.rsplit("/", 1)[0] + "/slug.bin") is None:
            art.draw_slug(display)
        self.draw()
        dirty = False
        last = time.ticks_ms()
        try:
            while BUTTON_FRONT.value() and not self.after:  # button pulled up: 0 pressed
                now = time.ticks_ms()
                if self.tick():
                    dirty = True
                    last = now
                elif time.ticks_diff(now, last) > QUIET_MS:
                    if dirty:
                        self.draw()  # only once the commands stop
                        dirty = False
                    elif self.icon_state() != self.shown:
                        self.draw_icons()   # a link went quiet, or a station joined
                    last = now
                time.sleep_ms(2)
        finally:
            sched.sleep_enabled = was
            self.updater.abort()
            if self.after:
                time.sleep_ms(300)   # let the OK out first
            self.stop_ap(keep_network=self.after == "reload")
            self.set_rotation(turned_from, redraw=False)
        if self.after == "reset":
            import machine
            time.sleep_ms(100)       # let the reply leave
            machine.reset()
        if self.after == "reload":
            self.reload()
            return
        while not BUTTON_FRONT.value():
            time.sleep_ms(10)        # wait for release so the launcher doesn't see it
        self.navigate_back()

    def reload(self):
        """Start this app again from its files: forget the loaded modules and the
        launcher's copy of the app, then launch it as the menu does."""
        from app_launcher import Launcher
        launcher = Launcher._singleton
        if launcher is None:
            self.navigate_back()
            return
        name = __name__
        launcher._apps.pop(name + "." + type(self).__name__, None)
        for key in list(sys.modules):
            if key == name or key.startswith(name + "."):
                del sys.modules[key]
        launcher.launch(name, type(self).__name__)

    def command(self, cmd):
        """Answer one command line; note it for the screen."""
        parts = cmd.split()
        try:
            if not parts:
                reply = "ERR empty"
            elif parts[0] == "WIFI":
                if parts[1:] == ["UP"]:
                    self.stop_ap()
                    time.sleep_ms(200)
                    self.start_ap()
                reply = "OK active %s essid %s stations %d sock %s" % (
                    self.ap.active(), self.ap.config("essid"), self.stations(), self.sock is not None)
            elif parts[0] in ("RELOAD", "RESET"):
                self.after = parts[0].lower()
                reply = "OK"
            else:
                reply = self.updater.handle(parts) or handle(parts)
        except Exception as e:
            reply = "ERR %s" % e
        self.count += 1
        if parts and parts[0] in ("PUT", "DATA", "END") and reply.startswith("OK"):
            self.last = self.updater.progress() if parts[0] != "END" else "updated " + self.updater.target.rsplit("/", 1)[-1]
        else:
            self.last = cmd[:16] + " " + reply
        return reply

    def recent(self, at):
        return at is not None and time.ticks_diff(time.ticks_ms(), at) < HEARD_MS

    def stations(self):
        try:
            return len(self.ap.status("stations"))
        except Exception:
            return 0

    def icon_state(self):
        return (self.usb_at is not None, self.recent(self.usb_at),
                self.sock is not None, self.recent(self.udp_at) or self.stations() > 0)

    def draw_icons(self):
        self.shown = self.icon_state()
        art.draw_icons(display, SMALL, *self.shown)

    def draw(self):
        """Top line: the status boxes. Below, above the picture: counts and last command."""
        self.draw_icons()
        counts = "USB %d WIFI %d" % (self.count - self.udp, self.udp)
        display.text(SMALL, "%-16s" % counts[:16], 0, 20, art.GREEN, BLACK)
        display.text(SMALL, "%-16s" % self.last[:16], 0, 32, art.GREEN, BLACK)

    def tick(self):
        """Read what has arrived; answer each whole line. True if anything was answered."""
        got = False
        while self.poll.poll(0):
            ch = sys.stdin.read(1)
            if ch in ("\n", "\r"):
                if self.buf:
                    sys.stdout.write(self.command(self.buf) + "\n")
                    self.usb_at = time.ticks_ms()
                    self.buf = ""
                    got = True
            elif ch >= " " and len(self.buf) < MAX_LINE:
                self.buf += ch      # control bytes (REPL leftovers) are dropped
        while self.sock:
            try:
                data, addr = self.sock.recvfrom(MAX_LINE)
            except OSError:
                break               # nothing waiting
            reply = self.command(data.decode().strip())
            try:
                self.sock.sendto(reply.encode(), addr)
            except OSError:
                pass
            self.udp += 1
            self.udp_at = time.ticks_ms()
            got = True
        return got


main = BrainSlug
