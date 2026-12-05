# Brain Slug badge library: one object for talking to a TiDAL running Brain Slug, over
# USB in J8 (usbhost firmware), ESP-NOW (TiDAL with the rebuilt firmware) or the
# TiDAL's Wi-Fi. Used by the
# Brain Slug badge app; other apps can use it the same way.
#
#   slug = Slug()                    # ESP-NOW, else Wi-Fi (Slug("usb"): J8, for debugging)
#   slug.connect()
#   slug.call("ADD 2 3")             # -> "OK 5"
#   for done, total in slug.upload("/sdcard/brainslug/x.py", "x.py"): ...
#   for done, total in slug.download("slug.bin", "/sdcard/brainslug/slug.bin"): ...
#   for done, total in slug.firmware("/sdcard/brainslug/firmware/micropython.bin", dry=True): ...
#   slug.close()
#
# Long jobs are generators yielding (done, total) after each block, so an app can draw
# between blocks. Every command and reply goes into slug.log (newest last) for a
# debug screen.
import time

try:
    from . import slug_push
except ImportError:
    import slug_push

LOG_LINES = 40


class Slug:
    def __init__(self, prefer="auto"):
        """prefer: "auto" (ESP-NOW, else Wi-Fi), "espnow", "wifi" or "usb" (J8, usbhost
        firmware: for debugging)."""
        self.prefer = prefer
        self.link = None
        self.kind = None             # "usb" | "espnow" | "wifi"
        self.log = []                # (ticks, line, reply, ms)
        self.calls = self.errors = 0
        self.last_ms = None
        self.limits = {}

    # --- link ---

    def connect(self):
        self.close()
        try:
            from .slug_update import open_link
        except ImportError:
            from slug_update import open_link
        self.link = open_link(self.prefer, use_watchdog=False)
        self.kind = self.link.kind
        self.limits = self.info()
        return self.kind

    def close(self):
        if self.link:
            try:
                self.link.close()
            except Exception:
                pass
        self.link = None
        self.kind = None

    @property
    def connected(self):
        return self.link is not None

    @property
    def chunk(self):
        return getattr(self.link, "chunk", slug_push.CHUNK)

    def call(self, line, timeout_ms=3000):
        if not self.link:
            raise OSError("not connected")
        t0 = time.ticks_ms()
        reply = self.link.call(line, timeout_ms)
        ms = time.ticks_diff(time.ticks_ms(), t0)
        self.calls += 1
        self.last_ms = ms
        if reply is None or reply.startswith("ERR"):
            self.errors += 1
        shown = line if len(line) <= 40 else line[:37] + "..."
        self.log.append((t0, shown, reply, ms))
        del self.log[:-LOG_LINES]
        return reply

    # --- status ---

    def info(self):
        """What the status screen shows; missing pieces are left out."""
        out = {"link": self.kind}
        t0 = time.ticks_ms()
        if self.call("PING") == "PONG":
            out["ping_ms"] = time.ticks_diff(time.ticks_ms(), t0)
        r = self.call("LIMITS") or ""
        if r.startswith("OK frame"):
            p = r.split()
            out["frame"], out["espnow"] = int(p[2]), p[4] == "1"
        r = self.call("FW INFO") or ""
        if r.startswith("OK running"):
            p = r.split()
            out["running"], out["spare"] = p[2], p[4]
        if self.kind == "espnow":
            r = self.call("ESPNOW") or ""
            if r.startswith("OK channel"):
                out["channel"] = int(r.split()[2])
        r = self.call("WIFI") or ""
        if r.startswith("OK active"):
            p = r.split()
            out["ap"], out["essid"], out["stations"] = p[2] == "True", p[4], int(p[6])
        return out

    def ls(self, folder=None):
        """[(name, size or None for a folder)] in a TiDAL folder (default: the app's)."""
        r = self.call("LS" + (" " + folder if folder else "")) or ""
        if not r.startswith("OK"):
            raise OSError("LS: %s" % r)
        items = []
        for item in r[3:].split():
            if item.endswith("/"):
                items.append((item[:-1], None))
            else:
                name, _, size = item.rpartition(":")
                items.append((name, int(size)))
        return items

    # --- long jobs (generators of (done, total)) ---

    def upload(self, local, remote):
        return slug_push.push_steps(self.call, local, remote, chunk=self.chunk)

    def download(self, remote, local):
        return slug_push.pull_steps(self.call, remote, local,
                                    block=getattr(self.link, "read_block", 768))

    def firmware(self, local, dry=True):
        return slug_push.firmware_steps(self.call, local, dry=dry, chunk=self.chunk)

    def reload(self):
        """Restart Brain Slug on the TiDAL from its files."""
        return self.call("RELOAD")

    def reset(self):
        """Restart the TiDAL (boots a firmware set by firmware(dry=False))."""
        return self.call("RESET")
