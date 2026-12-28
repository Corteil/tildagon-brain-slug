# PC test: tildagon/slug_push.py against badge2022/brain_slug/updater.py, with a link
# that drops replies and repeats datagrams as UDP may.   python3 tools/test_updater.py
import sys, os, binascii, random, tempfile, types
import time
time.ticks_ms = getattr(time, "ticks_ms", lambda: int(time.monotonic() * 1000))
time.ticks_diff = getattr(time, "ticks_diff", lambda a, b: a - b)
sys.modules["ubinascii"] = binascii
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [os.path.join(root, "badge2022", "brain_slug"), os.path.join(root, "tildagon")]
import updater, slug_push

tmp = tempfile.mkdtemp()
updater.APP_DIR = tmp
src = os.path.join(root, "badge2022", "brain_slug", "slug.bin")
want = open(src, "rb").read()

# 1. clean link
u = updater.Updater()
slug_push.push(lambda l: u.handle(l.split()), src, "slug.bin", log=lambda m: None)
assert open(os.path.join(tmp, "slug.bin"), "rb").read() == want, "clean copy differs"

# 2. lossy link: a datagram may arrive twice, and a reply may be lost (sender resends)
random.seed(1)
u = updater.Updater()
def lossy(line):
    reply = u.handle(line.split())
    if random.random() < 0.2:
        u.handle(line.split())          # duplicate delivery
    return None if random.random() < 0.2 else reply
slug_push.push(lossy, src, "copy2.bin", log=lambda m: None, tries=10)
assert open(os.path.join(tmp, "copy2.bin"), "rb").read() == want, "lossy copy differs"

# 3. bad hash leaves the old file alone and no .new behind
u = updater.Updater()
open(os.path.join(tmp, "keep.txt"), "w").write("old")
assert u.handle(["PUT", "keep.txt", "3"]) == "OK"
assert u.handle(["DATA", "0", binascii.b2a_base64(b"new").decode().strip()]) == "OK 3"
assert u.handle(["END", "00" * 32]) == "ERR sha"
assert open(os.path.join(tmp, "keep.txt")).read() == "old"
assert not os.path.exists(os.path.join(tmp, "keep.txt.new"))
# 4. paths
assert u.handle(["PUT", "../x", "1"]) == "ERR path"
assert u.handle(["DATA", "0", "AA=="]) == "ERR no file"
assert u.handle(["PING"]) is None
print("updater tests pass")
