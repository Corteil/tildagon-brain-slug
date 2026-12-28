# Send a file to the TiDAL's Brain Slug app, over any link with call(line) -> reply
# (usbhost on dev, brainslug_wifi.Link().call on a stock badge). Runs on a Tildagon
# or under CPython (tools/test_updater.py).
import os, time, hashlib
try:
    import ubinascii as binascii
except ImportError:
    import binascii

CHUNK = 144          # bytes a DATA line (192 base64 characters): within 240, the TiDAL's
                     # longest frame (its USB input holds ~260 bytes). Measured over J8,
                     # framed: 144 -> 10.4 ms a line, 168 -> 18.9 ms (2026-12-05)


END_MS = 60000                       # closing a file on the TiDAL can stall for many seconds
last_end_ms = 0                      # how long the last END took (for logs)


def finish(call, line):
    """Send END until it is answered (OK, or an ERR that stops it), for up to END_MS.
    A resent END is answered OK by the TiDAL once the file is in place."""
    global last_end_ms
    t0 = time.ticks_ms()
    reply = None
    while time.ticks_diff(time.ticks_ms(), t0) < END_MS:
        reply = call(line)
        if reply is not None:
            break
    last_end_ms = time.ticks_diff(time.ticks_ms(), t0)
    return reply


def ask(call, line, want, tries):
    """Send line until the reply is want (the TiDAL answers resends safely)."""
    reply = None
    for _ in range(tries):
        reply = call(line)
        if reply == want:
            return reply
        if reply is not None and reply.startswith("ERR"):
            break                    # a real refusal: sending again won't help
    return reply


def push(call, local, remote, log=print, tries=3, chunk=CHUNK):
    """Copy local to remote (a bare name = the Brain Slug app folder); raise on failure."""
    size = os.stat(local)[6]
    reply = ask(call, "PUT %s %d" % (remote, size), "OK", tries)
    if reply != "OK":
        raise OSError("PUT %s: %s" % (remote, reply))
    sha = hashlib.sha256()
    offset = 0
    with open(local, "rb") as f:
        while True:
            data = f.read(chunk)
            if not data:
                break
            sha.update(data)
            line = "DATA %d %s" % (offset, binascii.b2a_base64(data).decode().strip())
            want = "OK %d" % (offset + len(data))
            reply = ask(call, line, want, tries)
            if reply != want:
                call("ABORT")
                raise OSError("DATA %s at %d: %s" % (remote, offset, reply))
            offset += len(data)
    reply = finish(call, "END " + binascii.hexlify(sha.digest()).decode())
    if reply != "OK":
        raise OSError("END %s: %s" % (remote, reply))
    log("sent %s (%d bytes)" % (remote, size))


def push_firmware_part(call, local, offset, log=print, tries=3, chunk=CHUNK):
    """Send the file local as firmware bytes from offset on (after FW BEGIN; the
    TiDAL checks offsets, so parts must follow on). Returns the offset reached."""
    with open(local, "rb") as f:
        while True:
            data = f.read(chunk)
            if not data:
                break
            line = "FW DATA %d %s" % (offset, binascii.b2a_base64(data).decode().strip())
            want = "OK %d" % (offset + len(data))
            reply = ask(call, line, want, tries)
            if reply != want:
                raise OSError("FW DATA at %d: %s" % (offset, reply))
            offset += len(data)
    log("firmware bytes to %d" % offset)
    return offset


# --- step-by-step versions for the badge app: each yields (done, total) after every
# block, so the app can draw between blocks. Same commands as push / firmware above.

def push_steps(call, local, remote, tries=3, chunk=CHUNK):
    size = os.stat(local)[6]
    if ask(call, "PUT %s %d" % (remote, size), "OK", tries) != "OK":
        raise OSError("PUT refused")
    sha = hashlib.sha256()
    offset = 0
    with open(local, "rb") as f:
        while True:
            data = f.read(chunk)
            if not data:
                break
            sha.update(data)
            want = "OK %d" % (offset + len(data))
            reply = ask(call, "DATA %d %s" % (offset, binascii.b2a_base64(data).decode().strip()), want, tries)
            if reply != want:
                call("ABORT")
                raise OSError("DATA at %d: %s" % (offset, reply))
            offset += len(data)
            yield offset, size
    reply = finish(call, "END " + binascii.hexlify(sha.digest()).decode())
    if reply != "OK":
        raise OSError("END: %s" % reply)


def pull_steps(call, remote, local, tries=3, block=768):
    """Copy a TiDAL file to local (e.g. the SD card), checking its sha256."""
    reply = ask(call, "GET " + remote, None, 1) or ""
    if not reply.startswith("OK "):
        raise OSError("GET %s: %s" % (remote, reply))
    size, want = int(reply.split()[1]), reply.split()[2]
    sha = hashlib.sha256()
    offset = 0
    with open(local + ".new", "wb") as f:
        while offset < size:
            reply = None
            for _ in range(tries):
                reply = call("READ %d %d" % (offset, block))
                if reply and reply.startswith("OK "):
                    break
            if not reply or not reply.startswith("OK "):
                raise OSError("READ at %d: %s" % (offset, reply))
            data = binascii.a2b_base64(reply[3:])
            f.write(data)
            sha.update(data)
            offset += len(data)
            yield offset, size
    if binascii.hexlify(sha.digest()).decode() != want:
        os.remove(local + ".new")
        raise OSError("sha mismatch")
    try:
        os.remove(local)
    except OSError:
        pass
    os.rename(local + ".new", local)


def firmware_steps(call, local, dry=False, tries=3, chunk=CHUNK):
    """Whole micropython.bin from local (needs room for it, e.g. the SD card)."""
    size = os.stat(local)[6]
    sha = hashlib.sha256()
    with open(local, "rb") as f:
        while True:
            data = f.read(4096)
            if not data:
                break
            sha.update(data)
    line = "FW BEGIN %d %s%s" % (size, binascii.hexlify(sha.digest()).decode(), " DRY" if dry else "")
    if ask(call, line, "OK", tries) != "OK":
        raise OSError("FW BEGIN refused")
    offset = 0
    with open(local, "rb") as f:
        while True:
            data = f.read(chunk)
            if not data:
                break
            want = "OK %d" % (offset + len(data))
            reply = ask(call, "FW DATA %d %s" % (offset, binascii.b2a_base64(data).decode().strip()), want, tries)
            if reply != want:
                call("FW ABORT")
                raise OSError("FW DATA at %d: %s" % (offset, reply))
            offset += len(data)
            yield offset, size
    want = "OK DRY" if dry else "OK"
    reply = None
    for _ in range(tries):
        reply = call("FW END")
        if reply == want:
            return
    raise OSError("FW END: %s" % reply)
