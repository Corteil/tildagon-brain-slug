# Brain Slug screen art: an original garden slug (side view) drawn as a green outline,
# with brain folds on its mantle, and USB / Wi-Fi status icons. Portrait, 135 x 240.
# The slug's foot runs along the bottom edge: the end with the TiDAL's USB-C plug, so
# it points at the badge the TiDAL is plugged into.
#
# Everything is drawn with line() and fill_rect() only, through any object that has
# them (the TiDAL's st7789 display, or tools/preview_slug.py on a PC).
import math

W, H = 135, 240


def rgb(r, g, b):
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


GREEN = rgb(0, 255, 0)
FOLD = rgb(0, 170, 0)      # brain folds and wrinkles: a step darker than the outline
WAIT = rgb(0, 90, 0)       # icon: link up, nothing heard yet
OFF = rgb(70, 70, 70)      # icon: link down
BLACK = 0


def chaikin(pts, rounds=3):
    """Round a polyline's corners; the end points stay put."""
    for _ in range(rounds):
        out = [pts[0]]
        for i in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            out.append((0.75 * x0 + 0.25 * x1, 0.75 * y0 + 0.25 * y1))
            out.append((0.25 * x0 + 0.75 * x1, 0.25 * y0 + 0.75 * y1))
        out.append(pts[-1])
        pts = out
    return pts


def polyline(g, pts, c, thick=1):
    for i in range(len(pts) - 1):
        x0, y0 = int(pts[i][0] + 0.5), int(pts[i][1] + 0.5)
        x1, y1 = int(pts[i + 1][0] + 0.5), int(pts[i + 1][1] + 0.5)
        g.line(x0, y0, x1, y1, c)
        if thick > 1:
            g.line(x0, y0 + 1, x1, y1 + 1, c)
            g.line(x0 + 1, y0, x1 + 1, y1, c)


def arc(g, cx, cy, r, a0, a1, c, thick=1, steps=12):
    """Arc of a circle, angles in degrees, 0 = right, 90 = up."""
    pts = []
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps)
        pts.append((cx + r * math.cos(a), cy - r * math.sin(a)))
    polyline(g, pts, c, thick)


def disc(g, cx, cy, r, c):
    for dy in range(-r, r + 1):
        dx = int(math.sqrt(r * r - dy * dy) + 0.5)
        g.fill_rect(cx - dx, cy + dy, 2 * dx + 1, 1, c)


# The slug, tail tip on the left, head on the right, foot on y = FOOT.
FOOT = 228
BACK = [(4, FOOT - 2), (18, 219), (34, 209), (48, 197), (58, 181), (66, 161),
        (80, 143), (98, 137), (114, 141), (125, 155), (129, 175), (130, 197),
        (128, 215), (122, FOOT)]
# Lower edge of the mantle (the saddle over the front half), where the folds sit.
MANTLE = [(54, 188), (74, 200), (98, 205), (118, 201), (130, 195)]


def draw_slug(g, c=GREEN, fold=FOLD):
    back = chaikin(BACK)
    polyline(g, back, c, 2)
    # Foot: a slight ripple, as a slug's foot moves in waves.
    foot = [(x, FOOT + (1 if (x // 6) % 2 else 0)) for x in range(4, 124, 3)] + [(122, FOOT)]
    polyline(g, foot, c, 2)
    polyline(g, chaikin(MANTLE), c, 1)
    # Brain folds: wavy ridges filling the mantle, each fitted inside the outline.
    for i, y in enumerate(range(193, 143, -7)):
        inside = [p[0] for p in back if p[1] <= y - 4]
        if len(inside) < 2:
            continue
        x0, x1 = min(inside) + 4, max(inside) - 4
        pts = []
        x = x0
        while x <= x1:
            pts.append((x, y + 2.5 * math.sin(x * 0.42 + i * 1.9) * (1 if i % 2 else 0.8)))
            x += 2
        polyline(g, pts, fold)
    # Breathing hole on the mantle's right edge.
    disc(g, 123, 199, 2, BLACK)
    arc(g, 123, 199, 2, 0, 360, c, 1, 8)
    # Wrinkles along the tail.
    for x in range(20, 64, 10):
        y = FOOT - 4
        g.line(x, y, x + 5, y - 6 - (x - 20) // 8, fold)
    # Upper tentacles (eyes at the tips) and lower feelers.
    for (x0, y0, x1, y1) in ((108, 139, 112, 110), (120, 146, 131, 120)):
        g.line(x0, y0, x1, y1, c)
        g.line(x0 + 1, y0, x1 + 1, y1, c)
        disc(g, x1, y1, 3, c)
    g.line(127, 214, 133, 222, c)
    g.line(126, 220, 131, 228, c)


def usb_icon(g, x, y, c):
    """USB trident, 26 wide, 30 tall, top-left at x, y."""
    cx = x + 13
    g.fill_rect(cx - 1, y + 6, 3, 20, c)                         # stem
    for i in range(6):                                          # arrowhead
        g.fill_rect(cx - i, y + i, 2 * i + 1, 1, c)
    disc(g, cx, y + 27, 3, c)                                    # plug end
    polyline(g, [(cx, y + 20), (x + 4, y + 14), (x + 4, y + 11)], c, 2)
    disc(g, x + 4, y + 10, 3, c)                                 # left: a circle
    polyline(g, [(cx, y + 17), (x + 22, y + 11), (x + 22, y + 9)], c, 2)
    g.fill_rect(x + 19, y + 4, 6, 6, c)                          # right: a square


def wifi_icon(g, x, y, c):
    """Wi-Fi fan, 34 wide, 30 tall, top-left at x, y."""
    cx, cy = x + 17, y + 27
    disc(g, cx, cy, 3, c)
    for r in (10, 17, 24):
        arc(g, cx, cy, r, 45, 135, c, 2, 10)


def link_colour(up, heard):
    return GREEN if heard else (WAIT if up else OFF)


def draw_icons(g, usb_up, usb_heard, wifi_up, wifi_heard):
    g.fill_rect(0, 0, W, 36, BLACK)
    usb_icon(g, 22, 3, link_colour(usb_up, usb_heard))
    wifi_icon(g, 82, 3, link_colour(wifi_up, wifi_heard))
