# Firmware update for the TiDAL over Brain Slug's links (USB in J8 or Wi-Fi), using its
# two app slots (ota_0 / ota_1). The new micropython.bin goes into the slot that isn't
# running; only when it is complete and its sha256 matches is that slot set to boot.
# The bootloader has rollback on (CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE): a new
# firmware that fails before boot.py marks it valid is swapped back on the next reset.
# The bootloader, partition table and filesystem are never touched.
#   FW INFO                       running slot, update slot, its size
#   FW BEGIN <size> <sha256> [DRY]  start; DRY checks everything but writes nothing
#   FW DATA <offset> <b64>        next bytes (a resend of the last block is fine)
#   FW END                        write the rest, check sha256 (DRY: of what was sent;
#                                 else read back from flash), then set the slot to boot
#   FW ABORT
# After FW END answers OK, RESET starts the new firmware.
import hashlib, ubinascii
from esp32 import Partition

BLOCK = 4096


class Firmware:
    def __init__(self):
        self.part = None
        self.size = self.done = 0
        self.want = ""
        self.dry = False
        self.sha = None
        self.buf = bytearray()
        self.block = 0
        self.ready = False       # FW END passed: RESET boots the new slot

    def progress(self):
        return "FW %d%%%s" % (100 * self.done // max(self.size, 1), " DRY" if self.dry else "")

    def handle(self, parts):
        """Answer an FW command, or None if it isn't one."""
        if parts[0] != "FW" or len(parts) < 2:
            return None
        op = parts[1]
        if op == "INFO":
            run = Partition(Partition.RUNNING)
            nxt = run.get_next_update()
            return "OK running %s update %s size %d" % (run.info()[4], nxt.info()[4], nxt.info()[3])
        if op == "BEGIN":
            if len(parts) not in (4, 5):
                return "ERR args"
            nxt = Partition(Partition.RUNNING).get_next_update()
            size = int(parts[2])
            if not 0 < size <= nxt.info()[3]:
                return "ERR size"
            if self.part is not None and size == self.size and parts[3].lower() == self.want and self.done == 0:
                return "OK"          # a resent BEGIN
            self.part, self.size, self.want = nxt, size, parts[3].lower()
            self.dry = len(parts) == 5 and parts[4] == "DRY"
            self.done, self.block, self.buf = 0, 0, bytearray()
            self.sha = hashlib.sha256()
            self.ready = False
            return "OK"
        if op == "DATA":
            if self.part is None:
                return "ERR no firmware"
            if len(parts) != 4:
                return "ERR args"
            offset = int(parts[2])
            data = ubinascii.a2b_base64(parts[3])
            if offset < self.done and offset + len(data) == self.done:
                return "OK %d" % self.done          # a resend of the block just taken
            if offset != self.done or self.done + len(data) > self.size:
                return "ERR at %d" % self.done
            self.sha.update(data)
            self.buf.extend(data)
            self.done += len(data)
            while len(self.buf) >= BLOCK:
                self.write(self.buf[:BLOCK])
                self.buf = self.buf[BLOCK:]
            return "OK %d" % self.done
        if op == "END":
            if self.part is None:
                return "OK" if self.ready else "ERR no firmware"   # a resent END
            if self.done != self.size:
                return "ERR size %d" % self.done
            if self.buf:
                self.write(self.buf + b"\xff" * (BLOCK - len(self.buf)))
                self.buf = bytearray()
            got = ubinascii.hexlify(self.sha.digest()).decode()
            if got != self.want:
                self.part = None
                return "ERR sha"
            if not self.dry:
                if self.read_back() != self.want:
                    self.part = None
                    return "ERR flash"
                self.part.set_boot()  # also checks it is a valid app image
            self.part = None
            self.ready = not self.dry
            return "OK" + (" DRY" if self.dry else "")
        if op == "ABORT":
            self.part = None
            self.buf = bytearray()
            return "OK"
        return "ERR unknown"

    def write(self, block):
        if not self.dry:
            self.part.writeblocks(self.block, block)
        self.block += 1

    def read_back(self):
        """sha256 of the first size bytes of the slot, as written."""
        sha = hashlib.sha256()
        buf = bytearray(BLOCK)
        left, n = self.size, 0
        while left > 0:
            self.part.readblocks(n, buf)
            sha.update(buf if left >= BLOCK else buf[:left])
            left -= BLOCK
            n += 1
        return ubinascii.hexlify(sha.digest()).decode()
