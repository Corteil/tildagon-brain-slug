# Update the TiDAL's Brain Slug app from a Tildagon: every file in /slug_files/ goes to
# the app's folder, then RELOAD restarts the app from them, then PING checks it is back.
# Over USB on dev (usbhost firmware, TiDAL in J8); over the TiDAL's Wi-Fi on a stock
# badge. The USB REPL is gone while the host runs, so it all goes to /slug_update.log.
# From the Pi: tools/update_tidal.sh (copies the files over, runs this, shows the log).
import os, sys, time
# mpremote "resume" skips the soft reset, so an older copy of a helper may still be
# loaded from an earlier run: drop them so the files just copied are the ones used.
for _name in ("slug_push", "brainslug_wifi", "brainslug_espnow", "espnow_radio"):
    sys.modules.pop(_name, None)
try:
    from . import slug_push          # inside the Brain Slug badge app
except ImportError:
    import slug_push                 # loose script on the badge
try:
    from . import badge_screen       # inside the app: not used there, but importable
except ImportError:
    import badge_screen

# Watchdog for runs that use the USB host link: while it runs dev is off the Pi's USB,
# and a hang there needed the reset button (2026-12-05). Started when the link opens,
# fed while it works; an ESP32 watchdog can't be stopped, so end_run() restarts the
# badge on purpose once the log is written. Either way dev comes back on USB.
WDT_MS = 30000
_wdt = None


def watchdog():
    global _wdt
    if _wdt is None:
        try:
            import machine
            _wdt = machine.WDT(timeout=WDT_MS)
        except Exception:
            _wdt = False         # no watchdog on this build: carry on without
    feed()


def feed():
    if _wdt:
        _wdt.feed()


def end_run():
    """Call last, after the log is written: restart if the watchdog was started."""
    if _wdt:
        import machine
        time.sleep_ms(200)
        machine.reset()


SRC = "/slug_files"    # not /slug_update: that folder would shadow this module
LOG = "/slug_update.log"
REPLIES = ("PONG", "OK", "ERR")


def log(msg):
    with open(LOG, "a") as f:
        f.write("%d %s\n" % (time.ticks_ms(), msg))


def on_wifi():
    try:
        import network
        return network.WLAN(network.STA_IF).isconnected()
    except Exception:
        return False


def open_link(prefer="auto", use_watchdog=True, pair=False):
    """The first link that works. prefer: "auto" (ESP-NOW, then Wi-Fi), "espnow", "wifi",
    or "usb": USB in J8 (usbhost firmware) is for debugging and only used when asked
    for. Every link has .kind and call(line, timeout_ms).
    A badge on a Wi-Fi network first looks for the TiDAL on that network's channel;
    if it isn't there, auto leaves the network to hunt (the Wi-Fi link would leave it
    anyway, to join the TiDAL's). pair: pair with the TiDAL if it wants (its owner
    presses the joystick); without it a protected TiDAL raises an OSError saying so."""
    order = ("espnow", "espnow!", "wifi") if prefer == "auto" else (prefer,)
    errors = []
    for kind in order:
        try:
            if kind == "usb":
                import usbhost  # noqa: F401  (only in the usbhost firmware)
                return UsbLink(use_watchdog)
            if kind in ("espnow", "espnow!"):
                if kind == "espnow!" and not on_wifi():
                    continue         # the first try already hunted every channel
                try:
                    from . import brainslug_espnow
                except ImportError:
                    import brainslug_espnow
                # leave_wifi: asked for by name, or auto's second try
                return brainslug_espnow.Link(leave_wifi=kind == "espnow!" or prefer == "espnow", pair=pair)
            if kind == "wifi":
                try:
                    from . import brainslug_wifi
                except ImportError:
                    import brainslug_wifi
                link = brainslug_wifi.Link(pair=pair)
                link.call = (lambda call: lambda line, timeout_ms=0: call(line))(link.call)
                link.kind = "wifi"
                return link
        except (ImportError, OSError) as e:
            if "pair" in str(e):
                raise                # found the TiDAL: it wants pairing, no other link helps
            errors.append("%s: %s" % (kind, e))
    raise OSError("; ".join(errors) or "no link")


def preferred():
    """/slug_link.txt on the badge can say espnow, wifi or usb (debug); default auto."""
    try:
        with open("/slug_link.txt") as f:
            return f.read().strip() or "auto"
    except OSError:
        return "auto"


