# One step of a TiDAL firmware update from dev (usbhost, TiDAL in J8 running Brain
# Slug rev 11+). Dev's storage can't hold a whole micropython.bin, so the Pi sends it
# in parts (tools/fw_update_tidal.sh) and runs this once per part. The job is in
# /fw_job.txt, one command a line:
#   BEGIN <size> <sha256> [DRY]   (first part only)
#   PART <offset>                 send /fw_part.bin from this offset
#   END                           (last part only): check, and set the new slot to boot
# Replies go to /fw_update.log; the last line is "done".
import sys, time
for _name in ("slug_update", "slug_push"):
    sys.modules.pop(_name, None)   # resume keeps old copies loaded
from slug_update import open_link, preferred, end_run, feed
import slug_push
import badge_screen

LOG = "/fw_update.log"


def log(msg):
    with open(LOG, "a") as f:
        f.write("%d %s\n" % (time.ticks_ms(), msg))


with open(LOG, "w") as f:
    f.write("")
badge_screen.show("TiDAL firmware", "connecting...", foot="USB off meanwhile", force=True)
link = None
ok = True
try:
    link = open_link(preferred())
    log("%s link, frame %d, chunk %d" % (link.kind, getattr(link, "max_frame", 240), getattr(link, "chunk", slug_push.CHUNK)))
    for line in open("/fw_job.txt"):
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "BEGIN":
            log("FW INFO -> %s" % link.call("FW INFO"))
            reply = slug_push.ask(link.call, "FW " + line.strip(), "OK", 3)
            log("FW BEGIN -> %s" % reply)
            if reply != "OK":
                raise OSError("BEGIN refused")
        elif parts[0] == "PART":
            t0 = time.ticks_ms()
            badge_screen.show("TiDAL firmware", "sending from %d KB" % (int(parts[1]) // 1024),
                              foot="USB off meanwhile", force=True)
            end = slug_push.push_firmware_part(link.call, "/fw_part.bin", int(parts[1]), log, chunk=getattr(link, "chunk", slug_push.CHUNK))
            ms = time.ticks_diff(time.ticks_ms(), t0)
            log("part to %d in %d ms" % (end, ms))
        elif parts[0] == "END":
            badge_screen.show("TiDAL firmware", "checking...", force=True)
            reply = link.call("FW END", 60000)   # the read-back check takes a while
            log("FW END -> %s" % reply)
            ok = bool(reply) and reply.startswith("OK")
except Exception as e:
    log("error %r" % e)
    ok = False
finally:
    if link:
        link.close()
    log("done")
badge_screen.show("Part sent" if ok else "Firmware: error", "see /fw_update.log",
                  colour=badge_screen.GREEN if ok else badge_screen.RED, foot="restarting the badge", force=True)
time.sleep_ms(1500)
end_run()
