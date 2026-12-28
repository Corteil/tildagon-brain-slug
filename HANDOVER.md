# Hardware bring-up handover

For when both badges are on the bench. Everything here is unverified; the API names in step 2 in particular must be checked against the firmware on your badge.

## Setup

- Tildagon (24/26): the host is the second USB-C port (J8). Keep a normal USB cable on the other port (J7) for the REPL.
- 2022 TiDAL: it is a USB-C plug. Plug it straight into J8 (no cable), or use a C female-to-female adapter. A USB-A to C cable will not help.
- Flash the 2022 badge with `badge2022/responder.py` as `main.py` first (it needs the USB CDC REPL alive, so test it from a PC before it is plugged into the Tildagon).

## Stage 1: no custom firmware (power and attach only)

1. Plug the 2022 badge into J8. Expect a "host attached" event/notification on the Tildagon and the 2022 badge to power on. If not, check the J8 FUSB302 attach and `VBUS_SW` (`ext_pin[2]` pin 4).
2. In the REPL, confirm with the existing Python API: `power_event` host-attach callback, `pd.Host().connected()`, and the power module's 5V control (`mp_power.c` `enable5V`). Measure VBUS at J8 (about 5 V).
3. Expander pins print as `ePin((2, 5))` in the firmware. `USB_SEL` is `ePin((2, 5))`, `VBUS_SW` is `ePin((2, 4))`. Neither is in `modules/tildagon/pins.py`; use `from egpio import ePin; ePin((2, 5))` / `ePin((2, 4))` (both outputs, low at boot: `tildagon_pin.c`).

## Stage 2: mux polarity

1. With a USB scope or just a PC: drive `USB_SEL` high and see if the Tildagon's own USB serial on J7 disappears (it should), then low again (it should come back). That confirms low = J7, high = J8.
2. If inverted, change `USB_SEL_PIN` handling in `tildagon/tildagon_usbhost.c`.

## Stage 3: custom firmware

1. Apply the `usb.c` PHY accessor patch (not written yet) to MicroPython at `e0e9fbb`.
2. Add `usb` and `espressif/usb_host_cdc_acm` to the build, and use `tusb_teardown()` first in `usbhost.start()`.
3. Run `tildagon/tildagon_host_demo.py`; expect `PONG` and `OK 5`.

## Record results here

- Measured VBUS at J8: not metered; J8's FUSB302 reports VBUSOK with the TiDAL attached (dev, 2026-12-05).
- Mux polarity: low = J7 (device port), high = J8 (host port), as inferred (2026-12-05, badge 64e833).
- Does J7 serial drop when the mux is high: yes. `egpio.ePin((2, 5)).on()` for 3 s: the badge left the Pi's USB and came back 3.0 s later on `.off()`.
- Does the 2022 badge enumerate (VID/PID from the 2022 firmware): to the Pi as 16d0:1114 (CDC-ACM + HID); over J8 not yet (needs stage 3).
- Anything that behaved differently from the README:

## Bench log 2026-12-05 (TiDAL only, not yet in J8)

- TiDAL stock firmware (MicroPython 1.18, `afceb56-dirty`): USB id 16d0:1114. Only use `mpremote connect PORT resume ...`: a soft reset drops it off USB until replugged. Talk to it with RTS and DTR set.
- `badge2022/responder.py` started from the Pi: PING -> PONG, ADD 40 2 -> OK 42, about 10 ms a round trip from the Pi. The first line after mpremote got junk in front of it (now dropped: control bytes are ignored).
- App `/apps/brain_slug` revision 1 (scheduler periodic timer, 10 ms): answered two commands, then the badge wedged with no output and no Ctrl-C on the third, every time (3 runs). Needs the reset button. Same `tick()` in a plain loop at the REPL: all commands answered, Ctrl-C fine. `poll(0)` on stdin returns `[]` when empty; `draw()` and `handle()` are fine on their own.
- The scheduler's `set_sleep_enabled()` prints `Light sleep enabled: ...` on the USB serial (the protocol line).
- The launcher runs a terminal menu on the USB serial (`term_menu` from `boot.py`): check it does not read our commands when Brain Slug is launched from the launcher.
- Step log of a revision 1 run: after PING `written` but no `drawn`; the next tick took ADD 2 3 13 ms later; after that reply (51 ms to write) it froze, again in the redraw. So the redraw from a scheduler timer is what breaks.
- Revision 2 (own loop in `on_activate`, Back leaves): no freeze, Ctrl-C works, but replies slowed to ~230 ms (each redraw 40-80 ms held up the next command).
- Revision 3 (redraw only after 250 ms without a command), under the scheduler from the Pi: PING/ADD/ADD x 1/TICKS/BOGUS all right; 200 ADDs 0 bad, median 33.5 ms, p95 37.6, max 42.8 (plain responder: ~10 ms; not looked into yet).
- `machine.reset()` from the REPL brings the TiDAL back at the launcher on USB (only a soft reset drops it).
- The launcher (`app_launcher.main`) with setting `uart_menu_app` on (the default) runs the scheduler and apps in a second thread while the main thread runs `term_menu.UartMenu` on the USB serial, which reads stdin all the time: it would race Brain Slug for the commands. With the setting off, the launcher runs the scheduler on the main thread and there is no serial menu.
- Left on the TiDAL: `/slug_start.py` (starts Brain Slug without the launcher, for tests from the Pi).
- Launched by the real launcher (`badge2022/slug_launch.py`: Launcher as boot.py runs it, then `launch('brain_slug', 'BrainSlug')` as a button press does), with `uart_menu_app` false in the TiDAL's settings.json (Brian's choice; backup of settings.json in ~/Code/tidal_backup_2026-11-28/): all commands right, 200 ADDs 0 bad, median 6.2 ms, max 8.1 ms (`tools/tidal_bench.py`). The launcher prints `list_user_apps took 0.1s` and `Creating app brain_slug.BrainSlug...` first: the Tildagon demo now skips lines that aren't replies.

