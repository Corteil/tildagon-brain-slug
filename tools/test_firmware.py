# PC test of badge2022/brain_slug/firmware.py with a fake esp32.Partition.
#   python3 tools/test_firmware.py
import sys, os, types, binascii, hashlib, random
sys.modules["ubinascii"] = binascii
class FakePart:
    RUNNING = 0
    def __init__(self, label="ota_0", size=0x200000):
        self.label, self.size, self.flash, self.boot = label, size, bytearray(b"\xff" * size), False
    def __call__(self, which):
        return running
    def info(self):
        return (0, 0, 0, self.size, self.label, False)
    def get_next_update(self):
        return spare
    def writeblocks(self, n, buf):
        assert len(buf) == 4096
        self.flash[n * 4096:(n + 1) * 4096] = buf
    def readblocks(self, n, buf):
        buf[:] = self.flash[n * 4096:n * 4096 + len(buf)]
    def set_boot(self):
        self.boot = True
running, spare = FakePart("ota_0"), FakePart("ota_1")
esp32 = types.ModuleType("esp32")
esp32.Partition = lambda which: running
esp32.Partition.RUNNING = 0
sys.modules["esp32"] = esp32
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [os.path.join(root, "badge2022", "brain_slug"), os.path.join(root, "tildagon")]
import firmware, slug_push

image = bytes(random.Random(2).randrange(256) for _ in range(150000))
sha = hashlib.sha256(image).hexdigest()
part_file = os.path.join(os.environ.get("TMPDIR", "/tmp"), "fw_part_test.bin")

def run(dry, lossy=False):
    fw = firmware.Firmware()
    rnd = random.Random(3)
    def call(line):
        reply = fw.handle(line.split())
        if lossy and rnd.random() < 0.2:
            fw.handle(line.split())            # duplicate
        return None if lossy and rnd.random() < 0.2 else reply
    assert fw.handle(["FW", "INFO"]).startswith("OK running ota_0 update ota_1")
    assert slug_push.ask(call, "FW BEGIN %d %s%s" % (len(image), sha, " DRY" if dry else ""), "OK", 10) == "OK"
    off = 0
    for i in range(0, len(image), 60000):        # three parts, as the Pi sends them
        open(part_file, "wb").write(image[i:i + 60000])
        off = slug_push.push_firmware_part(call, part_file, off, log=lambda m: None, tries=10, chunk=2046)
    return fw, slug_push.ask(call, "FW END", "OK DRY" if dry else "OK", 10)

spare.flash[:] = b"\xff" * spare.size
fw, r = run(dry=True)
assert r == "OK DRY" and not spare.boot and spare.flash[:100] == b"\xff" * 100 and not fw.ready
fw, r = run(dry=False, lossy=True)
assert r == "OK" and spare.boot and fw.ready, r
assert bytes(spare.flash[:len(image)]) == image and spare.flash[len(image):len(image) + 10] == b"\xff" * 10
# wrong sha is refused, nothing set to boot
spare.boot = False
fw = firmware.Firmware()
assert fw.handle(["FW", "BEGIN", "3", "00" * 32]) == "OK"
assert fw.handle(["FW", "DATA", "0", "AAAA"]) == "OK 3"
assert fw.handle(["FW", "END"]) == "ERR sha" and not spare.boot
assert fw.handle(["FW", "BEGIN", str(spare.size + 1), sha]) == "ERR size"
print("firmware tests pass")
