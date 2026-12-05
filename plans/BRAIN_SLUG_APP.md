# Brain Slug app and API: plan (2026-12-05)

Goal: a Tildagon app, **Brain Slug**, that owns the link to a TiDAL (the slug), and a
small Python API so any other Tildagon app can use the slug without knowing whether
it sits in J8 (USB, usbhost firmware) or on Wi-Fi (stock firmware).

## Where we are (rev 9, branch tidal-app)

- TiDAL app answers line commands on USB and UDP: PING, ADD, TICKS, PUT/DATA/END/ABORT,
  RELOAD, RESET, WIFI, optional PAIR/HELLO (off by default, untested on the TiDAL).
- Badge side is scripts only: `tildagon/brainslug_wifi.py`, `slug_push.py`, `slug_update.py`,
  `usb_demo.py`, `usb_ask.py`. Each opens the link itself, blocking, no sharing.
- USB in J8 is solid (median 4.5 ms). Wi-Fi works for transfers (~14 s for the whole app)
  but a badge often can't rejoin the TiDAL's network after a RELOAD: fix before Phase 2.

## Shape

```
 other apps ──► brainslug API (async, one shared client) ──► link: USB | Wi-Fi
                      ▲                                            │
 Brain Slug app ──────┘  (status screen, pairing, TiDAL update)    ▼
                                                     TiDAL: Brain Slug app (services)
```

- **One owner of the link.** A shared client object in the API module: the first app that
  asks opens the link, later apps get the same one; it closes when the last user lets go
  (reference count), or stays open while the Brain Slug app runs in the background.
- **Async.** Calls are `await`able so apps keep drawing; replies are matched by request id.
- **Events** from the TiDAL (its buttons, joystick, link up/down) go out on the badge's
  eventbus as custom event types, so apps subscribe the usual way.

## API sketch (badge side)

```python
from brainslug import api                    # final import path: see Decisions 1

slug = await api.connect(app=self)           # USB if J8 has a TiDAL, else a paired one on Wi-Fi
slug.link                                    # "usb" | "wifi"
slug.id                                      # "4DB1"
await slug.ping()                            # round trip ms
await slug.call("ADD", 2, 3)                 # -> "5"; raises SlugError on ERR
slug.has("screen")                           # capabilities from HELLO

# services (Phase 3)
await slug.screen.text(0, 20, "HELLO", fg=0x07E0)
await slug.screen.fill(0)
await slug.leds.set(0, (0, 255, 0))
value = await slug.imu.read()                # accel / magnetometer
await slug.release()                         # done with it (others may still use it)

# events (Phase 4): eventbus.on("brainslug.button", handler, self)
#   event.button in ("A", "B", "UP", "DOWN", "LEFT", "RIGHT", "CENTRE"), event.pressed
#   "brainslug.link": event.up, event.link
```

## Protocol v2 (TiDAL side)

- Request ids so several apps can share one link: `<id> <CMD> <args>` → `<id> OK ...` / `<id> ERR ...`.
  Lines without an id stay v1, so today's scripts keep working.
- Events, unasked: `! <event> <args>` (USB: on the serial line; Wi-Fi: to the address with
  the newest session).
- `HELLO` (always, not only with pairing) returns protocol version, TiDAL app revision and
  capabilities: `OK v2 rev 10 screen leds imu buttons files`.
- Line limit stays ~200 characters on USB (TiDAL input holds ~256).
- Services as command groups: `SCR TEXT x y fg bg text`, `SCR FILL c`, `SCR BLIT x y w h <b64>`
  (small areas; full frames are too slow on this link), `LED n r g b`, `IMU`, `BTN` (state),
  `EVT ON|OFF` (event stream).
- While an app drives the slug's screen, the TiDAL's own status screen pauses; `SCR OFF`
  (or the app letting go) brings it back.

## Brain Slug app (badge side, the UI)

- **Status:** link (USB/Wi-Fi), TiDAL id, latency, TiDAL app revision, which apps hold the link.
- **Pair** (Wi-Fi): lists BrainSlug-* networks by signal; pick one, press the joystick on the
  TiDAL. Forget a pairing.
- **Update the TiDAL:** the badge app carries the TiDAL app's files; when HELLO reports an
  older revision it offers to update (PUT … + RELOAD, as `slug_update.py` does now).
- **Settings:** preferred link (auto / USB / Wi-Fi), stay connected in the background.
- Runs as a normal app with `background_task` keeping the link while minimised.

## Progress (2026-12-05)

- First version of the badge app in `tildagon_app/` (shared modules are symlinks to
  `tildagon/`): Status, Files (SD card `/sdcard/brainslug` <-> TiDAL, both ways), Firmware
  (`/sdcard/brainslug/firmware/*.bin`: dry run, then real update on a second CONFIRM, then
  RESET), Debug (last commands, reply, ms). Library `tildagon/brainslug_api.py` (`Slug`).
- TiDAL rev 12: LS / GET / READ for downloads, FW commands, LIMITS.
- Blocking calls, long jobs as generators stepped ~30 ms a frame (not asyncio yet).
- PC-tested only (`tools/test_app.py` with a fake TiDAL running the real updater/firmware
  code); not yet on a badge. The SD card avoids splitting firmware into parts.

## Phases

1. **API core**: link classes (USB, Wi-Fi) behind one interface; async client with request
   ids; shared client and reference count; protocol v2 on the TiDAL with v1 fallback;
   PC tests with a fake link (as `tools/test_updater.py`). Port `slug_update.py` onto it.
2. **Badge app**: status, pairing, TiDAL update, settings. Fix the Wi-Fi rejoin problem first.
3. **Services**: screen, LEDs, IMU, buttons on the TiDAL; matching API calls. One service
   at a time, each with a demo.
4. **Events**: button/joystick/link events onto the eventbus.
5. **Example apps**: a small demo app using the API; then a real one, e.g. Ace Commander
   showing its scanner or status on the TiDAL's screen, or using the TiDAL's joystick.
6. **Release**: Tildagon app store (topic `tildagon-app`), TiDAL app inside it; docs for
   app authors (API reference + example).

## Decisions for Brian

1. **How other apps import the API.** Options: (a) the Brain Slug app installs `brainslug.py`
   at the badge root (on `sys.path` as ''), (b) apps import it from the app's folder
   (`apps.<name>.api`; the folder name depends on the store install), (c) each app ships its
   own copy. Not `/lib`: a /lib folder shadows the firmware's frozen `lib` package.
   Recommended: (a), with (c) as the fallback for apps that must work without it.
2. **Which services first** in Phase 3 (screen, buttons/joystick, LEDs, IMU, Wi-Fi offload).
3. **Wi-Fi vs ESP-NOW.** Joining the TiDAL's network takes the badge off its normal Wi-Fi,
   and the rejoin problem is open. ESP-NOW (as the ESP-NOW Link app) avoids both but needs
   the TiDAL reflashed to newer MicroPython (1.18 has no ESP-NOW). Keep Wi-Fi for now?
4. **Pairing**: stays optional, or on by default once it's tested?
5. Should a TiDAL serve **several badges** at once (sessions per badge), or one at a time?
