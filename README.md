# Brain Slug

Put your old EMF 2022 TiDAL badge back to work, as a second processor for your EMF Tildagon. Brain Slug links the two by
radio, copies files between them, updates the TiDAL's firmware, and lets other apps share their work with it.

![Brain Slug on the Tildagon: the title, Status and Files pages; and on the TiDAL](docs/screens.png)

*Drawn on a computer from the apps' own code. The letters look a little different on the badges.*

**Status:** it works on the badges it was made with: two Tildagons and one TiDAL. It has had no release, and isn't in
the app store.

## What you need

- **A Tildagon** (EMF 2024 or 2026 badge), with its ordinary firmware. It was tried with v2.2.1-rc1.
- **A TiDAL** (EMF 2022 badge) with a **charged battery**.
- **A computer** with [mpremote](https://docs.micropython.org/en/latest/reference/mpremote.html), to install the apps.
- **An SD card hexpansion** and a card, for copying files and updating firmware. The rest works without one.

The badges can talk in two ways, and Brain Slug tries them in this order:

| Link | Needs |
|---|---|
| **ESP-NOW**, quick to connect | [firmware made for Brain Slug](https://github.com/Corteil/TiDAL-Firmware/releases/tag/brainslug-espnow-2) on the TiDAL |
| **Wi-Fi**, from the TiDAL's own network | nothing more: works with the TiDAL's ordinary firmware |

Start with Wi-Fi: it is the less steady of the two, so if it doesn't connect the first time, try again. The firmware with
ESP-NOW is a test version, not an official one from EMF, and has only been tried with Brain Slug.
[Its guide](https://github.com/Corteil/TiDAL-Firmware/blob/espnow/BRAIN_SLUG.md) says how to install it and go back.

## Install

There is an app for each badge. Get this repository first:

```
git clone https://github.com/Corteil/tildagon-brain-slug
cd tildagon-brain-slug
```

`mpremote devs` lists what is plugged in. Put your badge's port in place of `PORT` below.

### On the TiDAL

Always write `resume` with the TiDAL: without it, the badge disappears from USB until you unplug it.
If a folder is there already, `mkdir` says so; carry on.

```
mpremote connect PORT resume fs mkdir :/apps
mpremote connect PORT resume fs mkdir :/apps/brain_slug
mpremote connect PORT resume fs cp badge2022/brain_slug/*.py badge2022/brain_slug/metadata.json badge2022/brain_slug/slug.bin :/apps/brain_slug/
mpremote connect PORT resume exec "import machine; machine.reset()"
```

### On the Tildagon

```
mpremote connect PORT fs mkdir :/apps/brain_slug
mpremote connect PORT fs cp tildagon_app/*.py tildagon_app/metadata.json tildagon_app/tildagon.toml tildagon_app/slug_title.jpg :/apps/brain_slug/
mpremote connect PORT reset
```

On Windows, some files in `tildagon_app` may arrive as links that Windows can't follow. Copy the files of the same names
from the `tildagon` folder over them first.

## Use it

1. Open **Brain Slug** on the TiDAL. It only answers while it is on the screen.
2. Open **Brain Slug** on the Tildagon and press **C** to connect. Press **C** again to go on to the Status page.

| Tildagon | Does |
|---|---|
| Left, right | change page |
| Up, down | pick a line |
| C | choose |
| F | stop a copy, or leave the app |

To connect, your Tildagon may have to leave the Wi-Fi network it is on.

### Status

Shows how the badges are linked and what the TiDAL is running.

- **Connect** or **Refresh**
- **Link**: AUTO is right for nearly everyone. You can also pick ESP-NOW, WI-FI or USB DEBUG, which is for developers.
- **SD card**, when more than one is in: which to use
- **Exit**: closes the link and the app

### Files

Lists what is in the card's `brainslug` folder, marked **SD**, and in Brain Slug's own folder on the TiDAL, marked
**TiDAL**. Pick a file and press **C** to copy it to the other side. The bottom of the screen says which way it will go.

- A new card gets its `brainslug` folder the first time you copy something to it.
- **Take care:** a file of the same name on the other side is replaced without asking. The TiDAL's list includes the
  Brain Slug app itself, so copying over one of its files changes the app.

### Firmware

Puts new firmware on the TiDAL without a cable.

1. Copy the TiDAL firmware's `micropython.bin` to `brainslug/firmware` on the SD card.
2. Pick it and press **C**. This is a practice run, called a dry run on the screen: everything is sent and checked, but nothing is written.
3. Press **C** again to write it.
4. When it is done, choose **RESET the TiDAL** to start it.

The new firmware goes beside the old one, and is only used if it arrived complete. If it can't start, the TiDAL goes
back to the old one at the next reset. Use only firmware made for the TiDAL, and make sure its battery is charged.

### Debug

The last commands sent, with the answers and how long they took. **C** sends another.

### Settings on the TiDAL

Press **A** on the TiDAL. The joystick moves and changes; **A** closes it.

- **AUTO START**: open Brain Slug when the TiDAL is switched on. Hold A while switching on to skip it once.
- **PROTECT ESPN** and **PROTECT WIFI**: only answer badges you have paired. Both are off to begin with.
- **FORGET PAIRS**: forget every paired badge.

**Switch protection on at an event.** Without it, any badge running Brain Slug can change the files on your TiDAL, and
its Wi-Fi password is the same on every one: `brainslug`.

To pair, connect from the Tildagon. When it says "press the joystick on the TiDAL to pair", do that within 30 seconds.

## If something goes wrong

| What you see | What to do |
|---|---|
| The TiDAL keeps restarting, or "the TiDAL stopped answering" | Charge it. A nearly flat battery does both. |
| "no Brain Slug TiDAL heard", "no BrainSlug-* network found" | Is Brain Slug open on the TiDAL, and is it close by? Then try again. |
| "could not join BrainSlug-..." | Try again. If it goes on, restart Brain Slug on the TiDAL. |
| "nobody pressed the joystick" | Connect again, and press the TiDAL's joystick when asked. |
| "has forgotten this badge: pair again" | The TiDAL's pairs were cleared. Connect again and pair. |
| "this card is new" | Not a fault. Copy a file from the TiDAL to it. |
| "no .bin files in brainslug/firmware" | Put the firmware in that folder on the card in use. |
| The TiDAL won't get past Brain Slug at the start | Hold A while switching it on, then switch AUTO START off. |
| The Tildagon isn't back on its own Wi-Fi afterwards | Restart it. |

## Two apps that share their work

Both use the TiDAL if it is there, or the Tildagon alone. Install them like the Tildagon app above.

- **Brain Slug Fractal** (`fractal_app`, to `/apps/brain_slug_fractal`) draws the Mandelbrot set and others. The badge
  works down from the top while the TiDAL works up from the bottom. Deep zooms took about 40% less time with both.
- **Brain Slug Rock Field** (`rockfield_app`, to `/apps/brain_slug_rockfield`) flies through tumbling rocks. It needs
  changed firmware on the Tildagon, and says so if yours can't run it.

## For developers

To use the TiDAL in your own app, copy these from `tildagon` into it: `brainslug_api.py`, `brainslug_espnow.py`,
`brainslug_wifi.py`, `espnow_radio.py`, `slug_push.py` and `slug_update.py`. Then:

```python
from .brainslug_api import Slug

slug = Slug()
slug.connect()                          # raises OSError if there is no TiDAL
slug.call("ADD 2 3")                    # "OK 5"
for done, total in slug.install("/apps/my_app/work.py", "work"):
    pass                                # sends your script, if it has changed
slug.run("work", "INFO")                # runs it on the TiDAL
job = slug.post("RUN work 1 2")         # or don't wait: job.poll() gives the reply, or None
slug.close()
```

`fractal_app` is an example to follow. The TiDAL runs MicroPython 1.18, so newer features aren't there.

| Where | What |
|---|---|
| `tildagon_app` | the Tildagon app |
| `badge2022/brain_slug` | the TiDAL app |
| `tildagon` | the link and the library, shared by the apps, and test scripts for the badge |
| `tools` | tests, pictures of the screens, and updating a TiDAL from a computer |
| [HANDOVER.md](HANDOVER.md) | what was measured on the badges |
| [PLAN.md](PLAN.md), [plans](plans/BRAIN_SLUG_APP.md) | the plans it was built from |
| [docs/USB_NOTES.md](docs/USB_NOTES.md) | the first notes, on linking the badges by USB |

The tests need only Python on a computer: run each `tools/test_*.py`. `python3 tools/preview_app.py FOLDER` draws every
page of the Tildagon app, and says if any text touches or runs off the screen. It needs Pillow.

## Thanks

To EMF and the teams behind the [TiDAL](https://github.com/emfcamp/TiDAL-Firmware) and
[Tildagon](https://github.com/emfcamp/badge-2024-software) badges and their firmware.

## Licence

MIT: see [LICENSE](LICENSE).
