# brain-slug plan (2026-12-05)

Goal: a 2022 TiDAL badge plugged into the Tildagon's host port (J8) works as a second processor that the Tildagon talks to from MicroPython.

What exists today (all untested): findings in README.md, bring-up steps in HANDOVER.md, a draft C module `tildagon/tildagon_usbhost.c`, a TiDAL responder `badge2022/responder.py` and a Tildagon demo `tildagon/tildagon_host_demo.py`.

Checked again today against the local firmware tree (`tildagon-firmware-builds/work/2026-v2.2.1-rc1-mirror`):
- `power.Enable5V()` and `power_event.set_host_attach_cb()` exist, so stage 1 needs no new firmware.
- `micropython/ports/esp32/usb.c` holds `phy_hdl` as `static` and already calls `usb_del_phy()` in one place, so the accessor patch is small.
- TinyUSB is a managed component (`managed_components/espressif__tinyusb`), so `tusb_teardown()` can be checked there before writing any C.

## Phase 0: decide what the slug is for (no hardware)

The plan depends on the job the second processor does. Options to pick from:
- a. Proof of concept only (PING / ADD round trip).
- b. Offload work for an app (e.g. Ace Commander maths, audio decoding, a second screen).
- c. Extra I/O (the TiDAL's screen, buttons, IMU as a controller or display).

Line-rate needs come from this choice: a few lines a second is fine over anything; frames or audio need real USB throughput.

Decision (Brian, 2026-12-05): a. proof of concept first. Done when PING / ADD round-trips over J8; b/c come later.

## Phase 1: bench checks, stock firmware (badge needed, ask first)

Follow HANDOVER.md stages 1 and 2. Results go into HANDOVER.md "Record results here".
1. Flash `responder.py` onto the TiDAL as `main.py`; test PING / ADD from the Pi over its USB serial. Note its VID:PID and whether it enumerates as TinyUSB CDC or USB-Serial-JTAG (both are CDC-ACM to a host).
2. Plug the TiDAL into J8: host-attach event, TiDAL powers on, VBUS about 5 V.
3. Find the Python name for `ePin((2, 5))` (USB_SEL) and `ePin((2, 4))` (VBUS_SW).
4. Mux polarity: drive USB_SEL high, J7 serial should drop; low, it comes back.

Exit: power works and mux polarity is known. If power or the mux fail, stop and rethink before any C.

## Phase 2: debug path off USB

While the mux points at J8, the Tildagon loses its REPL on J7. Before custom firmware, pick how to see output:
- write a log file and read it after `stop()` (simplest), or
- show status on the badge screen, or
- WebREPL over Wi-Fi.

Add a watchdog to the test script: `stop()` after N seconds whatever happens, so the badge always comes back to J7.

## Phase 3: firmware (Docker build, new recipe)

Add a recipe `builds/brain-slug/` in tildagon-firmware-builds rather than building ad hoc.
1. Patch `usb.c`: expose the PHY handle (or add `usb_phy_release()` / `usb_phy_restore()`).
2. Check `tusb_teardown()` in the pinned TinyUSB; confirm it frees the DWC2 interrupt.
3. Add `usb` and `espressif/usb_host_cdc_acm` to the build; check they match ESP-IDF v5.5.1.
4. Fix the draft module: open the CDC device from a task (not from `new_dev_cb`), tear down TinyUSB before `usb_host_install()`, and in `stop()` reinstall the device PHY and call `mp_usbd_init()`.
5. Build only first (does it compile and link), then flash.

Exit: `usbhost.start()` / `stop()` round trip with nothing plugged in, and J7 REPL comes back after `stop()`.

## Phase 4: first link

Run `tildagon_host_demo.py` with the TiDAL in J8. Expect `PONG` and `OK 5`. Then measure round-trip time and bytes/s, and plug/unplug while running.

## Phase 5: make it useful

Depending on Phase 0: a small framed protocol (length + type + CRC, like the Ace player-id envelope), a Python wrapper (`brainslug.call()`), and one real demo. Tidy the repo, README status, tag v0.1.0.

## Fallback if USB host turns out too hard

Keep J8 for power only and send the data over ESP-NOW (both badges are ESP32-S3; ESP-NOW Link already does this). No custom firmware on the Tildagon, at the cost of radio latency. Decide at the end of Phase 3 if teardown/restart of TinyUSB will not behave.

## Risks

- TinyUSB teardown and restart may leave the controller in a bad state: a reset may be the only way back to J7.
- The MT9700 limits J8 to 1.5 A; the TiDAL with backlight and Wi-Fi should be well inside this (measure in Phase 1).
- Mux polarity is still inferred from the schematic.
