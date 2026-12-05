# Update the TiDAL's Brain Slug app from a Tildagon: every file in /slug_update/ goes to
# the app's folder, then RELOAD restarts the app from them, then PING checks it is back.
# Over USB on dev (usbhost firmware, TiDAL in J8); over the TiDAL's Wi-Fi on a stock
# badge. The USB REPL is gone while the host runs, so it all goes to /slug_update.log.
# From the Pi: tools/update_tidal.sh (copies the files over, runs this, shows the log).
import os, time
import slug_push

SRC = "/slug_update"
LOG = "/slug_update.log"
REPLIES = ("PONG", "OK", "ERR")


def log(msg):
    with open(LOG, "a") as f:
        f.write("%d %s\n" % (time.ticks_ms(), msg))


class UsbLink:
    def __init__(self):
        import usbhost
        self.u = usbhost
        usbhost.start()
        end = time.ticks_add(time.ticks_ms(), 8000)
        while not usbhost.connected() and time.ticks_diff(end, time.ticks_ms()) > 0:
            time.sleep_ms(100)
        if not usbhost.connected():
            raise OSError("no TiDAL in J8")
        time.sleep_ms(300)
        usbhost.write(b"\n")     # the first bytes after opening get lost: end that line
        time.sleep_ms(100)
        usbhost.read(512, 50)
        self.buf = b""

    def call(self, line, timeout_ms=3000):
        self.u.write((line + "\n").encode())
        end = time.ticks_add(time.ticks_ms(), timeout_ms)
        while time.ticks_diff(end, time.ticks_ms()) > 0:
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


def wait_back(link, seconds=10):
    end = time.ticks_add(time.ticks_ms(), seconds * 1000)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        if link.call("PING", 500) == "PONG":
            return True
    return False


def main():
    try:
        os.remove(LOG)
    except OSError:
        pass
    log("start")
    link = None
    try:
        try:
            link = UsbLink()
            log("USB link")
        except ImportError:
            import brainslug_wifi
            link = brainslug_wifi.Link()
            link.call = (lambda call: lambda line, timeout_ms=0: call(line))(link.call)
            log("Wi-Fi link " + link.ssid)
        log("PING -> %s" % link.call("PING"))
        t0 = time.ticks_ms()
        for name in sorted(os.listdir(SRC)):
            slug_push.push(link.call, SRC + "/" + name, name, log)
        log("files in %d ms" % time.ticks_diff(time.ticks_ms(), t0))
        log("RELOAD -> %s" % link.call("RELOAD"))
        log("back: %s" % wait_back(link))
        if hasattr(link, "drain"):
            link.drain()
        log("ADD 2 3 -> %s" % link.call("ADD 2 3"))
    except Exception as e:
        log("error %r" % e)
    finally:
        if link:
            link.close()
        log("done")


main()
