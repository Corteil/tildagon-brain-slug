"""Brain Slug: use a 2022 TiDAL badge as a second processor for the Tildagon.

A title screen, then four screens (in the order Status, Files, Firmware, Debug, then
the title again); LEFT/RIGHT switch between them, UP/DOWN pick a
line, CONFIRM acts, CANCEL stops a job or sends the app to the background; Exit
(Status screen) quits. With more than one SD card in, it asks which to use the first
time one is needed; the "SD card" line on the Status screen changes it.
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

from . import inputs, sdcards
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


def sd_files(folder):
    try:
        return sorted(n for n in os.listdir(folder) if not os.stat(folder + "/" + n)[0] & 0x4000)
    except OSError:
        return None              # no card, or no folder


class BrainSlugApp(app.App):
    def __init__(self):
        super().__init__()
        self.inputs = inputs.Inputs(self)
        self.choice = sdcards.Choice("brainslug_card")
        self.cards = None        # the SD cards to pick from, while asking which to use
        self.card_after = None   # what to do once one is picked
        self.slug = Slug()
        self.screen = SCREENS.index("Title")
        self.sel = 0
        self.status = {}
        self.message, self.message_rgb = "CONFIRM: connect", MUTED
        self.job = None          # generator of (done, total)
        self.job_name = ""
        self.job_done = self.job_total = 0
        self.job_after = None    # called with True/False when the job ends
        self.no_answer = False   # the TiDAL didn't say what files it has: CONFIRM asks again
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
        if "ping_ms" in self.status:
            self.say("connected over " + kind, GREEN)
        else:
            self.say("the TiDAL stopped answering. Is its battery low?", BAD)

    def sd_folder(self, tail, after):
        """`tail` on the SD card in use, or None: no card, or it has to be picked first,
        and then after() is called."""
        cards, card = self.choice.look(True)
        if cards and not card:
            self.ask_card(after)
        return card.path + tail if card else None

    def ask_card(self, after=None):
        """Show the SD cards, to pick the one to use."""
        cards, card = self.choice.look(True)
        if not cards:
            self.say("no SD card", WARN)
            return
        self.cards, self.card_after = cards, after
        self.sel = cards.index(card) if card else 0
        self.armed = None
        self.say(self.inputs.hint(C="choose", F="back"))

    def card_key(self, key):
        """A button while picking a card."""
        if key == "UP":
            self.sel = (self.sel - 1) % len(self.cards)
        elif key == "DOWN":
            self.sel = (self.sel + 1) % len(self.cards)
        elif key in ("CONFIRM", "CANCEL"):
            card, after = self.cards[self.sel], self.card_after
            self.cards = self.card_after = None
            self.sel = 2 if SCREENS[self.screen] == "Status" else 0
            if key == "CANCEL":
                self.say("" if self.choice.look()[1] else "no SD card chosen", WARN)
                return
            self.choice.use(card)
            self.say("SD card: " + card.title, GREEN)
            if after:
                self.attempt(after)

    def refresh_files(self):
        was = self.files[self.sel][:2] if self.sel < len(self.files) else None
        self.files = []
        self.sd = self.sd_folder(SD, self.refresh_files)
        if self.cards:
            return
        local = sd_files(self.sd) if self.sd else None
        for name in local or []:
            self.files.append(("SD", name, os.stat(self.sd + "/" + name)[6]))
        self.no_answer = False
        if local is None:
            self.say("this card is new: copy a file from the TiDAL first" if self.sd else "no SD card", WARN)
        if self.slug.connected:
            try:
                for name, size in self.slug.ls():
                    if size is not None:
                        self.files.append(("TiDAL", name, size))
            except OSError:
                self.no_answer = True
                self.say("the TiDAL didn't answer. " + self.inputs.hint(C="try again"), BAD)
        self.sel = min(self.sel, max(0, len(self.files) - 1))
        for i, f in enumerate(self.files):      # a copy adds a line above: stay on the same file
            if f[:2] == was:
                self.sel = i

    def refresh_firmwares(self):
        self.firmwares = []
        self.fw_dir = self.sd_folder(FW_DIR, self.refresh_firmwares)
        if self.cards:
            return
        self.firmwares = (sd_files(self.fw_dir) if self.fw_dir else None) or []
        self.firmwares = [n for n in self.firmwares if n.endswith(".bin")]
        if not self.firmwares:
            self.say("%s: no .bin files in %s" % (self.choice.look()[1].title, FW_DIR[1:])
                     if self.fw_dir else "no SD card", WARN)
        self.sel = min(self.sel, max(0, len(self.firmwares) - 1))

    def lines(self):
        """Number of selectable lines on the current screen."""
        name = SCREENS[self.screen]
        if name == "Status":
            return 4 if len(self.choice.look()[0]) > 1 else 3   # Connect / refresh, Link, (SD card,) Exit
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
        if name == "Status" and self.sel and self.sel == self.lines() - 1:
            self.exit()
            return
        if name == "Status" and self.sel:
            self.ask_card()
            return
        if name in ("Files", "Firmware") and self.choice.look()[0] and not self.choice.look()[1]:
            self.ask_card(self.refresh_files if name == "Files" else self.refresh_firmwares)
            return
        if name == "Status" or not self.slug.connected:
            self.attempt(self.connect)
            if self.slug.connected and name == "Files":
                self.attempt(self.refresh_files)
            return
        if name == "Files" and (self.no_answer or not self.files):
            self.say("")
            self.refresh_files()
        elif name == "Files":
            side, fname, _ = self.files[self.sel]
            if side == "SD":
                steps = self.slug.upload(self.sd + "/" + fname, fname)
                self.start(fname + " to TiDAL", steps, lambda ok: self.attempt(self.refresh_files))
            else:
                self.sd = self.sd_folder(SD, self.refresh_files)
                if self.cards:
                    return
                if not self.sd:
                    self.say("no SD card", WARN)
                    return
                try:
                    os.mkdir(self.sd)
                except OSError:
                    pass
                steps = self.slug.download(fname, self.sd + "/" + fname)
                self.start(fname + " to SD card", steps, lambda ok: self.attempt(self.refresh_files))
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
        self.say("choose Connect to use it", MUTED)

    def exit(self):
        """Close the link (USB host off: the badge's USB comes back) and quit the app."""
        self.slug.close()
        self.terminate()

    def dev_stop(self):
        """Dev Remote is about to start a newer version: give the link back."""
        if self.job is not None:
            self.job.close()
            self.job = None
        self.slug.close()

    def arm(self, fname):
        self.armed = fname
        self.say("dry run OK. CONFIRM again to write it", WARN)

    # --- app loop ---

    def update(self, delta):
        keys = self.inputs.keys(delta)
        if self.connecting:
            self.connecting -= 1
            if not self.connecting:
                self.attempt(self.connect)
                self.inputs.flush()      # it was slow: a C from then isn't for what comes next
            return
        if self.job is not None:
            if "CANCEL" in keys:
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
        for key in keys:
            if self.cards:
                self.card_key(key)
            else:
                self.key(key)
            if self.job is not None or self.connecting:
                return                   # what else was pressed isn't for that

    def key(self, key):
        """A button on one of the screens. Held, C counts once (see inputs.py): the C of a
        dry run can't go on to write the firmware."""
        if key in ("LEFT", "RIGHT"):
            step = 1 if key == "RIGHT" else -1
            self.screen = (self.screen + step) % len(SCREENS)
            self.sel = 0
            self.armed = None
            self.say("")                 # the message was about the page before
            name = SCREENS[self.screen]
            if name == "Files":
                self.attempt(self.refresh_files)
            elif name == "Firmware":
                self.attempt(self.refresh_firmwares)
        elif key in ("DOWN", "UP"):
            if self.lines():
                self.sel = (self.sel + (1 if key == "DOWN" else -1)) % self.lines()
                self.armed = None
                if SCREENS[self.screen] == "Files":
                    self.say("")         # what C does with this file shows instead
        elif key == "CONFIRM":
            self.act()
        elif key == "CANCEL":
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
        if self.cards:
            self.arc_text(ctx, "SELECT CARD", GREEN, r=100, size=18, top=True)
            used = self.choice.look()[1]
            self.draw_list(ctx, [c.title + (" - in use" if used and c.path == used.path else "") for c in self.cards])
            self.arc_text(ctx, self.message, self.message_rgb)
            return
        # along the top edge, as BRAIN SLUG on the title screen: room for < FIRMWARE >
        self.arc_text(ctx, "< " + name.upper() + " >", GREEN, r=100, size=18, top=True)
        link = self.slug.kind.upper() if self.slug.connected else "NOT CONNECTED"
        self.text(ctx, link, 0, -72, GREEN if self.slug.connected else MUTED, 13)
        getattr(self, "draw_" + name.lower())(ctx)
        if self.job is not None:
            frac = self.job_done / self.job_total if self.job_total else 0
            ctx.rgb(*DIM).rectangle(-60, 56, 120, 10).fill()      # clear of the message below
            ctx.rgb(*GREEN).rectangle(-60, 56, 120 * frac, 10).fill()
            self.text(ctx, "%d / %d" % (self.job_done, self.job_total), 0, 42, MUTED, 13)
        if self.message or name != "Files":
            self.arc_text(ctx, self.message, self.message_rgb)
        else:
            self.arc_text(ctx, self.files_hint(), MUTED)

    def files_hint(self):
        """What C does on the Files page."""
        if not self.slug.connected:
            return self.inputs.hint(C="connect")
        if self.no_answer or not self.files:
            return self.inputs.hint(C="look again")
        side, _, size = self.files[self.sel]
        size = "%d bytes" % size if size < 1000 else "%d KB" % ((size + 1023) // 1024)
        return self.inputs.hint(C="copy to " + ("TiDAL" if side == "SD" else "SD card")) + ", " + size

    def arc_text(self, ctx, s, rgb, r=106, size=13, max_deg=52, min_size=11, top=False):
        """s along the bottom edge of the round screen, centred, upright to a reader
        below; one character at a time, each turned to follow the circle. It stays below
        what is on the page: no more than max_deg either side. A long message goes on two
        lines, the inner one the shorter (one line during a job: the bar is there), then
        in smaller text; only past that is it cut with "..". top: along the top edge instead, read from above."""
        ctx.text_align = ctx.CENTER
        ctx.text_baseline = ctx.MIDDLE

        def width(s):
            total = 0
            for c in s:
                w = None
                try:
                    w = ctx.text_width(c)
                except Exception:
                    pass
                total += w if isinstance(w, (int, float)) else ctx.font_size * 0.55
            return total

        def room(r):
            return r * math.radians(2 * max_deg)

        s = str(s)
        inner = r - 14
        while True:
            ctx.font_size = size
            if width(s) <= room(r):
                lines = ((s, r),)
                break
            two = not top and self.job is None
            words = s.split(" ")
            splits = [(" ".join(words[:n]), " ".join(words[n:])) for n in range(1, len(words))] if two else []
            # The inner line is the shorter one, and as near to the outer one as it can be
            lines = None
            for first, rest in splits:
                if width(first) <= min(width(rest), room(inner)) and width(rest) <= room(r):
                    lines = ((first, inner), (rest, r))
            if lines:
                break
            if size > min_size:
                size -= 1
                continue
            first, last = "", s
            for a, b in splits:
                if width(a) <= room(inner) and width(a) <= width(b):
                    first, last = a, b
            if width(last) > room(r):
                while last and width(last + "..") > room(r):
                    last = last[:-1]
                last += ".."
            lines = ((first, inner), (last, r)) if first else ((last, r),)
            break
        ctx.rgb(*rgb)
        for s, r in lines:
            # rotate(+a) turns clockwise (y points down): at the bottom that moves a character
            # left, at the top right; so the text starts at +half (bottom) or -half (top)
            step = -1 if top else 1
            angle = step * width(s) / 2 / r
            for c in s:
                w = width(c)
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
        for i, row in enumerate(rows[first:first + (6 if self.job is None else 5)]):
            y = top + 17 * i
            self.text(ctx, row, -92, y, TEXT if first + i == self.sel else MUTED, 14, "l")

    def draw_status(self, ctx):
        s = self.status
        rows = []
        if s:
            # "?" for what it didn't answer: that isn't the same as "no" or "down"
            rows.append("TiDAL %s, ping %s ms" % (s.get("essid", "?")[-4:], s.get("ping_ms", "?")))
            rows.append("firmware %s, frame %s" % (s.get("running", "?"), s.get("frame", "?")))
            rows.append("ESP-NOW " + ("channel %d" % s["channel"] if s.get("channel") else
                                      "?" if "espnow" not in s else "yes" if s["espnow"] else "no"))
            rows.append("Wi-Fi %s, %s joined" % ("up" if s["ap"] else "down", s["stations"]) if "ap" in s else "Wi-Fi ?")
        for i, row in enumerate(rows):
            self.text(ctx, row, -92, -56 + 14 * i, TEXT, 13, "l")
        labels = ("Refresh" if self.slug.connected else "Connect",
                  "Link: " + dict(LINKS)[self.slug.prefer])
        cards, card = self.choice.look()
        if len(cards) > 1:
            labels += ("SD card: " + (card.title if card else "choose"),)
        labels += ("Exit",)              # last: it is short, and the message curves up beside it
        top = 6
        for i, label in enumerate(labels):
            y = top + 16 * i                         # picked: white; the others grey
            self.text(ctx, label, 0, y, TEXT if self.sel == i else MUTED, 15)

    def draw_files(self, ctx):
        rows = ["%s: %s" % (side, name) for side, name, size in self.files]     # the size is in the hint
        if not rows and not self.no_answer:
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
        self.text(ctx, "calls %d, errors %d, %s" % (slug.calls, slug.errors, last), 0, -52, MUTED, 13)
        for i, (_, line, reply, ms) in enumerate(slug.log[-6:]):
            y = -34 + 15 * i
            self.text(ctx, "%s -> %s" % (line[:12], (reply or "none")[:10]), -96, y,
                      BAD if not reply or reply.startswith("ERR") else TEXT, 12, "l")
            self.text(ctx, "%d" % ms, 88, y, MUTED, 12)



__app_export__ = BrainSlugApp
