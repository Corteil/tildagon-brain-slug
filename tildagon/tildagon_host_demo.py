# Runs on the Tildagon once the usbhost module exists.
import usbhost, time

usbhost.start()
while not usbhost.connected():
    time.sleep_ms(100)

REPLIES = ("PONG", "OK", "ERR")


def call(line, timeout_ms=500):
    """Send one command; return its reply line. Other lines (the TiDAL launcher prints
    a few, e.g. "Creating app brain_slug.BrainSlug...") are skipped."""
    usbhost.write((line + "\n").encode())
    buf = b""
    end = time.ticks_add(time.ticks_ms(), timeout_ms)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        buf += usbhost.read(64, 50)
        while b"\n" in buf:
            got, buf = buf.split(b"\n", 1)
            got = got.decode().strip()
            if got.split(" ", 1)[0] in REPLIES:
                return got
    return None


print(call("PING"))        # expect PONG
print(call("ADD 2 3"))     # expect OK 5
usbhost.stop()