## J8 attach, 2026-12-05 (badges: dev = 7c4fad, custom firmware + keyboard hexpansion; stock = 64e833, stock firmware)

**Correction: the readings below were taken on 64e833, but the TiDAL was probably plugged into the other badge (7c4fad). They only show an empty J8. Redo the TiDAL test.**

Empty J8 on 64e833:

- Not detected: `pd.Host().connected()` False, `VBUS_SW` (`ePin((2, 4))`) 0.
- `power.Enable5V(True)` by hand closes VBUS_SW (reads 1), still no attach; switched back off afterwards.
- J8's FUSB302 (I2C bus 0, address 0x22), read only: Switches0 0xC0 (both CC pull-ups), Control2 0xA7 (toggle on, source polling): set up as `fusb_setup_host` leaves it. Status1A 0x00 (TOGSS 000: still toggling, no Rd seen on CC1 or CC2). Status0 0x03: VBUSOK 0, even with VBUS_SW closed.
- So J8 sees no 5.1 kohm on either CC pin from the TiDAL plug. Next: J8 with a known USB-C device on a C-to-C cable, and a meter on the TiDAL plug's CC pins to GND.
- Known device: Tufty 2350 on a C-to-C cable in J8 of badge 7c4fad: attached at once. `pd.Host().connected()` True, VBUS_SW 1 (switched on by the firmware's attach handler), J8 FUSB302 Switches0 0xD8 (CC measure selected), Control2 0x04 (toggle stopped), Status0 0x82 (VBUSOK 1). The Tufty's charge LED is lit. J8 detection and 5 V work.
- For comparison, J7's FUSB302 (I2C bus 7, 0x22) on 64e833 with the Pi attached: Switches0 0x07, Control2 0xA5, Status1A 0x28, Status0 0x81, `pd.Device().connected()` True.
- **TiDAL straight into J8 of dev: attached.** `pd.Host().connected()` True, VBUS_SW 1 (firmware attach handler), Switches0 0xE4 (CC1 measured: the TiDAL's Rd is on CC1 this way round), Control2 0x04, Status0 0x82 (VBUSOK 1). USB_SEL stays 0, so dev stays on the Pi. Stage 1 (power and attach) and stage 2 (mux polarity) are done; next is stage 3 (custom firmware).

## Wi-Fi link, 2026-12-05 (stock badge 64e833 + TiDAL, no firmware change on either)

- Brain Slug rev 6: landscape (turned 90 degrees from the TiDAL's rotation, put back on exit), 16x16 font; access point `BrainSlug-4DB1` (password `brainslug`, 192.168.4.1), UDP 5005, as well as USB serial.
- **The TiDAL must cap its Wi-Fi power**: `tidal_helpers.esp_wifi_set_max_tx_power(20)` (5 dBm, setting `wifi_tx_power`), as the firmware's `wifi.connect()` does; above ~8 dBm it upsets the crystal and nothing it sends is heard. Without it the access point reports active but no one sees it. (The Pi's BCM43143 never saw it either way; the badge did.)
- `tildagon/wifi_demo.py` on the stock badge: joined BrainSlug-4DB1; PING/ADD/ADD x 1/TICKS/BOGUS all right; 100 ADDs 0 bad, median 7.6 ms, p95 24.9, max 35.8.
- USB on rev 5 at the same time: 200 ADDs 0 bad, median 5.5 ms.

## usbhost firmware, 2026-12-05 (built, not yet flashed)

- Recipe `builds/2026-v2.2.1-rc1-usbhost` in tildagon-firmware-builds (branch `usbhost`): dev's build plus `patches/0001-usbhost.patch` (module `usbhost`, `drivers/tildagon_usb/tildagon_usbhost.c`, copy in `tildagon/`) and `micropython-patches/usbhost.diff` (`usb_phy_deinit()`, `espressif/usb_host_cdc_acm` ^2.0.0, resolved to 2.4.1; copy in `tildagon/micropython-usbhost.diff`). `build.sh` now applies both folders.
- Built: micropython.bin 0x23a180, 9% of the app partition free (39 KB more than dev's build).
- start(): tud_disconnect, tusb_teardown (frees TinyUSB's interrupt), usb_phy_deinit, mux high, usb_host_install, CDC-ACM driver; a task opens the first serial device (any VID/PID), sets DTR+RTS, reopens after an unplug. stop(): close, uninstall both, free devices, mux low, usb_phy_init, mp_usbd_init (REPL back).
- Build gotchas: a new built-in name (`device`) clashes with the old frozen_content.c / frozen_mpy in a --no-merge rebuild: delete both from build-tildagon/. ESP-IDF 5: include freertos/idf_additions.h for xTaskCreatePinnedToCore. CDC-ACM 2.4.1 has no device-descriptor getter: VID/PID come from new_dev_cb + usb_host_get_device_descriptor.
- Tests to run on dev: `tildagon/usb_startstop.py` (nothing in J8, 3 start/stop rounds, log /usb_startstop.log), then `tildagon/usb_demo.py` with the TiDAL in J8 (log /usb_demo.log).

## usbhost on dev: PROOF OF CONCEPT WORKS (2026-12-05)

- Flashed dev with the usbhost build (bootloader entered through dev's own port first: `flash.sh` without a port takes the first badge it finds). App, partition table, OTA data, bootloader all hash-verified; files on dev kept.
- `tildagon/usb_startstop.py`, J8 empty: 3 rounds, `active True` each time, USB REPL back after every `stop()`. (The Pi kernel warnings seen then were the Pi's brcmfmac Wi-Fi driver, unrelated.)
- `tildagon/usb_demo.py`, TiDAL (Brain Slug rev 6) in dev's J8: opened 0.4 s after start(), device (5840, 4372) = 16d0:1114. PING/ADD/ADD x 1/TICKS/BOGUS right; 100 ADDs 0 bad, median 4.3 / 4.1 / 13.0 ms over three runs (max 7.6 / 7.7 / 13.8). Host stopped and the REPL came back each time.
- The first bytes written after opening are lost (first PING never answered, 2 of 2 runs). The demo now writes a bare newline after connecting and drops any reply: all five commands right after that.
- To look at: why one run's median was 13 ms (TiDAL loop or its Wi-Fi?); a single ~1.2 s call (`ADD x 1`) in run 1 only; the first-bytes loss (DTR timing on the TiDAL side?).

## Updates and pairing (2026-12-05)

- Update the TiDAL's Brain Slug app from the Pi through a badge: `tools/update_tidal.sh [port] [files...]`. Dev (default port): USB in J8, solid (whole app ~47 s). Stock badge: the TiDAL's Wi-Fi, ~14 s when it works, but about half the runs the badge cannot rejoin the TiDAL's network after RELOAD (unresolved).
- Brain Slug commands for this: `PUT`/`DATA`/`END`/`ABORT` (updater.py), `RELOAD`, `RESET`, `WIFI`, `WIFI UP`. DATA blocks are 144 bytes: the TiDAL's USB input holds only ~256 characters.
- After copying files straight onto the TiDAL with mpremote, `machine.reset()` it: `resume` keeps the old app loaded.
- **Pairing (rev 9, off by default, not yet tried on the TiDAL).** Turn on at the TiDAL REPL: `import settings; settings.set("brain_slug_pairing", True); settings.save()`, then RELOAD or relaunch. With it on, Wi-Fi senders must pair first; USB in J8 is always trusted. The TiDAL's ID (e.g. `4DB1`) shows between the USB and WIFI boxes.
  - On the badge: `import brainslug_wifi; brainslug_wifi.Link(pair=True)`. The TiDAL shows `PAIR <badge id>?` / `PRESS JOYSTICK` for 30 s; press the joystick centre. The key is kept on the badge in `/brainslug_pairs.json` and on the TiDAL in `/brain_slug_pairs.json` (outside the app folder, so updates keep it).
  - After that `Link()` (and `update_tidal.sh` on a stock badge) picks the paired TiDAL and says HELLO with the key each time it joins. Hold the joystick 3 s to forget all badges.
  - Wi-Fi password stays `brainslug` for now.
  - PC tests: `tools/test_pairing.py`, `tools/test_updater.py`.


## ESP-NOW (2026-12-05)

Needs the rebuilt TiDAL firmware (~/Code/tidal-firmware branch espnow; on the TiDAL
since 2026-12-05, old firmware still in ota_0). Brain Slug rev 13 answers ESP-NOW on its
access point's channel (setting `brain_slug_channel`, default 1); badge side
`tildagon/brainslug_espnow.py` (radio opened with espnow-bridge's radio.py, copied as
`espnow_radio.py`). Packets `BS kind seq part parts data`: "?" find (broadcast) / "!"
here, "Q" command / "R" reply, split into 244-byte parts; resends keep their seq and get
the TiDAL's saved reply (never run twice). `open_link()` in slug_update.py: auto = USB,
then ESP-NOW, then Wi-Fi; `/slug_link.txt` on the badge forces one (`espnow` may take
the badge off its Wi-Fi network to hunt channels).

Found on the way:
- The IDF 4 backport has RSSI off, so `recvinto()` writes the sender into the first
  buffer, but `espnow.irecv()` passes `[None, ...]`: every irecv() failed. Brain Slug
  passes its own `[bytearray(6), bytearray(250)]`. (Fix in the firmware's espnow.py later.)
- The TiDAL hardly hears 1 Mbit/s (11b): 1 broadcast in 100. The badge sends at 6 Mbit/s
  (rate 0x0B) and the TiDAL replies at 6 Mbit/s: all heard.
- Reads only of packets the radio has counted (stats()[3]), as radio.py does: no more
  "buffer error" restarts.
- dev cannot use USB host and the radio at the same time (J8 stops answering until a reset).
- After dev resets, the Pi's USB link to it sometimes jams: `sudo usbreset 16d0:120e` clears it.

Measured, dev to TiDAL side by side: find 290-370 ms, PING 5.5 ms, upload ~19 KB/s,
download 13-19 KB/s (2 KB READs), full Brain Slug update (90 KB) 9.5 s, back after RELOAD
in 7.4 s. Test: `mpremote resume run tildagon/espnow_test.py` (no USB host: dev stays on
the Pi's USB). PC test: tools/test_espnow.py (fake radio, 10% loss).

Stock badge (64e833), 2026-12-05 night: espnow_test 3/3 clean (PING 5.7 ms, ~15-20 KB/s
up, 8-18 KB/s down). Full updates from it: 1 of 4 clean; the others stalled (END not
answered, or the TiDAL not back after RELOAD) and the TiDAL then ignored ESP-NOW from
both badges for minutes while its radio still counted packets (stats rx rising, peers 0,
commands 0), then recovered. Each time the next J8 replies came out shifted (a backlog of
USB commands answered at once): Brain Slug's loop looks stuck, most likely in
read_frame()'s blocking sys.stdin.read(n) after a cut-short frame from dev over J8 (only
possible with the TiDAL in dev's J8; a stock badge sends nothing on J8). Next: TiDAL on
the Pi's USB (REPL) or in the stock badge's J8 to confirm, then give read_frame a deadline.
Badge side: a receive buffer error restarts the radio and empties its peer list, so
brainslug_espnow re-adds the TiDAL when a send fails; END now waits up to 60 s and its
time is logged (0.2-0.3 s normally).

TiDAL in the stock badge's J8 (2026-12-05, late): espnow_test 2/2 clean; 5 full updates
in a row from the stock badge over ESP-NOW all OK (files 9-10.5 s, back after RELOAD in
~4.5 s). No deaf spells: fits the theory that they came from J8 traffic with dev. Two runs
had one END taking ~25 s (slug.bin, espnow_link.py): the TiDAL's file system stalls
sometimes when closing/renaming; covered by the 60 s END wait (slug_push.END_MS).
Still to do: read_frame() without a blocking sys.stdin.read(n) (1.18 has no way to ask how
much is waiting, so it needs either a firmware helper or a slower poll-per-character path).
