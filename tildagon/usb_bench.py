# Where does the time go on the USB link? For dev (usbhost) with the TiDAL in J8.
# PING padded to n characters measures reading a line; DATA adds decode + flash write.
# Results in /usb_bench.log.
import time, ubinascii
import sys
for _name in ("slug_update", "slug_push"):
    sys.modules.pop(_name, None)   # resume keeps old copies loaded
from slug_update import UsbLink, end_run, feed
import badge_screen
badge_screen.show('USB benchmark', "over J8", foot="badge USB is off meanwhile", force=True)

with open("/usb_bench.log", "w") as out:
    link = None
    try:
        link = UsbLink()
        link.call("PING", 1000)
        link.drain()
        def bench(name, line, n=20, want=None):
            ts = []
            bad = 0
            for i in range(n):
                t0 = time.ticks_us()
                r = link.call(line(i) if callable(line) else line)
                ts.append(time.ticks_diff(time.ticks_us(), t0) / 1000)
                if want and not (r or "").startswith(want):
                    bad += 1
            ts.sort()
            out.write("%-22s median %6.1f ms  max %6.1f  bad %d\n" % (name, ts[n // 2], ts[-1], bad))
        out.write("framed: %s\n" % link.framed)
        bench("PING", "PING", want="PONG")
        for size in (50, 100, 200, 240):
            bench("PING pad %d" % size, "PING " + "x" * (size - 5), want="PONG")
        for size in (144, 168):
            block = ubinascii.b2a_base64(bytes(size)).decode().strip()
            link.call("PUT bench.tmp %d" % (size * 20))
            bench("DATA %d" % size, lambda i: "DATA %d %s" % (size * i, block), want="OK")
            link.call("ABORT")
        t0 = time.ticks_us()
        for i in range(20):
            ubinascii.b2a_base64(bytes(144))
        out.write("badge b64 encode 144: %.2f ms each\n" % (time.ticks_diff(time.ticks_us(), t0) / 20000))
    except Exception as e:
        out.write("error %r\n" % e)
    finally:
        if link:
            link.close()
        out.write("done\n")

end_run()   # after the log is closed: restart if the watchdog ran
