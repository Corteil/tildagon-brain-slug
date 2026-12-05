# Brain Slug over ESP-NOW from a Tildagon: find the TiDAL, time PINGs, upload and
# download a file. Run from a computer: mpremote resume run tildagon/espnow_test.py
import sys, time, os
for _n in ("brainslug_espnow", "espnow_radio", "slug_push", "brainslug_wifi"):
    sys.modules.pop(_n, None)
import brainslug_espnow, slug_push

t0 = time.ticks_ms()
link = brainslug_espnow.Link(leave_wifi=True)   # (a test: off any network, to hunt)
print("found BrainSlug-%s on channel %d in %d ms; chunk %d" % (
    link.tag, link.channel, time.ticks_diff(time.ticks_ms(), t0), link.chunk))
try:
    print("ESPNOW ->", link.call("ESPNOW"))
    ts = []
    for i in range(20):
        t = time.ticks_us()
        r = link.call("PING")
        ts.append(time.ticks_diff(time.ticks_us(), t) / 1000)
        assert r == "PONG", r
    ts.sort()
    print("PING median %.1f ms, max %.1f ms" % (ts[10], ts[-1]))
    data = bytes((i * 7) & 0xFF for i in range(20000))
    with open("/espnow_test.bin", "wb") as f:
        f.write(data)
    t = time.ticks_ms()
    for _ in slug_push.push_steps(link.call, "/espnow_test.bin", "espnow_test.bin", chunk=link.chunk):
        pass
    ms = time.ticks_diff(time.ticks_ms(), t)
    print("upload 20000 bytes in %d ms (%.1f KB/s)" % (ms, 20000 / ms))
    t = time.ticks_ms()
    for _ in slug_push.pull_steps(link.call, "espnow_test.bin", "/espnow_back.bin", block=link.read_block):
        pass
    ms = time.ticks_diff(time.ticks_ms(), t)
    with open("/espnow_back.bin", "rb") as f:
        same = f.read() == data
    print("download in %d ms (%.1f KB/s), same: %s" % (ms, 20000 / ms, same))
    print("ESPNOW ->", link.call("ESPNOW"))
    print("badge radio restarts %d, stats %s" % (link.r.restarts, link.r.e.stats()))
finally:
    link.close()
    for n in ("/espnow_test.bin", "/espnow_back.bin"):
        try:
            os.remove(n)
        except OSError:
            pass
print("done")
