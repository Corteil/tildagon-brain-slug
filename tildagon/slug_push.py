# Send a file to the TiDAL's Brain Slug app, over any link with call(line) -> reply
# (usbhost on dev, brainslug_wifi.Link().call on a stock badge). Runs on a Tildagon
# or under CPython (tools/test_updater.py).
import os, hashlib
try:
    import ubinascii as binascii
except ImportError:
    import binascii

CHUNK = 512          # bytes a DATA line; ~700 characters as base64


def push(call, local, remote, log=print, tries=3):
    """Copy local to remote (a bare name = the Brain Slug app folder); raise on failure."""
    size = os.stat(local)[6]
    reply = call("PUT %s %d" % (remote, size))
    if reply != "OK":
        raise OSError("PUT %s: %s" % (remote, reply))
    sha = hashlib.sha256()
    offset = 0
    with open(local, "rb") as f:
        while True:
            data = f.read(CHUNK)
            if not data:
                break
            sha.update(data)
            line = "DATA %d %s" % (offset, binascii.b2a_base64(data).decode().strip())
            want = "OK %d" % (offset + len(data))
            for _ in range(tries):
                reply = call(line)
                if reply == want:
                    break
            else:
                call("ABORT")
                raise OSError("DATA %s at %d: %s" % (remote, offset, reply))
            offset += len(data)
    reply = call("END " + binascii.hexlify(sha.digest()).decode())
    if reply != "OK":
        raise OSError("END %s: %s" % (remote, reply))
    log("sent %s (%d bytes)" % (remote, size))
