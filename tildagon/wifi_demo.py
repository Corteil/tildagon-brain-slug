# Run on a Tildagon (stock firmware): mpremote connect PORT resume run wifi_demo.py
# Needs brainslug_wifi.py in / or /lib on the badge, and the TiDAL running Brain Slug.
import time
import brainslug_wifi

slug = brainslug_wifi.Link()
print("joined", slug.ssid)
for cmd in ("PING", "ADD 2 3", "ADD x 1", "TICKS", "BOGUS"):
    print(cmd, "->", slug.call(cmd))
times = []
bad = 0
for i in range(100):
    t0 = time.ticks_us()
    if slug.call("ADD %d 1" % i) != "OK %d" % (i + 1):
        bad += 1
    times.append(time.ticks_diff(time.ticks_us(), t0) / 1000)
times.sort()
print("100 ADDs: bad %d, median %.1f ms, p95 %.1f, max %.1f" % (bad, times[50], times[95], times[-1]))
slug.close()