class UsbLink:
    kind = "usb"

    def __init__(self, use_watchdog=True):
        """use_watchdog: for scripts run from the Pi (see WDT_MS); the app says False,
        as the badge's own system is running and a watchdog can't be stopped."""
        import usbhost
        self.u = usbhost
        if use_watchdog:
            watchdog()
        usbhost.start()
        end = time.ticks_add(time.ticks_ms(), 8000)
        while not usbhost.connected() and time.ticks_diff(end, time.ticks_ms()) > 0:
            feed()
            time.sleep_ms(100)
        if not usbhost.connected():
            raise OSError("no TiDAL in J8")
        time.sleep_ms(300)
        usbhost.write(b"\n")     # the first bytes after opening get lost: end that line
        time.sleep_ms(100)
        usbhost.read(512, 50)
        self.buf = b""
        self.framed = False
        # Brain Slug rev 10+ reads "~4" + "PING" as one framed PING and answers PONG;
        # older ones answer the "~4" line ERR unknown (then PONG for the plain PING
        # line: drained). The trailing newline is an empty line to rev 10: ignored.
        usbhost.write(b"~4\nPING\n")
        self.framed = self._probe()
        self.drain()
        # Rev 11+: LIMITS gives the longest frame (3000 on the rebuilt firmware's
        # 4 KB USB input buffer, else 240); older apps say ERR unknown -> 240.
        self.max_frame = 240
        if self.framed:
            got = self.call("LIMITS", 1000) or ""
            if got.startswith("OK frame "):
                self.max_frame = int(got.split()[2])
        # Bytes a DATA line can carry inside one frame
        self.chunk = 144 if self.max_frame <= 240 else min(2046, (self.max_frame - 48) * 3 // 4 // 3 * 3)

    def _probe(self):
        end = time.ticks_add(time.ticks_ms(), 1000)
        while time.ticks_diff(end, time.ticks_ms()) > 0:
            feed()
            self.buf += self.u.read(64, 20)
            while b"\n" in self.buf:
                got, self.buf = self.buf.split(b"\n", 1)
                got = got.decode().strip()
                if got == "PONG":
                    return True
                if got.startswith("ERR"):
                    return False
        return False

    def call(self, line, timeout_ms=3000):
        if self.framed and 24 < len(line) <= self.max_frame:
            # Framed: the TiDAL reads it in one go (see Brain Slug read_frame)
            self.u.write(("~%d\n%s" % (len(line), line)).encode())
        else:
            self.u.write((line + "\n").encode())
        end = time.ticks_add(time.ticks_ms(), timeout_ms)
        while time.ticks_diff(end, time.ticks_ms()) > 0:
            feed()
            self.buf += self.u.read(64, 20)
            while b"\n" in self.buf:
                got, self.buf = self.buf.split(b"\n", 1)
                got = got.decode().strip()
                if got.split(" ", 1)[0] in REPLIES:
                    return got
        return None

    def drain(self):
        """Drop replies still on their way (from PINGs that timed out while waiting)."""
        time.sleep_ms(300)
        self.u.read(512, 50)
        self.buf = b""

    def close(self):
        self.u.stop()


def wait_back(link, seconds=60):
    end = time.ticks_add(time.ticks_ms(), seconds * 1000)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        if hasattr(link, "rejoin"):
            time.sleep_ms(1000)
            try:
                link.rejoin(15000)   # at -72 dBm joining can take over 5 s: don't cut it short
            except OSError:
                continue
        if link.call("PING", 500) == "PONG":
            return True
    return False


def main():
    try:
        os.remove(LOG)
    except OSError:
        pass
    log("start")
    badge_screen.show("Updating TiDAL", "connecting...", foot="USB off meanwhile", force=True)
    link = None
    ok = False
    try:
        link = open_link(preferred())
        log("%s link%s" % (link.kind, " " + link.ssid if hasattr(link, "ssid") else ""))
        log("PING -> %s" % link.call("PING"))
        t0 = time.ticks_ms()
        names = sorted(os.listdir(SRC))
        for i, name in enumerate(names):
            where = "%s %d/%d" % ({"usb": "USB", "espnow": "ESP-NOW"}.get(link.kind, "Wi-Fi"), i + 1, len(names))
            for done, total in slug_push.push_steps(link.call, SRC + "/" + name, name,
                                                    chunk=getattr(link, "chunk", slug_push.CHUNK)):
                badge_screen.show("Updating TiDAL", where, name, frac=done / max(total, 1),
                                  foot="USB off meanwhile")
            log("sent %s (%d bytes, END %d ms)%s" % (name, os.stat(SRC + "/" + name)[6], slug_push.last_end_ms,
                " (rejoins %d)" % link.rejoins if hasattr(link, "rejoins") else ""))
        log("files in %d ms%s" % (time.ticks_diff(time.ticks_ms(), t0),
                                  ", %d rejoins" % link.rejoins if hasattr(link, "rejoins") else ""))
        badge_screen.show("Updating TiDAL", "restarting Brain Slug", force=True)
        log("RELOAD -> %s" % link.call("RELOAD"))   # None is fine: the reply can be lost
        t0 = time.ticks_ms()
        log("back: %s after %d ms" % (wait_back(link), time.ticks_diff(time.ticks_ms(), t0)))
        if hasattr(link, "drain"):
            link.drain()
        reply = link.call("ADD 2 3")
        log("ADD 2 3 -> %s" % reply)
        ok = reply == "OK 5"
    except Exception as e:
        log("error %r" % e)
        import sys
        with open(LOG, "a") as f:
            sys.print_exception(e, f)
    finally:
        if link:
            link.close()
        log("done")
        badge_screen.show("TiDAL updated" if ok else "Update failed", "see /slug_update.log",
                          colour=badge_screen.GREEN if ok else badge_screen.RED,
                          foot="restarting the badge" if _wdt else "", force=True)
        time.sleep_ms(1500)
        end_run()


if __name__ == "__main__":
    main()
