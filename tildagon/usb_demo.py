# Brain Slug over USB, for the dev badge with the usbhost firmware and the TiDAL
# (running Brain Slug) in J8. While the host runs the badge's USB REPL is gone, so
# everything goes to /usb_demo.log and stop() always runs: the REPL comes back.
#
#   mpremote connect PORT resume run usb_demo.py      (mpremote loses the port at once)
#   ...wait ~20 s, then: mpremote connect PORT resume fs cat /usb_demo.log
import time, usbhost

REPLIES = ("PONG", "OK", "ERR")
LOG = "/usb_demo.log"


def log(msg):
    with open(LOG, "a") as f:
        f.write("%d %s\n" % (time.ticks_ms(), msg))


def call(line, timeout_ms=500):
    """Send a command, return its reply line; other lines (launcher prints) are skipped."""
    usbhost.write((line + "\n").encode())
    buf = b""
    end = time.ticks_add(time.ticks_ms(), timeout_ms)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        buf += usbhost.read(64, 20)
        while b"\n" in buf:
            got, buf = buf.split(b"\n", 1)
            got = got.decode().strip()
            if got.split(" ", 1)[0] in REPLIES:
                return got
    return None


try:
    import os
    os.remove(LOG)
except OSError:
    pass
log("start")
try:
    usbhost.start()
    log("host started")
    end = time.ticks_add(time.ticks_ms(), 8000)
    while not usbhost.connected() and time.ticks_diff(end, time.ticks_ms()) > 0:
        time.sleep_ms(100)
    log("connected %s device %s" % (usbhost.connected(), usbhost.device()))
    if usbhost.connected():
        # The first bytes after opening are lost or land on a stray partial line
        # (2026-12-05: the first PING never got a reply). A bare newline ends any
        # partial line; drop whatever comes back.
        time.sleep_ms(300)
        usbhost.write(b"\n")
        time.sleep_ms(100)
        log("junk %r" % usbhost.read(512, 50))
        for cmd in ("PING", "ADD 2 3", "ADD x 1", "TICKS", "BOGUS"):
            log("%s -> %s" % (cmd, call(cmd)))
        times = []
        bad = 0
        for i in range(100):
            t0 = time.ticks_us()
            if call("ADD %d 1" % i) != "OK %d" % (i + 1):
                bad += 1
            times.append(time.ticks_diff(time.ticks_us(), t0) / 1000)
        times.sort()
        log("100 ADDs: bad %d, median %.1f ms, p95 %.1f, max %.1f" % (bad, times[50], times[95], times[-1]))
except Exception as e:
    log("error %r" % e)
finally:
    usbhost.stop()
    log("host stopped")
