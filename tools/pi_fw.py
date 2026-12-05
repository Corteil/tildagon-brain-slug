# Firmware update of a TiDAL plugged into the Pi's USB (Brain Slug running on it),
# using the same FW commands the badge uses.   python3 tools/pi_fw.py PORT micropython.bin [DRY]
import sys, time, serial
sys.path.insert(0, __file__.rsplit("/", 2)[0] + "/tildagon")
import slug_push

port, image = sys.argv[1], sys.argv[2]
dry = len(sys.argv) > 3 and sys.argv[3] == "DRY"
s = serial.Serial(port, 115200, timeout=0.5)

def call(line, timeout_ms=5000):
    if line.startswith("FW END"):
        timeout_ms = 60000           # reading the slot back to check it takes a while
    s.reset_input_buffer()
    b = (line + "\n").encode()
    # framed (length first, one bulk read on the TiDAL): ~8 ms a line instead of ~74
    s.write(("~%d\n" % len(b)).encode() + b if 24 < len(b) <= 240 else b)
    end = time.time() + timeout_ms / 1000
    while time.time() < end:
        ln = s.readline().strip().decode(errors="replace")   # returns at each newline
        if ln.startswith(("OK", "ERR", "PONG")):
            return ln
    return None

print("PING ->", call("PING"), " FW INFO ->", call("FW INFO"))
t0 = time.time()
last = 0
for done, total in slug_push.firmware_steps(call, image, dry=dry, chunk=144):
    if done - last >= 131072 or done == total:
        print("%7d / %d  %.0f s" % (done, total, time.time() - t0), flush=True)
        last = done
print("finished %s in %.0f s" % ("DRY run" if dry else "WRITE", time.time() - t0))
