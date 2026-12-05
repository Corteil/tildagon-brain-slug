# Send the commands in /usb_ask.txt (one a line) to the TiDAL over usbhost; replies go
# to /usb_ask.log. For dev (usbhost firmware) with the TiDAL in J8.
import time
import sys
for _name in ("slug_update", "slug_push"):
    sys.modules.pop(_name, None)   # resume keeps old copies loaded
from slug_update import UsbLink, end_run, feed
import badge_screen
badge_screen.show('Asking the TiDAL', "over J8", foot="badge USB is off meanwhile", force=True)

with open("/usb_ask.log", "w") as out:
    link = None
    try:
        link = UsbLink()
        link.call("PING", 1000)          # the first reply can be slow: let it settle
        link.drain()
        for line in open("/usb_ask.txt"):
            line = line.strip()
            if line:
                out.write("%s -> %s\n" % (line, link.call(line)))
    except Exception as e:
        out.write("error %r\n" % e)
    finally:
        if link:
            link.close()
        out.write("done\n")

end_run()   # after the log is closed: restart if the watchdog ran
