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
from slug_update import UsbLink, end_run, feed
import slug_push

LOG = "/fw_update.log"


def log(msg):
    with open(LOG, "a") as f:
        f.write("%d %s\n" % (time.ticks_ms(), msg))


with open(LOG, "w") as f:
    f.write("")
link = None
try:
    link = UsbLink()
    log("USB link, frame %d, chunk %d" % (link.max_frame, link.chunk))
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
            end = slug_push.push_firmware_part(link.call, "/fw_part.bin", int(parts[1]), log, chunk=link.chunk)
            ms = time.ticks_diff(time.ticks_ms(), t0)
            log("part to %d in %d ms" % (end, ms))
        elif parts[0] == "END":
            reply = link.call("FW END", 60000)   # the read-back check takes a while
            log("FW END -> %s" % reply)
except Exception as e:
    log("error %r" % e)
finally:
    if link:
        link.close()
    log("done")
end_run()
