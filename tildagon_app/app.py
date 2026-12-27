"""Brain Slug: use a 2022 TiDAL badge as a second processor for the Tildagon.

A title screen, then four screens (in the order Status, Files, Firmware, Debug, then
the title again); LEFT/RIGHT switch between them, UP/DOWN pick a
line, CONFIRM acts, CANCEL stops a job or sends the app to the background; Exit
(Status screen) quits.
  Title     the brain slug, BRAIN SLUG along the top edge; CONFIRM connects (the line at
            the bottom then says connected), CONFIRM again goes on to Status
  Status    link, TiDAL id, ping, frame size, ESP-NOW, firmware slots; lines "Connect /
            refresh", "Link" (AUTO = ESP-NOW then Wi-Fi; ESP-NOW; WI-FI; USB DEBUG = J8 with
            the usbhost firmware) and "Exit" (closes the link and quits the app)
  Files     SD card (its brainslug folder) and the TiDAL's Brain Slug folder; CONFIRM copies
            the picked file the other way, with a progress bar
  Firmware  .bin files in brainslug/firmware on the SD card: dry run, then update (asks twice),
            then restart the TiDAL
  Debug     the last commands with reply and time; CONFIRM sends PING

The link is ESP-NOW (a TiDAL with the rebuilt firmware), else the TiDAL's Wi-Fi
(BrainSlug-XXXX). USB in J8 (usbhost firmware; the badge leaves the computer's USB
while connected) is for debugging, only when picked on the Status screen.

License: MIT
"""
import os, time, math
import app

from events.input import Buttons, BUTTON_TYPES

from .brainslug_api import Slug

SD = "/brainslug"            # on the SD card
FW_DIR = SD + "/firmware"
SCREENS = ("Status", "Files", "Firmware", "Debug", "Title")   # Status first; opens on Title
HERE = __file__.rsplit("/", 1)[0]
TITLE_IMAGE = HERE + "/slug_title.jpg"       # tools/make_title_image.py
TITLE_SIZE = 150
LINKS = (("auto", "AUTO"), ("espnow", "ESP-NOW"), ("wifi", "WI-FI"), ("usb", "USB DEBUG"))
STEP_MS = 30                     # work done per frame on a long job
GREEN = (0.2, 0.95, 0.4)
TEXT = (1, 1, 1)
MUTED = (0.6, 0.6, 0.66)
DIM = (0.18, 0.18, 0.24)
BAD = (1.0, 0.35, 0.3)
WARN = (1.0, 0.75, 0.15)


def fit(s, y, size, x=0, align="c"):
    """Shorten s so it stays inside the round screen at height y (radius 120, 4 px spare).
    Text width is about 0.55 x font size a character."""
    s = str(s)
    h = abs(y) + size * 0.5
    if h >= 116:
        return ""
    half = (116 * 116 - h * h) ** 0.5
    width = 2 * half if align == "c" else half - x
    room = int(width / (size * 0.55))
    return s if len(s) <= room else s[:max(room - 2, 1)] + ".."


def clear_background(ctx):
    """Pure black on every screen, as the title picture's background (a JPEG has no
    see-through parts; the firmware's own clear_background() uses the front board's
    theme colour)."""
    ctx.rgb(0, 0, 0).rectangle(-120, -120, 240, 240).fill()


def sd_cards():
    """Where the SD cards are mounted, by any driver: /sdcard, /sdcard_1, /sdcard_6_2 ..."""
    try:
        import vfs
        return sorted(m[1] for m in vfs.mount() if m[1].startswith("/sdcard"))
    except (ImportError, OSError):
        return []


def sd_folder(tail):
    """`tail` on the first card that has it, else on the first card; None with no card."""
    cards = sd_cards()
    for card in cards:
        try:
            os.listdir(card + tail)
            return card + tail
        except OSError:
            pass
    return cards[0] + tail if cards else None


def sd_files(folder):
    try:
        return sorted(n for n in os.listdir(folder) if not os.stat(folder + "/" + n)[0] & 0x4000)
    except OSError:
        return None              # no card, or no folder


