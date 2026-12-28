# Brain Slug: a TiDAL (2022 EMF badge) launcher app that answers line commands for a
# Tildagon. Same commands as ../responder.py, on two links at once:
# - USB serial, for a Tildagon with the usbhost firmware (TiDAL in its J8 port);
# - UDP on its own Wi-Fi access point, for a Tildagon on stock firmware (J8 then only
#   powers the TiDAL). Network BrainSlug-XXXX (last MAC bytes), password PASSWORD,
#   the TiDAL at 192.168.4.1, port PORT; one command per datagram, reply to the sender.
# Commands: PING, ADD a b, TICKS; PUT / DATA / END / ABORT send it new files
# (updater.py); RELOAD restarts the app from its files, RESET restarts the TiDAL;
# WIFI reports the access point, WIFI UP restarts it. LIMITS: the longest frame.
# FW ... updates the TiDAL's firmware into its spare app slot (firmware.py).
# RUN <name> [args] runs scripts/<name>.py, a script a badge app sent (slug_scripts.py).
# Settings (A, slug_settings.py): AUTO START (autostart.py: open Brain Slug when the
# TiDAL starts), PROTECT ESPN / PROTECT WIFI (only badges paired by a joystick press,
# pairing.py, may send commands over that link; off by default), FORGET PAIRS.
from tidal import *
from app import TextApp
from scheduler import get_scheduler
import sys, time, uselect, network, socket, ubinascii
from . import slug_art as art
from .updater import Updater
from .pairing import Pairing
from .firmware import Firmware
from .espnow_link import EspNowServer
from .slug_scripts import Scripts   # not scripts.py: the scripts/ folder would be imported instead
from .slug_settings import SettingsScreen, protected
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
HOLD_CLEAR_MS = 3000   # joystick held this long forgets every paired badge
MAX_LINE = 1100   # longest plain line kept; USB input itself only buffers ~256 characters
try:
    import _espnow       # only in the rebuilt firmware (ESP-NOW + 4 KB USB input buffer)
    BIG_INPUT = True
except ImportError:
    BIG_INPUT = False
