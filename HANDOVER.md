# Hardware bring-up handover

For when both badges are on the bench. Everything here is unverified; the API names in step 2 in particular must be checked against the firmware on your badge.

## Setup

- Tildagon (24/26): the host is the second USB-C port (J8). Keep a normal USB cable on the other port (J7) for the REPL.
- 2022 TiDAL: it is a USB-C plug. Plug it straight into J8 (no cable), or use a C female-to-female adapter. A USB-A to C cable will not help.
- Flash the 2022 badge with `badge2022/responder.py` as `main.py` first (it needs the USB CDC REPL alive, so test it from a PC before it is plugged into the Tildagon).

## Stage 1: no custom firmware (power and attach only)

1. Plug the 2022 badge into J8. Expect a "host attached" event/notification on the Tildagon and the 2022 badge to power on. If not, check the J8 FUSB302 attach and `VBUS_SW` (`ext_pin[2]` pin 4).
2. In the REPL, confirm with the existing Python API: `power_event` host-attach callback, `pd.Host().connected()`, and the power module's 5V control (`mp_power.c` `enable5V`). Measure VBUS at J8 (about 5 V).
3. Expander pins print as `ePin((2, 5))` in the firmware. `USB_SEL` is `ePin((2, 5))`, `VBUS_SW` is `ePin((2, 4))`. Find the Python wrapper in `modules/tildagon/pins.py` and note the working name here.

## Stage 2: mux polarity

1. With a USB scope or just a PC: drive `USB_SEL` high and see if the Tildagon's own USB serial on J7 disappears (it should), then low again (it should come back). That confirms low = J7, high = J8.
2. If inverted, change `USB_SEL_PIN` handling in `tildagon/tildagon_usbhost.c`.

## Stage 3: custom firmware

1. Apply the `usb.c` PHY accessor patch (not written yet) to MicroPython at `e0e9fbb`.
2. Add `usb` and `espressif/usb_host_cdc_acm` to the build, and use `tusb_teardown()` first in `usbhost.start()`.
3. Run `tildagon/tildagon_host_demo.py`; expect `PONG` and `OK 5`.

## Record results here

- Measured VBUS at J8:
- Mux polarity:
- Does J7 serial drop when the mux is high:
- Does the 2022 badge enumerate (VID/PID from the 2022 firmware):
- Anything that behaved differently from the README:

## Bench log 2026-12-05 (TiDAL only, not yet in J8)

- TiDAL stock firmware (MicroPython 1.18, `afceb56-dirty`): USB id 16d0:1114. Only use `mpremote connect PORT resume ...`: a soft reset drops it off USB until replugged. Talk to it with RTS and DTR set.
- `badge2022/responder.py` started from the Pi: PING -> PONG, ADD 40 2 -> OK 42, about 10 ms a round trip from the Pi. The first line after mpremote got junk in front of it (now dropped: control bytes are ignored).
- App `/apps/brain_slug` revision 1 (scheduler periodic timer, 10 ms): answered two commands, then the badge wedged with no output and no Ctrl-C on the third, every time (3 runs). Needs the reset button. Same `tick()` in a plain loop at the REPL: all commands answered, Ctrl-C fine. `poll(0)` on stdin returns `[]` when empty; `draw()` and `handle()` are fine on their own.
- The scheduler's `set_sleep_enabled()` prints `Light sleep enabled: ...` on the USB serial (the protocol line).
- The launcher runs a terminal menu on the USB serial (`term_menu` from `boot.py`): check it does not read our commands when Brain Slug is launched from the launcher.
- Revision 2 (own loop in `on_activate`, Back leaves) written, not yet on the badge.
- Left on the TiDAL: `/slug_dbg.py` (debug starter) and `/slug.log` (step log of the third wedged run, read it after the reset).
