# First test of the usbhost firmware: start and stop with nothing in J8, three
# times. The badge drops off the PC's USB for ~2 s each time and comes back.
#   mpremote connect PORT resume run usb_startstop.py; then cat /usb_startstop.log
import time, usbhost

LOG = "/usb_startstop.log"
with open(LOG, "w") as f:
    f.write("start\n")
for i in range(3):
    try:
        usbhost.start()
        time.sleep_ms(2000)
        msg = "round %d active %s connected %s" % (i, usbhost.active(), usbhost.connected())
    except Exception as e:
        msg = "round %d error %r" % (i, e)
    finally:
        usbhost.stop()
    with open(LOG, "a") as f:
        f.write(msg + "\n")
    time.sleep_ms(3000)
with open(LOG, "a") as f:
    f.write("done\n")