MAX_FRAME = 3000 if BIG_INPUT else 240   # longest framed command ("~<n>" line, then n characters). Must fit
                  # the ~260-byte USB input buffer: sys.stdin.read() sleeps a tick when
                  # it runs dry and more than that arriving meanwhile is dropped
                  # (2026-12-05: 1000-character frames lost bytes)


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
        self.esp = None          # EspNowServer, when the firmware has ESP-NOW
        self.esp_at = None
        self.shown = None        # icon state on screen, to redraw only on a change
        self.updater = Updater()
        self.firmware = Firmware()
        self.scripts = Scripts()
        # Pairing is always open (a badge can pair before protection is on); the
        # settings say which links only answer paired badges
        self.pairing = Pairing()
        self.protect_espnow, self.protect_wifi = protected()
        self.menu = None         # the settings screen, while open
        self.a_down = False
        self.joy_down_at = None  # ticks the joystick centre went down
        self.joy_cleared = False
        self.prompt_shown = None # badge id on the pairing prompt, as drawn
        self.note = ""           # one-off message for the info lines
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
        # The channel is ESP-NOW's too: a badge on another network can only reach us
        # if this matches that network's channel (setting brain_slug_channel).
        self.ap.config(essid=self.ssid, password=PASSWORD, authmode=network.AUTH_WPA2_PSK,
                       channel=settings.get("brain_slug_channel", 1))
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
        if BIG_INPUT:
            try:
                self.esp = EspNowServer(self.ssid[-4:])
            except Exception as e:
                self.note = "ESPNOW %s" % e
        turned_from = self.get_rotation()
        self.set_rotation(ROTATION, redraw=False)
        display.fill(BLACK)
        if art.draw_image(display, __file__.rsplit("/", 1)[0] + "/slug.bin") is None:
            art.draw_slug(display)
        self.draw()
        dirty = False
        last = time.ticks_ms()
        try:
            while not self.after:
                now = time.ticks_ms()
                if not BUTTON_FRONT.value():     # pulled up: 0 pressed
                    if not self.menu:
                        break                     # leave the app
                    self.close_menu()             # in settings: just close them
                    while not BUTTON_FRONT.value():
                        time.sleep_ms(10)
                    continue
                a = not BUTTON_A.value()
                if a and not self.a_down:
                    if self.menu:
                        self.close_menu()
                    else:
                        self.open_menu()
                self.a_down = a
                if self.menu:
                    self.tick()                   # commands are still answered
                    got = self.menu.keys()
                    if got == "close" or self.pairing.prompt():
                        self.close_menu()         # a badge asks to pair: show that
                    elif got:
                        self.menu.draw(display, SMALL, art.GREEN, BLACK)
                    time.sleep_ms(2)
                    continue
                if self.tick() or self.joystick(now):
                    dirty = True
                    last = now
                elif time.ticks_diff(now, last) > QUIET_MS:
                    if dirty:
                        self.draw()  # only once the commands stop
                        dirty = False
                    elif self.pairing and self.pairing.prompt() != self.prompt_shown:
                        self.draw()  # a pairing prompt timed out
                    elif self.icon_state() != self.shown:
                        self.draw_icons()   # a link went quiet, or a station joined
                    last = now
                time.sleep_ms(2)
        finally:
            sched.sleep_enabled = was
            self.updater.abort()
            if not self.firmware.ready:
                self.firmware.part = None  # a half-sent firmware is just dropped
            if self.after:
                time.sleep_ms(300)   # let the OK out first
            if self.esp:
                self.esp.close()
                self.esp = None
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

    def open_menu(self):
        self.menu = SettingsScreen(self)
        self.menu.down = {"centre"} if not JOY_CENTRE.value() else set()
        self.menu.draw(display, SMALL, art.GREEN, BLACK)

    def close_menu(self):
        self.menu = None
        display.fill(BLACK)
        if art.draw_image(display, __file__.rsplit("/", 1)[0] + "/slug.bin") is None:
            art.draw_slug(display)
        self.draw()

    def protected(self, addr):
        """Does this sender need to be paired? USB (addr None) never; ESP-NOW senders
        are 6-byte MACs, Wi-Fi ones (ip, port)."""
        if addr is None:
            return False
        if isinstance(addr, (bytes, bytearray)):
            return self.protect_espnow
        return self.protect_wifi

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

    def joystick(self, now):
        """Pairing: a press accepts the badge on the prompt; a 3 s hold forgets all.
        True if the screen needs redrawing."""
        if not self.pairing:
            return False
        down = not JOY_CENTRE.value()        # pulled up: 0 while pressed
        if down and self.joy_down_at is None:
            self.joy_down_at = now
            badge = self.pairing.confirm()
            if badge:
                self.note = "PAIRED " + badge
                return True
        elif down and self.joy_down_at is not None:
            if time.ticks_diff(now, self.joy_down_at) > HOLD_CLEAR_MS and not self.joy_cleared:
                self.pairing.clear()
                self.joy_cleared = True     # once per hold
                self.note = "PAIRS CLEARED"
                return True
        elif not down:
            self.joy_down_at = None
            self.joy_cleared = False
        return False

    def command(self, cmd, addr=None):
        """Answer one command line (addr: the sender, for Wi-Fi); note it for the screen."""
        parts = cmd.split()
        try:
            if not parts:
                reply = "ERR empty"
            elif addr is not None and parts[0] in ("PAIR", "HELLO"):
                reply = self.pairing.handle(parts, addr) or "ERR args"
            elif self.protected(addr) and parts[0] != "PING" and not self.pairing.allowed(addr):
                reply = "ERR not paired"
            elif parts[0] == "LIMITS":
                reply = "OK frame %d espnow %d" % (MAX_FRAME, self.esp is not None)
            elif parts[0] == "ESPNOW":
                if not self.esp:
                    reply = "ERR no espnow"
                else:
                    reply = "OK channel %d peers %d commands %d fails %d errors %d rate %s stats %s" % (
                        self.esp.channel(), len(self.esp.peers), self.esp.count, self.esp.fails, self.esp.errors, self.esp.rate.replace(" ", "_"),
                        ",".join(str(x) for x in self.esp.e.stats()))
            elif parts[0] == "RUN":
                reply = self.scripts.handle(parts)
            elif parts[0] == "FW":
                reply = self.firmware.handle(parts)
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
                if parts[0] == "END" and reply.startswith("OK"):
                    self.scripts.forget()    # a new file: maybe a script, load it afresh
        except Exception as e:
            reply = "ERR %s" % e
        self.count += 1
        if parts and parts[0] == "FW" and len(parts) > 1 and parts[1] == "DATA" and reply.startswith("OK"):
            self.last = self.firmware.progress()
        elif parts and parts[0] in ("PUT", "DATA", "END") and reply.startswith("OK"):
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
        # Boxes: ESP-NOW (the main link) and Wi-Fi. USB in J8 is for debugging: no box,
        # it shows as U<n> in the counts line.
        return (self.esp is not None, self.recent(self.esp_at),
                self.sock is not None, self.recent(self.udp_at) or self.stations() > 0)

    def draw_icons(self):
        self.shown = self.icon_state()
        art.draw_icons(display, SMALL, *self.shown)

    def draw(self):
        """Top line: the status boxes and this TiDAL's id. Below, above the picture:
        counts and last command, or the pairing prompt."""
        self.draw_icons()
        tag = self.ssid[-4:]
        display.text(SMALL, tag, art.text_x(0, art.W, tag), 2, art.GREEN, BLACK)   # centred on the screen
        asking = self.pairing.prompt() if self.pairing else None
        self.prompt_shown = asking
        if asking:
            display.text(SMALL, "%-16s" % ("PAIR " + asking + "?"), 0, 20, BLACK, art.GREEN)
            display.text(SMALL, "%-16s" % "PRESS JOYSTICK", 0, 32, art.GREEN, BLACK)
            return
        if self.note:
            display.text(SMALL, "%-16s" % self.note, 0, 20, art.GREEN, BLACK)
            display.text(SMALL, "%-16s" % self.last[:16], 0, 32, art.GREEN, BLACK)
            self.note = ""
            return
        esp = self.esp.count if self.esp else 0
        counts = "U%d W%d E%d" % (self.count - self.udp - esp, self.udp, esp)
        display.text(SMALL, "%-16s" % counts[:16], 0, 20, art.GREEN, BLACK)
        display.text(SMALL, "%-16s" % self.last[:16], 0, 32, art.GREEN, BLACK)

    def read_frame(self, header):
        """A framed command: the "~<n>" line is followed by exactly n characters, read
        in one call. Reading a character at a time in Python costs ~0.35 ms each
        (2026-12-05); sys.stdin.read(n) loops in C: a 240-character command takes
        ~8 ms instead of ~86. It blocks until all n arrive, so senders write header
        and command together, and n is capped at MAX_FRAME so they always fit."""
        try:
            n = int(header[1:])
        except ValueError:
            return "ERR frame"
        if not 0 < n <= MAX_FRAME:
            return "ERR frame"
        return sys.stdin.read(n).strip()

    def tick(self):
        """Read what has arrived; answer each whole line. True if anything was answered."""
        got = False
        while self.poll.poll(0):
            ch = sys.stdin.read(1)
            if ch in ("\n", "\r"):
                if self.buf:
                    line, self.buf = self.buf, ""
                    if line[0] == "~":
                        line = self.read_frame(line)
                    sys.stdout.write(self.command(line) + "\n")
                    self.usb_at = time.ticks_ms()
                    got = True
            elif ch >= " " and len(self.buf) < MAX_LINE:
                self.buf += ch      # control bytes (REPL leftovers) are dropped
        while self.sock:
            try:
                data, addr = self.sock.recvfrom(MAX_LINE)
            except OSError:
                break               # nothing waiting
            reply = self.command(data.decode().strip(), addr)
            try:
                self.sock.sendto(reply.encode(), addr)
            except OSError:
                pass
            self.udp += 1
            self.udp_at = time.ticks_ms()
            got = True
        if self.esp and self.esp.poll(self.command):
            self.esp_at = time.ticks_ms()
            got = True
        return got


main = BrainSlug
