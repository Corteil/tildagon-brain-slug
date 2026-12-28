# File commands for Brain Slug: a Tildagon can send new files to the TiDAL over either
# link (USB in J8, or UDP on the TiDAL's Wi-Fi). One command a line, as the others:
#   PUT <path> <size>      start a file; a bare name goes in the app's own folder
#   DATA <offset> <b64>    the next bytes (144 a line: USB input holds ~256 characters)
#   END <sha256 hex>       check size and hash, then replace the old file
# All of them can be sent again when a reply is lost (UDP may also repeat a datagram):
# a repeated PUT, the last DATA block again, or END again is answered without redoing it.
#   ABORT                  drop a file in progress
#   LS [dir]               "OK name:size name/ ..." (a trailing / marks a folder)
#   GET <path>             open a file to read: "OK <size> <sha256>"
#   READ <offset> <n>      "OK <base64>" of up to MAX_READ bytes of the open file
# Data goes to <path>.new first, so a broken transfer never leaves half a file.
import os, hashlib, ubinascii

APP_DIR = "/apps/brain_slug"
MAX_READ = 2048          # bytes per READ reply (USB, ESP-NOW); Wi-Fi asks for 768 (one UDP packet)


def full_path(name):
    if not name or ".." in name:
        return None
    return name if name.startswith("/") else APP_DIR + "/" + name


def remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


class Updater:
    def __init__(self):
        self.f = None
        self.target = ""
        self.size = self.done = 0
        self.sha = None
        self.finished = None     # (path, sha hex) of the last file swapped in
        self.reading = None      # (path, size) opened by GET

    def progress(self):
        name = self.target.rsplit("/", 1)[-1]
        return "%s %d%%" % (name, 100 * self.done // max(self.size, 1))

    def abort(self):
        if self.f:
            self.f.close()
            self.f = None
            remove(self.target + ".new")

    def handle(self, parts):
        """Answer a file command, or None if it isn't one."""
        op = parts[0]
        if op == "PUT":
            if len(parts) != 3:
                return "ERR args"
            path = full_path(parts[1])
            if path is None:
                return "ERR path"
            if self.f and path == self.target and int(parts[2]) == self.size and self.done == 0:
                return "OK"                         # a resent PUT
            self.abort()
            self.finished = None
            self.size = int(parts[2])
            self.f = open(path + ".new", "wb")
            self.target, self.done, self.sha = path, 0, hashlib.sha256()
            return "OK"
        if op == "DATA":
            if not self.f:
                return "ERR no file"
            if len(parts) != 3:
                return "ERR args"
            offset = int(parts[1])
            data = ubinascii.a2b_base64(parts[2])
            if offset < self.done and offset + len(data) == self.done:
                return "OK %d" % self.done          # a resend of the block just written
            if offset != self.done:
                return "ERR at %d" % self.done
            self.f.write(data)
            self.sha.update(data)
            self.done += len(data)
            return "OK %d" % self.done
        if op == "END":
            if not self.f:
                if self.finished and len(parts) == 2 and self.finished == (self.target, parts[1].lower()):
                    return "OK"                     # a resent END
                return "ERR no file"
            self.f.close()
            self.f = None
            new = self.target + ".new"
            if self.done != self.size:
                remove(new)
                return "ERR size %d" % self.done
            if len(parts) != 2 or ubinascii.hexlify(self.sha.digest()).decode() != parts[1].lower():
                remove(new)
                return "ERR sha"
            remove(self.target)
            os.rename(new, self.target)
            self.finished = (self.target, parts[1].lower())
            return "OK"
        if op == "ABORT":
            self.abort()
            return "OK"
        if op == "LS":
            folder = full_path(parts[1]) if len(parts) > 1 else APP_DIR
            if folder is None:
                return "ERR path"
            items = []
            for name in sorted(os.listdir(folder)):
                st = os.stat(folder.rstrip("/") + "/" + name)
                items.append(name + "/" if st[0] & 0x4000 else "%s:%d" % (name, st[6]))
            return "OK " + " ".join(items)
        if op == "GET":
            if len(parts) != 2:
                return "ERR args"
            path = full_path(parts[1])
            if path is None:
                return "ERR path"
            sha = hashlib.sha256()
            size = 0
            with open(path, "rb") as f:
                while True:
                    data = f.read(1024)
                    if not data:
                        break
                    sha.update(data)
                    size += len(data)
            self.reading = (path, size)
            return "OK %d %s" % (size, ubinascii.hexlify(sha.digest()).decode())
        if op == "READ":
            if not self.reading:
                return "ERR no file"
            if len(parts) != 3:
                return "ERR args"
            offset, n = int(parts[1]), min(int(parts[2]), MAX_READ)
            with open(self.reading[0], "rb") as f:
                f.seek(offset)
                data = f.read(n)
            return "OK " + ubinascii.b2a_base64(data).decode().strip()
        return None
