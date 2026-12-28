# Brain Slug's settings screen on the TiDAL: A opens and closes it (so does the front
# button), the joystick moves (up/down) and changes (centre, left or right).
#   AUTO START     open Brain Slug when the TiDAL starts (autostart.py)
#   PROTECT ESPN   only paired badges may send commands over ESP-NOW
#   PROTECT WIFI   the same over the TiDAL's Wi-Fi
#   FORGET PAIRS   forget every paired badge (asks for a second press)
#   CLOSE
# A badge pairs by asking (the TiDAL then shows PAIR <id>? and a joystick press
# accepts it); pairing works whether or not protection is on, so a badge can pair first.
# USB in J8 is never protected: being plugged in is enough.
import time, settings
from tidal import JOY_UP, JOY_DOWN, JOY_LEFT, JOY_RIGHT, JOY_CENTRE

try:
    from . import autostart
except ImportError:
    import autostart

PROTECT_ESPNOW = "brain_slug_protect_espnow"
PROTECT_WIFI = "brain_slug_protect_wifi"
LEGACY = "brain_slug_pairing"    # the old single switch: both, if it was on
ITEMS = ("AUTO START", "PROTECT ESPN", "PROTECT WIFI", "FORGET PAIRS", "CLOSE")
TOP = 20
STEP = 14


def protected():
    """(ESP-NOW, Wi-Fi) protection as saved."""
    old = bool(settings.get(LEGACY, False))
    return (bool(settings.get(PROTECT_ESPNOW, old)), bool(settings.get(PROTECT_WIFI, old)))


class SettingsScreen:
    def __init__(self, slug):
        self.slug = slug             # the BrainSlug app: its pairing and protect flags
        self.sel = 0
        self.sure = False            # FORGET PAIRS pressed once
        self.down = set()            # joystick directions held, for presses not repeats
        self.note = ""
        try:
            self.auto = autostart.enabled()
        except Exception:
            self.auto = False

    def value(self, i):
        s = self.slug
        if i == 0:
            return "ON" if self.auto else "OFF"
        if i == 1:
            return "ON" if s.protect_espnow else "OFF"
        if i == 2:
            return "ON" if s.protect_wifi else "OFF"
        if i == 3:
            return "%d" % len(s.pairing.pairs)
        return ""

    def keys(self):
        """Read the joystick: True if the screen needs redrawing, "close" to close."""
        now = set()
        for name, pin in (("up", JOY_UP), ("down", JOY_DOWN), ("left", JOY_LEFT),
                          ("right", JOY_RIGHT), ("centre", JOY_CENTRE)):
            if not pin.value():      # pulled up: 0 while pressed
                now.add(name)
        pressed = now - self.down
        self.down = now
        if not pressed:
            return False
        if "up" in pressed:
            self.sel = (self.sel - 1) % len(ITEMS)
            self.sure = False
        elif "down" in pressed:
            self.sel = (self.sel + 1) % len(ITEMS)
            self.sure = False
        else:                        # centre, left or right: change it
            return self.act()
        return True

    def act(self):
        s = self.slug
        self.note = ""
        try:
            if self.sel == 0:
                if self.auto:
                    autostart.disable()
                else:
                    autostart.enable()
                self.auto = autostart.enabled()
            elif self.sel in (1, 2):
                if self.sel == 1:
                    s.protect_espnow = not s.protect_espnow
                else:
                    s.protect_wifi = not s.protect_wifi
                settings.set(PROTECT_ESPNOW, s.protect_espnow)
                settings.set(PROTECT_WIFI, s.protect_wifi)
                settings.save()
            elif self.sel == 3:
                if self.sure:
                    s.pairing.clear()
                    self.sure = False
                    self.note = "PAIRS FORGOTTEN"
                else:
                    self.sure = True
            else:
                return "close"
        except Exception as e:
            self.note = ("ERR %s" % e)[:16]
        return True

    def draw(self, display, font, green, black, w=135, h=240):
        BLACK = black
        display.fill_rect(0, TOP - 4, w, h - TOP + 4, BLACK)
        display.text(font, "%-16s" % "SETTINGS", 0, TOP, green, BLACK)
        for i, label in enumerate(ITEMS):
            line = "%-12s%4s" % (label, self.value(i))
            if i == 3 and self.sure:
                line = "PRESS TO FORGET "        # the second press forgets them
            y = TOP + 18 + STEP * i
            if i == self.sel:
                display.fill_rect(0, y - 3, w, 14, green)   # a band taller than the letters
                display.text(font, line, 0, y, BLACK, green)
            else:
                display.text(font, line, 0, y, green, BLACK)
        y = TOP + 18 + STEP * len(ITEMS) + 10
        display.text(font, "%-16s" % (self.note or "JOY MOVE/CHANGE"), 0, y, green, BLACK)
        display.text(font, "%-16s" % "A CLOSE", 0, y + 12, green, BLACK)
