# Times Brain Slug on the TiDAL from the Pi: python3 tools/tidal_bench.py [start]
# start = run /slug_start.py first (Brain Slug without the launcher).
import serial, time, sys
s = serial.Serial("/dev/serial/by-id/usb-Electromagnetic_Field_TiDAL_123456-if00", 115200, timeout=0.5)
s.rts = True; s.dtr = True
def drain(t=0.5):
    end=time.time()+t; o=b""
    while time.time()<end: o+=s.read(4096)
    return o
if sys.argv[1:] == ["start"]:
    s.write(b"\r\x03\x03"); drain(); s.write(b"\x01"); drain()
    s.write(b"exec(open('/slug_start.py').read())\x04"); print("start:", drain(2))
for cmd in (b"PING", b"ADD 2 3", b"ADD x 1", b"TICKS", b"BOGUS"):
    s.write(cmd+b"\n"); print(cmd, s.readline())
ts=[]; bad=0
for i in range(200):
    t0=time.time(); s.write(b"ADD %d 1\n" % i); r=s.readline(); ts.append((time.time()-t0)*1000)
    if r != b"OK %d\r\n" % (i+1): bad+=1; print("bad", i, r)
ts.sort(); print("200 ADDs: bad %d, median %.1f ms, p95 %.1f, max %.1f" % (bad, ts[100], ts[190], ts[-1]))
time.sleep(0.5); print("later:", drain(0.5))