class BrainSlugApp(app.App):
    def __init__(self):
        super().__init__()
        self.buttons = Buttons(self)
        self.slug = Slug()
        self.screen = SCREENS.index("Title")
        self.sel = 0
        self.status = {}
        self.message, self.message_rgb = "CONFIRM: connect", MUTED
        self.job = None          # generator of (done, total)
        self.job_name = ""
        self.job_done = self.job_total = 0
        self.job_after = None    # called with True/False when the job ends
        self.files = []          # Files screen: (side, name, size) side "SD" or "TiDAL"
        self.firmwares = []
        self.sd = self.fw_dir = None    # their folders on the SD card, None with no card
        self.armed = None        # Firmware: the .bin whose real update was asked for once
        self.connecting = 0      # frames to wait (so "connecting..." is drawn) before connecting
        self.pair_next = False   # the TiDAL wants pairing: the next connect pairs

    # --- helpers ---

    def say(self, msg, rgb=MUTED):
        self.message, self.message_rgb = msg, rgb

    def attempt(self, fn):
        try:
            fn()
        except Exception as e:
            self.say(str(e) or repr(e), BAD)

    def start(self, name, steps, after=None):
        self.job, self.job_name, self.job_after = steps, name, after
        self.job_done = self.job_total = 0
        self.say(name + "...", WARN)

    def connect(self):
        pair, self.pair_next = self.pair_next, False
        self.say("connecting...", WARN)
        try:
            kind = self.slug.connect(pair=pair)
        except OSError as e:
            if pair or "pair" not in str(e):
                raise
            # A protected TiDAL: ask its owner, then connect again pairing (the
            # message is drawn first; pairing waits up to 30 s for the press)
            self.say("press the joystick on the TiDAL to pair", WARN)
            self.pair_next = True
            self.connecting = 2
            return
        self.status = self.slug.limits
        self.say("connected over " + kind, GREEN)

    def refresh_files(self):
        self.files = []
        self.sd = sd_folder(SD)
        local = sd_files(self.sd) if self.sd else None
        for name in local or []:
            self.files.append(("SD", name, os.stat(self.sd + "/" + name)[6]))
        if self.slug.connected:
            for name, size in self.slug.ls():
                if size is not None:
                    self.files.append(("TiDAL", name, size))
        if local is None:
            self.say("no SD card folder " + self.sd if self.sd else "no SD card", WARN)
        self.sel = min(self.sel, max(0, len(self.files) - 1))

    def refresh_firmwares(self):
        self.fw_dir = sd_folder(FW_DIR)
        self.firmwares = (sd_files(self.fw_dir) if self.fw_dir else None) or []
        self.firmwares = [n for n in self.firmwares if n.endswith(".bin")]
        if not self.firmwares:
            self.say("put .bin files in " + self.fw_dir if self.fw_dir else "no SD card", WARN)
        self.sel = min(self.sel, max(0, len(self.firmwares) - 1))

    def lines(self):
        """Number of selectable lines on the current screen."""
        name = SCREENS[self.screen]
        if name == "Status":
            return 3                                   # Connect / refresh, Link, Exit
        if name == "Files":
            return len(self.files)
        if name == "Firmware":
            return len(self.firmwares) + (1 if self.slug.connected else 0)   # + RESET line
        return 0

    # --- actions ---

    def act(self):
        name = SCREENS[self.screen]
        if name == "Title":
            if self.slug.connected:
                self.screen = SCREENS.index("Status")
                self.sel = 0
            else:
                self.say("connecting...", WARN)
                self.connecting = 2      # draw it first: connecting blocks for a moment
            return
        if name == "Status" and self.sel == 1:
            self.next_link()
            return
        if name == "Status" and self.sel == 2:
            self.exit()
            return
        if name == "Status" or not self.slug.connected:
            self.attempt(self.connect)
            if self.slug.connected and name == "Files":
                self.attempt(self.refresh_files)
            return
        if name == "Files" and self.files:
            side, fname, _ = self.files[self.sel]
            if side == "SD":
                steps = self.slug.upload(self.sd + "/" + fname, fname)
                self.start("upload " + fname, steps, lambda ok: self.attempt(self.refresh_files))
            else:
                self.sd = sd_folder(SD)
                if not self.sd:
                    self.say("no SD card", WARN)
                    return
                try:
                    os.mkdir(self.sd)
                except OSError:
                    pass
                steps = self.slug.download(fname, self.sd + "/" + fname)
                self.start("download " + fname, steps, lambda ok: self.attempt(self.refresh_files))
        elif name == "Firmware":
            if self.sel == len(self.firmwares):          # the RESET line
                self.attempt(lambda: self.say("RESET -> %s" % self.slug.reset(), GREEN))
                self.slug.close()
                return
            if not self.firmwares:
                return
            fname = self.firmwares[self.sel]
            path = self.fw_dir + "/" + fname
            if self.armed == fname:
                self.armed = None
                self.start("update " + fname, self.slug.firmware(path, dry=False),
                           lambda ok: ok and self.say("done: pick RESET to boot it", GREEN))
            else:
                # first CONFIRM: a dry run; it arms the real update for the next CONFIRM
                self.start("dry run " + fname, self.slug.firmware(path, dry=True),
                           lambda ok: ok and self.arm(fname))
        elif name == "Debug":
            self.attempt(lambda: self.say("PING -> %s" % self.slug.call("PING"), GREEN))

    def next_link(self):
        """Pick the next link; it is used from the next Connect."""
        kinds = [k for k, _ in LINKS]
        self.slug.close()
        self.slug.prefer = kinds[(kinds.index(self.slug.prefer) + 1) % len(kinds)]
        self.status = {}
        self.say("link: %s - CONFIRM Connect" % dict(LINKS)[self.slug.prefer], MUTED)

    def exit(self):
        """Close the link (USB host off: the badge's USB comes back) and quit the app."""
        self.slug.close()
        self.terminate()

    def arm(self, fname):
        self.armed = fname
        self.say("dry run OK. CONFIRM again to write it", WARN)

    # --- app loop ---

    def update(self, delta):
        b = self.buttons
        if self.connecting:
            self.connecting -= 1
            if not self.connecting:
                self.attempt(self.connect)
            return
        if self.job is not None:
            if b.pressed(BUTTON_TYPES["CANCEL"]):
                b.clear()
                self.job.close()
                self.job = None
                self.say("stopped", WARN)
                return
            end = time.ticks_add(time.ticks_ms(), STEP_MS)
            try:
                while time.ticks_diff(end, time.ticks_ms()) > 0:
                    self.job_done, self.job_total = next(self.job)
            except StopIteration:
                self.job = None
                self.say(self.job_name + ": OK", GREEN)
                if self.job_after:
                    self.job_after(True)
            except Exception as e:
                self.job = None
                self.say(self.job_name + ": " + (str(e) or repr(e)), BAD)
                if self.job_after:
                    self.job_after(False)
            return
        # pressed() reports a press only once (latched), so read each button once
        right = b.pressed(BUTTON_TYPES["RIGHT"])
        left = not right and b.pressed(BUTTON_TYPES["LEFT"])
        if right or left:
            step = 1 if right else -1
            b.clear()
            self.screen = (self.screen + step) % len(SCREENS)
            self.sel = 0
            self.armed = None
            name = SCREENS[self.screen]
            if name == "Files":
                self.attempt(self.refresh_files)
            elif name == "Firmware":
                self.attempt(self.refresh_firmwares)
        elif b.pressed(BUTTON_TYPES["DOWN"]):
            b.clear()
            if self.lines():
                self.sel = (self.sel + 1) % self.lines()
                self.armed = None
        elif b.pressed(BUTTON_TYPES["UP"]):
            b.clear()
            if self.lines():
                self.sel = (self.sel - 1) % self.lines()
                self.armed = None
        elif b.pressed(BUTTON_TYPES["CONFIRM"]):
            b.clear()
            self.act()
        elif b.pressed(BUTTON_TYPES["CANCEL"]):
            b.clear()
            self.minimise()

    def text(self, ctx, s, x, y, rgb=TEXT, size=16, align="c"):
        ctx.font_size = size
        ctx.text_align = ctx.LEFT if align == "l" else ctx.CENTER
        ctx.text_baseline = ctx.MIDDLE
        ctx.rgb(*rgb).move_to(x, y).text(fit(s, y, size, x, align))

    def draw(self, ctx):
        clear_background(ctx)
        name = SCREENS[self.screen]
        if name == "Title":
            self.draw_title(ctx)
            return
        # along the top edge, as BRAIN SLUG on the title screen: room for < FIRMWARE >
        self.arc_text(ctx, "< " + name.upper() + " >", GREEN, r=100, size=18, top=True)
        link = self.slug.kind.upper() if self.slug.connected else "NOT CONNECTED"
        self.text(ctx, link, 0, -72, GREEN if self.slug.connected else MUTED, 13)
        getattr(self, "draw_" + name.lower())(ctx)
        if self.job is not None:
            frac = self.job_done / self.job_total if self.job_total else 0
            ctx.rgb(*DIM).rectangle(-80, 60, 160, 10).fill()
            ctx.rgb(*GREEN).rectangle(-80, 60, 160 * frac, 10).fill()
            self.text(ctx, "%d / %d" % (self.job_done, self.job_total), 0, 46, MUTED, 13)
        self.arc_text(ctx, self.message, self.message_rgb)

    def arc_text(self, ctx, s, rgb, r=106, size=13, max_deg=70, min_size=10, top=False):
        """s along the bottom edge of the round screen, centred, upright to a reader
        below; one character at a time, each turned to follow the circle. A long message
        runs up to max_deg either side, in smaller text down to min_size; only past
        that is it cut with "..". top: along the top edge instead, read from above."""
        ctx.text_align = ctx.CENTER
        ctx.text_baseline = ctx.MIDDLE

        def width(c):
            try:
                w = ctx.text_width(c)
                if isinstance(w, (int, float)):
                    return w
            except Exception:
                pass
            return ctx.font_size * 0.55

        room = r * math.radians(2 * max_deg)
        s = str(s)
        ctx.font_size = size
        widths = [width(c) for c in s]
        if sum(widths) > room:
            size = max(min_size, int(size * room / sum(widths)))
            ctx.font_size = size
            widths = [width(c) for c in s]
        if sum(widths) > room:
            dots = 2 * width(".")
            while s and sum(widths) + dots > room:
                s, widths = s[:-1], widths[:-1]
            s, widths = s + "..", widths + [width(".")] * 2
        # rotate(+a) turns clockwise (y points down): at the bottom that moves a character
        # left, at the top right; so the text starts at +half (bottom) or -half (top)
        step = -1 if top else 1
        angle = step * sum(widths) / 2 / r
        ctx.rgb(*rgb)
        for c, w in zip(s, widths):
            a = angle - step * w / 2 / r
            ctx.save()
            ctx.rotate(a)
            ctx.move_to(0, -r if top else r).text(c)
            ctx.restore()
            angle -= step * w / r

    def draw_title(self, ctx):
        try:
            ctx.image(TITLE_IMAGE, -TITLE_SIZE // 2, -TITLE_SIZE // 2 - 4, TITLE_SIZE, TITLE_SIZE)
        except Exception:
            pass                         # no picture: the words still show
        self.arc_text(ctx, "BRAIN SLUG", GREEN, r=100, size=22, top=True)
        if self.slug.connected:
            self.arc_text(ctx, "connected", GREEN)
        elif self.connecting or self.message_rgb in (BAD, WARN):
            self.arc_text(ctx, self.message, self.message_rgb)
        else:
            self.arc_text(ctx, "CONFIRM to connect", MUTED)

    def draw_list(self, ctx, rows, top=-48):
        """rows: strings; the selected one is highlighted; scrolls to keep it on screen."""
        first = max(0, self.sel - 3)
        for i, row in enumerate(rows[first:first + 6]):
            y = top + 17 * i
            self.text(ctx, row, -92, y, TEXT if first + i == self.sel else MUTED, 14, "l")

    def draw_status(self, ctx):
        s = self.status
        rows = []
        if s:
            rows.append("TiDAL %s" % s.get("essid", "?")[-4:])
            rows.append("ping %s ms" % s.get("ping_ms", "-"))
            rows.append("frame %s  espnow %s" % (s.get("frame", "-"), "yes" if s.get("espnow") else "no"))
            rows.append("firmware %s" % s.get("running", "?"))     # the spare is the other slot
            rows.append("Wi-Fi %s, %s joined" % ("up" if s.get("ap") else "down", s.get("stations", 0)))
            if s.get("channel"):
                rows.append("ESP-NOW channel %d" % s["channel"])
        for i, row in enumerate(rows):
            self.text(ctx, row, -92, -56 + 14 * i, TEXT, 13, "l")
        labels = ("Refresh" if self.slug.connected else "Connect",
                  "Link: " + dict(LINKS)[self.slug.prefer], "Exit")
        for i, label in enumerate(labels):
            y = 42 + 16 * i                         # picked: white; the others grey
            self.text(ctx, label, 0, y, TEXT if self.sel == i else MUTED, 15)

    def draw_files(self, ctx):
        rows = ["%s %s %d" % ("->" if side == "SD" else "<-", name, size) for side, name, size in self.files]
        if not rows:
            self.text(ctx, "no files", 0, -20, MUTED, 14)
        self.draw_list(ctx, rows)

    def draw_firmware(self, ctx):
        rows = [("* " if n == self.armed else "") + n for n in self.firmwares]
        if self.slug.connected:
            rows.append("RESET the TiDAL")
        self.draw_list(ctx, rows)

    def draw_debug(self, ctx):
        slug = self.slug
        last = "-" if slug.last_ms is None else "%d ms" % slug.last_ms
        self.text(ctx, "%d calls, %d errors, %s" % (slug.calls, slug.errors, last), 0, -52, MUTED, 13)
        for i, (_, line, reply, ms) in enumerate(slug.log[-6:]):
            y = -34 + 15 * i
            self.text(ctx, "%s -> %s" % (line[:12], (reply or "none")[:10]), -96, y,
                      BAD if not reply or reply.startswith("ERR") else TEXT, 12, "l")
            self.text(ctx, "%d" % ms, 96, y, MUTED, 12)



__app_export__ = BrainSlugApp
