# Status screen on the Tildagon's own display while a Brain Slug script runs from the
# Pi (mpremote stops the badge's normal screen, which otherwise just freezes).
#   badge_screen.show("USB link", "sending slug.bin", frac=0.4)
# Redraws at most every MIN_MS unless force=True, so it costs little in a transfer
# loop. Does nothing off the badge, and never raises.
import time

try:
    import display
except ImportError:
    display = None

MIN_MS = 250
GREEN = (0.2, 0.95, 0.4)
RED = (1.0, 0.35, 0.3)
AMBER = (1.0, 0.75, 0.15)
WHITE = (1, 1, 1)
GREY = (0.6, 0.6, 0.66)
_last = None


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


def show(*lines, frac=None, colour=GREEN, foot="", force=False):
    """lines: up to four lines of text; frac: 0..1 for a progress bar."""
    global _last
    now = time.ticks_ms()
    if not force and _last is not None and time.ticks_diff(now, _last) < MIN_MS:
        return
    _last = now
    if display is None:
        return
    try:
        ctx = display.get_ctx()
        ctx.rgb(0, 0, 0).rectangle(-120, -120, 240, 240).fill()
        ctx.text_align = ctx.CENTER
        ctx.text_baseline = ctx.MIDDLE
        ctx.font_size = 24
        ctx.rgb(*colour).move_to(0, -72).text(fit("BRAIN SLUG", -72, 24))
        ctx.font_size = 17
        y = -38
        for i, line in enumerate(lines[:4]):
            ctx.rgb(*(WHITE if i else colour)).move_to(0, y).text(fit(line, y, 17))
            y += 24
        if frac is not None:
            frac = max(0.0, min(1.0, frac))
            ctx.rgb(0.18, 0.18, 0.24).rectangle(-80, 44, 160, 12).fill()
            ctx.rgb(*colour).rectangle(-80, 44, 160 * frac, 12).fill()
            ctx.font_size = 14
            ctx.rgb(*GREY).move_to(0, 66).text("%d%%" % int(frac * 100))
        if foot:
            ctx.font_size = 13
            ctx.rgb(*GREY).move_to(0, 84).text(fit(foot, 84, 13))
        display.end_frame(ctx)
    except Exception:
        pass
