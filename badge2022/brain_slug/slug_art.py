# Brain Slug screen art: an original brain slug (an upright goo blob with a brain for a
# dome) drawn as a green outline, and USB / Wi-Fi status icons. Portrait, 135 x 240.
# Its drips run down to the bottom edge: the end with the TiDAL's USB-C plug, so they
# point at the badge the TiDAL is plugged into.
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


# The slug: an upright blob whose dome is a brain, two small eyes, and drips that run
# down to the bottom edge (the USB-C end, towards the badge).
CX, CY = 67, 168           # centre of the dome
RX, RY = 54, 52
FOOT = 232                 # lowest point of the drips


def dome_point(deg, scale=1.0, lobes=0.035):
    """A point on the brain-lobed dome: 0 = right, 90 = top, 180 = left."""
    a = math.radians(deg)
    k = scale * (1 + lobes * math.cos(math.radians(deg * 9)))
    return (CX + RX * k * math.cos(a), CY - RY * k * math.sin(a))


def outline():
    pts = [dome_point(d) for d in range(0, 181, 5)]          # right, over the top, left
    left, right = pts[-1][0], pts[0][0]
    body = [(left + 1, CY + 18), (left + 4, CY + 34)]
    # Bottom edge, left to right: four drips of different lengths.
    drips = [(22, 214), (26, FOOT - 6), (31, FOOT), (37, FOOT - 6), (42, 210),
             (52, 213), (59, FOOT - 2), (66, FOOT + 1), (73, FOOT - 3), (79, 212),
             (87, 214), (92, FOOT - 10), (97, FOOT - 7), (102, 214),
             (110, 206), (114, 220), (118, 222), (121, 212)]
    side = [(right - 3, CY + 30), (right - 1, CY + 16)]
    return chaikin(pts + body + drips + side + [pts[0]], 2)


def draw_slug(g, c=GREEN, fold=FOLD):
    polyline(g, outline(), c, 2)
    # Brain: a fissure down the middle, then wobbly folds in each half.
    polyline(g, [(CX + 1.5 * math.sin(y * 0.5), y) for y in range(CY - RY + 3, CY - 8, 2)], fold)
    for i, scale in enumerate((0.82, 0.62, 0.42)):
        for (d0, d1) in ((8, 84), (96, 172)):
            pts = [dome_point(d, scale, 0) for d in range(d0, d1 + 1, 3)]
            pts = [(x + 2.2 * math.sin(n * 1.3 + i), y + 2.2 * math.cos(n * 1.1 + i))
                   for n, (x, y) in enumerate(pts)]
            polyline(g, pts, fold)
    # Where the brain meets the goo: a wavy line across the body.
    polyline(g, [(x, CY + 2 + 2 * math.sin(x * 0.35)) for x in range(CX - RX + 4, CX + RX - 3, 2)], fold)
    # Two small eyes, looking up at the screen's reader.
    for ex in (CX - 17, CX + 17):
        disc(g, ex, CY + 20, 7, c)
        disc(g, ex, CY + 20, 5, BLACK)
        disc(g, ex + 1, CY + 18, 2, c)
    # A small mouth.
    arc(g, CX, CY + 28, 6, 200, 340, c, 1, 8)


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


BOX_W, BOX_H = 48, 12      # both status boxes the same size (5 letters + margin)


def text_x(left, width, text):
    """x that centres text in [left, left + width): the 8x8 font's glyphs use columns 0-6
    of their cell (column 7 is the gap), so centre the 8n - 1 lit columns, not 8n."""
    return left + (width - (8 * len(text) - 1)) // 2


def status_box(g, font, x, label, c):
    """A filled box in the link's colour with the label cut out of it in black."""
    g.fill_rect(x, 0, BOX_W, BOX_H, c)
    g.text(font, label, text_x(x, BOX_W, label), (BOX_H - 8) // 2, BLACK, c)


def draw_icons(g, font, esp_up, esp_heard, wifi_up, wifi_heard):
    """ESP-NOW (the main link) on the left, Wi-Fi on the right; USB (debug) has no box."""
    status_box(g, font, 0, "ESP-N", link_colour(esp_up, esp_heard))
    status_box(g, font, W - BOX_W, "WIFI", link_colour(wifi_up, wifi_heard))


def draw_image(g, path, rows=16):
    """Draw slug.bin (from tools/make_slug_image.py) centred, bottom on the bottom edge.
    Returns its top y, or None if there is no picture (then draw_slug() is the fallback)."""
    try:
        f = open(path, "rb")
    except OSError:
        return None
    with f:
        head = f.read(4)
        w, h = head[0] | head[1] << 8, head[2] | head[3] << 8
        x, top = (W - w) // 2, H - h
        y = top
        while y < H:
            n = min(rows, H - y)
            g.blit_buffer(f.read(w * n * 2), x, y, w, n)
            y += n
    return top
