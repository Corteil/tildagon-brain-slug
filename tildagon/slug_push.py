# Send a file to the TiDAL's Brain Slug app, over any link with call(line) -> reply
# (usbhost on dev, brainslug_wifi.Link().call on a stock badge). Runs on a Tildagon
# or under CPython (tools/test_updater.py).
import os, hashlib
try:
    import ubinascii as binascii
except ImportError:
    import binascii

CHUNK = 144          # bytes a DATA line (192 base64 characters): within 240, the TiDAL's
                     # longest frame (its USB input holds ~260 bytes). Measured over J8,
                     # framed: 144 -> 10.4 ms a line, 168 -> 18.9 ms (2026-12-05)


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
    reply = ask(call, "END " + binascii.hexlify(sha.digest()).decode(), "OK", tries)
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
