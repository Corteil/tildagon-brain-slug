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
        ctx.rgb(*colour).move_to(0, -72).text("BRAIN SLUG")
        ctx.font_size = 17
        y = -38
        for i, line in enumerate(lines[:4]):
            ctx.rgb(*(WHITE if i else colour)).move_to(0, y).text(str(line)[:22])
            y += 24
        if frac is not None:
            frac = max(0.0, min(1.0, frac))
            ctx.rgb(0.18, 0.18, 0.24).rectangle(-80, 52, 160, 12).fill()
            ctx.rgb(*colour).rectangle(-80, 52, 160 * frac, 12).fill()
            ctx.font_size = 14
            ctx.rgb(*GREY).move_to(0, 76).text("%d%%" % int(frac * 100))
        if foot:
            ctx.font_size = 13
            ctx.rgb(*GREY).move_to(0, 96).text(foot[:26])
        display.end_frame(ctx)
    except Exception:
        pass
